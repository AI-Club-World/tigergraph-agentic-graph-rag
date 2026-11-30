"""Empty-result probing (R2_EMPTY_PROBE, default on; idea from NVIDIA auto-ontology's empty-result probe).

When a search-type tool returns no rows, the tool response also lists up to MAX_CANDIDATES stored values
nearest to what was asked, and for text_search the query words that occur in no document, so the model can
fix a misspelt or over-specific literal, or conclude the corpus lacks it. The lookup is local and
deterministic: an in-memory index of names built once from the parsed corpus (event names and titles,
sports, venues, athlete and entity names, infobox fields, document titles). It never touches TigerGraph,
never reads questions, and never changes the installed queries.

Matching: case/accent-folded; prefix, token overlap and difflib ratio with a fixed threshold; ties
sorted by value, so the same input always gives the same output.
"""

from __future__ import annotations

import re
import threading
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from ogr.common.names import normalize_answer
from ogr.r2.graph_backend import search_groups

DEFAULT_CORPUS = Path(__file__).resolve().parents[4] / "docs" / "round-2" / "data" / "corpus.jsonl"

__all__ = ["PROBE_TOOLS", "MAX_CANDIDATES", "THRESHOLD", "NameIndex", "build_name_index", "attach_name_index",
           "probe_empty"]

MAX_CANDIDATES = 5
THRESHOLD = 0.62  # fixed: minimum score for a candidate
_TOKEN = re.compile(r"\w+")

# search-type tools -> (parameter, pool of stored values it filters on); sport is checked on every tool.
PROBE_TOOLS: dict[str, list[tuple[str, str]]] = {
    "find_events": [("event_contains", "events"), ("sport", "sports")],
    "event_series": [("event_contains", "events"), ("sport", "sports")],
    "source_records": [("event_contains", "events")],
    "athlete_medals": [("name", "athletes")],
    "entity_facts": [("name_contains", "entities"), ("entity_type", "types")],
    "find_entities": [("entity_type", "types"), ("predicate", "predicates"), ("value_contains", "entities")],
    "text_search": [("terms", "titles")],
}


class NameIndex:
    """Stored names by pool, plus the text of all chunks (for text_search word checks)."""

    def __init__(self, pools: dict[str, set[str]], text: str = "") -> None:
        self.pools = {k: sorted(v) for k, v in pools.items()}
        self._norm = {k: [(v, normalize_answer(v)) for v in vals] for k, vals in self.pools.items()}
        self.text = text.lower()

    def nearest(self, pool: str, query: str, limit: int = MAX_CANDIDATES) -> list[str]:
        q = normalize_answer(query)
        if not q:
            return []
        qtok = set(q.split())
        scored: list[tuple[float, str]] = []
        for value, norm in self._norm.get(pool, []):
            s = _score(q, qtok, norm)
            if s >= THRESHOLD:
                scored.append((-s, value))
        scored.sort()
        return [v for _, v in scored[:limit]]

    def missing_words(self, words: list[str]) -> list[str]:
        return [w for w in words if w not in self.text]


def _score(q: str, qtok: set[str], cand: str) -> float:
    if not cand:
        return 0.0
    if cand.startswith(q) or q.startswith(cand) and len(cand) >= 4:
        return 0.95
    ctok = set(cand.split())
    overlap = len(qtok & ctok) / max(1, len(qtok))
    best = overlap * 0.9 if overlap >= 0.5 else 0.0
    if len(q) <= len(cand) * 3 and abs(len(q) - len(cand)) <= max(len(q), len(cand)) * 0.6 + 2:
        sm = SequenceMatcher(None, q, cand)
        if sm.real_quick_ratio() >= THRESHOLD and sm.quick_ratio() >= THRESHOLD:
            best = max(best, sm.ratio())
    return best


def build_name_index(model: Any) -> NameIndex:
    """Index from a parsed CorpusModel (events, athletes, entities, facts, source records, titles, chunks)."""
    pools: dict[str, set[str]] = {k: set() for k in ("events", "sports", "athletes", "entities", "types",
                                                     "predicates", "titles")}
    for e in model.events:
        pools["events"].update(x for x in (e.event_name, e.title) if x)
        if e.sport:
            pools["sports"].add(e.sport)
        if e.venue:
            pools["titles"].add(e.venue)
    pools["athletes"].update(a.name for a in model.athletes.values() if a.name)
    for en in model.entities:
        if en.name:
            pools["entities"].add(en.name)
        if en.entity_type:
            pools["types"].add(en.entity_type)
    pools["predicates"].update(f.predicate for f in model.facts if f.predicate)
    pools["titles"].update(t for t in model.titles.values() if t)
    pools["events"].update(s.title for s in model.sources if s.title)
    return NameIndex(pools, "\n".join(c.text for c in model.chunks))


_INDEX_CACHE: dict[str, NameIndex] = {}
_INDEX_LOCK = threading.Lock()


def _cached_index(path: str) -> NameIndex:
    """The name index for a corpus file, built once per process."""
    with _INDEX_LOCK:  # concurrent first requests build the index once, not once each
        if path not in _INDEX_CACHE:
            from ogr.r2.corpus_model import build_model

            _INDEX_CACHE[path] = build_name_index(build_model(path))
        return _INDEX_CACHE[path]


def attach_name_index(graph: Any, corpus: Any = None) -> Any:
    """Give the graph a `name_index` whenever a corpus is readable (local model or the corpus file). It is
    always attached: whether a probe runs is decided per request by R2_EMPTY_PROBE, so a question with the
    probe off and one with it on can share a graph. Without a readable corpus there is simply no probe."""
    import logging
    import os

    if getattr(graph, "name_index", None) is not None:
        return graph
    model = getattr(graph, "model", None)
    if model is not None:
        graph.name_index = build_name_index(model)
        return graph
    for cand in (os.environ.get("R2_CORPUS"), corpus, DEFAULT_CORPUS):
        if cand and Path(str(cand)).is_file():
            graph.name_index = _cached_index(str(Path(str(cand)).resolve()))
            return graph
    logging.getLogger(__name__).warning("empty probe: corpus file not found; no probe")
    return graph


def probe_empty(index: NameIndex | None, tool: str, params: dict[str, Any]) -> str:
    """The sentence appended to an empty result ("" when the tool is not a search tool or nothing to add)."""
    if index is None or tool not in PROBE_TOOLS:
        return ""
    found: list[str] = []
    extra = ""
    for param, pool in PROBE_TOOLS[tool]:
        value = params.get(param)
        if not value:
            continue
        if tool == "text_search" and param == "terms":
            terms = [str(t) for t in value]
            words = [w for g in search_groups(terms) for w in g]
            gone = index.missing_words(list(dict.fromkeys(words)))
            if gone:
                extra = " Words in no document: " + ", ".join(gone) + "; drop them."
            query = " ".join(terms)
        else:
            query = str(value)
        for cand in index.nearest(pool, query):
            if cand not in found:
                found.append(cand)
    found = found[:MAX_CANDIDATES]
    if not found and not extra:
        return ""
    listing = "; ".join(found) if found else "none"
    return f"No rows. Closest stored values: {listing}; if none fit, the corpus likely lacks it.{extra}"
