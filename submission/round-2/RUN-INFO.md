# Round 2 submission run info

## Current candidate run (code `39a5c6c`, branch r2-improve)

- Provenance note: the files in this folder were produced with code `39a5c6c`, not with the later `r2-improve-3` code (which adds the canonical tool-result order, the citation-support filter, the LLM record/replay cache, the provider fallback chain, source resolution behind a flag, and configuration fixes). They will be regenerated from the final code; until then the code that produced them is `39a5c6c`. Evidence for the model change and the comparison on a still-served model: [`docs/round-2/runs/evaluated-not-adopted.md`](../../docs/round-2/runs/evaluated-not-adopted.md).

- Date (UTC): 2026-11-29, public run 17:21 to 17:32, hidden run 17:32 to 17:46.
- Code commit: 39a5c6c (branch r2-improve): prompt `r2-agent-v5`, every `R2_*` feature flag off, step token cap off, fixes of the improvement round on (unknown counts are `None`, zeros are kept, errors do not count towards the empty-result streak, citation back-fill, non-JSON TigerGraph reply is a tool error).
- LLM: a nemotron-family model served through the NVIDIA hosted API (native tool calls, temperature 0). One provider only, `LLM_FALLBACKS` empty. The previous submission's model has been retired and could no longer be reproduced; this run uses a model that is currently available. No model id is recorded in the repository.
- Reproduction: the traces (`model` and `provider` on each LLM step) and `llm_providers` in `metrics.json` record the exact provider model id, by design, so the answers can be reproduced; the prose in this repository names the model only generically.
- TigerGraph: graph `OlympicGraphRAG` on the same workspace; the graph was **not rebuilt** for this run (see "Live graph" below).
- Commands, from the repository root:
  1. `FRESH=1 ./run.sh docs/round-2/data/questions_public.jsonl submission/round-2/answers_public.jsonl` (exit 0, one worker, default `R2_MAX_STEPS`)
  2. `FRESH=1 ./run.sh docs/round-2/data/questions_hidden.jsonl submission/round-2/answers_hidden.jsonl` (exit 0, no resume)
  3. `python3 scripts/repro_check.py --graph-only --qids all`: graph determinism PASS (146 stored TigerGraph calls, 139 distinct, each re-executed twice with identical rows)
  4. `python3 scripts/validate_submission.py` on the files in this folder, full mode: passed, 0 errors, 0 warnings, 318 query-log entries.
  - Gates: `ruff check src tests` clean, `pytest` 1049 passed.
- Public: accuracy 94.7% (own fact-level scorer, see `accuracy_method` in metrics.json; self-scored). Statuses answered 45 / partial 1 / not_in_corpus 4. Tokens per question 14,807. Latency avg / p50 / p95 13.2 s / 9.1 s / 30.0 s. TigerGraph calls per question 2.92, LLM calls 2.80, trace steps 5.96. Run time 670 s.
- Hidden: 50 of 50 answered in one pass. Statuses answered 42 / partial 3 / not_in_corpus 5. Hidden accuracy: not computed (null). Tokens per question 21,314. Latency avg / p50 / p95 16.2 s / 13.5 s / 35.3 s. TigerGraph calls per question 3.44, LLM calls 3.22, trace steps 6.84. Run time 813 s.
- Rate limits: no HTTP 429 in either run; three transient HTTP 502 responses were retried inside the agent.
- Cost: `cost_usd_total` is 0.0 because no LLM prices were configured (not tracked, not free).
- Query log: 318 lines for the two runs, equal to the number of TigerGraph trace steps in the two answer files (public run id `r2-20261129T172140Z`, hidden `r2-20261129T173243Z`); every call `ok`.
- Files: answers_public.jsonl, answers_hidden.jsonl, metrics.json, tg_query_log.jsonl, graph_counts.json, score_public.json.
- Hidden tokens are higher than the previous submission's hidden run (21.3k against 16.5k per question). The five most expensive hidden questions (by status and tool use: three `not_in_corpus`, one `partial`, one `answered`; 5 to 8 TigerGraph calls each, mostly `find_events` and `text_search`) account for 34% of all hidden tokens. Public tokens are about 3% above the previous public run.

