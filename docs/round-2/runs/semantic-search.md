# Semantic search and source resolution: live-graph combination test (additive layers)

Both layers were added to the live graph ADDITIVELY and are removable by `scripts/remove_experimental_layers.py`
(dry run by default; `--execute` to remove). Flags stay off by default; nothing here changes the submitted behaviour.

## A. Vector search (`R2_SEMANTIC_SEARCH`)

- Model: `bge-large-en-v1.5`, 1024-dim, cosine. It reuses the existing empty Round-1 `Embedding_BGELarge` vertex type
  (HNSW on `emb`) and `HAS_EMBEDDING` edge, so there is no schema change. One new query, `r2_semantic_search(query_vector, k, doc_ids)`.
- Build: `./build.sh --embeddings-only corpus.jsonl` (additive: no graph reset; embeds, uploads, installs the query).
  `./build.sh --embeddings corpus.jsonl` does the normal reset build, then the same. Chunks are embedded in
  (doc_id, seq) order, 50 per request, 4 requests in parallel, 6 attempts with exponential backoff per batch.
- Cache: `out/r2/embeddings/bge-large-en-v1.5/` (`vectors.f32`, `index.jsonl` keyed by chunk id and text hash;
  `R2_EMBED_CACHE_DIR` moves it). A rebuild re-uploads from the cache and embeds nothing (checked: second run
  `embedded_now: 0, from_cache: 18811`). Only query embedding needs the host live.
- Tool: `semantic_search(query, k<=8)`. `R2_SEMANTIC_SEARCH=tool` offers it; `=fallback` does not offer it and retries
  a `text_search` that returned 0 rows (same terms, one semantic query). Rows: doc_id, title, chunk_id, seq, score
  (cosine), text, the shape of `text_search`. Trace: one `llm`-type step `semantic_search_embed` (tokens, provider
  `embedding_host`, `tokens_source: counted|approx`) and one TigerGraph step `r2_semantic_search` (also a query-log line;
  the 1024 floats are logged as a size and hash).
- Tokens: the host reports no usage, so input tokens are counted with the bge tokenizer (query with its retrieval
  prompt, special tokens included) when it can be loaded, else approximated as chars / 4. Output tokens 0.
- Parity mirror: `LocalR2Graph.semantic_search` is cosine over the cached vectors. TigerGraph's HNSW is approximate,
  so exact row equality is not guaranteed: on 4 probe queries 3 gave identical top-5 (scores within 1e-6), 1 shared
  4 of 5 (score difference 0.005). It is therefore not in `r2_parity.py` (34 exact-match cases, unchanged).

### Serving the embeddings (reproducibility)

The embedding host is the owner's self-hosted Kaggle notebook (`tools/kaggle/kaggle_server.py` with
`ENABLE_EMBEDDINGS=True`, or `embedding_server_2.ipynb`), serving `POST {EMBEDDING_HOST_URL}/embed`
with `{"model": "bge-large-en-v1.5", "texts": [...]}` -> `{"embeddings": [...]}`. In this environment it is
reached through a Cloudflare quick tunnel, i.e. a private server behind an ephemeral public address, not a stable
public service. `EMBEDDING_HOST_URL` must be up (a) for the embedding build step and (b) for queries while
`R2_SEMANTIC_SEARCH` is on. If it is down, a `semantic_search` call returns a tool error (fallback mode keeps the
empty `text_search` result). Anyone else can reproduce it by running the same notebook, or any server that
speaks that `/embed` contract with the same model.

### Live numbers

| Item | Value |
|---|---|
| Chunks embedded | 18,811 (dim 1024) |
| Embedding time | 2,053 s (about 9 chunks/s through the tunnel); upload to TigerGraph under 2 min |
| Embedding tokens (build) | 7,514,303 counted with the bge tokenizer (chars/4 estimate was 7,058,144) |
| Query | about 115 ms in TigerGraph, about 2 s to embed the query through the tunnel |
| Count changes | Embedding_BGELarge 0 -> 18,811; HAS_EMBEDDING 0 -> 18,811; reverse_HAS_EMBEDDING 0 -> 18,811; nothing else changed |
| `r2_parity.py` | 34/34 before and after |

## B. Source resolution (`R2_SOURCE_RESOLUTION`, branch `r2-graph-sources`)

Loaded with that branch's `backend/scripts/r2_add_sources.py` from a separate checkout (no code merged here).
A leftover `add_r2_sources` schema-change job definition from the earlier load blocked re-creating it (the job
text was identical to the branch's); that job definition alone was dropped, then the loader ran.

| Type | Before | After |
|---|---|---|
| Source | 0 | 37 |
| FROM_SOURCE (and reverse) | 0 | 39 |
| RECORD_SUPERSEDES (and reverse) | type absent | 20 |
| RECORD_CONTRADICTS | type absent | 2 |

`unexpected_changes` was empty. `r2_parity.py`: 34/34 on this branch, 42/42 with the branch's own script (it adds
8 `r2_event_resolution` cases).

## Removal

`python3 scripts/remove_experimental_layers.py --layer vectors|sources|all` is a dry run; add `--execute` (and
`--baseline <graph_counts.json taken before>`) to remove. Steps: delete `Embedding_BGELarge` vertices, drop
`r2_semantic_search`, drop `r2_event_resolution`, drop the `add_r2_sources` job definition, drop the `RECORD_*` edge
types (a schema change; skip with `--keep-edge-types`), delete `Source` vertices. Only the dry run has been run,
against the live graph with both layers present (all six steps PRESENT); the `--execute` path is covered by tests
against a fake connection only, and dropping the `RECORD_*` edge types is unverified on the live graph.
