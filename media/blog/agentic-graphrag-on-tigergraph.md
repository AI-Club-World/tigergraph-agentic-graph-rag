# Agentic GraphRAG on TigerGraph: answers that cite their sources, and say "not in the corpus" when it is true

*A question-answering agent over a 3,530-document corpus, built for the TigerGraph Agentic GraphRAG challenge (Round 2). Code, traces and the full decision record are in the [repository](https://github.com/AI-Club-World/tigergraph-agentic-graph-rag).*

## The problem

The corpus looks simple: Olympic event articles, film and politician pages, and 39 dated source records of mixed reliability about the 2028 Games. The questions are not. Some need every matching row ("list all of Usain Bolt's individual titles"), some need a count or a "which has the most", and some are about sources that disagree: a blog posted on July 24 lists a different result from the athletics jury's signed decision of July 23. A few ask for facts that are simply not there.

A useful system has to do three things at once. It has to **reason across documents**, it has to **weigh conflicting sources** (a signed jury decision is not a blog post, and a later publication does not override a more authoritative one), and it has to say **"not in the corpus"** when that is the honest answer, with a trace that shows it looked. Every answer must carry citations and a full trace of how it was reached.

## Why a graph

Lists, counts and superlatives need *every* matching row. A top-k text retriever cannot promise that; a typed graph queried with GSQL can. So the build step parses the corpus deterministically (no model, no embeddings) into a TigerGraph graph: events, Games, sports and venues; athletes with medal edges; entities with one claim per infobox field; dated source records with an authority class (official, operational, secondary or unreliable); and the text chunks. The graph holds 3,530 documents and 18,811 chunks.

The agent's tools are ten read-only GSQL queries, installed on the graph: `find_events`, `medals_by_nation`, `event_series`, `athlete_medals`, `repeat_winners`, `entity_facts`, `find_entities`, `source_records`, `text_search` and `read_document`, plus a small local `rank_rows` helper. Every retrieval step is one installed query, so TigerGraph is on every answer path.

We measured whether the graph earns its place. On the same 41 public questions, the graph tools scored 90.5% against 64.0% for a text-only toolset, at 57% of the tokens (15,035 against 26,307 per question).

## Architecture

![Build once, then one agent loop per question, with TigerGraph on every answer path](img/architecture.svg)

`./build.sh` loads the graph; `./run.sh` answers questions. The model is used only by the run step, and every answer leaves three artifacts: the answer record with its trace, a line per TigerGraph call in a query log, and the metrics recomputed from those files.

## The agent loop, statuses, citations and traces

There is no hand-written router. The model gets a short, general system prompt (about 0.7k tokens) and the question, plans, and calls tools, several at once when they are independent. It reads each result as compact JSON and decides what to call next, up to eight tool calls, and then calls `finish` with a status, an answer, an explanation and citations.

![The agent loop and the deterministic guards on its final answer](img/agent-loop.svg)

Three statuses keep the answer honest:

- **`answered`**: the corpus gives what was asked.
- **`partial`**: some requested parts are missing, or the only accounts are unverified, unreliable or conflicting. The answer lists what was found and what is missing, with each claim and its source.
- **`not_in_corpus`**: the specific thing asked for is absent. The answer is `null`.

Deterministic guards sit on the final answer: a citation survives only if a tool returned that document id for this question, `not_in_corpus` forces a null answer, and an unknown value is never read as zero. Every model call and every TigerGraph call is a trace step with its parameters, row count, milliseconds and tokens, so a reader can follow exactly how an answer was reached.

Honesty costs tokens. The four `not_in_corpus` answers on the public set average 36.1k tokens, three times the 12.2k of answered questions, because the agent searches until it can show that it looked. We kept that cost on purpose.

## Reproducibility

![How a submitted answer can be reproduced and checked](img/reproducibility.svg)

Model runs are not deterministic, so the hidden-set run recorded its 150 model responses. A strict replay from that recording, with TigerGraph queried live, reproduced all 50 answers, citations and query sequences identically. `validate_submission` recomputes every metric from the answer files and checks the query log against the traces (298 log lines, 298 TigerGraph steps), and golden-file tests pin the default prompt and tool specifications to those of the run that produced the answers.

## What we tried that did not work

We measured 20 mechanisms on top of the agent. Identical code scored anywhere from 87.8% to 95.6% across twelve runs, so a single run cannot detect a two-point effect. Every comparison was therefore paired per question against controls run in the same time window, with a 95% bootstrap confidence interval.

Only one pair of mechanisms earned a default: an empty-result probe (an empty search also lists the nearest stored values) plus loop hygiene (an exact repeat of an earlier call is not run again), which cut tokens per question by 7.3% with accuracy within noise. The rest were not adopted:

- **Compact tool results** saved tokens but dropped accuracy from 92.9% to 77.6%: the answer needed the rows.
- **A model-chosen direct route** (one lookup plus a compact answer, escalating to the full loop otherwise) lost 5.2 accuracy points (95% CI −10.0 to −1.2) and saved no tokens overall.
- **Terse prompts and output compression** cut the fixed input of each call by 8.5% offline, but live tokens per question rose 3.4%.
- **Vector search** is the one mechanism with a measured gain (+2.3 points, +745 tokens per question). It stays an optional live switch, because it needs an embedding service and the gain was measured on the public set only.

The full ledger, with every number and its source, is in [`docs/round-2/DESIGN-DECISIONS.md`](https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/round-2/docs/round-2/DESIGN-DECISIONS.md).

## Results

| Set | Answered / partial / not in corpus | Tokens per question | LLM calls / TigerGraph queries per question | Latency avg / p50 / p95 |
|---|---|---|---|---|
| Public (50 questions) | 44 / 2 / 4 | 14,946 | 2.94 / 2.80 | 11.7 s / 10.8 s / 24.1 s |
| Hidden (50 questions) | 42 / 2 / 6 | 16,778 | 3.00 / 3.16 | 12.1 s / 9.8 s / 27.0 s |

Every number here comes from one model, `nvidia/nemotron-3.5-super-vl-120b-a12b`, served through the NVIDIA hosted API at temperature 0; the same name is recorded in `metrics.json` (`llm_providers`) and on every trace step. On the public set the agent scores **92.8%**, self-scored with a fact-level, partial-credit scorer in which the status must also match. Hidden accuracy is not computed by us. Six questions about conflicting LA 2028 sources account for 6.0 of the 7.2 points lost; the other 1.2 are near-misses on long list questions. Conflicting sources remain the largest open problem.

## Baselines: basic RAG and GraphRAG (same LLM)

To see what the loop and the tools add, we ran two deliberately simple baselines on the 50 public questions, with the same LLM (pinned, no failover to another model), the same TigerGraph graph, the same answer format and the same scorer. **GraphRAG** makes one model call that picks a single graph tool, runs that query together with the top-5 text chunks, and makes a second call to write the answer. **Basic RAG** retrieves the top-5 chunks and makes one model call. Both are fixed pipelines: no loop, no follow-up queries.

| Public set, same model and graph | Agent (submitted) | GraphRAG | Basic RAG |
|---|---:|---:|---:|
| Accuracy, partial credit | **92.8%** | 70.5% | 29.1% |
| Exact (score 1.0), of 50 | 38 | 21 | 9 |
| Status correct, of 50 | 48 | 34 | 18 |
| Tokens per question | 14,946 | 6,750 | 3,407 |
| Latency avg / p95 | 11.7 s / 24.1 s | 14.1 s / 34.3 s | 7.1 s / 21.5 s |
| LLM calls per question | 2.94 | 2.00 | 1.00 |

The agent costs about 2.2 times GraphRAG's tokens (and 4.4 times basic RAG's) for 22 more accuracy points (64 more than basic RAG), and it gets the status right on 48 of 50 questions against 34 and 18. The difference is structural: a fixed pipeline gets one retrieval step, while the agent can query again, compare and rank across results, and decide when it has looked enough.

