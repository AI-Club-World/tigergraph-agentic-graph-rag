# Ablation: graph tools vs text-only (public set, 2026-11-29)

**Public questions only. Not the reference run. Run against the earlier reference run (code `a9b91f2`, model since retired); its numbers do not describe the current files in `submission/round-2/`.** Backend `tigergraph`; same model, prompt and scorer as the submission run. The text-only run is `R2_TOOLSET=text_only`, which exposes only `text_search` and `read_document`. The graph baseline is `submission/round-2/` (`metrics.json` public block and `score_public.json`), unchanged.

**The text-only run is incomplete: 41 of 50 questions answered.** Nine questions (r2-pub-002, 012, 013, 021, 023, 033, 034, 039, 046) failed on LLM rate limits (HTTP 429). The run was resumed twice, the maximum allowed; the nine still failed. They are not scored as wrong here, they are excluded from the comparison, and the same nine are excluded from the graph column for the like-for-like comparison.

## Graph vs text-only

Same 41 questions for both columns. Accuracy uses the same scorer (`ogr.r2.score`).

| Metric | Graph tools (same 41) | Text-only (41) | Graph tools (all 50, baseline) |
|---|---:|---:|---:|
| Accuracy | 90.5% | 64.0% | 92.2% |
| Accuracy with the 9 missing counted as 0 (of 50) | n/a | 52.4% | n/a |
| Status match | 38 / 41 | 29 / 41 | 47 / 50 |
| `not_in_corpus` answers | 3 | 5 | 4 |
| Tokens per question, mean / median | 15,035 / 10,097 | 26,307 / 14,703 | 14,340 / 9,818 |
| Latency mean / p50 / p95 | 38.4 s / 27.1 s / 87.9 s | 86.8 s / 87.3 s / 172.2 s | 35.6 s / 24.2 s / 87.0 s |
| TigerGraph calls per question | 2.68 | 5.41 | 2.64 |
| LLM calls per question | 2.8 | 3.88 | 2.8 |

Latency is **not** a clean comparison: the text-only run hit many 429 retries (their waits are inside the latency), used 3 then 2 workers, and the graph baseline's worker count is not recorded in `submission/round-2/RUN-INFO.md`. Treat the latency columns as indicative only.

TigerGraph calls for text-only are not zero because `text_search` and `read_document` are themselves TigerGraph queries (`r2_text_search`, document reads); the text loop also takes more steps.

### By gold status (same 41)

| Gold status | Questions | Graph | Text-only |
|---|---:|---:|---:|
| answered | 36 | 92.3% | 65.1% |
| partial | 2 | 43.8% | 40.0% |
| not_in_corpus | 3 | 100.0% | 66.7% |

The score file has no question categories, so this is the breakdown available. Per question, text-only scores lower on 20 of the 41, higher on 3 (r2-pub-014, 025, 047) and equal on 18. The largest losses are answered questions that text-only reports as `not_in_corpus` (r2-pub-008, 026, 037; the graph run answers them), and list-type questions where text-only scores lower (e.g. 001, 003, 004, 007).

## Interpretation

Removing the graph tools lowers accuracy on this set, mostly on list-type questions and on questions the corpus does answer that the text-only run marks `not_in_corpus`. Text-only does spend more TigerGraph calls per question, since its retrieval is itself a query, and it uses roughly 1.7 times the tokens. The three questions where text-only scores higher (014, 025, 047) differ by shape or by status, not by a clear gain in retrieved facts, so they do not show text search being better at retrieval. This comparison covers 41 questions, one run per configuration, and the model's run-to-run variance (about 3 points in earlier local runs) is not measured here, so small gaps should not be over-read.

## Repro check (`scripts/repro_check.py`)

The script has three layers. (a) Graph determinism decides the exit code: each TigerGraph call the re-run shares with the stored trace (same query and params) must return the same row count, and each distinct stored call is re-executed directly through the same client, twice, with no LLM, and the rows must match as a multiset. (b) The agent path (which TigerGraph calls the LLM chose) and (c) the answer facts are reported for information only. Row order from the installed queries varies between executions, so an order-only difference is a note, not a failure.

**Status of the final run: not completed.** The LLM provider returned HTTP 429 on every attempt of the final run (four attempts, with waits of two and five minutes). The last complete run (the three-layer logic before the change to multiset comparison) is below; it was produced by the earlier version of the script. The six direct-call differences it reported were checked separately and are order-only: for three of them, two executions returned the same rows in a different order (`out/ablation/diag_order.py`, untracked). The final run needs to be repeated once the provider's rate limit clears.

