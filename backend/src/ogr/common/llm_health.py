"""Connectivity health of the configured LLM providers (the primary and each `LLM_FALLBACKS` profile).

A probe is cheap: `GET {base}/models`, or, when that is not supported (404/405/501), one 1-token chat
completion. It runs at startup (API server start, and once at the start of `r2-run`) and, in the API
server only, every `LLM_HEALTH_INTERVAL_S` seconds (default 1800) on a daemon thread. Each profile's
state is `healthy`, `last_checked` and a short `reason`; a reason never contains a URL, a key or a
response body, only an HTTP status or an exception class.

The fallback chain (`llm_fallback.py`) tries healthy providers first, in configured order, and tries the
unhealthy ones only after every healthy one has failed, so a stale result can never block a call. A
provider that fails at call time is marked unhealthy at once; a later probe (or a served call) marks it
healthy again. With every provider unhealthy the order is exactly the configured one, as before.

Probes are not trace steps and never count towards answer tokens or metrics.

    LLM_HEALTH_CHECK=0          disables probing and the health-aware routing
    LLM_HEALTH_INTERVAL_S=1800  seconds between scheduled probes (API server)
    LLM_HEALTH_TIMEOUT_S=5      timeout of one probe

With `R2_LLM_CACHE=replay` nothing is probed and nothing changes: a replay makes no network call.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

__all__ = ["ProviderHealth", "enabled", "probe_targets", "probe_provider", "run_checks", "snapshot",
           "summary_line", "source_line", "safe_reason", "status_of", "is_healthy", "mark", "start_periodic",
           "stop_periodic", "reset", "DEFAULT_INTERVAL_S", "DEFAULT_TIMEOUT_S"]

DEFAULT_INTERVAL_S = 1800.0
DEFAULT_TIMEOUT_S = 5.0
_GOOGLE_PROVIDERS = frozenset({"google", "gemini", "google_genai"})
_NATIVE_PROVIDERS = frozenset({"anthropic", "claude"}) | _GOOGLE_PROVIDERS
GOOGLE_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"


@dataclass
class ProviderHealth:
    name: str
    model: str
    healthy: bool | None = None       # None: not checked yet
    last_checked: str | None = None   # ISO time of the last probe or call-time observation
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "model": self.model, "healthy": self.healthy,
                "last_checked": self.last_checked, "reason": self.reason}


_lock = threading.Lock()
_state: dict[str, ProviderHealth] = {}
_thread: threading.Thread | None = None
_stop = threading.Event()


def _env(name: str, default: str) -> str:
    return (os.environ.get(name) or default).strip()


def enabled() -> bool:
    """Health checks and health-aware routing are on unless LLM_HEALTH_CHECK=0 or this is a replay run."""
    if _env("LLM_HEALTH_CHECK", "1").lower() in ("0", "false", "no", "off"):
        return False
    return _env("R2_LLM_CACHE", "").lower() != "replay"


def _interval() -> float:
    try:
        return max(1.0, float(_env("LLM_HEALTH_INTERVAL_S", str(DEFAULT_INTERVAL_S))))
    except ValueError:
        return DEFAULT_INTERVAL_S


def _timeout() -> float:
    try:
        return max(0.5, float(_env("LLM_HEALTH_TIMEOUT_S", str(DEFAULT_TIMEOUT_S))))
    except ValueError:
        return DEFAULT_TIMEOUT_S


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def reset() -> None:
    """Forget every state and stop the periodic thread (tests)."""
    stop_periodic()
    with _lock:
        _state.clear()


# --- state, as the chain reads and writes it -----------------------------------------------------

def is_healthy(name: str) -> bool:
    """False only when a probe or a call marked this provider unhealthy and health checks are enabled."""
    if not enabled():
        return True
    with _lock:
        item = _state.get(name)
    return item is None or item.healthy is not False


def mark(name: str, healthy: bool, reason: str | None = None, model: str = "") -> None:
    if not enabled():
        return
    with _lock:
        item = _state.setdefault(name, ProviderHealth(name, model))
        if model:
            item.model = model
        item.healthy, item.last_checked, item.reason = healthy, _now(), (None if healthy else reason)


def status_of(error: BaseException | None) -> int | None:
    """The HTTP status an error carries (directly, via `.response`, `.code`, or a wrapped cause), or None."""
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        response = getattr(error, "response", None)
        status = getattr(error, "status_code", None) or getattr(response, "status_code", None)
        if status is None and isinstance(getattr(error, "code", None), int):
            status = error.code
        if isinstance(status, int):
            return status
        error = error.__cause__ or error.__context__
    return None


def safe_reason(error: BaseException) -> str:
    """A reason built from an HTTP status or the exception class only: no URL, key or body."""
    status = status_of(error)
    if status is not None:
        return f"HTTP {status}"
    if isinstance(error, TimeoutError) or "timed out" in str(error).lower():
        return "timed out"
    return f"unreachable ({type(error).__name__})"


def call_failed(name: str, error: BaseException, model: str = "") -> None:
    mark(name, False, safe_reason(error), model)


# --- probing -------------------------------------------------------------------------------------

def probe_targets(config: Any) -> list[tuple[str, Any]]:
    """(name, profile RunConfig) of the primary and every usable fallback profile (the same ones the chain
    uses: a profile without its own base URL and model is skipped)."""
    from ogr.common import llm_providers
    from ogr.common.llm import fallback_profile_config, missing_profile_settings
    from ogr.common.llm_fallback import PRIMARY_NAME

    resolved = llm_providers.resolve()
    if resolved.source == "file":  # config/llm_providers.yaml: every usable provider, in order
        return [(spec.name, llm_providers.profile_config(config, spec)) for spec in resolved.specs]
    targets: list[tuple[str, Any]] = [(PRIMARY_NAME, config)]
    for name in config.llm_fallbacks:
        if missing_profile_settings(name):
            continue
        profile, _tools = fallback_profile_config(config, name)
        targets.append((name.strip().lower(), profile))
    return targets


def _request(method: str, url: str, key: str | None, timeout: float, body: dict | None = None,
             headers: dict[str, str] | None = None) -> int:
    headers = {"User-Agent": "ogr/0.1", "Accept": "application/json", **(headers or {})}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(1)
            return int(response.status)
    except urllib.error.HTTPError as e:
        return int(e.code)


def probe_provider(profile: Any, timeout: float | None = None) -> tuple[bool, str | None]:
    """One probe of one profile: (healthy, reason). Never raises."""
    timeout = timeout or _timeout()
    kind = (profile.llm_provider or "").strip().lower()
    if kind in _GOOGLE_PROVIDERS:  # the native Gemini client: its public model-list endpoint, with the key
        try:
            key_header = {"x-goog-api-key": profile.llm_api_key or ""}
            status = _request("GET", GOOGLE_MODELS_URL, None, timeout, headers=key_header)
        except Exception as e:  # noqa: BLE001 - any failure to answer means unhealthy, with a safe reason
            return False, safe_reason(e)
        return (True, None) if 200 <= status < 300 else (False, f"HTTP {status}")
    if kind in _NATIVE_PROVIDERS:
        return True, None  # anthropic's native SDK: no generic endpoint to probe, assumed reachable
    base = (profile.llm_base_url or "").rstrip("/")
    if not base:
        return True, None
    key = profile.llm_api_key
    try:
        status = _request("GET", f"{base}/models", key, timeout)
        if status in (404, 405, 501):  # no model list: ask for one token instead
            status = _request("POST", f"{base}/chat/completions", key, timeout, {
                "model": profile.llm_model, "max_tokens": 1,
                "messages": [{"role": "user", "content": "ping"}]})
    except Exception as e:  # noqa: BLE001 - any failure to answer means unhealthy, with a safe reason
        return False, safe_reason(e)
    if 200 <= status < 300:
        return True, None
    return False, f"HTTP {status}"


Prober = Callable[[Any, float], tuple[bool, str | None]]


def run_checks(config: Any, prober: Prober | None = None) -> list[ProviderHealth]:
    """Probe every profile (in parallel, one short timeout) and store the results. A no-op when disabled."""
    if not enabled():
        return []
    prober = prober or probe_provider
    targets = probe_targets(config)
    timeout = _timeout()
    with ThreadPoolExecutor(max_workers=max(1, len(targets))) as pool:
        results = list(pool.map(lambda t: prober(t[1], timeout), targets))
    for (name, profile), (ok, reason) in zip(targets, results, strict=True):
        mark(name, ok, reason, profile.llm_model)
    return snapshot_items(config)


def snapshot_items(config: Any) -> list[ProviderHealth]:
    out: list[ProviderHealth] = []
    for name, profile in probe_targets(config):
        with _lock:
            item = _state.get(name)
        out.append(ProviderHealth(name, profile.llm_model, item.healthy if item else None,
                                  item.last_checked if item else None, item.reason if item else None))
    return out


def snapshot(config: Any) -> list[dict[str, Any]]:
    """[{name, model, healthy, last_checked, reason}] for /r2/status: no URLs, keys or bodies. `healthy` is
    null until the first check (or always, with checks disabled, where reason says so)."""
    items = snapshot_items(config)
    if not enabled():
        return [{**i.as_dict(), "healthy": None, "reason": "health checks are off"} for i in items]
    return [{**i.as_dict(), "reason": i.reason or ("not checked yet" if i.healthy is None else None)}
            for i in items]


def source_line() -> str:
    """Which provider source won (config file or environment profiles) and what was skipped, and why."""
    from ogr.common import llm_providers

    return llm_providers.describe(llm_providers.resolve())


def summary_line(items: list[ProviderHealth]) -> str:
    parts = [f"{i.name} {'ok' if i.healthy else 'DOWN (' + (i.reason or 'no answer') + ')'}"
             if i.healthy is not None else f"{i.name} unchecked" for i in items]
    return "LLM providers: " + ", ".join(parts)


# --- scheduling (API server) ---------------------------------------------------------------------

def start_periodic(config: Any, interval_s: float | None = None, prober: Prober | None = None) -> bool:
    """Probe now and then every `interval_s` seconds on a daemon thread. Idempotent; False when disabled
    or already running."""
    global _thread
    if not enabled():
        return False
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
        _stop.clear()
        wait = interval_s if interval_s is not None else _interval()

        def loop() -> None:
            while not _stop.is_set():
                try:
                    run_checks(config, prober)
                except Exception as e:  # noqa: BLE001 - a health probe must never take the server down
                    logger.warning("LLM health check failed: %s", type(e).__name__)
                if _stop.wait(wait):
                    break

        _thread = threading.Thread(target=loop, name="llm-health", daemon=True)
        _thread.start()
    return True


def stop_periodic() -> None:
    global _thread
    _stop.set()
    thread, _thread = _thread, None
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=2)