Caveats, stated plainly:

- Basic RAG used lexical retrieval (the TigerGraph keyword search with the question's own words), because the embedding service was not available for these runs. A semantic index could retrieve differently.
- The baselines are deliberately simple and untuned (one prompt, top-5 chunks), to isolate what the loop and tools add. They are not the strongest possible versions of these systems.
- These are single runs, scored by our own scorer. The agent's own repeated runs varied by about three points, so only large gaps mean anything.
- The agent's latency was measured on a different day from the baselines', through a provider whose response times vary with load, so latency differences are indicative only.

The full comparison, with answers, traces and recorded model responses for each baseline, is in [`submission/round-2/baselines/COMPARISON.md`](https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/round-2/submission/round-2/baselines/COMPARISON.md).

## Run it

```bash
cp .env.example .env     # set TG_HOST, TG_* credentials and LLM_*; every variable is documented there
python3 -m pip install -r backend/requirements.lock && python3 -m pip install --no-deps -e backend
./build.sh docs/round-2/data/corpus.jsonl                                  # one command: load the graph
./run.sh docs/round-2/data/questions_public.jsonl answers_public.jsonl     # answer and self-score
./start-app.sh                                                             # API and web UI
```

The web page shows each question's trace as it runs, opens citations, reproduces a submitted answer from the shipped files, and has switches for the graph-off ablation and the optional vector search.

Repository: <https://github.com/AI-Club-World/tigergraph-agentic-graph-rag>
