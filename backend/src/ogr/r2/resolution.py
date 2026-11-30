"""Source-conflict resolution derived at load time from generic dataset fields.

Nothing here reads a question. For each LA 2028 source record the loader derives, from the record's
text and its dataset fields only (authority class from `classify_authority`, publication time, an
explicit "effective <date>" when the text has one, the REPORTS_ON event link):

* a Source vertex per publisher and a Document -FROM_SOURCE-> Source edge;
* RECORD_SUPERSEDES (winner -> loser) between two records that link to the same event and state
  different values for the same field (venue, start time, head count of one population, duration,
  podium, nationality), and RECORD_CONTRADICTS between rival records neither of which wins.

Rules for a pair with different values of one field:

* classes differ: the higher authority wins; reason "both" when it is also effective later, else
  "authority";
* same class, official or operational, different effective time: the later one wins ("effective_date");
* anything else (same class and time, or two secondary / unreliable records): neither wins, they
  contradict each other.

`resolve_rows` applies an optional `as_of` at query time: a record effective after it, and an edge
whose winner is effective after it, do not count yet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from ogr.common.names import normalize_answer
from ogr.r2.corpus_model import CorpusModel, SourceRecord

__all__ = ["Resolution", "SupersedesEdge", "ContradictsEdge", "derive_resolution", "effective_at",
           "publisher_name", "extract_fields", "resolve_rows", "EXCERPT_CHARS", "RS", "parse_edge_list",
           "parse_con_list", "edge_views",
           "AUTH_RANK"]

EXCERPT_CHARS = 200
RS = "\n"  # separates the list items a GSQL query returns in one string
AUTH_RANK = {"official": 0, "operational": 1, "secondary": 2, "unreliable": 3}
_RELIABLE = frozenset({"official", "operational"})

_MONTHS = ("january february march april may june july august september october november "
           "december").split()
_MONTH = "(" + "|".join(m.capitalize() for m in _MONTHS) + ")"
_DATE = rf"(\d{{1,2}})\s+{_MONTH}(?:\s+(\d{{4}}))?"
_TIME = r"(\d{1,2}):(\d{2})\s*(PDT|PST|UTC|GMT)?"
_DATE_TIME = re.compile(rf"{_DATE},?\s*(?:at\s+)?{_TIME}")
_TIME_DATE = re.compile(rf"{_TIME},?\s*(?:on\s+)?{_DATE}")
_FROM_SPAN = re.compile(
    rf"\b(?:from|replaces|replaced|since)\s+(?:the\s+)?(?:{_DATE},?\s*(?:at\s+)?(?:{_TIME})?)", re.I)
_EFFECTIVE = re.compile(rf"\beffective(?:\s+from)?\s+{_DATE}", re.I)
_TZ = {"PDT": -7, "PST": -8, "UTC": 0, "GMT": 0, None: -7, "": -7}  # no zone: venue local time
_DEFAULT_YEAR = 2028
_START_CUE = re.compile(r"start|began|begin|schedul|moved|pushed|session|match|date and time", re.I)

_NAME = r"[A-ZÀ-Ž][\w'’\-À-ž]+(?:\s+[A-ZÀ-Ž][\w'’\-À-ž]+){1,2}"
_NAME_LIST = rf"(?:{_NAME}(?:\s*\([A-Z]{{3}}\))?(?:\s*(?:,|and)\s*)?)+"
_MEDAL_WORD = re.compile(rf"\b([Gg]old|[Ss]ilver|[Bb]ronze)\b\s*:?\s*({_NAME_LIST})")
_RANK_NAME = re.compile(rf"(?:^|[\s,;:])([1-3])\s+({_NAME})")
_NAME_ORDINAL = re.compile(rf"({_NAME})\s+(first|second|third)\b")
_MEDAL_OF_RANK = {"1": "gold", "2": "silver", "3": "bronze", "first": "gold", "second": "silver",
                  "third": "bronze"}
_VENUE = re.compile(r"((?:[A-Z][\w'’\-]+\s+){1,3}(?:Velodrome|Arena|Course|Pavilion|Coliseum|Stadium|"
                    r"Centre|Center|Aquatics|Park))")
_DURATION = re.compile(r"(\d+)\s*-?\s*(?:min\b|minutes?\b)", re.I)
_NO_VALUE = re.compile(r"could not|cannot|can not|no (?:stoppage|official|entry)|not (?:be )?"
                       r"(?:verified|recorded|confirm)|unverified|no .{0,30} recorded", re.I)
_COUNT_COMPETED = re.compile(r"(\d+)\s+(?:athletes|competitors|shooters|starters|finalists|riders)\b",
                             re.I)
_COUNT_REGISTERED = re.compile(r"(\d+)\s+(?:registered\s+)?(?:entries|entry slots|slots)\b", re.I)
_COUNT_BADGES = re.compile(r"(\d+)\s+(?:distinct\s+)?badge", re.I)
_COUNT_NATIONS = re.compile(r"(\d+)\s+(?:nations|NOCs)\b", re.I)
_NOC_CUE = re.compile(r"nationalit|entered|credited|transfer", re.I)
_NOC = re.compile(r"\(([A-Z]{3})\)")
_NOC_TRANSFER = re.compile(r"from\s+[A-Za-z ]+\(([A-Z]{3})\)\s+to\s+[A-Za-z ]+\(([A-Z]{3})\)")
_PUBLISHER_QUALIFIER = re.compile(r"\s*\([^)]*\)\s*$")


def publisher_name(source_name: str) -> str:
    """The publisher of a `Source:` line: the name without a trailing qualifier such as
    "(signed certificate)", so one body's records share a Source vertex."""
    return _PUBLISHER_QUALIFIER.sub("", source_name or "").strip()


