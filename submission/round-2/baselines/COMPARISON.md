# Agent against two simple baselines (public set)

The reference Agentic GraphRAG system against basic RAG and GraphRAG on the **50 public questions**, with the
same LLM (the NVIDIA provider, pinned, no failover to another model), the same TigerGraph graph, the same answer
format and the same scorer. Everything is in this repository: answers, scores, metrics, query logs and the
recorded model responses (so each baseline can be replayed) under [`rag/`](rag/) and [`graphrag/`](graphrag/);
the agent's files are in [`../`](../RUN-INFO.md). The graph is the same for all three, so there is one
[`graph_counts.json`](../graph_counts.json).

**In short.** The agent scores 92.8%, which is 22 points above GraphRAG (70.5%) and 64 above basic RAG (29.1%), and it
gets the status right on 48 of 50 questions against 34 and 18. It spends about 2.2 times GraphRAG's tokens to do it
(14,946 against 6,750 per question). The baselines are deliberately simple and each run is a single run; the caveats
are listed under "Notes" so the comparison can be read for what it shows.

| | Agent (reference) | GraphRAG | Basic RAG |
|---|---:|---:|---:|
| Accuracy, partial credit (own scorer, mean per question) | 92.8% | 70.5% | 29.1% |
| Exact (per-question score 1.0) | 38 / 50 | 21 / 50 | 9 / 50 |
| Status accuracy (status equals gold) | 48 / 50 | 34 / 50 | 18 / 50 |
| Statuses answered / partial / not_in_corpus | 44 / 2 / 4 | 31 / 12 / 7 | 17 / 10 / 23 |
| Tokens per question (average) | 14,946 | 6,750 | 3,407 |
| Tokens, total | 747,300 | 337,512 | 170,344 |
| Latency average (s) | 11.7 | 14.1 | 7.1 |
| Latency p50 (s) | 10.8 | 11.7 | 4.4 |
| Latency p95 (s) | 24.1 | 34.3 | 21.5 |
| LLM calls per question | 2.94 | 2.00 | 1.00 |
| TigerGraph queries per question | 2.80 | 1.98 | 1.00 |
| Trace steps per question | 6.40 | 5.34 | 3.12 |
| Run time (s) | 591 | 711 | 359 |
| Cost (USD, from configured prices) | not computed (no prices configured) | not computed (no prices configured) | not computed (no prices configured) |

Accuracy is the scorer's partial-credit mean (`accuracy_method` in each `metrics.json`; self-scored, public set
only). "Exact" counts questions with a per-question score of 1.0. Status accuracy counts answers whose status
equals the gold status. The figures come from the `score_public.json` and `metrics.json` of each arm, computed by
`tools/baseline_comparison.py`; the model ids are in the metrics files.

## What each system does

- **Agent (reference).** A tool-calling loop: the model plans, calls TigerGraph queries (ten tools) as often as it
  needs, reads the rows, and answers. About 2.9 model calls and 2.8 TigerGraph queries per question.
- **GraphRAG.** One model call plans: it picks ONE graph tool with its arguments from the agent's tool
  specifications. That query runs on TigerGraph together with the top-5 text chunks, and a second model call writes
  the answer. Fixed two model calls, no loop. (On one question the planner chose no tool, so that question has one
  TigerGraph query, the chunk retrieval.)
- **Basic RAG.** Retrieve the top-5 chunks, then ONE model call writes the answer. No graph traversal, no tools.
  Retrieval here is **lexical**: the TigerGraph `text_search` query with the question's own words (stop words
  removed, at most six terms). The vector index was not used because the embedding service was not available for
  these runs; basic RAG with a semantic index could retrieve differently. Every answer's trace says which retrieval
  ran (`retrieval` step).

## Notes

- **Deliberately simple.** The baselines are fixed pipelines with no loop, no follow-up queries and no tool
  choice beyond one graph query, so the comparison isolates what the agent loop and the graph tools add. They are
  not tuned: one prompt, k = 5, the agent's answer contract and guards (citations limited to documents shown,
  `not_in_corpus` with a null answer).
- **Latency was measured on different days** (the agent's run on 2026-11-30, the baselines on 2026-12-04), through
  the same provider whose response times vary with load, so latency differences are indicative only. Token counts
  are the provider's reported usage for every model call.
- **Cost** is computed from configured prices (`R2_LLM_INPUT_USD_PER_M`, `R2_LLM_OUTPUT_USD_PER_M`); none were
  configured, so it is reported as not computed for all three.
- Only the public questions were used; the hidden questions were not run through the baselines.
- Reproduce a baseline: `tools/run_baselines.sh` (live), or a strict replay from its recorded responses, as in
  each `RUN-INFO.md`.
