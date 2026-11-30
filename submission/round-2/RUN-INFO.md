# Round 2 submission run info

## Current run (code `ec40c33`, branch r2-improve-final)

- Date (UTC): 2026-11-29; public run 19:34 to 19:43, hidden run 19:43 to 19:56.
- Code commit: ec40c33 (branch r2-improve-final): prompt `r2-agent-v5`, every `R2_*` feature flag off, step token cap off, the improvement-round fixes on (unknown counts are `None`, zeros are kept, errors do not count towards the empty-result streak, citation back-fill, non-JSON TigerGraph reply is a tool error). It adds to the behaviour-identical code of `39a5c6c` only an LLM record/replay cache (off by default; every LLM trace step carries `cache: "off"`, also in record mode), `.env` loading fixes, scripts and documentation. Evaluation record and model-retirement evidence: [`docs/round-2/runs/evaluated-not-adopted.md`](../../docs/round-2/runs/evaluated-not-adopted.md).
- LLM: a nemotron-family model served through the NVIDIA hosted API (native tool calls, temperature 0), one provider, `LLM_FALLBACKS` empty. The model of the previous submission has been retired by the provider and cannot be reproduced; this run uses a model that is currently served. The prose in this repository names the model only generically; the traces (`model` and `provider` on each LLM step) and `llm_providers` in `metrics.json` record the exact model id by design, so the answers can be reproduced.
- TigerGraph: graph `OlympicGraphRAG` on the same workspace. The graph was not rebuilt for this run. An experimental additive layer (source records and their relations, from the branch `r2-graph-sources`) was loaded into the workspace on 29 Nov and removed again before this run. Before the runs the workspace was resumed from a stopped state through the Savanna API, and the live vertex and edge counts were read (read-only) and verified equal to `graph_counts.json`.
- Commands, from the repository root, with the NVIDIA profile exported as `LLM_*`:
  1. `FRESH=1 ./run.sh docs/round-2/data/questions_public.jsonl submission/round-2/answers_public.jsonl` (exit 0, one worker, default `R2_MAX_STEPS`)
  2. `R2_LLM_CACHE=record R2_LLM_CACHE_FILE=<out>/llm_cache_hidden.jsonl FRESH=1 ./run.sh docs/round-2/data/questions_hidden.jsonl submission/round-2/answers_hidden.jsonl` (exit 0, no resume). The recorded cache file (132 KB, 50 hidden questions) is a local artifact and is not committed.
  3. `python3 scripts/repro_check.py --graph-only --qids all`: graph determinism PASS (125 stored TigerGraph calls, 119 distinct, each re-executed twice with identical rows)
  4. `python3 scripts/validate_submission.py` on the files in this folder, full mode: passed, 0 errors, 0 warnings, 303 query-log entries.
  - Gates: `ruff check src tests` clean, `pytest` 1073 passed.
- Public: accuracy 91.3% (own fact-level scorer, see `accuracy_method` in metrics.json; self-scored). Statuses answered 44 / partial 2 / not_in_corpus 4. Tokens per question 12,929. Latency avg / p50 / p95 10.1 s / 9.9 s / 18.9 s. TigerGraph calls per question 2.50, LLM calls 2.70, trace steps 5.34. Run time 507 s.
- Hidden: 50 of 50 answered in one pass. Statuses answered 39 / partial 4 / not_in_corpus 7. Hidden accuracy: not computed (null). Tokens per question 19,066. Latency avg / p50 / p95 15.7 s / 12.2 s / 41.3 s. TigerGraph calls per question 3.56, LLM calls 3.26, trace steps 6.98. Run time 785 s.
- Run-to-run noise: repeated public runs of this system on the same model scored between 87.8 and 95.6% over the twelve BASE, D, E and E+SR evaluation runs, with a standard deviation of 1 to 4 points per arm (per-run values in the evaluation record, `docs/round-2/runs/evaluated-not-adopted.md`), so 91.3% here and 94.7% in the earlier candidate run of the same agent code are the same system, not an improvement or regression.
- Rate limits: no HTTP 429 in either run; one transient HTTP 502 per run was retried inside the agent.
- Cost: `cost_usd_total` is 0.0 because no LLM prices were configured (not tracked, not free).
- Query log: 303 lines for the two runs, equal to the number of TigerGraph trace steps in the two answer files (public run id `r2-20261129T193434Z`, hidden `r2-20261129T194301Z`); every call `ok`.
- Files: answers_public.jsonl, answers_hidden.jsonl, metrics.json, tg_query_log.jsonl, graph_counts.json, score_public.json, llm_cache_hidden.jsonl (the recorded model responses of the hidden run, 132 KB, 50 questions; replay commands in the README section "Reproducing the submission exactly"). The cache was checked for secrets before it was committed: it holds model outputs, tool calls and token usage only, no keys, headers or URLs.
- Hidden status mix: 7 not_in_corpus and 4 partial answers, which tend to loop on `find_events` and `text_search`; hidden tokens (19.1k per question) are above the previous submission's hidden run (16.5k).
- Note on the hidden run: it recorded its model responses (`R2_LLM_CACHE=record`; the trace steps still carry `cache: "off"`); this causes no change in agent behaviour. `R2_LLM_CACHE=record` was set on the hidden run only.
- 2026-11-30: Strict replay of the hidden set from the shipped cache reproduced 50/50 answers and TG query sequences (status, answer, citations, query names, params and row counts all identical; 163 cache hits, 0 misses; `R2_LLM_CACHE=replay R2_LLM_CACHE_STRICT=1`, TigerGraph live, run from a clean checkout of `63b9164` through `./run.sh`, 15 s).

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
