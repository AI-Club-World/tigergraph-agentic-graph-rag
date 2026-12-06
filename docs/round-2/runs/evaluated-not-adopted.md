# Evaluated, not adopted (2026-11-29)

After the first reference run run the NVIDIA model used for it was retired, so the answers could no longer be
reproduced. Prompt revision `r2-agent-v6`, the experimental feature options and a set of fixes were therefore
compared on the public set with one currently available model for every arm (TigerGraph, two workers, public
questions only, one run per cell, self-scored with `ogr.cli r2-score`). Single runs differ by about +-3 points
from run to run, so only larger or repeated differences count. No question-specific rules were added.

Arms: **BASE** = code of the reference tag (`d9c1b99`); **A** = the improvement branch with prompt v6 and all
feature flags off; **B** = A with `R2_COUNT_ROWS`, `R2_NO_NEW_EVIDENCE_STOP`, `R2_AUTHORITY_ORDER`,
`R2_NGRAM_INDEX`; **C** = B with `R2_STATUS_VERIFY`; **D** = A with prompt v5 restored and the step token cap off
(the code now on the branch, flags off).

## First comparison (one run each)

| Arm | Accuracy | tokens / q | p50 / p95 | TG calls / q | LLM calls / q | answered / partial / not_in_corpus |
|---|---|---|---|---|---|---|
| BASE | 92.1 | 14,420 | 12.1 s / 32.6 s | 2.62 | 2.74 | 43 / 2 / 5 |
| A | 87.2 | 14,395 | 9.3 s / 28.9 s | 2.66 | 2.80 | 45 / 1 / 4 |
| B | 90.2 | 16,093 | 12.0 s / 27.7 s | 2.78 | 2.94 | 44 / 3 / 3 |
| C | 86.2 | 14,160 | 11.2 s / 24.4 s | 2.62 | 2.82 | 43 / 2 / 5 |

- C (`R2_STATUS_VERIFY`) turned correct answers into `not_in_corpus` on two questions: dropped.
- B costs about 12% more tokens for no gain; A's losses were first read as an effect of the v6 answer-shape line,
  but a repeated BASE run shows the same shape losses (noise), so v6 was not shown to be the cause.
- The fixes in A (unknown counts as `None`, zeros kept, citation back-fill) coincided with gains on three
  questions that BASE had missed or answered partly, but BASE runs also reached them on some repeats.

## Repeated comparison, BASE against D (three runs each)

| Run | Accuracy | tokens / q |
|---|---|---|
| BASE | 92.1 | 14,420 |
| BASE2 | 89.5 | 13,351 |
| BASE3 | 94.3 | 13,334 |
| D1 | 94.2 | 14,045 |
| D2 | 89.9 | 13,810 |
| D3 | 93.3 | 14,212 |

BASE mean 91.97 (sd 2.4, range 89.5-94.3, 13,702 tokens/q); D mean 92.47 (sd 2.27, range 89.9-94.2, 14,022
tokens/q): +0.5 points and +2.3% tokens, which is not distinguishable from noise. Decision: D is "no worse, plus
the fixes". It is adopted for repeatability, because the model behind the first reference run is retired, not
because it is more accurate. v6, the feature options (flags stay off) and the step token cap (off by default)
are kept as experiments only.

## Round 3: canonical ordering, citation filter and source resolution (three runs per arm)

Two further changes were evaluated against D, three runs each, public questions only, the same still-served
model for every arm, paired bootstrap over the questions:

- **E** = D plus a canonical order of tool results (every tool result sorted by a stable key before the model
  sees it) and a citation-support filter (a cited document must share a number or a distinctive word with the
  answer).
- **E+SR** = E plus load-time source resolution (`R2_SOURCE_RESOLUTION`: a `resolve_source_records` tool over
  source/supersedes/contradicts data). The graph data and the tool were built on the branch `r2-graph-sources`.

| Arm | Accuracy (mean of 3) | sd | tokens / q | Instability index |
|---|---|---|---|---|
| BASE | 92.0 | 2.40 | 13,702 | 7 |
| D | 92.5 | 2.27 | 14,022 | 6 |
| E | 91.5 | 0.99 | 14,855 | 8 |
| E+SR | 91.5 | 3.91 | 14,337 | 9 |

Per-run public accuracy (%): E 92.0, 90.4, 92.2; E+SR 91.2, 95.6, 87.8 (BASE and D runs are listed above). Over the twelve runs of BASE, D, E and E+SR the range is 87.8 to 95.6.

- E against D: -0.010 with a 95% confidence interval of -0.054 to +0.024 (as reported by the evaluation runner);
  the paired intervals of the arms straddle zero, so there is no measurable accuracy gain.
- Canonical ordering did not reduce run-to-run instability, and `pub-047` regressed in all three runs under it.
- The citation filter never fired on these runs, so it had no effect to measure.
- Source resolution gave no gain and more variance (sd 3.91 against 0.99 for E).

Decision: none of the behaviour-changing additions is adopted. The reference agent keeps the behaviour of D
(code `39a5c6c`). Source resolution is evaluated, not adopted; its graph data and code remain on the branch
`r2-graph-sources`. Only changes with no effect on the agent's behaviour were kept: the LLM record/replay cache
(off by default), the evidence-chain and multi-run analysis scripts, the configuration fixes and the documentation.

## Full benchmark record

The decision record that ties these runs together, with diagrams, is [`../DESIGN-DECISIONS.md`](../DESIGN-DECISIONS.md).

All rounds, including the later combination screen (vector search, empty-result probe, loop hygiene and the
other switches), are collected with diagrams in [`mechanism-benchmarks.html`](mechanism-benchmarks.html).

The code for rejected mechanisms was removed after evaluation; it remains in branch history (`r2-improve-combo`).

## Token trials and live vague-question check

Two token-reduction trials (a model-chosen direct route, and prompt/result/output compression) were measured
against concurrent controls and not adopted: see [`token-trial-direct-route.md`](token-trial-direct-route.md),
[`token-trial-compress.md`](token-trial-compress.md) and the "Round 1 vs Round 2" section of
[`mechanism-benchmarks.html`](mechanism-benchmarks.html). A live check of seven questions in the running UI,
with screenshots, is in [`../ui/live/results.md`](../ui/live/results.md).
