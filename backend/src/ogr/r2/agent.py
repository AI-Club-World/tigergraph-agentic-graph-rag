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
from ogr.r2 import llm_cache
from ogr.r2.citations import filter_citations
from ogr.r2.features import (
    COUNT_ROWS_PROMPT,
    STATUS_VERIFY_PROMPT,
    evidence_summary,
    flag,
    gated_vote,
    parse_verdict,
    vote_enabled,
    vote_temperature,
)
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


NO_NEW_EVIDENCE_NOTE = ("The last tool calls showed no new document. Call finish now with the best "
                        "answer the evidence supports.")


# Prompt-v6 wordings, each behind its own flag (default off: the prompt is exactly v5).
REGISTERED_V5 = "Registered is not competed."
REGISTERED_V6 = ("A count of entries or registrations is not a count of starters or results "
                 "unless the source says so.")
SHAPE_V5 = "- For lists and records prefer a JSON answer; otherwise short plain text."
SHAPE_V6 = (SHAPE_V5 + " For each listed item include the field names and labels the tool rows give "
            "(e.g. year, event, medal).")


def system_prompt() -> str:
    """SYSTEM_PROMPT (v5), plus the optional wordings: R2_PROMPT_REGISTERED_V6 rewords the "Registered is
    not competed" rule, R2_PROMPT_SHAPE adds the answer-shape sentence, R2_COUNT_ROWS adds the count_rows
    rule. With all of them off the result is SYSTEM_PROMPT unchanged."""
    text = SYSTEM_PROMPT
    if flag("R2_PROMPT_REGISTERED_V6"):
        text = text.replace(REGISTERED_V5, REGISTERED_V6)
    if flag("R2_PROMPT_SHAPE"):
        text = text.replace(SHAPE_V5, SHAPE_V6)
    return text + ("\n" + COUNT_ROWS_PROMPT if flag("R2_COUNT_ROWS") else "")


def _vote_finish(finish: dict[str, Any], base: list, model: Any, trace: TraceRecorder, config: RunConfig,
                 ctx: ToolContext) -> dict[str, Any]:
    """R2_GATED_VOTE hook (default off): resample the finish from the same messages at a higher temperature
    when gated. Every sample is an llm_vote step through _call."""
    try:
        bound = model.bind_tools([{"type": "function", "function": FINISH_SPEC}], tool_choice="finish",
                                 temperature=vote_temperature())
    except Exception as e:
        trace.local("gated_vote", 0, note=f"skipped: per-call temperature not supported ({type(e).__name__})")
        return finish
    return gated_vote(finish, base, lambda msgs: _finish_args(_call(bound, msgs, trace, config, "llm_vote")),
                      ctx.results, trace)


def _verify_status(question: str, finish: dict[str, Any], messages: list, model: Any, trace: TraceRecorder,
                   config: RunConfig, ctx: ToolContext) -> dict[str, Any]:
    """R2_STATUS_VERIFY: when the answer says not_in_corpus or partial, one short call over the row headers
    asks whether any row holds the requested information. Only a 'yes' naming a doc_id the model was
    actually shown triggers one more forced finish, which is accepted when it gives a real answer."""
    status = str(finish.get("status") or "").strip().lower()
    summary = evidence_summary(ctx.results)
    if status not in ("not_in_corpus", "partial") or not summary:
        return finish
    reason = str(finish.get("explanation") or "")[:300]
    prompt = [SystemMessage(content=STATUS_VERIFY_PROMPT),
              HumanMessage(content=f"Question: {question}\n\nClaimed status: {status}. Reason: {reason}"
                                   f"\n\nRows:\n{summary}")]
    found, doc_id = parse_verdict(str(getattr(_call(model, prompt, trace, config, "status_verify"),
                                              "content", "") or ""))
    if not found or doc_id not in ctx.seen_doc_ids:
        return finish
    forced = _bind(model, [{"type": "function", "function": FINISH_SPEC}], "finish")
    note = (f"A reviewer found that {doc_id} may hold the requested information. Re-read it if needed, then "
            "call finish with the best supported answer; keep status partial or not_in_corpus only if it "
            "truly does not.")
    again = _finish_args(_call(forced, [*messages, HumanMessage(content=note)], trace, config, "llm_answer"))
    if again and str(again.get("status") or "").strip().lower() == "answered" \
            and not _empty(again.get("answer")):
        return again
    return finish


def default_max_steps() -> int:
    try:
        return max(1, int(os.environ.get("R2_MAX_STEPS") or 8))
    except ValueError:
        return 8


def step_max_tokens() -> int:
    """EXPERIMENTAL output-token cap for the loop turns before the final answer (R2_STEP_MAX_TOKENS;
    default 0 = off). The forced finish turn keeps LLM_MAX_TOKENS."""
    try:
        return max(0, int(os.environ.get("R2_STEP_MAX_TOKENS") or 0))
    except ValueError:
        return 0