**Graph determinism: `--graph-only --qids all` (run once, 2026-11-29, against the earlier reference run `a9b91f2`; the current run's result is in `submission/round-2/RUN-INFO.md`).** The mode skips the agent and the LLM and re-executes every stored TigerGraph call of the 50 public answers (132 calls, 125 distinct) twice through the client, with rows compared as multisets. Lines of newline-separated string fields are compared as sets, since the installed queries return them in varying order.

**Result (earlier reference run): PASS. All 125 distinct stored calls (132 in total) returned identical rows in both executions.** Exit code 0. Order-only differences (30 calls, rows or event lines in a different order) are reported as notes and do not fail the check.

Two earlier runs of this mode reported differences that were artifacts of the comparison, not of the graph. The first run compared raw row counts with the stored trace counts; those are taken after the tool's post-processing (grouping, one row per edition, chunking), so eight calls showed false mismatches. The second run compared line order within a field and flagged one `medals_by_nation` call; after sorting those lines both executions were equal. The stored counts are therefore not used for the exit code. The check's first wording also said "stored row counts"; the saved output of the run above (`out/ablation/graph_only_all_v2.txt`, untracked) was printed before that wording was corrected, and the logic is unchanged by the correction.

The full agent re-run remains limited by LLM rate limits (see above); this mode is the determinism evidence for the graph layer.

Previous complete run (earlier logic; `out/ablation/repro_check_output_v3.txt`, untracked):

```
[r2-pub-002] (a1) re-run TG calls matching stored: 0 of 3 comparable, PASS
    (b) agent path differs: LLM chose different tool calls (stored 1 TG calls, re-run 3)
    (c) answer facts: similarity 1.00; status: same
[r2-pub-028] (a1) re-run TG calls matching stored: 3 of 5 comparable, PASS
    (b) agent path differs: LLM chose different tool calls (stored 7 TG calls, re-run 5)
    (c) answer facts: similarity 1.00; status: same
[r2-pub-044] (a1) re-run TG calls matching stored: 1 of 2 comparable, PASS
    (b) agent path differs: LLM chose different tool calls (stored 3 TG calls, re-run 2)
    (c) answer facts: similarity 1.00; status: same
(a2) direct re-execution of 11 distinct stored TG calls (each run twice, no LLM)
    - six calls: two direct executions returned different rows (same multiset, different order)
    DIFF
OVERALL graph determinism: DIFF (6 difference(s))
```

## Commands to reproduce

Run from the repository root after `python3 -m pip install -q -e "backend[dev]"`. Credentials come from the environment (`TG_*`, `LLM_*`, `EMBEDDING_HOST_URL`); `LLM_MODEL` must be the model used for the submission run (see `submission/round-2/RUN-INFO.md`). Nothing here prints or stores secrets.

```
R=$(pwd)
mkdir -p out/ablation
Q=$R/docs/round-2/data/questions_public.jsonl
S=$R/docs/round-2/data/public_split.json

# text-only answers (repeat the same command to resume failed questions; max 2 resumes)
cd backend
R2_TOOLSET=text_only R2_QUERY_LOG=$R/out/ablation/tg_query_log.jsonl \
  python3 -m ogr.cli r2-run --backend tigergraph --questions $Q \
  --out $R/out/ablation/answers_public.jsonl --workers 3

# score and metrics, same scorer as the reference run
python3 -m ogr.cli r2-score --questions $Q --answers $R/out/ablation/answers_public.jsonl \
  --split-file $S --out $R/out/ablation/score_public_textonly.json
python3 -m ogr.cli r2-metrics --set public --answers $R/out/ablation/answers_public.jsonl \
  --questions $Q --run-time-s 0 --out $R/out/ablation/metrics_textonly.json

# repro check (three default qids, compared with submission/round-2/answers_public.jsonl)
cd $R
python3 scripts/repro_check.py --backend tigergraph --workdir out/ablation/repro_work
```

Unit tests for the repro script: `cd backend && python3 -m pytest -q -p no:cacheprovider tests/r2/test_repro_check.py`.

## Multi-run analysis (`scripts/instability.py`)

Offline only: reads saved run directories (each with `answers_public.jsonl` and `score_public.json`, as written by `r2-run` and `r2-score`) and writes a Markdown report. It calls neither TigerGraph nor the LLM.

```bash
python3 scripts/instability.py \
  --arm BASE out/eval/A1 out/eval/A2 out/eval/A3 \
  --arm D out/eval/D1 out/eval/D2 out/eval/D3 \
  --pair BASE D --out out/eval/report.md
```

The report gives, per arm: mean accuracy, its sample standard deviation and mean tokens per question; the per-qid mean score; the instability index (qids whose status differs across that arm's runs, or whose score range exceeds 0.2, with `--threshold` to change it); the paired per-qid difference B minus A with a bootstrap 95% CI over qids (`--seed` and `--resamples`, fixed by default); and the flipping qids per arm. A qid is compared only in the runs where it appears in every run of its arm, so a missing run never creates a flip.
