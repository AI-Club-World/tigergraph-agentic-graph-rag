"""LLM record/replay cache: record then replay, strict miss, stable key, default off writes nothing."""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import HumanMessage

from ogr.common.config import RunConfig
from ogr.r2 import llm_cache
from ogr.r2.agent import _call, answer_question
from ogr.r2.metrics import compute_set_metrics
from ogr.r2.output import validate
from ogr.r2.trace import TraceRecorder
from tests.r2.test_agent_core import FakeModel, call, finish, msg

CONFIG = RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0)


def script():
    return [msg(call("find_events", sport="athletics"), usage=(120, 12)),
            msg(finish(answer="Athletics metres events", citations=["E1"]), usage=(220, 33))]


def stable(rec):
    """The record minus what legitimately differs between a live run and a replay."""
    d = rec.to_dict()
    d.pop("latency_ms")
    d["trace"] = [{k: v for k, v in s.items() if k not in ("ms", "cache", "note")} for s in d["trace"]]
    return d


@pytest.fixture()
def cache_env(monkeypatch, tmp_path):
    path = tmp_path / "llm_cache.jsonl"
    monkeypatch.setenv("R2_LLM_CACHE_FILE", str(path))
    monkeypatch.delenv("R2_LLM_CACHE_STRICT", raising=False)
    monkeypatch.setattr(llm_cache, "_CACHES", {})
    return path


def test_record_then_replay_gives_an_identical_record(mini, monkeypatch, cache_env):
    monkeypatch.setenv("R2_LLM_CACHE", "record")
    live = answer_question("q", "Which events?", mini, FakeModel(script()), CONFIG)
    assert cache_env.exists() and len(cache_env.read_text().splitlines()) == 2
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    monkeypatch.setattr(llm_cache, "_CACHES", {})
    dead = FakeModel([])  # any live call would raise IndexError: replay must not call the model
    replayed = answer_question("q", "Which events?", mini, dead, CONFIG)
    assert replayed.error is None and stable(replayed) == stable(live)
    assert (replayed.input_tokens, replayed.output_tokens) == (live.input_tokens, live.output_tokens) == (340, 45)
    llm_steps = [s for s in replayed.trace if "input_tokens" in s]
    assert [s["cache"] for s in llm_steps] == ["hit", "hit"]
    assert all("replayed" in s["note"] for s in llm_steps) and validate(replayed)[0] == []
    assert compute_set_metrics([replayed], 1.0)["llm_cache"] == {"hits": 2, "misses": 0}
    assert "llm_cache" not in compute_set_metrics([live], 1.0)


def test_replay_miss_calls_live_and_is_marked(mini, monkeypatch, cache_env):
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    rec = answer_question("q", "unseen question", mini, FakeModel(script()), CONFIG)
    assert rec.error is None
    assert [s["cache"] for s in rec.trace if "input_tokens" in s] == ["miss", "miss"]
    assert not cache_env.exists()  # replay never writes
    assert compute_set_metrics([rec], 1.0)["llm_cache"] == {"hits": 0, "misses": 2}


def test_strict_miss_is_an_error(mini, monkeypatch, cache_env):
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    monkeypatch.setenv("R2_LLM_CACHE_STRICT", "1")
    with pytest.raises(llm_cache.LLMCacheMiss):
        _call(FakeModel(script()), [HumanMessage(content="x")], TraceRecorder("q"), CONFIG, "plan")
    rec = answer_question("q", "unseen", mini, FakeModel(script()), CONFIG)
    assert rec.error and "LLMCacheMiss" in rec.error


def test_key_is_stable_under_dict_key_order_and_sensitive_to_content():
    m1 = [HumanMessage(content="hi")]
    a = llm_cache.make_key(m1, {"tools": [{"b": 1, "a": 2}], "tool_choice": None}, "m", {"t": 0, "s": None})
    b = llm_cache.make_key(m1, {"tool_choice": None, "tools": [{"a": 2, "b": 1}]}, "m", {"s": None, "t": 0})
    assert a == b and len(a) == 64
    assert a != llm_cache.make_key([HumanMessage(content="hi!")], {"tools": [{"b": 1, "a": 2}],
                                                                   "tool_choice": None}, "m", {"t": 0, "s": None})
    assert a != llm_cache.make_key(m1, {"tools": [{"b": 1, "a": 2}], "tool_choice": None}, "other",
                                   {"t": 0, "s": None})


def test_default_off_writes_no_file_and_marks_steps_off(mini, monkeypatch, cache_env):
    monkeypatch.delenv("R2_LLM_CACHE", raising=False)
    rec = answer_question("q", "Which events?", mini, FakeModel(script()), CONFIG)
    assert not cache_env.exists() and llm_cache.get_cache() is None
    assert [s["cache"] for s in rec.trace if "input_tokens" in s] == ["off", "off"]
    assert "llm_cache" not in compute_set_metrics([rec], 1.0)


def test_cache_file_is_append_only_jsonl_with_usage(mini, monkeypatch, cache_env):
    monkeypatch.setenv("R2_LLM_CACHE", "record")
    answer_question("q", "Which events?", mini, FakeModel(script()), CONFIG)
    rows = [json.loads(x) for x in cache_env.read_text().splitlines()]
    assert {"key", "content", "tool_calls", "usage", "served_by"} <= set(rows[0])
    assert rows[0]["usage"] == {"input": 120, "output": 12}
