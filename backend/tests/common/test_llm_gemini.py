"""Gemini as the default live provider: native google client, schema sanitizing on that path only, probe,
native providers in the provider file, replay pinned to the recorded provider."""

from __future__ import annotations

import json

import pytest

from ogr.common import llm_health, llm_providers
from ogr.common.config import RunConfig
from ogr.common.llm import _build_chat_model, sanitize_tools_for_gemini
from ogr.r2.tools import FINISH_SPEC, active_specs

KEY = "gm-unit-test-secret"


def specs():
    return [*active_specs(), {"type": "function", "function": FINISH_SPEC}]


def enums(node, out=None):
    out = [] if out is None else out
    if isinstance(node, dict):
        if isinstance(node.get("enum"), list):
            out.append(node["enum"])
        for v in node.values():
            enums(v, out)
    elif isinstance(node, list):
        for v in node:
            enums(v, out)
    return out


def test_the_sanitizer_drops_empty_enum_values_only():
    before = specs()
    assert any("" in e for e in enums(before))  # our specs use "" for "any"
    after = sanitize_tools_for_gemini(before)
    assert not any("" in e for e in enums(after))
    assert ["Summer", "Winter"] in enums(after) and ["gold", "silver", "bronze"] in enums(after)
    assert any("" in e for e in enums(before))  # the input is not modified
    assert sanitize_tools_for_gemini("not a list") == "not a list"


def test_an_enum_that_would_be_empty_is_dropped_entirely():
    out = sanitize_tools_for_gemini([{"type": "function", "function": {"name": "f", "parameters": {
        "type": "object", "properties": {"x": {"type": "string", "enum": [""], "description": "d"}}}}}])
    assert out[0]["function"]["parameters"]["properties"]["x"] == {"type": "string", "description": "d"}


def cfg(**kw):
    base = {"llm_provider": "google", "llm_model": "gemini-x", "llm_api_key": KEY, "llm_max_tokens": 4096,
            "llm_temperature": 0.0, "llm_thinking": "", "llm_fallbacks": [], "llm_base_url": None}
    return RunConfig(**{**base, **kw})


def test_the_native_google_client_sends_no_empty_enum():
    model = _build_chat_model(cfg())
    bound = model.bind_tools(specs())
    text = json.dumps(bound.kwargs, default=str)
    assert '""' not in text.replace('"description": ""', "")
    # the empty enum entries are gone from what is sent
    assert "enum" in text and '"gold"' in text


def test_the_openai_compatible_path_keeps_its_specs_byte_for_byte():
    """The NVIDIA / OpenAI-compatible binding (and so its replay cache key) must not change."""
    model = _build_chat_model(cfg(llm_provider="openai_compatible", llm_base_url="http://127.0.0.1:1/v1"))
    bound = model.bind_tools(specs())
    assert any("" in e for e in enums(bound.kwargs))  # empty enum values are still there
    assert bound.kwargs["tools"] == specs()


def test_google_providers_are_probed_with_the_models_endpoint_and_the_key_header(monkeypatch):
    seen = {}

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return b"{}"

    def fake(request, timeout):
        seen["url"], seen["headers"], seen["timeout"] = request.full_url, dict(request.header_items()), timeout
        return R()

    monkeypatch.setattr("urllib.request.urlopen", fake)
    assert llm_health.probe_provider(cfg(), timeout=3) == (True, None)
    assert seen["url"] == llm_health.GOOGLE_MODELS_URL and seen["timeout"] == 3
    assert seen["headers"]["X-goog-api-key"] == KEY  # urllib title-cases header names
    assert "Authorization" not in seen["headers"]


