# TigerGraph Agentic GraphRAG

Round 2 of the Agentic GraphRAG challenge: a question-answering agent over a 3,530-document corpus (Olympic event
articles, film and politician pages, and dated source records of mixed reliability) stored as a **TigerGraph**
graph. The agent plans its own steps, queries the graph through installed GSQL queries, and returns a cited
answer with a status, a short explanation and a complete trace of every step. The corpus is the only source of
truth: when evidence is missing, provisional or in conflict, the answer says so instead of guessing.
The organisers' brief is in [`docs/round-2/PROBLEM-STATEMENT.md`](docs/round-2/PROBLEM-STATEMENT.md).

## Architecture

```mermaid
flowchart LR
    C[corpus.jsonl] -->|"build.sh: deterministic parse, no LLM"| G[(TigerGraph graph)]
    Q[question] --> A["Agent loop: LLM with native tool calling"]
    A -->|"tool call"| T["GSQL tools: events, medals, series, entities, source records, text search"]
    T --> G
    G -->|rows| A
    A -->|"finish: status, answer, citations"| D[Guards] --> R["answer + trace"]
    A -.->|every graph call| L[query log]
```

**Documents to graph.** `./build.sh` parses the corpus deterministically (no LLM, no embeddings) into a typed
graph: events, Games, sports and venues; athletes with medal edges; entities with one claim per infobox field;
dated source records with an authority class (official, operational, secondary, unreliable); and text chunks.
**Tools.** Ten read tools, each one installed GSQL query (`find_events`, `medals_by_nation`, `event_series`,
`athlete_medals`, `repeat_winners`, `entity_facts`, `find_entities`, `source_records`, `text_search`,
`read_document`), plus a local `rank_rows` helper. **Decisions.** There is no hand-written router: a short general
system prompt and the question go to the model, which picks tools, reads their rows and calls `finish`.

## Approach

- **Agent loop.** Native tool calling at temperature 0, a bounded number of tool calls, then a forced `finish`.
  Counting, ranking and list questions are answered by GSQL over the typed graph, not by reading text.
- **Three statuses.** `answered` (the corpus gives what was asked), `partial` (only some parts are in the corpus,
  or only unverified or conflicting sources exist), `not_in_corpus` (nothing answers it; the answer is `null`).
  Unknown is never treated as negative. Source records are ranked by authority class, not recency.
- **Citations and traces.** Citations are kept only if a tool returned that `doc_id` during the question. Every
  model call and every TigerGraph call is a trace step (query, parameters, rows, milliseconds, tokens, serving
  provider), and every graph call is a line in `out/r2/tg_query_log.jsonl`.
- **Reproducibility.** A record/replay cache of model responses (`R2_LLM_CACHE`) reproduces a run exactly while
  TigerGraph is still queried live; the submission ships the cache of its hidden run. Replay reproduces recorded
  model outputs, not a new model run.
- **Live switches.** Per question, without a restart: `probe_hygiene`, `graph_off` (text search only, an ablation)
  and the optional `vector_search`. Never chosen from the question text.
- **Providers.** One committed file, [`config/llm_providers.yaml`](config/llm_providers.yaml), sets the call order
  and per-provider settings; keys stay in the environment. Providers are health-checked and fail over safely.

## Quick start

```bash
cp .env.example .env     # then edit: TG_HOST, TG_* credentials, LLM_* (every variable is documented there)
python3 -m pip install -r backend/requirements.lock && python3 -m pip install --no-deps -e backend
./build.sh docs/round-2/data/corpus.jsonl                                   # load the graph (resets it)
./run.sh docs/round-2/data/questions_public.jsonl answers_public.jsonl      # answer and self-score
./start-app.sh                                                              # API + UI (Windows: start-app.bat)
```

