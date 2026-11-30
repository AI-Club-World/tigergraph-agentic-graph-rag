"""Canonical tool-result order and the citation-support filter."""

from __future__ import annotations

import json
import random

import pytest

from ogr.common.config import RunConfig
from ogr.r2.agent import answer_question
from ogr.r2.citations import filter_citations, tokens
from ogr.r2.graph_backend import QueryResult
from ogr.r2.tools import _ORDER_KEYS, ToolContext, canonical_rows, run_tool
from ogr.r2.trace import TraceRecorder
from tests.r2.test_agent_core import FakeModel, call, finish, msg


@pytest.fixture(autouse=True)
def _mechanisms_on(monkeypatch):
    """These tests exercise the mechanisms themselves, which are off by default."""
    monkeypatch.setenv("R2_CANONICAL_ORDER", "1")
    monkeypatch.setenv("R2_CITATION_FILTER", "1")
    monkeypatch.setenv("R2_SOURCE_RESOLUTION", "1")


CONFIG = RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0)

ROWS = {
    "find_events": [
        {"doc_id": f"D{i}", "title": "T", "event_name": f"E{i % 2}", "sport": "S", "year": 2000 + i % 3,
         "gold": [{"name": "A", "noc": "X"}]} for i in range(9)],
    "medals_by_nation": [{"noc": n, "count": c, "events": [{"title": "b", "doc_id": "2"},
                                                           {"title": "a", "doc_id": "1"}]}
                         for n, c in (("AAA", 3), ("BBB", 3), ("CCC", 1), ("DDD", 3))],
    "athlete_medals": [{"year": 2016, "event": "E", "medal": "gold", "doc_id": d} for d in "cabd"],
    "source_records": [{"doc_id": d, "published_at": "2028-07-01T10:00:00-07:00", "events": ["z", "y", "x"]}
                       for d in "qrs"],
    "text_search": [{"doc_id": d, "seq": s, "terms_matched": 1, "words_matched": 2, "text": "t"}
                    for d, s in (("a", 2), ("a", 1), ("b", 1))],
    "entity_facts": [{"name": "N", "doc_id": d, "facts": {"k": "v"}} for d in "zyx"],
    "event_series": [{"year": y, "nations": 3, "doc_id": f"d{y}"} for y in (2012, 2008, 2016)],
    "repeat_winners": [{"athlete": a, "sport": "S", "event_name": "E", "medal": "gold", "years": [1, 2],
                        "doc_ids": ["p", "q"]} for a in ("Zed", "Amy")],
    "read_document": [{"doc_id": "d", "seq": s, "text": "x"} for s in (3, 1, 2)],
}


@pytest.mark.parametrize("tool", sorted(ROWS))
def test_shuffled_rows_give_byte_identical_compact_output(tool):
    class G:
        def __init__(self, rows):
            self.rows = rows

        def __getattr__(self, name):
            return lambda **kw: QueryResult(name, kw, self.rows, 1.0)

    outputs = set()
    for seed in range(6):
        rows = [dict(r) for r in ROWS[tool]]
        random.Random(seed).shuffle(rows)
        args = {"name": "x"} if tool in ("athlete_medals",) else (
            {"name_contains": "x"} if tool == "entity_facts" else (
                {"event_contains": "x"} if tool == "event_series" else (
                    {"terms": ["x"]} if tool == "text_search" else (
                        {"doc_id": "d"} if tool == "read_document" else {}))))
        outputs.add(run_tool(G(rows), tool, args, TraceRecorder("q"), ToolContext()))
    assert len(outputs) == 1


def test_intended_order_is_kept_not_replaced():
    rows = canonical_rows("medals_by_nation", [{"noc": "B", "count": 1}, {"noc": "A", "count": 3},
                                                 {"noc": "C", "count": 3}])
    assert [r["noc"] for r in rows] == ["A", "C", "B"]  # count desc, then noc: not alphabetical
    rows = canonical_rows("text_search", [{"doc_id": "z", "seq": 1, "terms_matched": 2, "words_matched": 1},
                                           {"doc_id": "a", "seq": 1, "terms_matched": 1, "words_matched": 9}])
    assert [r["doc_id"] for r in rows] == ["z", "a"]  # relevance order, not doc_id order


