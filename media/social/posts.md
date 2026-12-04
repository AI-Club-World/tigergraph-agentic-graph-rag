# Social posts

Same constraints as the blog post: no model ids, hosts or secrets. The baseline numbers come from `submission/round-2/baselines/COMPARISON.md`. Character counts for X use the platform rule that a link counts as 23 characters (the raw length is also shown).

Image to attach: `architecture.png` (the system diagram, rendered from `docs/round-2/figures/architecture.svg`) or `ui-answered.png` (a screenshot of the Round-2 page with a finished answer and its trace). Both are in this folder.

## LinkedIn (about 215 words)

Most question-answering demos fail in the same quiet way: they answer anyway.

For the TigerGraph Agentic GraphRAG challenge we built an agent over a 3,530-document corpus where the hard questions are the ones with conflicting sources, partial evidence, or no answer at all.

How it works:
- The corpus becomes a typed TigerGraph graph: events, athletes, medal edges, claims, and dated source records ranked by authority (a signed jury decision outranks a blog).
- The agent has ten read tools, each one installed GSQL query. No hand-written router: the model plans its own steps.
- Every answer carries a status (answered, partial, not_in_corpus), citations that a tool actually returned, and a full trace of every model and TigerGraph call.
- A recording of the model responses lets the hidden-set answers be replayed exactly: 50 of 50 identical.

On the public set it scores 92.8% (self-scored, status must match). We also measured 20 ideas that did not make the cut and wrote down why: compact tool results cost 15 accuracy points, a model-chosen shortcut lost 5.

Same LLM (nvidia/nemotron-3.5-super-vl-120b-a12b), same graph, public set: the agent 92.8%, GraphRAG 70.5%, basic RAG 29.1%. The agent costs about 2.2x GraphRAG's tokens for 22 more points. (Single runs; the baselines are deliberately simple.)

Code, traces and the full decision record: https://github.com/AI-Club-World/tigergraph-agentic-graph-rag

#TigerGraph #GraphRAG #AgenticAI #RAG #KnowledgeGraph #LLM

## X / Twitter thread (7 posts)

**Post 1** (245/280 counted, 245 raw)

We built an agent that answers questions over 3,530 documents, cites every claim, and says "not in the corpus" when that is the honest answer. Built on TigerGraph for the Agentic GraphRAG challenge. A thread on how it works and what did not. 1/7

**Post 2** (272/280 counted, 272 raw)

Why a graph? Lists, counts and "who won the most" need every matching row. The corpus is parsed into a typed TigerGraph graph (events, athletes, medal edges, claims, dated sources) and queried with GSQL. Graph tools beat text-only: 90.5% vs 64.0% at 57% of the tokens. 2/7

**Post 3** (238/280 counted, 238 raw)

The agent has ten read tools, each one installed GSQL query. No hand-written router: a short general prompt, the question, and the model plans its own steps, up to 8 tool calls. Then it finishes with a status, an answer and citations. 3/7

**Post 4** (248/280 counted, 248 raw)

Honesty is built in. Three statuses: answered, partial, not_in_corpus. Citations survive only if a tool returned that document. Source records carry an authority class, so a signed jury decision outranks a later blog post. Every step is traced. 4/7

**Post 5** (240/280 counted, 240 raw)

Reproducible by design: we recorded the model responses of the hidden-set run. A strict replay with live TigerGraph reproduced 50 of 50 answers, citations and query sequences. The validator recomputes every metric from the answer files. 5/7

**Post 6** (235/280 counted, 235 raw)

Same LLM, same graph, public set: agent 92.8%, GraphRAG (one graph query + 5 chunks) 70.5%, basic RAG (5 chunks) 29.1%. The agent uses about 2.2x GraphRAG's tokens for 22 more points. Single runs; baselines are deliberately simple. 6/7

**Post 7** (203/280 counted, 241 raw)

We measured 20 more ideas and kept one pair: an empty-result probe plus loop hygiene, -7.3% tokens. Compact tool results cost 15 points. Full decision record, traces and code: https://github.com/AI-Club-World/tigergraph-agentic-graph-rag 7/7

## Short version

(262/280 counted, 300 raw)

An agent over a TigerGraph graph that cites its sources and says "not in the corpus" when true: 10 GSQL tools, full traces, exact replay (50/50). 92.8% on the public set vs 70.5% GraphRAG, 29.1% basic RAG (same LLM). https://github.com/AI-Club-World/tigergraph-agentic-graph-rag #TigerGraph #GraphRAG

## Hashtags

#TigerGraph #GraphRAG #AgenticAI #RAG #KnowledgeGraph #LLM #GSQL

(Use 3 to 5 on X, all of them on LinkedIn.)

## Baseline numbers

From `submission/round-2/baselines/COMPARISON.md` (public set, same LLM and graph, single runs): agent 92.8%, GraphRAG 70.5%, basic RAG 29.1% (partial-credit accuracy); tokens per question 14,946 / 6,750 / 3,407. Caveats to keep if the posts are shortened: basic RAG used lexical retrieval (no embedding service); the baselines are deliberately simple; latency was measured on different days.
