"""Block-level selection of a long tool result (the retrieval-layer analogue of a sparse-attention
indexer): group the rows into micro-blocks, score each block cheaply against the question and the
tool arguments (BM25-style word overlap, no embeddings, no LLM), keep the top blocks in their
original order, and say what was left out. Flag R2_BLOCK_SELECT, default off. Nothing is dropped
silently: the footer names the omitted rows, and rank_rows still sees every row.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

__all__ = ["select_blocks", "split_windows", "AGGREGATE_TOOLS", "words"]

BLOCK_ROWS = 5          # rows per micro-block
THRESHOLD_ROWS = 12     # results up to this many rows are shown whole
KEEP_BLOCKS = 3         # blocks kept
WINDOW_CHARS = 300      # sentence-window size for chunk text
KEEP_WINDOWS = 2        # windows kept per long chunk
# Aggregates and counts are already one row per group: never block-select them.
AGGREGATE_TOOLS = frozenset({"medals_by_nation", "event_series", "rank_rows"})
_STOP = frozenset("a an and are as at be by for from in is it of on or the to was were what which who "
                  "how many did do does with that this their there".split())


def words(text: Any) -> list[str]:
    return [w for w in re.findall(r"\w+", str(text).lower()) if len(w) > 1 and w not in _STOP]


def _row_text(row: Any) -> str:
    if isinstance(row, dict):
        return " ".join(_row_text(v) for k, v in row.items() if k not in ("doc_id", "doc_ids"))
    if isinstance(row, list):
        return " ".join(_row_text(v) for v in row)
    return str(row)


def _bm25(blocks: list[list[str]], query: list[str], k1: float = 1.2, b: float = 0.75) -> list[float]:
    n = len(blocks)
    avg = (sum(len(x) for x in blocks) / n) or 1.0
    df = Counter(w for x in blocks for w in set(x))
    scores = []
    for x in blocks:
        tf = Counter(x)
        s = 0.0
        for q in set(query):
            if tf[q]:
                idf = math.log(1 + (n - df[q] + 0.5) / (df[q] + 0.5))
                s += idf * tf[q] * (k1 + 1) / (tf[q] + k1 * (1 - b + b * len(x) / avg))
        scores.append(s)
    return scores


def select_blocks(rows: list[dict[str, Any]], question: str, params: dict[str, Any] | None,
                  *, block_rows: int = BLOCK_ROWS, threshold: int = THRESHOLD_ROWS,
                  keep: int = KEEP_BLOCKS) -> tuple[list[dict[str, Any]], str]:
    """(rows to show, footer). Short results come back whole with an empty footer."""
    if len(rows) <= threshold:
        return rows, ""
    blocks = [rows[i:i + block_rows] for i in range(0, len(rows), block_rows)]
    query = words(question) + words(" ".join(str(v) for v in (params or {}).values()))
    scores = _bm25([words(" ".join(_row_text(r) for r in b)) for b in blocks], query)
    order = sorted(range(len(blocks)), key=lambda i: (-scores[i], i))[:keep]
    kept = sorted(order)
    shown = [r for i in kept for r in blocks[i]]
    footer = (f"{len(kept)} of {len(blocks)} blocks shown (best matches to the question, original "
              f"order); {len(rows) - len(shown)} of {len(rows)} rows omitted; call again with a narrower "
              f"filter, or use rank_rows, which sees all rows")
    return shown, footer


def split_windows(text: str, query: list[str], size: int = WINDOW_CHARS, keep: int = KEEP_WINDOWS) -> str:
    """The best `keep` sentence windows of a long text, in order, '...' where text was left out."""
    if len(text) <= size * keep:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    windows, cur = [], ""
    for s in sentences:
        if cur and len(cur) + len(s) > size:
            windows.append(cur)
            cur = ""
        cur = (cur + " " + s).strip()
    if cur:
        windows.append(cur)
    if len(windows) <= keep:
        return text
    scores = _bm25([words(w) for w in windows], query)
    best = sorted(sorted(range(len(windows)), key=lambda i: (-scores[i], i))[:keep])
    out = []
    for j, i in enumerate(best):
        out.append(("... " if i > 0 and (j == 0 or best[j - 1] != i - 1) else "") + windows[i])
    return " ".join(out) + (" ..." if best[-1] < len(windows) - 1 else "")
