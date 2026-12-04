# Demo video: storyboard and captions

About 3:46, 1280x720. The captions carry the story; a voice can be added from [`narration.md`](narration.md)
(timed script, free text-to-speech routes) or with the offline script, which produced
[`demo_narrated.mp4`](demo_narrated.mp4). The video is recorded by [`record_demo.mjs`](record_demo.mjs) against the real
running system (API, built web UI, live TigerGraph, the configured LLM provider), with nothing mocked, and
[`assemble.py`](assemble.py) turns the recording into `demo.mp4` and [`captions.srt`](captions.srt). Timings below are those
of the committed recording.

What is real in the video: the UI scenes are the unmodified page running against live TigerGraph and the model. The
command-line scenes are real commands run during the recording, from the repository root, and their output is streamed
live into a terminal page by [`terminal/server.py`](terminal/server.py), which only runs a fixed allowlist of commands. The
long waits of two commands are sped up in post and say so in their captions ("sped up x4", "sped up x2"); nothing else is
cut.

Rules kept on screen: only public questions are asked or shown; the hidden question text is never loaded or shown; no
`.env`, credentials or hostnames appear (the terminal output is redacted by pattern and every terminal frame was checked).
The page prints the serving model's id in the run metrics and on each trace step, and the results card reads it from
`metrics.json`; it is shown unblurred. One thing the video does not show: a strict replay of the shipped hidden-set
cache. That replay (50 of 50 identical) is described in `submission/round-2/RUN-INFO.md`; it reads the hidden questions
file, so the command-line scene shows the same mechanism on a public question instead (record, then strict replay).

