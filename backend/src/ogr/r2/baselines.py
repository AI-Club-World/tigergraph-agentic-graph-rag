"""Two deliberately simple baselines on the Round-2 graph, for comparison with the agent (`r2-run
--pipeline`).

Both use the same LLM, the same TigerGraph graph, the same answer record and the same trace format
as the agent, so the scorer, the metrics code and the validator work on them unchanged. Neither has
a tool loop.

- `rag` (basic RAG): retrieve the top-k chunks, then ONE model call writes the answer. Retrieval is
  the TigerGraph vector index (`r2_semantic_search`) when the embedding host and the vector layer
  are available, otherwise the TigerGraph `text_search` query with the question's own words (lexical
  retrieval); the trace says which ran.

- `graphrag`: ONE model call plans (it picks one graph tool and its arguments from the agent's tool
  specs), that query runs on TigerGraph together with the same top-k chunks as context, and ONE
  model call writes the answer. Fixed two model calls; no loop. It mirrors the Round-1 `p2_graphrag`
  design on the Round-2 graph.

Nothing here reads the question to choose a route: the question's words are the retrieval terms, the
model picks the graph tool. The answer contract (JSON status, answer, explanation, citations;
citations limited to the documents shown) is the agent's, applied by the agent's own `_finalize`.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from ogr.common.config import RunConfig, get_default_config
from ogr.r2.agent import _bind, _call, _failure, _finalize
from ogr.r2.features import effective_mechanisms, pinned_settings
from ogr.r2.graph_backend import _STOPWORDS, MAX_SEARCH_TERMS, R2Graph
from ogr.r2.output import AnswerRecord
from ogr.r2.querylog import QueryLog
from ogr.r2.tools import TOOL_SPECS, ToolContext, _record, compact_result, run_tool
from ogr.r2.trace import TraceRecorder

logger = logging.getLogger(__name__)

__all__ = ["PIPELINES", "answer_question_rag", "answer_question_graphrag", "baseline_k", "ANSWER_PROMPT"]

PIPELINES = ("agent", "rag", "graphrag")
CHUNK_TEXT_CAP = 1500  # characters of one chunk the model sees (the agent's text_search cap)
GRAPH_TOOLS = ("find_events", "medals_by_nation", "event_series", "athlete_medals", "repeat_winners",
               "entity_facts", "find_entities", "source_records")

ANSWER_PROMPT = "\n".join([
    "Answer the question using only the context below. Reply with ONE JSON object and nothing else: "
    '{"status": "answered" | "partial" | "not_in_corpus", "answer": <text, or JSON for lists and records, '
    'null when not_in_corpus>, "explanation": <short account of how the answer follows from the context>, '
    '"citations": [<doc_id of every document that supports the answer>]}.',
    "Rules:",
    "- Lists must be complete: every item asked for, none extra. Give numbers exactly as stated. "
    "Name nations by the NOC codes in the context.",
    "- Statuses: answered = the context gives what was asked; partial = some requested parts are "
    "missing from the context (list found and missing items separately), or the only accounts are "
    "unverified or conflicting and nothing authoritative confirms them; not_in_corpus = the specific "
    "thing asked for is absent from the context. Never guess or use outside knowledge.",
    "- Unknown is not negative: a missing record does not prove something did not happen. A row "
    "without a value has an unknown value, not zero.",
    "- Cite only doc_ids that appear in the context.",
])

PLAN_PROMPT = (
    "Pick the ONE tool call whose result best helps answer the question about the corpus, and call it "
    "with its arguments. You get a single call: choose the tool and arguments that are most likely to "
    "return the rows the answer needs.")


def baseline_k() -> int:
    try:
        return max(1, min(int(os.environ.get("R2_BASELINE_K") or 5), 8))
    except ValueError:
        return 5


def query_terms(question: str) -> list[str]:
    """The question's own distinctive words as lexical retrieval terms: stop words and one-letter words
    dropped, repeats removed, at most MAX_SEARCH_TERMS kept (the longest first, a plain rarity proxy). No
    rule reads what the question is about."""
    words: list[str] = []
    for w in re.findall(r"\w+", question.lower()):
        if len(w) > 1 and w not in _STOPWORDS and w not in words:
            words.append(w)
    keep = sorted(words, key=lambda w: (-len(w), words.index(w)))[:MAX_SEARCH_TERMS]
    return [w for w in words if w in keep]


def _vector_ready(graph: R2Graph) -> bool:
    mode = (os.environ.get("R2_BASELINE_RETRIEVAL") or "auto").strip().lower()
    if mode == "lexical" or not hasattr(graph, "semantic_search"):
        return False
    try:
        from ogr.r2.vector_status import availability

        client = getattr(graph, "client", None)
        ok = bool(client is not None and availability(client).available)
    except Exception:  # noqa: BLE001 - unavailable means lexical
        ok = False
    if mode == "vector" and not ok:
        raise RuntimeError("R2_BASELINE_RETRIEVAL=vector but the vector index or the embedding host "
                           "is unavailable")
    return ok


def retrieve(graph: R2Graph, question: str, k: int, trace: TraceRecorder,
             ctx: ToolContext) -> tuple[list[dict[str, Any]], str]:
    """The top-k chunks for the question and the retrieval type ('vector' | 'lexical'). One TigerGraph step
    (plus the traced embedding step for vector retrieval); the chunks' doc_ids count as shown."""
    started_at = datetime.now(UTC)
    if _vector_ready(graph):
        from ogr.r2.semantic import embed_query_traced

        vector = embed_query_traced(question, trace)
        result = graph.semantic_search(vector, k)
        kind, tool = "vector", "semantic_search"
    else:
        result = graph.text_search(query_terms(question), k)
        kind, tool = "lexical", "text_search"
    _record(graph, trace, tool, result.query, result.params, result.row_count, int(round(result.ms)),
            started_at, result.error or "")
    if result.error:
        raise RuntimeError(f"{tool} failed: {result.error[:300]}")
    rows = result.rows[:k]
    ctx.note_shown(rows)
    # a note only: its time is in the query step above and is never counted twice
    trace.local("retrieval", 0,
                note=f"{kind} retrieval of the top {k} chunks (" + (
                    "TigerGraph vector index" if kind == "vector"
                    else "TigerGraph text_search, lexical: no embeddings") + ")")
    return rows, kind


