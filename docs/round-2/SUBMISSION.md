# Round 2 - Submission

Deadline: **29 Nov 2026, 23:59 IST**. The seven items follow the numbering of
[PROBLEM-STATEMENT.md](PROBLEM-STATEMENT.md) ("What to submit"); the organisers'
`data/README.md` lists six (no repo link) and numbers the query log 5 and the graph
counts 6. Paths are relative to the repository root. How to run each step is in the
[RUNBOOK.md](RUNBOOK.md), section "Round 2: build, run, submit" (the README has the quick start).

**In short.** Each of the brief's seven items maps to a file below, and the submission can be checked end to end. All 50 hidden
answers are reproduced identically by strict replay of the recorded model responses, and on the 50 public questions,
with the same LLM and graph, the agent scores 92.8% against 70.5% for GraphRAG and 29.1% for basic RAG
([`COMPARISON.md`](../../submission/round-2/baselines/COMPARISON.md)). The reasoning behind each design choice, and the
ideas that were measured and not adopted, are in [`DESIGN-DECISIONS.md`](DESIGN-DECISIONS.md).

## 1. The seven deliverables

| # | Deliverable (as the brief states it) | Produced by | File |
|---|---|---|---|
| 1 | Repo link, with a README describing the architecture: how documents become graph data, which tools the agent has, how it decides what to do next | `README.md` (sections "Architecture" and "Approach") and [RUNBOOK.md](RUNBOOK.md) (build and run, "How the system works in detail") | the repository URL, at the tag |
| 2 | `answers_public.jsonl`: answers to the 50 public questions | `./run.sh docs/round-2/data/questions_public.jsonl answers_public.jsonl` | `answers_public.jsonl` |
| 3 | `answers_hidden.jsonl`: answers to the 50 hidden questions | `./run.sh docs/round-2/data/questions_hidden.jsonl answers_hidden.jsonl` | `answers_hidden.jsonl` |
| 4 | `metrics.json`: a summary of both runs | written by `run.sh` (`r2-metrics`); the public block includes our accuracy and `accuracy_method`, hidden accuracy is `null` | `out/r2/metrics.json` |
| 5 | A git tag on the repo for the code that produced both answer files | `round2-submission` moved from d9c1b99 (the earlier v5 submission, whose model was retired) to the final commit of `round-2`. That commit holds code changes made after the answers were produced (commit 740860d); the default prompt and tool specs are byte-identical to the run's and a strict replay of the hidden set at the final code commit reproduces 50/50 (see `RUN-INFO.md`, "Code after this run") | tag `round2-submission` |
| 6 | The TigerGraph query log from both runs, timestamps matching the traces | written by the run (`ogr.r2.querylog`); one file for both runs, `run_id` tells them apart | `out/r2/tg_query_log.jsonl` |
| 7 | Vertex and edge counts by type after loading `corpus.jsonl` | `./build.sh docs/round-2/data/corpus.jsonl` | `out/r2/graph_counts.json` |

Each answer line has `qid`, `status` (`answered`, `partial`, `not_in_corpus`), `answer`,
`explanation`, `citations`, `input_tokens`, `output_tokens`, `latency_ms` and `trace`.
`metrics.json` gives, per set, accuracy (public only), total and average tokens, average,
p50 and p95 latency, LLM calls and TigerGraph queries per question, trace steps, run time
and cost. The submitted copies of items 2-4, 6 and 7 (and `score_public.json`, `RUN-INFO.md`) are kept under `submission/round-2/`
(`out/` is git-ignored; `metrics_notes.json` is not part of the package). For a real `cost_usd_total`, set `R2_LLM_INPUT_USD_PER_M` and
`R2_LLM_OUTPUT_USD_PER_M` before the runs.

## 2. Pre-submission checklist

Ticked items are done and were verified against the files in `submission/round-2/`
(see its `RUN-INFO.md`). Final run (code `740860d`, see `RUN-INFO.md`; the empty-result probe and loop hygiene are on by default): public accuracy 92.8% (self-scored), 14,946 tokens per question; hidden 50/50 answered (42 answered, 2 partial, 6 not_in_corpus), 16,778 tokens per question; the validator reports 0 errors, the graph-determinism check passes, a strict replay of the hidden set reproduces 50/50. Evidence for the defaults: 3 runs against 3 on the public set, tokens per question -7.3% (CI -1,917 to -240), accuracy unchanged. The previous run (91.3% public, 12,929 tokens) and the earlier run (92.2%, 14,340 tokens) are history. Left open: the tag and the package (done by the owner).

