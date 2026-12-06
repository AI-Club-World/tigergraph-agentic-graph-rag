# Round 2 — Live demo and reproduction runbook

How to start the system, ask it a new question, and reproduce a recorded answer
with TigerGraph running and the full corpus loaded. Operational steps only; the
architecture is described in the [README](../../README.md), in [RUNBOOK.md](RUNBOOK.md) ("How the system works in
detail") and in `docs/round-2/SOLUTION-DESIGN.md`.

Results are not repeated here: see `submission/round-2/metrics.json` for the numbers of the reference runs. The reasoning behind the design, the trials and the mechanisms that were not adopted are in [`DESIGN-DECISIONS.md`](DESIGN-DECISIONS.md) (diagrams included; the same content as one page: [`DESIGN-DECISIONS.html`](DESIGN-DECISIONS.html)).

## 1. Before the demo

1. `.env` at the repo root (copy of `.env.example`) with the TigerGraph (`TG_*`) and LLM (`LLM_*`)
   settings used for the reference runs. Use the same `LLM_MODEL`, `R2_MAX_STEPS` (default `8`)
   and `R2_TOOL_MODE` (unset = native tool calling) as for the reference run. The empty-result probe and
   loop hygiene (`R2_EMPTY_PROBE`, `R2_LOOP_HYGIENE`) are on by default in code; leave them unset.
2. TigerGraph workspace running (a stopped workspace answers HTTP 500/502 on `/api/restpp/echo`).
   Check the LLM providers too: `curl -s http://127.0.0.1:8000/r2/status` lists `llm_providers` (healthy or down, per provider, in
   the order of `config/llm_providers.yaml`) and `llm_provider_source`; the Round-2 page shows the same line. Fix a provider
   that is down (key or tunnel URL variable) before the demo; the agent skips providers that are down.
   Live calls use NVIDIA first (then `gemini-4-hydrogen`, `gemini-3.8-flash` and the Kaggle server as fallbacks), so
   `LLM_NVIDIA_API_KEY` must be set. The recorded answers came from the NVIDIA provider, and a replay
   (`R2_LLM_CACHE=replay`) pins to it by itself.
3. Corpus loaded: `./build.sh docs/round-2/data/corpus.jsonl`; compare `out/r2/graph_counts.json`
   with the live counts. A plain `./build.sh` **resets** the graph: it removes the optional vector layer, so
   the `vector_search` switch is unavailable until `./build.sh --embeddings docs/round-2/data/corpus.jsonl`
   has run. When comparing counts, expect the base types to equal `graph_counts.json`, plus (only after the
   embeddings step) `Embedding_BGELarge` 18,811 and `HAS_EMBEDDING` 18,811 with its reverse edge type.
4. Check out the reference tag `round2-submission` with a clean working tree (the tag was moved from the earlier v5 commit d9c1b99, whose model was retired, to the final commit of `round-2`). The answers were produced by commit 740860d; the tagged commit also holds later code (listed in `submission/round-2/RUN-INFO.md`, "Code after this run") whose default prompt and tool specs are byte-identical, and a strict replay of the hidden set from the shipped cache reproduces 50/50 with it.
5. Backend and UI:
   ```bash
   python -m uvicorn ogr.api.main:app --app-dir backend/src --host 127.0.0.1 --port 8000
   cd frontend && npm run dev          # http://localhost:5173 (opens on Round 2)
   curl -s http://127.0.0.1:8000/r2/status   # expect "schema_installed": true
   ```

## 2. Ask a new question

- UI: open `http://localhost:5173/` (it opens on the Round 2 page; if it shows the Round 1 screens, choose Round 2
  in Settings, the gear icon). Type the question or click one of the public example questions, press Ask. While the
  agent works the page shows a spinner, the elapsed seconds, a stage hint and the trace steps as they arrive (Ask
  is disabled; a question usually takes 10 to 40 seconds, longer if the TigerGraph workspace was idle). The result
  shows the status badge with what the status means, the answer (formatted, or raw with "Show raw"), citations
  as chips that open the cited document's excerpt, a metrics strip (tokens in and out, latency, LLM calls, steps,
  TigerGraph queries, provider and model) and the full trace (LLM steps with tokens; graph steps marked `TigerGraph`
  with query, params, rows, ms; probe, hygiene and failover notes highlighted). A paused TigerGraph workspace is
  reported as "TigerGraph is paused or unreachable"; resume it and ask again.
- No embedding service: Round 2 needs none. If `EMBEDDING_HOST_URL` is unset or the host is down, only the optional
  vector-search switch is greyed out, with its reason; everything else works, and `GET /r2/status` answers at once
  (its checks run in the background and are cached for 30 s).
- Recorded answers tab ("Recorded answers", next to "Ask a question"): lists the public or the hidden set from the shipped answers files
  (`/r2/submission/public`, `/r2/submission/hidden`; answers and traces only, never the hidden question text) and
  shows the command that replays the chosen question id.
- API:
  ```bash
  curl -s -X POST http://127.0.0.1:8000/r2/ask -H "Content-Type: application/json" \
    -d '{"question": "<QUESTION>", "backend": "tigergraph"}'
  ```
- Demo: ask the same question twice, then on the second one tick "Graph traversal off (text search only, ablation)" and compare the badge,
  tokens, steps and TigerGraph queries. Ticking it shows the ablation: the answer is a live model call with the
  graph lookup tools removed (text search still queries TigerGraph), and the page says it is not the reference configuration.
