# Round 2 reference run info

## Current run (code `740860d`, branch r2-improve-adopt)

- Date (UTC): 2026-11-30; public run 11:01 to 11:11, hidden run 11:11 to 11:21.
- Code commit that produced the answers: 740860d (branch r2-improve-adopt, round-2 plus r2-improve-loop; see "Code after this run" below for what the tagged commit adds): prompt `r2-agent-v5`, the improvement-round fixes on, step token cap off, all other `R2_*` experimental flags off. **`R2_EMPTY_PROBE` and `R2_LOOP_HYGIENE` are on by default in code** (set to `0` to turn either off; with both off the agent equals the previous reference run, which a test asserts). Empty probe: an empty search also lists the nearest stored values. Loop hygiene: an exact repeat of an earlier tool call is not run again. Neither touches the prompt or the tool specs.
- Evidence for the adoption (public set, 3 runs against 3, same model, base code, paired): tokens per question -7.3% (95% CI -1,917 to -240 tokens), accuracy unchanged (92.4 against 91.8, CI -1.4 to +2.7 points); the probe fired 21 to 25 times per run and the duplicate refusal never fired. This run's own single-run figures are below; single runs differ by +-3 points and by several hundred tokens, so they are not a second test of the comparison.
- LLM: a nemotron-family model served through the NVIDIA hosted API (native tool calls, temperature 0), one provider, `LLM_FALLBACKS` empty, the same settings as the previous run. The traces (`model` and `provider` on each LLM step) and `llm_providers` in `metrics.json` record the exact model id.
- TigerGraph: graph `OlympicGraphRAG`, not rebuilt for this run. The base vertex and edge types equal `graph_counts.json` exactly. The optional vector layer (`Embedding_BGELarge` and `HAS_EMBEDDING`, 18,811 each) exists only after `./build.sh --embeddings`; it is not in the plain build and is used only when the `vector_search` switch is on. An experimental source layer (source records and their relations) that was loaded into the workspace was removed after the run; it never affected the answers, and the query log of this run contains only the ten `r2_*` queries.
- Commands, from the repository root, with the NVIDIA profile exported as `LLM_*` and `R2_EMPTY_PROBE`, `R2_LOOP_HYGIENE` unset:
  1. `FRESH=1 ./run.sh docs/round-2/data/questions_public.jsonl <out>/answers_public.jsonl` (exit 0, one worker, default `R2_MAX_STEPS`)
  2. `R2_LLM_CACHE=record R2_LLM_CACHE_FILE=<out>/llm_cache_hidden.jsonl FRESH=1 ./run.sh docs/round-2/data/questions_hidden.jsonl <out>/answers_hidden.jsonl` (exit 0, no resume), then the files were copied into this folder.
  3. `python3 scripts/repro_check.py --graph-only --qids all`: graph determinism PASS (140 stored TigerGraph calls, 129 distinct, each re-executed twice with identical rows; two calls differ in row order only).
  4. `python3 scripts/validate_submission.py` on the files in this folder, full mode: passed, 0 errors, 0 warnings, 298 query-log entries.
  5. Strict replay of the hidden set from the new cache (`R2_LLM_CACHE=replay R2_LLM_CACHE_STRICT=1`, TigerGraph live): 50 of 50 identical (status, answer, citations, query names, params and row counts), 17 s.
  - Gates: `ruff check` clean, `pytest` 1093 passed.
