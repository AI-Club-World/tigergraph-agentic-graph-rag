# Media kit

Non-code artifacts for the submission: a blog post, social posts and a demo video. They live on the branch
`r2-improve-media` only; nothing here is part of the submission package or the `round-2` branch.

| Item | File | What it is |
|---|---|---|
| Blog post | [`blog/agentic-graphrag-on-tigergraph.md`](blog/agentic-graphrag-on-tigergraph.md) | About 1,650 words for a jury and developer audience: the problem, why a graph, the architecture, the agent loop, reproducibility, what did not work, results, how to run it. Three diagrams in `blog/img/`. |
| Social posts | [`social/posts.md`](social/posts.md) | A LinkedIn post, an X thread (7 posts, character counts shown), a short version, hashtags and the image to attach (`social/architecture.png`, `social/ui-answer.png`). |
| Demo video | [`video/demo.mp4`](video/demo.mp4) (3:46, 1280x720, 5.7 MB), [`video/demo_narrated.mp4`](video/demo_narrated.mp4) (the same with an offline synthetic voice, 7.3 MB), [`video/script.md`](video/script.md), [`video/captions.srt`](video/captions.srt), [`video/narration.md`](video/narration.md), [`video/narration.txt`](video/narration.txt), [`video/record_demo.mjs`](video/record_demo.mjs) | A captioned screen recording of the real system: the web page (live questions, trace, citations, not-in-corpus, conflicting sources, switches) and the command line (live graph check, `run.sh` on three public questions, record and strict replay, validator), then the results and baselines. Storyboard, subtitles, the recording script, a timed narration script with free text-to-speech routes, and an offline voice script. Seventeen legibility stills are in `video/stills/`; the title, results and baselines cards are in `video/cards/`. |

## Baselines

The blog post (section "Baselines: basic RAG and GraphRAG (same LLM)"), the posts and the video's baselines card carry
the comparison from [`submission/round-2/baselines/COMPARISON.md`](../submission/round-2/baselines/COMPARISON.md):
agent 92.8%, GraphRAG 70.5%, basic RAG 29.1% (partial-credit accuracy, public set, same LLM and graph), at about
2.2 times GraphRAG's tokens. The caveats are stated alongside: single runs, deliberately simple baselines, basic RAG
on lexical retrieval because the embedding service was unavailable, latency measured on different days.

## Where the numbers come from

Every figure in the blog post, the posts and the video's results card is copied from `submission/round-2/metrics.json`,
`score_public.json`, `RUN-INFO.md` or `docs/round-2/DESIGN-DECISIONS.md` (which names its own sources).

## Re-recording the video

The video is recorded against the real system, with nothing mocked: the API, the built web UI, live TigerGraph and the
configured LLM provider; the command-line scenes run the real commands. From the repository root, with `.env` or the
environment filled in (see [`.env.example`](../.env.example)):

```bash
python3 -m uvicorn ogr.api.main:app --app-dir backend/src --host 127.0.0.1 --port 8000 &
(cd frontend && npm ci && npm run build && npx vite preview --port 5173 --strictPort --host 127.0.0.1 &)
node media/video/record_demo.mjs         # records out/demo.webm and out/timeline.json (about 4.5 minutes, live)
python3 media/video/assemble.py          # speeds up the two captioned waits, writes demo.mp4 and captions.srt
python3 media/video/build_narration.py   # narration.json / narration.txt from the final caption times
media/video/scripts/make_narration.sh    # optional: offline voice, writes demo_narrated.mp4
```

Only public questions are asked or shown; the hidden question text is never loaded. The serving model's id appears in
the page (run metrics, trace steps) and on the results card, which reads it from `metrics.json`; it is not blurred.
The captions are an overlay added by the script, and `captions.srt` is written from the times at which each caption was
actually shown. The terminal scenes come from `video/terminal/server.py`, which runs a fixed allowlist of commands and
redacts hosts and key-shaped strings from their output. Live runs vary in wording and timing, so a re-recording will
differ in detail. The command-line scenes show the record-then-replay mechanism on a public question; a strict replay
of the shipped hidden-set cache is not shown because it reads the hidden questions file.
