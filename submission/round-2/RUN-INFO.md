# Round 2 submission run info

- Date (UTC): 2026-11-28 to 2026-11-29 (build and public run on 2026-11-29 from 01:48 UTC; hidden run 02:32 to 03:08 UTC)
- Code commit: a9b91f2247fb2dd148796762c5721086a564cdff (branch round-2)
- LLM model: nvidia/nemotron-3.5-super-vl-120b-a12b (native tool calls)
- TigerGraph: release_4.2.6_11-06-2026 (graph OlympicGraphRAG)
- Commands, from the repository root after `python3 -m pip install -q -e "backend[dev]"`:
  1. `./build.sh docs/round-2/data/corpus.jsonl` (clean build, graph reset and reloaded; graph_counts.json written)
  2. `cd backend && python3 scripts/r2_parity.py` (34 of 34 parameter sets identical between the TigerGraph and local tools)
  3. `FRESH=1 ./run.sh docs/round-2/data/questions_public.jsonl answers_public.jsonl` (exit 0, no resume; the run self-scores all 50 with r2-score)
  4. `FRESH=1 ./run.sh docs/round-2/data/questions_hidden.jsonl answers_hidden.jsonl` (exit 1: 48 answered, 2 failed on LLM rate limits, r2-012 and r2-016)
  5. `./run.sh docs/round-2/data/questions_hidden.jsonl answers_hidden.jsonl` (resume, same command without FRESH: the 2 failed questions answered, exit 0)
  6. Hidden metrics recomputed with `ogr.cli r2-metrics --set hidden --run-time-s 2111` (the resume's own timing covered only 31 s; 2111 s is the end-to-end wall time of step 4 plus step 5)
  - Validation: `python3 scripts/validate_submission.py` on these files, full mode.
- Wall times: build 800 s; public run 1780 s (metrics.json total_run_time_s); hidden run 2111 s end to end (2067 s first pass plus 31 s resume).
- Public accuracy: 92.2% over 50 questions (own fact-level scorer, see metrics.json accuracy_method and score_public.json). Hidden accuracy: not computed (null).
- Hidden status counts: answered 43, partial 3, not_in_corpus 4.
- Cost: cost_usd_total is 0.0 because no LLM prices were configured (R2_LLM_INPUT_USD_PER_M and R2_LLM_OUTPUT_USD_PER_M not set).
- Rate limits: the provider returned HTTP 429 during both runs; the runs retried within the agent and the public run completed without a resume. The latency percentiles include the retry waits.
- Files: answers_public.jsonl, answers_hidden.jsonl, metrics.json, tg_query_log.jsonl (both runs), graph_counts.json, score_public.json (public score file).
