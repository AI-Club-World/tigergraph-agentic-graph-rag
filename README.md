# TigerGraph Agentic GraphRAG

An agent that answers questions over a 3,530-document corpus (Olympic event articles, film and politician pages,
and dated source records of mixed reliability) by reasoning across documents on a **TigerGraph** graph. It plans its
own steps, runs installed GSQL queries, weighs conflicting and dated sources by authority rather than recency, and
says `not_in_corpus` instead of guessing. Every answer carries its citations and a complete trace of each model
call and each TigerGraph query, and the submitted hidden answers reproduce exactly by strict replay. It is built to be
checked: every design choice below was measured against concurrent controls, and the evidence is in this repository. The
organisers' brief is in [`docs/round-2/PROBLEM-STATEMENT.md`](docs/round-2/PROBLEM-STATEMENT.md).

**Highlights**

- **Ahead on the same LLM and graph.** On the 50 public questions the agent scores 92.8%: 22 points above GraphRAG (70.5%) and 64 above basic RAG (29.1%), with the right status on 48 of 50 questions against 34 and 18 ([`COMPARISON.md`](submission/round-2/baselines/COMPARISON.md)).
- **Exactly reproducible.** All 50 hidden answers, with their citations and TigerGraph query sequences, are reproduced identically by strict replay of the recorded model responses, with TigerGraph queried live ([`RUN-INFO.md`](submission/round-2/RUN-INFO.md)).
- **Measured, not asserted.** Identical code scored 87.8% to 95.6% across twelve runs, so every change was judged per question against concurrent controls, with 95% bootstrap intervals.
- **Only what earned its place.** 20 mechanisms were evaluated; the empty-result probe with loop hygiene (7.3% fewer tokens, accuracy within noise) is the only one on by default, and vector search (+2.3 points) is an optional switch.
- **The graph pays for itself.** Graph tools scored 90.5% against 64.0% for text-only tools on the same 41 questions, at 57% of the tokens.
- **Honest and traceable.** The agent answers `not_in_corpus` instead of guessing, cites only documents a tool returned, and records every model call and TigerGraph query as a trace step (298 query-log lines for 298 trace steps).

## Architecture

```mermaid
flowchart LR
  CORPUS["corpus.jsonl<br/>3,530 documents"] -->|"① ingest, once, no LLM"| BUILD["build.sh<br/>deterministic parser +<br/>source-authority lexicon"]
  BUILD -->|"install schema,<br/>r2_* GSQL queries, load"| TG[("TigerGraph · OlympicGraphRAG<br/>Games · OlympicEvent · Sport · Venue<br/>Athlete + WON medal edges<br/>Entity + Claim facts<br/>SourceRecord + authority class<br/>Document + Chunk")]
  Q["Question"] -->|"② ask"| ENTRY["FastAPI /r2/ask<br/>or CLI r2-run"]
  ENTRY --> AGENT["Agent loop<br/>LLM · native tool calling<br/>temperature 0 · step budget"]
  AGENT <-->|"③ tool call ⇄ rows"| TOOLS["Tool layer<br/>10 tools → installed<br/>GSQL queries r2_*"]
  TOOLS <-->|"GSQL over REST"| TG
  AGENT -->|"④ finish"| GUARDS["Guards<br/>citation filter (only doc_ids a tool returned)<br/>+ status rules"]
  GUARDS --> OUT["Answer JSON<br/>status · answer · citations<br/>+ full trace"]
  TOOLS -.-> LOG["tg_query_log.jsonl"]
  AGENT -.-> CACHE["LLM record / replay cache"]
  AGENT -.-> ROUTER["Provider router<br/>config/llm_providers.yaml<br/>health checks · failover"]
  classDef store fill:#fff4e5,stroke:#d97706;
  classDef core fill:#e8f1ff,stroke:#2563eb;
  classDef side fill:#f3f4f6,stroke:#9ca3af,color:#374151;
  class TG store;
  class AGENT,TOOLS,GUARDS core;
  class LOG,CACHE,ROUTER side;
```