**Environment**
- [x] TigerGraph workspace running and LLM credentials available; `.env` filled from `.env.example`.
- [x] Clean install: `python3 -m pip install -r backend/requirements.lock && python3 -m pip install --no-deps -e backend`.
- [x] `cd backend && ruff check src tests && python3 -m pytest -q -p no:cacheprovider` passes.

**Final runs (same code, same settings, working tree clean and committed)**

`R2_LLM_CACHE=record` was set on the hidden run only; it records model responses and has no behavioural effect.

- [x] Start clean: delete `out/r2/tg_query_log.jsonl` and `out/r2/metrics.json` (the log is append-only) and run with `FRESH=1`.
- [x] `./build.sh docs/round-2/data/corpus.jsonl` from scratch; `out/r2/graph_counts.json` written (build code unchanged since a9b91f2, only `build.sh`'s `.env` handling changed; the graph was not rebuilt for the final runs).
- [x] `FRESH=1 ./run.sh docs/round-2/data/questions_public.jsonl answers_public.jsonl`.
- [x] `FRESH=1 ./run.sh docs/round-2/data/questions_hidden.jsonl answers_hidden.jsonl` (once).
- [x] 50 lines in each answers file, no qid missing (a failed question is not written; `r2-run` exits 1 and names it).

**Verification**
- [x] `python3 scripts/validate_submission.py` (see `--help` for paths) reports no errors: token sums equal, steps numbered, TigerGraph steps have query, params and rows, metrics recompute from the answer files.
- [x] Every answer has a TigerGraph step (`answers_with_tigergraph_step` is 50 in both blocks); none was produced with `--backend local`.
- [x] Query-log timestamps fall inside the matching traces (spot-check several qids; the log `ts` is a call's start in UTC).
- [x] `metrics.json` has both blocks with all fields; hidden `accuracy_pct` is `null`.
- [x] No question-specific rules in `backend/src/ogr/r2/` (no regex on question wording, no qids, no built-in answers).
- [x] README matches the code; links and commands checked.
- [x] Ablation (graph tools against text search only, public set): [`runs/ablation.md`](runs/ablation.md). Optional extra, not a submission file.
- [x] Design decisions (the approach and why, the evaluation method, what was adopted, every trial and not-adopted mechanism with its numbers, the live UI check, known limitations): [`DESIGN-DECISIONS.md`](DESIGN-DECISIONS.md) (renders on GitHub, diagrams in [`figures/`](figures/)); the same content as one standalone page: [`DESIGN-DECISIONS.html`](DESIGN-DECISIONS.html). The detailed benchmark record with all charts is [`runs/mechanism-benchmarks.html`](runs/mechanism-benchmarks.html). Optional extras, not submission files.
- [ ] Tag `round2-submission` moved from d9c1b99 (earlier v5 submission, model retired) to the final `round-2` commit (the owner moves it). The answers were produced by 740860d; the tagged commit also contains the later code listed in `RUN-INFO.md`, with identical default prompt and tool specs and a strict hidden replay of 50/50.
- [ ] Package assembled and sent: repo link, the two answer files, `metrics.json`, the query log and the graph counts.

## 3. Live judging

The live-call runbook (start the system, ask a new question, reproduce a submitted hidden
answer and trace) is [LIVE-JUDGING.md](LIVE-JUDGING.md).

## Model used and re-running

The answers were produced with a hosted NVIDIA Nemotron-family chat model that the provider currently serves (the exact id is recorded in the traces and in `metrics.json`; see `submission/round-2/RUN-INFO.md`). The model of the earlier submission was retired (Observed by the evaluation runner on 29 Nov 2026: HTTP 410 Gone, absent from the provider's `/models` listing), so a re-run may need another available model and may answer differently. How to configure the NVIDIA
hosted API or the Kaggle server, and the exact reproduction commands, are in [RUNBOOK.md](RUNBOOK.md)
("Which model produced the answers, and how to configure one" and "Reproducing a submitted answer in the judging call").

Baselines on the same model, graph and public questions (basic RAG and GraphRAG, with all their files): [`submission/round-2/baselines/COMPARISON.md`](../../submission/round-2/baselines/COMPARISON.md).

Form values for the three pipelines (accuracy, average tokens and average latency per question on the public set, one number per field), computed from the files by `scripts/benchmark_summary.py`: [`submission/round-2/BENCHMARK.md`](../../submission/round-2/BENCHMARK.md) (JSON: [`benchmark.json`](../../submission/round-2/benchmark.json)).

Comparison on the model of the current run (BASE against the improvement arms): [runs/evaluated-not-adopted.md](runs/evaluated-not-adopted.md).
