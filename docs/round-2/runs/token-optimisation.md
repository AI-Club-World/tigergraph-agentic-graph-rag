# Token optimisation experiment (side track, branch r2-token-opt, local only)

Optional experiment; not part of the submission. Base: `round-2` at fead59b (prompt v5; public 92.2%,
mean 14,340 tokens/question). Backend `local` (tool outputs identical to TigerGraph by parity), NVIDIA
endpoint, same model and settings as the submitted run, 2 workers. All flags default OFF.

## Flags

| Flag | Mechanism |
|---|---|
| R2_COMPACT | header-once table encoding of tool rows |
| R2_DEDUP | identical repeat call returns "already returned at step N" |
| R2_MASK_K=k | observation masking: older tool results become a one-line stub (call, row count, doc_ids, first key values); the newest k stay in full. This is the "remember" half of the QSA/GDN pairing |
| R2_BLOCK_SELECT (A) | QSA analogue. Results over 12 rows are split into 5-row blocks, scored BM25-style against question + tool arguments (IDF over the blocks of that result, not over the corpus), top 3 blocks kept in original order with an explicit "N of M blocks shown; K rows omitted" footer. Long chunk text is cut to the best 300-character sentence windows. Aggregate tools exempt; rank_rows still sees all rows. This is the "retrieve" half |
| R2_NGRAM_INDEX (B) | N-gram-table analogue. 1-3 word n-grams of event, athlete, sport, venue, entity and source-record names map to (type, id, label); the question's own n-grams are looked up and up to 8 "Index hits" lines are appended to the first prompt. Built from the corpus file only (never from questions) and backend-agnostic (`run.attach_ngram_model`); a TigerGraph-native copy (Term vertex, installed lookup query) was NOT built |
| R2_THINKING=off | provider switch turning reasoning off (probe: 0 reasoning tokens, tool call still made) |

## 15-question dev subset (single runs, 14 qids common to all rows, noise about +-5 points)

Subset: 15 qids evenly spaced over the sorted dev list (check-split gold is off limits), gold statuses
12 answered / 2 not_in_corpus / 1 partial. List: `r2-pub-001, 003, 006, 011, 013, 017, 022, 024, 028, 030,
036, 038, 043, 046, 048`.

| Run | Accuracy | Mean tokens | vs base | Empty text_search | Tools/q |
|---|---:|---:|---:|---:|---:|
| base (v5) | 92.9 | 15,491 | | 2/8 | 3.00 |
| COMPACT | 77.6 | 13,456 | -13% | 4/9 | 3.00 |
| DEDUP | 85.5 | 16,794 | +8% | 3/12 | 3.43 |
| MASK_K=2 | 85.6 | 14,912 | -4% | 4/12 | 3.43 |
| A | 90.6 | 12,932 | -17% | 1/8 | 2.86 |
| B | 94.6 | 15,020 | -3% | 1/8 | 3.00 |
| THINKING off | 89.1 | 14,603 | -6% | 4/12 | 3.07 |
| A+B | 94.9 | 12,517 | -19% | 4/11 | 3.14 |
| A+THINKING off | 88.0 | 13,809 | -11% | 3/10 | 3.07 |
| A+B+THINKING off | 92.9 | 11,633 | -25% | 3/6 | 2.50 |
| A+MASK_K=2 | 90.4 | 13,426 | -13% | 3/12 | 3.21 |

(COMPACT, DEDUP and MASK rows were measured on 14 qids before the base's missing qid was re-run; the
table above keeps the identical-qid comparison where available.)

## Full public set (50), A+B+THINKING off, vs submitted v5

| | v5 submitted | A+B+THINKING off |
|---|---:|---:|
| Accuracy | 92.2 | 90.7 |
| Mean tokens / question | 14,340 | 14,105 (-1.6%) |
| Median tokens | 9,818 | 10,914 |
| Input / output tokens (total) | 654,633 / 62,367 | 637,610 / 67,661 |
| Latency mean / p95 (s) | 35.6 / 86.0 (TigerGraph) | 47.6 / 115.3 (local, with 429 retries; not comparable) |
| Status match | 47/50 | 48/50 |
| Accuracy by gold status | answered 93.7, not_in_corpus 100, partial 43.8 | answered 91.1, not_in_corpus 100, partial 62.9 |

