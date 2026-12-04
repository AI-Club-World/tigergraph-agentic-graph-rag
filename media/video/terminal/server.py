#!/usr/bin/env python3
"""Local server behind the demo video's terminal page (not part of the application).

It serves term.html and, on GET /run/<id>, runs one command from a FIXED allowlist (below; nothing a client sends is
executed) and streams its real output line by line (server-sent events). The commands are the real ones a user
would type from the repository root. Every output line passes through a pattern-based redaction before it leaves this
process (URLs other than localhost and github.com, cloud host names, API-key-shaped strings), and the recording is
checked for leaks afterwards. Binds to 127.0.0.1 only.

Usage: python3 media/video/terminal/server.py [port]   (default 8765)
"""
import json
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
T = "media/video/terminal"

# The strict replay is shown on a PUBLIC question (record, then replay); the shipped hidden-set cache is not touched here.
# id -> the exact command line (shown on screen and run with bash -c from the repository root)
COMMANDS = {
    "counts": f"python3 {T}/graph_counts.py",
    "run": f"FRESH=1 ./run.sh {T}/demo_questions_public.jsonl /tmp/demo_answers_public.jsonl",
    "summary": f"python3 {T}/summarize.py /tmp/demo_answers_public.jsonl",
    "record": ("cd backend && R2_LLM_CACHE=record R2_LLM_CACHE_FILE=/tmp/demo_cache_public.jsonl "
               "python3 -m ogr.cli r2-run --questions ../docs/round-2/data/questions_public.jsonl "
               "--out /tmp/demo_record.jsonl --qids r2-pub-014 --query-log /tmp/demo_record_tg.jsonl"),
    "replay": ("cd backend && R2_LLM_CACHE=replay R2_LLM_CACHE_STRICT=1 R2_LLM_CACHE_FILE=/tmp/demo_cache_public.jsonl "
               "python3 -m ogr.cli r2-run --questions ../docs/round-2/data/questions_public.jsonl "
               "--out /tmp/demo_replay.jsonl --qids r2-pub-014 --query-log /tmp/demo_replay_tg.jsonl"),
    "replaycheck": f"python3 {T}/replay_check.py r2-pub-014 /tmp/demo_record.jsonl /tmp/demo_replay.jsonl /tmp/demo_replay_tg.jsonl",
    "validate": ("python3 scripts/validate_submission.py --public-only --public-answers submission/round-2/answers_public.jsonl "
                 "--metrics submission/round-2/metrics.json --query-log submission/round-2/tg_query_log.jsonl "
                 "--graph-counts submission/round-2/graph_counts.json"),
}

# Redaction is pattern-based: this server never reads credentials or settings. Any URL other than localhost or
# github.com, any cloud host name and anything shaped like an API key is replaced by <masked>.
URL = re.compile(r"https?://[^\s'\"<>)\]]+")
OK_HOSTS = {"127.0.0.1", "localhost", "github.com"}
HOSTNAME = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:tgcloud\.io|tigergraph\.com|nvidia\.com|googleapis\.com|ngrok[\w.-]*|trycloudflare\.com|loca\.lt)\b", re.I)
KEYLIKE = re.compile(r"\b(?:nvapi-|AIza|sk-|tgk_)[A-Za-z0-9_-]{8,}")


def redact(line: str) -> str:
    line = URL.sub(lambda m: m.group(0) if urlparse(m.group(0)).hostname in OK_HOSTS else "https://<masked>", line)
    return KEYLIKE.sub("<masked>", HOSTNAME.sub("<masked>", line))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def do_GET(self):
        if self.path.startswith("/term"):
            body = (HERE / "term.html").read_bytes()
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/command/"):
            cmd = COMMANDS.get(self.path.rsplit("/", 1)[1])
            self.send_response(200 if cmd else 404)
            self.send_header("content-type", "text/plain")
            self.end_headers()
            self.wfile.write(redact(cmd or "").encode())
            return
        if self.path.startswith("/run/"):
            cmd = COMMANDS.get(self.path.rsplit("/", 1)[1])
            if cmd is None:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("cache-control", "no-cache")
            self.end_headers()
            env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONPATH": f"{ROOT}/backend/src" + (":" + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else "")}
            proc = subprocess.Popen(["bash", "-c", cmd], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in proc.stdout:
                if "Warning" in line or line.lstrip().startswith("warnings.warn"):
                    continue  # library deprecation noise, not output of the commands shown
                self.wfile.write(("data: " + json.dumps(redact(line.rstrip("\n"))) + "\n\n").encode())
                self.wfile.flush()
            code = proc.wait()
            self.wfile.write(f"event: done\ndata: {code}\n\n".encode())
            self.wfile.flush()
            return
        self.send_response(404)
        self.end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
