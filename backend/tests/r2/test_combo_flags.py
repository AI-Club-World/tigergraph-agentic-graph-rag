"""Every experimental mechanism is behind its own env flag, all default off; with all off the system
prompt and the tool specs equal the submission code (be2c639, golden files in tests/r2/golden)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ogr.common.config import RunConfig
from ogr.r2 import agent, tools
from ogr.r2.agent import answer_question
from ogr.r2.graph_backend import QueryResult
from ogr.r2.tools import ToolContext, run_tool
from ogr.r2.trace import TraceRecorder
from tests.r2.test_agent_core import FakeModel, call, finish, msg

GOLDEN = Path(__file__).parent / "golden"
CONFIG = RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0)

# Every experimental flag, all off by default (R2_STEP_MAX_TOKENS is numeric: 0 = off).
FLAGS = (
    "R2_CANONICAL_ORDER", "R2_CITATION_FILTER", "R2_SOURCE_RESOLUTION", "R2_COUNT_ROWS",
    "R2_NO_NEW_EVIDENCE_STOP", "R2_STATUS_VERIFY", "R2_AUTHORITY_ORDER", "R2_NGRAM_INDEX",
    "R2_PROMPT_SHAPE", "R2_PROMPT_REGISTERED_V6", "R2_EMPTY_PROBE", "R2_LOOP_HYGIENE", "R2_GATED_VOTE",
    "R2_SEMANTIC_SEARCH",
)


@pytest.fixture(autouse=True)
def _all_off(monkeypatch):
    for name in (*FLAGS, "R2_STEP_MAX_TOKENS", "R2_TOOLSET", "R2_GATED_VOTE", "R2_SEMANTIC_SEARCH"):
        monkeypatch.delenv(name, raising=False)


def _specs():
    return {"tool_names": tools.active_tool_names(), "specs": tools.active_specs(),
            "finish": tools.FINISH_SPEC}


def test_all_off_prompt_and_tool_specs_equal_the_base():
    assert agent.system_prompt() == (GOLDEN / "base_system_prompt.txt").read_text()
    base = json.loads((GOLDEN / "base_tool_specs.json").read_text())
    assert json.loads(json.dumps(_specs(), sort_keys=True)) == base
    assert agent.PROMPT_VERSION == "r2-agent-v5"
    assert agent.step_max_tokens() == 0


def test_all_flags_are_listed_in_env_example_as_off():
    text = (Path(__file__).parents[3] / ".env.example").read_text()
    section = text[text.index("experimental (off by default)"):]
    for name in FLAGS:
        assert f"# {name}=" in text, name
    for name in ("R2_CANONICAL_ORDER", "R2_CITATION_FILTER", "R2_PROMPT_SHAPE", "R2_PROMPT_REGISTERED_V6"):
        assert f"# {name}=0" in section


# --- R2_CANONICAL_ORDER -------------------------------------------------------------

class _G:
    def __init__(self, rows):
        self.rows = rows

    def __getattr__(self, name):
        return lambda **kw: QueryResult(name, kw, self.rows, 1.0)


def _athlete_rows(order):
    return [{"year": 2016, "event": "E", "medal": "gold", "doc_id": d} for d in order]


def _run(order):
    return run_tool(_G(_athlete_rows(order)), "athlete_medals", {"name": "x"}, TraceRecorder("q"),
                    ToolContext())


def test_canonical_order_off_keeps_arrival_order(monkeypatch):
    assert _run("cab") != _run("abc")


def test_canonical_order_on_ignores_arrival_order(monkeypatch):
    monkeypatch.setenv("R2_CANONICAL_ORDER", "1")
    assert _run("cab") == _run("abc") == _run("bca")


# --- R2_CITATION_FILTER -------------------------------------------------------------

def _cite(mini):
    return answer_question("q", "?", mini, FakeModel([
        msg(call("find_events")),
        msg(finish(answer="Women's 800 metres in 2012", citations=["E1", "J1"])),
    ]), CONFIG)


def test_citation_filter_off_keeps_every_valid_citation(mini):
    rec = _cite(mini)
    assert rec.citations == ["E1", "J1"]
    assert not [s for s in rec.trace if s["tool"] == "citations_filtered"]


def test_citation_filter_on_drops_unsupported(mini, monkeypatch):
    monkeypatch.setenv("R2_CITATION_FILTER", "1")
    assert _cite(mini).citations == ["E1"]


# --- R2_SOURCE_RESOLUTION -----------------------------------------------------------

def test_source_resolution_tool_only_when_flagged(monkeypatch):
    assert "resolve_source_records" not in tools.active_tool_names()
    assert "resolve_source_records" not in [s["function"]["name"] for s in tools.active_specs()]
    monkeypatch.setenv("R2_SOURCE_RESOLUTION", "1")
    assert "resolve_source_records" in tools.active_tool_names()
    assert "resolve_source_records" in [s["function"]["name"] for s in tools.active_specs()]


def test_source_resolution_build_is_gated(monkeypatch):
    from ogr.r2.build import source_resolution_enabled

    assert not source_resolution_enabled()
    monkeypatch.setenv("R2_SOURCE_RESOLUTION", "1")
    assert source_resolution_enabled()


# --- prompt flags -------------------------------------------------------------------

def test_prompt_shape_flag(monkeypatch):
    base = agent.system_prompt()
    monkeypatch.setenv("R2_PROMPT_SHAPE", "1")
    on = agent.system_prompt()
    assert on != base and agent.SHAPE_V6 in on and "field names and labels" not in base
    assert on.replace(agent.SHAPE_V6, agent.SHAPE_V5) == base


def test_prompt_registered_v6_flag(monkeypatch):
    base = agent.system_prompt()
    monkeypatch.setenv("R2_PROMPT_REGISTERED_V6", "1")
    on = agent.system_prompt()
    assert agent.REGISTERED_V6 in on and agent.REGISTERED_V5 not in on
    assert on.replace(agent.REGISTERED_V6, agent.REGISTERED_V5) == base


def test_both_prompt_flags_compose(monkeypatch):
    monkeypatch.setenv("R2_PROMPT_SHAPE", "1")
    monkeypatch.setenv("R2_PROMPT_REGISTERED_V6", "1")
    on = agent.system_prompt()
    assert agent.SHAPE_V6 in on and agent.REGISTERED_V6 in on


# --- R2_STEP_MAX_TOKENS, count_rows and the other flags ------------------------------

def test_step_max_tokens_default_off_and_settable(monkeypatch):
    assert agent.step_max_tokens() == 0
    monkeypatch.setenv("R2_STEP_MAX_TOKENS", "1200")
    assert agent.step_max_tokens() == 1200


def test_count_rows_flag_adds_tool_and_prompt_rule(monkeypatch):
    monkeypatch.setenv("R2_COUNT_ROWS", "1")
    assert "count_rows" in tools.active_tool_names()
    assert agent.COUNT_ROWS_PROMPT in agent.system_prompt()


def test_semantic_search_modes(monkeypatch):
    assert "semantic_search" not in tools.active_tool_names()
    monkeypatch.setenv("R2_SEMANTIC_SEARCH", "fallback")  # retry only: no extra tool offered
    assert "semantic_search" not in tools.active_tool_names()
    monkeypatch.setenv("R2_SEMANTIC_SEARCH", "tool")
    assert "semantic_search" in tools.active_tool_names()
    assert "semantic_search" in [s["function"]["name"] for s in tools.active_specs()]


def test_all_flags_on_still_builds_prompt_and_specs(monkeypatch):
    for name in FLAGS:
        monkeypatch.setenv(name, "tool" if name == "R2_SEMANTIC_SEARCH" else "1")
    assert agent.system_prompt() and tools.active_specs()
    names = tools.active_tool_names()
    assert "count_rows" in names and "resolve_source_records" in names