### Live graph

`graph_counts.json` is the file produced by this code's build from `corpus.jsonl` (the build and loader code is unchanged between the previously submitted commit and 39a5c6c except for a non-JSON error check in the TigerGraph client; the graph was not reloaded). The live workspace additionally holds an experimental additive layer loaded on 2026-11-29 at about 17:15 UTC from the branch r2-graph-sources: `Source` 37 vertices, `FROM_SOURCE` 39 edges (and its reverse), `RECORD_SUPERSEDES` 20 and `RECORD_CONTRADICTS` 2 edges, plus one extra installed query. The candidate's queries and tools do not read these types, no existing data was modified and the ten `r2_*` queries were not reinstalled (parity 34 of 34 unchanged), so the answers here do not depend on them. The layer will be removed, or adopted through the build, before judging. Both runs started after that data was loaded (about 17:21 and 17:32 UTC); the answers do not use it.

## Previous submission (v5, model since retired)

The figures below describe the earlier submitted run (code `a9b91f2`, prompt `r2-agent-v5`, public 92.2% self-scored, hidden 43 / 3 / 4). They are kept as history only: the model that produced them is no longer available, so they cannot be reproduced.

- Date (UTC): 2026-11-28 to 2026-11-29 (build and public run on 2026-11-29 from 01:48 UTC; hidden run 02:32 to 03:08 UTC)
- Code commit: a9b91f2247fb2dd148796762c5721086a564cdff (branch round-2)
- LLM model: a nemotron-family model served through the NVIDIA hosted API (retired since; model id not recorded here)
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

### Notes added after that run (no answer, metric or log file was changed)

- Query log vs traces: `tg_query_log.jsonl` has 5 more lines than the answer traces list. They are the
  TigerGraph calls of the failed first attempts of r2-012 (2 lines) and r2-016 (3 lines) in the hidden
  run (run id `r2-20261129T023235Z`); those attempts hit LLM rate limits, were never written to
  `answers_hidden.jsonl`, and the questions were answered by the resume (run id `r2-20261129T030715Z`).
- Hidden run time: `total_run_time_s` 2111 s is end to end (2067 s first pass plus 31 s resume).
  Newer `run.sh` versions accumulate the time across a resume in `<answers>.runtime` (or take
  `RUN_TIME_S=<seconds>`), so the figure can be re-derived by re-running.
- Cost: `cost_usd_total` is 0.0 because `R2_LLM_INPUT_USD_PER_M` and `R2_LLM_OUTPUT_USD_PER_M` were
  0 (unset): no per-token price was configured for the run, so 0.0 means "cost not tracked", not "free". Token totals
  in `metrics.json` are the cost basis; setting the prices recomputes cost with
  `ogr.cli r2-metrics` (not done here, so the submitted file stays as produced).
- Providers: the submitted run used one provider (the one named under "LLM model" above); its traces
  predate the per-step `provider`/`model` fields, so `metrics.json` has no `llm_providers`. Runs made
  with the fallback chain record them (see README, "LLM provider fallback").
- Model family and availability: a hosted NVIDIA Nemotron-family chat model via NVIDIA's OpenAI-compatible API. The
  provider no longer serves the model of this run (see [`evaluated-not-adopted.md`](../../docs/round-2/runs/evaluated-not-adopted.md); observed by the evaluation runner on 29 Nov 2026: a chat completion with the configured model id returned HTTP 410 Gone, and the id is absent from the provider's `/models` listing (the same key and base URL worked for other listed models).) (see the README, "Which model produced the answers, and how to
  configure one"); the files in this folder are those of the original run and are not regenerated.
