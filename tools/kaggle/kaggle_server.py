# =============================================================================
#  Kaggle: an Ollama chat model behind a Cloudflare tunnel; the 5 embedding models are
#  optional (ENABLE_EMBEDDINGS, off by default)
#  ONE FILE. Delete everything in the Kaggle editor, paste this, edit CONFIG.
# =============================================================================
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.request

# ================================ CONFIG =====================================
# Each secret below can be given in ONE of three ways (checked in this order):
#   1) typed right here between the quotes   (simple, but anyone who can see
#      this notebook can read it -- keep the notebook PRIVATE if you do this)
#   2) a Kaggle Secret with the SAME NAME    (recommended; Add-ons > Secrets)
#   3) an environment variable of that name  (only useful outside Kaggle)

MODE = "serve"                    # "serve" = run the API
                                  # "seed"  = only download models into a reusable cache, then stop

HF_TOKEN = ""                     # Hugging Face READ token (EmbeddingGemma is gated)
API_KEY = ""                      # optional: if set, every endpoint except /health
                                  # needs the header  X-API-Key: <this value>
                                  # (or "Authorization: Bearer <value>" on /v1)

# Tunnel. Leave both empty for a Cloudflare Quick Tunnel (free, no account,
# but a NEW random *.trycloudflare.com URL on every run). For a FIXED URL,
# create a Cloudflare named tunnel (Zero Trust > Networks > Tunnels) whose
# public hostname points to http://localhost:8000, and give its token and
# hostname here (or as Kaggle Secrets of the same names).
CLOUDFLARE_TUNNEL_TOKEN = ""
CLOUDFLARE_TUNNEL_HOSTNAME = ""   # e.g. llm.example.com (no "https://")

ENABLE_EMBEDDINGS = False         # False: no embedding models are loaded or downloaded;
                                  #        /embed* answer 503 (frees both GPUs for the chat model)
ENABLE_CHAT = True                # False: no Ollama, no chat model; /chat* and /v1/* answer 503
                                  # (at least one of the two must be True)

MAX_RUNTIME_HOURS = 10            # the script stops itself after this long
CHAT_MODEL = "nemotron-3.5-lightning:30b-a3b"
                                  # any Ollama library tag; the Round-2 agent needs one
                                  # that Ollama marks as supporting TOOLS (tool calling).
                                  # Fallbacks: "qwen3.8:27b" (18 GB), "mimo-v2.6:9b" (6.6 GB)
CHAT_CONTEXT = 32768              # context window (tokens). Baked into a derived model
                                  # (SERVE_MODEL) because Ollama's /v1 API has no
                                  # context setting; its default (4096) silently truncates.
CHAT_THINK = False                # False: /v1 requests without their own reasoning setting
                                  # get reasoning_effort="none" (faster; fewer timeouts)
KV_CACHE_TYPE = "q8_0"            # "f16" | "q8_0" | "q4_0": q8_0 halves context memory
SERVE_MODEL = "r2-chat"           # the derived model actually served (CHAT_MODEL + num_ctx)
KEEPALIVE_EVERY_S = 15            # /v1 sends a whitespace byte this often while the model
                                  # works, so Cloudflare's ~100 s idle limit never hits (HTTP 524)
# =============================================================================

MODEL_REGISTRY = {
    "qwen3-embedding-0.6b": {
        "repo": "Qwen/Qwen3-Embedding-0.6B",
        "query_prefix": ("Instruct: Given a web search query, "
                         "retrieve relevant passages that answer the query\nQuery: "),
        "passage_prefix": "",
        "trust_remote_code": False,
    },
    "embeddinggemma-300m": {
        "repo": "google/embeddinggemma-300m",
        "query_prefix": "task: search result | query: ",
        "passage_prefix": "title: none | text: ",
        "trust_remote_code": False,
    },
    "gte-large-en-v1.5": {
        "repo": "Alibaba-NLP/gte-large-en-v1.5",
        "query_prefix": "",
        "passage_prefix": "",
        "trust_remote_code": True,   # also fetches a small code repo from HF at load time
    },
    "mxbai-embed-large-v1": {
        "repo": "mixedbread-ai/mxbai-embed-large-v1",
        "query_prefix": "Represent this sentence for searching relevant passages: ",
        "passage_prefix": "",
        "trust_remote_code": False,
    },
    "bge-large-en-v1.5": {
        "repo": "BAAI/bge-large-en-v1.5",
        "query_prefix": "Represent this sentence for searching relevant passages: ",
        "passage_prefix": "",
        "trust_remote_code": False,
    },
}


