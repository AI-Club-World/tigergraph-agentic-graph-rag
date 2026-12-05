"""Live mechanism switches: per-request overrides, pinned settings, recording, metrics refusal, workers."""

from __future__ import annotations

import contextvars
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from ogr.r2 import agent
from ogr.r2.features import (
    MECHANISM_DEFAULTS,
    MechanismError,
    effective_mechanisms,
    flag_default_on,
    mechanisms,
    parse_mechanisms,
    pinned_settings,
    setting,
)
from ogr.r2.metrics import MixedMechanisms, compute_set_metrics
from ogr.r2.output import AnswerRecord
from ogr.r2.probe import attach_name_index
from ogr.r2.run import run_questions
from ogr.r2.tools import TOOL_NAMES, TOOL_SPECS, active_specs, active_tool_names
from tests.r2.conftest import mini_corpus, mini_model  # noqa: F401  (fixtures)
from tests.r2.test_agent_core import CONFIG, FakeModel, call, finish, msg


def test_no_override_leaves_tools_and_specs_as_before(monkeypatch):
    monkeypatch.delenv("R2_TOOLSET", raising=False)
    assert active_tool_names() == TOOL_NAMES
    assert active_specs() == TOOL_SPECS


def test_concurrent_requests_see_only_their_own_switches(monkeypatch):
    monkeypatch.delenv("R2_TOOLSET", raising=False)
    barrier = threading.Barrier(2)
    seen: dict[str, dict] = {}

    def run(name: str, switches: dict[str, bool]) -> None:
        with mechanisms(switches):
            barrier.wait()  # both overrides are live at the same time
            seen[name] = {"tools": active_tool_names(), "probe": flag_default_on("R2_EMPTY_PROBE"),
                          "effective": effective_mechanisms()}
            barrier.wait()

    a = threading.Thread(target=run, args=("ablation", {"graph_off": True, "probe_hygiene": False}))
    b = threading.Thread(target=run, args=("default", {"graph_off": False, "probe_hygiene": True}))
    a.start()
    b.start()
    a.join()
    b.join()
    assert seen["ablation"]["tools"] == ["text_search", "read_document"]
    assert seen["ablation"]["probe"] is False
    assert seen["ablation"]["effective"] == {"probe_hygiene": False, "graph_off": True, "vector_search": False}
    assert seen["default"]["tools"] == TOOL_NAMES
    assert seen["default"]["probe"] is True
    assert seen["default"]["effective"] == {"probe_hygiene": True, "graph_off": False, "vector_search": False}


def test_switches_are_restored_after_the_block(monkeypatch):
    monkeypatch.setenv("R2_EMPTY_PROBE", "1")
    monkeypatch.setenv("R2_LOOP_HYGIENE", "1")
    before = effective_mechanisms()
    with mechanisms({"probe_hygiene": False}):
        assert effective_mechanisms()["probe_hygiene"] is False
    assert effective_mechanisms() == before


def test_unknown_names_and_bad_values_are_rejected():
    with pytest.raises(MechanismError, match="unknown mechanism"):
        with mechanisms({"R2_EMPTY_PROBE": False}):
            pass
    with pytest.raises(MechanismError, match="true or false"):
        with mechanisms({"graph_off": "yes"}):  # type: ignore[dict-item]
            pass
    with pytest.raises(MechanismError):
        parse_mechanisms("bogus=on")


def test_parse_mechanisms_cli_form():
    assert parse_mechanisms("probe_hygiene=on,graph_off=off") == {"probe_hygiene": True, "graph_off": False}
    assert parse_mechanisms("vector_search=on") == {"vector_search": True}
    assert parse_mechanisms("") == {}
    with pytest.raises(MechanismError, match="NAME=on|off"):
        parse_mechanisms("graph_off")


def test_replay_refuses_a_non_default_switch(monkeypatch):
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    with pytest.raises(MechanismError, match="replay"):
        with mechanisms({"graph_off": True}):
            pass
    with mechanisms({"probe_hygiene": True, "graph_off": False}):  # the defaults replay fine
        pass


def test_pinned_settings_ignore_later_environment_changes(monkeypatch):
    monkeypatch.setenv("R2_EMPTY_PROBE", "0")
    with pinned_settings():
        monkeypatch.setenv("R2_EMPTY_PROBE", "1")
        assert flag_default_on("R2_EMPTY_PROBE") is False
    assert flag_default_on("R2_EMPTY_PROBE") is True


def test_answer_records_and_traces_a_requested_switch(mini, mini_model, monkeypatch):  # noqa: F811
    monkeypatch.delenv("R2_TOOLSET", raising=False)
    model = FakeModel([
        msg(call("find_events", sport="Athletics")),
        msg(finish(answer="Ann Alpha", citations=[]), usage=(20, 2)),
    ])
    with mechanisms({"probe_hygiene": True, "graph_off": True}):
        rec = agent.answer_question("q-mech", "?", mini, model, CONFIG)
    assert rec.mechanisms == {"probe_hygiene": True, "graph_off": True, "vector_search": False}
    assert rec.to_dict()["mechanisms"] == {"probe_hygiene": True, "graph_off": True, "vector_search": False}
    notes = [s.get("note") or "" for s in rec.trace if s["tool"] == "mechanisms"]
    assert notes and "graph_off=on" in notes[0]
    assert "find_events" not in [s["tool"] for s in rec.trace]  # text-only: the graph tool is not offered


