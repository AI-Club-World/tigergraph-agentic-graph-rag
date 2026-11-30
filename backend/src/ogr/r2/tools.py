"""The Round-2 tools as LLM tool specs and the executor that runs them (SOLUTION-DESIGN §3).

`run_tool` calls the R2Graph method, records the call in the trace as it happens (a `tg` step,
which also writes the TigerGraph query log; a LocalR2Graph call is recorded with `tigergraph`
false and never logged) and returns a compact JSON string for the model: empty fields dropped,
rows and text capped, truncation stated so the model can narrow the query. `rank_rows` is a
deterministic local helper over an earlier result, recorded as a `local` step.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ogr.r2.features import COUNT_ROWS_SPEC, authority_order, count_rows, flag
from ogr.r2.graph_backend import QueryResult, R2Graph, instant_key, series_extremes
from ogr.r2.local_graph import LocalR2Graph
from ogr.r2.probe import probe_empty
from ogr.r2.resolution import AUTH_RANK, _instant
from ogr.r2.semantic import SEMANTIC_SPEC, embed_query_traced
from ogr.r2.semantic import mode as semantic_mode
from ogr.r2.trace import TraceRecorder

__all__ = ["TOOL_SPECS", "FINISH_SPEC", "TOOL_NAMES", "ToolContext", "run_tool", "compact_result",
           "MAX_ROWS", "TEXT_CAP", "MAX_CHARS", "active_specs", "active_tool_names", "stop_after_zero",
           "force_after_zero", "RETRIEVAL_TOOLS"]

MAX_ROWS = 40       # rows of one result the model sees (rank_rows sees all)
TEXT_CAP = 2000     # characters of one text field the model sees
MAX_CHARS = 16000   # characters of one tool result (about 4k tokens)
READ_CHARS = 4000   # default characters read_document returns (the model may ask for more, up to 6000)
# Chunk text is long and only a few chunks are ever needed: fewer rows, shorter text.
SEARCH_ROWS = 8
SEARCH_TEXT_CAP = 1500
# Tools whose empty results count toward the stop rule (rank_rows and read_document do not search).
RETRIEVAL_TOOLS = frozenset({"find_events", "medals_by_nation", "event_series", "athlete_medals",
                             "repeat_winners", "entity_facts", "find_entities", "source_records",
                             "resolve_source_records", "text_search", "semantic_search"})
DUPLICATE_MESSAGE = "You already made this exact call; its result is above."
TEXT_ONLY_TOOLS = ("text_search", "read_document")


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or []}


_STR = {"type": "string"}
_SPORT = {"type": "string", "description": "sport name, case-insensitive; a partial name such as "
                                           "'gymnast' also finds 'Gymnastics'; empty for any"}
_SEASON = {"type": "string", "enum": ["Summer", "Winter", ""],
           "description": "Summer, Winter or empty for both"}
_YEAR = {"type": "integer", "description": "Games year, 0 for any"}
_MEDAL = {"type": "string", "enum": ["gold", "silver", "bronze", ""],
          "description": "gold, silver or bronze; empty counts ANY medal. 'Won' an event means gold: use "
                         "gold unless the question asks about medals or the podium in general"}

_SPECS: list[dict[str, Any]] = [
    {"name": "find_events",
     "description": "List Olympic events (one row per event): medallists with NOCs, nations, competitors, "
                    "venue, date. Use for the results or details of events or Games, filtered by sport, "
                    "year, season or event-name text. Includes fictional events (synthetic=true).",
     "parameters": _obj({"sport": _SPORT, "year": _YEAR, "season": _SEASON, "event_contains": _STR})},
    {"name": "medals_by_nation",
     "description": "Medal counts per nation (NOC), highest first, with the events behind each count. "
                    "Use to compare nations or find who won most or fewest; name nations by their NOC code.",
     "parameters": _obj({"sport": _SPORT, "year": _YEAR, "season": _SEASON, "medal": _MEDAL})},
    {"name": "event_series",
     "description": "One row per edition of an event across Games (year, nations, competitors, gold "
                    "medallists) plus max and min over editions. Use for how something changed over time.",
     "parameters": _obj({"event_contains": _STR, "sport": _SPORT, "season": _SEASON}, ["event_contains"])},
    {"name": "athlete_medals",
     "description": "Every medal of one athlete with event, year and doc_id. Use for an athlete's career.",
     "parameters": _obj({"name": _STR}, ["name"])},
    {"name": "repeat_winners",
     "description": "Athletes who won the same event at two or more Games, with years and doc_ids.",
     "parameters": _obj({"sport": _SPORT, "medal": _MEDAL, "season": _SEASON})},
    {"name": "entity_facts",
     "description": "Infobox facts of non-Olympic pages (films, office holders, people, ...) found by name: "
                    "{field: value} per entity.",
     "parameters": _obj({"name_contains": _STR,
                         "entity_type": {**_STR, "description": "e.g. film, officeholder"}},
                        ["name_contains"])},
    {"name": "find_entities",
     "description": "Find non-Olympic entities by an infobox field and a value substring; returns all their "
                    "facts. Use to list or compare entities that meet a condition.",
     "parameters": _obj({"entity_type": _STR, "predicate": {**_STR, "description": "infobox field name"},
                         "value_contains": _STR})},
    {"name": "source_records",
     "description": "Dated source records (scoreboards, notices, schedules, bulletins, news, emails, ...) "
                    "about fictional events: source name, authority class, publication time, full text. "
                    "Use when sources may disagree or change over time; compare authority and time.",
     "parameters": _obj({"event_contains": _STR, "year": _YEAR})},
    {"name": "text_search",
     "description": "Article text chunks, best match first. A term matches a chunk when ALL its words occur "
                    "in it (any order, case-insensitive, small words ignored); a chunk is returned when at "
                    "least one term matches and ranks higher the more terms and words match. Use 2 to 4 "
                    "short terms of one or two distinctive words, not a long phrase. Use for reasons, "
                    "background and facts stated only in prose.",
     "parameters": _obj({"terms": {"type": "array", "items": _STR}, "limit": {"type": "integer"}},
                        ["terms"])},
    {"name": "read_document",
     "description": "Read one document's text in order by doc_id, to check details a row does not show.",
     "parameters": _obj({"doc_id": _STR, "max_chars": {"type": "integer"}}, ["doc_id"])},
    {"name": "rank_rows",
     "description": "Sort ALL rows of an earlier tool result locally (even those not shown) by a field "
                    "(dotted path; a list counts as its length) and keep the top n. Use for most/fewest or "
                    "ordering instead of doing it by eye. Rows lacking the field are reported, not ranked: "
                    "their value is unknown, not zero.",
     "parameters": _obj({"result_id": _STR, "field": _STR,
                         "order": {"type": "string", "enum": ["asc", "desc"]},
                         "top_n": {"type": "integer"}}, ["result_id", "field"])},
]

FINISH_SPEC: dict[str, Any] = {
    "name": "finish",
    "description": "Give the final answer. Call exactly once when done.",
    "parameters": _obj({
        "status": {"type": "string", "enum": ["answered", "partial", "not_in_corpus"]},
        "answer": {"description": "Plain text, or JSON (object/array) for lists and records. Omit when "
                                  "not_in_corpus."},
        "explanation": {"type": "string", "description": "Short account of how the answer was reached"},
        "citations": {"type": "array", "items": _STR, "description": "doc_ids supporting the answer"},
    }, ["status", "explanation"]),
}

_AS_OF = {"type": "string", "description": "optional ISO date or time: records published after it had not "
                                             "taken effect yet and are marked after_as_of"}

# Off by default (R2_SOURCE_RESOLUTION): one tool, one description line, no prompt text.
RESOLVE_SPEC: dict[str, Any] = {
    "name": "resolve_source_records",
    "description": "Source records of an event with conflicts already resolved: returns the record that "
                   "stands in full, and every other record as a short header with the doc_ids that "
                   "supersede it or contradict it (read one with read_document when needed).",
    "parameters": _obj({"event_contains": _STR, "year": _YEAR, "as_of": _AS_OF}),
}

TOOL_SPECS = [{"type": "function", "function": s} for s in _SPECS]
TOOL_NAMES = [s["name"] for s in _SPECS]
_SCHEMAS = {s["name"]: s["parameters"] for s in _SPECS}
_SCHEMAS["count_rows"] = COUNT_ROWS_SPEC["parameters"]
_SCHEMAS["resolve_source_records"] = RESOLVE_SPEC["parameters"]
_SCHEMAS["semantic_search"] = SEMANTIC_SPEC["parameters"]
_SCHEMAS["source_records"] = {**_SCHEMAS["source_records"], "properties": {
    **_SCHEMAS["source_records"]["properties"], "as_of": _AS_OF}}


def active_tool_names() -> list[str]:
    """Tools the agent exposes. Default: all. R2_TOOLSET=text_only (an off-by-default ablation switch)
    exposes only text_search and read_document, to compare the graph tools with text search."""
    if os.environ.get("R2_TOOLSET", "").strip().lower() == "text_only":
        return [n for n in TOOL_NAMES if n in TEXT_ONLY_TOOLS]
    # Hook for further optional tools: add one flag-gated name here, its spec in active_specs() and its
    # schema in _SCHEMAS; with the flag off nothing changes.
    return [*TOOL_NAMES, *(["count_rows"] if flag("R2_COUNT_ROWS") else []),
            *(["resolve_source_records"] if flag("R2_SOURCE_RESOLUTION") else []),
            *(["semantic_search"] if semantic_mode() == "tool" else [])]


def active_specs() -> list[dict[str, Any]]:
    names = set(active_tool_names())
    specs = [s for s in TOOL_SPECS if s["function"]["name"] in names]
    if flag("R2_AUTHORITY_ORDER"):  # source_records gains the as_of parameter
        specs = [{"type": "function", "function": {**s["function"], "parameters": _SCHEMAS["source_records"]}}
                 if s["function"]["name"] == "source_records" else s for s in specs]
    if "count_rows" in names:
        specs.append({"type": "function", "function": COUNT_ROWS_SPEC})
    if "resolve_source_records" in names:
        specs.append({"type": "function", "function": RESOLVE_SPEC})
    if "semantic_search" in names:
        specs.append({"type": "function", "function": SEMANTIC_SPEC})
    return specs


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name) or default))
    except ValueError:
        return default


def stop_after_zero() -> int:
    """Consecutive empty retrieval results after which the model is told to finish."""
    return _env_int("R2_STOP_AFTER_ZERO", 3)


def force_after_zero() -> int:
    """Consecutive empty retrieval results after which the loop forces the final answer."""
    return max(stop_after_zero() + 1, _env_int("R2_FORCE_AFTER_ZERO", 5))


@dataclass
class ToolContext:
    """What one question's tool calls leave behind: earlier results (for rank_rows) and the doc_ids
    the model has actually been shown."""

    results: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    seen_doc_ids: list[str] = field(default_factory=list)
    zero_streak: int = 0  # consecutive retrieval calls that returned no rows
    last_docs: list[str] = field(default_factory=list)  # doc_ids of the last successful result shown
    doc_text: dict[str, str] = field(default_factory=dict)  # doc_id -> text of the rows shown for it

    def backfill_citations(self, cap: int = 5) -> list[str]:
        """Deterministic fallback when the model cites nothing valid: the doc_ids (first `cap`, in
        row order) of the last successful tool result the model was shown."""
        return list(self.last_docs[:cap])

    def note_shown(self, shown: list[dict[str, Any]]) -> None:
        """Record the shown rows of one successful result: all seen doc_ids, and the last result's."""
        self.note_docs(shown)
        self._note_text(shown)
        ids = self._doc_ids(shown)
        if ids:
            self.last_docs = ids

    def _note_text(self, value: Any) -> None:
        """Keep, per doc_id, the text of the shown rows that carry it (for the citation-support check)."""
        if isinstance(value, list):
            for item in value:
                self._note_text(item)
        elif isinstance(value, dict):
            ids = ([value["doc_id"]] if isinstance(value.get("doc_id"), str) else []) + \
                [d for d in (value.get("doc_ids") or []) if isinstance(d, str)]
            if ids:
                text = json.dumps({k: v for k, v in value.items() if k not in ("doc_id", "doc_ids")},
                                  ensure_ascii=False, default=str)
                for d in ids:
                    if d:
                        self.doc_text[d] = (self.doc_text.get(d, "") + " " + text)[:40000]
            else:
                for item in value.values():
                    self._note_text(item)

    @staticmethod
    def _doc_ids(value: Any) -> list[str]:
        out: list[str] = []
        probe = ToolContext()
        probe.note_docs(value)
        for d in probe.seen_doc_ids:
            if d not in out:
                out.append(d)
        return out

    calls_seen: set[str] = field(default_factory=set)  # canonical calls made (R2_LOOP_HYGIENE)
    duplicates_refused: int = 0
    probes_fired: int = 0
    no_new_streak: int = 0  # consecutive tool turns that showed no new doc_id (R2_NO_NEW_EVIDENCE_STOP)

    def next_id(self) -> str:
        return f"r{len(self.results) + 1}"

    def note_docs(self, value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "doc_id" and isinstance(item, str):
                    if item and item not in self.seen_doc_ids:
                        self.seen_doc_ids.append(item)
                elif key == "doc_ids" and isinstance(item, list):
                    for d in item:
                        if isinstance(d, str) and d and d not in self.seen_doc_ids:
                            self.seen_doc_ids.append(d)
                else:
                    self.note_docs(item)
        elif isinstance(value, list):
            for item in value:
                self.note_docs(item)


# --- compact output ------------------------------------------------------------

# Fields that repeat another field of the same row (or are internal ids); the model never needs them.
_REDUNDANT = (("event_id", None), ("athlete_id", "athlete"), ("title", "event_name"), ("games", "year"),
              ("event", "event_name"))


def _clean(value: Any, state: dict[str, bool], text_cap: int = TEXT_CAP) -> Any:
    if isinstance(value, dict):
        value = {k: v for k, v in value.items()
                 if not any(k == drop and (by is None or by in value) for drop, by in _REDUNDANT)}
        out = {k: _clean(v, state, text_cap) for k, v in value.items()}
        # Keep a real 0 (a count of zero is data); drop empties and False flags (the default, token noise).
        return {k: v for k, v in out.items()
                if v is not False and (isinstance(v, int | float) or v not in (None, "", [], {}))}
    if isinstance(value, list):
        return [_clean(v, state, text_cap) for v in value]
    if isinstance(value, str) and len(value) > text_cap:
        state["text"] = True
        return value[:text_cap].rstrip() + " ...[cut]"
    return value


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)