**Ingest.** `./build.sh` reads the corpus in one deterministic pass (no model, no embeddings), resets the graph,
installs the schema and the `r2_*` queries, and loads it: events, Games, sports and venues from infoboxes; athletes
with `WON` edges (medal, NOC); one entity with one claim per infobox field for films, office holders and people;
the dated LA 2028 source records with an authority class (`official`, `operational`, `secondary`, `unreliable`)
taken from a general lexicon over their `Source:` line; and text chunks. Types and counts:
[`GRAPH-SCHEMA.md`](docs/round-2/GRAPH-SCHEMA.md), [`graph_counts.json`](submission/round-2/graph_counts.json).
**Query.** A question reaches the agent through the API or the CLI; the agent loop calls tools, each of which is one
installed GSQL query on TigerGraph, and reads their rows as compact JSON. **Guards.** The final answer passes
deterministic checks before it is written. **Side outputs.** Every TigerGraph call is a timestamped line in the
query log, model responses can be recorded and replayed, and the provider router keeps a run on a healthy model.

| Tool | Installed query | What it retrieves |
|---|---|---|
| `find_events` | `r2_find_events` | Events by sport, year, season or name: medallists, nations, competitors, venue |
| `medals_by_nation` | `r2_medals_by_nation` | Medal counts per NOC for a sport, year or season |
| `event_series` | `r2_event_series` | One row per edition of an event, with the maximum and minimum |
| `athlete_medals` | `r2_athlete_medals` | An athlete's medals |
| `repeat_winners` | `r2_repeat_winners` | Athletes who won the same event at two or more Games |
| `entity_facts` | `r2_entity_facts` | Infobox facts of films, office holders and people, by name |
| `find_entities` | `r2_find_entities` | Entities by type, field or value |
| `source_records` | `r2_source_records` | Dated source records about an event, with authority class and publication time |
| `text_search` | `r2_text_search` | Keyword search over text chunks |
| `read_document` | `r2_read_document` | A document's chunks in order |

Local helpers (not TigerGraph steps): `rank_rows` sorts an earlier result, `finish` ends the loop.

**Retrieval methods:** agentic multi-step tool retrieval, entity lookup, multi-hop graph traversal (GSQL), dated
source-record retrieval, keyword chunk search, full-document retrieval, vector similarity search (optional).

## How the agent decides

- **No router.** One loop serves every question: a short general system prompt and the question go to the model,
  which plans, calls tools (several at once when independent), reads the rows and calls `finish`. The brief asks
  the system to plan its own steps and forbids question-specific rules, so nothing in code reads the question.
- **General prompt rules.** Use only what the tools return; lists must be complete; an unknown value is not zero;
  rank sources by authority class, not recency; provisional is not final; effective time is not publication
  time; registered is not competed; cite the documents the tools returned.
- **Empty-result probe and loop hygiene.** An empty search also lists the nearest stored names, and an exact
  repeat of an earlier call is not run again. Three empty searches in a row tell the model to finish; five force it.
- **Bounded.** At most `R2_MAX_STEPS` tool calls (default 8), then a forced `finish`.
- **Three statuses.** `answered` (the corpus gives what was asked), `partial` (some parts are missing, or the only
  accounts are unverified or conflicting; found and missing items are listed separately), `not_in_corpus` (the
  specific thing is absent; the answer is null). Unknown is never treated as negative.
- **Guards on the final answer.** A citation survives only if a tool returned that `doc_id` for this question;
  `not_in_corpus` forces a null answer; an empty answer becomes `not_in_corpus`; an unknown status becomes `partial`.
- **Reproducibility.** Temperature 0, one worker, a recorded model-response cache and strict replay (below).
- **Providers.** One committed file, [`config/llm_providers.yaml`](config/llm_providers.yaml), sets the call order
  and per-provider settings; keys stay in the environment. Providers are health-checked and fail over safely.

## Design decisions at a glance

Method: every change was compared per question against concurrent controls with 95% bootstrap intervals, after
measuring that identical code varies between runs (standard deviation about 2.4 points); an effect smaller than that noise was
not counted. The full record is [`DESIGN-DECISIONS.md`](docs/round-2/DESIGN-DECISIONS.md).

**Adopted**