Questions that moved by more than 0.15: 003 1.0 -> 0.67, 013 0.99 -> 0.82, 020 1.0 -> 0.0, 025 0.0 -> 0.67,
034 1.0 -> 0.83, 037 1.0 -> 0.25, 045 0.67 -> 1.0, 047 0.5 -> 1.0, 048 0.0 -> 0.4.

## Findings

- The merge rule (public >= 90% and mean tokens <= 10,755) is NOT met: accuracy 90.7 but tokens only 1.6% lower.
  The 25% saving seen on the 14-question subset did not hold on the full set; it was run-to-run noise
  (single runs, a handful of long questions dominate the mean).
- Nothing measured saves tokens reliably. COMPACT and DEDUP and MASK did not help; THINKING off raised
  output tokens overall (67.7k vs 62.4k) and did not pay for itself.
- A cuts tokens on long list results (-17% on the subset) at a small accuracy cost; B gives a small
  accuracy increase on the subset (+1.7) that is within noise.
- Because B's effect is within noise and tokens did not drop, the TigerGraph-native B was not built and
  the live graph was not touched.
- Semantic caching: not implemented. Hidden questions are distinct, so a cross-question cache would not
  hit and would risk wrong answers; an exact tool-result cache saves latency only, since reported tokens
  count LLM calls, not tool calls. Not measured further.
- "Index table" (Qwen4 architecture): a web search points to the sparse-attention indexer of the
  Qwen3.8-Flash-Next preview, which selects top-k key blocks inside the model; it cannot be changed for an
  API-served model. The retrieval-layer analogues here are A (block selection) and B (name n-gram hits).
  Sources were blogs and a preprint, not an official report.

## Recommendation

Do not merge. No combination met the token bar on the full set, and the accuracy differences are inside
run-to-run noise. The flags are off by default and can stay on the side branch.

## Same-model A/B (Kaggle lightning, development only)

Local backend, 1 worker, full public set, same code except `R2_NGRAM_INDEX` (baseline = index off, which equals the
submitted v5 behaviour). Tokens are provider-reported. Scored on the 49 questions both arms completed; this model
is much weaker than the one used for the submission (baseline 41.8% here), so the numbers are context, not a
prediction for the submission model. Single run per arm.

| Metric | Baseline (index off) | Index on |
|---|---:|---:|
| Accuracy | 41.8 | 61.1 (+19.3) |
| Mean tokens / question | 36,996 | 44,939 (+21%) |
| Median tokens | 30,926 | 34,532 |
| Input / output tokens (total) | 1,782,079 / 30,729 | 2,172,930 / 29,058 |
| LLM calls / question | 5.20 | 6.33 |
| Tool steps / question | 3.82 | 5.35 |
| Status match | 23/49 | 32/49 |
| Empty text_search calls | 11/46 | 15/46 |
| Accuracy, gold answered (43) / not_in_corpus (4) / partial (2) | 40.0 / 75.0 / 13.6 | 64.5 / 50.0 / 9.1 |
| Statuses returned | answered 21, partial 15, not_in_corpus 13 | answered 35, partial 11, not_in_corpus 4 |

Notes and caveats:
- The baseline gives up on many questions (13 `not_in_corpus`); the index hints send the model to the right
  tools, which is where the accuracy comes from, at the price of about 21% more tokens and 1.5 more tool
  steps per question.
- Gold-`not_in_corpus` accuracy fell (75 to 50, 4 questions).
- r2-pub-004: the baseline never completed it; the served model's tool-call output failed to parse server-side
  (HTTP 500, "expected element type function but have parameter") on every retry. The index arm completed it, so
  the table uses the 49 common questions.
- Not measured: the index alone on the full set with the submission model (rate limits). On a 14-question
  subset with that model it gave +1.7 points and no token change, within noise.