- Public: accuracy 92.8% (own fact-level scorer, see `accuracy_method` in metrics.json; self-scored). Statuses answered 44 / partial 2 / not_in_corpus 4. Tokens per question 14,946. Latency avg / p50 / p95 11.7 s / 10.8 s / 24.1 s. TigerGraph calls per question 2.80, LLM calls 2.94, trace steps 6.40. Run time 591 s.
- Hidden: 50 of 50 answered in one pass. Statuses answered 42 / partial 2 / not_in_corpus 6. Hidden accuracy: not computed (null). Tokens per question 16,778. Latency avg / p50 / p95 12.1 s / 9.8 s / 27.0 s. TigerGraph calls per question 3.16, LLM calls 3.00, trace steps 7.08. Run time 608 s.
- Against the earlier run on the same model (probe and hygiene off): public tokens per question are higher (14,946 against 12,929) and hidden tokens lower (16,778 against 19,066); public accuracy 92.8% against 91.3%. Both are single runs; the controlled 3 against 3 comparison above is the evidence, not this pair. In this run the empty probe fired 63 times over the two sets and no duplicate call was refused.
- Run-to-run noise: repeated public runs of this system on the same model scored between 87.8 and 95.6% over the evaluation runs (`docs/round-2/runs/evaluated-not-adopted.md`), with a standard deviation of 1 to 4 points per arm.
- Rate limits and cost: `cost_usd_total` is 0.0 because no LLM prices were configured (not tracked, not free).
- Query log: 298 lines for the two runs, equal to the number of TigerGraph trace steps in the two answer files (public run id `r2-20261130T110114Z`, hidden `r2-20261130T111129Z`).
- Citation back-fill: when a final answer names no valid `doc_id`, the agent cites the doc_ids of its last tool result (at most 5) and records a `citations_backfilled` trace step. In these runs it happened on 5 of the 50 public and 6 of the 50 hidden answers (docs/round-2/RUNBOOK.md, "Reference: how each scoring criterion is met", Honesty).
- Files: answers_public.jsonl, answers_hidden.jsonl, metrics.json, tg_query_log.jsonl, graph_counts.json, score_public.json, llm_cache_hidden.jsonl (the recorded model responses of the hidden run, 50 questions; replay commands in docs/round-2/RUNBOOK.md, section "Reproducing the reference run exactly"). The cache holds model outputs, tool calls and token usage only; it was checked for keys, headers and hosts before it was committed.
- Note on the hidden run: it recorded its model responses (`R2_LLM_CACHE=record`) and this causes no change in agent behaviour.
- Code after this run. The tag `round2-submission` is on the final commit of `round-2`, which contains code changes made after 740860d, so the tag is not the code that ran: 9d76355 (the code of the rejected experimental mechanisms was removed), 31761c6 and d61a873 (live per-request mechanism switches: API, CLI, metrics and the Round-2 page), af54344 and 6eda63c (the validator treats the `mechanisms` field as optional and reads it from the answers, a label rename), 5587e22 (the `vector_search` switch, default off, and its availability check) 19b1002 (review fixes: no `mechanisms` trace step for default switches, vector availability needs loaded vectors, a lock around the probe index, API defaults taken from one place) d1c29c4 (comments and behaviour-neutral lint fixes in the scripts and tools, a Windows `run.bat` equivalent of `run.sh`; the Round-1 launcher moved to `archive-round-1/`), 9b3ff93 (LLM provider health checks: connectivity probes at startup and every 30 minutes, healthy providers first in the fallback chain), cead3f7 (the provider file `config/llm_providers.yaml` with the call order and per-provider fixed settings, keys only from the environment variables it names, the legacy `LLM_*` profiles as fallback; behaviour-neutral lint fixes in `scripts/` and `tools/`) f5e6de9 (the file keeps an empty `thinking` value, which is part of the replay cache key) and ec042a6 (Gemini as the default live provider: the native google client with Gemini-safe tool schemas on that path only, provider rejections fail over to the next provider, and a replay pins to the NVIDIA provider that produced the answers). After ec042a6 the default order was set back to NVIDIA first (configuration only, `config/llm_providers.yaml`), so live calls use the same provider that produced the recorded answers; Gemini stays as a fallback, and a replay pins to NVIDIA as before.
  - The default system prompt and tool specs are byte-identical to those of 740860d, which produced the answers; golden-file tests (`backend/tests/r2/test_default_behaviour.py`, `test_vector_switch.py`) enforce this.
  - A re-run of the final code adds a top-level `mechanisms` key to every answer record and to each block of `metrics.json`; the recorded files do not have it, and the validator treats it as optional (the validator passes on the recorded files).
  - Strict replay 50/50 at ec042a6: a strict replay of the hidden set (`R2_LLM_CACHE=replay`, `R2_LLM_CACHE_STRICT=1`, TigerGraph live, no switches, the default provider file in effect, which pins a replay to the NVIDIA provider by itself) from `llm_cache_hidden.jsonl` with the final code reproduced all 50 answers and TigerGraph query sequences identically (status, answer, citations, query names, params, row counts, and the trace tool sequence).
  - Web UI and API round (branch r2-improve-ui; additive, the answer path is unchanged): `GET /r2/status` returns at once (its checks run in the background and are cached 30 s), `POST /r2/ask/start` and `GET /r2/ask/{run_id}` run the same agent with live trace steps (an optional context-variable sink in `TraceRecorder`, off by default; `POST /r2/ask` is unchanged), `GET /r2/submission/hidden` serves the shipped hidden answers (no question text), and the Round-2 page became the default view (spinner, elapsed seconds, live trace, status explanation, citation chips, metrics strip, reproduce tab, Round 1 / Round 2 setting). Default prompt and tool specs still byte-identical (the golden tests pass); `pytest` 1195 passed, `ruff` clean.
  - Strict replay 50/50 at the head of this branch (backend code unchanged since 18ec605; the later commits are frontend and docs only): `R2_LLM_CACHE=replay`, `R2_LLM_CACHE_STRICT=1`, TigerGraph live, no switches, from `llm_cache_hidden.jsonl`: all 50 answers, TigerGraph query sequences and trace tool sequences identical (status, answer, citations, query names, params, row counts), 15 s.

## Earlier run on this model (code `ec40c33`, probe and hygiene off; replaced by the run above)

Kept as history: the same agent without `R2_EMPTY_PROBE` and `R2_LOOP_HYGIENE`. Public 91.3% self-scored, 44 / 2 / 4, 12,929 tokens per question; hidden 39 / 4 / 7, 19,066 tokens per question. Its cache and answer files were replaced by the run above.

## Previous reference run (v5, model since retired)

The figures below describe the earlier reference run (code `a9b91f2`, prompt `r2-agent-v5`, public 92.2% self-scored, hidden 43 / 3 / 4). They are kept as history only: the model that produced them is no longer available, so they cannot be reproduced.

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
  `ogr.cli r2-metrics` (not done here, so the recorded file stays as produced).
- Providers: the reference run used one provider (the one named under "LLM model" above); its traces
  predate the per-step `provider`/`model` fields, so `metrics.json` has no `llm_providers`. Runs made
  with the fallback chain record them (see docs/round-2/RUNBOOK.md, "LLM provider fallback").
