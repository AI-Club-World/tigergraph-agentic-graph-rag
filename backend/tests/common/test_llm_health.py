"""LLM provider health: probes, routing in the fallback chain, scheduling, status and the CLI line."""

from __future__ import annotations

import json
import threading
import urllib.error

import pytest

from ogr.common import llm_health
from ogr.common.config import RunConfig
from ogr.common.llm_fallback import FallbackChain, ProviderEntry

SECRET_URL = "https://secret-host.invalid/v1"
SECRET_KEY = "sk-very-secret-value"


@pytest.fixture(autouse=True)
def _health_on(monkeypatch):
    monkeypatch.setenv("LLM_HEALTH_CHECK", "1")
    monkeypatch.delenv("R2_LLM_CACHE", raising=False)
    monkeypatch.setenv("LLM_OTHER_BASE_URL", "https://other-host.invalid/v1")
    monkeypatch.setenv("LLM_OTHER_MODEL", "other-model")
    monkeypatch.setenv("LLM_OTHER_API_KEY", SECRET_KEY)


def config(**kw) -> RunConfig:
    base = {"llm_base_url": SECRET_URL, "llm_api_key": SECRET_KEY, "llm_model": "primary-model",
            "llm_provider": "openai_compatible", "llm_fallbacks": ["other"]}
    return RunConfig(**{**base, **kw})


class Resp:
    def __init__(self):
        self.response_metadata: dict = {}


def chain(*names):
    return FallbackChain([ProviderEntry(n, n, f"{n}-model") for n in names])


def calls(ch, failing=()):
    """Run one call; return the providers tried, in order."""
    tried: list[str] = []

    def run(model):
        tried.append(model)
        if model in failing:
            raise ConnectionError("down")
        return Resp()

    try:
        ch.call(run)
    except ConnectionError:
        pass
    return tried


def prober_down(*down):
    def probe(profile, timeout):
        name = "primary" if profile.llm_model == "primary-model" else "other"
        return (False, "HTTP 502") if name in down else (True, None)
    return probe


# --- routing -------------------------------------------------------------------------------------

def test_startup_probe_marks_a_down_profile_and_the_chain_skips_it():
    items = llm_health.run_checks(config(), prober_down("primary"))
    by = {i.name: i for i in items}
    assert by["primary"].healthy is False and by["primary"].reason == "HTTP 502"
    assert by["other"].healthy is True
    assert calls(chain("primary", "other")) == ["other"]  # no failed attempt on the dead primary


def test_all_unhealthy_falls_back_to_the_full_configured_order():
    llm_health.run_checks(config(), prober_down("primary", "other"))
    assert calls(chain("primary", "other"), failing=("primary", "other")) == ["primary", "other"]


def test_unhealthy_providers_are_a_last_resort_after_the_healthy_ones_fail():
    llm_health.run_checks(config(), prober_down("primary"))
    assert calls(chain("primary", "other"), failing=("other",)) == ["other", "primary"]  # never blocked


def test_a_call_time_failure_marks_the_provider_unhealthy_at_once():
    ch = chain("primary", "other")
    assert llm_health.is_healthy("primary")
    assert calls(ch, failing=("primary",)) == ["primary", "other"]
    assert not llm_health.is_healthy("primary")
    assert calls(chain("primary", "other")) == ["other"]  # the next call skips it


def test_a_served_call_marks_the_provider_healthy_again():
    llm_health.mark("primary", False, "HTTP 502")
    calls(chain("primary"))  # only provider: tried as the last resort, and it answers
    assert llm_health.is_healthy("primary")


def test_the_periodic_probe_recovers_a_provider():
    state = {"up": False}
    seen = threading.Event()

    def probe(profile, timeout):
        if profile.llm_model == "primary-model":
            if state["up"]:
                seen.set()
            return state["up"], None if state["up"] else "HTTP 502"
        return True, None

    assert llm_health.start_periodic(config(), interval_s=0.05, prober=probe)
    for _ in range(100):
        if not llm_health.is_healthy("primary"):
            break
        threading.Event().wait(0.02)
    assert not llm_health.is_healthy("primary")
    state["up"] = True
    assert seen.wait(3)
    for _ in range(100):
        if llm_health.is_healthy("primary"):
            break
        threading.Event().wait(0.02)
    assert llm_health.is_healthy("primary")
    assert not llm_health.start_periodic(config(), interval_s=0.05, prober=probe)  # already running


# --- switches ------------------------------------------------------------------------------------

def test_replay_makes_no_probes(monkeypatch):
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    probe_calls = []
    assert llm_health.run_checks(config(), lambda p, t: probe_calls.append(p) or (True, None)) == []
    assert not llm_health.start_periodic(config(), 0.05, lambda p, t: probe_calls.append(p) or (True, None))
    assert probe_calls == []
    assert llm_health.is_healthy("primary")  # routing is unchanged


def test_the_disable_flag_turns_probes_and_routing_off(monkeypatch):
    llm_health.run_checks(config(), prober_down("primary"))
    assert not llm_health.is_healthy("primary")
    monkeypatch.setenv("LLM_HEALTH_CHECK", "0")
    assert llm_health.run_checks(config(), prober_down("other")) == []
    assert not llm_health.start_periodic(config(), 0.05, prober_down())
    assert llm_health.is_healthy("primary")  # health is ignored: the configured order
    assert calls(chain("primary", "other"), failing=("primary",)) == ["primary", "other"]
    snap = llm_health.snapshot(config())
    assert all(p["healthy"] is None and "off" in p["reason"] for p in snap)


# --- the probe itself ----------------------------------------------------------------------------

class _Resp:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return b"{}"


