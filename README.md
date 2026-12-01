# TigerGraph Agentic GraphRAG

An agentic GraphRAG system for the Round-2 brief: it takes a natural-language question about a 3,530-document corpus (Olympic event articles, film and politician pages, and 39 dated source records of mixed reliability), plans its own steps, queries a **TigerGraph** graph through ten installed GSQL queries, and returns a cited answer with a status (`answered`, `partial` or `not_in_corpus`), a short explanation, token and latency accounting, and a complete trace of every step. The corpus is the only source of truth; when the evidence is missing, provisional or in conflict, the answer says so instead of guessing.

Everything is reproducible with `./build.sh` and `./run.sh` (see [Round 2: build, run, submit](#round-2-build-run-submit)). The organisers' brief is in [`docs/round-2/PROBLEM-STATEMENT.md`](docs/round-2/PROBLEM-STATEMENT.md).

## Architecture

```mermaid
flowchart LR
    C["corpus.jsonl"] -->|"build.sh: r2-build (no LLM, no embeddings)"| B["Deterministic parser: events, medallists, entities and claims, source records with authority class, text chunks"]
    B -->|"reset, install schema and GSQL queries, load"| G[("TigerGraph graph")]
    G --> K["out/r2/graph_counts.json"]
    Q["questions.jsonl"] -->|"run.sh: r2-run"| A["Agent loop: LLM with native tool calling, temperature 0, at most R2_MAX_STEPS tool calls"]
    A -->|"tool call"| T["Ten GSQL tools: find_events, medals_by_nation, event_series, athlete_medals, repeat_winners, entity_facts, find_entities, source_records, text_search, read_document"]
    T -->|"installed query"| G
    G -->|"rows"| A
    A -->|"finish: status, answer, explanation, citations"| D["Guards: citations limited to doc_ids the tools returned, not_in_corpus has a null answer"]
    D --> R["answers.jsonl with full trace"]
    A -.->|"every graph call"| L["out/r2/tg_query_log.jsonl"]
    R --> S["r2-score (public set) and r2-metrics"]
    S --> M["out/r2/metrics.json"]
```

Round 2 adds the `ogr.r2` package, the `r2_*` GSQL queries and the two scripts. The Round-1 code (three-pipeline comparison, web UI) is still in the repository and shares only the graph schema, the loader and the LLM client.

## How each scoring criterion is met

| Criterion (weight) | What the system does | Where to look |
|---|---|---|
| Accuracy (40%) | The corpus is parsed once, deterministically, into a typed graph (events, medals per athlete, entities and claims, source records). Counting, ranking, series and list questions are answered by GSQL queries over that structure, not by reading text. The LLM plans which tools to call and writes the answer from their rows. Prompt rules are general (complete lists, authority over recency, provisional is not final). | `backend/src/ogr/r2/agent.py`, `tools.py`, `backend/src/ogr/graph/queries/r2_*.gsql` |
| Honesty (10%) | Three statuses. `not_in_corpus` forces a `null` answer; an empty answer becomes `not_in_corpus` (a `status_rewritten` trace step says so); an answered or partial record with no valid citation gets the doc_ids of the last tool result as a fallback (a `citations_backfilled` step, at most 5); an unknown status becomes `partial`. Citations are kept only if a tool returned that `doc_id` during the question. Absence of evidence is not treated as a negative fact. | `agent.py` (`_finalize`) |
| Evidence (10%) | Every answer carries the `doc_id`s that support it, plus a trace step per tool call with the query name, parameters and row count. Every TigerGraph call is also a timestamped line in `out/r2/tg_query_log.jsonl`. | `trace.py`, `querylog.py`, `scripts/validate_submission.py` |
| Repeatability (15%) | `build.sh` and `run.sh` at the root, locked dependencies in `backend/requirements.lock`, every key in `.env.example`, temperature 0, fixed tool order, a resumable run, and a git tag for the submitted code. A reproduced answer can be compared with the submitted one for any `qid`. Graph determinism is checked by `scripts/repro_check.py --graph-only --qids all`: for the current public run all 129 distinct TigerGraph calls (140 in total) behind the 50 answers, re-executed twice, return identical rows ([`RUN-INFO.md`](submission/round-2/RUN-INFO.md); method and the earlier submission's result in [runs/ablation.md](docs/round-2/runs/ablation.md)). | [`docs/round-2/LIVE-JUDGING.md`](docs/round-2/LIVE-JUDGING.md) |
| Efficiency (10%) | Token counts come from the provider's usage fields for every LLM call (an estimate is marked in the trace when a provider reports none) and sum exactly to the answer totals (the validator checks it). Tool results are trimmed before they go back to the model (empty and repeated fields dropped, at most 40 rows, long text cut at 2,000 characters (1,500 and 8 rows for text search), 16k characters in total, truncation stated). Retrieval is graph queries, so no embedding calls are made by default; the `vector_search` switch adds one embedding call per search, traced as an llm-type step and counted in tokens. | `tools.py` (`compact_result`), `metrics.py` |
| Live judging (15%) | One command to answer any new question on the live graph (`r2-run`, the `/round2` page or `POST /r2/ask`). | [`docs/round-2/LIVE-JUDGING.md`](docs/round-2/LIVE-JUDGING.md) |

## Submitted run

The files of the submitted run are in [`submission/round-2/`](submission/round-2/RUN-INFO.md): both answer files, `metrics.json`, `tg_query_log.jsonl`, `graph_counts.json` and the public score file. One public and one hidden run on the graph of the clean build, with a nemotron-family model served through NVIDIA's hosted API at temperature 0 and the default `R2_MAX_STEPS` (prompt `r2-agent-v5`, code `740860d`; the empty-result probe and loop hygiene are on by default, see below). The earlier submitted run (92.2% public, model since retired) is kept as history in `RUN-INFO.md`. The figures below are copied from `submission/round-2/metrics.json`, which is authoritative.

| | Public (50) | Hidden (50) |
|---|---|---|
| Accuracy | 92.8%, **self-scored** with our own fact-level scorer (`accuracy_method` in `metrics.json`); the organisers' key may differ | not computed by us |
| Statuses (`answered` / `partial` / `not_in_corpus`) | 44 / 2 / 4 | 42 / 2 / 6 |
| Tokens per question (average) | 14,946 | 16,778 |
| Latency average / p50 / p95 | 11.7 s / 10.8 s / 24.1 s | 12.1 s / 9.8 s / 27.0 s |
| LLM calls / TigerGraph queries per question | 2.94 / 2.80 | 3.00 / 3.16 |
| Trace steps per question | 6.40 | 7.08 |
| Answers with a TigerGraph step | 50 | 50 |
| Run time | 591 s | 608 s |

The graph is the one from the clean build (about 800 s); it was not rebuilt for this run. Its base vertex and edge types equal `graph_counts.json`. The optional vector layer (`Embedding_BGELarge` and `HAS_EMBEDDING`, 18,811 each) is added only by `./build.sh --embeddings`; the experimental source layer was removed from the live workspace after the run and never affected the answers (see `RUN-INFO.md`). Cost is reported as 0 because no per-token prices were configured (`R2_LLM_*_USD_PER_M`); tokens are the efficiency measure we stand behind.

**Efficiency, honestly.** A question costs about 15k tokens on the public set and 17k on the hidden set, over about three LLM calls and three TigerGraph queries. Two features are on by default since this run: the empty-result probe (an empty search also lists the nearest stored values) and loop hygiene (an exact repeat of an earlier call is not run again; `R2_EMPTY_PROBE=0` and `R2_LOOP_HYGIENE=0` turn them off). The reason is a controlled comparison on the public set, 3 runs against 3 with the same model and otherwise identical code: tokens per question -7.3% (95% CI -1,917 to -240), accuracy unchanged (92.4 against 91.8, CI -1.4 to +2.7 points). The figures in the table are one run each and vary by about +-3 points of accuracy and several hundred tokens between runs of the same code; the previous run without the two features had 12,929 and 19,066 tokens per question and 91.3% public accuracy, so a single pair of runs does not show the effect. The earlier submitted run (model since retired) used 14,340 and 16,454 tokens per question for 92.2% self-scored public accuracy. Public accuracy varies by 1 to 4 points between repeated runs of the same code (87.8 to 95.6% over the evaluation runs, per-run values in [`docs/round-2/runs/evaluated-not-adopted.md`](docs/round-2/runs/evaluated-not-adopted.md)). All public accuracy figures are self-scored with our own scorer; hidden accuracy was not computed. Runs use one worker (`--workers 1`, the default) for determinism, so latency is the per-question wall-clock time.

### Ablation: does the graph help?

The same public questions, model, prompt and scorer, with only `text_search` and `read_document` exposed (`R2_TOOLSET=text_only`) against the graph tools. Same 41 questions in both columns; public set only, one run each, self-scored.

| | Graph tools | Text-only |
|---|---:|---:|
| Accuracy | 90.5% | 64.0% |
| Status match | 38 / 41 | 29 / 41 |
| Tokens per question (mean) | 15,035 | 26,307 |
| TigerGraph calls per question | 2.68 | 5.41 |
| LLM calls per question | 2.8 | 3.88 |

Coverage is 41 of 50: nine text-only questions failed on provider rate limits (HTTP 429) even after resuming, so both columns use the same 41, and latency is not comparable for the same reason. Details, by-status breakdown and caveats: [`docs/round-2/runs/ablation.md`](docs/round-2/runs/ablation.md).

The development history (build fixes, tool parity, dev and check results) is in [`docs/round-2/RUN-HISTORY.md`](docs/round-2/RUN-HISTORY.md).

## Round 2: build, run, submit

**1. Setup.** The committed `.env` holds only non-secret defaults, and environment variables override it: put your keys in your own environment, or copy `.env.example` and fill in the TigerGraph and LLM values, then install the locked dependencies (Python 3.11+):

```bash
cp .env.example .env     # then edit: TG_HOST, TG_* credentials, LLM_*
python3 -m pip install -r backend/requirements.lock && python3 -m pip install --no-deps -e backend
```

**2. Build.** Load the corpus into TigerGraph. This **resets** the graph named by `TG_GRAPHNAME`, installs the schema and the `r2_*` queries and writes `out/r2/graph_counts.json`. The TigerGraph user needs rights to create a graph and install queries.

```bash
./build.sh docs/round-2/data/corpus.jsonl
```

**3. Run.** Answer each question set. `run.sh` answers, self-scores the public set (`r2-score`) and updates `out/r2/metrics.json` (`r2-metrics`); the set is inferred from the questions file name.

```bash
./run.sh docs/round-2/data/questions_public.jsonl answers_public.jsonl
./run.sh docs/round-2/data/questions_hidden.jsonl answers_hidden.jsonl
```

That is six commands from a clean checkout. `run.sh` resumes an existing answers file (`FRESH=1` starts clean); `total_run_time_s` accumulates across a resume (kept in `<answers>.runtime`; `RUN_TIME_S=<seconds>` overrides it). Both scripts run from any directory and load `.env`. `run.sh`/`run.bat` answer a questions file in batch and need both arguments; to start the app for a demo use `start-app.sh`/`start-app.bat` instead (no arguments). On Windows, `run.bat <questions> <answers>` does the same as `run.sh` (same arguments, `FRESH`, `RUN_TIME_S` and `MECHANISMS`; it has not been run on Windows by us); the Round-1 dev-server launcher that used to be `run.bat` is `archive-round-1/run-dev-servers.bat`. The hidden file is read only to be answered.

Individual steps (flags checked with `--help`):

```bash
python3 -m ogr.cli r2-build --corpus docs/round-2/data/corpus.jsonl --counts out/r2/graph_counts.json
python3 -m ogr.cli r2-run --questions q.jsonl --out answers.jsonl [--qids A,B] [--limit N] [--query-log PATH]
python3 -m ogr.cli r2-score --questions docs/round-2/data/questions_public.jsonl --answers answers_public.jsonl [--split dev|check]
python3 -m ogr.cli r2-metrics --set public --answers answers_public.jsonl --questions docs/round-2/data/questions_public.jsonl
python3 scripts/validate_submission.py --help      # checks answer files, metrics, query log and counts against the brief
```

`r2-run --backend local` runs the tools over an in-process copy of the corpus. It is for development and tests only: its steps carry `tigergraph: false` and it writes no query log.

| Output | What it is |
|---|---|
| `answers_public.jsonl`, `answers_hidden.jsonl` | One JSON answer per question with its full trace (written as the code runs) |
| `out/r2/metrics.json` | Metrics of both sets, recomputed from the answer files only (`metrics_notes.json` lists defaults used) |
| `out/r2/tg_query_log.jsonl` | One line per TigerGraph call: `ts, run_id, qid, step, query, params, rows, ms, ok, error` |
| `out/r2/graph_counts.json` | Vertex and edge counts by type after the build |
| `out/r2/score_public.json` | Per-question public scores from our own fact-level scorer (`ogr.r2.score`) |
| `docs/round-2/data/public_split.json` | Deterministic `dev` / `check` split of the public 50, by question style |

The checklist of the seven required deliverables is in [`docs/round-2/SUBMISSION.md`](docs/round-2/SUBMISSION.md).

**Demo.** Start the API and the UI with one command, `./start-app.sh` (Windows: `start-app.bat`, which expects the backend virtual environment in `backend/.venv`), or with the two commands below, then open `http://localhost:5173/`. The app opens on the Round 2 page: a short explainer with the three statuses (`answered`, `partial`, `not_in_corpus`; unknown is not negative), example questions from the public set, an Ask box with a spinner, elapsed seconds, a stage hint and the trace as it grows, then the answer card (status badge, formatted or raw answer, citations as clickable chips that open the cited document's excerpt, a metrics strip with tokens, LLM steps, TigerGraph queries, latency, provider and model) and the full trace (each model step, each TigerGraph query with its parameters, rows and milliseconds, and the probe, hygiene and failover notes). The tab "Reproduce a submitted answer" shows any public or hidden submitted answer and trace from the shipped files and the command that replays it. Settings (gear icon) has a Round 1 / Round 2 switch, kept in the browser; Round 1 brings back the three-pipeline comparison, Build, Dashboard and History. Round 2 needs no embedding service: only the optional vector-search switch is greyed out, with the reason, when the embedding host is unset or down. A paused TigerGraph workspace is reported as such. The API is the same for scripts: `POST /r2/ask` with `{"question": "...", "backend": "tigergraph"}` (one blocking call), or `POST /r2/ask/start` and `GET /r2/ask/{run_id}` (the same agent, polled for live steps); `GET /r2/status` answers at once and reports `"schema_installed": true` when the queries are installed. Screenshots at 1280 and 1920 px (light and dark) are in [`docs/round-2/ui/`](docs/round-2/ui/) (`capture.mjs` regenerates them from the shipped answers with the API mocked).

```bash
python3 -m uvicorn ogr.api.main:app --app-dir backend/src --host 127.0.0.1 --port 8000
cd frontend && npm ci && npm run dev
```

### LLM provider fallback

The generic `LLM_*` variables are the primary provider (the Kaggle server of `tools/kaggle/README.md`, a hosted API, or
anything OpenAI-compatible). `LLM_FALLBACKS=nvidia,gemini` adds ordered fallback profiles; profile `NAME` reads
`LLM_<NAME>_BASE_URL`, `LLM_<NAME>_API_KEY`, `LLM_<NAME>_MODEL` and, optionally, `_PROVIDER`, `_MAX_TOKENS`,
`_REQUESTS_PER_MINUTE`, `_THINKING`, `_SUPPORTS_TOOL_CALLING`; unset optional values inherit the primary. `_BASE_URL` and `_MODEL` are required and never inherited: a profile missing either is skipped with a startup warning (inheriting would only hit the same dead endpoint). Names are arbitrary.
`.env.example` carries placeholders for two profiles. Empty `LLM_FALLBACKS` (the default) means no fallback.

A call fails over only when the provider is the problem: connection errors, timeouts, HTTP 5xx (including 502/524 from
tunnels) and 429 once the normal retries are used up. A 400, 404 or 422 (this provider rejected the request: a schema or format it does not accept, a model it does not serve) and a 401 or 403 (its credentials) also move on to the next provider, once each and never in a loop; the step's note says `failed over from <provider> (<provider>: HTTP 400)`, the provider is marked unhealthy, and if every provider rejects the request the last error is raised. Other statuses (409, 413, ...) are the request's own problem and are not retried elsewhere. Failover is
sticky: the fallback keeps serving until `LLM_FALLBACK_COOLDOWN_S` (default 300) has passed, and the primary is probed
again only at the start of a question, never mid-question. Each LLM trace step records `provider` (profile name, or
`primary`) and `model`; a call that failed over says so in its `note`; and `metrics.json` gets `llm_providers`
(models, LLM steps and questions per provider) whenever the traces name one. **A submission run should state which
provider(s) served it** (`llm_providers` in `metrics.json` and `RUN-INFO.md`); answers produced by different models are
not interchangeable evidence of repeatability.

**Evidence chain.** `python3 scripts/evidence_chain.py --answers answers_public.jsonl --qid <QID>` renders, offline, the path from question to answer: every tool call (parameters, rows, TigerGraph query and timestamp from `out/r2/tg_query_log.jsonl`, latency), the cited documents (title, and authority/publication time for source records with `--corpus`) and the final status and answer.

**Provider health.** Every configured provider (the primary and each usable fallback profile) is probed for connectivity: `GET <base>/models`, or, where that is not supported, one 1-token chat call (timeout `LLM_HEALTH_TIMEOUT_S`, default 5 s). The check runs when the API server starts and at the start of `r2-run` (which prints one line, `LLM providers: primary DOWN (HTTP 502), nvidia ok`, to stderr), and, in the API server, every `LLM_HEALTH_INTERVAL_S` (default 1800 s) on a background thread. The fallback chain tries healthy providers first, in the configured order, and tries an unhealthy one only after every healthy one has failed, so a stale result never blocks a call; if all are unhealthy the order is the configured one, as before. A provider that fails at call time is marked unhealthy at once, and the next probe (or a served call) marks it healthy again. `GET /r2/status` lists `llm_providers` (`name`, `model`, `healthy`, `last_checked`, `reason`; `healthy` is null until the first check; a reason is an HTTP status or an exception class, never a URL or key) and the Round-2 page shows them with the failing ones flagged. Probes are not trace steps and do not count towards tokens or metrics; the trace still records which provider answered each step. `LLM_HEALTH_CHECK=0` turns probing and the health-aware routing off, and a replay (`R2_LLM_CACHE=replay`) never probes.

**Adding another cloud LLM** needs no code: add an entry under `providers` in `config/llm_providers.yaml` and its name to `order`, and put its key in the environment variable that entry names.

### LLM providers (`config/llm_providers.yaml`)

The Round-2 agent and the live page read one committed file, [`config/llm_providers.yaml`](config/llm_providers.yaml), with no secrets in it:

- `order:` is the call-preference sequence, a single list. The default is `nvidia`, then `gemini` (`gemini-4-hydrogen`), `gemini_flash` (`gemini-3.8-flash`) and `kaggle` (the self-hosted chat server behind a quick tunnel). The two Gemini entries use the native `google` client with the key in `LLM_GEMINI_API_KEY`; its tool schemas are sanitized on that path only (Gemini rejects an empty string in an enum), so the NVIDIA and other OpenAI-compatible specs, and their replay cache keys, are unchanged. **The submitted answers were produced by the NVIDIA provider**, so `replay_provider: nvidia` makes a replay (`R2_LLM_CACHE=replay`) pin to it automatically (an explicit `LLM_PROVIDER_ORDER` wins); live calls use NVIDIA first. Gemini through its OpenAI-compatible endpoint is not used: its thinking models need their thought signatures sent back on tool calls, which that path drops.
- `providers:` holds one entry per provider with its fixed non-secret values: `base_url`, `model`, `provider`, `max_tokens`, `temperature`, `thinking`, `supports_tool_calling`, `reports_token_usage`, `enabled`. A provider whose URL changes, such as the Kaggle tunnel, uses `base_url_env: <VARIABLE>` instead of a literal URL, so no tunnel URL is ever committed.
- `api_key_env:` names the environment variable that holds the provider's key (for example `LLM_NVIDIA_API_KEY`). Keys stay in the environment, never in the file; `.env.example` lists the variable names as placeholders.
- A provider that is disabled, or whose key or URL variable is not set, is skipped, and the startup line (`r2-run` stderr, `GET /r2/status` as `llm_provider_source`) names it and the reason, never a URL or key.
- `LLM_PROVIDER_ORDER=a,b` changes the order without editing the file; `LLM_PROVIDERS_FILE=<path>` uses another file, and an empty value or `off` ignores the file.
- Routing is `order` filtered to the healthy providers (see Provider health above); every provider in `order` is probed.
- **Compatibility.** If the file is missing or none of its providers is usable, the older `LLM_*` / `LLM_FALLBACKS` environment profiles (previous section) are used exactly as before, and the startup line says which source won.
- **Replay.** The record/replay cache key hashes the model name and generation parameters, taken from the first usable provider, and the bound tool kwargs, which a chain takes from that provider's own binding. The default file reproduces the key of the recorded NVIDIA run, so a strict replay of the shipped hidden cache works through it.

### Reproducing the submission exactly

A live model does not return the same text twice, so a re-run of the same code can differ in wording and
tool choices. To reproduce a run exactly, the agent has an LLM record/replay cache (`R2_LLM_CACHE`):

- `off` (default): every call is live; nothing is read or written.
- `record`: calls are live and each response (content, tool calls, token usage) is appended to
  `R2_LLM_CACHE_FILE` (default `out/r2/llm_cache.jsonl`, append-only JSONL).
- `replay`: a call whose key is in the file is served from it; a miss is called live and marked `cache: miss`
  in the trace. With `R2_LLM_CACHE_STRICT=1` a miss is an error instead.

The key is a SHA-256 over the canonical JSON of the messages, the tool specs, the model name and the generation
parameters. Tool results reach the model in the graph layer's deterministic row order, so a replay normally finds its
recordings; if a tool result differs from the recorded run, the key differs and the call is a miss (an error in strict mode).
Every LLM trace step records
`cache: hit|miss|off` (`off` for any live call made without replay, including while recording), and `metrics.json`
gets `llm_cache: {hits, misses}` when a replay was used.

**Disclosure.** Replay reproduces the *recorded model outputs* and their *recorded token counts*; it does not
re-run the model, and the latency of a hit is the lookup time. A run with `R2_LLM_CACHE=off` is live and may differ
from the submitted answers. TigerGraph is queried live in both modes. The submission ships the cache of its hidden run,
`submission/round-2/llm_cache_hidden.jsonl` (hidden questions only; there is none for the public run).

### Which model produced the answers, and how to configure one

The submitted answers were produced by a hosted chat model of the **NVIDIA Nemotron family** through NVIDIA's
OpenAI-compatible API (`https://integrate.api.nvidia.com/v1`), with native tool calling, temperature 0 and the
default `R2_MAX_STEPS`; run details are in `submission/round-2/RUN-INFO.md`, and the traces and `metrics.json` record the
exact model id for reproduction. This model is currently served by the provider. The model of the earlier submission is
retired (Observed by the evaluation runner on 29 Nov 2026: a chat completion with that id returned HTTP 410 Gone and it
was absent from the provider's `/models` listing); its figures are kept as history only. A model can be retired again, so
a later run may need another available model and its answers can differ. See
[`docs/round-2/runs/evaluated-not-adopted.md`](docs/round-2/runs/evaluated-not-adopted.md) for the comparison on a still-served model.

To run on a model that is available now, set the primary LLM in `.env` (see `.env.example`):

- **NVIDIA hosted API:** `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL=https://integrate.api.nvidia.com/v1`,
  `LLM_API_KEY=<your NVIDIA key>`, `LLM_MODEL=<a model id from NVIDIA's catalogue that supports tool calling>`,
  `LLM_SUPPORTS_TOOL_CALLING=true`.
- **Kaggle server:** `LLM_BASE_URL=<tunnel url>/v1`, `LLM_MODEL=<the served model name>` and the other settings in
  `tools/kaggle/README.md`. It serves a different model from the one that produced the submitted answers: use it for
  demos, not for exact reproduction (that needs the NVIDIA hosted model recorded in `metrics.json` and the traces).
- **Either, with a fallback:** `LLM_FALLBACKS=nvidia,gemini` and the matching `LLM_<NAME>_*` variables (see "LLM provider
  fallback"). A submission run should name the provider(s) that served it (`llm_providers` in `metrics.json`).

### Reproducing a submitted answer in the judging call

TigerGraph running, the corpus loaded (`./build.sh docs/round-2/data/corpus.jsonl`), `.env` filled in:

```bash
# live: the model answers again (wording and tool choices can differ from the submitted run)
cd backend && python3 -m ogr.cli r2-run --questions ../docs/round-2/data/questions_hidden.jsonl \
  --out /tmp/repro.jsonl --qids <QID> --query-log /tmp/repro_tg_log.jsonl

# replay: the recorded model responses of the hidden run (shipped in submission/round-2), TigerGraph still live
R2_LLM_CACHE=replay R2_LLM_CACHE_STRICT=1 R2_LLM_CACHE_FILE=../submission/round-2/llm_cache_hidden.jsonl \
  python3 -m ogr.cli r2-run --questions ../docs/round-2/data/questions_hidden.jsonl \
  --out /tmp/repro.jsonl --qids <QID> --query-log /tmp/repro_tg_log.jsonl
```

Replay reproduces recorded model outputs, not a new model run; say so when showing it. Then compare with the
submitted answer and trace and, for the evidence, run `scripts/evidence_chain.py` (see "Evidence chain").

### Experimental options and what was evaluated

`R2_EMPTY_PROBE` and `R2_LOOP_HYGIENE` are on by default in code; `0` turns each off. `R2_TOOLSET=text_only` is an off-by-default ablation switch. The mechanisms that were measured and not adopted (`R2_COUNT_ROWS`, `R2_NO_NEW_EVIDENCE_STOP`, `R2_STATUS_VERIFY`, `R2_AUTHORITY_ORDER`, `R2_NGRAM_INDEX`, `R2_STEP_MAX_TOKENS`, prompt v6) were removed from the code after evaluation; the code remains in the branch history (`r2-improve-combo`).

**Evaluated, not adopted.** A revised prompt (`r2-agent-v6`) and the feature options named above were compared with the
`r2-agent-v5` baseline on the public set and did not beat it, so v5 stays. Because the model behind the first
submission is retired, v6, the options and the fixes were compared again with one available model: v6 and the
options did not beat the baseline (87.2 to 90.2% against 92.1% for one run each), and the adopted code (fixes, v5
prompt, step cap off) matched it over three runs each (92.5% against 92.0%, tokens +2%). Figures:
[`docs/round-2/runs/evaluated-not-adopted.md`](docs/round-2/runs/evaluated-not-adopted.md). The full benchmark record, with diagrams of every mechanism and its measured effect, is [`docs/round-2/runs/mechanism-benchmarks.html`](docs/round-2/runs/mechanism-benchmarks.html).

### Live mechanism switches

Three switches can be set per question, without restarting anything, so a judge can compare the agent with and without a mechanism:

- `probe_hygiene` (default on): the empty-result probe and the repeated-call hygiene in the loop. Same as `R2_EMPTY_PROBE` and `R2_LOOP_HYGIENE`.
- `graph_off` (default off; shown in the page as "Graph traversal off (text search only, ablation)"): the agent gets only the text tools (`text_search`, `read_document`), not the graph lookup tools. Those two tools still run as TigerGraph queries, so this switches off graph traversal, not TigerGraph. Same as `R2_TOOLSET=text_only`.

- `vector_search` (default off; shown in the page as "Vector search (TigerGraph vector index; needs embedding service)"): adds a `semantic_search(query, k<=8)` tool that embeds the query and runs the TigerGraph vector query `r2_semantic_search` over the stored chunk embeddings. Same as `R2_SEMANTIC_SEARCH=tool`. It is an optional layer: it needs the vectors in the graph (`./build.sh --embeddings corpus.jsonl`, additive, cached so a rebuild does not re-embed) and an embedding service (`EMBEDDING_HOST_URL`). It is **available** only when the `r2_semantic_search` query is installed and the embedding service answers a tiny call (checked with a short timeout and cached for about a minute). When it is not available the page greys the checkbox out with the reason, and a request that turns it on gets HTTP 503 (exit 2 on the CLI) with the reason: there is never a silent fallback to the default tools. Evidence from the combination screen (public set, 7 runs against 7 concurrent controls): accuracy +2.3 points (95% CI +0.4 to +4.4, self-scored), +745 tokens per question (CI +110 to +1,421). The query embedding is one traced step per call (`semantic_search_embed`, provider `embedding_host`); the embedding host reports no usage, so its input tokens are counted with the bge tokenizer (else characters / 4; `tokens_source` on the step says which) and are included in the answer's input tokens and in the metrics' LLM-call count. This is not part of the submitted configuration and the hidden set was not scored with it.

They are a closed list. An unknown name is refused (HTTP 422 on `POST /r2/ask`, exit 2 on the CLI). Raw environment names are not accepted. Only the switches a request names are overridden; the rest follow the environment, which by default is the submitted configuration.

- Page: the three checkboxes beside the question box. Each answer shows the switches it ran with. When they differ from the defaults the page says: "Non-default settings, live model call, not the submitted configuration."
- API: `{"question": "...", "backend": "tigergraph", "mechanisms": {"graph_off": true}}`. `GET /r2/status` reports `mechanism_defaults`, `mechanisms_available` (per switch) and `vector_search` (`available`, `reason`).
- CLI: `r2-run --mechanisms probe_hygiene=on,graph_off=off,vector_search=off`. `MECHANISMS=graph_off=on ./run.sh <questions> <answers>` forwards the same.

A switch is per request and per context: two requests with different switches never see each other's. The switches are fixed for the whole question. Each answer records the effective switches, and a trace step names them when a request chose them. `metrics.json` records one switch setting per answer set and refuses an answers file that mixes settings. A replay run (`R2_LLM_CACHE=replay`) refuses any non-default switch, because a replay reproduces only the recorded configuration. The switches are never chosen from the question text.

### Graph types that are empty by design

`out/r2/graph_counts.json` lists some types with count 0: `Source`, `Dataset`, `SUPERSEDES`,
`CONTRADICTS`, `FROM_SOURCE`, `IN_DATASET`, `HAS_EMBEDDING` and the five `Embedding_*` vertex types.
They belong to the shared schema (`backend/src/ogr/graph/schema.gsql`) used by the Round-1 pipelines
(embeddings, dataset tagging, conflict links). The Round-2 build is deterministic and uses no LLM and
no embeddings, so it never writes them; source authority and publication time live on `SourceRecord`
and its `REPORTS_ON` edges, and conflicts between records are weighed by the agent at answer time.
They are kept so one schema serves both rounds.

`submission/round-2/graph_counts.json` describes the corpus graph of the plain build (`./build.sh`). The optional
vector layer (`./build.sh --embeddings`) adds `Embedding_BGELarge` 18,811 and `HAS_EMBEDDING` 18,811 on top and
installs the query `r2_semantic_search`; it is used only when the `vector_search` switch is on, and the plain
build does not write it.

## Round 2 architecture

**Documents to graph data** (`ogr.r2.corpus_model`, `ogr.r2.build`; design in [`docs/round-2/SOLUTION-DESIGN.md`](docs/round-2/SOLUTION-DESIGN.md)). `r2-build` parses the corpus deterministically (no LLM, no embeddings), resets the graph, installs the schema and the `r2_*` GSQL queries, and loads: documents and text chunks; Olympic events, Games, sports and venues from the infobox; athletes with `WON` edges (medal, NOC) from the medallist fields; the dated LA 2028 source records with an authority class (`official`, `operational`, `secondary`, `unreliable`) taken from the `Source:` line and `REPORTS_ON` links to the events they mention; and, for every other infobox (films, office holders, people), one entity with one claim per field. Vertex and edge counts are written to `out/r2/graph_counts.json`.

**Tools** (`ogr.r2.tools`). Ten read tools, each one installed GSQL query: `find_events`, `medals_by_nation`, `event_series`, `athlete_medals`, `repeat_winners`, `entity_facts`, `find_entities`, `source_records`, `text_search`, `read_document`. Two local helpers are recorded as non-TigerGraph steps: `rank_rows` (sorts an earlier result) and `finish`. Parameters and row shapes: [`docs/round-2/TECHNICAL-SPEC.md`](docs/round-2/TECHNICAL-SPEC.md) section 2.

**How the agent decides** (`ogr.r2.agent`). A short general system prompt and the question go to the chat model with native tool calling at temperature 0 (`R2_TOOL_MODE=text` switches to prompt-based JSON tool calls for models without it). The model picks tools, sees the results, and calls `finish` with `status`, `answer` (text or JSON), `explanation` and `citations`. There is no hand-written router. After `R2_MAX_STEPS` tool calls (default 8) a final `finish` is forced. The system prompt is `r2-agent-v5`. Counts of 0 (nations, competitors) mean "not recorded" and are reported as unknown, never ranked as zero. Fixed guards then apply: citations are limited to `doc_id`s the tools actually returned; `not_in_corpus` always has a `null` answer; an empty answer becomes `not_in_corpus`; an unknown status becomes `partial`; a JSON-looking answer string is parsed. A question whose run fails (after bounded retries on rate limits) is not written to the answers file: the run continues, `r2-run` exits 1 naming the failed questions, and rerunning the same command retries only those.

**Statuses.** `answered`: fully supported. `partial`: some requested parts are not in the corpus (the answer says which). `not_in_corpus`: nothing in the corpus answers it.

**Traces and logs.** Every model call is a trace step with the provider's token counts (an estimate is marked in `note`); every graph call is a step with `query`, `params`, `rows`, `ms` and a line in `out/r2/tg_query_log.jsonl`. Answer totals are the sum of the model steps.

**Schema and queries.** The graph's vertex and edge types, with the counts of the submitted build, are in [`docs/round-2/GRAPH-SCHEMA.md`](docs/round-2/GRAPH-SCHEMA.md). The ten installed GSQL queries, each with its parameters, row shape, the tool that calls it and its file, are in [`docs/round-2/QUERY-CATALOGUE.md`](docs/round-2/QUERY-CATALOGUE.md).

## Repository map

| Path | Contents |
|---|---|
| `build.sh`, `run.sh` | The one-command build and run |
| `.env.example`, `backend/requirements.lock` | Every key and the exact dependency versions |
| `backend/src/ogr/r2/` | The Round-2 system: corpus model, build, tools, agent, trace, query log, metrics, scorer, split |
| `backend/src/ogr/graph/` | GSQL: `schema*.gsql`, `queries/r2_*.gsql` (Round 2), `queries/q*.gsql` (Round 1), and the TigerGraph client |
| `backend/tests/` | Offline test suite (fake TigerGraph, scripted model); `tests/r2/` covers Round 2 |
| `backend/scripts/r2_parity.py` | Runs each tool on TigerGraph and on the in-process copy and compares rows |
| `scripts/validate_submission.py` | Checks the submission files against the brief |
| `submission/round-2/` | The submitted run: answers, metrics, query log, graph counts, score, run info |
| `docs/round-2/` | Brief, build contract, specs, runbook, submission checklist, corpus and public questions (`data/`) |
| `frontend/`, `backend/src/ogr/api/` | Web UI and API (the demo page, and the Round-1 comparison app) |
| `data/`, `acceptance/paraphrase/` | Round-1 corpus and question sets, still read by the comparison view and its tests |
| `archive-round-1/` | Round-1 documents, submission outputs, hidden-set file and Makefile; not used by the Round-2 system (see its README) |
| `docs/archive/`, `tools/kaggle/` | Earlier working notes; a Round-1 embedding-host helper |

Tests and lint: `cd backend && ruff check src tests && python3 -m pytest -q -p no:cacheprovider`.

## Limitations

- Public accuracy is measured by our own fact-level scorer (`ogr.r2.score`), which approximates the organisers' key; the public set is split into `dev` (used for error analysis) and `check` (14 questions, looked at once). Hidden accuracy is not known to us. On the `check` split a live run scored lower than on `dev` (81.3% against 86.2%, 14 against 36 questions), so expect the organisers' figure to be below our public self-score.
- The model runs at temperature 0, but providers are not bit-for-bit deterministic: wording, token counts and occasionally a status can differ between runs. Graph rows for the same query and parameters do not.
- Source records are classified by authority and time deterministically, but the answering LLM weighs conflicting records at answer time; there is no LLM claim extraction at build.
- The GSQL compares lower-cased text; the in-process copy compares normalised text, so accents and apostrophes can differ in rare cases (apostrophes are straightened before the query).
- The build resets the graph and took 753 s in the submitted run. The GSQL names the graph `OlympicGraphRAG`, so `TG_GRAPHNAME` must be that valid identifier, and the TigerGraph user needs schema-write and query-install rights.
- The Round-1 three-pipeline comparison and the earlier claim-resolution layer (`reasoning/`, `harness/`, `datasets/`) remain in the repository and are tested, but are not on the Round-2 answering path.

## Documentation

| Document | What it is |
|---|---|
| [`docs/round-2/PROBLEM-STATEMENT.md`](docs/round-2/PROBLEM-STATEMENT.md) | The organisers' problem statement |
| [`docs/round-2/data/README.md`](docs/round-2/data/README.md) | The organisers' data notes (corpus, questions) |
| [`docs/round-2/SOLUTION-DESIGN.md`](docs/round-2/SOLUTION-DESIGN.md) | Build contract: graph, tools, agent, output |
| [`docs/round-2/ARCHITECTURE-SPEC.md`](docs/round-2/ARCHITECTURE-SPEC.md), [`TECHNICAL-SPEC.md`](docs/round-2/TECHNICAL-SPEC.md) | Components, tool parameters, formats, configuration |
| [`docs/round-2/LIVE-JUDGING.md`](docs/round-2/LIVE-JUDGING.md) | Runbook: start the system, ask a new question, reproduce a submitted answer |
| [`docs/round-2/SUBMISSION.md`](docs/round-2/SUBMISSION.md) | The seven deliverables and the pre-submission checklist |
| [`docs/round-2/RUN-HISTORY.md`](docs/round-2/RUN-HISTORY.md) | Dated log of the build, parity, development and final runs |
| [`archive-round-1/docs/round-1/README.md`](archive-round-1/docs/round-1/README.md) | Round-1 web application: setup, CLI, API, frontend |
| [`docs/archive/`](docs/archive/README.md) | Earlier working notes |
| [`ATTRIBUTION.md`](ATTRIBUTION.md) | Licences for the corpus, models and software |

## Attribution

The corpus is derived from English Wikipedia (CC BY-SA 4.0), plus fictional LA 2028 documents supplied by the organisers. See [`ATTRIBUTION.md`](ATTRIBUTION.md).
