"""R2_EMPTY_PROBE (nearest stored values on an empty search) and R2_LOOP_HYGIENE (duplicate calls)."""

from __future__ import annotations

import json

from ogr.r2.probe import attach_name_index, build_name_index, probe_empty
from ogr.r2.tools import DUPLICATE_MESSAGE, ToolContext, run_tool
from ogr.r2.trace import TraceRecorder


def graph_with_index(mini, monkeypatch, on=True):
    if on:
        monkeypatch.setenv("R2_EMPTY_PROBE", "1")
    mini.name_index = None
    return attach_name_index(mini)


def test_probe_off_when_set_to_zero(mini, monkeypatch):
    monkeypatch.setenv("R2_EMPTY_PROBE", "0")
    mini.name_index = None
    attach_name_index(mini)
    assert mini.name_index is not None  # always attached; R2_EMPTY_PROBE=0 stops the probe from running
    out = json.loads(run_tool(mini, "find_events", {"event_contains": "Womens 800 meters"},
                              TraceRecorder("q")))
    assert out["total_rows"] == 0 and "Closest" not in json.dumps(out)


def test_probe_lists_nearest_event_names(mini, monkeypatch):
    graph_with_index(mini, monkeypatch)
    trace = TraceRecorder("q")
    ctx = ToolContext()
    out = json.loads(run_tool(mini, "find_events", {"event_contains": "Womans 800 metres"}, trace, ctx))
    assert out["total_rows"] == 0
    note = out["note"]
    assert note.startswith("No rows. Closest stored values: ")
    assert "Women's 800 metres" in note and "the corpus likely lacks it." in note
    assert ctx.probes_fired == 1
    steps = trace.to_list()
    probe = [s for s in steps if s["tool"] == "empty_probe"][0]
    assert probe["tigergraph"] is False  # a local step, not a TigerGraph one


def test_probe_deterministic_and_capped(mini, monkeypatch):
    graph_with_index(mini, monkeypatch)
    a = probe_empty(mini.name_index, "athlete_medals", {"name": "Jon Kapa"})
    b = probe_empty(mini.name_index, "athlete_medals", {"name": "Jon Kapa"})
    assert a == b and "Jon Kappa" in a
    cands = a.split("Closest stored values: ")[1].split("; if none")[0].split("; ")
    assert len(cands) <= 5


def test_probe_text_search_reports_unmatched_words(mini, monkeypatch):
    graph_with_index(mini, monkeypatch)
    out = json.loads(run_tool(mini, "text_search", {"terms": ["archery zzqxwv"]}, TraceRecorder("q")))
    assert out["total_rows"] == 0
    assert "Words in no document: zzqxwv" in out["note"]
    assert "archery" not in out["note"].split("Words in no document:")[1]


def test_probe_silent_when_rows_found_or_not_search_tool(mini, monkeypatch):
    graph_with_index(mini, monkeypatch)
    out = json.loads(run_tool(mini, "find_events", {"event_contains": "800 metres"}, TraceRecorder("q")))
    assert out["total_rows"] > 0 and "Closest" not in json.dumps(out)
    assert probe_empty(mini.name_index, "rank_rows", {"name": "x"}) == ""
    assert probe_empty(None, "find_events", {"event_contains": "x"}) == ""


def test_index_built_from_corpus_names(mini_model):
    idx = build_name_index(mini_model)
    assert "Judo" in idx.pools["sports"] and "Jon Kappa" in idx.pools["athletes"]
    assert "Splash (film)" in idx.pools["entities"]


def test_duplicate_call_refused_when_enabled(mini, monkeypatch):
    monkeypatch.setenv("R2_LOOP_HYGIENE", "1")
    trace, ctx = TraceRecorder("q"), ToolContext()
    first = run_tool(mini, "find_events", {"sport": "Judo", "year": 2020}, trace, ctx)
    again = run_tool(mini, "find_events", {"year": 2020, "sport": "Judo"}, trace, ctx)  # same args, other order
    assert json.loads(first)["total_rows"] > 0
    assert json.loads(again) == {"error": DUPLICATE_MESSAGE}
    assert ctx.duplicates_refused == 1
    assert len([s for s in trace.to_list() if s.get("query")]) == 1  # executed once
    other = run_tool(mini, "find_events", {"sport": "Judo", "year": 2024}, trace, ctx)
    assert json.loads(other)["total_rows"] > 0


def test_duplicate_runs_again_when_disabled(mini, monkeypatch):
    monkeypatch.setenv("R2_LOOP_HYGIENE", "0")
    trace, ctx = TraceRecorder("q"), ToolContext()
    run_tool(mini, "find_events", {"sport": "Judo"}, trace, ctx)
    out = run_tool(mini, "find_events", {"sport": "Judo"}, trace, ctx)
    assert json.loads(out)["total_rows"] > 0 and ctx.duplicates_refused == 0