Open `http://localhost:5173/`: ask a question, watch the trace appear, open a citation, or reproduce a submitted
answer from the shipped files. `POST /r2/ask` answers the same question over the API. On Windows use
`run.bat` and `start-app.bat`. Build, run options, outputs and the demo are in the
[runbook](docs/round-2/RUNBOOK.md#round-2-build-run-submit).

## Documentation map

| Document | What it is |
|---|---|
| [`docs/round-2/DESIGN-DECISIONS.md`](docs/round-2/DESIGN-DECISIONS.md) ([html](docs/round-2/DESIGN-DECISIONS.html)) | Why the system is built this way: the choices and what was tried |
| [`docs/round-2/SUBMISSION.md`](docs/round-2/SUBMISSION.md) | The seven required deliverables and where each is |
| [`docs/round-2/LIVE-JUDGING.md`](docs/round-2/LIVE-JUDGING.md) | Start the system, ask a new question, reproduce a submitted answer |
| [`submission/round-2/RUN-INFO.md`](submission/round-2/RUN-INFO.md) | The submitted run: commands, code, model, graph, files |
| [`submission/round-2/baselines/COMPARISON.md`](submission/round-2/baselines/COMPARISON.md) | The agent against basic RAG and GraphRAG baselines on the public set, with their files |
| [`docs/round-2/RUNBOOK.md`](docs/round-2/RUNBOOK.md) | Build and run details, providers, replay, switches, repository map, limitations |
| [`docs/round-2/runs/mechanism-benchmarks.html`](docs/round-2/runs/mechanism-benchmarks.html) | Benchmark record with a diagram per mechanism |
| [`docs/round-2/runs/`](docs/round-2/runs/) | Evaluation reports, incl. [compress](docs/round-2/runs/token-trial-compress.md) and [direct-route](docs/round-2/runs/token-trial-direct-route.md) token trials |
| [`docs/round-2/ui/live/results.md`](docs/round-2/ui/live/results.md) | Live UI check against TigerGraph, with screenshots |
| [`docs/round-2/SOLUTION-DESIGN.md`](docs/round-2/SOLUTION-DESIGN.md), [`ARCHITECTURE-SPEC.md`](docs/round-2/ARCHITECTURE-SPEC.md), [`TECHNICAL-SPEC.md`](docs/round-2/TECHNICAL-SPEC.md) | Build contract, components, tool parameters, formats |
| [`docs/round-2/GRAPH-SCHEMA.md`](docs/round-2/GRAPH-SCHEMA.md), [`QUERY-CATALOGUE.md`](docs/round-2/QUERY-CATALOGUE.md) | Graph types and the ten GSQL queries |
| [`docs/round-2/RUN-HISTORY.md`](docs/round-2/RUN-HISTORY.md) | Dated log of the build, parity, development and final runs |
| [`ATTRIBUTION.md`](ATTRIBUTION.md) | Licences for the corpus, models and software |

Tests and lint: `cd backend && ruff check src tests && python3 -m pytest -q -p no:cacheprovider`.

## Submission checklist

Where each Round 2 form item is (paths relative to the repository root; the numbers are in the linked files):

| Form item | Where |
|---|---|
| Repo link, architecture README | this file: [Architecture](#architecture) and [Approach](#approach) |
| Build, run, environment, lockfile | [`build.sh`](build.sh), [`run.sh`](run.sh), [`backend/requirements.lock`](backend/requirements.lock), [`.env.example`](.env.example) |
| Answers to the public and hidden questions | [`submission/round-2/answers_public.jsonl`](submission/round-2/answers_public.jsonl), [`submission/round-2/answers_hidden.jsonl`](submission/round-2/answers_hidden.jsonl) |
| Summary of both runs | [`submission/round-2/metrics.json`](submission/round-2/metrics.json) |
| Accuracy, tokens and latency, three pipelines | [`submission/round-2/BENCHMARK.md`](submission/round-2/BENCHMARK.md) |
| TigerGraph query log | [`submission/round-2/tg_query_log.jsonl`](submission/round-2/tg_query_log.jsonl) |
| Vertex and edge counts by type | [`submission/round-2/graph_counts.json`](submission/round-2/graph_counts.json) |

## Attribution and licence

The corpus is derived from English Wikipedia (CC BY-SA 4.0), plus fictional LA 2028 documents supplied by the
organisers. Licences for the corpus, models and software are in [`ATTRIBUTION.md`](ATTRIBUTION.md).
