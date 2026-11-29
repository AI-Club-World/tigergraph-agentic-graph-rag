"""A deterministic n-gram lookup table over the names in the corpus (the retrieval-layer analogue of
an n-gram embedding table): 1-3 word n-grams of athlete, event, sport, venue, nation and entity
names map to (type, id, label). At question time the question's own n-grams are looked up and a short
"Index hits" block is added to the first prompt, so the model can go straight to the right tool.
Built from the corpus model only (never from questions). On by default; R2_NGRAM_INDEX=0 turns it off.
Backend-agnostic: built in memory from the corpus model (run.attach_ngram_model), so local and
TigerGraph runs get the same hits. A TigerGraph-side copy (term vertices + an installed lookup
query) is not implemented.
"""

from __future__ import annotations

import logging
import math
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
DEFAULT_CORPUS = Path(__file__).resolve().parents[4] / "docs" / "round-2" / "data" / "corpus.jsonl"

__all__ = ["enabled", "attach_ngram_model", "NgramIndex", "build_index", "index_hits"]

MAX_N = 3
MAX_LINES = 8
_STOP = frozenset("a an and are as at be by for from in is it of on or the to was were what which who whom "
                  "how many did do does with that this their there than has have had after before".split())


def _toks(text: str) -> list[str]:
    return re.findall(r"\w+", str(text).lower())


def _grams(tokens: list[str]) -> set[str]:
    out = set()
    for n in range(1, MAX_N + 1):
        for i in range(len(tokens) - n + 1):
            g = tokens[i:i + n]
            if n == 1 and (g[0] in _STOP or len(g[0]) < 3 or g[0].isdigit()):
                continue
            if g[0] in _STOP or g[-1] in _STOP:
                continue
            out.add(" ".join(g))
    return out


class NgramIndex:
    def __init__(self) -> None:
        self.table: dict[str, set[tuple[str, str, str]]] = defaultdict(set)

    def add(self, kind: str, ident: str, label: str, *aliases: str) -> None:
        if not label:
            return
        entry = (kind, ident, label)
        for name in (label, *aliases):
            toks = _toks(name)
            if toks:
                # the name's own full n-grams; the whole name always indexed even when it is a stop-heavy
                self.table[" ".join(toks)].add(entry)
                for g in _grams(toks):
                    self.table[g].add(entry)

    def lookup(self, question: str, limit: int = MAX_LINES) -> list[tuple[str, str, str]]:
        toks = _toks(question)
        scores: dict[tuple[str, str, str], float] = defaultdict(float)
        for g in _grams(toks):
            hits = self.table.get(g)
            if not hits or len(hits) > 40:  # a gram shared by very many names carries no signal
                continue
            weight = len(g.split()) / math.log(2 + len(hits))
            for h in hits:
                scores[h] += weight
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return [h for h, _ in ranked[:limit]]


def build_index(model: Any) -> NgramIndex:
    idx = NgramIndex()
    seen_sport, seen_venue = set(), set()
    for e in model.events:
        idx.add("event", e.event_id, e.event_name or e.title, e.event_key)
        if e.sport and e.sport not in seen_sport:
            seen_sport.add(e.sport)
            idx.add("sport", e.sport, e.sport)
        if e.venue and e.venue not in seen_venue:
            seen_venue.add(e.venue)
            idx.add("venue", e.venue, e.venue)
    for a in model.athletes.values():
        idx.add("athlete", a.athlete_id, a.name)
    for ent in model.entities:
        idx.add(f"entity:{ent.entity_type}", ent.doc_id, ent.name)
    for s in model.sources:
        idx.add("source_record", s.doc_id, s.title)
    return idx


_CACHE: dict[int, NgramIndex] = {}


def index_hits(model: Any, question: str, limit: int = MAX_LINES) -> str:
    """The 'Index hits' block for a question ('' when nothing matched)."""
    idx = _CACHE.get(id(model))
    if idx is None:
        idx = _CACHE[id(model)] = build_index(model)
    hits = idx.lookup(question, limit)
    if not hits:
        return ""
    lines = [f"- {kind}: {label} ({ident})" for kind, ident, label in hits]
    return "Index hits (names in the question found in the corpus; hints only, verify with the tools):\n" \
        + "\n".join(lines)


def enabled() -> bool:
    return (os.environ.get("R2_NGRAM_INDEX") or "1").strip().lower() not in ("0", "off", "false", "no")


def attach_ngram_model(graph: Any, corpus: str | Path | None = None) -> Any:
    """Give the graph (either backend) the corpus model the index is built from, so local and
    TigerGraph runs get the same hits. The corpus is the file the graph was built from (R2_CORPUS,
    the given path, or the repository default); when it cannot be read there are simply no hits."""
    if not enabled() or getattr(graph, "ngram_model", None) is not None:
        return graph
    model = getattr(graph, "model", None)
    if model is None:
        from ogr.r2.corpus_model import build_model

        for cand in (os.environ.get("R2_CORPUS"), corpus, DEFAULT_CORPUS):
            if cand and Path(cand).is_file():
                model = build_model(cand)
                break
        else:
            logger.warning("n-gram index: corpus file not found; no index hits")
    graph.ngram_model = model
    return graph