def _iso(day: str, month: str, year: str | None, hour: str, minute: str, tz: str | None) -> str:
    offset = _TZ.get((tz or "").upper() or None, -7)
    stamp = datetime(int(year or _DEFAULT_YEAR), _MONTHS.index(month.lower()) + 1, int(day), int(hour),
                     int(minute), tzinfo=timezone(timedelta(hours=offset)))
    return stamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def effective_at(text: str, published_at: str) -> str:
    """When the record's statement takes effect: an explicit "effective <date>" in the text
    (midnight local time), otherwise its publication time."""
    match = _EFFECTIVE.search(text or "")
    if match:
        day, month, year = match.groups()
        stamp = datetime(int(year or _DEFAULT_YEAR), _MONTHS.index(month.lower()) + 1, int(day),
                         tzinfo=timezone(timedelta(hours=-7)))
        return stamp.isoformat()
    return published_at or ""


def _instant(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return float("inf")


def _starts(text: str) -> frozenset[str]:
    """Instants (UTC) of the date+time pairs the text states, leaving out "from <date time>" spans
    (the old value of a change)."""
    clean = _FROM_SPAN.sub(" ", text)
    out: set[str] = set()
    for m in _DATE_TIME.finditer(clean):
        day, month, year, hour, minute, tz = m.groups()
        out.add(_iso(day, month, year, hour, minute, tz))
    for m in _TIME_DATE.finditer(clean):
        hour, minute, tz, day, month, year = m.groups()
        out.add(_iso(day, month, year, hour, minute, tz))
    return frozenset(out)


def _names(blob: str) -> frozenset[str]:
    cleaned = re.sub(r"\([A-Z]{3}\)", " ", blob)
    parts = re.split(r",|\band\b", cleaned)
    return frozenset(normalize_answer(p) for p in parts if len(p.split()) >= 2)


def extract_fields(text: str) -> dict[str, frozenset[str]]:
    """Field name -> set of normalized values the record states (generic patterns, no question words)."""
    fields: dict[str, frozenset[str]] = {}

    def put(name: str, values: set[str] | frozenset[str]) -> None:
        values = frozenset(v for v in values if v)
        if values:
            fields[name] = fields.get(name, frozenset()) | values

    put("venue", {normalize_answer(v) for v in _VENUE.findall(text)})
    if _START_CUE.search(text):
        put("start", set(_starts(text)))
    put("count.competed", {m for m in _COUNT_COMPETED.findall(text)})
    put("count.registered", {m for m in _COUNT_REGISTERED.findall(text)})
    put("count.badges", {m for m in _COUNT_BADGES.findall(text)})
    put("count.nations", {m for m in _COUNT_NATIONS.findall(text)})
    if not _NO_VALUE.search(text):
        put("duration", {m for m in _DURATION.findall(text)})
    for m in _MEDAL_WORD.finditer(text):
        put(f"podium.{m.group(1).lower()}", _names(m.group(2)))
    ranked = _RANK_NAME.findall(text)
    if len({r for r, _ in ranked}) >= 2:
        for rank, name in ranked:
            put(f"podium.{_MEDAL_OF_RANK[rank]}", {normalize_answer(name)})
    for name, ordinal in _NAME_ORDINAL.findall(text):
        put(f"podium.{_MEDAL_OF_RANK[ordinal.lower()]}", {normalize_answer(name)})
    if _NOC_CUE.search(text):
        transfer = _NOC_TRANSFER.search(text)
        put("noc", {transfer.group(2)} if transfer else set(_NOC.findall(text)))
    return fields


@dataclass(frozen=True)
class SupersedesEdge:
    winner: str
    loser: str
    reason: str          # authority | effective_date | both
    field: str           # the fields the two records disagree on, joined by "+"
    effective_from: str  # when the winner takes effect


@dataclass(frozen=True)
class ContradictsEdge:
    a: str
    b: str
    field: str


@dataclass
class Resolution:
    sources: list[tuple[str, str, str]] = field(default_factory=list)   # (source_id, name, class)
    from_source: list[tuple[str, str]] = field(default_factory=list)    # (doc_id, source_id)
    supersedes: list[SupersedesEdge] = field(default_factory=list)
    contradicts: list[ContradictsEdge] = field(default_factory=list)
    effective: dict[str, str] = field(default_factory=dict)             # doc_id -> effective_at


def _beats(a: SourceRecord, b: SourceRecord, ea: str, eb: str) -> tuple[str, str] | None:
    """(winner side "a"/"b", reason) or None when neither wins."""
    ra, rb = AUTH_RANK.get(a.authority, 4), AUTH_RANK.get(b.authority, 4)
    if ra != rb:
        winner_is_a = ra < rb
        w_eff, l_eff = (ea, eb) if winner_is_a else (eb, ea)
        newer = _instant(w_eff) > _instant(l_eff)
        return ("a" if winner_is_a else "b", "both" if newer else "authority")
    if a.authority in _RELIABLE and _instant(ea) != _instant(eb):
        return ("a" if _instant(ea) > _instant(eb) else "b", "effective_date")
    return None


def derive_resolution(model: CorpusModel) -> Resolution:
    """Source vertices, FROM_SOURCE links, SUPERSEDES and CONTRADICTS edges for the model's records."""
    out = Resolution()
    best: dict[str, tuple[int, str, str]] = {}
    for r in model.sources:
        out.effective[r.doc_id] = effective_at(r.text, r.published_at)
        publisher = publisher_name(r.source_name)
        if not publisher:
            continue
        sid = "r2src:" + normalize_answer(publisher)
        out.from_source.append((r.doc_id, sid))
        rank = AUTH_RANK.get(r.authority, 4)
        if sid not in best or rank < best[sid][0]:
            best[sid] = (rank, publisher, r.authority)
    out.sources = sorted((sid, name, cls) for sid, (_, name, cls) in best.items())

    by_id = {r.doc_id: r for r in model.sources}
    fields = {r.doc_id: extract_fields(r.text) for r in model.sources}
    events: dict[str, set[str]] = {}
    for link in model.links:
        events.setdefault(link.event_id, set()).add(link.record_id)

    pair_fields: dict[tuple[str, str], set[str]] = {}
    for record_ids in events.values():
        ids = sorted(record_ids)
        for i, x in enumerate(ids):
            for y in ids[i + 1:]:
                for name in fields[x].keys() & fields[y].keys():
                    if fields[x][name] != fields[y][name]:
                        pair_fields.setdefault((x, y), set()).add(name)

    for (x, y), names in sorted(pair_fields.items()):
        label = "+".join(sorted(names))
        verdict = _beats(by_id[x], by_id[y], out.effective[x], out.effective[y])
        if verdict is None:
            out.contradicts.append(ContradictsEdge(x, y, label))
            continue
        side, reason = verdict
        winner, loser = (x, y) if side == "a" else (y, x)
        out.supersedes.append(SupersedesEdge(winner, loser, reason, label, out.effective[winner]))
    return out


def parse_edge_list(blob: str) -> list[dict[str, str]]:
    """Items a GSQL query packs into one string: `doc_id|reason|field|effective_from` per line."""
    items = []
    for line in str(blob or "").split(RS):
        if not line.strip():
            continue
        parts = (line.split("|") + ["", "", "", ""])[:4]
        items.append({"doc_id": parts[0], "reason": parts[1], "field": parts[2], "effective_from": parts[3]})
    return items


def parse_con_list(blob: str) -> list[dict[str, str]]:
    """`doc_id|field` per line, from the CONTRADICTS part of a GSQL row."""
    out = []
    for line in str(blob or "").split(RS):
        if line.strip():
            doc, _, field_ = line.partition("|")
            out.append({"doc_id": doc, "field": field_})
    return out


def edge_views(res: Resolution) -> tuple[dict[str, list[dict[str, str]]], dict[str, list[dict[str, str]]]]:
    """(superseded_by, contradicts) per doc_id, in the shape resolve_rows reads."""
    sup: dict[str, list[dict[str, str]]] = {}
    con: dict[str, list[dict[str, str]]] = {}
    for e in res.supersedes:
        sup.setdefault(e.loser, []).append({"doc_id": e.winner, "reason": e.reason, "field": e.field,
                                            "effective_from": e.effective_from})
    for c in res.contradicts:
        con.setdefault(c.a, []).append({"doc_id": c.b, "field": c.field})
        con.setdefault(c.b, []).append({"doc_id": c.a, "field": c.field})
    return sup, con


def resolve_rows(rows: list[dict[str, Any]], as_of: str = "") -> list[dict[str, Any]]:
    """The resolved record in full, then every other record as a header.

    Each input row carries doc_id, authority, published_at, effective_at, text, title, source_name and
    the edges that point at it: `superseded_by` (dicts with doc_id, reason, field, effective_from) and
    `contradicts` (dicts with doc_id, field). With `as_of`, a record effective after it is marked
    `after_as_of` and cannot win, and an edge whose winner takes effect after it is ignored. The
    resolved record is the best (authority class, then latest effective time) of the records that
    are in effect and not superseded.
    """
    cutoff = _instant(as_of) if as_of else None
    present = {r["doc_id"]: r for r in rows}

    def in_effect(r: dict[str, Any]) -> bool:
        return cutoff is None or _instant(str(r.get("effective_at") or "")) <= cutoff

    def active(edge: dict[str, str]) -> bool:
        winner = present.get(edge["doc_id"])
        return winner is not None and in_effect(winner) and (
            cutoff is None or _instant(edge.get("effective_from") or "") <= cutoff)

    def key(r: dict[str, Any]) -> tuple:
        when = _instant(str(r.get("effective_at") or ""))
        return (AUTH_RANK.get(str(r.get("authority") or ""), 4), 0.0 if when == float("inf") else -when,
                str(r["doc_id"]))

    annotated = []
    for r in rows:
        sup = [e for e in r.get("superseded_by", []) if active(e)]
        con = [c for c in r.get("contradicts", [])
               if c["doc_id"] in present and in_effect(present[c["doc_id"]])]
        annotated.append({**r, "_sup": sup, "_con": con, "_effect": in_effect(r)})
    eligible = [r for r in annotated if r["_effect"] and not r["_sup"]]
    resolved = min(eligible, key=key) if eligible else None
    out: list[dict[str, Any]] = []
    if resolved is not None:
        full = {k: v for k, v in resolved.items() if not k.startswith("_") and k not in
                ("superseded_by", "contradicts")}
        full["resolved"] = True
        full["supersedes"] = sorted(r["doc_id"] for r in annotated
                                    if any(e["doc_id"] == resolved["doc_id"] for e in r["_sup"]))
        full["contradicts"] = sorted({c["doc_id"] for c in resolved["_con"]})
        out.append(full)
    for r in sorted(annotated, key=key):
        if resolved is not None and r["doc_id"] == resolved["doc_id"]:
            continue
        header: dict[str, Any] = {
            "doc_id": r["doc_id"], "authority": r.get("authority", ""),
            "published_at": r.get("published_at", ""),
            "effective_at": r.get("effective_at", ""),
            "superseded_by": sorted({e["doc_id"] for e in r["_sup"]}),
            "contradicts": sorted({c["doc_id"] for c in r["_con"]}),
            "excerpt": str(r.get("text") or "")[:EXCERPT_CHARS],
        }
        if not r["_effect"]:
            header["after_as_of"] = True
        out.append(header)
    return out