def log(msg=""):
    print(msg, flush=True)


def banner(msg):
    log("=" * 64)
    log(msg)
    log("=" * 64)


if MODE not in ("serve", "seed"):
    raise ValueError(f'MODE must be "serve" or "seed", got {MODE!r}')
if not (ENABLE_EMBEDDINGS or ENABLE_CHAT):
    raise ValueError("ENABLE_EMBEDDINGS and ENABLE_CHAT are both False: nothing to serve")

# ------------------------------------------------------------ dependencies
def install_dependencies():
    pkgs = ["huggingface_hub", "fastapi", "uvicorn[standard]", "ollama", "requests", "httpx"]
    if ENABLE_EMBEDDINGS:   # the embedding stack is large; skip it when it is not used
        pkgs += ["sentence-transformers>=3.4.0", "transformers>=4.51.0", "einops"]
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", *pkgs], check=True)
    log("dependencies installed")


install_dependencies()

# ------------------------------------------------------------ settings
def get_setting(name, hardcoded=""):
    """hardcoded value -> Kaggle Secret -> environment variable -> ''."""
    if hardcoded and hardcoded.strip():
        return hardcoded.strip()
    try:
        from kaggle_secrets import UserSecretsClient
        value = UserSecretsClient().get_secret(name)
        if value and value.strip():
            return value.strip()
    except Exception as e:  # noqa: BLE001 - secrets are optional; any failure falls back to the environment
        log(f"secret {name!r} not read from Kaggle secrets ({type(e).__name__}); using the environment")
    return os.environ.get(name, "").strip()


# ------------------------------------------------------------ cache dirs
def find_cache(name, root="/kaggle/input", max_depth=3):
    """Look for a folder called `name` inside any attached dataset/notebook output."""
    for cur, dirs, _ in os.walk(root):
        if name in dirs:
            return os.path.join(cur, name)
        if cur[len(root):].count(os.sep) >= max_depth:
            dirs[:] = []
    return None


def setup_cache_dirs():
    if MODE == "seed":
        hf_dir, ollama_dir = "/kaggle/working/hf_cache", "/kaggle/working/ollama_models"
    else:
        hf_dir, ollama_dir = "/tmp/hf_cache", "/tmp/ollama_models"
        for cache_name, dest in (("hf_cache", hf_dir), ("ollama_models", ollama_dir)):
            found = find_cache(cache_name)
            if found:
                log(f"cache found: copying {found} -> {dest}")
                shutil.copytree(found, dest, dirs_exist_ok=True)
            else:
                log(f"no '{cache_name}' attached under /kaggle/input -> will download fresh")
    os.makedirs(hf_dir, exist_ok=True)
    os.makedirs(ollama_dir, exist_ok=True)
    os.environ["HF_HOME"] = hf_dir          # must be set before huggingface_hub is imported
    os.environ["OLLAMA_MODELS"] = ollama_dir
    return hf_dir, ollama_dir


HF_DIR, OLLAMA_DIR = setup_cache_dirs()

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import Response
from huggingface_hub import list_repo_files, login, snapshot_download
from pydantic import BaseModel

HF_TOKEN_VALUE = get_setting("HF_TOKEN", HF_TOKEN)
API_KEY_VALUE = get_setting("API_KEY", API_KEY)
if HF_TOKEN_VALUE:
    login(token=HF_TOKEN_VALUE)
    log("Hugging Face: authenticated")
