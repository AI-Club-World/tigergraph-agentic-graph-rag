"""A non-JSON TigerGraph reply (e.g. a paused Savanna workspace) is a tool error, never zero rows."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from ogr.common.config import RunConfig
from ogr.graph.client import NON_JSON_MESSAGE, TigerGraphClient
from ogr.r2.graph_backend import TigerGraphR2
from ogr.r2.querylog import QueryLog
from ogr.r2.tools import ToolContext, run_tool
from ogr.r2.trace import TraceRecorder

HTML = "<!DOCTYPE html><html><body>Workspace is paused</body></html>"


def _client(result=None, error=None) -> TigerGraphClient:
    conn = MagicMock()
    if error is not None:
        conn.runInstalledQuery.side_effect = error
    else:
        conn.runInstalledQuery.return_value = result
    return TigerGraphClient(config=RunConfig(), conn=conn)


@pytest.mark.parametrize("make", [
    lambda: _client(result=HTML),
    lambda: _client(error=json.JSONDecodeError("Expecting value", HTML, 0)),
    lambda: _client(error=RuntimeError(HTML)),
])
def test_client_records_the_clear_message(make):
    client = make()
    assert client._run_query("r2_find_events", {}) == []
    [err] = client.drain_errors()
    assert NON_JSON_MESSAGE in err and "<html" not in err.lower()


def test_ordinary_failure_keeps_its_own_message():
    client = _client(error=RuntimeError("connection reset"))
    client._run_query("q", {})
    assert client.drain_errors() == ["q: connection reset"]


def test_r2_tool_reports_an_error_not_zero_rows(tmp_path):
    graph = TigerGraphR2(_client(result=HTML))
    with pytest.raises(RuntimeError, match="non-JSON"):
        graph.find_events(sport="athletics")
    trace = TraceRecorder("q", QueryLog(tmp_path / "log.jsonl", run_id="t"))
    ctx = ToolContext()
    out = json.loads(run_tool(graph, "find_events", {"sport": "athletics"}, trace, ctx))
    assert "non-JSON" in out["error"] and "rows" not in out
    [step] = trace.to_list()
    assert step["tigergraph"] is True and "error" in step["note"] and ctx.zero_streak == 0
    logged = json.loads((tmp_path / "log.jsonl").read_text().splitlines()[0])
    assert logged["ok"] is False and "non-JSON" in logged["error"]
