# Media kit

Non-code artifacts for the submission: a blog post, social posts and a demo video. They live on the branch
`r2-improve-media` only; nothing here is part of the submission package or the `round-2` branch.

| Item | File | What it is |
|---|---|---|
| Blog post | [`blog/agentic-graphrag-on-tigergraph.md`](blog/agentic-graphrag-on-tigergraph.md) | About 1,300 words for a jury and developer audience: the problem, why a graph, the architecture, the agent loop, reproducibility, what did not work, results, how to run it. Three diagrams in `blog/img/`. |
| Social posts | [`social/posts.md`](social/posts.md) | A LinkedIn post, an X thread (7 posts, character counts shown), a short version, hashtags and the image to attach (`social/architecture.png`, `social/ui-answer.png`). |
| Demo video | [`video/demo.mp4`](video/demo.mp4), [`video/script.md`](video/script.md), [`video/captions.srt`](video/captions.srt), [`video/record_demo.mjs`](video/record_demo.mjs) | A captioned screen recording of the real system, 2:49, 1280x720, 5.3 MB, no narration audio: storyboard, subtitles and the script that records it. Twelve legibility stills are in `video/stills/`; the title and results cards are in `video/cards/`. |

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
configured LLM provider. From the repository root, with `.env` or the environment filled in
(see [`.env.example`](../.env.example)):

```bash
python3 -m uvicorn ogr.api.main:app --app-dir backend/src --host 127.0.0.1 --port 8000 &
(cd frontend && npm ci && npm run build && npx vite preview --port 5173 --strictPort --host 127.0.0.1 &)
node media/video/record_demo.mjs              # writes media/video/out/demo.webm, captions.srt, timeline.json
ffmpeg -i media/video/out/demo.webm -c:v libx264 -preset slow -crf 26 -pix_fmt yuv420p -movflags +faststart \
       -vf "scale=1280:720" -an media/video/demo.mp4
cp media/video/out/captions.srt media/video/captions.srt
```

Only public questions are asked. The hidden question text is never loaded or shown. The page prints the serving
model's id in the run metrics and on each trace step; the recording script blurs those two fields and leaves the rest
of the page unmodified. The captions are an overlay added by the script, and `captions.srt` is written from the times
at which each caption was actually shown. Live runs vary in wording and timing, so a re-recording will differ in detail.