else:
    log("WARNING: no HF_TOKEN found -- EmbeddingGemma (gated) will fail to download")


def local_model_dir(name):
    return os.path.join(HF_DIR, name)


def download_embedding_model(name, cfg):
    """Plain-directory download (no symlinks) so it survives being saved as
    Kaggle output and copied back later."""
    target = local_model_dir(name)
    if os.path.exists(os.path.join(target, "config.json")):
        log(f"  {name}: already present")
        return
    ignore = ["*.onnx", "*.onnx_data", "onnx/*", "openvino/*", "*.h5", "*.msgpack",
              "tf_model*", "flax_model*", "rust_model*", "*.ot", "*.gguf"]
    files = list_repo_files(cfg["repo"], token=HF_TOKEN_VALUE or None)
    if any(f.endswith(".safetensors") for f in files):
        ignore += ["*.bin", "pytorch_model*"]
    log(f"  downloading {cfg['repo']} ...")
    snapshot_download(cfg["repo"], local_dir=target, token=HF_TOKEN_VALUE or None,
                      ignore_patterns=ignore)


def dir_size_gb(path):
    total = 0
    for cur, _, files in os.walk(path):
        for f in files:
            total += os.path.getsize(os.path.join(cur, f))
    return total / 1e9


# ------------------------------------------------------------ Ollama
def start_ollama():
    log("installing Ollama ...")
    # recent Ollama installers need zstd; best-effort, harmless if already there
    subprocess.run("which zstd >/dev/null 2>&1 || (apt-get update -qq && apt-get install -y -qq zstd)",
                   shell=True, check=False)
    subprocess.run("curl -fsSL https://ollama.com/install.sh | sh", shell=True, check=True)
    log(f"starting Ollama server (models dir: {OLLAMA_DIR}, context {CHAT_CONTEXT}) ...")
    env = os.environ.copy()
    env["OLLAMA_CONTEXT_LENGTH"] = str(CHAT_CONTEXT)  # default is small and truncates silently
    env["OLLAMA_KEEP_ALIVE"] = "-1"                   # never unload the model between questions
    env["OLLAMA_NUM_PARALLEL"] = "1"                  # one request at a time: whole context each
    env["OLLAMA_FLASH_ATTENTION"] = "1"               # needed for a quantised KV cache
    env["OLLAMA_KV_CACHE_TYPE"] = KV_CACHE_TYPE       # smaller context memory -> fits on 2x T4
    log_path = "/kaggle/working/ollama.log" if os.path.isdir("/kaggle/working") else "/tmp/ollama.log"
    log(f"Ollama server log: {log_path}  (check it for CPU offload / out-of-memory)")
    ollama_log = open(log_path, "a")  # noqa: SIM115 - the log file stays open for the life of the process
    proc = subprocess.Popen(["ollama", "serve"], stdout=ollama_log, stderr=subprocess.STDOUT, env=env)
    import ollama
    client = ollama.Client(host="http://127.0.0.1:11434")
    for _ in range(60):
        try:
            client.list()
            return proc, client
        except Exception:  # noqa: BLE001 - best effort, must not stop the server
            time.sleep(1)
    raise RuntimeError("Ollama server did not come up in time")


def _field(obj, key):
    return obj.get(key) if hasattr(obj, "get") else getattr(obj, key, None)


def pull_model(client, model):
    log(f"pulling {model} (instant if the cache already has it) ...")
    last = 0.0
    for p in client.pull(model, stream=True):
        total, done = _field(p, "total"), _field(p, "completed")
        if total and done and time.time() - last > 15:
            log(f"  {_field(p, 'status')}: {done / 1e9:.1f} / {total / 1e9:.1f} GB")
            last = time.time()
    log("pull complete")