| Decision | Why |
|---|---|
| Graph tools as the primary retrieval path | Counts, lists and superlatives need every matching row: 90.5% against 64.0% for text-only tools, at 57% of the tokens |
| Empty-result probe and loop hygiene (default on) | 7.3% fewer tokens at accuracy within noise |
| Correctness fixes and tolerant text search | Removed known wrong-answer paths; empty `text_search` calls fell from 39 of 55 to 8 of 33 |
| Deterministic guards, three statuses, full traces | A wrong answer and an honest "not in the corpus" must be told apart, and every step is checkable |
| Recorded model responses and strict replay | The 50 hidden answers are reproduced exactly from the tagged code |

**Optional switches** (per request, off unless stated; each answer records the switches it ran with)

| Switch | Why it is not the default |
|---|---|
| `vector_search` | +2.3 points over seven paired runs, but it needs the vectors in the graph and an embedding service, and the gain was measured on the public set only |
| `graph_off` | An ablation that exposes only text search; it shows what the graph adds |
| Text tool mode (`R2_TOOL_MODE=text`) | For models without native tool calling; the submitted model has it |
| Fallback providers | Keep demos running when a provider is down; the submitted answers came from one provider, and answers from different models are not interchangeable evidence |

**Evaluated, not adopted**

| Idea | Justification |
|---|---|
| Compact tool results | Cost 15 accuracy points (92.9 to 77.6%): the rows the answer needed were dropped |
| Observation masking, dedup, block-select, reasoning off | Lost 2 to 7 points, with token effects from +8% to −17% at 2 to 4 steps per question |
| Source-resolution layer | Gain did not hold on re-test (+1.7 [−0.6, +4.3]) and the tool was called 3 times in 4 runs |
| Fixed result order | Interval includes zero, and one conflicting-source question regressed in all three runs of the arm that used it |
| Status check on the final answer | Flipped correct answers to `not_in_corpus` |
| Seven other screened ideas (counting tool, citation filter, stop-when-nothing-new, official-source ordering, n-gram index, answer-shape line, length cap) | Every interval includes zero; several add tokens |
| Voting over several answers | +3,227 tokens per question for no gain |
| Direct route (a model-chosen one-lookup shortcut) | −5.2 points [−10.0, −1.2] and no net token saving, because most questions still took the full loop |
| Prompt, result and output compression | −0.6 points and +3.4% tokens: the fixed input of each call dominates the bill, not the terse parts |
| Per-question token budget | Would cap exactly the hard questions that need the wider search |

## Evidence for the jury

GitHub shows `.html` files as source, so each web page has an "open as web page" link next to its Markdown twin. Every
page below renders on GitHub as Markdown, with its diagrams as standalone SVG files.

