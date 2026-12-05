"""Provider fallback chain: failover triggers, stickiness, cooldown, trace fields, empty config."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from ogr.common import llm as llm_mod
from ogr.common.config import RunConfig
from ogr.common.llm import fallback_profile_config, get_chat_model, invoke_and_count
from ogr.common.llm_fallback import (
    FallbackChain,
    FallbackChatModel,
    ProviderEntry,
    should_fail_over,
)
from ogr.r2.agent import answer_question
from ogr.r2.metrics import compute_set_metrics
from ogr.r2.output import AnswerRecord, validate
from tests.r2.test_agent_core import FakeModel, finish, msg


class HttpError(Exception):
    def __init__(self, status, text="x"):
        super().__init__(text)
        self.status_code = status


class Scripted:
    """A plain chat model: returns scripted items (exceptions are raised); binds to itself."""

    def __init__(self, *items):
        self.items = list(items)
        self.calls = 0

    def bind_tools(self, specs, **kw):
        return self

    def invoke(self, messages, **kw):
        self.calls += 1
        item = self.items.pop(0) if len(self.items) > 1 else self.items[0]
        if isinstance(item, Exception):
            raise item
        return item


def ok(text="hi"):
    m = AIMessage(content=text)
    m.usage_metadata = {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5}
    return m


def chain(primary, *fallbacks, cooldown=300.0, clock=None):
    entries = [ProviderEntry("primary", primary, "m0")]
    entries += [ProviderEntry(f"fb{i + 1}", m, f"m{i + 1}") for i, m in enumerate(fallbacks)]
    kw = {"clock": clock} if clock else {}
    return FallbackChatModel(FallbackChain(entries, cooldown, **kw))


def call(model):
    response, _, _, _ = invoke_and_count(model.bind_tools([]), "hi", max_retries=0, backoff_base_s=0.0)
    return response.response_metadata["served_by"]


@pytest.mark.parametrize("error,expected", [
    (HttpError(500), True), (HttpError(502), True), (HttpError(524), True), (HttpError(429), True),
    (HttpError(400), True), (HttpError(401), True), (HttpError(403), True), (HttpError(404), True),
    (HttpError(422), True), (HttpError(409), False), (HttpError(413), False),
    (ConnectionError("x"), True), (TimeoutError("x"), True), (ValueError("x"), False),
])
def test_failover_classification(error, expected):
    assert should_fail_over(error) is expected


def test_failing_primary_fails_over_to_first_fallback():
    primary, fb1, fb2 = Scripted(HttpError(503)), Scripted(ok()), Scripted(ok())
    served = call(chain(primary, fb1, fb2))
    assert served["provider"] == "fb1" and served["model"] == "m1" and served["failed_over_from"] == "primary"
    assert (primary.calls, fb1.calls, fb2.calls) == (1, 1, 0)


def test_429_after_retries_fails_over():
    primary = Scripted(HttpError(429))
    fb = Scripted(ok())
    response, *_ = invoke_and_count(chain(primary, fb).bind_tools([]), "hi", max_retries=2,
                                    backoff_base_s=0.0)
    assert primary.calls == 3 and response.response_metadata["served_by"]["provider"] == "fb1"


def test_a_provider_specific_rejection_fails_over_once_and_records_why():
    """A 400 (a schema or format only this provider rejects) is tried on the next provider, once; the served
    step records which provider rejected it and why, and the rejecting provider is marked."""
    primary, fb1, fb2 = Scripted(HttpError(400)), Scripted(ok()), Scripted(ok())
    served = call(chain(primary, fb1, fb2))
    assert served["provider"] == "fb1" and served["failed_over_from"] == "primary"
    assert served["failed_over_why"] == "primary: HTTP 400"
    assert (primary.calls, fb1.calls, fb2.calls) == (1, 1, 0)  # nobody is tried twice


def test_every_provider_rejecting_raises_the_last_error_without_looping():
    primary, fb = Scripted(HttpError(400)), Scripted(HttpError(422))
    with pytest.raises(HttpError):
        call(chain(primary, fb))
    assert (primary.calls, fb.calls) == (1, 1)


def test_a_rejection_that_is_the_requests_own_problem_is_not_failed_over():
    primary, fb = Scripted(HttpError(413)), Scripted(ok())
    with pytest.raises(HttpError):
        call(chain(primary, fb))
    assert fb.calls == 0


def test_the_status_is_found_through_a_wrapped_cause():
    class Wrapper(Exception):
        pass

    inner = HttpError(400)
    try:
        try:
            raise inner
        except HttpError as e:
            raise Wrapper("wrapped SDK error") from e
    except Wrapper as wrapped:
        assert should_fail_over(wrapped)


def test_failover_note_in_the_trace_names_the_reason(mini):
    from ogr.common.config import RunConfig
    from ogr.r2.agent import answer_question
    from tests.r2.test_agent_core import finish, msg

    cfg = RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0)
    model = chain(Scripted(HttpError(400)), Scripted(msg(finish(answer="x", citations=["E1"]))))
    rec = answer_question("q", "?", mini, model, cfg)
    notes = [s.get("note") or "" for s in rec.trace if "failed over" in (s.get("note") or "")]
    assert notes and "failed over from primary (primary: HTTP 400)" in notes[0]


def test_all_providers_failing_raises_last_error():
    with pytest.raises(HttpError):
        call(chain(Scripted(HttpError(500)), Scripted(HttpError(502))))


def test_sticky_then_reprobe_after_cooldown_at_question_start():
    now = [0.0]
    primary, fb = Scripted(HttpError(500), ok()), Scripted(ok())
    model = chain(primary, fb, cooldown=300, clock=lambda: now[0])
    assert call(model)["provider"] == "fb1"
    assert call(model)["provider"] == "fb1" and primary.calls == 1  # sticky: primary not retried
    now[0] = 299
    model.begin_question()
    assert call(model)["provider"] == "fb1" and primary.calls == 1
    now[0] = 301
    assert call(model)["provider"] == "fb1" and primary.calls == 1  # no re-probe mid-question
    model.begin_question()
    assert call(model)["provider"] == "primary" and primary.calls == 2


def test_provider_without_tool_calling_is_skipped_when_binding_tools():
    primary, plain, fb = Scripted(HttpError(500)), Scripted(ok()), Scripted(ok())
    entries = [ProviderEntry("primary", primary, "m0"), ProviderEntry("plain", plain, "m1", tools=False),
               ProviderEntry("fb", fb, "m2")]
    served = call(FallbackChatModel(FallbackChain(entries)))
    assert served["provider"] == "fb" and plain.calls == 0


def test_agent_records_provider_and_model_in_trace(mini):
    primary = FakeModel([HttpError(503)])
    fb = FakeModel([msg(finish(answer="a"))])
    model = chain(primary, fb)
    rec = answer_question("q", "?", mini, model, RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0))
    llm = [s for s in rec.trace if "input_tokens" in s]
    assert llm and all(s["provider"] == "fb1" and s["model"] == "m1" for s in llm)
    assert "failed over from primary" in llm[0]["note"]
    assert validate(rec)[0] == []
    summary = compute_set_metrics([rec], 1.0)["llm_providers"]
    assert summary == {"fb1": {"models": ["m1"], "steps": len(llm), "questions": 1}}


def test_plain_model_still_names_primary_and_metrics_stay_unchanged_without_providers(mini):
    rec = answer_question("q", "?", mini, FakeModel([msg(finish(answer="a"))]), RunConfig())
    assert all(s["provider"] == "primary" for s in rec.trace if "input_tokens" in s)
    old = AnswerRecord("q", "answered", "a", trace=[{"step": 1, "tool": "plan", "tigergraph": False,
                                                    "input_tokens": 1, "output_tokens": 1, "ms": 1}],
                       input_tokens=1, output_tokens=1, latency_ms=1)
    assert "llm_providers" not in compute_set_metrics([old], 1.0)


def test_empty_fallbacks_returns_the_plain_model(monkeypatch):
    monkeypatch.setattr(llm_mod, "_MODEL_CACHE", {})
    monkeypatch.delenv("LLM_FALLBACKS", raising=False)
    cfg = RunConfig(llm_provider="openai_compatible", llm_base_url="http://127.0.0.1:1", llm_api_key="k")
    assert cfg.llm_fallbacks == []
    assert not isinstance(get_chat_model(cfg), FallbackChatModel)


def test_profiles_inherit_unset_values_and_are_generic(monkeypatch):
    monkeypatch.setattr(llm_mod, "_MODEL_CACHE", {})
    monkeypatch.setenv("LLM_FALLBACKS", " Acme , other ")
    monkeypatch.setenv("LLM_ACME_BASE_URL", "http://127.0.0.1:2/v1")
    monkeypatch.setenv("LLM_ACME_API_KEY", "k2")
    monkeypatch.setenv("LLM_ACME_MODEL", "acme-model")
    monkeypatch.setenv("LLM_ACME_MAX_TOKENS", "777")
    monkeypatch.setenv("LLM_ACME_SUPPORTS_TOOL_CALLING", "false")
    cfg = RunConfig(llm_provider="openai_compatible", llm_base_url="http://127.0.0.1:1", llm_api_key="k",
                    llm_model="prim", llm_max_tokens=100)
    assert cfg.llm_fallbacks == ["Acme", "other"]
    acme, tools = fallback_profile_config(cfg, "Acme")
    assert (acme.llm_base_url, acme.llm_model, acme.llm_max_tokens) == ("http://127.0.0.1:2/v1", "acme-model", 777)
    assert tools is False
    monkeypatch.setenv("LLM_OTHER_BASE_URL", "http://127.0.0.1:3/v1")
    monkeypatch.setenv("LLM_OTHER_MODEL", "other-model")
    other, tools = fallback_profile_config(cfg, "other")
    # base URL and model are the profile's own; unset max tokens and key inherit the primary
    assert (other.llm_base_url, other.llm_model, other.llm_max_tokens) == ("http://127.0.0.1:3/v1", "other-model", 100)
    assert other.llm_api_key == "k" and tools is True
    model = get_chat_model(cfg)
    assert isinstance(model, FallbackChatModel)
    assert [e.name for e in model.chain.entries] == ["primary", "acme", "other"]


def test_real_openai_connection_error_subclass_fails_over():
    import httpx
    import openai
    from langchain_openai.chat_models.base import OpenAIConnectionError

    request = httpx.Request("POST", "http://127.0.0.1:1/v1/chat/completions")
    assert should_fail_over(OpenAIConnectionError(request=request))
    assert should_fail_over(openai.APITimeoutError(request=request))
    assert should_fail_over(httpx.ConnectError("refused"))
    # a 400 is this provider rejecting the request: another provider may accept it (see the chain's policy)
    assert should_fail_over(openai.BadRequestError(
        "bad", response=httpx.Response(400, request=request), body=None))


def test_profile_without_own_base_url_or_model_is_skipped(monkeypatch, caplog):
    monkeypatch.setattr(llm_mod, "_MODEL_CACHE", {})
    monkeypatch.setenv("LLM_FALLBACKS", "nourl,nomodel,good")
    monkeypatch.setenv("LLM_NOURL_MODEL", "m")
    monkeypatch.setenv("LLM_NOMODEL_BASE_URL", "http://127.0.0.1:4/v1")
    monkeypatch.setenv("LLM_GOOD_BASE_URL", "http://127.0.0.1:5/v1")
    monkeypatch.setenv("LLM_GOOD_MODEL", "m")
    cfg = RunConfig(llm_provider="openai_compatible", llm_base_url="http://127.0.0.1:1", llm_api_key="k")
    with caplog.at_level("WARNING"):
        model = get_chat_model(cfg)
    assert [e.name for e in model.chain.entries] == ["primary", "good"]
    assert "LLM_NOURL_BASE_URL" in caplog.text and "LLM_NOMODEL_MODEL" in caplog.text


def test_all_profiles_skipped_returns_the_plain_model(monkeypatch):
    monkeypatch.setattr(llm_mod, "_MODEL_CACHE", {})
    monkeypatch.setenv("LLM_FALLBACKS", "ghost")
    cfg = RunConfig(llm_provider="openai_compatible", llm_base_url="http://127.0.0.1:1", llm_api_key="k")
    assert not isinstance(get_chat_model(cfg), FallbackChatModel)