def create_serve_model():
    """Derive SERVE_MODEL from CHAT_MODEL with num_ctx baked in: Ollama's
    OpenAI-compatible /v1 API cannot set the context size per request."""
    modelfile = f"/tmp/{SERVE_MODEL}.Modelfile"
    with open(modelfile, "w") as f:
        f.write(f"FROM {CHAT_MODEL}\nPARAMETER num_ctx {CHAT_CONTEXT}\n")
    subprocess.run(["ollama", "create", SERVE_MODEL, "-f", modelfile], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    log(f"served model: {SERVE_MODEL} = {CHAT_MODEL} with num_ctx {CHAT_CONTEXT}")


def test_chat(client):
    """A short generation (also loads the model onto the GPUs). Enough tokens
    that a model that reasons first still answers; thinking off where supported."""
    msgs = [{"role": "user", "content": "Reply with just the word: ready"}]
    try:
        r = client.chat(model=SERVE_MODEL, messages=msgs, options={"num_predict": 64}, think=False)
    except TypeError:  # older ollama client without `think`
        r = client.chat(model=SERVE_MODEL, messages=msgs, options={"num_predict": 64})
    return r["message"]["content"]


def test_v1_tool_call():
    """The Round-2 agent's exact path: OpenAI /v1 chat completions with a tool.
    Returns (ok, detail)."""
    import requests
    body = {
        "model": SERVE_MODEL, "temperature": 0,
        "messages": [{"role": "user", "content": "What is the weather in Paris? Use the tool."}],
        "tools": [{"type": "function", "function": {
            "name": "get_weather", "description": "Current weather for a city",
            "parameters": {"type": "object", "properties": {"city": {"type": "string"}},
                           "required": ["city"]}}}],
    }
    if not CHAT_THINK:
        body["reasoning_effort"] = "none"
    try:
        t0 = time.time()
        r = requests.post("http://127.0.0.1:11434/v1/chat/completions", json=body, timeout=300).json()
        msg = r["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        detail = (f"{len(calls)} tool call(s) {[c['function']['name'] for c in calls]}, "
                  f"usage={r.get('usage')}, {time.time() - t0:.1f}s")
        return bool(calls), detail
    except Exception as e:  # noqa: BLE001 - best effort, must not stop the server
        return False, f"error: {e}"


def gpu_placement():
    """`ollama ps` shows how the loaded model is split (want '100% GPU')."""
    try:
        return subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=30,
                              check=False).stdout.strip()
    except Exception as e:  # noqa: BLE001 - best effort, must not stop the server
        return f"ollama ps failed: {e}"


def tools_supported(model):
    """Whether Ollama lists the model as tool-capable (the agent needs it)."""
    try:
        import requests
        info = requests.post("http://127.0.0.1:11434/api/show", json={"model": model}, timeout=30).json()
        return "tools" in (info.get("capabilities") or [])
    except Exception:  # noqa: BLE001 - best effort, must not stop the server
        return None


# ------------------------------------------------------------ API
class EmbedRequest(BaseModel):
    model: str
    texts: list[str]
    prefix: str = "none"   # "query" | "passage" | "none"
    normalize: bool = True


class ChatRequest(BaseModel):
    messages: list[dict]
    temperature: float = 0.7
    max_tokens: int = 1024


def require_key(x_api_key: str = Header(default=""), authorization: str = Header(default="")):
    bearer = authorization[7:] if authorization.lower().startswith("bearer ") else ""
    if API_KEY_VALUE and API_KEY_VALUE not in (x_api_key, bearer):
        raise HTTPException(401, "missing or invalid X-API-Key / Authorization header")


LOADED = {}            # filled by run_serve()
ollama_client = None   # set by run_serve()
app = FastAPI(title="Kaggle Embedding + Chat Server")
AUTH = [Depends(require_key)]


def need_embeddings():
    if not ENABLE_EMBEDDINGS:
        raise HTTPException(503, "embedding models are disabled on this server (ENABLE_EMBEDDINGS = False)")