- **Design decisions, with every figure sourced:** [`DESIGN-DECISIONS.md`](docs/round-2/DESIGN-DECISIONS.md) ·
  [open as web page](https://htmlpreview.github.io/?https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/main/docs/round-2/DESIGN-DECISIONS.html) ([`.html`](docs/round-2/DESIGN-DECISIONS.html)).
  Proves: what was built, how it was measured, and why each idea was adopted or dropped.
- **Benchmark record of every mechanism, with charts:** [`runs/mechanism-benchmarks.md`](docs/round-2/runs/mechanism-benchmarks.md) ·
  [open as web page](https://htmlpreview.github.io/?https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/main/docs/round-2/runs/mechanism-benchmarks.html) ([`.html`](docs/round-2/runs/mechanism-benchmarks.html)).
  Proves: the paired comparisons and confidence intervals behind the table above.
- **Three pipelines on the same model and graph:** [`BENCHMARK.md`](submission/round-2/BENCHMARK.md) (the form values) and
  [`COMPARISON.md`](submission/round-2/baselines/COMPARISON.md) (basic RAG and GraphRAG against the agent, with all their files).
  Proves: what the graph and the agent loop each add.
- **The submitted run:** [`RUN-INFO.md`](submission/round-2/RUN-INFO.md): commands, code, model, graph, and the strict
  replay that reproduces all 50 hidden answers.
- **Token trials (direct route, compression):** [`token-trial-direct-route.md`](docs/round-2/runs/token-trial-direct-route.md),
  [`token-trial-compress.md`](docs/round-2/runs/token-trial-compress.md), and the other reports in [`docs/round-2/runs/`](docs/round-2/runs/).
  Proves: the negative results are measured, with their confounds stated.
- **Live check in the running UI:** [`ui/live/results.md`](docs/round-2/ui/live/results.md): seven real questions with screenshots.
  Proves: the system works end to end on live TigerGraph, including the costly cases.
- **Judging and operation:** [`LIVE-JUDGING.md`](docs/round-2/LIVE-JUDGING.md) (ask a new question, reproduce an answer),
  [`RUNBOOK.md`](docs/round-2/RUNBOOK.md) (build and run details, providers, replay, switches, limitations),
  [`SUBMISSION.md`](docs/round-2/SUBMISSION.md) (the required deliverables).
- **Specifications:** [`SOLUTION-DESIGN.md`](docs/round-2/SOLUTION-DESIGN.md), [`ARCHITECTURE-SPEC.md`](docs/round-2/ARCHITECTURE-SPEC.md),
  [`TECHNICAL-SPEC.md`](docs/round-2/TECHNICAL-SPEC.md), [`QUERY-CATALOGUE.md`](docs/round-2/QUERY-CATALOGUE.md),
  [`RUN-HISTORY.md`](docs/round-2/RUN-HISTORY.md).

## Demo, blog and posts

The demo video, the blog and the posts are on a separate branch:
[`media/`](https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/tree/r2-improve-media/media) and the narrated demo,
[`demo_narrated.mp4`](https://github.com/AI-Club-World/tigergraph-agentic-graph-rag/blob/r2-improve-media/media/video/demo_narrated.mp4).

## Quick start

```bash
cp .env.example .env     # then edit: TG_HOST, TG_* credentials, LLM_* (every variable is documented there)
python3 -m pip install -r backend/requirements.lock && python3 -m pip install --no-deps -e backend
./build.sh docs/round-2/data/corpus.jsonl                                   # load the graph (resets it)
./run.sh docs/round-2/data/questions_public.jsonl answers_public.jsonl      # answer and self-score
./start-app.sh                                                              # API + UI (Windows: start-app.bat)
```

Open `http://localhost:5173/`: ask a question, watch the trace appear, open a citation, or browse the submitted
answers and the command that replays one. `POST /r2/ask` answers the same question over the API. On Windows use
`run.bat` and `start-app.bat`. Details and options: the [runbook](docs/round-2/RUNBOOK.md#round-2-build-run-submit).
Tests and lint: `cd backend && ruff check src tests && python3 -m pytest -q -p no:cacheprovider`.

## Submission checklist

Where each Round 2 form item is (paths relative to the repository root; the numbers are in the linked files):

| Form item | Where |
|---|---|
| Repo link, architecture README | this file: [Architecture](#architecture) and [How the agent decides](#how-the-agent-decides) |
| Build, run, environment, lockfile | [`build.sh`](build.sh), [`run.sh`](run.sh), [`backend/requirements.lock`](backend/requirements.lock), [`.env.example`](.env.example) |
| Answers to the public and hidden questions | [`submission/round-2/answers_public.jsonl`](submission/round-2/answers_public.jsonl), [`submission/round-2/answers_hidden.jsonl`](submission/round-2/answers_hidden.jsonl) |
| Summary of both runs | [`submission/round-2/metrics.json`](submission/round-2/metrics.json) |
| Accuracy, tokens and latency, three pipelines | [`submission/round-2/BENCHMARK.md`](submission/round-2/BENCHMARK.md) |
| TigerGraph query log | [`submission/round-2/tg_query_log.jsonl`](submission/round-2/tg_query_log.jsonl) |
| Vertex and edge counts by type | [`submission/round-2/graph_counts.json`](submission/round-2/graph_counts.json) |

## Attribution and licence

The corpus is derived from English Wikipedia (CC BY-SA 4.0), plus fictional LA 2028 documents supplied by the
organisers. Licences for the corpus, models and software are in [`ATTRIBUTION.md`](ATTRIBUTION.md).
