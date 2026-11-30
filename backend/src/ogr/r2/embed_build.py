"""Embed every Chunk once, cache the vectors on disk, store them in TigerGraph (R2_SEMANTIC_SEARCH).

    python -m ogr.cli r2-embed --corpus corpus.jsonl [--cache-only]   (or `./build.sh --embeddings-only`)

ADDITIVE. It never resets the graph: it writes `Embedding_BGELarge` vertices (the existing, otherwise
empty Round-1 vector type, 1024-dim COSINE HNSW) and their `HAS_EMBEDDING` edges, and installs the one
new query `r2_semantic_search`. Existing queries, vertex types and data are not touched.

The vectors are cached in `out/r2/embeddings/<model>/` (an append-only `vectors.f32` plus an
`index.jsonl` of chunk id and text hash), so a rebuild (which resets the graph) re-embeds nothing: the
second run reads the cache and only re-uploads. Chunks go in deterministic order (document id, seq),
in batches with retry and exponential backoff; an interrupted run resumes after the last stored batch.
The embedding host reports no token usage, so tokens are counted with the bge tokenizer when it is available
(`tokens_source: counted`), else approximated as characters / 4 (`approx`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import time
from array import array
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ogr.common.embedding_models import resolve_model

logger = logging.getLogger(__name__)

__all__ = ["EmbeddingCache", "EmbedReport", "cache_dir", "estimate_tokens", "count_tokens",
           "embed_chunks_cached", "ordered_chunks", "run_embed", "cosine_top"]

MODEL_KEY = "bge-large-en-v1.5"      # -> Embedding_BGELarge, 1024-dim
BATCH = 50
WORKERS = 4
UPLOAD_BATCH = 100
ATTEMPTS = 6
BACKOFF_S = 2.0


def estimate_tokens(text: str) -> int:
    """About four characters per token; the embedding host reports no usage, so this is an estimate."""
    return max(1, math.ceil(len(text) / 4))


_TOKENIZER: Any = False   # False = not tried yet, None = unavailable


def _tokenizer() -> Any:
    global _TOKENIZER
    if _TOKENIZER is False:
        try:  # the bge tokenizer from the local Hugging Face cache or the hub; needs no model weights
            from tokenizers import Tokenizer

            _TOKENIZER = Tokenizer.from_pretrained(resolve_model(MODEL_KEY).hf_id)
        except Exception:  # noqa: BLE001 - offline or not installed: fall back to the approximation
            _TOKENIZER = None
    return _TOKENIZER


def count_tokens(text: str) -> tuple[int, str]:
    """(input tokens the embedding model sees, 'counted' | 'approx'). 'counted' = the model's own tokenizer
    (special tokens included, text truncated at the 512-token limit); 'approx' = chars / 4."""
    tok = _tokenizer()
    if tok is not None:
        return min(len(tok.encode(text).ids), 512), "counted"
    return estimate_tokens(text), "approx"


def cache_dir(model_key: str = MODEL_KEY) -> Path:
    base = os.environ.get("R2_EMBED_CACHE_DIR") or "out/r2/embeddings"
    return Path(base) / model_key


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


class EmbeddingCache:
    """Append-only vector cache: `index.jsonl` (chunk_id, sha of the text) and `vectors.f32` (float32 rows
    in the same order). A partial last row or index line (an interrupted write) is ignored."""

    def __init__(self, directory: str | Path, dim: int) -> None:
        self.dir = Path(directory)
        self.dim = dim
        self.entries: dict[str, tuple[str, int]] = {}   # chunk_id -> (sha, row)
        self._rows = 0                                  # rows present in both files
        self._load()

    @property
    def _index(self) -> Path:
        return self.dir / "index.jsonl"

    @property
    def _vectors(self) -> Path:
        return self.dir / "vectors.f32"

    def _load(self) -> None:
        if not (self._index.exists() and self._vectors.exists()):
            return
        rows = self._vectors.stat().st_size // (4 * self.dim)
        for row, line in enumerate(self._index.read_text(encoding="utf-8").splitlines()):
            if row >= rows:
                break
            try:
                rec = json.loads(line)
            except ValueError:
                break
            self.entries[rec["chunk_id"]] = (rec["sha"], row)
            self._rows = row + 1

    def __len__(self) -> int:
        return len(self.entries)

    def has(self, chunk_id: str, text: str) -> bool:
        hit = self.entries.get(chunk_id)
        return hit is not None and hit[0] == _sha(text)

    def append(self, items: list[tuple[str, str, list[float]]]) -> None:
        """Append (chunk_id, text, vector) rows. Vectors first, then the index lines; `_load` trusts only rows
        present in both."""
        self.dir.mkdir(parents=True, exist_ok=True)
        # Drop a torn tail of a crashed write: keep exactly the rows present in both files.
        if self._index.exists():
            lines = self._index.read_text(encoding="utf-8").splitlines()
            if len(lines) != self._rows:
                self._index.write_text("".join(x + "\n" for x in lines[:self._rows]), encoding="utf-8")
        if self._vectors.exists() and self._vectors.stat().st_size != self._rows * 4 * self.dim:
            with self._vectors.open("r+b") as fh:
                fh.truncate(self._rows * 4 * self.dim)
        buf = array("f")
        lines_out = []
        for chunk_id, text, vector in items:
            if len(vector) != self.dim:
                raise ValueError(f"{chunk_id}: {len(vector)}-dim vector, expected {self.dim}")
            buf.extend(vector)
            lines_out.append(json.dumps({"chunk_id": chunk_id, "sha": _sha(text)}))
        with self._vectors.open("ab") as fh:
            buf.tofile(fh)
        with self._index.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines_out) + "\n")
        for k, (chunk_id, text, _) in enumerate(items):
            self.entries[chunk_id] = (_sha(text), self._rows + k)
        self._rows += len(items)

    def vector(self, chunk_id: str) -> list[float]:
        _, row = self.entries[chunk_id]
        with self._vectors.open("rb") as fh:
            fh.seek(row * 4 * self.dim)
            buf = array("f")
            buf.fromfile(fh, self.dim)
        return list(buf)

    def all_vectors(self) -> dict[str, list[float]]:
        """Every cached vector by chunk id (current rows only)."""
        raw = array("f")
        with self._vectors.open("rb") as fh:
            raw.fromfile(fh, (self._vectors.stat().st_size // 4 // self.dim) * self.dim)
        return {cid: list(raw[row * self.dim:(row + 1) * self.dim]) for cid, (_, row) in self.entries.items()}


def cosine_top(query: list[float], vectors: dict[str, list[float]], k: int) -> list[tuple[str, float]]:
    """(chunk_id, cosine similarity) of the k nearest, best first, ties by chunk id. Pure Python."""
    qn = math.sqrt(sum(x * x for x in query)) or 1.0
    scored = []
    for cid, v in vectors.items():
        vn = math.sqrt(sum(x * x for x in v)) or 1.0
        scored.append((cid, sum(a * b for a, b in zip(query, v, strict=True)) / (qn * vn)))
    scored.sort(key=lambda p: (-round(p[1], 9), p[0]))
    return scored[:max(0, k)]


def ordered_chunks(chunks: Iterable[Any]) -> list[Any]:
    """Deterministic order: document id, then position in the document."""
    return sorted(chunks, key=lambda c: (c.doc_id, c.seq, c.chunk_id))


def _embed_with_retry(embed: Callable[[list[str]], list[list[float]]], texts: list[str],
                      sleep: Callable[[float], None] = time.sleep) -> list[list[float]]:
    last: Exception | None = None
    for attempt in range(ATTEMPTS):
        try:
            vectors = embed(texts)
            if len(vectors) != len(texts):
                raise ValueError(f"{len(vectors)} vectors for {len(texts)} texts")
            return vectors
        except Exception as e:  # noqa: BLE001 - any host failure is retried
            last = e
            wait = BACKOFF_S * (2 ** attempt)
            logger.warning("embedding batch failed (%s); retry %d/%d in %.0fs",
                           str(e)[:120], attempt + 1, ATTEMPTS, wait)
            sleep(wait)
    raise RuntimeError(f"embedding failed after {ATTEMPTS} attempts: {str(last)[:200]}")


@dataclass
class EmbedReport:
    model: str = MODEL_KEY
    dim: int = 0
    chunks_total: int = 0
    embedded_now: int = 0
    from_cache: int = 0
    seconds: float = 0.0
    est_input_tokens: int = 0       # this run's embedding input tokens (see tokens_source)
    tokens_source: str = ""         # counted (bge tokenizer) | approx (chars / 4)
    uploaded: int = 0
    graph_embeddings: int = 0
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def embed_chunks_cached(chunks: list[Any], cache: EmbeddingCache,
                        embed: Callable[[list[str]], list[list[float]]], report: EmbedReport,
                        batch: int = BATCH, workers: int = WORKERS,
                        sleep: Callable[[float], None] = time.sleep) -> None:
    """Embed the chunks the cache lacks, in deterministic order, appending each batch as it completes."""
    todo = [c for c in ordered_chunks(chunks) if not cache.has(c.chunk_id, c.text)]
    report.from_cache = len(chunks) - len(todo)
    batches = [todo[i:i + batch] for i in range(0, len(todo), batch)]
    t0 = time.perf_counter()

    def work(group: list[Any]) -> list[list[float]]:
        return _embed_with_retry(embed, [c.text for c in group], sleep)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for n, (group, vectors) in enumerate(zip(batches, pool.map(work, batches), strict=True), 1):
            cache.append([(c.chunk_id, c.text, v) for c, v in zip(group, vectors, strict=True)])
            report.embedded_now += len(group)
            counts = [count_tokens(c.text) for c in group]
            report.est_input_tokens += sum(n for n, _ in counts)
            sources = {src for _, src in counts} | ({report.tokens_source} - {""})
            report.tokens_source = "counted" if sources == {"counted"} else "approx"
            if n % 10 == 0 or n == len(batches):
                logger.info("embedded %d/%d chunks", report.embedded_now, len(todo))
    report.seconds = round(time.perf_counter() - t0, 1)


def upload(client: Any, chunks: list[Any], cache: EmbeddingCache, report: EmbedReport) -> None:
    """Write the cached vectors to Embedding_BGELarge (upserts: idempotent). Skipped when the graph already
    holds one vector per chunk."""
    model = resolve_model(MODEL_KEY)
    have = client.count_embeddings(model)
    if have >= len(chunks):
        report.notes.append(f"graph already holds {have} embeddings; upload skipped")
        report.graph_embeddings = have
        return
    ids = [c.chunk_id for c in ordered_chunks(chunks)]
    for i in range(0, len(ids), UPLOAD_BATCH):
        part = ids[i:i + UPLOAD_BATCH]
        report.uploaded += client.upsert_embeddings(model, [(cid, cache.vector(cid)) for cid in part])
        if (i // UPLOAD_BATCH) % 20 == 0:
            logger.info("uploaded %d/%d vectors", report.uploaded, len(ids))
    from ogr.graph.vector_status import wait_until_ready
    wait_until_ready(client.config, conn=client.conn)
    report.graph_embeddings = client.count_embeddings(model)


def run_embed(corpus: str | Path, cache_only: bool = False, client: Any | None = None,
              embed: Callable[[list[str]], list[list[float]]] | None = None) -> EmbedReport:
    from ogr.common.embeddings import embed_texts
    from ogr.r2.corpus_model import build_model

    model = resolve_model(MODEL_KEY)
    chunks = build_model(corpus).chunks
    report = EmbedReport(model=model.key, dim=model.dim, chunks_total=len(chunks))
    cache = EmbeddingCache(cache_dir(model.key), model.dim)
    embed = embed or (lambda texts: embed_texts(texts, model.key, strict=True))
    embed_chunks_cached(chunks, cache, embed, report)
    if not cache_only:
        if client is None:
            from ogr.common.config import get_default_config
            from ogr.graph.client import TigerGraphClient
            client = TigerGraphClient(get_default_config())
        from ogr.graph.schema import install_semantic_query
        install_semantic_query(client)
        upload(client, chunks, cache, report)
    out = cache_dir(model.key) / "report.json"
    out.write_text(json.dumps(report.as_dict(), indent=2, sort_keys=True), encoding="utf-8")
    return report
