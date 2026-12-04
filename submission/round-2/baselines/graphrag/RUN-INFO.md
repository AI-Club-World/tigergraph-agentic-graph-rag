# GraphRAG baseline: run info

- Pipeline: `graphrag` (one planning model call picks one graph tool, that query runs together with the top-5 `text_search` chunks, then one answer call); 2 model calls, 1 graph query plus 1 retrieval query per question.
- Retrieval: lexical, TigerGraph `text_search` with the question's own words (stop words dropped, at most six terms,
  the longest kept), k = 5 chunks (`R2_BASELINE_K`, default 5). The vector index was not available (no embedding
  service), so no vector retrieval was run.
- Model: the NVIDIA provider of `config/llm_providers.yaml`, pinned with `LLM_PROVIDER_ORDER=nvidia` (no failover);
  temperature 0; the serving provider and model are on every model step of the traces and in `metrics.json`.
- Questions: `docs/round-2/data/questions_public.jsonl` (50). Hidden questions not used.
- Graph: the same TigerGraph graph as the agent (`../../graph_counts.json`).
- Date (UTC): 2026-12-04. Code: branch `r2-eval-baselines`, code commit `11b873d` (the pipeline code
  `backend/src/ogr/r2/baselines.py` is unchanged after it).
- Run: `tools/run_baselines.sh graphrag` (from the repository root), which runs
  `R2_LLM_CACHE=record R2_LLM_CACHE_FILE=<dir>/llm_cache_public.jsonl python3 -m ogr.cli r2-run --pipeline graphrag
  --questions docs/round-2/data/questions_public.jsonl --out <dir>/answers_public.jsonl --query-log
  <dir>/tg_query_log.jsonl`, then `r2-score` and `r2-metrics --set public`.
- Files: `answers_public.jsonl`, `score_public.json`, `metrics.json` (+ `metrics_notes.json`), `tg_query_log.jsonl`,
  `llm_cache_public.jsonl` (recorded model responses).
- Checks: `scripts/validate_submission.py --public-only` on these files passes (0 errors, 0 warnings); a strict
  replay (`R2_LLM_CACHE=replay R2_LLM_CACHE_STRICT=1 R2_LLM_CACHE_FILE=<dir>/llm_cache_public.jsonl python3 -m ogr.cli
  r2-run --pipeline graphrag ...`, TigerGraph live) reproduced all 50 answers, citations and TigerGraph query
  sequences identically. Replay reproduces recorded model outputs, not a new model run.
- Comparison with the agent: [`../COMPARISON.md`](../COMPARISON.md).
