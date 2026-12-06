# Design decisions: what we built, why, and what we tried and did not adopt

Also available as a web page: [open as web page](https://htmlpreview.github.io/?https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/main/docs/round-2/DESIGN-DECISIONS.html) · [`DESIGN-DECISIONS.html`](DESIGN-DECISIONS.html) · [back to the README](../../README.md)

Round 2 asks a system to plan its own steps, query a TigerGraph graph built from the corpus, and return a cited answer with a full trace. Ours does that with one agent loop over ten installed GSQL queries, and it was built the way we would build anything we expected to be checked: every change was measured against concurrent controls, every default has a number behind it, and every idea that did not earn its place is recorded with its result. This page covers the approach and why, how we measured, what was adopted, every trial that was not, and the limits that remain. Every number comes from a file in this repository; the source is named under each table and figure. The detailed record of every experiment, with all its charts, is [`runs/mechanism-benchmarks.md`](runs/mechanism-benchmarks.md) (web page: [`mechanism-benchmarks.html`](https://htmlpreview.github.io/?https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/main/docs/round-2/runs/mechanism-benchmarks.html)).

| **92.8%** | **50 / 50** | **±2.4 pts** | **90.5 vs 64.0%** |
|---|---|---|---|
| public set, self-scored: fact-level partial credit, status must match | hidden answers reproduced exactly by strict replay of the submitted run | run-to-run spread of identical code: the noise every result had to beat | graph tools vs text-only on the same 41 questions, at 57% of the tokens |

**Highlights**

- **Ahead on the same LLM and graph.** On the 50 public questions the agent scores 92.8%: 22 points above GraphRAG (70.5%) and 64 above basic RAG (29.1%), with the right status on 48 of 50 questions against 34 and 18 ([`COMPARISON.md`](../../submission/round-2/baselines/COMPARISON.md)).
- **Exactly reproducible.** All 50 hidden answers, with their citations and TigerGraph query sequences, are reproduced identically by strict replay of the recorded model responses, with TigerGraph queried live ([`RUN-INFO.md`](../../submission/round-2/RUN-INFO.md)).
- **Measured, not asserted.** Identical code scored 87.8% to 95.6% across twelve runs, so every change was judged per question against concurrent controls, with 95% bootstrap intervals.
- **Only what earned its place.** 20 mechanisms were evaluated; the empty-result probe with loop hygiene (7.3% fewer tokens, accuracy within noise) is the only one on by default, and vector search (+2.3 points) is an optional switch.
- **The graph pays for itself.** Graph tools scored 90.5% against 64.0% for text-only tools on the same 41 questions, at 57% of the tokens.
- **Honest and traceable.** The agent answers `not_in_corpus` instead of guessing, cites only documents a tool returned, and records every model call and TigerGraph query as a trace step (298 query-log lines for 298 trace steps).

**Contents:** [Decisions at a glance](#glance) · [A. Approach](#approach) · [B. Evaluation](#method) · [C. Adopted](#adopted) · [D. Not adopted](#not-adopted) · [E. Live UI check](#live) · [F. Limitations](#limits)

<a id="glance"></a>

## At a glance: the decisions

| Decision | What we chose | Why | Evidence |
|---|---|---|---|
| Retrieval | Every retrieval step is an installed GSQL query on TigerGraph | List, count and superlative questions need every matching row | 90.5 vs 64.0% against text-only, 57% of the tokens (A.1) |
| Control flow | One model-driven loop for every question, no router in code | The brief asks the system to plan its own steps and rule 4 forbids question-specific rules; a model-chosen shortcut lost accuracy | Direct route −5.2 pts [−10.0, −1.2] (D.4) |
| Honesty | Three statuses, deterministic guards on the final answer, every step traced | A wrong answer and an honest "not in the corpus" must be told apart | 44 / 2 / 4 public, 42 / 2 / 6 hidden (A.4) |
| On by default | Empty-result probe and loop hygiene | Fewer tokens, accuracy within noise | −7.3% tokens [−1,917, −240]; +0.6 pts [−1.4, +2.7] (C) |
| Off by default | Vector search (live switch), graph traversal off (ablation), direct route, compression | Not confirmed on the same model, or no net token saving | D.2 to D.4 |
| Evidence standard | Paired per-question comparison against concurrent controls, 95% bootstrap CIs | Identical code scored 87.8% to 95.6% across twelve runs | B |
| Reproducibility | Tag, run scripts, recorded model responses, strict replay, golden tests | A submitted answer can be regenerated and checked | 50 of 50 identical (A.5) |

<a id="approach"></a>

## A. The current approach, and why

### A.1 One build step, one agent loop, TigerGraph on every answer

`./build.sh` reads `corpus.jsonl` in one deterministic pass (no model, no embeddings) and loads a TigerGraph graph. `./run.sh` then answers each question with an agent loop. Every retrieval step is one installed GSQL query, so TigerGraph is on every answer path; the model is used only by `run.sh`.

![Round 2 system: one build step, one agent loop, every retrieval step a TigerGraph query](figures/architecture.svg)

*Components: `docs/round-2/ARCHITECTURE-SPEC.md` and `SOLUTION-DESIGN.md`. Graph counts: `submission/round-2/graph_counts.json`.*

**Why a graph.** List, count and "which has the most" questions need every matching row, which a top-k text retriever cannot guarantee. On the same 41 questions the graph tools scored 90.5% against 64.0% for a text-only toolset, at 57% of the tokens (15,035 against 26,307 per question) and 2.68 against 5.41 TigerGraph calls; nine text-only questions failed on provider rate limits even after resuming, so both columns use the same 41 ([`runs/ablation.md`](runs/ablation.md)). Round 1 showed the same pattern: exact match on aggregation 0.14 for text retrieval against 1.00 with the graph, and 0.00 against 0.90 on superlatives ([`archive-round-1/docs/round-1/WRITEUP.md`](../../archive-round-1/docs/round-1/WRITEUP.md)).

### A.2 The agent loop, and why there is no router

The model gets a short, general system prompt (about 0.7k tokens) and the question, plans, and calls tools, several at once when they are independent. It reads each result as compact JSON and decides the next call, then ends with `finish`. At most 8 tool calls are allowed (`R2_MAX_STEPS`), then a final `finish` is forced. Three empty searches in a row put a note in the tool result telling the model to finish; five force it.

![The agent loop and the guards on its final answer](figures/agent-loop.svg)

*Source: `backend/src/ogr/r2/agent.py` and `tools.py`; token sizes measured from `submission/round-2/answers_public.jsonl` (section D.3).*

The prompt rules are general and carry no question content: use only what the tools return; lists must be complete; three statuses; an unknown value is not zero; authority order official > operational > secondary > unreliable, and a later publication does not override a more authoritative one; provisional is not final; effective time differs from publication time; registered is not competed; cite the doc ids the tools returned.

**Why one loop and no router.** The brief asks the system to plan its own steps, and rule 4 forbids question-specific rules: no regexes on question wording, no question IDs, no answers in code ([`PROBLEM-STATEMENT.md`](PROBLEM-STATEMENT.md)). Round 1 routed by the parsed operation and was cheaper per question; Round 2 pays for the loop on every question, and section D.3 measures that cost. A model-chosen shortcut inside the loop was tried and not adopted (D.4).

### A.3 The tools: one installed GSQL query each

| Tool | Answers | Installed query |
|---|---|---|
| `find_events` | Events by sport, year, season or name: medallists, nations, competitors, venue | `r2_find_events` |
| `medals_by_nation` | Medal counts per NOC for a sport, year or season | `r2_medals_by_nation` |
| `event_series` | One row per edition of an event, with the maximum and minimum | `r2_event_series` |
| `athlete_medals` | An athlete's medals | `r2_athlete_medals` |
| `repeat_winners` | Athletes who won the same event at two or more Games | `r2_repeat_winners` |
| `entity_facts` | Infobox facts of non-Olympic entities (films, office holders, people) by name | `r2_entity_facts` |
| `find_entities` | Entities by type, predicate or value | `r2_find_entities` |
| `source_records` | The 39 LA 2028 source records about an event, with authority class and publication time | `r2_source_records` |
| `text_search` | Keyword search over the text chunks | `r2_text_search` |
| `read_document` | A document's chunks in order | `r2_read_document` |
| `rank_rows` | Sorts or ranks an earlier result in Python (a `tigergraph: false` trace step) | local helper |
| `finish` | Ends the loop with status, answer, explanation and citations | none |

Source records carry a deterministic authority class (`official`, `operational`, `secondary`, `unreliable`) from a general lexicon over their `Source:` line. They are not extracted by a model at build time; the answering model weighs them. Parameters and row shapes: [`SOLUTION-DESIGN.md`](SOLUTION-DESIGN.md) section 3.

### A.4 Statuses and honesty

| Status | Meaning | Public set | Hidden set |
|---|---|---:|---:|
| `answered` | The corpus gives what was asked, even if many rows had to be compared | 44 | 42 |
| `partial` | Some requested parts are missing, or the only accounts are unverified, unreliable or conflicting; found and missing items are listed separately | 2 | 2 |
| `not_in_corpus` | The specific thing asked for is absent even though related context exists; the answer is null | 4 | 6 |

Counts are from the submitted run (`submission/round-2/RUN-INFO.md`). The guards in the loop diagram are deterministic: a citation survives only if a tool returned that doc id for this question, `not_in_corpus` forces a null answer, and when a final answer names no valid doc id the agent cites its last tool result and records the back-fill as a trace step (5 of 50 public and 6 of 50 hidden answers). A failed call is never counted as "found nothing", and a row without a value is unknown, not zero.

### A.5 Reproducibility

![How a submitted answer can be reproduced and checked](figures/reproducibility.svg)

*Source: `submission/round-2/RUN-INFO.md`, `README.md` ("Reproducing the submission exactly").*

- **Same code and settings for both sets.** Both runs used `FRESH=1 ./run.sh`, one worker, default `R2_MAX_STEPS`, temperature 0, no resume.
- **Everything is traced.** Every model call and every TigerGraph call is a trace step with its own token count; the query log has 298 lines, equal to the 298 TigerGraph steps in the two answer files.
- **Recorded model responses.** The hidden run recorded its 150 model responses (`llm_cache_hidden.jsonl`). A strict replay from that file with live TigerGraph reproduced all 50 answers, citations, query names, parameters and row counts, and the tool sequence of every trace.
- **Metrics are recomputed, not trusted.** `validate_submission` recomputes every metric from the answer files and checks the query log against the traces.
- **Defaults are pinned by tests.** Golden-file tests assert that the default system prompt and tool specs equal those of the run that produced the answers.
- **What the tag is.** The tag `round2-submission` sits on a later commit than the run, which also holds the live switches, the web UI and API round and pruned code; the answer path is unchanged ("Code after this run" in [`RUN-INFO.md`](../../submission/round-2/RUN-INFO.md)).

### A.6 Default switches

| Switch | Default | Environment | What it does | Evidence |
|---|---|---|---|---|
| `probe_hygiene` | on | `R2_EMPTY_PROBE`, `R2_LOOP_HYGIENE` | An empty search also lists the nearest stored values; an exact repeat of an earlier tool call is not run again | −7.3% tokens, accuracy within noise (C) |
| `graph_off` | off | `R2_TOOLSET=text_only` | Only `text_search` and `read_document` (text search still runs as a TigerGraph query): an ablation of graph traversal | 90.5 vs 64.0% (A.1) |
| `vector_search` | off | `R2_SEMANTIC_SEARCH=tool` | Adds `semantic_search` over stored chunk embeddings; needs the vectors (`./build.sh --embeddings`) and an embedding service | +2.3 pts, +745 tokens per question (D.2) |

The defaults live in code, not in `.env`, and every other experimental flag was removed after evaluation (the code remains in branch history). The three switches can also be set per request in the web page, the API (`mechanisms`) and the CLI (`--mechanisms`); each answer then records the switches it ran with, and a replay run refuses a non-default setting.

![Agent pipeline with mechanism attachment points](figures/switch-points.svg)

*The planner sees only compact tool results, so mechanisms at C change the model's prompt directly. Every TigerGraph call and every model call, including embedding calls, is a traced step with its own token count.*

| Point | Where | Mechanisms measured there |
|---|---|---|
| A | Prompt and loop | prompt wording and shape lines, step cap, stop-when-nothing-new, loop hygiene, reasoning off |
| B | Tools and graph | vector search, source resolution, counting tool, n-gram index, official-source ordering |
| C | Result shaping | empty-result probe, fixed result order, compaction, dedup, observation masking, block-select |
| D | Finish | status check, voting, citation filter, back-fill |

<a id="method"></a>

## B. How we evaluated

Accuracy is our deterministic fact-level scorer on the 50 public questions (partial credit; the status must match). The public set was split by style into a development part and a check part that was run only at the end. The hidden set was never opened by any tuning step: it was run only through the official `run.sh`.

> **The finding that shaped the method.** Identical code scored between 87.8% and 95.6% across twelve runs (SD about 2.4 points). A single run cannot detect a 2-point effect, and one baseline also drifted 2 points between sessions.

| Arm (identical code per row) | Runs (public accuracy %) | Mean | SD |
|---|---:|---:|---:|
| BASE | 92.1, 89.5, 94.3 | 91.97 | 2.40 |
| D (bug fixes, prompt v5) | 94.2, 89.9, 93.3 | 92.47 | 2.27 |
| E (D + fixed order + citation filter) | 92.0, 90.4, 92.2 | 91.5 | 0.99 |
| E + source resolution | 91.2, 95.6, 87.8 | 91.5 | 3.91 |

Source: [`runs/evaluated-not-adopted.md`](runs/evaluated-not-adopted.md). From round 3 onwards every arm was compared per question against baseline runs made in the same time window, with a 95% bootstrap confidence interval over questions. A mechanism was adopted only if accuracy did not drop (the interval at or above zero, or its lower bound no lower than about −1 point in the later trials) and tokens fell or did not rise. All arms used a model that is still served; the first submission's model was retired by the provider (HTTP 410), so its figures can no longer be reproduced.

![Experiment rounds in order](figures/experiment-timeline.svg)

*The order in which the rounds were run; section D lists the results.*

<a id="adopted"></a>

## C. What we adopted, with the evidence

- **Graph tools as the primary retrieval path.** 90.5 vs 64.0% on the same 41 questions, 57% of the tokens (A.1). The largest measured effect.
- **Correctness fixes.** An unknown count is no longer read as zero, a failed call no longer counts as "found nothing", and a paused TigerGraph no longer yields silent empty results. Arm D (fixes on the v5 prompt) scored 92.47% against 91.97% for BASE over three runs each: no measurable difference, adopted because it removes known wrong-answer paths.
- **Tolerant text search and the v5 prompt.** Word-based term matching and tolerant sport filters took empty `text_search` calls from 39 of 55 to 8 of 33. Public accuracy rose from 88.8% to between 90.0% and 92.6% over three runs, at 10 to 16% more tokens; the accuracy gain was judged to outweigh the extra tokens ([`runs/improvement-batch.md`](runs/improvement-batch.md)).
- **Empty-result probe and loop hygiene, on by default.** Three runs against three on the public set, same model, paired: tokens per question −7.3% (95% CI −1,917 to −240) at accuracy 92.4 against 91.8 (+0.6, CI −1.4 to +2.7). The probe fired 21 to 25 times per run, and the duplicate refusal never fired ([`runs/probe-hygiene-adopted.md`](runs/probe-hygiene-adopted.md)).
- **Recorded model responses and strict replay**, so the hidden answers can be regenerated from the tagged code (A.5).

| Run | Public accuracy (self-scored) | Tokens per question, public / hidden | Hidden statuses (answered / partial / not_in_corpus) |
|---|---:|---:|---:|
| **Submitted**, probe and hygiene on (code 740860d) | 92.8% | 14,946 / 16,778 | 42 / 2 / 6 |
| Earlier run, probe and hygiene off (code ec40c33) | 91.3% | 12,929 / 19,066 | 39 / 4 / 7 |
| First submission, model since retired (code a9b91f2) | 92.2% | 14,340 / 16,454 | 43 / 3 / 4 |

Single runs differ by about ±3 points and several hundred tokens, so this table is not a second test of the 3 against 3 comparison above: public tokens went up against the earlier run and hidden tokens went down. Source: `submission/round-2/RUN-INFO.md`, `metrics.json`.

<a id="not-adopted"></a>

## D. Everything we tried and did not adopt

Over three days we built and measured 20 mechanisms on top of the agent: prompt changes, tool changes, graph additions, vector search, loop controls and answer checks. Each was switched on alone, then in combinations, and compared against a baseline run at the same time on the 50 public questions.

### D.1 The ledger, round by round

R0 to R6 are the rounds of experiments run on the Round 2 agent, not the hackathon's Round 1 and Round 2.

| Round | Version | Accuracy (public) | Tokens / q | Latency p50 / p95 | Verdict |
|---|---|---:|---:|---:|---|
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

Source: [`runs/evaluated-not-adopted.md`](runs/evaluated-not-adopted.md), [`runs/improvement-batch.md`](runs/improvement-batch.md), [`runs/ablation.md`](runs/ablation.md).

### D.2 Screen and confirmation: every mechanism on the same footing

Round 5 tested two ideas from NVIDIA's auto-ontology project: an empty-result probe (a search that finds nothing returns the closest stored names instead) and loop hygiene (exact repeat calls are refused). Round 6 put all 15 switches on one branch and screened each against the probe-and-hygiene base, two runs per arm, then combined the survivors one at a time.

![Screen: accuracy change of each mechanism added alone](figures/screen.svg)

*Dot = mean change versus the pooled 6-run base (91.4%); line = 95% bootstrap CI over questions. Only lines entirely right of zero count as a gain. These screen arms ran in different time windows from the base, so the two green rows were re-tested against concurrent controls below.*

| Mechanism (screen, 2 runs each) | Accuracy change, points [95% CI] | Result |
|---|---|---|
| Vector search (tool) | +2.9 [+0.9, +5.2] | confirmed against concurrent controls: **live switch, off by default** |
| Source resolution | +2.6 [+0.3, +5.1] | did not hold on re-test (+1.7 [−0.6, +4.3], 4 runs): **not adopted** |
| Vector search (fallback) | +1.6 [−0.7, +4.0] | CI includes zero: **not adopted** |
| Fixed result order | +1.3 [−1.3, +4.0] | CI includes zero; pub-047 regressed 3 of 3 in the three-run arm that added it with the citation filter: **not adopted** |
| Prompt v6 wording | +0.9 [−2.1, +4.0] | CI includes zero: **not adopted** |
| Counting tool | +0.8 [−2.4, +3.8] | CI includes zero, +3,596 tokens per question: **not adopted** |
| Response-length cap | +0.7 [−2.1, +3.3] | CI includes zero: **not adopted** |
| Answer-shape line | −0.4 [−4.4, +3.3] | CI includes zero: **not adopted** |
| Citation filter | −0.8 [−6.0, +3.7] | CI includes zero; never fired in the three-run test: **not adopted** |
| Status check | −1.0 [−4.9, +2.2] | turned correct answers into not_in_corpus: **not adopted** |
| Stop when nothing new | −1.6 [−5.3, +1.4] | CI includes zero: **not adopted** |
| Official-source ordering | −2.1 [−5.9, +1.4] | CI includes zero: **not adopted** |
| N-gram index | −2.3 [−6.6, +1.4] | CI includes zero; no gain on the submission model: **not adopted** |

Source: the screen chart in [`runs/mechanism-benchmarks.html`](runs/mechanism-benchmarks.html) and [`runs/evaluated-not-adopted.md`](runs/evaluated-not-adopted.md).

![Confirmation: accuracy change against concurrent controls](figures/confirmation.svg)

*Vector search held up over 7 paired runs (every run scored above the control mean). Source resolution fell back inside noise once re-run; its tool was called only 3 times in 4 runs. Voting cost 3,227 extra tokens per question for no gain.*

![Token cost of the mechanisms that moved tokens](figures/token-cost.svg)

*The empty-result probe is the only mechanism with a confirmed token saving (−7.3%). Vector search costs +745 tokens per question (+5%) but lowers the slowest 5% of questions from 44.5k to 38.8k tokens.*

| Combination (2 runs, vs concurrent controls) | Accuracy | Tokens / q | Verdict |
|---|---:|---:|---|
| Vector search + response-length cap | +1.9 [−0.9, +4.9] | +2,811 | **no better than vector search alone** |
| Vector search + fixed result order | +1.6 [−1.3, +4.5] | +2,310 | **no better** |
| Vector search + source resolution | +1.4 [−1.0, +3.9] | +3,626 | **no better** |
| Vector search + prompt v6 wording | 0.0 [−2.9, +3.2] | +2,323 | **no better** |

**Vector search is the one mechanism with a measured accuracy gain** (+2.3 points [+0.4, +4.4] over 7 paired runs, +745 tokens per question [+110, +1,421]). It is a live switch, off by default, and is not in the submitted answers: the gain was measured on the public set only, and it needs an optional layer (the vectors in the graph and an embedding service). The page checks availability and a request that turns it on while it is unavailable gets an error, never a silent fallback. Adding a second mechanism to vector search did not improve on it.

### D.3 Round 1 against Round 2: accuracy and token cost

Round 1 answered most questions on a short, fixed route and scored higher on its own question set, at a median of 2.6k tokens per question. Round 2 sends every question through the full agent loop, with a median of 11.7k.

> **Not a like-for-like comparison.** Round 1's 0.98 is exact match on its 100-question development set, tuned over five runs (0.74 to 0.98) with no held-out score. Round 2's 92.8% is fact-level partial credit, with the status also required to match, on 50 public questions that include conflicting-source questions Round 1 never had. Token counts are provider-reported in both rounds.

|  | Round 1 | Round 2 |
|---|---|---|
| Accuracy | 0.98 exact match, 100-question development set (lookup 1.00, aggregation 1.00, temporal 1.00, multi-hop 0.96, superlative 0.90) | 92.8% fact-level partial credit, public set; 7.2 points lost |
| Tokens per question | median 2.6k (62 of 100 questions on the direct route: 1.9k; the 38 loop questions: 7.4k) | median 11.7k, mean 14.9k (13.8k in, 1.2k out) |

### Where Round 2 loses its 7.2 points

Six of the ten new LA 2028 questions account for 6.0 of the 7.2 points. In them the sources disagree, a later-published page repeats an older fact, or a cutoff date decides the answer. The other four LA 2028 questions score full marks. The remaining 1.2 points are near-misses on multi-part list and series questions (scores 0.80 to 0.99).

![Points lost by Round 2 on the public set, by question](figures/points-lost.svg)

*Points lost per question = (1 − question score) ÷ 50 × 100, for the 12 questions that did not score 1.0. Source: `submission/round-2/score_public.json`.*

### Where the tokens go: Round 1 routed first, Round 2 runs the loop every time

Round 1 chose a route from the parsed operation. A fully specified lookup took the direct route: one intent-parsing call, one query and one answer call. Only underspecified or multi-hop questions entered the loop. Round 2 has no router, so every question runs the same loop and the model decides how many steps it needs.

![Round 1 routes by parsed operation; Round 2 runs the same loop for every question](figures/r1-vs-r2-route.svg)

*Round 1 figures: final public run, 100 questions (`archive-round-1/docs/round-1/WRITEUP.md`). Round 2 figures: `submission/round-2/answers_public.jsonl` and `metrics.json`.*

The cost follows from the loop. Call 1 is about 3k tokens before the model has done anything, and every later call resends all of it plus the history and the tool results. A question that finishes in two calls (23 of 50) costs 7.5k input tokens. Each further call costs more than the one before, because the context it resends keeps growing, and the one question that used six calls cost 59k.

![Input tokens per question by number of LLM calls](figures/input-by-calls.svg)

*Input tokens per question, by number of LLM calls, from `answers_public.jsonl` (50 questions). Output tokens add 0.9k to 1.9k per question on top. The 6-call bar is a single question.*

### The expensive questions have nothing to find, or conflicting sources

Ambiguous and not-in-corpus questions search widely, up to the 8-step limit, and there is no per-question token budget. The four `not_in_corpus` answers average 36.1k tokens, three times the 12.2k of the answered ones, and the two partial answers average 33.8k. The most expensive question, pub-028, is a not-in-corpus answer at 60.7k. Pub-047 (conflicting sources) took 46.2k and pub-031 (a box-office figure the corpus never gives) 38.2k. Answering "not in the corpus" honestly costs the most because the agent has to show that it looked: every one of those searches is a traced step.

![Tokens per question: typical against the most expensive questions](figures/expensive-questions.svg)

*Total tokens (input plus output) per question from `answers_public.jsonl`. Red bars are partial or not_in_corpus answers.*

### Levers we pulled, and what they cost in accuracy

About 3k tokens of every question is the fixed first call, and most of the rest is tool rows the answer needs. The levers that trimmed rows lost accuracy faster than they saved tokens.

| Lever | Accuracy (public set) | Tokens | Verdict |
|---|---:|---:|---|
| Compact tool results | 92.9 → 77.6% (−15.3 pts) | saved | **rejected** lost rows the answer needed |
| Dedup / observation masking | −7 pts | +8% / −4% | **rejected** no saving at 2–4 steps per question |
| Reasoning off | −4 pts | −6% | **rejected** |
| Block-select | −2 pts | −17% | **rejected** cut lists, caused re-queries |
| Per-question token budget | not measured | — | **decided against** it would cap exactly the hard questions that need the search |
| Empty-result probe + loop hygiene | +0.6 pts [−1.4, +2.7] | −7.3% [−1,917, −240 per q] | **adopted** default on, in the submission |

### D.4 The two token trials: direct route and compression

Both trials are finished and neither was adopted. Each ran three runs with the flag on against three controls on the public set, with all six runs started together. The two flags are off by default, and the submission path is unchanged.

> **Confound, for both trials.** Six runs at once exceeded the NVIDIA rate limit, so calls failed over to Gemini, which used more tokens and scored lower in our earlier sample. The arms therefore did not run on the same model: Gemini served 37% of the control calls and 68% of the direct-route calls in the first trial, and 36% and 48% in the second. A pinned, one-run-at-a-time rerun of the first trial was stopped when NVIDIA returned 429 on a large share of questions. The overall figures mix providers. The NVIDIA-only strata are the nearest thing to a same-model comparison, but they are small and selected, so they are indicative only.

![Accuracy and tokens per question for each arm of the two token trials](figures/trials-arms.svg)

*Mean accuracy (own scorer) and mean tokens per question, public set, 3 runs per arm. Reports: [`runs/token-trial-direct-route.md`](runs/token-trial-direct-route.md) and [`runs/token-trial-compress.md`](runs/token-trial-compress.md) (code on the unmerged branches `r2-eval-direct-route` and `r2-eval-compress`).*

**Direct route inside the agent (`R2_DIRECT_ROUTE`).** A model-chosen router sends a fully specified question to one lookup plus a compact answer call, or sends it to the full loop. Overall, accuracy fell from 92.7% to 87.6% (paired difference −5.2 points, 95% CI −10.0 to −1.2) and tokens per question did not fall (20,354 to 21,650; median 16.6k to 18.2k; 95th percentile 48.8k to 50.7k). Median latency rose from 13.4 s to 17.6 s.

The route itself works where it applies. 29% of question runs went direct and cost 4,082 tokens against 9,468 for the same questions in the control (−57%), at a score of 0.916 against 0.967. Another 11% tried the direct path and escalated. For the other 61% the router chose the agent, so its call, about 0.8k tokens, was pure overhead. The conflict and temporal questions (pub-040 to 050) all went to the agent and scored 0.801 against 0.802, so nothing was lost there. The losses are on single lookups, where the compact answer call gave less complete lists, and one escalation came from an answer call that used its whole output budget without an answer.

![Direct-route trial: tokens per question by route taken](figures/trials-direct-routes.svg)

*Direct-route trial, 150 flag-on question runs, paired with the control on the same questions. Source: `runs/token-trial-direct-route.md`. Provider mix differs between the arms.*

**Compression (`R2_COMPRESS`).** A terse system prompt and terse tool descriptions, with terse intermediate notes. The final answer stays in normal prose. Offline, with a proxy tokenizer rather than the model's own, the fixed input of every call fell from 2,227 to 2,038 tokens (−8.5%), and tool results were unchanged (−0.1%; they are already compact). Live, accuracy was 93.9% for the control and 93.3% with compression (−0.6 points, 95% CI −4.0 to +3.7), and tokens per question went from 19,076 to 19,718 (+3.4%). Output tokens fell by only 1.2%: the terse instruction barely changed what the model wrote, and output is the small share of the bill (1.2k of 14.9k tokens per question in the submitted run), while the fixed input of every call dominates.

The NVIDIA-only questions, unpaired and per run, look better: about 97.9% and 14.5k tokens per question for the control against about 95.9% and 11.8k with compression, roughly 2 points of accuracy for 19% fewer tokens. The subsets differ by run (26 to 36 of the 50 questions), so this is not a paired result. pub-048 rose from 0.08 to about 0.93; it is a single question and the other conflict questions did not move, so we do not read anything into it. Four questions swung between runs in each arm, so the per-question picture is noisy.

| Trial | Overall (mixed providers) | NVIDIA-only questions (indicative) | Branch | Status |
|---|---|---|---|---|
| Direct route inside the agent (option C) | accuracy −5.2 pts [−10.0, −1.2]; tokens +6% (20,354 to 21,650) | 22 questions, paired: −3.4 pts [−7.1, −0.2]; −3,027 tokens per question [−5.0k, −1.0k] | `r2-eval-direct-route` | **not adopted** |
| Prompt, result and output compression | accuracy −0.6 pts [−4.0, +3.7]; tokens +3.4% (19,076 to 19,718) | unpaired, per run: about −2 pts; about −19% tokens (14.5k to 11.8k) | `r2-eval-compress` | **not adopted** |

> **Conclusion.** On the NVIDIA-only questions both trade about 2 to 3 accuracy points for fewer tokens; across the mixed runs neither saved tokens. Accuracy weighs 40% in judging and efficiency 10%, so the submission keeps the full agent loop. A clean answer needs one run at a time in a quiet NVIDIA window.

### D.5 Status of every result

| Mechanism | Measured effect (public set) | Cost | Status | Reason |
|---|---:|---|---|---|
| Graph tools (installed GSQL queries) as the primary retrieval path | 90.5 vs 64.0% text-only | 57% of text-only tokens | **in submission** | Core design; largest measured effect. |
| Correctness fixes (D) on the v5 prompt | 92.47 vs 91.97%, 3 v 3 | no material change | **in submission** | No accuracy loss; removes known wrong-answer paths. |
| LLM record/replay of the submitted run | hidden 50/50 reproduced | none at run time | **in submission** | Lets the submitted answers be reproduced exactly from the tagged code. |
| Vector search as an extra tool (TigerGraph vector index) | +2.3 pts [+0.4, +4.4], 7 v 7 | +745 tokens/q (+5%); needs an embedding endpoint | **live switch, off by default** | Available as a live switch (default off); not in the submitted answers. Gain measured on the public set only; it needs the optional vector layer and an embedding service. |
| Empty-result probe + loop hygiene | +0.6 pts [−1.4, +2.7] | −7.3% tokens [−1,917, −240 per q] | **in submission (default on)** | −7.3% tokens [−1,917, −240], accuracy within noise (3 v 3); regenerated run 740860d. |
| Twelve other mechanisms (voting, status check, citation filter, n-gram index, etc.) | CI includes or is below zero | most add tokens | **rejected** | No accuracy gain beyond run-to-run noise; see D.1 and D.2. |

<a id="live"></a>

## E. Live check in the running UI

The same token pattern shows up live. Seven questions were asked one at a time in the Round-2 page (default switches, TigerGraph live, every LLM step served by the NVIDIA provider): the cheapest, median and most expensive public questions of the submitted run, and four deliberately vague questions with no sport, Games or year. Vague questions make the agent run unfiltered queries (for example 108 rows from `medals_by_nation` and 281 from `repeat_winners` for "who won highest gold?"), and every row is resent on each later step.

| Question | Status | Tokens in / out | Latency | LLM calls | TigerGraph queries |
|---|---|---:|---:|---:|---:|
| best case, pub-014 (Kaori Icho’s titles) | answered | 6,253 / 506 | 6.2 s | 2 | 1 |
| average case, pub-008 (canoeing gold countries) | answered | 8,896 / 1,231 | 8.8 s | 2 | 1 |
| worst case, pub-028 (2028 relay, not in corpus) | not_in_corpus | 73,405 / 2,168 | 21.4 s | 7 | 7 |
| “who won highest gold?” | answered | 81,926 / 2,714 | 30.9 s | 4 | 5 |
| “who won second highest silver?” | partial | 227,359 / 7,474 | 77.9 s | 7 | 2 |
| “who is topper in swimming?” | partial | 66,156 / 5,868 | 49.7 s | 5 | 7 |
| “who is second topper in running?” | answered | 39,013 / 6,239 | 78.5 s | 4 | 6 |

![The Round-2 page while a question runs: three mechanism checkboxes and the live progress panel](ui/live/03-worst-pub028-a-mid-search.png)

*The page about 2 seconds after Ask (the worst-case question, pub-028): default switches, with vector search greyed out and its reason shown, and the live progress panel.*

![Best case, pub-014: the finished answer with metrics and trace](ui/live/01-best-pub014-b-result.png)

*Best case (pub-014): the finished answer, with status, citations, metrics and the full trace (2 LLM calls, 1 TigerGraph query).*

Single live runs, so the figures vary run to run. All screenshots (mid-search and final result for each question) and the full table: [`ui/live/results.md`](ui/live/results.md).

<a id="limits"></a>

## F. Known limitations and open problems

- **Conflicting-source questions are the largest remaining loss.** Six LA 2028 questions cost 6.0 of 7.2 points. No mechanism we measured fixed them: fixed result order, a citation filter, source resolution and official-source ordering did not help, and pub-048 swings between runs (0.07 to 1.00 across the two arms of the compression trial).
- **List and series near-misses** cost 1.2 points: one item missing from a long multi-part answer.
- **Cost of vague and absent-answer questions.** A `not_in_corpus` answer averages 36.1k tokens and a vague live question reached 227k. There is no per-question token budget; we decided against one because it would cap the hard questions. An untested lever: return the top rows plus a total count for very large results instead of all rows.
- **Noise.** Single runs differ by about ±3 points, and the intervals in this record are wide (for example −4.0 to +3.7 for compression). Small effects cannot be separated from run-to-run variation with three runs per arm.
- **The token trials are confounded** by a provider mix that differed between arms. A clean rerun needs one run at a time in a quiet window. For compression the report's remaining options are to keep only the shorter prompt and tool descriptions, or to run more repetitions.
- **Accuracy is self-scored.** The public score is our own fact-level scorer (`accuracy_method` in `metrics.json`), the organisers' key may differ, and hidden accuracy was not computed.
- **The submitted figures are one run.** The controlled 3-against-3 comparison is the evidence for the default switches; the tag sits on a later commit than the run (A.5).
- **The first submission's model was retired**, so its results cannot be reproduced; the recorded responses protect the regenerated hidden answers from the same fate.
- **The vector layer is optional** and depends on an external embedding service; its availability is checked per request.

## In summary

The submission is a small, inspectable system: one build step, one agent loop, ten installed GSQL queries, three honest statuses, and a recorded run that reproduces exactly. Each default was earned by a paired comparison against concurrent controls, and the ideas that did not clear the noise floor are documented with their numbers rather than left out. The limits above, chiefly conflicting-source questions, are stated with the figures behind them, so a reader can check both the claims and the gaps.

## Sources

- `submission/round-2/answers_public.jsonl, answers_hidden.jsonl, metrics.json, score_public.json, graph_counts.json, RUN-INFO.md, llm_cache_hidden.jsonl`
- `docs/round-2/runs/: evaluated-not-adopted.md, improvement-batch.md, probe-hygiene-adopted.md, ablation.md, token-trial-direct-route.md, token-trial-compress.md, mechanism-benchmarks.md, mechanism-benchmarks.html`
- `docs/round-2/ui/live/results.md and its screenshots`
- `docs/round-2/: PROBLEM-STATEMENT.md, SOLUTION-DESIGN.md, ARCHITECTURE-SPEC.md`
- `archive-round-1/docs/round-1/WRITEUP.md`
