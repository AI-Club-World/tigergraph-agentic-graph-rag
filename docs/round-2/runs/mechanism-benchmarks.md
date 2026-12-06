Also available as a web page: [open as web page](https://htmlpreview.github.io/?https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/main/docs/round-2/runs/mechanism-benchmarks.html) · [`mechanism-benchmarks.html`](mechanism-benchmarks.html) · [back to the README](../../../README.md)

_TigerGraph Agentic GraphRAG · Round 2 · benchmark record supporting the submission. Markdown twin of the HTML page: same sections, numbers and conclusions; each diagram is a standalone SVG under [`../figures/`](../figures/)._

This is the detailed record. The design-decision overview (the approach and why, the evidence, and every not-adopted trial) is [DESIGN-DECISIONS.md](../DESIGN-DECISIONS.md) ([open as web page](https://htmlpreview.github.io/?https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/main/docs/round-2/DESIGN-DECISIONS.html)).

# Every mechanism we tried, and why we submitted what we did

Over three days we built and measured 20 mechanisms on top of the agent: prompt changes, tool changes, graph additions, vector search, loop controls and answer checks. Each was switched on alone, then in combinations, and compared against a baseline run at the same time on the 50 public questions. This page records the numbers and the reasoning behind each decision. Section 6 compares Round 1 and Round 2 on accuracy and token cost.

- **±2.4 pts**: run-to-run spread of identical code: the noise every result had to beat
- **90.5 vs 64.0%**: graph tools vs text-only on the same 41 questions, at 57% of the tokens
- **~75 runs**: full public-set runs across all experiments, plus 3 hidden-set runs
- **50 / 50**: hidden answers reproduced exactly by strict replay of the submitted run

_1 · Where each mechanism plugs in_

## The agent and its switch points

The agent is a tool-calling loop. The model plans, calls fixed installed GSQL queries on TigerGraph (plus text search), reads the rows, and finishes with a status, an answer and citations. Every mechanism attaches at one of four points, marked A to D. The default configuration is the submission: the empty-result probe and loop hygiene are on, everything else is off. Three live switches remain (probe and hygiene, graph traversal off, vector search); the mechanisms that were measured and rejected were pruned from the code after evaluation and remain in the branch history. A golden-file test asserts that the default prompt and tool specs equal those of the run that produced the answers.

![Agent pipeline with mechanism attachment points](../figures/switch-points.svg)

*The planner sees only compact tool results, so mechanisms at C change the model's prompt directly. Every TigerGraph call and every model call, including embedding calls, is a traced step with its own token count.*

_2 · How we measured_

## Method: same questions, same model, paired comparisons

Accuracy is our deterministic fact-level scorer on the 50 public questions (partial credit; status must match). The hidden set was never opened by any tuning step; it was run only through the official `run.sh`.

> **The finding that shaped the method:** identical code scored between 87.8% and 95.6% across twelve runs (SD about 2.4 points). A single run cannot detect a 2-point effect. One baseline also drifted 2 points between sessions. From round 3 onwards every arm was compared per question against baseline runs made in the same time window, with a 95% bootstrap confidence interval over questions. A mechanism was adopted only if accuracy did not drop (CI at or above zero) and tokens did not rise.

![Experiment rounds in order](../figures/experiment-timeline.svg)

_3 · Results by round_

## Round 0–3: the submission and the first fixes

| Round | Version | Accuracy (public) | Tokens / q | Latency p50 / p95 | Verdict |
|---|---|---|---|---|---|
| R0 | v5 submission (model later retired) | 92.2% | 14,340 | 22.9 / 87.9 s | **superseded** model now returns HTTP 410 |
| R0 | Graph tools vs text-only (41 q) | 90.5 vs 64.0% | 15,035 vs 26,307 | 2.68 vs 5.41 TG calls | **core design** the graph is why the system works |
| R1 | Compact tool results | 92.9 → 77.6% | saved | — | **rejected** lost rows the answer needed |
| R1 | Dedup / observation masking | −7 pts | +8% / −4% | — | **rejected** no saving at 2–4 steps per question |
| R1 | Reasoning off | −4 pts | −6% | — | **rejected** |
| R1 | Block-select | −2 pts | −17% | — | **rejected** cut lists, caused re-queries |
| R1 | N-gram index, small self-hosted model (49 q) | 41.8 → 61.1% | +21% | — | **model-specific** no gain on the submission model (R6) |
| R2 | BASE (same code, current model) | 92.1% | 14,420 | 12.1 / 32.6 s | reference |
| R2 | A: bug fixes + prompt v6 | 87.2% | 14,395 | 9.3 / 28.9 s | **rejected** v6 shape line changed answer format |
| R2 | B: A + 4 features | 90.2% | 16,093 | 12.0 / 27.7 s | **rejected** +12% tokens |
| R2 | C: B + status check | 86.2% | 14,160 | 11.2 / 24.4 s | **rejected** flipped right answers to "not in corpus" |
| R3 | BASE, 3 runs (92.1 / 89.5 / 94.3) | 91.97% | 13,702 | — | reference |
| R3 | D: bug fixes, v5 prompt, 3 runs (94.2 / 89.9 / 93.3) | 92.47% | 14,022 | — | **adopted** no worse, plus correctness fixes |
| R4 | E: D + fixed order + citation filter, 3 runs | 91.5% | 14,855 | — | **rejected** pub-047 regressed 3/3; filter never fired |
| R4 | E + source resolution, 3 runs | 91.5% | 14,337 | — | **rejected** SD 3.9, more variance |
| Final | Earlier run, probe and hygiene off (code ec40c33) | 91.3% | 12,929 | 9.9 / 18.9 s | **superseded** hidden 39/4/7; its files were replaced |
| Final | Submitted run, probe and hygiene on (code 740860d), one run | 92.8% | 14,946 | 10.8 / 24.1 s | **submitted** hidden 42/2/6, 16,778 tokens, replay 50/50; a single run, not a second test of the 3 v 3 result |

## Round 5–6: every mechanism on the same footing

Round 5 tested two ideas from NVIDIA's auto-ontology project: an empty-result probe (a search that finds nothing returns the closest stored names instead) and loop hygiene (exact repeat calls are refused). Round 6 put all 15 switches on one branch and screened each against the probe-and-hygiene base, two runs per arm, then combined the survivors one at a time.

**Screen: accuracy change of each mechanism added alone**

![screen](../figures/screen.svg)

*Dot = mean change versus the pooled 6-run base (91.4%); line = 95% bootstrap CI over questions. Only lines entirely right of zero count as a gain. These screen arms ran in different time windows from the base, so the two green rows were re-tested against concurrent controls below.*

**Confirmation: against baselines run at the same time**

![confirmation](../figures/confirmation.svg)

*Vector search held up over 7 paired runs (every run scored above the control mean). Source resolution fell back inside noise once re-run; its tool was called only 3 times in 4 runs. Voting cost 3,227 extra tokens per question for no gain.*

**Token cost of the mechanisms that moved tokens**

![token-cost](../figures/token-cost.svg)

*The empty-result probe is the only mechanism with a confirmed token saving (−7.3%). Vector search costs +745 tokens per question (+5%) but lowers the slowest 5% of questions from 44.5k to 38.8k tokens.*

| Combination (2 runs, vs concurrent controls) | Accuracy | Tokens / q | Verdict |
|---|---|---|---|
| Vector search + response-length cap | +1.9 [−0.9, +4.9] | +2,811 | **no better than vector search alone** |
| Vector search + fixed result order | +1.6 [−1.3, +4.5] | +2,310 | **no better** |
| Vector search + source resolution | +1.4 [−1.0, +3.9] | +3,626 | **no better** |
| Vector search + prompt v6 wording | 0.0 [−2.9, +3.2] | +2,323 | **no better** |

_4 · What we kept_

## Why the submission looks the way it does

1. **A model that is still served.** The original v5 model was retired by the provider (HTTP 410). The submission was regenerated on a currently served model, with the empty-result probe and loop hygiene on; it matched v5 accuracy within noise at roughly half the latency.
2. **Correctness fixes over clever features.** The unknown-as-zero bug, failed calls counting as "found nothing", and silent empty results from a paused TigerGraph were fixed. Of the extra features, only the empty-result probe and loop hygiene passed (fewer tokens, accuracy within noise) and are in the submission; none of the others beat the baseline on accuracy without costing tokens.
3. **Proof instead of claims.** Every model and TigerGraph step is traced; `validate_submission` recomputes every metric; a strict replay of the shipped recording reproduced all 50 hidden answers, citations and query sequences.
4. **Honest negatives.** Twelve other mechanisms that looked good in papers or single runs were measured and dropped. This record is the evidence.

_5 · Status of each result_

## What is in the submission, and what was measured but not adopted

| Mechanism | Measured effect (public set) | Cost | Status | Reason |
|---|---|---|---|---|
| Graph tools (installed GSQL queries) as the primary retrieval path | 90.5 vs 64.0% text-only | 57% of text-only tokens | **in submission** | Core design; largest measured effect. |
| Correctness fixes (D) on the v5 prompt | 92.47 vs 91.97%, 3 v 3 | no material change | **in submission** | No accuracy loss; removes known wrong-answer paths. |
| LLM record/replay of the submitted run | hidden 50/50 reproduced | none at run time | **in submission** | Lets the submitted answers be reproduced exactly from the tagged code. |
| Vector search as an extra tool (TigerGraph vector index) | +2.3 pts [+0.4, +4.4], 7 v 7 | +745 tokens/q (+5%); needs an embedding endpoint | **live switch, off by default** | Available as a live switch (default off); not in the submitted answers. Gain measured on the public set only; it needs the optional vector layer and an embedding service. |
| Empty-result probe + loop hygiene | +0.6 pts [−1.4, +2.7] | −7.3% tokens [−1,917, −240 per q] | **in submission (default on)** | −7.3% tokens [−1,917, −240], accuracy within noise (3 v 3); regenerated run 740860d. |
| Twelve other mechanisms (voting, status check, citation filter, n-gram index, etc.) | CI includes or is below zero | most add tokens | **rejected** | No accuracy gain beyond run-to-run noise; see sections 3 and 4. |

**Known limitation.** Questions where sources disagree are the largest remaining loss (for example pub-048 scores zero in nearly every run). No mechanism we tested fixed it.

All numbers are on the 50 public questions with the hosted model recorded in each run's trace. The hidden set was run only through `run.sh` and was never used for tuning. Detailed records: `evaluated-not-adopted.md`, `ablation.md` and `improvement-batch.md` in this folder.

_6 · Round 1 vs Round 2_

## Round 1 vs Round 2: accuracy and token cost

Round 1 answered most questions on a short, fixed route and scored higher on its own question set, at a median of 2.6k tokens per question. Round 2 sends every question through the full agent loop, with a median of 11.7k. This section shows where the accuracy goes, where the tokens go, and which levers we pulled.

> **Not a like-for-like comparison.** Round 1's 0.98 is exact match on its 100-question development set, tuned over five runs (0.74 to 0.98) with no held-out score. Round 2's 92.8% is fact-level partial credit, with the status also required to match, on 50 public questions that include conflicting-source questions Round 1 never had. Token counts are provider-reported in both rounds.

- **0.98**: Round 1 exact match, 100-question development set (lookup 1.00, aggregation 1.00, temporal 1.00, multi-hop 0.96, superlative 0.90)
- **92.8%**: Round 2, public set, fact-level partial credit (self-scored); 7.2 points lost
- **2.6k**: Round 1 median tokens per question (62 of 100 questions on the direct route: 1.9k)
- **11.7k**: Round 2 median tokens per question; mean 14.9k (13.8k in, 1.2k out)

### Accuracy: where Round 2 loses its 7.2 points

Six of the ten new LA 2028 questions account for 6.0 of the 7.2 points. In them the sources disagree, a later-published page repeats an older fact, or a cutoff date decides the answer. The other four LA 2028 questions score full marks. The remaining 1.2 points are near-misses on multi-part list and series questions (scores 0.80 to 0.99).

![Points lost by Round 2 on the public set, by question category](../figures/points-lost.svg)

*Points lost per question = (1 − question score) ÷ 50 × 100, for the 12 questions that did not score 1.0. Source: `submission/round-2/score_public.json`. Round 2's lost points are concentrated in six conflict and temporal questions; the six list questions together lose 1.2.*

### Tokens: Round 1 routed first, Round 2 runs the loop every time

Round 1 chose a route from the parsed operation. A fully specified lookup took the direct route: one intent-parsing call, one query and one answer call. Only underspecified or multi-hop questions entered the loop. Round 2 has no router. The brief asks the system to plan its own steps, and rule 4 forbids question-specific rules, so every question runs the same loop, and the model decides how many steps it needs.

![Round 1 routes by parsed operation; Round 2 runs the same loop for every question](../figures/r1-vs-r2-route.svg)

*Round 1 figures: final public run, 100 questions (`archive-round-1/docs/round-1/WRITEUP.md`). Round 2 figures: `submission/round-2/answers_public.jsonl` and `metrics.json`.*

The cost follows from the loop. Call 1 is about 3k tokens before the model has done anything, and every later call resends all of it plus the history and the tool results. A question that finishes in two calls (23 of 50) costs 7.5k input tokens. Each further call costs more than the one before, because the context it resends keeps growing, and the one question that used six calls cost 59k.

![Input tokens per question by number of LLM calls, split by call](../figures/input-by-calls.svg)

*Input tokens per question, by number of LLM calls, from `answers_public.jsonl` (50 questions). Output tokens add 0.9k to 1.9k per question on top. The 6-call bar is a single question.*

### The expensive questions are the ones with nothing to find, or with conflicting sources

Ambiguous and not-in-corpus questions search widely, up to the 8-step limit, and there is no per-question token budget. The four `not_in_corpus` answers average 36.1k tokens, three times the 12.2k of the answered ones, and the two partial answers average 33.8k. The most expensive question, pub-028, is a not-in-corpus answer at 60.7k. Pub-047 (conflicting sources) took 46.2k and pub-031 (a box-office figure the corpus never gives) 38.2k. Answering "not in the corpus" honestly costs the most because the agent has to show that it looked: every one of those searches is a traced step.

![Tokens per question: typical vs the most expensive questions](../figures/expensive-questions.svg)

*Total tokens (input plus output) per question from `answers_public.jsonl`. Red bars are partial or not_in_corpus answers.*

### Levers we pulled, and what they cost in accuracy

About 3k tokens of every question is the fixed first call, and most of the rest is tool rows the answer needs. The levers that trimmed rows lost accuracy faster than they saved tokens. The numbers are from sections 3 to 5 of this page.

| Lever | Accuracy (public set) | Tokens | Verdict |
|---|---|---|---|
| Compact tool results | 92.9 → 77.6% (−15.3 pts) | saved | **rejected** lost rows the answer needed |
| Dedup / observation masking | −7 pts | +8% / −4% | **rejected** no saving at 2–4 steps per question |
| Reasoning off | −4 pts | −6% | **rejected** |
| Block-select | −2 pts | −17% | **rejected** cut lists, caused re-queries |
| Per-question token budget | not measured | — | **decided against** it would cap exactly the hard questions that need the search |
| Empty-result probe + loop hygiene | +0.6 pts [−1.4, +2.7] | −7.3% [−1,917, −240 per q] | **adopted** default on, in the submission |

### Token trials (Option C and compression)

Both trials are finished and neither was adopted. Each ran three runs with the flag on against three controls on the public set, with all six runs started together. The two flags are off by default, and the submission path is unchanged.

> **Confound, for both trials.** Six runs at once exceeded the NVIDIA rate limit, so calls failed over to Gemini, which used more tokens and scored lower in our earlier sample. The arms therefore did not run on the same model: Gemini served 37% of the control calls and 68% of the direct-route calls in the first trial, and 36% and 48% in the second. A pinned, one-run-at-a-time rerun of the first trial was stopped when NVIDIA returned 429 on a large share of questions. The overall figures below mix providers. The NVIDIA-only strata are the nearest thing to a same-model comparison, but they are small and selected, so they are indicative only.

![Accuracy and tokens per question for each arm of the two trials](../figures/trials-arms.svg)

*Mean accuracy (own scorer) and mean tokens per question, public set, 3 runs per arm. Reports: [`token-trial-direct-route.md`](token-trial-direct-route.md) and [`token-trial-compress.md`](token-trial-compress.md) in this folder (code on the unmerged branches `r2-eval-direct-route` and `r2-eval-compress`).*

**Direct route inside the agent (`R2_DIRECT_ROUTE`).** A model-chosen router sends a fully specified question to one lookup plus a compact answer call, or sends it to the full loop. Overall, accuracy fell from 92.7% to 87.6% (paired difference −5.2 points, 95% CI −10.0 to −1.2) and tokens per question did not fall (20,354 to 21,650; median 16.6k to 18.2k; 95th percentile 48.8k to 50.7k). Median latency rose from 13.4 s to 17.6 s.

The route itself works where it applies. 29% of question runs went direct and cost 4,082 tokens against 9,468 for the same questions in the control (−57%), at a score of 0.916 against 0.967. Another 11% tried the direct path and escalated. For the other 61% the router chose the agent, so its call, about 0.8k tokens, was pure overhead. The conflict and temporal questions (pub-040 to 050) all went to the agent and scored 0.801 against 0.802, so nothing was lost there. The losses are on single lookups, where the compact answer call gave less complete lists, and one escalation came from an answer call that used its whole output budget without an answer.

![Direct-route trial: tokens per question by route taken, flag on against control on the same questions](../figures/trials-direct-routes.svg)

*Direct-route trial, 150 flag-on question runs, paired with the control on the same questions. Source: [`token-trial-direct-route.md`](token-trial-direct-route.md). Provider mix differs between the arms.*

**Compression (`R2_COMPRESS`).** A terse system prompt and terse tool descriptions, with terse intermediate notes. The final answer stays in normal prose. Offline, with a proxy tokenizer rather than the model's own, the fixed input of every call fell from 2,227 to 2,038 tokens (−8.5%), and tool results were unchanged (−0.1%; they are already compact). Live, accuracy was 93.9% for the control and 93.3% with compression (−0.6 points, 95% CI −4.0 to +3.7), and tokens per question went from 19,076 to 19,718 (+3.4%). Output tokens fell by only 1.2%: the terse instruction barely changed what the model wrote, and output is the small share of the bill (1.2k of 14.9k tokens per question in the submitted run), while the fixed input of every call dominates.

The NVIDIA-only questions, unpaired and per run, look better: about 97.9% and 14.5k tokens per question for the control against about 95.9% and 11.8k with compression, roughly 2 points of accuracy for 19% fewer tokens. The subsets differ by run (26 to 36 of the 50 questions), so this is not a paired result. pub-048 rose from 0.08 to about 0.93; it is a single question and the other conflict questions did not move, so we do not read anything into it. Four questions swung between runs in each arm, so the per-question picture is noisy.

| Trial | Overall (mixed providers) | NVIDIA-only questions (indicative) | Branch | Status |
|---|---|---|---|---|
| Direct route inside the agent (option C) | accuracy −5.2 pts [−10.0, −1.2]; tokens +6% (20,354 to 21,650) | 22 questions, paired: −3.4 pts [−7.1, −0.2]; −3,027 tokens per question [−5.0k, −1.0k] | `r2-eval-direct-route` | **not adopted** |
| Prompt, result and output compression | accuracy −0.6 pts [−4.0, +3.7]; tokens +3.4% (19,076 to 19,718) | unpaired, per run: about −2 pts; about −19% tokens (14.5k to 11.8k) | `r2-eval-compress` | **not adopted** |

### Live check: vague questions in the running UI

The same token pattern shows up live. Seven questions were asked one at a time in the Round-2 page (default switches, TigerGraph live, every LLM step served by the NVIDIA provider): the cheapest, median and most expensive public questions of the submitted run, and four deliberately vague questions with no sport, Games or year. Vague questions make the agent run unfiltered queries (for example 108 rows from `medals_by_nation` and 281 from `repeat_winners` for “who won highest gold?”), and every row is resent on each later step.

| Question | Status | Tokens in / out | Latency | LLM calls | TigerGraph queries |
|---|---|---|---|---|---|
| best case, pub-014 (Kaori Icho’s titles) | answered | 6,253 / 506 | 6.2 s | 2 | 1 |
| average case, pub-008 (canoeing gold countries) | answered | 8,896 / 1,231 | 8.8 s | 2 | 1 |
| worst case, pub-028 (2028 relay, not in corpus) | not_in_corpus | 73,405 / 2,168 | 21.4 s | 7 | 7 |
| “who won highest gold?” | answered | 81,926 / 2,714 | 30.9 s | 4 | 5 |
| “who won second highest silver?” | partial | 227,359 / 7,474 | 77.9 s | 7 | 2 |
| “who is topper in swimming?” | partial | 66,156 / 5,868 | 49.7 s | 5 | 7 |
| “who is second topper in running?” | answered | 39,013 / 6,239 | 78.5 s | 4 | 6 |

Single live runs, so the figures vary run to run. Screenshots (mid-search and final result for each) and the full table: [`docs/round-2/ui/live/`](../ui/live/results.md). A possible lever, not yet tested: return the top rows plus a total count for very large results instead of all rows.

> **Conclusion.** On the NVIDIA-only questions both trade about 2 to 3 accuracy points for fewer tokens; across the mixed runs neither saved tokens. Accuracy weighs 40% in judging and efficiency 10%, so the submission keeps the full agent loop. A clean answer needs one run at a time in a quiet NVIDIA window.

