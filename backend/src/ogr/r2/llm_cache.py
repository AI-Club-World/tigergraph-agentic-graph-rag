"""LLM record/replay cache (R2_LLM_CACHE = off | record | replay), for reproducing a run exactly.

`record` calls the model live and appends each response to an append-only JSONL file
(R2_LLM_CACHE_FILE, default out/r2/llm_cache.jsonl). `replay` serves recorded responses and, on a miss,
calls live and marks the step `cache: miss`; with R2_LLM_CACHE_STRICT=1 a miss raises `LLMCacheMiss`
instead. `off` (the default) touches nothing and writes no file.

Key: sha256 over the canonical JSON (sorted keys) of the messages, the bound tool specs, the model name
and the generation parameters. Tool results inside the messages are already in canonical row order
(tools.canonical_rows), otherwise keys would not match across runs. A hit returns the RECORDED
response and the RECORDED token usage; the trace step says `cache: hit` and its note says replayed.
Replay therefore reproduces recorded model outputs; it is not a fresh model run.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage

MODES = ("off", "record", "replay")
DEFAULT_FILE = "out/r2/llm_cache.jsonl"


class LLMCacheMiss(RuntimeError):
    """Strict replay found no recorded response for this call."""


def mode() -> str:
    value = (os.environ.get("R2_LLM_CACHE") or "off").strip().lower()
    return value if value in MODES else "off"


def strict() -> bool:
    return (os.environ.get("R2_LLM_CACHE_STRICT") or "").strip().lower() in ("1", "true", "yes", "on")


def cache_path() -> Path:
    return Path(os.environ.get("R2_LLM_CACHE_FILE") or DEFAULT_FILE)


def _message(m: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"type": getattr(m, "type", type(m).__name__), "content": getattr(m, "content", m)}
    for attr in ("tool_calls", "tool_call_id", "name"):
        value = getattr(m, attr, None)
        if value:
            out[attr] = value
    return out


def make_key(messages: Any, bound_kwargs: dict[str, Any] | None, model_name: str,
             params: dict[str, Any]) -> str:
    items = messages if isinstance(messages, list) else [messages]
    payload = {"messages": [_message(m) for m in items], "bound": bound_kwargs or {},
               "model": model_name, "params": params}
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def generation_params(config: Any) -> dict[str, Any]:
    return {"temperature": config.llm_temperature, "max_tokens": config.llm_max_tokens,
            "seed": config.seed, "thinking": config.llm_thinking}


class LLMCache:
    def __init__(self, path: Path, cache_mode: str, is_strict: bool) -> None:
        self.path, self.mode, self.strict = path, cache_mode, is_strict
        self._lock = threading.Lock()
        self._entries: dict[str, dict[str, Any]] | None = None

    def _load(self) -> dict[str, dict[str, Any]]:
        if self._entries is None:
            self._entries = {}
            if self.path.exists():
                for line in self.path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        row = json.loads(line)
                        self._entries.setdefault(row["key"], row)
        return self._entries

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            return self._load().get(key)

    def put(self, key: str, response: Any, input_tokens: int, output_tokens: int,
            served_by: dict[str, Any] | None) -> None:
        row = {"key": key, "content": getattr(response, "content", ""),
               "tool_calls": list(getattr(response, "tool_calls", None) or []),
               "usage": {"input": int(input_tokens), "output": int(output_tokens)},
               "served_by": served_by or {}}
        with self._lock:
            entries = self._load()
            if key in entries:
                return
            entries[key] = row
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


_CACHES: dict[tuple[str, str, bool], LLMCache] = {}
_CACHES_LOCK = threading.Lock()


def get_cache() -> LLMCache | None:
    """The cache for the current environment, or None when R2_LLM_CACHE is off."""
    current = mode()
    if current == "off":
        return None
    key = (str(cache_path()), current, strict())
    with _CACHES_LOCK:
        if key not in _CACHES:
            _CACHES[key] = LLMCache(cache_path(), current, strict())
        return _CACHES[key]


def rebuild_response(row: dict[str, Any]) -> AIMessage:
    message = AIMessage(content=row.get("content", ""), tool_calls=row.get("tool_calls") or [])
    usage = row.get("usage") or {}
    message.usage_metadata = {"input_tokens": usage.get("input", 0), "output_tokens": usage.get("output", 0),
                              "total_tokens": usage.get("input", 0) + usage.get("output", 0)}
    if row.get("served_by"):
        message.response_metadata["served_by"] = row["served_by"]
    return message
