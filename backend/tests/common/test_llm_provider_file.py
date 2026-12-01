"""config/llm_providers.yaml: parsing, keys from the environment, skipping, order, legacy fallback, cache key."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from ogr.common import llm_health, llm_providers
from ogr.common.config import RunConfig

KEY = "sk-unit-test-secret-key"
FILE = """
order: [alpha, beta, gamma, delta]
providers:
  alpha:
    provider: openai_compatible
    base_url: https://alpha.example.invalid/v1
    api_key_env: UT_ALPHA_KEY
    model: alpha-model
    max_tokens: 4096
    temperature: 0
    thinking: minimal
  beta:
    base_url_env: UT_BETA_URL
    api_key_env: UT_BETA_KEY
    model: beta-model
    supports_tool_calling: false
  gamma:
    enabled: false
    base_url: https://gamma.example.invalid/v1
    api_key_env: UT_GAMMA_KEY
    model: ""
  delta:
    base_url: https://delta.example.invalid/v1
    api_key_env: UT_DELTA_KEY
    model: delta-model
"""


@pytest.fixture
def pfile(tmp_path, monkeypatch):
    path = tmp_path / "llm_providers.yaml"
    path.write_text(FILE)
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(path))
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "")
    for name in ("UT_ALPHA_KEY", "UT_BETA_KEY", "UT_BETA_URL", "UT_GAMMA_KEY", "UT_DELTA_KEY"):
        monkeypatch.delenv(name, raising=False)
    return path


def names(resolved):
    return [s.name for s in resolved.specs]


def test_the_committed_file_parses_and_holds_no_secret():
    import yaml

    path = Path(__file__).resolve().parents[3] / "config" / "llm_providers.yaml"
    data = yaml.safe_load(path.read_text())
    assert data["order"] == ["gemini", "gemini_flash", "nvidia", "kaggle"]
    nv = data["providers"]["nvidia"]
    assert nv["api_key_env"] == "LLM_NVIDIA_API_KEY" and "api_key" not in nv
    kaggle = data["providers"]["kaggle"]
    assert kaggle["base_url_env"] == "LLM_BASE_URL" and "base_url" not in kaggle
    assert data["providers"]["gemini"]["api_key_env"] == "LLM_GEMINI_API_KEY"
    text = path.read_text()
    assert "sk-" not in text and "nvapi-" not in text and "trycloudflare" not in text and "ngrok" not in text


def test_parsing_and_keys_come_from_the_environment(pfile, monkeypatch):
    monkeypatch.setenv("UT_ALPHA_KEY", KEY)
    monkeypatch.setenv("UT_BETA_KEY", "beta-key")
    monkeypatch.setenv("UT_BETA_URL", "https://beta.example.invalid/v1")
    monkeypatch.setenv("UT_DELTA_KEY", "delta-key")
    resolved = llm_providers.resolve()
    assert resolved.source == "file" and names(resolved) == ["alpha", "beta", "delta"]
    alpha = resolved.specs[0]
    assert alpha.api_key == KEY and alpha.model == "alpha-model" and alpha.max_tokens == 4096
    assert alpha.temperature == 0 and alpha.thinking == "minimal"
    assert resolved.specs[1].supports_tool_calling is False
    assert KEY not in repr(alpha)  # the key is never in a repr, so never in a log line


def test_base_url_env_is_read_from_the_environment(pfile, monkeypatch):
    monkeypatch.setenv("UT_BETA_KEY", "k")
    monkeypatch.setenv("UT_BETA_URL", "https://tunnel.example.invalid/v1")
    beta = next(s for s in llm_providers.resolve().specs if s.name == "beta")
    assert beta.base_url == "https://tunnel.example.invalid/v1"


def test_missing_key_or_url_variable_skips_the_provider_with_a_reason(pfile, monkeypatch):
    monkeypatch.setenv("UT_ALPHA_KEY", KEY)
    monkeypatch.setenv("UT_BETA_KEY", "k")  # beta's URL variable is not set
    resolved = llm_providers.resolve()
    assert names(resolved) == ["alpha"]
    skipped = dict(resolved.skipped)
    assert skipped["beta"] == "UT_BETA_URL is not set"
    assert skipped["gamma"] == "disabled"
    assert skipped["delta"] == "UT_DELTA_KEY is not set"
    line = llm_providers.describe(resolved)
    assert "provider source: llm_providers.yaml (order: alpha)" in line and "beta (UT_BETA_URL is not set)" in line
    assert KEY not in line and "example.invalid" not in line


def test_order_can_be_overridden_without_editing_the_file(pfile, monkeypatch):
    for k in ("UT_ALPHA_KEY", "UT_BETA_KEY", "UT_DELTA_KEY"):
        monkeypatch.setenv(k, "k")
    monkeypatch.setenv("UT_BETA_URL", "https://b.example.invalid/v1")
    assert names(llm_providers.resolve()) == ["alpha", "beta", "delta"]
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "delta, alpha,nope")
    resolved = llm_providers.resolve()
    assert names(resolved) == ["delta", "alpha"]  # providers left out are not used
    assert ("nope", "not defined in providers") in resolved.skipped


def test_no_usable_provider_falls_back_to_the_legacy_env_profiles(pfile):
    resolved = llm_providers.resolve()  # no key variable is set
    assert resolved.source == "env" and resolved.specs == []
    assert "LLM_* environment profiles" in llm_providers.describe(resolved)
    cfg = RunConfig(llm_model="legacy-model")
    assert llm_providers.effective_config(cfg) is cfg  # the config is untouched


def test_a_missing_or_broken_file_falls_back_too(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(tmp_path / "absent.yaml"))
    assert llm_providers.resolve().source == "env"
    bad = tmp_path / "bad.yaml"
    bad.write_text("order: [a\nproviders: {")
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(bad))
    with caplog.at_level(logging.WARNING):
        assert llm_providers.resolve().source == "env"
    assert "bad.yaml" in caplog.text and str(tmp_path) not in caplog.text
    monkeypatch.setenv("LLM_PROVIDERS_FILE", "off")
    assert llm_providers.resolve().source == "env"


def test_effective_config_carries_the_first_providers_model_and_generation_settings(pfile, monkeypatch):
    monkeypatch.setenv("UT_ALPHA_KEY", KEY)
    cfg = RunConfig(llm_model="other", llm_max_tokens=100, llm_temperature=0.7, llm_thinking="high",
                    llm_base_url="https://other.example.invalid/v1")
    eff = llm_providers.effective_config(cfg)
    assert (eff.llm_model, eff.llm_max_tokens, eff.llm_temperature, eff.llm_thinking) == \
        ("alpha-model", 4096, 0.0, "minimal")
    assert eff.llm_base_url == "https://alpha.example.invalid/v1" and eff.llm_api_key == KEY
    assert cfg.llm_model == "other"  # the original is not modified


def test_the_replay_cache_key_matches_a_plain_run_of_the_first_provider(pfile, monkeypatch):
    """The key hashes the model name, generation params and the bound tool kwargs; a chain must key exactly
    like the provider used alone, or a recorded run could not replay through the file."""
    from ogr.common.llm_fallback import FallbackChain, FallbackChatModel, ProviderEntry
    from ogr.common.llm import _build_chat_model
    from ogr.r2 import llm_cache
    from ogr.r2.tools import FINISH_SPEC, active_specs

    monkeypatch.setenv("UT_ALPHA_KEY", KEY)
    cfg = llm_providers.effective_config(RunConfig(llm_model="other"))
    resolved = llm_providers.resolve()
    plain = _build_chat_model(llm_providers.profile_config(RunConfig(), resolved.specs[0]))
    specs = [*active_specs(), {"type": "function", "function": FINISH_SPEC}]
    alone = plain.bind_tools(specs)
    chain = FallbackChatModel(FallbackChain([ProviderEntry("alpha", plain, "alpha-model"),
                                             ProviderEntry("beta", plain, "beta-model")]))
    chained = chain.bind_tools(specs)
    messages = [("system", "s"), ("human", "q")]
    k1 = llm_cache.make_key(messages, getattr(alone, "kwargs", None), cfg.llm_model, llm_cache.generation_params(cfg))
    k2 = llm_cache.make_key(messages, getattr(chained, "kwargs", None), cfg.llm_model, llm_cache.generation_params(cfg))
    assert k1 == k2


def test_health_targets_follow_the_file_order_and_status_shows_the_source(pfile, monkeypatch):
    for k in ("UT_ALPHA_KEY", "UT_BETA_KEY", "UT_DELTA_KEY"):
        monkeypatch.setenv(k, KEY)
    monkeypatch.setenv("UT_BETA_URL", "https://beta.example.invalid/v1")
    monkeypatch.setenv("LLM_HEALTH_CHECK", "1")
    assert [n for n, _ in llm_health.probe_targets(RunConfig())] == ["alpha", "beta", "delta"]
    assert "llm_providers.yaml" in llm_health.source_line()


def test_r2_status_has_the_source_but_no_secret_url_or_key(pfile, monkeypatch):
    from fastapi.testclient import TestClient

    import ogr.api.main as api_main
    import ogr.graph.schema as schema

    for k in ("UT_ALPHA_KEY", "UT_BETA_KEY", "UT_DELTA_KEY"):
        monkeypatch.setenv(k, KEY)
    monkeypatch.setenv("UT_BETA_URL", "https://beta.example.invalid/v1")
    monkeypatch.setenv("LLM_HEALTH_CHECK", "1")
    monkeypatch.setattr(schema, "has_r2_answer_schema", lambda c: True)
    monkeypatch.setattr(api_main, "_get_client", lambda cfg: object())
    llm_health.run_checks(RunConfig(), lambda p, t: (False, "HTTP 502") if p.llm_model == "alpha-model" else (True, None))
    body = TestClient(api_main.app).get("/r2/status").json()
    assert [p["name"] for p in body["llm_providers"]] == ["alpha", "beta", "delta"]
    assert body["llm_providers"][0]["healthy"] is False
    assert "llm_providers.yaml" in body["llm_provider_source"]
    text = json.dumps(body)
    assert KEY not in text and "example.invalid" not in text


def test_make_model_builds_a_chain_over_the_usable_providers_in_order(pfile, monkeypatch):
    from ogr.r2 import run as r2_run

    for k in ("UT_ALPHA_KEY", "UT_BETA_KEY", "UT_DELTA_KEY"):
        monkeypatch.setenv(k, KEY)
    monkeypatch.setenv("UT_BETA_URL", "https://beta.example.invalid/v1")
    model = r2_run.make_model(llm_providers.effective_config(RunConfig()))
    entries = model.chain.entries
    assert [e.name for e in entries] == ["alpha", "beta", "delta"]
    assert [e.model_id for e in entries] == ["alpha-model", "beta-model", "delta-model"]
    assert [e.tools for e in entries] == [True, False, True]


def test_an_empty_thinking_value_is_kept_and_an_absent_one_inherits(tmp_path, monkeypatch):
    """The cache key hashes `thinking`: `thinking: ""` must reach the config as the empty string."""
    path = tmp_path / "p.yaml"
    path.write_text("""
order: [one, two]
providers:
  one: {base_url: "https://one.example.invalid/v1", api_key_env: UT_ONE, model: m1, thinking: ""}
  two: {base_url: "https://two.example.invalid/v1", api_key_env: UT_ONE, model: m2}
""")
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(path))
    monkeypatch.setenv("UT_ONE", "k")
    one, two = llm_providers.resolve().specs
    cfg = RunConfig(llm_thinking="high")
    assert llm_providers.profile_config(cfg, one).llm_thinking == ""
    assert llm_providers.profile_config(cfg, two).llm_thinking == "high"