def _urlopen(plan):
    seen = []

    def fake(request, timeout):
        seen.append((request.get_method(), request.full_url, timeout, request.data))
        step = plan.pop(0)
        if isinstance(step, Exception):
            raise step
        if step >= 400:
            raise urllib.error.HTTPError(request.full_url, step, "x", {}, None)
        return _Resp(step)

    return fake, seen


def test_probe_uses_the_model_list_first(monkeypatch):
    fake, seen = _urlopen([200])
    monkeypatch.setattr("urllib.request.urlopen", fake)
    assert llm_health.probe_provider(config(), timeout=5) == (True, None)
    assert seen == [("GET", f"{SECRET_URL}/models", 5, None)]


def test_probe_falls_back_to_a_one_token_chat_call_when_models_is_unsupported(monkeypatch):
    fake, seen = _urlopen([404, 200])
    monkeypatch.setattr("urllib.request.urlopen", fake)
    assert llm_health.probe_provider(config(), timeout=5) == (True, None)
    method, url, _t, body = seen[1]
    assert (method, url) == ("POST", f"{SECRET_URL}/chat/completions")
    assert json.loads(body)["max_tokens"] == 1


@pytest.mark.parametrize("plan,reason", [
    ([urllib.error.URLError(f"Tunnel connection failed: 502 for {SECRET_URL}")], "unreachable (URLError)"),
    ([TimeoutError("timed out")], "timed out"),
    ([401], "HTTP 401"),
    ([502], "HTTP 502"),
    ([404, 500], "HTTP 500"),
])
def test_unhealthy_reasons_never_carry_a_url_or_key(monkeypatch, plan, reason):
    fake, _ = _urlopen(list(plan))
    monkeypatch.setattr("urllib.request.urlopen", fake)
    ok, why = llm_health.probe_provider(config(), timeout=1)
    assert ok is False and why == reason
    assert SECRET_URL not in why and SECRET_KEY not in why


def test_a_native_sdk_provider_is_not_probed(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: pytest.fail("no network call"))
    assert llm_health.probe_provider(config(llm_provider="anthropic"), timeout=1) == (True, None)


def test_profiles_without_their_own_url_and_model_are_skipped(monkeypatch):
    monkeypatch.delenv("LLM_OTHER_BASE_URL")
    assert [n for n, _ in llm_health.probe_targets(config())] == ["primary"]


# --- visibility ----------------------------------------------------------------------------------

def test_status_snapshot_has_no_urls_or_keys():
    llm_health.run_checks(config(), lambda p, t: (False, "unreachable (URLError)"))
    snap = llm_health.snapshot(config())
    assert {p["name"] for p in snap} == {"primary", "other"}
    assert set(snap[0]) == {"name", "model", "healthy", "last_checked", "reason"}
    text = json.dumps(snap)
    assert SECRET_URL not in text and SECRET_KEY not in text and "other-host" not in text and "http" not in text


def test_unchecked_providers_report_null_health():
    snap = llm_health.snapshot(config())
    assert all(p["healthy"] is None and p["reason"] == "not checked yet" for p in snap)


def test_summary_line_names_the_failing_provider():
    items = llm_health.run_checks(config(), prober_down("primary"))
    line = llm_health.summary_line(items)
    assert "primary DOWN (HTTP 502)" in line and "other ok" in line


def test_r2_status_endpoint_includes_llm_providers_without_secrets(monkeypatch):
    from fastapi.testclient import TestClient

    import ogr.api.main as api_main
    import ogr.graph.schema as schema

    monkeypatch.setattr(schema, "has_r2_answer_schema", lambda c: True)
    monkeypatch.setattr(api_main, "_get_client", lambda cfg: object())
    api_main.app.dependency_overrides[api_main.get_config] = lambda: config()
    try:
        llm_health.run_checks(config(), prober_down("primary"))
        body = TestClient(api_main.app).get("/r2/status").json()
    finally:
        api_main.app.dependency_overrides.clear()
    providers = {p["name"]: p for p in body["llm_providers"]}
    assert providers["primary"]["healthy"] is False and providers["other"]["healthy"] is True
    text = json.dumps(body)
    assert SECRET_URL not in text and SECRET_KEY not in text and "other-host" not in text


def test_r2_run_prints_one_line_and_probes_once(tmp_path, monkeypatch, capsys):
    from ogr.cli import main
    from tests.r2.test_agent_cli_prompt import _setup

    corpus, questions = _setup(tmp_path, monkeypatch)
    probes = []

    def fake_run_checks(cfg, prober=None):
        probes.append(1)
        return [llm_health.ProviderHealth("primary", "m", False, "t", "HTTP 502"),
                llm_health.ProviderHealth("other", "m2", True, "t", None)]

    monkeypatch.setattr(llm_health, "run_checks", fake_run_checks)
    out = tmp_path / "a.jsonl"
    assert main(["r2-run", "--questions", str(questions), "--out", str(out), "--backend", "local",
                 "--corpus", str(corpus), "--limit", "1"]) == 0
    err = capsys.readouterr().err
    assert probes == [1]
    assert "LLM providers: primary DOWN (HTTP 502), other ok" in err


def test_r2_run_does_not_probe_in_replay_mode(tmp_path, monkeypatch, capsys):
    from ogr.cli import main
    from tests.r2.test_agent_cli_prompt import _setup

    corpus, questions = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("R2_LLM_CACHE", "off")
    monkeypatch.setenv("LLM_HEALTH_CHECK", "0")
    monkeypatch.setattr(llm_health, "run_checks", lambda *a, **k: pytest.fail("no probe expected"))
    assert main(["r2-run", "--questions", str(questions), "--out", str(tmp_path / "b.jsonl"),
                 "--backend", "local", "--corpus", str(corpus), "--limit", "1"]) == 0
    assert "LLM providers" not in capsys.readouterr().err
