# Demo video: storyboard and captions

About 2:48, 1280x720, no narration: the captions carry the story. The video is recorded by
[`record_demo.mjs`](record_demo.mjs) against the real running system (API, built web UI, live TigerGraph, the configured
LLM provider), with nothing mocked. Timings below are those of the committed recording; [`captions.srt`](captions.srt)
holds the same captions with their exact times.

Rules kept on screen: only public questions are asked; the hidden question text is never loaded or shown; no `.env`,
credentials or hostnames appear; the serving model's id (which the page prints in the run metrics and on each trace
step) is blurred, and the rest of the page is unmodified.

| Time | Scene | On screen | Caption |
|---|---|---|---|
| 0:00 to 0:05 | Problem (title card) | Three problems: questions that need many documents, sources that disagree, facts that are not there | The problem: many documents, sources that disagree, and facts that are not there |
| 0:05 to 0:12 | Architecture (title card) | The system diagram: build once, one agent loop, TigerGraph on every answer, ten GSQL tools | A typed TigerGraph graph, ten installed GSQL tools, and an agent that plans its own steps |
| 0:12 to 0:15 | The app | The Round 2 page, the three statuses explained, the three per-question switches | The Round 2 page: ask a question and watch the agent query TigerGraph live |
| 0:15 to 0:31 | Live question | Question typed into the box: the public question about Kaori Icho's Olympic titles. The progress panel fills with live steps: the plan, then an `r2_athlete_medals` TigerGraph query | A live question: the agent plans, then calls installed GSQL queries on TigerGraph |
| 0:31 to 0:37 | Answer and citations | Status "answered", the answer, the explanation, citation chips; one chip opened to show the excerpt | Status "answered", with citations: only documents a tool actually returned |
| 0:37 to 0:47 | Trace | The trace: each model call and each TigerGraph step with its query, parameters, rows, milliseconds and tokens | Every model call and every TigerGraph call is a trace step: query, parameters, rows, tokens |
| 0:47 to 1:05 | Not in the corpus (run) | Question: who won the women's 4 x 100 metres relay at the 2028 Summer Olympics. The live panel shows searches that return nothing and the empty-result probe listing the nearest stored values | A fact that is not there: the agent searches, then says so |
| 1:05 to 1:16 | Not in the corpus (result) | Status `not_in_corpus`, no answer, then the long trace of searches | "not_in_corpus": no answer is invented, and the trace shows how hard it looked |
| 1:16 to 1:43 | Conflicting sources (run) | Question: a blog published on July 24 lists a different third place; does it supersede the athletics jury's result? | Conflicting sources: a blog posted later against a signed jury decision |
| 1:43 to 1:52 | Conflicting sources (result) | The answer: the signed jury decision is official and the later blog does not override it | Source records carry an authority class: a later blog does not override the jury |
| 1:52 to 2:00 | Submitted answers: partial | The "Submitted answers" tab, public set, answer for r2-pub-047: status `partial`, a newsletter says 42 competitors, the event article says 40, no reason is given | A submitted partial answer: two sources disagree (42 against 40) and the corpus gives no reason |
| 2:00 to 2:06 | Replay | The hidden-set tab (submitted answers only, no question text) and the "Replay command" panel with the live and replay commands | Replay: recorded model responses, TigerGraph queried live: 50 of 50 identical |
| 2:06 to 2:24 | Switches (run) | "Graph traversal off" ticked, the same Icho question asked again; the trace begins with a `mechanisms` step recording the request and the effective switches | Per-question switches: graph traversal off leaves text search only, an ablation |
| 2:24 to 2:29 | Switches (result) | The answer carries the switches it ran with | The page marks the run as non-default: not the submitted configuration |
| 2:29 to 2:36 | Results (title card) | A table from `submission/round-2/metrics.json`: public and hidden accuracy, statuses, tokens, latency, calls, replay, graph against text-only | Submitted run: 92.8% on the public set, 42 / 2 / 6 on the hidden set, replay 50 of 50 |
| 2:36 to 2:45 | Baselines (title card) | A table from `submission/round-2/baselines/COMPARISON.md`: agent, GraphRAG and basic RAG on the public set with the same LLM and graph: accuracy, exact answers, status accuracy, tokens, latency, calls; a footnote with the caveats | Same LLM and graph: agent 92.8%, GraphRAG 70.5%, basic RAG 29.1%, at 2.2x GraphRAG's tokens |
| 2:45 to 2:48 | End card | Title and repository address | (no caption) |

## Notes for re-recording

- The agent's wording, timings and even statuses vary between live runs (the submitted partial answer for r2-pub-047
  is shown from the shipped file, not re-run, for that reason). Re-read the captions against the new recording.
- The baselines card reads its numbers from `submission/round-2/baselines/COMPARISON.md` (single runs, deliberately
  simple baselines, basic RAG on lexical retrieval, latency measured on different days). Edit `cards/baselines.html`
  if that file changes, and re-record.
- Stills for checking legibility are in [`stills/`](stills/): twelve frames taken from `demo.mp4` with ffmpeg.
