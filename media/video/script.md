# Demo video: storyboard and captions

About 4:25, 1280x720. The captions carry the story; a voice can be added from [`narration.md`](narration.md)
(timed script, free text-to-speech routes) or with the offline script, which produced
[`demo_narrated.mp4`](demo_narrated.mp4). The video is recorded by [`record_demo.mjs`](record_demo.mjs) against the real
running system (API, built web UI, live TigerGraph, the configured LLM provider), with nothing mocked, and
[`record_cards.mjs`](record_cards.mjs) records the last cards, and [`assemble.py`](assemble.py) joins the two recordings into `demo.mp4` and [`captions.srt`](captions.srt). Timings below are those
of the committed recording.

What is real in the video: the UI scenes are the unmodified page running against live TigerGraph and the model; the
explanation cards (title, architecture, results, baselines, the six "What we tried, and why" cards, end) are static pages rendered from `cards/` and the figures.

Rules kept on screen: only public questions are asked or shown; the hidden question text is never loaded or shown (the
hidden tab shows submitted answers only); no `.env`, credentials or hostnames appear. The page prints the serving model's id
in the run metrics and on each trace step, and the results card reads it from `metrics.json`; it is shown unblurred.

| Time | Scene | On screen | Caption |
|---|---|---|---|
| 0:00 to 0:05 | Problem (title card) | Three problems: questions that need many documents, sources that disagree, facts that are not there | The problem: many documents, sources that disagree, and facts that are not there |
| 0:05 to 0:13 | Architecture (title card) | The system diagram: build once, one agent loop, TigerGraph on every answer, ten GSQL tools | A typed TigerGraph graph, ten installed GSQL tools, and an agent that plans its own steps |
| 0:13 to 0:16 | The app | The Round 2 page, the three statuses explained, the three per-question switches | The Round 2 page: ask a question and watch the agent query TigerGraph live |
| 0:16 to 0:33 | Live question | Question typed into the box: the public question about Kaori Icho's Olympic titles. The progress panel fills with live steps: the plan, then an `r2_athlete_medals` TigerGraph query | A live question: the agent plans, then calls installed GSQL queries on TigerGraph |
| 0:33 to 0:39 | Answer and citations | Status "answered", the answer, the explanation, citation chips; one chip opened to show the excerpt. The page shows the serving model (provider and model id) in the run metrics | Status "answered", with citations: only documents a tool actually returned |
| 0:39 to 0:49 | Trace | The trace: each model call and each TigerGraph step with its query, parameters, rows, milliseconds and tokens; the model is named on each LLM step | Every model call and every TigerGraph call is a trace step: query, parameters, rows, tokens |
| 0:49 to 1:13 | Not in the corpus (run) | Question: who won the women's 4 x 100 metres relay at the 2028 Summer Olympics. The live panel shows searches that return nothing and the empty-result probe listing the nearest stored values | A fact that is not there: the agent searches, then says so |
| 1:13 to 1:24 | Not in the corpus (result) | Status `not_in_corpus`, no answer, then the long trace of searches | "not_in_corpus": no answer is invented, and the trace shows how hard it looked |
| 1:24 to 1:52 | Conflicting sources (run) | Question: a blog published on July 24 lists a different third place; does it supersede the athletics jury's result? | Conflicting sources: a blog posted later against a signed jury decision |
| 1:52 to 2:00 | Conflicting sources (result) | The answer: the signed jury decision is official and the later blog does not override it | Source records carry an authority class: a later blog does not override the jury |
| 2:00 to 2:08 | Submitted answers: partial | The "Submitted answers" tab, public set, answer for r2-pub-047: status `partial`, a newsletter says 42 competitors, the event article says 40, no reason is given | A submitted partial answer: two sources disagree (42 against 40) and the corpus gives no reason |
| 2:08 to 2:17 | Replay (page) | The hidden-set tab (submitted answers only, no question text) and the "Replay command" panel with the live and replay commands | Replay: recorded model responses, TigerGraph queried live: 50 of 50 identical |
| 2:17 to 2:33 | Switches (run) | "Graph traversal off" ticked, the same Icho question asked again; the trace begins with a `mechanisms` step recording the request and the effective switches | Per-question switches: graph traversal off leaves text search only, an ablation |
| 2:33 to 2:39 | Switches (result) | The answer carries the switches it ran with | The page marks the run as non-default: not the submitted configuration |
| 2:39 to 2:47 | Results (title card) | A table from `submission/round-2/metrics.json`: public and hidden accuracy, statuses, tokens, the LLM as recorded in the file (read from it when recording), latency, calls, replay, graph against text-only | Submitted run: 92.8% on the public set, 42 / 2 / 6 on the hidden set, replay 50 of 50 |
| 2:47 to 2:56 | Baselines (title card) | A table from `submission/round-2/baselines/COMPARISON.md`: agent, GraphRAG and basic RAG on the public set with the same LLM and graph: accuracy, exact answers, status accuracy, tokens, latency, calls; a footnote with the caveats | Same LLM and graph: agent 92.8%, GraphRAG 70.5%, basic RAG 29.1%, at 2.2x GraphRAG's tokens |
| 2:56 to 3:14 | Tried 1 of 6: method and adopted | The method (identical code scores 87.8% to 95.6%, so paired comparisons against concurrent controls, 13 mechanisms screened) and the one adopted idea, the empty-result probe with loop hygiene: tokens -7.3% [-1,917, -240 per question], accuracy +0.6 [-1.4, +2.7] | What we tried: 13 ideas screened with paired comparisons; one made it in, at 7.3% fewer tokens |
| 3:14 to 3:28 | Tried 2 of 6: accuracy, not adopted | Compact tool results (92.9 to 77.6%), observation masking, source resolution, fixed result order, status check, eight more screened ideas and vector search plus a second idea, each with its number and reason | Not adopted for accuracy: compact tool results cost 15 points; the others showed no gain |
| 3:28 to 3:41 | Tried 3 of 6: why Round 2 costs more tokens | Round 1 routed first (median 2.6k), Round 2 runs the full loop (median 11.7k, mean 14.9k); input tokens by number of LLM calls; not-in-corpus answers 36.1k against 12.2k; vague questions' large result sets | Why Round 2 uses more tokens than Round 1: every question runs the full loop, and each call resends history |
| 3:41 to 3:56 | Tried 4 of 6: two token trials | Direct route (-5.2 points, tokens +6%) and compression (-0.6 points, tokens +3.4%), neither adopted, with the model-failover confound and the indicative first-provider figures | Two token trials, neither adopted: a direct route lost 5.2 points; compression added 3.4% tokens |
| 3:56 to 4:11 | Tried 5 of 6: optional, not default | Vector search (+2.3 points, +745 tokens; needs an embedding service), graph traversal off (64.0% against 90.5%), text tool mode, the Gemini and Kaggle fallbacks for live demos | Optional, not default: vector search, graph traversal off, text tool mode, and the demo-only fallback providers |
| 4:11 to 4:22 | Tried 6 of 6: at a glance | Three columns: adopted, optional switches, rejected | At a glance: adopted, optional, rejected |
| 4:22 to 4:25 | End card | Title and repository address | (no caption) |

## Notes for re-recording

- Start the API and the built web UI (see `../README.md`), then `node media/video/record_demo.mjs`, `node media/video/record_cards.mjs`
  (no system needed) and `python3 media/video/assemble.py`. Live wording, timings and statuses vary between runs; the submitted partial answer
  for r2-pub-047 is shown from the shipped file for that reason. Re-read the captions against a new recording.
- The baselines card reads its numbers from `submission/round-2/baselines/COMPARISON.md` (single runs, deliberately
  simple baselines, basic RAG on lexical retrieval, latency measured on different days). Edit `cards/baselines.html` if
  that file changes, and re-record.
- The "What we tried, and why" cards (`cards/tried-1.html` to `tried-6.html`) take their numbers from
  `docs/round-2/DESIGN-DECISIONS.md`, `docs/round-2/runs/*.md` (including the two token-trial reports) and
  `submission/round-2/baselines/COMPARISON.md`; the text tool mode and the demo-only fallback providers are from
  `docs/round-2/RUNBOOK.md` and `docs/round-2/LIVE-JUDGING.md`. Re-check them if those files change.
- Stills for checking legibility are in [`stills/`](stills/): eighteen frames taken from `demo.mp4` with ffmpeg.
