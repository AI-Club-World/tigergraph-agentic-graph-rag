"""Ordered LLM provider fallback chain.

The primary provider is the generic `LLM_*` configuration. `LLM_FALLBACKS=a,b` names fallback
profiles; profile NAME reads `LLM_<NAME>_BASE_URL`, `_API_KEY`, `_MODEL` and optionally `_PROVIDER`,
`_MAX_TOKENS`, `_REQUESTS_PER_MINUTE`, `_THINKING`, `_SUPPORTS_TOOL_CALLING`; anything unset is
inherited from the primary. Empty `LLM_FALLBACKS` means no chain at all (`get_chat_model` then
returns the plain model, exactly as before).

Failover is decided per call, after the existing retries (`invoke_and_count` owns them):
connection errors, timeouts, HTTP 5xx (incl. 502/524 from tunnels) and 429 fail over; other 4xx
do not. It is sticky: after a failover the fallback keeps serving until `LLM_FALLBACK_COOLDOWN_S`
(default 300) has passed, and only then is the primary probed again, and only at the start of a
question (`begin_question`), so a question is not moved back mid-loop. Every response is tagged
with `response_metadata["served_by"] = {"provider": <profile>, "model": <model id>}`; the Round-2
agent copies it into the trace step.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ogr.common import llm_health

logger = logging.getLogger(__name__)

PRIMARY_NAME = "primary"
_CONNECTION_NAMES = {
    "APIConnectionError", "APITimeoutError", "ConnectError", "ConnectTimeout", "ReadTimeout",
    "ReadError", "RemoteProtocolError", "ConnectionError", "TimeoutError", "Timeout",
    "ServiceUnavailable", "DeadlineExceeded", "InternalServerError", "ServerError", "OverloadedError",
    "TransportError",
}


PROVIDER_REJECTIONS = frozenset({400, 401, 403, 404, 422})


def _status(error: BaseException) -> int | None:
    return llm_health.status_of(error)


def _class_names(error: BaseException) -> set[str]:
    """Names of the exception's class and all its base classes (provider wrappers subclass the SDK's)."""
    return {c.__name__ for c in type(error).__mro__}


def should_fail_over(error: BaseException) -> bool:
    """True for errors that say the provider (not the request) is the problem."""
    names = _class_names(error)
    if "LLMRateLimitError" in names or any("RateLimit" in n for n in names):
        return True
    status = _status(error)
    if status is not None:
        # 429 and 5xx: the provider is busy or down. 400/404/422: this provider rejected the request (a
        # schema or format it does not accept, a model it does not serve); 401/403: its credentials. Another
        # provider may accept it, so each is tried once in turn (never a loop); if all reject, the last error
        # is raised. Other statuses (409, 413, ...) are the request's own problem.
        return status == 429 or status >= 500 or status in PROVIDER_REJECTIONS
    if isinstance(error, ConnectionError | TimeoutError):
        return True
    return bool(names & _CONNECTION_NAMES)


@dataclass
class ProviderEntry:
    name: str
    model: Any            # the plain chat model
    model_id: str
    tools: bool = True    # False: skipped when the call binds tools


class FallbackChain:
    """Shared, thread-safe provider state for one run."""

    def __init__(self, entries: list[ProviderEntry], cooldown_s: float = 300.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if not entries:
            raise ValueError("a fallback chain needs at least one provider")
        self.entries = entries
        self.cooldown_s = cooldown_s
        self._clock = clock
        self._lock = threading.Lock()
        self.active = 0
        self._failed_over_at: float | None = None
        self.events: list[dict[str, Any]] = []

    # --- state ------------------------------------------------------------
    def begin_question(self) -> None:
        """Re-probe the primary once the cooldown has passed; never called mid-question."""
        with self._lock:
            if (self.active > 0 and self._failed_over_at is not None
                    and self._clock() - self._failed_over_at >= self.cooldown_s):
                logger.info("LLM fallback cooldown over: probing %s again", self.entries[0].name)
                self.active = 0
                self._failed_over_at = None

    def _order(self) -> list[int]:
        """Configured order starting at the active provider, healthy providers first (llm_health). The
        unhealthy ones stay at the end as a last resort, so a stale health result never blocks a call; with
        none healthy the order is the plain one."""
        with self._lock:
            start = self.active
        order = [start, *[i for i in range(len(self.entries)) if i != start]]
        healthy = [i for i in order if llm_health.is_healthy(self.entries[i].name)]
        return [*healthy, *[i for i in order if i not in healthy]]

    def _mark_failed(self, index: int, error: BaseException) -> None:
        with self._lock:
            nxt = next((i for i in range(len(self.entries)) if i != index and i > self.active), None)
            self.events.append({"from": self.entries[index].name, "error": type(error).__name__})
            llm_health.call_failed(self.entries[index].name, error, self.entries[index].model_id)
            if nxt is not None and index == self.active:
                self.active = nxt
                self._failed_over_at = self._clock()

    def _mark_served(self, index: int) -> None:
        llm_health.mark(self.entries[index].name, True, model=self.entries[index].model_id)
        with self._lock:
            if index != self.active:
                self.active = index
                if index != 0 and self._failed_over_at is None:
                    self._failed_over_at = self._clock()

    # --- calls ------------------------------------------------------------
    def call(self, run: Callable[[Any], Any], bind: Callable[[Any], Any] | None = None,
             needs_tools: bool = False) -> Any:
        """Run `run(model)` on the active provider, then on the others in order, as long as the
        failure is one `should_fail_over` accepts. Tags the response with `served_by`."""
        last: BaseException | None = None
        tried: list[str] = []
        why: list[str] = []
        for index in self._order():
            entry = self.entries[index]
            if needs_tools and not entry.tools:
                continue
            try:
                model = bind(entry.model) if bind else entry.model
                response = run(model)
            except Exception as e:  # noqa: BLE001 - classified below
                last = e
                if not should_fail_over(e):
                    raise
                logger.warning("LLM provider %s failed (%s); trying the next one", entry.name,
                               str(e)[:160])
                tried.append(entry.name)
                why.append(f"{entry.name}: {llm_health.safe_reason(e)}")
                self._mark_failed(index, e)
                continue
            self._mark_served(index)
            served = {"provider": entry.name, "model": entry.model_id}
            if tried:
                served["failed_over_from"] = ",".join(tried)
                served["failed_over_why"] = "; ".join(why)  # an HTTP status or exception class, never a body
            try:
                response.response_metadata["served_by"] = served
            except Exception:  # noqa: BLE001 - a response without a metadata dict stays untagged
                logger.debug("response has no metadata dict; served_by not recorded")
            return response
        assert last is not None
        raise last


class _BoundChain:
    """`chain.bind_tools(...)`: what the agent loop invokes."""

    def __init__(self, chain: FallbackChain, kwargs_list: Callable[[Any], Any],
                 kwargs: dict[str, Any] | None = None) -> None:
        self.chain = chain
        self._bind = kwargs_list
        self.kwargs = kwargs or {}  # what was bound (tool specs, tool_choice), for the LLM cache key

    def invoke_with_failover(self, messages: Any, retrying: Callable[[Any], Any]) -> Any:
        return self.chain.call(retrying, bind=self._bind, needs_tools=True)

    def invoke(self, messages: Any, **kw: Any) -> Any:
        return self.chain.call(lambda m: m.invoke(messages, **kw), bind=self._bind, needs_tools=True)


class FallbackChatModel:
    """Drop-in for the chat model `get_chat_model` returns when fallbacks are configured."""

    def __init__(self, chain: FallbackChain) -> None:
        self.chain = chain

    def begin_question(self) -> None:
        self.chain.begin_question()

    def bind_tools(self, specs: list[dict[str, Any]], tool_choice: str | None = None,
                   **kw: Any) -> _BoundChain:
        def bind(model: Any) -> Any:
            args = {"tool_choice": tool_choice} if tool_choice else {}
            return model.bind_tools(specs, **args, **kw)
        # The LLM cache key hashes these kwargs: take them from the first provider's own binding, so a chain
        # keys exactly like that provider used alone (a recorded run replays through a chain).
        kwargs: dict[str, Any] = {"tools": specs, "tool_choice": tool_choice, **kw}
        try:
            first = getattr(bind(self.chain.entries[0].model), "kwargs", None)
            if isinstance(first, dict):
                kwargs = first
        except Exception:  # noqa: BLE001 - a provider that cannot bind tools keeps the generic kwargs
            logger.debug("could not read the first provider's bound kwargs")
        return _BoundChain(self.chain, bind, kwargs)

    def invoke_with_failover(self, messages: Any, retrying: Callable[[Any], Any]) -> Any:
        return self.chain.call(retrying)

    def invoke(self, messages: Any, **kw: Any) -> Any:
        return self.chain.call(lambda m: m.invoke(messages, **kw))

    def __getattr__(self, name: str) -> Any:  # other attributes come from the primary model
        return getattr(self.chain.entries[0].model, name)
