"""The Round-2 LLM provider list: `config/llm_providers.yaml` (one committed file, no secrets).

    order:       the call-preference sequence, one list
    replay_provider:  the provider a replay (R2_LLM_CACHE=replay) pins to, unless LLM_PROVIDER_ORDER is set
    providers:   NAME -> fixed non-secret settings
        enabled, provider, base_url | base_url_env, model, api_key_env, supports_tool_calling,
        reports_token_usage, max_tokens, temperature, thinking

`api_key_env` is the NAME of the environment variable holding the key; keys live in the environment only.
A provider whose URL changes (a Kaggle quick tunnel) uses `base_url_env` instead of a literal `base_url`.
A provider that is disabled, or whose key or URL variable is not set, is skipped with a clear message.
`LLM_PROVIDER_ORDER=a,b` overrides `order` without editing the file; `LLM_PROVIDERS_FILE` points at another
file (empty or `off`: ignore the file).

When the file is absent or none of its providers is usable, the legacy environment profiles
(`LLM_*` and `LLM_FALLBACKS`, common/llm_fallback.py) are used exactly as before, and the startup summary
says which source won. Health checks (llm_health.py) and routing apply to every provider in `order`; the
fallback chain tries the healthy ones first, in this order.

The record/replay cache key (r2/llm_cache.py) is built from the RunConfig the agent gets, so
`effective_config` copies the first usable provider's model and generation settings into it: the default
file reproduces the key of the recorded NVIDIA run.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

__all__ = ["ProviderSpec", "Resolved", "config_path", "resolve", "effective_config", "profile_config",
           "describe", "DEFAULT_PATH"]

DEFAULT_PATH = Path(__file__).resolve().parents[4] / "config" / "llm_providers.yaml"
NATIVE_PROVIDERS = frozenset({"google", "gemini", "google_genai", "anthropic", "claude"})


@dataclass
class ProviderSpec:
    name: str
    provider: str
    base_url: str
    model: str
    api_key: str | None = field(default=None, repr=False)   # never printed or logged
    supports_tool_calling: bool = True
    reports_token_usage: bool = True
    max_tokens: int | None = None
    temperature: float | None = None
    thinking: str | None = None


@dataclass
class Resolved:
    source: str                          # "file" | "env"
    specs: list[ProviderSpec]            # usable providers in call order (file source only)
    skipped: list[tuple[str, str]]       # (name, reason): never a URL or key
    path: str | None = None


def config_path() -> Path | None:
    value = os.environ.get("LLM_PROVIDERS_FILE")
    if value is not None and value.strip().lower() in ("", "off", "none", "0"):
        return None
    return Path(value) if value else DEFAULT_PATH


def _load(path: Path) -> dict[str, Any] | None:
    try:
        import yaml

        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except Exception as e:  # noqa: BLE001 - a broken file must not stop a run: the env profiles take over
        logger.warning("LLM provider file %s is not usable (%s): using the LLM_* environment profiles",
                       path.name, type(e).__name__)
        return None
    return data if isinstance(data, dict) else None


def _str(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _build(name: str, raw: dict[str, Any], env: Any) -> tuple[ProviderSpec | None, str | None]:
    if not raw.get("enabled", True):
        return None, "disabled"
    base_url = _str(raw.get("base_url"))
    if not base_url and raw.get("base_url_env"):
        base_url = _str(env.get(_str(raw["base_url_env"])))
        if not base_url:
            return None, f"{_str(raw['base_url_env'])} is not set"
    native = (_str(raw.get("provider")) or "openai_compatible").lower() in NATIVE_PROVIDERS
    if not base_url and not native:  # a native SDK client (google, anthropic) carries its own endpoint
        return None, "no base_url or base_url_env"
    model = _str(raw.get("model"))
    if not model:
        return None, "no model"
    key = None
    key_env = _str(raw.get("api_key_env"))
    if key_env:
        key = _str(env.get(key_env)) or None
        if key is None:
            return None, f"{key_env} is not set"
    spec = ProviderSpec(
        name=name, provider=_str(raw.get("provider")) or "openai_compatible", base_url=base_url, model=model,
        api_key=key, supports_tool_calling=bool(raw.get("supports_tool_calling", True)),
        reports_token_usage=bool(raw.get("reports_token_usage", True)),
        max_tokens=int(raw["max_tokens"]) if raw.get("max_tokens") is not None else None,
        temperature=float(raw["temperature"]) if raw.get("temperature") is not None else None,
        # absent: inherit the run's setting; present (even empty): exactly that, as the cache key hashes it
        thinking=_str(raw.get("thinking")).lower() if raw.get("thinking") is not None else None)
    return spec, None


def _replaying() -> bool:
    return (os.environ.get("R2_LLM_CACHE") or "").strip().lower() == "replay"


def _order(data: dict[str, Any], providers: dict[str, Any], skipped: list[tuple[str, str]]) -> list[str]:
    override = os.environ.get("LLM_PROVIDER_ORDER")
    if override:
        names = [n.strip().lower() for n in override.split(",") if n.strip()]
    elif _replaying() and _str(data.get("replay_provider")):
        # A replay reproduces a recorded run, whose cache keys carry that provider's model and settings:
        # pin to it unless the caller chose an order explicitly.
        names = [_str(data["replay_provider"]).lower()]
    else:
        names = [_str(n).lower() for n in (data.get("order") or [])]
    ordered: list[str] = []
    for n in names:
        if n not in providers:
            skipped.append((n, "not defined in providers"))
        elif n not in ordered:
            ordered.append(n)
    return ordered


def resolve(env: Any = None) -> Resolved:
    """Which provider source wins right now, and the usable providers of the file in call order."""
    env = os.environ if env is None else env
    path = config_path()
    data = _load(path) if path is not None else None
    if not data or not isinstance(data.get("providers"), dict):
        return Resolved("env", [], [], str(path) if path else None)
    providers = {str(k).strip().lower(): v for k, v in data["providers"].items() if isinstance(v, dict)}
    skipped: list[tuple[str, str]] = []
    specs: list[ProviderSpec] = []
    for name in _order(data, providers, skipped):
        spec, why = _build(name, providers[name], env)
        if spec is None:
            skipped.append((name, why or "unusable"))
        else:
            specs.append(spec)
    if not specs:
        return Resolved("env", [], skipped, str(path))
    return Resolved("file", specs, skipped, str(path))


def profile_config(config: Any, spec: ProviderSpec, min_max_tokens: int = 0) -> Any:
    """The RunConfig of one provider: the run's config with this provider's own fixed settings."""
    update: dict[str, Any] = {"llm_provider": spec.provider, "llm_base_url": spec.base_url,
                              "llm_api_key": spec.api_key, "llm_model": spec.model, "llm_fallbacks": []}
    if spec.max_tokens is not None:
        update["llm_max_tokens"] = max(spec.max_tokens, min_max_tokens)
    elif min_max_tokens and config.llm_max_tokens < min_max_tokens:
        update["llm_max_tokens"] = min_max_tokens
    if spec.temperature is not None:
        update["llm_temperature"] = spec.temperature
    if spec.thinking is not None:
        update["llm_thinking"] = spec.thinking
    return config.model_copy(update=update)


def effective_config(config: Any) -> Any:
    """`config` with the first usable file provider's settings (model, URL, generation parameters) when the
    file wins, else `config` itself. The agent passes this to the model and to the LLM cache key."""
    resolved = resolve()
    if resolved.source != "file":
        return config
    return profile_config(config, resolved.specs[0])


def describe(resolved: Resolved) -> str:
    """One startup line: the winning source and what was skipped (names and reasons only)."""
    if resolved.source == "file":
        where = Path(resolved.path).name if resolved.path else "file"
        text = f"provider source: {where} (order: {', '.join(s.name for s in resolved.specs)})"
    else:
        text = "provider source: LLM_* environment profiles (no usable provider file)"
    if resolved.skipped:
        text += "; skipped: " + ", ".join(f"{n} ({why})" for n, why in resolved.skipped)
    return text
