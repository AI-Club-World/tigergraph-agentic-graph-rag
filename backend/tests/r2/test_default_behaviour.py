"""The default prompt and tool specs equal those of the submission commit 861cbf1 (golden files), so the
removal of the rejected experimental mechanisms changed nothing the model sees."""

from __future__ import annotations

import json
from pathlib import Path

from ogr.r2 import agent, tools

GOLDEN = Path(__file__).parent / "golden"


def test_default_prompt_equals_the_submission_prompt():
    assert agent.SYSTEM_PROMPT == (GOLDEN / "base_system_prompt.txt").read_text()
    assert agent.PROMPT_VERSION == "r2-agent-v5"


def test_default_tool_specs_equal_the_submission_specs():
    base = json.loads((GOLDEN / "base_tool_specs.json").read_text())
    now = {"tool_names": tools.active_tool_names(), "specs": tools.active_specs(), "finish": tools.FINISH_SPEC}
    assert json.loads(json.dumps(now, sort_keys=True)) == base


def test_removed_tool_is_unknown():
    from ogr.r2.trace import TraceRecorder

    out = json.loads(tools.run_tool(None, "count_rows", {"field": "x"}, TraceRecorder("q")))
    assert out["error"] == "unknown tool count_rows"