def need_chat():
    if not ENABLE_CHAT:
        raise HTTPException(503, "the chat model is disabled on this server (ENABLE_CHAT = False)")


EMBED = AUTH + [Depends(need_embeddings)]
CHAT = AUTH + [Depends(need_chat)]


@app.get("/health")
def health():
    pulled = False
    if ENABLE_CHAT and ollama_client is not None:
        try:
            names = [m["model"] for m in ollama_client.list().get("models", [])]
            pulled = any(n.split(":")[0] == SERVE_MODEL for n in names)
        except Exception:  # noqa: BLE001 - best effort, must not stop the server
            pulled = False
    return {"status": "ok", "embeddings_enabled": ENABLE_EMBEDDINGS, "chat_enabled": ENABLE_CHAT,
            "embedding_models_loaded": list(LOADED.keys()), "chat_model_pulled": pulled}


@app.get("/embed/status", dependencies=EMBED)
def embed_status():
    results = {}
    for name, info in LOADED.items():
        try:
            t0 = time.time()
            vec = info["model"].encode(["status check"], convert_to_numpy=True)
            results[name] = {"up": True, "dim": len(vec[0]),
                             "latency_ms": round((time.time() - t0) * 1000, 1)}
        except Exception as e:  # noqa: BLE001 - best effort, must not stop the server
            results[name] = {"up": False, "error": str(e)}
    return {"all_up": all(r["up"] for r in results.values()), "models": results}


@app.get("/chat/status", dependencies=CHAT)
def chat_status():
    try:
        t0 = time.time()
        reply = test_chat(ollama_client)
        return {"up": True, "model": CHAT_MODEL, "served_as": SERVE_MODEL,
                "tools": tools_supported(CHAT_MODEL), "context": CHAT_CONTEXT,
                "latency_ms": round((time.time() - t0) * 1000, 1), "sample_reply": reply,
                "gpu": gpu_placement()}
    except Exception as e:  # noqa: BLE001 - best effort, must not stop the server
        return {"up": False, "model": CHAT_MODEL, "error": str(e)}


@app.get("/models", dependencies=EMBED)
def list_models():
    return {n: {"repo": i["repo"], "dim": i["dim"], "max_seq_length": i["max_seq_length"],
                "device": i["device"],
                "supports_prefix": bool(i["query_prefix"] or i["passage_prefix"])}
            for n, i in LOADED.items()}


@app.post("/embed", dependencies=EMBED)
def embed(req: EmbedRequest):
    if req.model not in LOADED:
        raise HTTPException(404, f"unknown model '{req.model}'. Available: {list(LOADED.keys())}")
    if not req.texts:
        raise HTTPException(400, "texts must be a non-empty list")
    info = LOADED[req.model]
    prefix = {"query": info["query_prefix"], "passage": info["passage_prefix"]}.get(req.prefix, "")
    vectors = info["model"].encode([prefix + t for t in req.texts],
                                   normalize_embeddings=req.normalize, convert_to_numpy=True)
    return {"model": req.model, "dim": info["dim"], "embeddings": vectors.tolist()}


@app.post("/chat", dependencies=CHAT)
def chat(req: ChatRequest):
    try:
        r = ollama_client.chat(model=SERVE_MODEL, messages=req.messages,
                               options={"temperature": req.temperature,
                                        "num_predict": req.max_tokens})
    except Exception as e:
        raise HTTPException(500, f"chat inference error: {e}") from e
    return {"model": CHAT_MODEL, "content": r["message"]["content"],
            "usage": {"prompt_tokens": r.get("prompt_eval_count"),
                      "completion_tokens": r.get("eval_count")}}


