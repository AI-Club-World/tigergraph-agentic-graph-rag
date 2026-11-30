"""R2_EMPTY_PROBE and R2_LOOP_HYGIENE default to ON in code (independent of .env); 0 turns each off, and with
both off the tool results and prompt equal the previous submission behaviour."""

from __future__ import annotations

import json

import pytest

from ogr.r2 import agent, tools
from ogr.r2.features import flag_default_on
from ogr.r2.probe import attach_name_index
from ogr.r2.tools import ToolContext, run_tool
from ogr.r2.trace import TraceRecorder

NAMES = ("R2_EMPTY_PROBE", "R2_LOOP_HYGIENE")


@pytest.mark.parametrize("name", NAMES)
def test_default_is_on_when_unset_or_empty(monkeypatch, name):
    monkeypatch.delenv(name, raising=False)
    assert flag_default_on(name)
    monkeypatch.setenv(name, "")
    assert flag_default_on(name)
    monkeypatch.setenv(name, "1")
    assert flag_default_on(name)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("value", ["0", "false", "No", "OFF"])
def test_zero_turns_it_off(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    assert not flag_default_on(name)


def test_defaults_on_in_the_agent_tools(mini, monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    mini.name_index = None
    attach_name_index(mini)
    assert mini.name_index is not None  # probe active
    trace, ctx = TraceRecorder("q"), ToolContext()
    out = json.loads(run_tool(mini, "find_events", {"event_contains": "Womans 800 metres"}, trace, ctx))
    assert out["note"].startswith("No rows. Closest stored values: ") and ctx.probes_fired == 1
    run_tool(mini, "find_events", {"sport": "Judo"}, trace, ctx)
    again = run_tool(mini, "find_events", {"sport": "Judo"}, trace, ctx)
    assert "already made this exact call" in again and ctx.duplicates_refused == 1


def test_both_off_equals_the_submission_behaviour(mini, monkeypatch):
    for name in NAMES:
        monkeypatch.setenv(name, "0")
    mini.name_index = None
    attach_name_index(mini)
    assert mini.name_index is not None  # always attached; the flag decides whether a probe runs
    trace, ctx = TraceRecorder("q"), ToolContext()
    out = json.loads(run_tool(mini, "find_events", {"event_contains": "Womans 800 metres"}, trace, ctx))
    assert out["total_rows"] == 0 and "Closest" not in json.dumps(out) and "note" not in out
    first = json.loads(run_tool(mini, "find_events", {"sport": "Judo"}, trace, ctx))
    second = json.loads(run_tool(mini, "find_events", {"sport": "Judo"}, trace, ctx))
    assert {**second, "result_id": ""} == {**first, "result_id": ""}  # the repeat runs again, same rows
    assert ctx.duplicates_refused == 0 and ctx.probes_fired == 0
    # neither mechanism touches the prompt or the tool specs
    assert "probe" not in agent.SYSTEM_PROMPT.lower() and "hygiene" not in agent.SYSTEM_PROMPT.lower()
    assert [s["function"]["name"] for s in tools.active_specs()] == tools.active_tool_names()
