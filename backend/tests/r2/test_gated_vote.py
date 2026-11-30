"""R2_GATED_VOTE: resample the finish turn when gated (default off). Uses the scripted FakeModel."""

from __future__ import annotations

import pytest

from ogr.r2.agent import answer_question
from ogr.r2.features import gated_vote, majority_index, vote_enabled, vote_gate_reason, vote_temperature
from ogr.r2.trace import TraceRecorder
from tests.r2.test_agent_core import CONFIG, FakeModel, call, finish, msg


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("R2_GATED_VOTE", raising=False)
    monkeypatch.delenv("R2_VOTE_TEMPERATURE", raising=False)


def _steps(rec, tool):
    return [s for s in rec.trace if s.get("tool") == tool]


def _rows(*pairs):
    return {"S1": [{"doc_id": f"d{i}", "authority": a, "events": [e]} for i, (a, e) in enumerate(pairs)]}


def test_gate_is_off_by_default(mini, monkeypatch):
    assert vote_enabled() is False
    model = FakeModel([msg(finish(status="partial", answer="x", cid="f1"))])
    rec = answer_question("q", "Who?", mini, model, CONFIG)
    assert rec.status == "partial"
    assert _steps(rec, "gated_vote") == [] and _steps(rec, "llm_vote") == []
    assert model.script == []  # exactly one finish call, nothing resampled

    monkeypatch.setenv("R2_GATED_VOTE", "0")
    assert vote_enabled() is False


def test_temperature_default_and_override(monkeypatch):
    assert vote_temperature() == 0.7
    monkeypatch.setenv("R2_VOTE_TEMPERATURE", "0.9")
    assert vote_temperature() == 0.9
    monkeypatch.setenv("R2_VOTE_TEMPERATURE", "warm")
    assert vote_temperature() == 0.7


@pytest.mark.parametrize("status,results,expected", [
    ("answered", {}, None),
    ("partial", {}, "status=partial"),
    ("not_in_corpus", {}, "status=not_in_corpus"),
    ("answered", _rows(("official", "E1"), ("secondary", "E1")), "authority_conflict"),
    ("answered", _rows(("official", "E1"), ("official", "E1")), None),
    ("answered", _rows(("official", "E1"), ("secondary", "E2")), None),
])
def test_gate_conditions(status, results, expected):
    assert vote_gate_reason({"status": status}, results) == expected


def test_answered_without_source_rows_is_not_gated():
    assert vote_gate_reason({"status": "ANSWERED "}, {"x": [{"foo": 1}]}) is None


def test_agreement_means_no_third_call(mini, monkeypatch):
    monkeypatch.setenv("R2_GATED_VOTE", "1")
    model = FakeModel([
        msg(finish(status="partial", answer="first", cid="f1"), usage=(100, 10)),
        msg(finish(status="partial", answer="second", cid="f2"), usage=(50, 5)),
        msg(finish(status="answered", answer="never", cid="f3")),
    ])
    rec = answer_question("q", "Who?", mini, model, CONFIG)
    assert rec.answer == "first"
    assert len(model.script) == 1  # the third scripted reply was never requested
    assert len(_steps(rec, "llm_vote")) == 1
    assert _steps(rec, "gated_vote")[0]["note"].endswith("chosen=partial (sample 1)")


def test_majority_selects_the_matching_sample(mini, monkeypatch):
    monkeypatch.setenv("R2_GATED_VOTE", "1")
    model = FakeModel([
        msg(finish(status="partial", answer="first", cid="f1")),
        msg(finish(status="answered", answer="second", cid="f2")),
        msg(finish(status="answered", answer="third", cid="f3")),
    ])
    rec = answer_question("q", "Who?", mini, model, CONFIG)
    assert rec.status == "answered"
    assert rec.answer == "second"  # the first sample with the majority status, its full finish
    assert len(_steps(rec, "llm_vote")) == 2
    assert "chosen=answered (sample 2)" in _steps(rec, "gated_vote")[0]["note"]


def test_all_differ_keeps_the_first(mini, monkeypatch):
    monkeypatch.setenv("R2_GATED_VOTE", "1")
    model = FakeModel([
        msg(finish(status="partial", answer="first", explanation="keep me", cid="f1")),
        msg(finish(status="answered", answer="second", cid="f2")),
        msg(finish(status="not_in_corpus", cid="f3")),
    ])
    rec = answer_question("q", "Who?", mini, model, CONFIG)
    assert rec.status == "partial"
    assert rec.answer == "first"
    assert rec.explanation == "keep me"
    assert "chosen=partial (sample 1)" in _steps(rec, "gated_vote")[0]["note"]


def test_vote_resamples_from_the_same_messages_at_temperature(mini, monkeypatch):
    monkeypatch.setenv("R2_GATED_VOTE", "1")
    monkeypatch.setenv("R2_VOTE_TEMPERATURE", "0.7")
    model = FakeModel([
        msg(call("find_events", sport="Athletics", event_contains="800 metres"), usage=(10, 1)),
        msg(finish(status="partial", answer="a", cid="f1"), usage=(10, 1)),
        msg(finish(status="partial", answer="a", cid="f2"), usage=(10, 1)),
    ])
    rec = answer_question("q", "Who?", mini, model, CONFIG)
    first_sent, vote_sent = model.sent[1], model.sent[2]
    assert vote_sent[:len(first_sent)] == first_sent  # same base messages
    assert model.bindings[-1] == (["finish"], "finish")
    assert len(_steps(rec, "llm_vote")) == 1


def test_token_accounting_counts_every_vote_call(mini, monkeypatch):
    monkeypatch.setenv("R2_GATED_VOTE", "1")
    model = FakeModel([
        msg(finish(status="partial", answer="a", cid="f1"), usage=(100, 10)),
        msg(finish(status="answered", answer="b", cid="f2"), usage=(200, 20)),
        msg(finish(status="answered", answer="c", cid="f3"), usage=(300, 30)),
    ])
    rec = answer_question("q", "Who?", mini, model, CONFIG)
    llm = [s for s in rec.trace if "input_tokens" in s]
    assert [s["tool"] for s in llm] == ["plan", "llm_vote", "llm_vote"]
    assert rec.input_tokens == sum(s["input_tokens"] for s in llm) == 600
    assert rec.output_tokens == sum(s["output_tokens"] for s in llm) == 60
    gate = _steps(rec, "gated_vote")[0]
    assert "input_tokens" not in gate  # the decision step carries no tokens of its own


def test_majority_index_helper():
    assert majority_index(["partial", "answered", "answered"]) == 1
    assert majority_index(["answered", "partial", "answered"]) == 0
    assert majority_index(["answered", "partial", "not_in_corpus"]) == 0


def test_gated_vote_helper_uses_the_callable_and_keeps_first_on_agreement():
    trace = TraceRecorder("q")
    first = {"status": "partial", "answer": "a"}
    calls = []

    def sample(messages):
        calls.append(messages)
        return {"status": "partial", "answer": "b"}

    assert gated_vote(first, ["base"], sample, {}, trace) is first
    assert calls == [["base"]]
