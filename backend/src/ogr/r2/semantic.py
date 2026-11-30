"""R2_SEMANTIC_SEARCH (off by default): the `semantic_search(query, k<=8)` tool.

    R2_SEMANTIC_SEARCH unset / 0   off (the default): nothing changes
    R2_SEMANTIC_SEARCH=tool        semantic_search is offered to the model as a separate tool (also 1/true/on)
    R2_SEMANTIC_SEARCH=fallback    not offered; a text_search that returns 0 rows is retried semantically

A call is two traced steps: an `llm`-type step for embedding the query (the embedding host reports no
usage, so its input tokens are an ESTIMATE, chars / 4, and the note says so) and one TigerGraph step
(`r2_semantic_search`, which also writes the query log). The rows have text_search's shape.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

from ogr.common.embedding_models import resolve_model
from ogr.r2.embed_build import MODEL_KEY, count_tokens
from ogr.r2.trace import TraceRecorder

__all__ = ["SEMANTIC_SPEC", "mode", "embed_query_traced", "set_embedder"]

SEMANTIC_SPEC: dict[str, Any] = {
    "name": "semantic_search",
    "description": "Article chunks closest in meaning to a natural-language query (embedding search), best "
                   "match first, same rows as text_search; use when text_search finds nothing.",
    "parameters": {"type": "object", "properties": {
        "query": {"type": "string"},
        "k": {"type": "integer", "description": "chunks to return, at most 8"}}, "required": ["query"]},
}

_EMBEDDER: Callable[[str], list[float]] | None = None


def set_embedder(fn: Callable[[str], list[float]] | None) -> None:
    """Replace the query embedder (tests use a fake; None restores the real host)."""
    global _EMBEDDER
    _EMBEDDER = fn


def mode() -> str:
    """'off' | 'tool' | 'fallback'."""
    value = (os.environ.get("R2_SEMANTIC_SEARCH") or "").strip().lower()
    if value == "fallback":
        return "fallback"
    if value in ("tool", "1", "true", "yes", "on"):
        return "tool"
    return "off"


def _real_embedder(text: str) -> list[float]:
    from ogr.common.embeddings import embed_query

    return embed_query(text, MODEL_KEY, strict=True)


def embed_query_traced(query: str, trace: TraceRecorder) -> list[float]:
    """Embed the query as one traced `llm` step. Raises on failure (after recording the failed step).
    The embedding host reports no usage, so input tokens are counted with the bge tokenizer (the query as
    the model sees it, with its retrieval prompt) when available, else approximated; `tokens_source` says
    which."""
    tokens, source = count_tokens(resolve_model(MODEL_KEY).query_prefix + query)
    t0 = time.perf_counter()
    embed = _EMBEDDER or _real_embedder
    try:
        vector = embed(query)
    except Exception as e:
        trace.llm("semantic_search_embed", tokens, 0, int((time.perf_counter() - t0) * 1000),
                  note=f"embedding failed: {type(e).__name__}: {str(e)[:150]}", provider="embedding_host",
                  model=MODEL_KEY, tokens_source=source)
        raise
    trace.llm("semantic_search_embed", tokens, 0, int((time.perf_counter() - t0) * 1000),
              note=f"query embedding; the host reports no usage, input tokens {source}",
              provider="embedding_host", model=MODEL_KEY, tokens_source=source)
    return vector