- Optional demo, vector search: tick "Vector search (TigerGraph vector index; needs embedding service)" to add an
  embedding-based search tool (a live model call, not the reference configuration). It depends on the embedding
  service (`EMBEDDING_HOST_URL`) and on the vectors loaded with `./build.sh --embeddings`; the page greys the
  checkbox out with the reason when either is missing (`GET /r2/status` shows it). Check this before the demo.
  The model decides for itself whether to use the tool. On structured questions (counts, medals, series) it
  normally uses the graph tools instead, so use a descriptive question to show it. Validation question:
  > Find the corpus passages that describe an athlete competing despite an injury, and name the athlete and the Games.

  Expected trace with the box ticked: a `mechanisms` step showing `vector_search=on`, then a `semantic_search_embed`
  step (provider `embedding_host`, input tokens counted), then a `semantic_search` step marked `TigerGraph` (query
  `r2_semantic_search`, the query vector shown as a hash, 8 rows), followed by `read_document` steps and the answer.
  The same check from the command line:
  ```bash
  echo '{"qid":"demo-vec-1","question":"Find the corpus passages that describe an athlete competing despite an injury, and name the athlete and the Games."}' > /tmp/vec.jsonl
  cd backend && R2_LLM_CACHE=off python3 -m ogr.cli r2-run --questions /tmp/vec.jsonl --out /tmp/vec_answers.jsonl --mechanisms vector_search=on
  ```
  This is a live model call, so the wording of the answer can differ between runs; the check is that the trace
  contains the `semantic_search_embed` and `semantic_search` steps.
- Batch file instead of one question:
  `cd backend && python3 -m ogr.cli r2-run --questions <q.jsonl> --out /tmp/new.jsonl --query-log /tmp/new_tg_log.jsonl`

## 3. Reproduce a recorded answer

Write to scratch paths so the recorded files stay untouched:

```bash
cd backend && python3 -m ogr.cli r2-run \
  --questions ../docs/round-2/data/questions_hidden.jsonl \
  --out /tmp/repro.jsonl --qids <QID> --query-log /tmp/repro_tg_log.jsonl
```

Compare `/tmp/repro.jsonl` with the `<QID>` line of `answers_hidden.jsonl` (status, answer,
citations, trace tools, `query`, `params`, `rows`) and `/tmp/repro_tg_log.jsonl` with the
`<QID>` lines of `submission/round-2/tg_query_log.jsonl`. LLM wording and token counts can differ between
runs even at temperature 0; graph rows for the same query and parameters do not.

Repeatability checks for the public answers (run from the repository root; exit 0 = match,
1 = a difference, 2 = an error such as an unreachable TigerGraph workspace):

```bash
python3 scripts/repro_check.py --graph-only --qids all   # no LLM: re-executes every stored TigerGraph call twice
python3 scripts/repro_check.py --qids <qid>              # full agent re-run for one public qid (LLM; rate limits apply)
```

`--qids` takes public qids only, since the default questions file is the public set.

Check the run artifact files at any time:
`python3 scripts/validate_submission.py` (see `--help` for paths).

## 3b. Show your evidence

After an answer, `python3 scripts/evidence_chain.py --answers <answers.jsonl> --qid <QID> --query-log submission/round-2/tg_query_log.jsonl --corpus docs/round-2/data/corpus.jsonl`
prints, offline, the chain from question to answer as Markdown: each tool call (tool, parameters, rows,
TigerGraph query name and timestamp, latency, serving provider), each cited document with its title and, for
dated source records, authority, publication time and any "effective" statement, then status and answer.
`--questions` (a public questions file only) adds the question text; `--out chain.md` writes a file. A hidden
questions file is refused.

## 3c. Reproducing the reference run exactly

A live model can word an answer differently from the recorded one. The recorded run ships the recorded cache of its
hidden run, `submission/round-2/llm_cache_hidden.jsonl`: `R2_LLM_CACHE=replay R2_LLM_CACHE_FILE=<path to it> R2_LLM_CACHE_STRICT=1` (run from `backend/`: `../submission/round-2/llm_cache_hidden.jsonl`) re-runs a question with the
recorded model responses (TigerGraph is still queried live) and fails on any call that was not recorded.
Say so plainly: replay reproduces the recorded model outputs and token counts, it is not a fresh model run.
`R2_LLM_CACHE=off` (the default) runs live. See [RUNBOOK.md](RUNBOOK.md), section "Reproducing the reference run exactly".

## 3d. Model and configuration for the demo

The recorded answers came from a hosted NVIDIA Nemotron-family model; the exact id is recorded in the traces and in
`metrics.json` (`llm_providers`), and the provider currently serves it. Exact reproduction needs that NVIDIA hosted model.
The Kaggle server is an alternative backend that serves a different model: it is suitable for demos, not for reproducing the
recorded answers. For the demo, point the primary LLM at the NVIDIA hosted model (or, for a demo, the Kaggle server) as described in [RUNBOOK.md](RUNBOOK.md), section "Which model produced the answers, and how to
configure one", and say which one is in use. The live and replay commands are in the RUNBOOK section "Reproducing a
recorded answer in a live demo".

## 4. Notes

- `--backend local` (in-process copy of the corpus) is development only: its steps carry
  `tigergraph: false` and write no query log. It is never a live TigerGraph run.
- `R2_TOOL_MODE=text` switches the agent to prompt-based JSON tool calls for models without
  native tool calling (`backend/src/ogr/r2/text_tools.py`); the guards in `_finalize` still apply.