def test_environment_only_run_keeps_its_trace(mini, mini_model):  # noqa: F811
    model = FakeModel([msg(finish(answer="x", citations=[]), usage=(5, 1))])
    rec = agent.answer_question("q-env", "?", mini, model, CONFIG)
    assert rec.mechanisms == MECHANISM_DEFAULTS | {"probe_hygiene": False}  # tests run with the probe off
    assert all(s["tool"] != "mechanisms" for s in rec.trace)


def test_metrics_refuse_mixed_switch_sets():
    def rec(qid, switches):
        return AnswerRecord(qid=qid, status="answered", answer="a", mechanisms=switches,
                            trace=[{"step": 1, "tool": "llm_answer", "tigergraph": False, "ms": 1,
                                    "input_tokens": 1, "output_tokens": 1}], input_tokens=1, output_tokens=1)

    same = compute_set_metrics([rec("a", {"probe_hygiene": True, "graph_off": False}),
                                rec("b", {"probe_hygiene": True, "graph_off": False})], 1.0)
    assert same["mechanisms"] == {"probe_hygiene": True, "graph_off": False, "vector_search": False}
    with pytest.raises(MixedMechanisms):
        compute_set_metrics([rec("a", {"probe_hygiene": True, "graph_off": False}),
                             rec("b", {"probe_hygiene": True, "graph_off": True})], 1.0)


def test_worker_threads_carry_the_requests_switches(tmp_path, mini, mini_model):  # noqa: F811
    model = FakeModel([msg(finish(answer="one", citations=[]), usage=(5, 1)),
                       msg(finish(answer="two", citations=[]), usage=(5, 1))])
    questions = [{"qid": "w1", "question": "?"}, {"qid": "w2", "question": "?"}]
    out = tmp_path / "answers.jsonl"
    with mechanisms({"graph_off": True, "probe_hygiene": True}):
        run_questions(questions, out, mini, model, CONFIG, workers=2)
    rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert {r["qid"] for r in rows} == {"w1", "w2"}
    assert all(r["mechanisms"] == {"probe_hygiene": True, "graph_off": True, "vector_search": False} for r in rows)


def test_worker_copy_context_is_per_submission(monkeypatch):
    monkeypatch.delenv("R2_TOOLSET", raising=False)
    with mechanisms({"graph_off": True}), ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(contextvars.copy_context().run, active_tool_names) for _ in range(4)]
        assert all(f.result() == ["text_search", "read_document"] for f in futures)


def test_probe_index_is_attached_once_and_shared(tmp_path, mini_corpus):  # noqa: F811
    class Graph:
        pass

    a, b = Graph(), Graph()
    attach_name_index(a, mini_corpus)
    attach_name_index(b, mini_corpus)
    assert a.name_index is not None and a.name_index is b.name_index


def test_trace_step_only_when_the_effective_switches_leave_the_defaults(mini_model):  # noqa: F811
    from ogr.common.config import RunConfig
    from ogr.r2.agent import answer_question
    from ogr.r2.local_graph import LocalR2Graph

    def run(requested):
        with mechanisms(requested):
            return answer_question("q", "?", LocalR2Graph(mini_model), FakeModel([msg(finish(answer="x"))]),
                                   RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0))

    # naming the defaults (what the page sends with no change) adds no step: the trace equals the submitted one
    named = run({"probe_hygiene": True, "graph_off": False, "vector_search": False})
    assert all(s["tool"] != "mechanisms" for s in named.trace)
    assert named.mechanisms == MECHANISM_DEFAULTS
    # a non-default choice is traced
    off = run({"graph_off": True})
    assert any(s["tool"] == "mechanisms" for s in off.trace)


def test_api_defaults_are_the_features_defaults():
    import ogr.api.main as api_main

    assert api_main.R2_MECHANISM_DEFAULTS == MECHANISM_DEFAULTS
    assert set(api_main.R2MechanismName.__args__) == set(MECHANISM_DEFAULTS)  # type: ignore[attr-defined]


def test_frontend_defaults_copy_equals_the_backend_defaults():
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[3] / "frontend" / "src" / "r2Mechanisms.ts").read_text(encoding="utf-8")
    body = re.search(r"R2_MECHANISM_DEFAULTS: R2Mechanisms = \{([^}]*)\}", text).group(1)
    copy = {k.strip(): v.strip() == "true" for k, v in (p.split(":") for p in body.split(",") if p.strip())}
    assert copy == MECHANISM_DEFAULTS
