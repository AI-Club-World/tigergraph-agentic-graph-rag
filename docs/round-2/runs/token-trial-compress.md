# R2_COMPRESS: public evaluation (3 control vs 3 compress runs)

Branch `r2-eval-compress` at `9862fe1` (token compression, off by default). Result: **not adopted**.

## Setup

- Public question set only (50 questions), TigerGraph live, the same LLM provider chain for every run.
- 3 CONTROL runs (flag unset) and 3 COMPRESS runs (`R2_COMPRESS=1`), all six started together in the same time window.
- All six runs answered 50 of 50 questions.
- Scored with the Round-2 fact-level scorer. Paired per-question bootstrap (10,000 resamples, fixed seed) via `scripts/instability.py`.

## Accuracy

| Arm | Runs (%) | Mean (%) | SD |
|---|---|---:|---:|
| CONTROL | 94.1, 93.5, 94.0 | 93.9 | 0.32 |
| COMPRESS | 93.5, 93.2, 93.1 | 93.3 | 0.21 |

Paired difference (COMPRESS minus CONTROL): **−0.6 points, 95% CI [−4.0, +3.7]**. The adoption bar requires a lower bound of about −1 point, so it is not met.

## Tokens and latency

| Arm | Tokens per question (runs) | Mean | Input per question | Output per question |
|---|---|---:|---:|---:|
| CONTROL | 19,043; 20,097; 18,088 | 19,076 | 17,848 | 1,228 |
| COMPRESS | 19,763; 18,003; 21,388 | 19,718 | 18,505 | 1,213 |

- Tokens per question went up 3.4%, not down.
- Output tokens changed by −1.2%, so the terse between-tool notes did not reduce output.
- LLM calls per question: 2.95 (CONTROL) and 2.91 (COMPRESS). Trace steps per question: 7.07 and 7.12.
- Latency (CONTROL / COMPRESS): p50 12.2 s / 13.4 s; p95 41.3 s / 39.1 s; mean 16.1 s / 17.2 s.
- Offline, the fixed cost per call (system prompt plus tool specs) falls by about 8.5% (2,227 to 2,038 tokens). That saving did not show up in the live per-question totals.

## Provider mix

Some LLM calls were served by the fallback provider, not the primary one. Share of LLM calls by provider:

| Arm | Primary | Fallback |
|---|---:|---:|
| CONTROL (3 runs) | 63.8% | 36.2% |
| COMPRESS (3 runs) | 52.2% | 47.8% |

On questions where every LLM call went to the primary provider (the subsets differ by run, so they are not paired):

| Run | Primary-only questions | Accuracy (%) | Tokens per question |
|---|---:|---:|---:|
| control1 | 32 of 50 | 98.6 | 14,263 |
| control2 | 34 of 50 | 97.1 | 15,878 |
| control3 | 36 of 50 | 98.0 | 13,235 |
| compress1 | 28 of 50 | 96.4 | 11,470 |
| compress2 | 33 of 50 | 94.5 | 12,846 |
| compress3 | 26 of 50 | 96.9 | 11,150 |

Because the provider mix differs between runs, the totals above mix provider costs. The primary-only comparison is not paired and should not be relied on without a rerun.

## Per-question view, conflict and temporal questions (pub-041 to 048)

- No regression on pub-041 to pub-047. Those questions score the same in both arms, apart from pub-045, which scores 0.67 in both.
- pub-048: CONTROL scored 0.07 to 0.08 in all three runs. COMPRESS scored 1.00, 1.00 and 0.80. This is the only clear gain, and it does not carry the overall result.

## Instability

Questions whose status or score swings across runs:
- CONTROL: pub-002, pub-004, pub-029, pub-034
- COMPRESS: pub-010, pub-021, pub-023, pub-032 (pub-023 scored 0.12 in one run)

## Per-question scores

| qid | CONTROL (mean of 3) | COMPRESS (mean of 3) |
|---|---:|---:|
| pub-001 | 1.00 | 1.00 |
| pub-002 | 0.93 | 1.00 |
| pub-003 | 1.00 | 0.97 |
| pub-004 | 0.82 | 0.77 |
| pub-005 | 1.00 | 1.00 |
| pub-006 | 1.00 | 1.00 |
| pub-007 | 1.00 | 1.00 |
| pub-008 | 1.00 | 1.00 |
| pub-009 | 1.00 | 0.99 |
| pub-010 | 0.97 | 0.90 |
| pub-011 | 1.00 | 0.96 |
| pub-012 | 1.00 | 1.00 |
| pub-013 | 1.00 | 0.99 |
| pub-014 | 1.00 | 0.95 |
| pub-015 | 0.95 | 0.86 |
| pub-016 | 0.94 | 0.91 |
| pub-017 | 1.00 | 1.00 |
| pub-018 | 1.00 | 1.00 |
| pub-019 | 1.00 | 1.00 |
| pub-020 | 1.00 | 1.00 |
| pub-021 | 1.00 | 0.83 |
| pub-022 | 1.00 | 1.00 |
| pub-023 | 1.00 | 0.71 |
| pub-024 | 1.00 | 1.00 |
| pub-025 | 1.00 | 1.00 |
| pub-026 | 1.00 | 1.00 |
| pub-027 | 1.00 | 1.00 |
| pub-028 | 1.00 | 1.00 |
| pub-029 | 0.67 | 0.77 |
| pub-030 | 1.00 | 1.00 |
| pub-031 | 1.00 | 1.00 |
| pub-032 | 1.00 | 0.67 |
| pub-033 | 1.00 | 1.00 |
| pub-034 | 0.92 | 0.75 |
| pub-035 | 1.00 | 1.00 |
| pub-036 | 1.00 | 1.00 |
| pub-037 | 1.00 | 1.00 |
| pub-038 | 1.00 | 1.00 |
| pub-039 | 1.00 | 1.00 |
| pub-040 | 1.00 | 1.00 |
| pub-041 | 1.00 | 1.00 |
| pub-042 | 1.00 | 1.00 |
| pub-043 | 1.00 | 1.00 |
| pub-044 | 1.00 | 1.00 |
| pub-045 | 0.67 | 0.67 |
| pub-046 | 1.00 | 1.00 |
| pub-047 | 1.00 | 1.00 |
| pub-048 | 0.08 | 0.93 |
| pub-049 | 0.00 | 0.00 |

## Recommendation

Do not adopt `R2_COMPRESS` as implemented. The fixed-cost saving is real offline, but it does not reduce tokens per question in live runs, output tokens are unchanged, and the accuracy confidence interval includes losses beyond the −1 point bar. Options: keep only the shorter tool descriptions and prompt, drop the terse-notes instruction, or run more repetitions before drawing a conclusion.