def compact_result(rows: list[dict[str, Any]], result_id: str, extra: dict[str, Any] | None = None,
                   max_rows: int = MAX_ROWS, text_cap: int = TEXT_CAP) -> tuple[str, list[dict[str, Any]]]:
    """(JSON text for the model, the rows it contains). Truncation is stated in the text."""
    state = {"text": False}
    total = len(rows)
    shown = [_clean(r, state, text_cap) for r in rows[:max_rows]]
    while True:
        head: dict[str, Any] = {"result_id": result_id, "total_rows": total, "shown_rows": len(shown)}
        if extra:
            head.update(extra)
        notes = []
        if len(shown) < total:
            notes.append(f"showing the first {len(shown)} of {total} rows; narrow the query, or use "
                         f"rank_rows on {result_id}, which sees all {total} rows")
        if state["text"]:
            notes.append(f"long text fields cut at {text_cap} characters; use read_document for the rest")
        if notes:
            head["truncated"] = "; ".join(notes)
        text = _dump({**head, "rows": shown})
        if len(text) <= MAX_CHARS or len(shown) <= 1:
            return text, shown
        shown = shown[: max(1, int(len(shown) * 0.7))]



# --- canonical row order --------------------------------------------------------
# The installed queries return rows in a varying order between identical executions, and the model's
# prompt (hence its answer) should not depend on that. Every tool below has an INTENDED order (its key
# here, the same one the R2Graph implementation sorts by); the canonical order is that key with the
# canonical JSON of the row as the final tie-break, so equal-key rows no longer depend on arrival
# order. Not canonicalised: rank_rows (its order IS the result; it never goes through this path).
_ORDER_KEYS: dict[str, Any] = {
    "find_events": lambda r: (r.get("year", 0), str(r.get("sport", "")).lower(), str(r.get("title", ""))),
    "medals_by_nation": lambda r: (-r.get("count", 0), str(r.get("noc", ""))),
    "event_series": lambda r: (r.get("year", 0),),
    "athlete_medals": lambda r: (r.get("year", 0), str(r.get("event", "")), str(r.get("medal", ""))),
    "repeat_winners": lambda r: (str(r.get("athlete", "")), str(r.get("sport", "")),
                                 str(r.get("event_name", "")), str(r.get("medal", ""))),
    "entity_facts": lambda r: (str(r.get("name", "")), str(r.get("doc_id", ""))),
    "find_entities": lambda r: (str(r.get("name", "")), str(r.get("doc_id", ""))),
    "source_records": lambda r: (instant_key(str(r.get("published_at", ""))), str(r.get("doc_id", ""))),
    "text_search": lambda r: (-r.get("terms_matched", 0), -r.get("words_matched", 0),
                              str(r.get("doc_id", "")), r.get("seq", 0)),
    "read_document": lambda r: (r.get("seq", 0),),
    # The resolved record first (its position is the result), then the rest by the resolution's own
    # order: authority class, latest effective time, doc_id.
    "resolve_source_records": lambda r: (
        0 if r.get("resolved") else 1, AUTH_RANK.get(str(r.get("authority") or ""), 4),
        _neg_instant(str(r.get("effective_at") or "")), str(r.get("doc_id", ""))),
}
# Set-like list fields (order carries no meaning); parallel lists such as repeat_winners' years/doc_ids
# are deliberately not here.
_SET_LIKE_FIELDS = ("events", "supersedes", "contradicts", "superseded_by")