def _context(chunks: list[dict[str, Any]], graph_result: str | None) -> str:
    parts = []
    if graph_result is not None:
        parts.append(f"Graph query result:\n{graph_result}")
    text, _ = compact_result(chunks, "chunks", None, len(chunks) or 1, CHUNK_TEXT_CAP)
    parts.append(f"Retrieved chunks:\n{text}")
    return "\n\n".join(parts)


def _parse(response: Any) -> dict[str, Any]:
    text = str(getattr(response, "content", "") or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start:end + 1])
            if isinstance(data, dict):
                return data
        except ValueError:
            pass
    return {"status": "partial", "answer": text,
            "explanation": "The model did not return the requested JSON; its text is returned."}


def _answer(question: str, context: str, model: Any, config: RunConfig,
            trace: TraceRecorder) -> dict[str, Any]:
    response = _call(model, [SystemMessage(content=ANSWER_PROMPT),
                             HumanMessage(content=f"Question: {question}\n\n{context}")],
                     trace, config, "answer")
    return _parse(response)


def answer_question_rag(qid: str, question: str, graph: R2Graph, model: Any, config: RunConfig | None = None,
                        *, querylog: QueryLog | None = None, max_steps: int | None = None) -> AnswerRecord:
    """Basic RAG: top-k retrieval, one model call. Always returns a record; never raises."""
    config = config or get_default_config()
    started = time.perf_counter()
    trace = TraceRecorder(qid, querylog)
    ctx = ToolContext()
    with pinned_settings():
        try:
            begin = getattr(type(model), "begin_question", None)
            if begin is not None:
                model.begin_question()
            chunks, _ = retrieve(graph, question, baseline_k(), trace, ctx)
            finish = _answer(question, _context(chunks, None), model, config, trace)
            record = _finalize(qid, finish, ctx, trace, started)
        except Exception as e:  # noqa: BLE001 - one bad question must not stop the run
            record = _failure(qid, e, trace, started)
        record.mechanisms = effective_mechanisms()
    return record


def answer_question_graphrag(qid: str, question: str, graph: R2Graph, model: Any,
                             config: RunConfig | None = None, *, querylog: QueryLog | None = None,
                             max_steps: int | None = None) -> AnswerRecord:
    """GraphRAG: one planning call (one graph tool), that query plus top-k chunks, one answer call."""
    config = config or get_default_config()
    started = time.perf_counter()
    trace = TraceRecorder(qid, querylog)
    ctx = ToolContext()
    with pinned_settings():
        try:
            begin = getattr(type(model), "begin_question", None)
            if begin is not None:
                model.begin_question()
            specs = [s for s in TOOL_SPECS if s["function"]["name"] in GRAPH_TOOLS]
            plan = _call(_bind(model, specs, "required"),
                         [SystemMessage(content=PLAN_PROMPT), HumanMessage(content=question)],
                         trace, config, "plan")
            calls = [c for c in (getattr(plan, "tool_calls", None) or []) if c.get("name") in GRAPH_TOOLS]
            graph_result = None
            if calls:
                graph_result = run_tool(graph, calls[0]["name"], calls[0].get("args"), trace, ctx)
            else:
                trace.local("plan_no_tool", 0, note="the planning call chose no graph tool; chunks only")
            chunks, _ = retrieve(graph, question, baseline_k(), trace, ctx)
            finish = _answer(question, _context(chunks, graph_result), model, config, trace)
            record = _finalize(qid, finish, ctx, trace, started)
        except Exception as e:  # noqa: BLE001
            record = _failure(qid, e, trace, started)
        record.mechanisms = effective_mechanisms()
    return record
