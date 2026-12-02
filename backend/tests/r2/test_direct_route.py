"""R2_DIRECT_ROUTE (experiment, off by default): the model chooses one direct lookup or the full agent."""

from __future__ import annotations

import pytest

from ogr.r2.agent import answer_question
from ogr.r2.direct_route import DIRECT_TOOLS, route_prompt
from ogr.r2.features import MECHANISM_DEFAULTS
from tests.r2.test_agent_core import CONFIG, FakeModel, call, finish, msg


def route(tool="find_events", **params):
    return msg(call("route", "r1", route="direct", tool=tool, params=params), usage=(600, 20))


def direct_answer(status="answered", confident=True, **kw):
    c = finish(status=status, **kw)
    c["args"]["confident"] = confident
    return msg(c, usage=(900, 40))


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("R2_DIRECT_ROUTE", "1")


def names(rec):
    return [s["tool"] for s in rec.trace]


def test_flag_off_is_the_normal_loop_with_no_router_call(mini, monkeypatch):
    monkeypatch.delenv("R2_DIRECT_ROUTE", raising=False)
    model = FakeModel([msg(call("find_events", sport="Athletics")), msg(finish(citations=["E1"]))])
    rec = answer_question("q", "Who won?", mini, model, CONFIG)
    assert names(rec) == ["plan", "find_events", "llm_step"]
    assert all("route" not in b[0] for b in model.bindings)
    assert len(model.sent[0]) == 2  # system prompt + question, as before


def test_direct_hit_takes_two_llm_calls_and_a_direct_route_step(mini, on):
    model = FakeModel([route(sport="Athletics", event_contains="800 metres"),
                       direct_answer(answer="Ann Alpha", citations=["E1"])])
    rec = answer_question("q", "Who won the women's 800 metres?", mini, model, CONFIG)
    assert names(rec) == ["route", "find_events", "direct_answer", "direct_route"]
    assert "stop_reason=direct_route" in rec.trace[-1]["note"]
    assert rec.status == "answered" and rec.answer == "Ann Alpha" and rec.citations == ["E1"]
    assert [b[1] for b in model.bindings][1:] == ["route", "finish"]  # first: the unused normal binding
    assert "confident" not in rec.to_dict()["explanation"]
    answer_sent = model.sent[1]
    assert len(answer_sent) == 2 and "find_events" in answer_sent[1].content  # compact: no history


def test_router_choosing_the_agent_runs_the_normal_loop(mini, on):
    model = FakeModel([msg(call("route", "r1", route="agent"), usage=(600, 10)),
                       msg(call("find_events", sport="Athletics")), msg(finish(citations=["E1"]))])
    rec = answer_question("q", "q", mini, model, CONFIG)
    assert names(rec) == ["route", "direct_route", "plan", "find_events", "llm_step"]
    assert rec.trace[1]["note"] == "router chose the full agent"


def test_empty_result_escalates_with_the_evidence_carried_over(mini, on):
    model = FakeModel([route(sport="Nonexistent"), msg(call("find_events", "c9", sport="Athletics")),
                       msg(finish(citations=["E1"]))])
    rec = answer_question("q", "q", mini, model, CONFIG)
    assert names(rec)[:3] == ["route", "find_events", "direct_route"]
    assert "empty result" in rec.trace[2]["note"]
    carried = model.sent[1]  # the first full-agent call sees the failed lookup as history
    assert any(getattr(m, "tool_calls", None) for m in carried)
    assert rec.status == "answered"


@pytest.mark.parametrize("confident,status", [(False, "answered"), (True, "partial"), (True, "not_in_corpus")])
def test_unconfident_or_non_answered_direct_answer_escalates(mini, on, confident, status):
    model = FakeModel([route(sport="Athletics"), direct_answer(status=status, confident=confident, answer="x"),
                       msg(finish(citations=["E1"]))])
    rec = answer_question("q", "q", mini, model, CONFIG)
    assert "escalated" in next(s["note"] for s in rec.trace if s["tool"] == "direct_route")
    assert rec.trace[-1]["tool"] == "plan" or rec.trace[-1]["tool"] == "llm_step"


def test_router_failure_or_unknown_tool_falls_back_to_the_agent(mini, on):
    model = FakeModel([RuntimeError("down")] + [msg(finish(citations=["E1"]))])
    rec = answer_question("q", "q", mini, model, CONFIG)
    assert rec.status == "answered" and "declined" in rec.trace[0]["note"]
    model = FakeModel([msg(call("route", "r1", route="direct", tool="read_document", params={}), usage=(1, 1)),
                       msg(finish(citations=["E1"]))])
    rec = answer_question("q", "q", mini, model, CONFIG)
    assert rec.trace[1]["note"] == "router chose the full agent"


def test_replay_keeps_the_default_path(mini, on, monkeypatch, tmp_path):
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    monkeypatch.setenv("R2_LLM_CACHE_FILE", str(tmp_path / "none.jsonl"))
    from ogr.r2 import direct_route

    assert direct_route.enabled() is False


def test_non_default_switches_never_take_the_route(mini, on):
    from ogr.r2.features import mechanisms

    model = FakeModel([msg(finish(citations=["E1"]))])
    with mechanisms({"graph_off": True}):
        rec = answer_question("q", "q", mini, model, CONFIG)
    assert "route" not in names(rec) and MECHANISM_DEFAULTS["graph_off"] is False


def test_router_prompt_has_names_and_signatures_but_no_question_rules():
    text = route_prompt()
    for tool in DIRECT_TOOLS:
        assert f"- {tool}(" in text
    assert "read_document" not in text and "text_search" not in text