def _neg_instant(iso: str) -> float:
    when = _instant(iso)
    return 0.0 if when == float("inf") else -when


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _normalise_sets(row: Any) -> Any:
    if not isinstance(row, dict):
        return row
    out = dict(row)
    for key in _SET_LIKE_FIELDS:
        if isinstance(out.get(key), list):
            out[key] = sorted(out[key], key=_canon)
    return out


def canonical_rows(tool: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows of one tool result in canonical order (see above); unknown tools are returned as is."""
    key = _ORDER_KEYS.get(tool)
    if key is None:
        return rows
    normal = [_normalise_sets(r) for r in rows]
    try:
        return sorted(normal, key=lambda r: (key(r), _canon(r)))
    except TypeError:  # a malformed row (mixed types) must never break the run: keep the arrival order
        return normal

# --- executor ------------------------------------------------------------------

def _coerce(name: str, args: dict[str, Any]) -> tuple[dict[str, Any], str]:
    schema = _SCHEMAS[name]
    props = schema["properties"]
    out: dict[str, Any] = {}
    for key, spec in props.items():
        if key not in args or args[key] is None:
            continue
        value = args[key]
        kind = spec.get("type")
        try:
            if kind == "integer":
                value = int(value)
            elif kind == "string":
                value = str(value)
            elif kind == "array":
                value = [str(v) for v in (value if isinstance(value, list) else [value])]
        except (TypeError, ValueError):
            return {}, f"parameter {key} must be {kind}"
        out[key] = value
    missing = [k for k in schema["required"] if k not in out or out[k] in ("", [])]
    if missing:
        return {}, "missing required parameter: " + ", ".join(missing)
    return out, ""


def is_tigergraph(graph: Any) -> bool:
    return not isinstance(graph, LocalR2Graph)


def _dotted(row: Any, path: str) -> Any:
    for part in path.split("."):
        row = row.get(part) if isinstance(row, dict) else None
    if isinstance(row, list):
        return len(row)
    return row


def _rank(ctx: ToolContext, args: dict[str, Any], trace: TraceRecorder) -> str:
    started = time.perf_counter()
    rid = args["result_id"]
    rows = ctx.results.get(rid)
    if rows is None:
        return _dump({"error": f"unknown result_id {rid}; known: {sorted(ctx.results)}"})
    field_name = args["field"]
    desc = args.get("order", "desc") != "asc"
    keyed = [(r, _dotted(r, field_name)) for r in rows]
    present = [(r, v) for r, v in keyed if isinstance(v, int | float | str) and not isinstance(v, bool)]
    if present and all(isinstance(v, int | float) for _, v in present):
        present.sort(key=lambda p: p[1], reverse=desc)  # stable: ties keep the original order
    else:
        present.sort(key=lambda p: str(p[1]).lower(), reverse=desc)
    ranked = [r for r, _ in present]
    top = int(args.get("top_n") or 10)
    new_id = ctx.next_id()
    ctx.results[new_id] = ranked
    info = {"ranked_by": field_name, "order": "desc" if desc else "asc",
            "rows_without_field": len(rows) - len(ranked)}
    text, shown = compact_result(ranked[:max(1, top)], new_id, info)
    ctx.note_shown(shown)
    trace.local("rank_rows", int((time.perf_counter() - started) * 1000),
                note=f"{rid} by {field_name} {'desc' if desc else 'asc'}, top {top} of {len(ranked)}")
    return text


def _count(ctx: ToolContext, args: dict[str, Any], trace: TraceRecorder) -> str:
    started = time.perf_counter()
    rows = args.get("rows")
    if not isinstance(rows, list) or not rows:
        rid = args.get("result_id")
        rows = ctx.results.get(str(rid)) if rid else None
        if rows is None:
            return _dump({"error": f"give result_id (known: {sorted(ctx.results)}) or rows"})
    result = count_rows([r for r in rows if isinstance(r, dict)], args["field"])
    trace.local("count_rows", int((time.perf_counter() - started) * 1000),
                note=f"{args.get('result_id') or 'rows'} by {args['field']}: {result['total_rows']} rows, "
                     f"{result['distinct_values']} distinct, {result['rows_unknown']} unknown")
    return _dump(result)


def run_tool(graph: R2Graph, name: str, args: dict[str, Any] | None, trace: TraceRecorder,
             ctx: ToolContext | None = None) -> str:
    """Run one tool call; return the compact JSON string the model sees. Never raises."""
    ctx = ctx if ctx is not None else ToolContext()
    if name not in _SCHEMAS or name not in active_tool_names():
        return _dump({"error": f"unknown tool {name}", "tools": active_tool_names()})
    params, problem = _coerce(name, args if isinstance(args, dict) else {})
    if problem:
        return _dump({"error": problem})
    if flag("R2_LOOP_HYGIENE"):
        key = name + json.dumps(params, sort_keys=True, ensure_ascii=False, default=str)
        if key in ctx.calls_seen:
            ctx.duplicates_refused += 1
            trace.local("duplicate_call_refused", 0, note=f"{name}: identical call not executed again")
            return _dump({"error": DUPLICATE_MESSAGE})
        ctx.calls_seen.add(key)
    if name == "rank_rows":
        return _rank(ctx, params, trace)
    if name == "count_rows":
        return _count(ctx, params, trace)
    as_of = str(params.pop("as_of", "") or "") if name == "source_records" else ""
    if name == "read_document":
        params["max_chars"] = min(int(params.get("max_chars") or READ_CHARS), 6000)

    started_at = datetime.now(UTC)
    t0 = time.perf_counter()
    semantic_note = ""
    try:
        if name == "semantic_search":
            result = _semantic(graph, str(params["query"]), int(params.get("k") or 5), trace)
        else:
            result = getattr(graph, name)(**params)
    except Exception as e:  # the tool failed: record it, tell the model, keep going
        ms = int((time.perf_counter() - t0) * 1000)
        error = f"{type(e).__name__}: {e}"[:300]
        if name != "semantic_search":  # a semantic failure was already recorded by _semantic
            _record(graph, trace, name, name, params, 0, ms, started_at, error)
        return _dump({"error": f"{name} failed: {error}"})
    error = result.error or ""
    _record(graph, trace, name, result.query, result.params, result.row_count, int(round(result.ms)),
            started_at, error)
    if name == "text_search" and semantic_mode() == "fallback" and not error and result.row_count == 0:
        fallback = _semantic_fallback(graph, params, trace)
        if fallback is not None:
            result, semantic_note = fallback, ("text_search found no rows; these rows come from semantic "
                                               "(embedding) search on the same terms")
    rid = ctx.next_id()
    rows = canonical_rows(name, result.rows) if flag("R2_CANONICAL_ORDER") else result.rows
    extra: dict[str, Any] = {}
    if name == "source_records" and flag("R2_AUTHORITY_ORDER"):
        rows, info = authority_order(rows, as_of)
        extra.update(info)
    ctx.results[rid] = rows
    if name == "event_series" and result.rows:
        extra["extremes"] = {"nations": series_extremes(result.rows, "nations"),
                             "competitors": series_extremes(result.rows, "competitors")}
    if semantic_note:
        extra["semantic_fallback"] = semantic_note
    if error:
        extra["error"] = error[:300]
    if name in RETRIEVAL_TOOLS:
        if not error:  # a failed call says nothing about the corpus: leave the streak alone
            ctx.zero_streak = ctx.zero_streak + 1 if result.row_count == 0 else 0
        if not error and ctx.zero_streak >= stop_after_zero():
            extra["note"] = (f"{ctx.zero_streak} searches in a row returned no rows: the corpus most likely "
                             "does not hold this. Call finish now with what you have (not_in_corpus or "
                             "partial) unless you already found evidence.")
    elif name == "read_document":
        ctx.zero_streak = 0
    if flag("R2_EMPTY_PROBE") and not error and result.row_count == 0:
        started_probe = time.perf_counter()
        sentence = probe_empty(getattr(graph, "name_index", None), name, params)
        if sentence:
            ctx.probes_fired += 1
            extra["note"] = (extra["note"] + " " if extra.get("note") else "") + sentence
            trace.local("empty_probe", int((time.perf_counter() - started_probe) * 1000),
                        note=f"local name index (not TigerGraph) for {name}: {sentence[:200]}")
    if name in ("text_search", "semantic_search"):
        text, shown = compact_result(rows, rid, extra, SEARCH_ROWS, SEARCH_TEXT_CAP)
    else:
        text, shown = compact_result(rows, rid, extra)
    if error:
        ctx.note_docs(shown)
    else:
        ctx.note_shown(shown)
    return text


def _semantic(graph: Any, query: str, k: int, trace: TraceRecorder) -> QueryResult:
    """Embed the query (a traced llm step), then run the TigerGraph vector query (the caller records it)."""
    if not hasattr(graph, "semantic_search"):
        raise RuntimeError("this graph backend has no semantic_search")
    vector = embed_query_traced(query, trace)
    return graph.semantic_search(vector, k)


def _semantic_fallback(graph: Any, params: dict[str, Any], trace: TraceRecorder) -> QueryResult | None:
    """text_search returned 0 rows: retry as one semantic query built from the same terms. Returns None
    (the empty text result stands) when the semantic step fails or finds nothing."""
    query = " ".join(str(t) for t in params.get("terms", []) if str(t).strip())
    if not query.strip():
        return None
    started_at = datetime.now(UTC)
    try:
        result = _semantic(graph, query, min(int(params.get("limit") or 5), SEARCH_ROWS), trace)
    except Exception as e:  # noqa: BLE001 - the empty text_search answer stands
        trace.local("semantic_fallback_failed", 0, note=f"{type(e).__name__}: {e}"[:200])
        return None
    _record(graph, trace, "semantic_search", result.query, result.params, result.row_count,
            int(round(result.ms)), started_at, result.error or "")
    return result if result.rows and not result.error else None


def _record(graph: Any, trace: TraceRecorder, tool: str, query: str, params: Any, rows: int, ms: int,
            started_at: datetime, error: str) -> None:
    if is_tigergraph(graph):
        trace.tg(tool, query, params, rows, ms, ok=not error, error=error or None, started_at=started_at,
                 note=("error: " + error) if error else None)
    else:
        trace.local_query(tool, query, params, rows, ms, note=("error: " + error) if error else None)