| Time | Scene | On screen | Caption |
|---|---|---|---|
| 0:00 to 0:05 | Problem (title card) | Three problems: questions that need many documents, sources that disagree, facts that are not there | The problem: many documents, sources that disagree, and facts that are not there |
| 0:05 to 0:12 | Architecture (title card) | The system diagram: build once, one agent loop, TigerGraph on every answer, ten GSQL tools | A typed TigerGraph graph, ten installed GSQL tools, and an agent that plans its own steps |
| 0:12 to 0:15 | The app | The Round 2 page, the three statuses explained, the three per-question switches | The Round 2 page: ask a question and watch the agent query TigerGraph live |
| 0:15 to 0:33 | Live question | Question typed into the box: the public question about Kaori Icho's Olympic titles. The progress panel fills with live steps: the plan, then an `r2_athlete_medals` TigerGraph query | A live question: the agent plans, then calls installed GSQL queries on TigerGraph |
| 0:33 to 0:39 | Answer and citations | Status "answered", the answer, the explanation, citation chips; one chip opened to show the excerpt. The page shows the serving model (provider and model id) in the run metrics | Status "answered", with citations: only documents a tool actually returned |
| 0:39 to 0:49 | Trace | The trace: each model call and each TigerGraph step with its query, parameters, rows, milliseconds and tokens; the model is named on each LLM step | Every model call and every TigerGraph call is a trace step: query, parameters, rows, tokens |
| 0:49 to 1:13 | Not in the corpus (run) | Question: who won the women's 4 x 100 metres relay at the 2028 Summer Olympics. The live panel shows searches that return nothing and the empty-result probe listing the nearest stored values | A fact that is not there: the agent searches, then says so |
| 1:13 to 1:24 | Not in the corpus (result) | Status `not_in_corpus`, no answer, then the long trace of searches | "not_in_corpus": no answer is invented, and the trace shows how hard it looked |
| 1:24 to 1:52 | Conflicting sources (run) | Question: a blog published on July 24 lists a different third place; does it supersede the athletics jury's result? | Conflicting sources: a blog posted later against a signed jury decision |
| 1:52 to 2:00 | Conflicting sources (result) | The answer: the signed jury decision is official and the later blog does not override it | Source records carry an authority class: a later blog does not override the jury |
| 2:00 to 2:08 | Submitted answers: partial | The "Submitted answers" tab, public set, answer for r2-pub-047: status `partial`, a newsletter says 42 competitors, the event article says 40, no reason is given | A submitted partial answer: two sources disagree (42 against 40) and the corpus gives no reason |
| 2:08 to 2:15 | Replay (page) | The hidden-set tab (submitted answers only, no question text) and the "Replay command" panel with the live and replay commands | Replay: recorded model responses, TigerGraph queried live: 50 of 50 identical |
| 2:15 to 2:31 | Switches (run) | "Graph traversal off" ticked, the same Icho question asked again; the trace begins with a `mechanisms` step recording the request and the effective switches | Per-question switches: graph traversal off leaves text search only, an ablation |
| 2:31 to 2:37 | Switches (result) | The answer carries the switches it ran with | The page marks the run as non-default: not the submitted configuration |
| 2:37 to 2:41 | Command line 1/6: live graph | A terminal page runs `python3 media/video/terminal/graph_counts.py`: read-only vertex counts from the LIVE TigerGraph graph next to the shipped counts, all `ok` | Run it, live (1/6): a read-only check of the live TigerGraph graph against the shipped counts |
| 2:41 to 2:57 | Command line 2/6: run.sh | `FRESH=1 ./run.sh` on three public questions against live TigerGraph and the model; the output streams in real time (the wait is sped up x4); it ends with the run summary and the self-score | Run it (2/6): ./run.sh on three public questions, live against TigerGraph and the model (sped up x4) |
| 2:57 to 3:02 | Command line 3/6: answers | `summarize.py`: status, tokens in and out, latency and TigerGraph queries per question (one answered question cites its documents, one is `not_in_corpus` with no citations) | Run it (3/6): answers with their status, tokens, latency and TigerGraph queries |
| 3:02 to 3:10 | Command line 4/6: record | One public question is run with `R2_LLM_CACHE=record`: the model responses are saved as it goes (sped up x2) | Run it (4/6): record one run: the model responses are saved as it goes (sped up x2) |
| 3:10 to 3:16 | Command line 5/6: strict replay | The same question with `R2_LLM_CACHE=replay R2_LLM_CACHE_STRICT=1`: no model call, TigerGraph queried live, finished in under a second | Run it (5/6): strict replay: same answer, no model call, TigerGraph queried live |
| 3:16 to 3:20 | Command line: replay check | `replay_check.py` compares the replay with the recorded run (status, answer, citations, every TigerGraph call) and prints `strict replay: MATCH`; it prints no question or answer text | The replay matches the recorded run: status, answer, citations and every query |
| 3:20 to 3:27 | Command line 6/6: validator | `scripts/validate_submission.py --public-only` on the submission files: `Validation PASSED (0 errors, 0 warnings)`, 298 query-log entries | Run it (6/6): the validator recomputes every metric: PASSED |
| 3:27 to 3:34 | Results (title card) | A table from `submission/round-2/metrics.json`: public and hidden accuracy, statuses, tokens, the LLM as recorded in the file (read from it when recording), latency, calls, replay, graph against text-only | Submitted run: 92.8% on the public set, 42 / 2 / 6 on the hidden set, replay 50 of 50 |
| 3:34 to 3:43 | Baselines (title card) | A table from `submission/round-2/baselines/COMPARISON.md`: agent, GraphRAG and basic RAG on the public set with the same LLM and graph: accuracy, exact answers, status accuracy, tokens, latency, calls; a footnote with the caveats | Same LLM and graph: agent 92.8%, GraphRAG 70.5%, basic RAG 29.1%, at 2.2x GraphRAG's tokens |
| 3:43 to 3:46 | End card | Title and repository address | (no caption) |

## Notes for re-recording

- Start the API and the built web UI (see `../README.md`), then `node media/video/record_demo.mjs` and
  `python3 media/video/assemble.py`. Live wording, timings and statuses vary between runs; the submitted partial answer
  for r2-pub-047 is shown from the shipped file for that reason. Re-read the captions against a new recording.
- The command-line scenes need `FRESH=1 ./run.sh` to be runnable, TigerGraph reachable and the LLM credentials in the
  environment or `.env`. They write only to `/tmp` and `out/` (git-ignored). The recording used `PYTHONPATH=backend/src`
  because it ran from a git worktree; after `pip install -e backend` it is not needed.
- The baselines card reads its numbers from `submission/round-2/baselines/COMPARISON.md` (single runs, deliberately
  simple baselines, basic RAG on lexical retrieval, latency measured on different days). Edit `cards/baselines.html` if
  that file changes, and re-record.
- Stills for checking legibility are in [`stills/`](stills/): seventeen frames taken from `demo.mp4` with ffmpeg
  (`09` to `15` are the command-line scenes).
