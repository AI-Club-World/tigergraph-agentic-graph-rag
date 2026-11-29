# Ablation: graph tools vs text-only (public set, 2026-11-29)

**Public questions only. Not a submission.** Backend `tigergraph`; same model, prompt and scorer as the submission run. The text-only run is `R2_TOOLSET=text_only`, which exposes only `text_search` and `read_document`. The graph baseline is `submission/round-2/` (`metrics.json` public block and `score_public.json`), unchanged.

**The text-only run is incomplete: 41 of 50 questions answered.** Nine questions (r2-pub-002, 012, 013, 021, 023, 033, 034, 039, 046) failed on LLM rate limits (HTTP 429). The run was resumed twice, the maximum allowed; the nine still failed. They are not scored as wrong here, they are excluded from the comparison, and the same nine are excluded from the graph column for the like-for-like comparison.

## Graph vs text-only

Same 41 questions for both columns. Accuracy uses the submission scorer (`ogr.r2.score`).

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

Run once against TigerGraph with the default three qids (a fixed-seed sample of the public file: r2-pub-002, 028, 044). Output: `out/ablation/repro_check_output.txt` (untracked).

```
repro_check: backend=tigergraph qids=r2-pub-002,r2-pub-028,r2-pub-044
[r2-pub-002] graph rows: PASS (1 TG steps re-run)  answer facts: similarity 1.00  status: same
[r2-pub-028] graph rows: DIFF (7 TG steps re-run)  answer facts: similarity 1.00  status: same
[r2-pub-044] graph rows: DIFF (2 TG steps re-run)  answer facts: similarity 1.00  status: same
OVERALL graph rows: DIFF   (exit 1)
```

- The answer facts and statuses match on all three (similarity 1.00).
- r2-pub-002 matches step for step.
- r2-pub-028 and r2-pub-044 diverge: the model chose different tool calls and parameters on the re-run (different query sequence, sport spelling, `season` or `event_contains` values, one extra or missing step). Where a call lines up with a stored one (e.g. r2-pub-044 step 1, same query, row count 7), the row counts agree; the mismatches come from the chosen calls, not from different rows for an identical call.
- Conclusion: the same question does not produce the same tool trace across runs, so an exact trace match is not guaranteed by this model setup. The check reports this rather than hiding it.
- An earlier attempt of this script failed for a different reason (a relative-path bug in the script, now fixed). Its re-run answers were correct but were not compared by the script; the result above is from the clean run after the fix.
- The trace records row counts, not row contents, so the comparison is on query name, params and row count.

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

# score and metrics, same scorer as the submission
python3 -m ogr.cli r2-score --questions $Q --answers $R/out/ablation/answers_public.jsonl \
  --split-file $S --out $R/out/ablation/score_public_textonly.json
python3 -m ogr.cli r2-metrics --set public --answers $R/out/ablation/answers_public.jsonl \
  --questions $Q --run-time-s 0 --out $R/out/ablation/metrics_textonly.json

# repro check (three default qids, compared with submission/round-2/answers_public.jsonl)
cd $R
python3 scripts/repro_check.py --backend tigergraph --workdir out/ablation/repro_work
```

Unit tests for the repro script: `cd backend && python3 -m pytest -q -p no:cacheprovider tests/r2/test_repro_check.py`.
