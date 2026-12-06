# Round 2 run artifacts: where each output is and how it was produced

Paths are relative to the repository root. How to run each step is in [RUNBOOK.md](RUNBOOK.md), section
"Build, run and record" (the README has the quick start). The reasoning behind the design, and the ideas that were
measured and not adopted, are in [`DESIGN-DECISIONS.md`](DESIGN-DECISIONS.md).

## 1. The outputs

| Artifact | Produced by | File |
|---|---|---|
| Answers to the 50 public questions | `./run.sh docs/round-2/data/questions_public.jsonl answers_public.jsonl` | `submission/round-2/answers_public.jsonl` |
| Answers to the 50 hidden questions | `./run.sh docs/round-2/data/questions_hidden.jsonl answers_hidden.jsonl` | `submission/round-2/answers_hidden.jsonl` |
| Summary of both runs | written by `run.sh` (`r2-metrics`); the public block includes our accuracy and `accuracy_method`, hidden accuracy is `null` | `submission/round-2/metrics.json` |
| TigerGraph query log of both runs, timestamps matching the traces | written by the run (`ogr.r2.querylog`); one file for both runs, `run_id` tells them apart | `submission/round-2/tg_query_log.jsonl` |
| Vertex and edge counts by type after loading `corpus.jsonl` | `./build.sh docs/round-2/data/corpus.jsonl` | `submission/round-2/graph_counts.json` |
| Public per-question scores | `python3 -m ogr.cli r2-score` | `submission/round-2/score_public.json` |
| Recorded model responses of the hidden run | `R2_LLM_CACHE=record` on the hidden run | `submission/round-2/llm_cache_hidden.jsonl` |
| How the reference run was made (commands, code, model, graph, checks) | written by hand from the run | `submission/round-2/RUN-INFO.md` |
| Accuracy, tokens and latency for basic RAG, GraphRAG and the agent | `scripts/benchmark_summary.py` | `submission/round-2/BENCHMARK.md`, `benchmark.json` |
| The two baselines, with all their files, and the comparison | `tools/run_baselines.sh` | `submission/round-2/baselines/` ([`COMPARISON.md`](../../submission/round-2/baselines/COMPARISON.md)) |
| The code that produced the answers | git tag `round2-submission`, moved from d9c1b99 (the earlier v5 reference run, whose model was retired) to the final commit of `round-2`; that commit holds code changes made after the answers were produced (commit 740860d), the default prompt and tool specs are byte-identical to the run's, and a strict replay of the hidden set at the final code commit reproduces 50/50 (see `RUN-INFO.md`, "Code after this run") | tag `round2-submission` |

Each answer line has `qid`, `status` (`answered`, `partial`, `not_in_corpus`), `answer`, `explanation`, `citations`,
`input_tokens`, `output_tokens`, `latency_ms` and `trace`. `metrics.json` gives, per set, accuracy (public only), total
and average tokens, average, p50 and p95 latency, LLM calls and TigerGraph queries per question, trace steps, run time
and cost. A fresh run writes under `out/` (git-ignored); the copies kept under `submission/round-2/` are the reference
run's. For a real `cost_usd_total`, set `R2_LLM_INPUT_USD_PER_M` and `R2_LLM_OUTPUT_USD_PER_M` before the runs.

## 2. How the reference run was checked

Environment: TigerGraph workspace running, LLM credentials available, `.env` filled from `.env.example`, a clean
install (`python3 -m pip install -r backend/requirements.lock && python3 -m pip install --no-deps -e backend`), and
`cd backend && ruff check src tests && python3 -m pytest -q -p no:cacheprovider` passing.

Runs (same code, same settings, working tree clean and committed): start clean (delete `out/r2/tg_query_log.jsonl` and
`out/r2/metrics.json`, since the log is append-only; run with `FRESH=1`), build from scratch, then one public and one
hidden run. `R2_LLM_CACHE=record` was set on the hidden run only; it records model responses and has no behavioural
effect. A failed question is not written (`r2-run` exits 1 and names it), so 50 lines in each answers file means no
qid is missing.

Verification:
- `python3 scripts/validate_submission.py` (see `--help` for paths) reports no errors: token sums equal, steps
  numbered, TigerGraph steps have query, params and rows, metrics recompute from the answer files.
- Every answer has a TigerGraph step (`answers_with_tigergraph_step` is 50 in both blocks); none was produced with
  `--backend local`. Query-log timestamps fall inside the matching traces.
- `metrics.json` has both blocks with all fields; hidden `accuracy_pct` is `null`.
- No question-specific rules in `backend/src/ogr/r2/` (no regex on question wording, no qids, no built-in answers).
- Reference figures and evidence for the defaults: [`RUN-INFO.md`](../../submission/round-2/RUN-INFO.md) and
  [`DESIGN-DECISIONS.md`](DESIGN-DECISIONS.md). Ablation of graph tools against text search only:
  [`runs/ablation.md`](runs/ablation.md).

## 3. Live demo

The live demo and reproduction runbook (start the system, ask a new question, reproduce a recorded hidden answer and
trace) is [LIVE-DEMO.md](LIVE-DEMO.md).

## 4. Model used and re-running

The answers were produced with a hosted NVIDIA Nemotron-family chat model that the provider currently serves (the exact
id is recorded in the traces and in `metrics.json`; see `submission/round-2/RUN-INFO.md`). The model of the earlier
reference run was retired (observed by the evaluation runner on 29 Nov 2026: HTTP 410 Gone, absent from the provider's
`/models` listing), so a re-run may need another available model and may answer differently. How to configure the
NVIDIA hosted API or the Kaggle server, and the exact reproduction commands, are in [RUNBOOK.md](RUNBOOK.md) ("Which
model produced the answers, and how to configure one" and "Reproducing a recorded answer in a live demo").
Comparison on the model of the current run (BASE against the improvement arms):
[runs/evaluated-not-adopted.md](runs/evaluated-not-adopted.md).