def _bind(model: Any, specs: list[dict[str, Any]], choice: str | None = None,
          max_tokens: int = 0) -> Any:
    if max_tokens:
        try:
            return model.bind_tools(specs, max_tokens=max_tokens)
        except Exception:
            logger.debug("per-call max_tokens not supported; using the model default")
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
        note = (note + "; " if note else "") + f"failed over from {served['failed_over_from']}"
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
    judged = status != "not_in_corpus"
    cite_filter = flag("R2_CITATION_FILTER")
    if cite_filter and judged and citations:
        citations, dropped = filter_citations(citations, ctx.doc_text, answer, explanation)
        if dropped:
            trace.local("citations_filtered", 0,
                        note=f"dropped {len(dropped)} cited doc_id(s) sharing nothing with the answer: "
                             + ", ".join(dropped[:8]))
    if not citations and judged:
        citations = ctx.backfill_citations()
        if citations:
            trace.local("citations_backfilled", 0,
                        note=f"no valid citation given; used {len(citations)} doc_id(s) of the last result")
            kept, dropped = (filter_citations(citations, ctx.doc_text, answer, explanation, keep_one=False)
                             if cite_filter else (citations, []))
            if dropped:
                citations = kept
                trace.local("citations_filtered", 0,
                            note=f"dropped {len(dropped)} backfilled doc_id(s) sharing nothing with answer")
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
    """Answer one question. Always returns a record; never raises."""
    config = config or get_default_config()
    budget = max_steps if max_steps is not None else default_max_steps()
    started = time.perf_counter()
    trace = TraceRecorder(qid, querylog)
    ctx = ToolContext()
    begin = getattr(type(model), "begin_question", None)
    if begin is not None:  # provider fallback chain: re-probe the primary only between questions
        model.begin_question()
    try:
        if os.environ.get("R2_TOOL_MODE", "native").strip().lower() == "text":
            from ogr.r2.text_tools import run_text_loop

            finish = run_text_loop(question, graph, model, config, trace, ctx, budget, _call, SYSTEM_PROMPT)
            return _finalize(qid, finish, ctx, trace, started)
        first = question
        index_model = getattr(graph, "ngram_model", None)
        if index_model is not None:
            from ogr.r2.ngram_index import enabled, index_hits

            hits = index_hits(index_model, question) if enabled() else ""
            first = question + ("\n\n" + hits if hits else "")
        messages: list[Any] = [SystemMessage(content=system_prompt()), HumanMessage(content=first)]
        bound = _bind(model, [*active_specs(), {"type": "function", "function": FINISH_SPEC}],
                      max_tokens=step_max_tokens())
        force_at = force_after_zero()
        used = 0
        finish: dict[str, Any] | None = None
        stop_no_new = flag("R2_NO_NEW_EVIDENCE_STOP")
        base = messages  # the messages the finish comes from (unchanged after the loop's break)
        while finish is None and used < budget and ctx.zero_streak < force_at and ctx.no_new_streak < 3:
            response = _call(bound, messages, trace, config, "plan" if used == 0 else "llm_step")
            finish = _finish_args(response)
            calls = getattr(response, "tool_calls", None) or []
            if finish is not None or not calls:
                break
            messages.append(response)
            seen_before = len(ctx.seen_doc_ids)
            for call in calls:
                if used >= budget:
                    out = json.dumps({"error": "tool budget used up; call finish"})
                else:
                    used += 1
                    out = run_tool(graph, call.get("name", ""), call.get("args"), trace, ctx)
                messages.append(ToolMessage(content=out, tool_call_id=call.get("id") or call.get("name", "")))
            if stop_no_new:
                ctx.no_new_streak = 0 if len(ctx.seen_doc_ids) > seen_before else ctx.no_new_streak + 1
                if ctx.no_new_streak == 2:
                    messages.append(HumanMessage(content=NO_NEW_EVIDENCE_NOTE))
        if finish is None:
            forced = _bind(model, [{"type": "function", "function": FINISH_SPEC}], "finish")
            base = [*messages, HumanMessage(content=FORCE_MESSAGE)]
            response = _call(forced, base, trace, config, "llm_answer")
            finish = _finish_args(response)
            if finish is None:
                text = str(getattr(response, "content", "") or "").strip()
                finish = {"status": "partial", "answer": text,
                          "explanation": "The model did not call finish; its last text is returned."}
        if vote_enabled():
            finish = _vote_finish(finish, base, model, trace, config, ctx)
        if flag("R2_STATUS_VERIFY"):
            finish = _verify_status(question, finish, messages, model, trace, config, ctx)
        return _finalize(qid, finish, ctx, trace, started)
    except Exception as e:  # fault isolation: one bad question must not stop the run
        return _failure(qid, e, trace, started)
