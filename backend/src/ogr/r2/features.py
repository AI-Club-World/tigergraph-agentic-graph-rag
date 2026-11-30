"""Optional accuracy and token features, each behind its own env flag (default off) so they can be
A/B tested: R2_COUNT_ROWS (count_rows helper tool), R2_NO_NEW_EVIDENCE_STOP, R2_STATUS_VERIFY,
R2_AUTHORITY_ORDER (source_records ordering and as-of marking). Nothing here parses question text.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from typing import Any

from ogr.r2.graph_backend import instant_key

__all__ = ["flag", "flag_default_on", "COUNT_ROWS_SPEC", "COUNT_ROWS_PROMPT", "count_rows",
           "AUTHORITY_ORDER_NOTE", "authority_order", "evidence_summary", "STATUS_VERIFY_PROMPT",
           "parse_verdict"]

AUTHORITY_RANK = {"official": 0, "operational": 1, "secondary": 2, "unreliable": 3}


def flag(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def flag_default_on(name: str) -> bool:
    """A flag that is ON unless the variable is set to a false value (0, false, no, off). The default lives
    here, in code, so it does not depend on .env (run.sh does not source it)."""
    return (os.environ.get(name) or "").strip().lower() not in ("0", "false", "no", "off")


# --- count_rows ---------------------------------------------------------------

COUNT_ROWS_PROMPT = ("- Counts, distinct values and 'which X has the most/fewest' over rows come from "
                     "count_rows (it sees all rows of an earlier result), not from counting by eye.")

COUNT_ROWS_SPEC: dict[str, Any] = {
    "name": "count_rows",
    "description": "Group the rows of an earlier tool result by a field (dotted path; lists of objects are "
                   "flattened, e.g. gold.noc) and return, over ALL rows, how many rows have each value, the "
                   "number of distinct values, and the value(s) with the most and fewest rows. Rows without "
                   "the field are reported as unknown, never counted as 0. Use for counts, distinct counts "
                   "and most/fewest.",
    "parameters": {"type": "object", "required": ["field"], "properties": {
        "result_id": {"type": "string", "description": "id of an earlier tool result"},
        "field": {"type": "string", "description": "dotted field path to group by"},
        "rows": {"type": "array", "items": {"type": "object"},
                 "description": "optional rows to count instead of an earlier result"}}},
}


def _leaves(value: Any, parts: list[str]) -> list[Any]:
    if isinstance(value, list):
        return [x for v in value for x in _leaves(v, parts)]
    if not parts:
        return [value] if isinstance(value, str | int | float) and not isinstance(value, bool) else []
    if isinstance(value, dict):
        return _leaves(value.get(parts[0]), parts[1:])
    return []


def count_rows(rows: list[dict[str, Any]], field_path: str) -> dict[str, Any]:
    """Counts of rows per value of `field_path`. A row counts once per distinct value it holds."""
    parts = field_path.split(".")
    counts: Counter[Any] = Counter()
    unknown = 0
    for row in rows:
        values = set(_leaves(row, parts))
        if not values:
            unknown += 1
            continue
        counts.update(values)
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))
    out: dict[str, Any] = {"field": field_path, "total_rows": len(rows),
                           "rows_with_value": len(rows) - unknown, "rows_unknown": unknown,
                           "distinct_values": len(ordered)}
    if ordered:
        top, low = ordered[0][1], ordered[-1][1]
        out["most"] = {"rows": top, "values": [str(v) for v, c in ordered if c == top]}
        out["fewest"] = {"rows": low, "values": [str(v) for v, c in ordered if c == low]}
        out["counts"] = {str(v): c for v, c in ordered[:40]}
        if len(ordered) > 40:
            out["counts_truncated"] = f"first 40 of {len(ordered)} values"
    return out


# --- authority ordering --------------------------------------------------------

AUTHORITY_ORDER_NOTE = ("rows are ordered by authority class (official first), then by publication time, "
                        "latest first; after_as_of marks records published after the as_of time, which had "
                        "not taken effect by then")


def authority_order(rows: list[dict[str, Any]],
                    as_of: str = "") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Rows sorted authority class first, then latest publication first; with `as_of`, records published
    after it are marked (`after_as_of`) and never chosen as the authoritative record. Returns the rows
    and the authoritative record (highest class, latest publication, not after as_of)."""
    cutoff = instant_key(as_of) if as_of else None

    def key(r: dict[str, Any]) -> tuple:
        stamp = instant_key(str(r.get("published_at") or ""))
        return (AUTHORITY_RANK.get(str(r.get("authority") or "").lower(), 9), -stamp[0], -stamp[1],
                str(r.get("doc_id") or ""))

    out = []
    for r in sorted(rows, key=key):
        row = dict(r)
        if cutoff is not None and instant_key(str(r.get("published_at") or "")) > cutoff:
            row["after_as_of"] = True
        out.append(row)
    eligible = [r for r in out if not r.get("after_as_of")]
    best = eligible[0] if eligible else None
    info: dict[str, Any] = {"order": AUTHORITY_ORDER_NOTE}
    if best:
        info["authoritative_record"] = {k: best.get(k) for k in ("doc_id", "authority", "published_at")}
    return out, info


# --- status verifier -----------------------------------------------------------

STATUS_VERIFY_PROMPT = (
    "You check one claim: the answerer said the corpus does not fully contain what the question asks. "
    "Below are the question and the headers of every row the tools returned (doc_id, title, field names). "
    "Does any single row look like it holds the requested information? Reply with JSON only: "
    '{"found": "yes" or "no", "doc_id": "<the one doc_id that holds it, or empty>"}.')


def evidence_summary(results: dict[str, list[dict[str, Any]]], max_rows: int = 60) -> str:
    lines: list[str] = []
    for rid, rows in results.items():
        for r in rows:
            if len(lines) >= max_rows:
                return "\n".join(lines)
            if not isinstance(r, dict):
                continue
            title = r.get("title") or r.get("event_name") or r.get("athlete") or r.get("name") or ""
            lines.append(f"{rid} {r.get('doc_id', '')} | {str(title)[:80]} | fields: "
                         f"{', '.join(k for k in r if k not in ('doc_id', 'text'))[:120]}")
    return "\n".join(lines)


def parse_verdict(text: str) -> tuple[bool, str]:
    """(found, doc_id) from the verifier's reply; anything unparseable is 'not found'."""
    try:
        body = text[text.index("{"): text.rindex("}") + 1]
        data = json.loads(body)
    except (ValueError, TypeError):
        return False, ""
    found = str(data.get("found", "")).strip().lower() == "yes"
    return found, str(data.get("doc_id") or "").strip()