def test_a_rejected_google_key_is_unhealthy_without_the_key_in_the_reason(monkeypatch):
    import urllib.error

    def fake(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 400, "bad", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", fake)
    ok, why = llm_health.probe_provider(cfg(), timeout=3)
    assert ok is False and why == "HTTP 400" and KEY not in why


FILE = """
order: [gem, gem2, nv]
replay_provider: nv
providers:
  gem: {provider: google, api_key_env: UT_GEM_KEY, model: g1, max_tokens: 4096, temperature: 0, thinking: ""}
  gem2: {provider: google, api_key_env: UT_GEM_KEY, model: g2}
  nv: {provider: openai_compatible, base_url: "https://nv.example.invalid/v1", api_key_env: UT_NV_KEY, model: n1}
"""


@pytest.fixture
def pfile(tmp_path, monkeypatch):
    path = tmp_path / "p.yaml"
    path.write_text(FILE)
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(path))
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "")
    monkeypatch.delenv("R2_LLM_CACHE", raising=False)
    monkeypatch.setenv("UT_GEM_KEY", KEY)
    monkeypatch.setenv("UT_NV_KEY", "nv-key")
    return path


def test_native_providers_need_no_base_url(pfile):
    resolved = llm_providers.resolve()
    assert [s.name for s in resolved.specs] == ["gem", "gem2", "nv"]
    assert resolved.specs[0].provider == "google" and resolved.specs[0].base_url == ""
    assert "gem (" not in llm_providers.describe(resolved)  # nothing skipped


def test_a_google_provider_without_its_key_is_skipped_with_the_variable_name(pfile, monkeypatch):
    monkeypatch.delenv("UT_GEM_KEY")
    resolved = llm_providers.resolve()
    assert [s.name for s in resolved.specs] == ["nv"]
    assert dict(resolved.skipped)["gem"] == "UT_GEM_KEY is not set"


def test_a_replay_pins_to_the_recorded_provider_unless_an_order_is_given(pfile, monkeypatch):
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    assert [s.name for s in llm_providers.resolve().specs] == ["nv"]
    eff = llm_providers.effective_config(RunConfig(llm_model="other"))
    assert eff.llm_model == "n1"  # the cache key's model name is the recorded provider's
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "gem2,nv")
    assert [s.name for s in llm_providers.resolve().specs] == ["gem2", "nv"]  # an explicit order wins
    monkeypatch.setenv("R2_LLM_CACHE", "record")
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "")
    assert [s.name for s in llm_providers.resolve().specs][0] == "gem"  # only a replay pins


def test_the_committed_default_order_is_gemini_first_and_replays_as_nvidia(monkeypatch):
    from pathlib import Path

    import yaml

    path = Path(__file__).resolve().parents[3] / "config" / "llm_providers.yaml"
    data = yaml.safe_load(path.read_text())
    assert data["order"] == ["gemini", "gemini_flash", "nvidia", "kaggle"]
    assert data["replay_provider"] == "nvidia"
    p = data["providers"]
    assert (p["gemini"]["provider"], p["gemini"]["model"]) == ("google", "gemini-4-hydrogen")
    assert (p["gemini_flash"]["provider"], p["gemini_flash"]["model"]) == ("google", "gemini-3.8-flash")
    for name in ("gemini", "gemini_flash"):
        assert p[name]["enabled"] is True and p[name]["api_key_env"] == "LLM_GEMINI_API_KEY"
        assert p[name]["temperature"] == p["nvidia"]["temperature"] == 0
        assert p[name]["max_tokens"] == p["nvidia"]["max_tokens"] == 4096
    text = path.read_text()
    assert "produced the submitted answers" in text and "AIza" not in text


def test_a_provider_rejection_marks_it_unhealthy_with_the_status(monkeypatch):
    from ogr.common.llm_fallback import FallbackChain, ProviderEntry

    monkeypatch.setenv("LLM_HEALTH_CHECK", "1")

    class Rejected(Exception):
        status_code = 400

    class Resp:
        response_metadata: dict = {}

    def run(model):
        if model == "gemini":
            raise Rejected("INVALID_ARGUMENT")
        return Resp()

    ch = FallbackChain([ProviderEntry("gemini", "gemini", "g"), ProviderEntry("nvidia", "nvidia", "n")])
    ch.call(run)
    assert not llm_health.is_healthy("gemini") and llm_health.is_healthy("nvidia")
    snap = {i.name: i for i in llm_health.snapshot_items(RunConfig(llm_fallbacks=[]))}
    assert snap["primary"].healthy is None  # unrelated names are untouched
