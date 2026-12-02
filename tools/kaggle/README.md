# Kaggle embedding / LLM host (development helper)

`kaggle_server.py` is a single file for a Kaggle GPU notebook: paste it into the editor, edit the
settings block at the top and run it. It serves an Ollama chat model behind a Cloudflare tunnel; the
catalog embedding models are optional. `embedding_server_2.ipynb` is a separate notebook for the
embedding models and does not embed this script, so the two are maintained independently.

**The submitted Round-2 run did not use this server.** It used a hosted LLM API. `build.sh` and
`run.sh` need only TigerGraph, the corpus and an LLM endpoint; this host is for development
experiments with an open model. Secrets (tunnel token, API key, Hugging Face token) are read from
Kaggle Secrets, never from the file.

## Settings (top of `kaggle_server.py`)

| Setting | Default | Meaning |
|---|---|---|
| `ENABLE_EMBEDDINGS` | `False` | Chat-only by default: no embedding models are downloaded or loaded and `/embed*` answers 503, so both GPUs are free for the chat model. Set `True` to serve the embedding models too. |
| `ENABLE_CHAT` | `True` | Start Ollama and the chat model. |
| `CHAT_MODEL` | a tool-capable Ollama tag | Any Ollama library tag that Ollama marks as supporting tools; the Round-2 agent needs tool calling. |
| `CHAT_CONTEXT` | `32768` | Context window in tokens. It is baked into a derived model, because Ollama's `/v1` API has no context setting and its default silently truncates long prompts. |
| `SERVE_MODEL` | `r2-chat` | Name of that derived model (`CHAT_MODEL` plus the context). Every `/v1` and `/chat` request is served by it, whatever model name the client sends. |
| `CHAT_THINK` | `False` | `False`: `/v1` requests without their own reasoning setting get `reasoning_effort="none"` (faster, fewer timeouts). |
| `KV_CACHE_TYPE` | `q8_0` | KV-cache precision (`f16`, `q8_0`, `q4_0`); `q8_0` roughly halves context memory. |
| `KEEPALIVE_EVERY_S` | `15` | While the model works, `/v1` sends a whitespace byte this often so the tunnel's idle limit (about 100 s) does not end the request with HTTP 524. |
| `MAX_RUNTIME_HOURS` | `10` | The script stops itself after this long. |

Because of the keep-alive, a non-streaming `/v1` POST always returns HTTP 200; an upstream error
comes back as an OpenAI-style error body (`{"error": {"message": ..., "code": ...}}`). Clients that
stream (`stream: true`) are passed straight through.

## Startup checks (read the notebook log)

- **GPU placement.** The log prints `ollama ps`; you want `100% GPU`. A CPU share means the model
  is slow: lower `CHAT_CONTEXT` or pick a smaller model. The Ollama server log path is printed too
  (check it for CPU offload or out-of-memory).
- **`/v1 tool-call self-test (the agent's path): PASS`.** A request with one tool through the same
  `/v1` endpoint the agent uses. `FAIL` means the model or its tool template does not return tool
  calls; pick another model.

## Seed mode

Seed mode downloads the model so a later run can reuse it from Kaggle's saved output. Kaggle caps
output at 20 GB, so a larger model cannot be cached this way and is downloaded on every run.

## Settings for the Round-2 agent (`.env`)

```
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=<public url>/v1
LLM_MODEL=r2-chat
LLM_API_KEY=<API_KEY if set, else any value>
LLM_SUPPORTS_TOOL_CALLING=true
LLM_REPORTS_TOKEN_USAGE=auto
LLM_REQUESTS_PER_MINUTE=0
LLM_MAX_TOKENS=4096
```

`<public url>` is the tunnel address the notebook log prints; do not commit it.

### As the primary LLM, with fallbacks

These settings are the primary provider. To keep a run alive when the tunnel drops (HTTP 502/524, timeouts),
add fallback profiles: `LLM_FALLBACKS=nvidia,gemini` plus `LLM_NVIDIA_*` / `LLM_GEMINI_*` (placeholders in
`.env.example`, behaviour in docs/round-2/RUNBOOK.md, section "LLM provider fallback"). The run then records the serving provider
per step; name the provider(s) used in `RUN-INFO.md`.

The submitted Round-2 answers did not come from this server: they came from a hosted NVIDIA Nemotron-family model (the exact id is recorded in the traces and `metrics.json`), which is a different model from the one served here. This server is for demos and development, not for exact reproduction of the submitted answers.
To run the agent on the Kaggle server instead, use the settings above as the primary LLM, set `LLM_MODEL` to the served
model name (`SERVE_MODEL`, default `r2-chat`) and confirm the startup line `/v1 tool-call self-test (the agent's path): PASS`.
Answers will differ from the submitted ones, so name the provider and model in `RUN-INFO.md` for any run you submit.
