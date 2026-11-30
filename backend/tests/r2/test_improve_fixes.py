"""Unknown-as-zero, zero-streak on errors, status rewrite note, citation back-fill, step token cap."""

from __future__ import annotations

import json

import pytest

from tests.r2.conftest import event
from ogr.common.config import RunConfig
from ogr.r2.agent import answer_question, step_max_tokens
from ogr.r2.corpus_model import build_model
from ogr.r2.graph_backend import QueryResult
from ogr.r2.local_graph import LocalR2Graph
from ogr.r2.tools import ToolContext, run_tool
from ogr.r2.trace import TraceRecorder
from tests.r2.test_agent_core import FakeModel, call, finish, msg

CONFIG = RunConfig(llm_max_retries=2, llm_backoff_base_s=0.0)


@pytest.fixture()
def unknown_nations(tmp_path):
    """A pub-025-style set: the event with no recorded nations must not win a 'fewest' ranking."""
    rows = [
        event("A1", "Athletics", 2024, "Summer", "Men's hurdles"),  # nations unknown
        event("A2", "Athletics", 2024, "Summer", "Men's decathlon", nations=13),
        event("A3", "Athletics", 2024, "Summer", "Men's 10,000 metres", nations=15),
    ]
    path = tmp_path / "c.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return LocalR2Graph(build_model(path))


def test_unknown_nations_is_none_and_not_ranked(unknown_nations):
    rows = {r["doc_id"]: r for r in unknown_nations.find_events(sport="Athletics").rows}
    assert rows["A1"]["nations"] is None and rows["A2"]["nations"] == 13
    ctx = ToolContext()
    trace = TraceRecorder("q")
    first = json.loads(run_tool(unknown_nations, "find_events", {"sport": "Athletics"}, trace, ctx))
    out = json.loads(run_tool(unknown_nations, "rank_rows",
                              {"result_id": first["result_id"], "field": "nations", "order": "asc"},
                              trace, ctx))
    assert out["rows_without_field"] == 1
    assert out["rows"][0]["doc_id"] == "A2" and out["rows"][0]["nations"] == 13


def test_clean_keeps_zero_and_drops_empty_and_false():
    class G:
        def find_events(self, **kw):
            return QueryResult("q", kw, [{"doc_id": "D", "n": 0, "flag": False, "yes": True, "e": "",
                                          "none": None, "lst": [], "x": 5}], 1.0)

    row = json.loads(run_tool(G(), "find_events", {}, TraceRecorder("q")))["rows"][0]
    assert row == {"doc_id": "D", "n": 0, "yes": True, "x": 5}


def test_error_result_does_not_count_toward_zero_streak():
    class G:
        def find_events(self, **kw):
            return QueryResult("q", kw, [], 1.0, error="boom")

    ctx = ToolContext()
    for _ in range(4):
        out = json.loads(run_tool(G(), "find_events", {}, TraceRecorder("q"), ctx))
    assert ctx.zero_streak == 0 and "note" not in out and out["error"] == "boom"


def test_status_rewrite_is_traced(mini):
    rec = answer_question("q", "?", mini, FakeModel([msg(finish("answered", answer=""))]), CONFIG)
    assert rec.status == "not_in_corpus"
    assert [s for s in rec.trace if s["tool"] == "status_rewritten"]


def test_citation_backfill_uses_last_shown_result_capped(mini):
    model = FakeModel([msg(call("find_events", sport="athletics")), msg(finish(answer="Athletics metres events", citations=["nope"]))])
    rec = answer_question("q", "?", mini, model, CONFIG)
    assert 0 < len(rec.citations) <= 5
    assert [s for s in rec.trace if s["tool"] == "citations_backfilled"]
    again = answer_question("q", "?", mini, FakeModel([msg(call("find_events", sport="athletics")),
                                                       msg(finish(answer="Athletics metres events"))]),
                          CONFIG)
    assert again.citations == rec.citations  # deterministic


def test_no_backfill_for_not_in_corpus_or_valid_citations(mini):
    rec = answer_question("q", "?", mini, FakeModel([msg(call("find_events", sport="athletics")),
                                                     msg(finish("not_in_corpus", answer=None))]), CONFIG)
    assert rec.citations == []
    rec = answer_question("q", "?", mini, FakeModel([msg(call("find_events", sport="athletics")),
                                                     msg(finish(answer="a", citations=["E1"]))]), CONFIG)
    assert rec.citations == ["E1"] and not [s for s in rec.trace if s["tool"] == "citations_backfilled"]


def test_step_cap_env(monkeypatch):
    monkeypatch.delenv("R2_STEP_MAX_TOKENS", raising=False)
    assert step_max_tokens() == 0  # experimental, off by default
    monkeypatch.setenv("R2_STEP_MAX_TOKENS", "1500")
    assert step_max_tokens() == 1500
    monkeypatch.setenv("R2_STEP_MAX_TOKENS", "bad")
    assert step_max_tokens() == 0


def test_loop_binding_gets_cap_and_forced_finish_does_not(mini, monkeypatch):
    monkeypatch.setenv("R2_STEP_MAX_TOKENS", "1500")
    seen: list[dict] = []

    class M(FakeModel):
        def bind_tools(self, specs, tool_choice=None, **kw):
            seen.append(kw)
            return super().bind_tools(specs, tool_choice)

    model = M([msg(call("find_events", "a")), msg(finish(answer="done"))])
    answer_question("q", "?", mini, model, CONFIG, max_steps=1)
    assert seen[0] == {"max_tokens": 1500} and seen[-1] == {}


def test_default_loop_binding_has_no_cap(mini, monkeypatch):
    monkeypatch.delenv("R2_STEP_MAX_TOKENS", raising=False)
    seen: list[dict] = []

    class M(FakeModel):
        def bind_tools(self, specs, tool_choice=None, **kw):
            seen.append(kw)
            return super().bind_tools(specs, tool_choice)

    answer_question("q", "?", mini, M([msg(finish(answer="done"))]), CONFIG)
    assert seen == [{}]


def test_system_prompt_is_the_v5_text():
    from ogr.r2.agent import PROMPT_VERSION, SYSTEM_PROMPT

    assert PROMPT_VERSION == "r2-agent-v5"
    assert "Registered is not competed." in SYSTEM_PROMPT and "field names and labels" not in SYSTEM_PROMPT
