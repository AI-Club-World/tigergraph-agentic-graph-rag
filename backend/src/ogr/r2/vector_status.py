"""Is the `vector_search` switch usable right now?

It needs two things: the `r2_semantic_search` query installed on the TigerGraph graph (with the vectors
loaded by `./build.sh --embeddings`), and an embedding host that answers. Both are checked cheaply (the
host with one tiny embed call and a short timeout) and the answer is cached for about a minute, so the
status endpoint and the page never hammer either. A request that turns the switch on while it is
unavailable is refused with the reason (`VectorUnavailable`): there is never a silent fallback.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

__all__ = ["VectorStatus", "VectorUnavailable", "availability", "require_available", "reset_cache",
           "CACHE_TTL_S", "HOST_TIMEOUT_S"]

CACHE_TTL_S = 60.0
HOST_TIMEOUT_S = 4.0


class VectorUnavailable(RuntimeError):
    """vector_search was requested but the query/vectors or the embedding host is not available."""


@dataclass(frozen=True)
class VectorStatus:
    available: bool
    reason: str | None
    query_installed: bool
    embedding_host: bool

    def as_dict(self) -> dict[str, Any]:
        return {"available": self.available, "reason": self.reason,
                "query_installed": self.query_installed, "embedding_host": self.embedding_host}


_lock = threading.Lock()
_cache: tuple[float, VectorStatus] | None = None


def reset_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def _host_answers(url: str, timeout: float) -> bool:
    """One tiny embed call against the host; True only for a well-formed answer."""
    from ogr.r2.embed_build import MODEL_KEY

    request = urllib.request.Request(
        f"{url.rstrip('/')}/embed", data=json.dumps({"model": MODEL_KEY, "texts": ["ok"]}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "ogr/0.1"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read())
    vectors = body.get("embeddings") if isinstance(body, dict) else None
    return isinstance(vectors, list) and bool(vectors) and bool(vectors[0])


def _check_host() -> tuple[bool, str | None]:
    from ogr.common.config import get_default_config

    cfg = get_default_config()
    if not (cfg.embedding_remote and cfg.embedding_host_url):
        return False, "the embedding service is not configured (EMBEDDING_HOST_URL)"
    try:
        if _host_answers(cfg.embedding_host_url, HOST_TIMEOUT_S):
            return True, None
        return False, "the embedding service answered without a vector"
    except Exception as e:  # noqa: BLE001 - any failure means "not available", with the reason
        return False, f"the embedding service did not answer ({type(e).__name__})"


def _check_query(graph_or_client: Any) -> tuple[bool, str | None]:
    """The r2_semantic_search query is installed (TigerGraph), or the local vector cache is present."""
    from ogr.r2.graph_backend import SEMANTIC_QUERY

    client = getattr(graph_or_client, "client", graph_or_client)
    try:
        if client is not None and hasattr(client, "_ensure_connection"):
            client._ensure_connection()
            conn = getattr(client, "conn", None)
            if conn is None:
                return False, "TigerGraph is not reachable"
            names = {n.rsplit("/", 1)[-1] for n in conn.getInstalledQueries()}
            if SEMANTIC_QUERY not in names:
                return False, f"the {SEMANTIC_QUERY} query is not installed (run ./build.sh --embeddings)"
            # a cheap count: the installed query alone is not enough, the vectors must be loaded
            vectors = int(conn.getVertexCount("Embedding_BGELarge") or 0)
            if vectors <= 0:
                return False, "the query is installed but no vectors are loaded (run ./build.sh --embeddings)"
            return True, None
        from ogr.common.embedding_models import resolve_model
        from ogr.r2.embed_build import MODEL_KEY, EmbeddingCache, cache_dir

        cache = EmbeddingCache(cache_dir(), resolve_model(MODEL_KEY).dim)
        return (True, None) if len(cache) else (False, "no cached chunk vectors (./build.sh --embeddings)")
    except Exception as e:  # noqa: BLE001
        return False, f"could not check the vector query ({type(e).__name__})"


def availability(graph_or_client: Any = None, *, force: bool = False,
                 clock: Callable[[], float] = time.monotonic) -> VectorStatus:
    """The switch's availability, cached for CACHE_TTL_S. `graph_or_client` is a TigerGraphR2, a LocalR2Graph
    or a TigerGraphClient."""
    global _cache
    with _lock:
        if not force and _cache is not None and clock() - _cache[0] < CACHE_TTL_S:
            return _cache[1]
    query_ok, query_reason = _check_query(graph_or_client)
    host_ok, host_reason = _check_host()
    reasons = [r for r in (query_reason, host_reason) if r]
    status = VectorStatus(query_ok and host_ok, "; ".join(reasons) or None, query_ok, host_ok)
    with _lock:
        _cache = (clock(), status)
    return status


def require_available(graph_or_client: Any = None) -> VectorStatus:
    status = availability(graph_or_client)
    if not status.available:
        raise VectorUnavailable(f"vector_search is unavailable: {status.reason}")
    return status
