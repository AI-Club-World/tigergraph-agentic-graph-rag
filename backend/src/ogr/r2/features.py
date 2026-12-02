"""Environment-flag helpers and the live mechanism switches of the Round-2 agent.

`flag(name)` is true only when the variable is set to a true value (off by default); `flag_default_on(name)`
is true unless the variable is set to a false value (on by default, the default lives here in code and does
not depend on .env). Both read through `setting(name)`, which first checks the per-request overrides set by
`mechanisms(...)` and then the environment. A request can therefore change a switch without touching
os.environ, and two threads with different overrides never see each other's.

`pinned_settings()` freezes the effective values for one question, so no question sees a mix.
Nothing here parses question text.
"""

from __future__ import annotations

import contextvars
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

__all__ = ["flag", "flag_default_on", "setting", "mechanisms", "pinned_settings", "effective_mechanisms",
           "parse_mechanisms", "MECHANISM_DEFAULTS", "MECHANISM_VARS", "MechanismError"]

# The live switches: a closed allowlist. Each name maps to the environment variables it controls.
MECHANISM_DEFAULTS: dict[str, bool] = {"probe_hygiene": True, "graph_off": False, "vector_search": False}
MECHANISM_VARS: dict[str, dict[bool, dict[str, str]]] = {
    "probe_hygiene": {True: {"R2_EMPTY_PROBE": "1", "R2_LOOP_HYGIENE": "1"},
                      False: {"R2_EMPTY_PROBE": "0", "R2_LOOP_HYGIENE": "0"}},
    "graph_off": {True: {"R2_TOOLSET": "text_only"}, False: {"R2_TOOLSET": ""}},
    "vector_search": {True: {"R2_SEMANTIC_SEARCH": "tool"}, False: {"R2_SEMANTIC_SEARCH": ""}},
}
_SETTING_NAMES = sorted({v for by_state in MECHANISM_VARS.values() for env in by_state.values() for v in env}
                        | {"R2_COMPRESS"})  # the token-compression flag (ogr.r2.compress) is pinned too

_OVERRIDES: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "r2_overrides", default=None)
# The switches a caller asked for (not the environment): set only by mechanisms() with a non-empty request.
_REQUESTED: contextvars.ContextVar[dict[str, bool] | None] = contextvars.ContextVar(
    "r2_requested", default=None)


class MechanismError(ValueError):
    """A switch request that is unknown, malformed, or refused (e.g. a non-default switch on a replay run)."""


def setting(name: str) -> str:
    """A Round-2 setting for this context: a per-request override, else the environment, else ""."""
    overrides = _OVERRIDES.get()
    if overrides is not None and name in overrides:
        return overrides[name]
    return os.environ.get(name) or ""


def flag(name: str) -> bool:
    return setting(name).strip().lower() in ("1", "true", "yes", "on")


def flag_default_on(name: str) -> bool:
    """A flag that is ON unless the variable is set to a false value (0, false, no, off)."""
    return setting(name).strip().lower() not in ("0", "false", "no", "off")


def requested_mechanisms() -> dict[str, bool] | None:
    """The switches a caller explicitly asked for in this context, or None when the environment decides."""
    requested = _REQUESTED.get()
    return dict(requested) if requested is not None else None


def effective_mechanisms() -> dict[str, bool]:
    """The switches as the agent will read them right now (probe_hygiene needs both of its variables on)."""
    return {
        "probe_hygiene": flag_default_on("R2_EMPTY_PROBE") and flag_default_on("R2_LOOP_HYGIENE"),
        "graph_off": setting("R2_TOOLSET").strip().lower() == "text_only",
        "vector_search": setting("R2_SEMANTIC_SEARCH").strip().lower() == "tool",
    }


def _check(switches: Mapping[str, Any]) -> dict[str, bool]:
    unknown = sorted(set(switches) - set(MECHANISM_DEFAULTS))
    if unknown:
        raise MechanismError(f"unknown mechanism switch(es): {', '.join(unknown)}; "
                             f"allowed: {', '.join(MECHANISM_DEFAULTS)}")
    bad = sorted(k for k, v in switches.items() if not isinstance(v, bool))
    if bad:
        raise MechanismError(f"mechanism switch values must be true or false: {', '.join(bad)}")
    return dict(switches)


@contextmanager
def mechanisms(switches: Mapping[str, bool] | None = None) -> Iterator[dict[str, bool]]:
    """Apply per-request switches for the block (this context only).

    Only the switches named in `switches` are overridden; with none given the environment decides, as before.
    Yields the effective switches. Refuses a non-default setting when R2_LLM_CACHE=replay, because a replay
    run can only reproduce the recorded configuration.
    """
    chosen = _check(switches or {})
    overrides = dict(_OVERRIDES.get() or {})
    for name, on in chosen.items():
        overrides.update(MECHANISM_VARS[name][on])
    token = _OVERRIDES.set(overrides)
    requested_token = _REQUESTED.set(chosen if chosen else _REQUESTED.get())
    try:
        effective = effective_mechanisms()
        non_default = effective != MECHANISM_DEFAULTS
        if non_default and setting("R2_LLM_CACHE").strip().lower() == "replay":
            raise MechanismError("non-default mechanism switches cannot run with R2_LLM_CACHE=replay: "
                                 "a replay reproduces the recorded configuration only")
        yield effective
    finally:
        _REQUESTED.reset(requested_token)
        _OVERRIDES.reset(token)


@contextmanager
def pinned_settings() -> Iterator[dict[str, str]]:
    """Freeze every Round-2 setting at its current value for the block, so a question never sees a change."""
    frozen = {name: setting(name) for name in _SETTING_NAMES}
    token = _OVERRIDES.set({**(_OVERRIDES.get() or {}), **frozen})
    try:
        yield frozen
    finally:
        _OVERRIDES.reset(token)


def parse_mechanisms(text: str) -> dict[str, bool]:
    """'probe_hygiene=on,graph_off=off' -> {'probe_hygiene': True, 'graph_off': False}. Empty text -> {}."""
    out: dict[str, bool] = {}
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        name, sep, value = part.partition("=")
        value = value.strip().lower()
        if not sep or value not in ("on", "off", "true", "false", "1", "0"):
            raise MechanismError(f"expected NAME=on|off, got {part!r}")
        out[name.strip()] = value in ("on", "true", "1")
    return _check(out)
