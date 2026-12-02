"""The Round-2 answering agent (SOLUTION-DESIGN §4): a native tool-calling loop.

One question: system prompt + question -> model -> tool calls executed (each recorded in the trace
as it runs) -> tool results -> ... until the model calls `finish` or the tool budget is spent, then a
forced `finish`. Every model call is an `llm` trace step with provider-reported tokens (estimates are
marked in `note`). Deterministic guards shape the final record; a failure on one question yields a
valid record and never stops the run.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from ogr.common.config import RunConfig, get_default_config
from ogr.common.llm import invoke_and_count
from ogr.r2 import direct_route, llm_cache
from ogr.r2.features import MECHANISM_DEFAULTS, effective_mechanisms, pinned_settings, requested_mechanisms
from ogr.r2.graph_backend import R2Graph
from ogr.r2.output import STATUSES, AnswerRecord
from ogr.r2.querylog import QueryLog
from ogr.r2.tools import FINISH_SPEC, ToolContext, active_specs, force_after_zero, run_tool
from ogr.r2.trace import TraceRecorder

logger = logging.getLogger(__name__)

__all__ = ["SYSTEM_PROMPT", "PROMPT_VERSION", "answer_question", "default_max_steps"]

PROMPT_VERSION = "r2-agent-v5"

SYSTEM_PROMPT = "\n".join([
    "Answer the question using only what the tools return from the corpus. Plan briefly, call tools "
    "(several at once when independent), then call finish.",
    "Rules:",
    "- Lists must be complete: every item asked for, none extra. Give numbers exactly as stated. Include "
    "only items that match the question's scope: 'won' means first place (gold), not any medal; stay "
    "within the person, sport and years asked.",
    "- Name nations by the NOC codes the tools return, not by country names, and keep the tools' field "
    "names (athlete, event, year, years, medal, nations, noc).",
    "- Prefer narrow queries (sport, year, season, event_contains) to listing everything; read a document "
    "only when a row does not show the detail you need.",
    "- If a question names several years or items, check every one of them. If rows are cut off, use "
    "rank_rows (it sees all rows) or narrower queries; do not conclude from a partial view. A row "
    "without a value has an unknown value, not zero.",
    "- Statuses: answered = the corpus gives what was asked, even if you had to compare many rows; "
    "partial = some requested parts are missing from the corpus (list found and missing items "
    "separately), or the only accounts are unverified, unreliable or conflicting and no authoritative "
    "source confirms them (give each claim with its source); not_in_corpus = the specific thing asked "
    "for (e.g. identities, a value) is absent even though related context exists. If you found no "
    "evidence after a few searches, retry with fewer terms before giving up. Never guess or use "
    "outside knowledge.",
    "- Put only what was asked in the answer; caveats (synthetic data, notes) belong in the explanation.",
    "- For a count or maximum/minimum per year or edition, answer {rows: [{year, value}], max_year, "
    "min_year}.",
    "- For why/which-is-right/as-of questions, put the basis inside the answer itself (the authoritative "
    "source or effective record, and what each figure counts). Search with few, distinctive terms.",
    "- Unknown is not negative: a missing record does not prove something did not happen.",
    "- For questions about reported, announced, official, provisional or final results, schedules, "
    "changes, corrections or dates of an event, call source_records for that event even if find_events "
    "shows a result: dated records can revise it. Rank records by authority class (official > "
    "operational > secondary > unreliable), not recency; provisional displays and drafts are not final. "
    "Separate when something took effect or happened from when it was published; for 'as of' questions "
    "use what had taken effect by then. State the basis in the explanation: source, authority class, "
    "effective date. Registered is not competed.",
    "- partial also covers claims supported only by lower-authority or unverified records, or records "
    "that conflict with no official resolution (give each claim with source and authority).",
    "- For lists and records prefer a JSON answer; otherwise short plain text.",
    "- finish: status, answer, short explanation, citations = doc_ids that support each fact.",
])

FORCE_MESSAGE = ("The tool budget is used up, or repeated searches found nothing. Call finish now with the "
                 "best answer the evidence supports.")


def default_max_steps() -> int:
    try:
        return max(1, int(os.environ.get("R2_MAX_STEPS") or 8))
    except ValueError:
        return 8


def _bind(model: Any, specs: list[dict[str, Any]], choice: str | None = None) -> Any:
    if choice:
        try:
            return model.bind_tools(specs, tool_choice=choice)
        except Exception:
            logger.debug("tool_choice not supported; falling back to an instruction only")
    return model.bind_tools(specs)


def _call(bound: Any, messages: list, trace: TraceRecorder, config: RunConfig, label: str) -> Any:
    """One model call as one llm trace step. The tokens are the provider's; only when it reports
    none is the count estimated, and the step says so. With R2_LLM_CACHE=record|replay the call goes
    through the record/replay cache (r2/llm_cache.py): a hit returns the RECORDED response and usage."""
    cache = llm_cache.get_cache()
    key = None
    if cache is not None:
        key = llm_cache.make_key(messages, getattr(bound, "kwargs", None), config.llm_model,
                                 llm_cache.generation_params(config))
        if cache.mode == "replay":
            row = cache.get(key)
            if row is not None:
                started = time.perf_counter()
                response = llm_cache.rebuild_response(row)
                served = row.get("served_by") or {}
                usage = row.get("usage") or {}
                trace.llm(label, usage.get("input", 0), usage.get("output", 0),
                          int(round((time.perf_counter() - started) * 1000)),
                          note="replayed from the LLM cache: recorded response and token usage",
                          provider=served.get("provider") or "primary",
                          model=served.get("model") or config.llm_model, cache="hit")
                return response
            if cache.strict:
                raise llm_cache.LLMCacheMiss(f"no recorded LLM response for this call ({label}); "
                                             "R2_LLM_CACHE_STRICT=1")
    response, tokens, source, latency_ms = invoke_and_count(
        bound, messages, max_retries=config.llm_max_retries, backoff_base_s=config.llm_backoff_base_s)
    note = None if source == "provider" else f"tokens {source}: provider reported none"
    served = (getattr(response, "response_metadata", None) or {}).get("served_by") or {}
    if served.get("failed_over_from"):
        why = f" ({served['failed_over_why']})" if served.get("failed_over_why") else ""
        note = (note + "; " if note else "") + f"failed over from {served['failed_over_from']}{why}"
    if cache is not None and cache.mode == "record" and key is not None:
        cache.put(key, response, tokens.input, tokens.output, served)
    state = "off" if cache is None else ("miss" if cache.mode == "replay" else "off")
    trace.llm(label, tokens.input, tokens.output, int(round(latency_ms)), note=note,
              provider=served.get("provider") or "primary",
              model=served.get("model") or config.llm_model, cache=state)
    return response


def _parse_answer(answer: Any) -> Any:
    if isinstance(answer, str):
        text = answer.strip()
        if text[:1] in ("{", "["):
            try:
                return json.loads(text)
            except ValueError:
                return answer
    return answer


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str | list | dict) and not value) or \
        (isinstance(value, str) and not value.strip())


def _finalize(qid: str, args: dict[str, Any], ctx: ToolContext, trace: TraceRecorder,
              started: float) -> AnswerRecord:
    status = str(args.get("status") or "").strip().lower()
    explanation = str(args.get("explanation") or "")
    if status not in STATUSES:
        status = "partial"
    answer = _parse_answer(args.get("answer"))
    if status == "not_in_corpus":
        answer = None
    elif _empty(answer):
        trace.local("status_rewritten", 0, note=f"{status} with an empty answer -> not_in_corpus")
        status, answer = "not_in_corpus", None
        explanation = (explanation + " (no answer was given)").strip()
    raw = args.get("citations") or []
    raw = [raw] if isinstance(raw, str) else raw
    seen, citations = set(ctx.seen_doc_ids), []
    for c in raw if isinstance(raw, list) else []:
        if isinstance(c, str) and c in seen and c not in citations:
            citations.append(c)
    if not citations and status != "not_in_corpus":
        citations = ctx.backfill_citations()
        if citations:
            trace.local("citations_backfilled", 0,
                        note=f"no valid citation given; used {len(citations)} doc_id(s) of the last result")
    totals = trace.totals()
    return AnswerRecord(qid=qid, status=status, answer=answer, explanation=explanation,
                        citations=citations, input_tokens=totals["input_tokens"],
                        output_tokens=totals["output_tokens"],
                        latency_ms=int(round((time.perf_counter() - started) * 1000)), trace=trace.to_list())


def _failure(qid: str, error: Exception, trace: TraceRecorder, started: float) -> AnswerRecord:
    message = f"{type(error).__name__}: {error}"[:400]
    logger.warning("question %s failed: %s", qid, message)
    if not trace.to_list():
        trace.local("error", 0, note=message)
    totals = trace.totals()
    return AnswerRecord(qid=qid, status="partial", answer=None,
                        explanation=f"The run failed on this question ({message}).",
                        citations=[], input_tokens=totals["input_tokens"],
                        output_tokens=totals["output_tokens"],
                        latency_ms=int(round((time.perf_counter() - started) * 1000)), trace=trace.to_list(),
                        error=message)


def _finish_args(response: Any) -> dict[str, Any] | None:
    for call in getattr(response, "tool_calls", None) or []:
        if call.get("name") == "finish":
            args = call.get("args")
            return args if isinstance(args, dict) else {}
    return None


def answer_question(qid: str, question: str, graph: R2Graph, model: Any, config: RunConfig | None = None,
                    *, querylog: QueryLog | None = None, max_steps: int | None = None) -> AnswerRecord:
    """Answer one question. Always returns a record; never raises. The Round-2 settings are pinned for the
    whole question, and the effective mechanism switches are recorded on the answer and in the trace."""
    with pinned_settings():
        switches = effective_mechanisms()
        record = _answer_question(qid, question, graph, model, config, querylog=querylog, max_steps=max_steps,
                                  switches=switches)
    record.mechanisms = switches
    return record


def _describe_switches(switches: dict[str, bool]) -> str:
    return "; ".join(f"{name}={'on' if on else 'off'}" for name, on in switches.items())


def _answer_question(qid: str, question: str, graph: R2Graph, model: Any, config: RunConfig | None,
                     *, querylog: QueryLog | None, max_steps: int | None,
                     switches: dict[str, bool]) -> AnswerRecord:
    config = config or get_default_config()
    budget = max_steps if max_steps is not None else default_max_steps()
    started = time.perf_counter()
    trace = TraceRecorder(qid, querylog)
    requested = requested_mechanisms()
    if requested is not None and switches != MECHANISM_DEFAULTS:
        # a per-request choice is traced only when it leaves the submitted configuration; a request that
        # names the defaults (what the page sends) adds no step, so its trace equals the submitted one
        trace.local("mechanisms", 0, note=f"requested {_describe_switches(requested)}; "
                                          f"effective {_describe_switches(switches)}")
    ctx = ToolContext()
    begin = getattr(type(model), "begin_question", None)
    if begin is not None:  # provider fallback chain: re-probe the primary only between questions
        model.begin_question()
    try:
        if os.environ.get("R2_TOOL_MODE", "native").strip().lower() == "text":
            from ogr.r2.text_tools import run_text_loop

            finish = run_text_loop(question, graph, model, config, trace, ctx, budget, _call, SYSTEM_PROMPT)
            return _finalize(qid, finish, ctx, trace, started)
        messages: list[Any] = [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=question)]
        bound = _bind(model, [*active_specs(), {"type": "function", "function": FINISH_SPEC}])
        force_at = force_after_zero()
        used = 0
        # experiment flag, off by default
        if direct_route.enabled() and not switches["graph_off"] and not switches["vector_search"]:
            outcome = direct_route.try_direct(question, graph, _bind, model, config, trace, ctx, _call,
                                              SYSTEM_PROMPT)
            if outcome.finish is not None:
                return _finalize(qid, outcome.finish, ctx, trace, started)
            messages.extend(outcome.seed)
            used = outcome.used
        finish: dict[str, Any] | None = None
        while finish is None and used < budget and ctx.zero_streak < force_at:
            response = _call(bound, messages, trace, config, "plan" if used == 0 else "llm_step")
            finish = _finish_args(response)
            calls = getattr(response, "tool_calls", None) or []
            if finish is not None or not calls:
                break
            messages.append(response)
            for call in calls:
                if used >= budget:
                    out = json.dumps({"error": "tool budget used up; call finish"})
                else:
                    used += 1
                    out = run_tool(graph, call.get("name", ""), call.get("args"), trace, ctx)
                messages.append(ToolMessage(content=out, tool_call_id=call.get("id") or call.get("name", "")))
        if finish is None:
            forced = _bind(model, [{"type": "function", "function": FINISH_SPEC}], "finish")
            response = _call(forced, [*messages, HumanMessage(content=FORCE_MESSAGE)], trace, config,
                             "llm_answer")
            finish = _finish_args(response)
            if finish is None:
                text = str(getattr(response, "content", "") or "").strip()
                finish = {"status": "partial", "answer": text,
                          "explanation": "The model did not call finish; its last text is returned."}
        return _finalize(qid, finish, ctx, trace, started)
    except Exception as e:  # fault isolation: one bad question must not stop the run
        return _failure(qid, e, trace, started)
