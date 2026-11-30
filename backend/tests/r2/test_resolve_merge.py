"""resolve_source_records with canonical order, the citation filter and the LLM cache."""

from __future__ import annotations

import json
import random

import pytest

from ogr.common.config import RunConfig
from ogr.r2 import llm_cache
from ogr.r2.agent import answer_question
from ogr.r2.graph_backend import QueryResult
from ogr.r2.tools import ToolContext, canonical_rows, run_tool
from ogr.r2.trace import TraceRecorder
from tests.r2.test_agent_core import FakeModel, call, finish, msg


@pytest.fixture(autouse=True)
def _mechanisms_on(monkeypatch):
    """These tests exercise the mechanisms themselves, which are off by default."""
    monkeypatch.setenv("R2_CANONICAL_ORDER", "1")
    monkeypatch.setenv("R2_CITATION_FILTER", "1")
    monkeypatch.setenv("R2_SOURCE_RESOLUTION", "1")


CONFIG = RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0)


def _rows():
    def r(doc_id, authority, eff, resolved=False, events=("b", "a")):
        row = {"doc_id": doc_id, "authority": authority, "effective_at": eff, "title": doc_id,
               "events": list(events), "contradicts": ["y", "x"], "superseded_by": []}
        if resolved:
            row["resolved"] = True
            row["supersedes"] = ["q", "p"]
        return row
    return [r("R", "official", "2028-07-02T09:00:00-07:00", True),
            r("S1", "official", "2028-07-01T09:00:00-07:00"),
            r("S2", "secondary", "2028-07-03T09:00:00-07:00"),
            r("S3", "secondary", "2028-07-03T09:00:00-07:00"),
            r("S4", "unreliable", "2028-07-04T09:00:00-07:00")]


def test_resolved_first_then_resolution_order_and_set_fields_sorted():
    rows = canonical_rows("resolve_source_records", list(reversed(_rows())))
    assert [r["doc_id"] for r in rows] == ["R", "S1", "S2", "S3", "S4"]
    assert rows[0]["supersedes"] == ["p", "q"] and rows[0]["events"] == ["a", "b"]
    assert rows[1]["contradicts"] == ["x", "y"]


def test_shuffled_resolve_rows_give_identical_compact_output(monkeypatch):
    monkeypatch.setenv("R2_SOURCE_RESOLUTION", "1")
    class G:
        def __init__(self, rows):
            self.rows = rows

        def resolve_source_records(self, **kw):
            return QueryResult("r2_event_resolution", kw, self.rows, 1.0)

    out = set()
    for seed in range(6):
        rows = _rows()
        random.Random(seed).shuffle(rows)
        out.add(run_tool(G(rows), "resolve_source_records", {"event_contains": "x"}, TraceRecorder("q"),
                         ToolContext()))
    assert len(out) == 1
    assert json.loads(out.pop())["rows"][0]["doc_id"] == "R"


def test_resolve_rows_feed_the_citation_filter_and_the_cache(mini, monkeypatch, tmp_path):
    monkeypatch.setenv("R2_SOURCE_RESOLUTION", "1")
    monkeypatch.setenv("R2_LLM_CACHE_FILE", str(tmp_path / "c.jsonl"))
    monkeypatch.setattr(llm_cache, "_CACHES", {})
    seen = answer_question("q", "?", mini, FakeModel([msg(call("resolve_source_records",
                                                              event_contains="women's individual"))
                                                      ] + [msg(finish(answer="x"))]), CONFIG)
    assert seen.error is None
    ids = [s for s in seen.trace if s["tool"] == "resolve_source_records"]
    assert ids and ids[0]["tigergraph"] is False  # local graph in tests
    ctx = ToolContext()
    out = json.loads(run_tool(mini, "resolve_source_records", {"event_contains": "women's individual"},
                              TraceRecorder("q"), ctx))
    shown = [r["doc_id"] for r in out["rows"]]
    assert shown and set(shown) <= set(ctx.doc_text)  # the filter can judge every shown record
    answer = f"{out['rows'][0].get('title', '')} {out['rows'][0].get('text', '')[:60]}"
    monkeypatch.setenv("R2_LLM_CACHE", "record")
    script = lambda: [msg(call("resolve_source_records", event_contains="women's individual")),  # noqa: E731
                      msg(finish(answer=answer, citations=shown[:1]))]
    live = answer_question("q", "Which record?", mini, FakeModel(script()), CONFIG)
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    monkeypatch.setenv("R2_LLM_CACHE_STRICT", "1")
    monkeypatch.setattr(llm_cache, "_CACHES", {})
    replay = answer_question("q", "Which record?", mini, FakeModel([]), CONFIG)
    assert replay.error is None and replay.answer == live.answer and replay.citations == live.citations
    assert live.citations == shown[:1]