# OpenAI-compatible API: /v1/* is forwarded to Ollama's own OpenAI endpoint
# (chat completions with tool calling and token usage, /v1/models). Clients
# such as the Round-2 agent use LLM_BASE_URL=<public url>/v1, any API key
# (it must equal API_KEY when one is set) and any LLM_MODEL name: the request
# is always served by SERVE_MODEL (CHAT_MODEL with the configured context).
#
# Non-streaming POSTs (what the agent sends) can take longer than Cloudflare's
# ~100 s limit on a slow GPU, which would fail with HTTP 524. So the reply is
# streamed: a whitespace byte every KEEPALIVE_EVERY_S seconds while Ollama
# works, then the JSON body. Leading whitespace is valid JSON, so clients
# parse it normally. The status is sent before the work finishes, so it is
# always 200; an upstream error is returned as an OpenAI-style error body.
def _rewrite_body(raw):
    import json
    try:
        data = json.loads(raw)
    except Exception:  # noqa: BLE001 - best effort, must not stop the server
        return raw, False
    if not isinstance(data, dict):
        return raw, False
    data["model"] = SERVE_MODEL
    if not CHAT_THINK and "reasoning_effort" not in data and "reasoning" not in data:
        data["reasoning_effort"] = "none"
    return json.dumps(data).encode(), bool(data.get("stream"))


@app.api_route("/v1/{path:path}", methods=["GET", "POST"], dependencies=CHAT)
async def openai_compat(path: str, request: Request):
    import asyncio
    import json

    import httpx
    from fastapi.responses import StreamingResponse

    url = f"http://127.0.0.1:11434/v1/{path}"
    headers = {"Content-Type": request.headers.get("content-type", "application/json")}
    raw = await request.body()
    body, streaming = _rewrite_body(raw) if request.method == "POST" and raw else (raw, False)

    if request.method != "POST" or streaming:   # GETs and client-side streams: plain pass-through
        async with httpx.AsyncClient(timeout=900) as client:
            upstream = await client.request(request.method, url, content=body, headers=headers)
        return Response(content=upstream.content, status_code=upstream.status_code,
                        media_type=upstream.headers.get("content-type"))

    async def call_upstream():
        async with httpx.AsyncClient(timeout=900) as client:
            return await client.post(url, content=body, headers=headers)

    async def with_keepalive():
        task = asyncio.create_task(call_upstream())
        while True:
            done, _ = await asyncio.wait({task}, timeout=KEEPALIVE_EVERY_S)
            if done:
                break
            yield b" "
        try:
            upstream = task.result()
            if upstream.status_code >= 400:
                yield json.dumps({"error": {"message": upstream.text[:2000],
                                            "code": upstream.status_code}}).encode()
            else:
                yield upstream.content
        except Exception as e:  # noqa: BLE001 - best effort, must not stop the server
            yield json.dumps({"error": {"message": f"upstream failure: {e}", "code": 502}}).encode()

    return StreamingResponse(with_keepalive(), media_type="application/json")


# ------------------------------------------------------------ tunnel
def find_free_port(start=8000, tries=10):
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"no free port in {start}-{start + tries}")


def cloudflared_bin():
    cf_bin = "/kaggle/working/cloudflared"
    if not os.path.exists(cf_bin):
        urllib.request.urlretrieve(
            "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
            cf_bin)
        os.chmod(cf_bin, os.stat(cf_bin).st_mode | stat.S_IEXEC)
    return cf_bin