def test_equal_keys_are_tie_broken_by_row_content_and_sets_sorted():
    a = {"year": 2016, "event": "E", "medal": "gold", "doc_id": "b"}
    b = {"year": 2016, "event": "E", "medal": "gold", "doc_id": "a"}
    assert canonical_rows("athlete_medals", [a, b]) == canonical_rows("athlete_medals", [b, a])
    [row] = canonical_rows("source_records", [{"doc_id": "d", "published_at": "", "events": ["b", "a"]}])
    assert row["events"] == ["a", "b"]


def test_unknown_tool_and_malformed_rows_do_not_break():
    assert canonical_rows("rank_rows", [{"x": 2}, {"x": 1}]) == [{"x": 2}, {"x": 1}]
    rows = [{"year": "2000"}, {"year": 1999}]  # mixed types: arrival order kept
    assert canonical_rows("find_events", rows) == rows
    assert set(_ORDER_KEYS) >= {"find_events", "text_search", "medals_by_nation"}


def test_replay_of_stored_trace_calls_is_order_independent():
    """Offline replay at unit level: two executions that return the same multiset in different order
    (the case repro_check reports as an order-only note) now compact to the same text."""
    rows = [{"doc_id": f"D{i}", "title": "T", "event_name": "n", "sport": "S", "year": 2024,
             "gold": [{"name": "A", "noc": "X"}]} for i in range(30)]
    first, second = list(rows), list(reversed(rows))
    assert first != second

    class G:
        def __init__(self, r):
            self.r = r

        def find_events(self, **kw):
            return QueryResult("r2_find_events", kw, self.r, 1.0)

    one = run_tool(G(first), "find_events", {"sport": "S"}, TraceRecorder("q"), ToolContext())
    two = run_tool(G(second), "find_events", {"sport": "S"}, TraceRecorder("q"), ToolContext())
    assert one == two and json.loads(one)["rows"][0]["doc_id"] == "D0"


# --- citation-support filter -------------------------------------------------------

def test_tokens_numbers_and_distinctive_words():
    t = tokens("Won 13 nations; Carson Velodrome, 1,234 and the answer about it")
    assert {"13", "1,234", "nations", "carson", "velodrome"} <= t and "about" not in t and "answer" not in t


def test_filter_drops_unsupported_and_keeps_supported():
    text = {"A": "Carson Velodrome venue 2028", "B": "Completely unrelated gymnastics", "C": ""}
    kept, dropped = filter_citations(["A", "B", "C"], text, "Carson Velodrome", "venue chosen")
    assert kept == ["A", "C"] and dropped == ["B"]  # C has no recorded text: cannot be judged, kept


def test_filter_never_empties_a_cited_record():
    text = {"A": "alpha", "B": "bravo charlie"}
    kept, dropped = filter_citations(["A", "B"], text, "Delta echo", "foxtrot")
    assert kept == ["A"] and dropped == ["B"]  # nothing overlaps: the first cited doc stays
    kept, dropped = filter_citations(["A", "B"], text, "Bravo charlie", "")
    assert kept == ["B"]  # best overlap kept
    assert filter_citations(["A"], text, "Delta", "", keep_one=False) == ([], ["A"])  # back-fill may be empty


def test_agent_filters_citations_and_logs_it(mini):
    rec = answer_question("q", "?", mini, FakeModel([
        msg(call("find_events")),
        msg(finish(answer="Women's 800 metres in 2012", citations=["E1", "J1"])),
    ]), CONFIG)
    assert rec.citations == ["E1"]
    [step] = [s for s in rec.trace if s["tool"] == "citations_filtered"]
    assert "J1" in step["note"] and step["tigergraph"] is False