def run_named_tunnel(token, hostname):
    """A Cloudflare named tunnel: the same https://<hostname> on every run.
    Its public hostname must point to http://localhost:8000 (the port below)."""
    proc = subprocess.Popen([cloudflared_bin(), "tunnel", "--no-autoupdate", "run", "--token", token],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in proc.stdout:
        if "Registered tunnel connection" in line:
            return proc, "https://" + hostname.replace("https://", "").strip("/")
    raise RuntimeError("named tunnel exited before registering a connection")


def run_cloudflare(port):
    cf_bin = cloudflared_bin()
    proc = subprocess.Popen([cf_bin, "tunnel", "--url", f"http://localhost:{port}"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    pattern = re.compile(r"https://[a-zA-Z0-9\-]+\.trycloudflare\.com")
    for line in proc.stdout:
        m = pattern.search(line)
        if m:
            return proc, m.group(0)
    raise RuntimeError("cloudflared exited without printing a URL")


# ------------------------------------------------------------ MODE: seed
def run_seed():
    banner("SEED MODE: downloading models once so later runs can skip the download")
    if ENABLE_EMBEDDINGS:
        for name, cfg in MODEL_REGISTRY.items():
            download_embedding_model(name, cfg)
    else:
        log("embeddings disabled: skipping embedding downloads")
    if ENABLE_CHAT:
        proc, client = start_ollama()
        pull_model(client, CHAT_MODEL)
        proc.terminate()
        log("NOTE: Kaggle output is capped at 20 GB; a larger model (e.g. the 25 GB "
            "nemotron-3.5-lightning q4) cannot be cached this way and downloads on every run.")
    else:
        log("chat disabled: skipping the Ollama model pull")
    banner("SEED COMPLETE")
    log(f"hf_cache      : {dir_size_gb(HF_DIR):.1f} GB   ({HF_DIR})")
    log(f"ollama_models : {dir_size_gb(OLLAMA_DIR):.1f} GB   ({OLLAMA_DIR})")
    log("Kaggle output is capped at 20 GB in total.")
    log("NEXT: 1) Save Version > Save & Run All (this saves the folders above as output)")
    log("      2) on that version's Output tab choose New Dataset")
    log("      3) attach the dataset to this notebook (Add Input), set MODE = 'serve', run")


# ------------------------------------------------------------ MODE: serve
def run_serve():
    global ollama_client
    import uvicorn
    if ENABLE_EMBEDDINGS:
        import torch
        from sentence_transformers import SentenceTransformer

    tunnel_token = get_setting("CLOUDFLARE_TUNNEL_TOKEN", CLOUDFLARE_TUNNEL_TOKEN)
    tunnel_host = get_setting("CLOUDFLARE_TUNNEL_HOSTNAME", CLOUDFLARE_TUNNEL_HOSTNAME)

    if ENABLE_EMBEDDINGS:
        banner("LOADING EMBEDDING MODELS ONTO GPU 0")
        n_gpus = torch.cuda.device_count()
        device = "cuda:0" if n_gpus > 0 else "cpu"
        log(f"visible GPUs: {n_gpus} -> embeddings on {device}")
    else:
        log("embeddings disabled (ENABLE_EMBEDDINGS = False)")
    for name, cfg in (MODEL_REGISTRY.items() if ENABLE_EMBEDDINGS else []):
        local = local_model_dir(name)
        use_local = os.path.exists(os.path.join(local, "config.json"))
        log(f"loading {name} from {'cache' if use_local else 'Hugging Face (downloading)'} ...")
        model = SentenceTransformer(local if use_local else cfg["repo"], device=device,
                                    trust_remote_code=cfg["trust_remote_code"],
                                    token=HF_TOKEN_VALUE or None)
        LOADED[name] = {
            "model": model, "device": device,
            "dim": model.get_sentence_embedding_dimension(),
            "max_seq_length": model.max_seq_length, "repo": cfg["repo"],
            "query_prefix": cfg["query_prefix"], "passage_prefix": cfg["passage_prefix"],
        }
        log(f"  -> ready, dim={LOADED[name]['dim']}")

    ollama_proc = tools = None
    if ENABLE_CHAT:
        banner("STARTING OLLAMA + CHAT MODEL")
        ollama_proc, ollama_client = start_ollama()
        pull_model(ollama_client, CHAT_MODEL)
        create_serve_model()
        log(f"chat model ready: {SERVE_MODEL} (test reply: {test_chat(ollama_client)!r})")
        log("GPU placement (want 100% GPU; a CPU share means slow -> lower CHAT_CONTEXT "
            "or pick a smaller model):\n" + gpu_placement())
        tools = tools_supported(CHAT_MODEL)
        if tools is False:
            log(f"WARNING: Ollama does not list TOOLS for {CHAT_MODEL}: the Round-2 agent needs tool "
                "calling. Pick a tool-capable model (ollama.com/search?c=tools) in CHAT_MODEL.")
        else:
            log(f"tool calling: {'supported' if tools else 'unknown'}")
        ok, detail = test_v1_tool_call()
        log(f"/v1 tool-call self-test (the agent's path): {'PASS' if ok else 'FAIL'} -- {detail}")
    else:
        log("chat disabled (ENABLE_CHAT = False): Ollama is not started")

    # 8000 when free: a named tunnel's hostname is configured to point there.
    port = find_free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    time.sleep(3)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
            health_ok = r.status == 200
    except Exception:  # noqa: BLE001 - best effort, must not stop the server
        health_ok = False
    log(f"local API {'up' if health_ok else 'FAILED its health check'} on port {port}")

    cf_proc = None
    if tunnel_token and tunnel_host:
        if port != 8000:
            log(f"WARNING: serving on port {port}, but a named tunnel usually points to 8000")
        try:
            cf_proc, public_url = run_named_tunnel(tunnel_token, tunnel_host)
            mode_label = "cloudflare named tunnel (FIXED URL)"
        except Exception as e:  # noqa: BLE001 - best effort, must not stop the server
            log(f"named tunnel failed: {e} -- falling back to a Quick Tunnel")
    if cf_proc is None:
        cf_proc, public_url = run_cloudflare(port)
        mode_label = "cloudflare quick tunnel (RANDOM URL -- changes every run)"

    banner("EXECUTION COMPLETE -- SERVER IS LIVE AND READY" if health_ok
           else "TUNNEL UP BUT LOCAL HEALTH CHECK FAILED -- see log above")
    log(f"Tunnel      : {mode_label}")
    log(f"Public URL  : {public_url}")
    log(f"Embeddings  : {list(LOADED.keys()) if ENABLE_EMBEDDINGS else 'DISABLED'}")
    chat_desc = "DISABLED"
    if ENABLE_CHAT:
        chat_desc = f"{CHAT_MODEL}  (Ollama, context {CHAT_CONTEXT}, tools: {tools})"
    log(f"Chat model  : {chat_desc}")
    log(f"API key     : {'REQUIRED (header X-API-Key)' if API_KEY_VALUE else 'not set (endpoints are open)'}")
    log("-" * 64)
    log(f"GET  {public_url}/health          fast check, no inference")
    if ENABLE_EMBEDDINGS:
        log(f"GET  {public_url}/embed/status    runs a real test embed")
        log(f"GET  {public_url}/models")
        log(f"POST {public_url}/embed   " + '{"model": "bge-large-en-v1.5", "texts": ["hello world"]}')
        log(f"Embeddings (web UI)            : EMBEDDING_HOST_URL={public_url}")
    if ENABLE_CHAT:
        log(f"GET  {public_url}/chat/status     runs a real test generation")
        log(f"POST {public_url}/chat    " + '{"messages": [{"role": "user", "content": "hi"}]}')
        log(f"OpenAI-compatible (Round-2 agent): LLM_PROVIDER=openai_compatible  "
            f"LLM_BASE_URL={public_url}/v1  LLM_MODEL={SERVE_MODEL}  "
            f"LLM_API_KEY={'<your API_KEY>' if API_KEY_VALUE else '<any value>'}")
    log("=" * 64)

    start = time.time()
    try:
        while time.time() - start < MAX_RUNTIME_HOURS * 3600:
            time.sleep(30)
            if cf_proc is not None and cf_proc.poll() is not None:
                log("cloudflare tunnel died, stopping")
                break
    finally:
        for p in (cf_proc, ollama_proc):
            if p is not None:
                p.terminate()
        banner(f"SESSION STOPPED after {(time.time() - start) / 60:.1f} min -- API no longer reachable")


if __name__ == "__main__":
    run_seed() if MODE == "seed" else run_serve()
