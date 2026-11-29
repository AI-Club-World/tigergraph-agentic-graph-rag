"""Optional features, each behind its own env flag (default off): count_rows, no-new-evidence stop,
status verifier, authority ordering."""

from __future__ import annotations

import json

from tests.r2.test_agent_core import CONFIG, FakeModel, call, finish, msg

from ogr.r2.agent import answer_question, system_prompt
from ogr.r2.features import authority_order, count_rows, parse_verdict
from ogr.r2.tools import ToolContext, active_specs, active_tool_names, run_tool
from ogr.r2.trace import TraceRecorder


def test_flags_default_off(mini):
    assert "count_rows" not in active_tool_names()
    names = {s["function"]["name"]: s["function"] for s in active_specs()}
    assert "count_rows" not in names and "as_of" not in names["source_records"]["parameters"]["properties"]
    assert "count_rows" not in system_prompt()


def test_count_rows_groups_flattens_and_keeps_unknown_apart():
    rows = [{"gold": [{"noc": "JPN"}, {"noc": "JPN"}]}, {"gold": [{"noc": "JPN"}]}, {"gold": [{"noc": "USA"}]},
            {"gold": [{"noc": "FRA"}]}, {"silver": []}]
    out = count_rows(rows, "gold.noc")
    assert out["counts"] == {"JPN": 2, "FRA": 1, "USA": 1}  # a row counts once per distinct value
    assert out["most"] == {"rows": 2, "values": ["JPN"]}
    assert out["fewest"] == {"rows": 1, "values": ["FRA", "USA"]}  # ties all listed
    assert out["rows_unknown"] == 1 and out["rows_with_value"] == 4 and out["distinct_values"] == 3
    assert count_rows([], "x") == {"field": "x", "total_rows": 0, "rows_with_value": 0, "rows_unknown": 0,
                                   "distinct_values": 0}


def test_count_rows_tool_over_an_earlier_result(mini, monkeypatch):
    monkeypatch.setenv("R2_COUNT_ROWS", "1")
    assert "count_rows" in active_tool_names() and "count_rows" in system_prompt()
    trace, ctx = TraceRecorder("q"), ToolContext()
    first = json.loads(run_tool(mini, "find_events", {"sport": "Judo"}, trace, ctx))
    out = json.loads(run_tool(mini, "count_rows", {"result_id": first["result_id"], "field": "year"}, trace, ctx))
    assert out["total_rows"] == first["total_rows"] and out["most"]["values"] == ["2020"]
    assert "unknown result_id" in run_tool(mini, "count_rows", {"field": "year", "result_id": "zz"}, trace, ctx) \
        or "give result_id" in run_tool(mini, "count_rows", {"field": "year", "result_id": "zz"}, trace, ctx)
    local = [s for s in trace.to_list() if s["tool"] == "count_rows"]
    assert local and local[0]["tigergraph"] is False


def test_authority_order_and_as_of_marking():
    rows = [{"doc_id": "a", "authority": "secondary", "published_at": "2028-07-02T10:00:00Z"},
            {"doc_id": "b", "authority": "official", "published_at": "2028-07-01T09:00:00Z"},
            {"doc_id": "c", "authority": "official", "published_at": "2028-07-05T09:00:00Z"},
            {"doc_id": "d", "authority": "unreliable", "published_at": "2028-07-06T09:00:00Z"}]
    ordered, info = authority_order(rows)
    assert [r["doc_id"] for r in ordered] == ["c", "b", "a", "d"]
    assert info["authoritative_record"]["doc_id"] == "c"
    ordered, info = authority_order(rows, "2028-07-03")
    assert [r["doc_id"] for r in ordered if r.get("after_as_of")] == ["c", "d"]
    assert info["authoritative_record"]["doc_id"] == "b"  # c had not taken effect yet


def test_authority_order_in_source_records(mini, monkeypatch):
    monkeypatch.setenv("R2_AUTHORITY_ORDER", "1")
    names = {s["function"]["name"]: s["function"] for s in active_specs()}
    assert "as_of" in names["source_records"]["parameters"]["properties"]
    trace, ctx = TraceRecorder("q"), ToolContext()
    out = json.loads(run_tool(mini, "source_records", {"event_contains": "individual", "year": 2028,
                                                       "as_of": "2028-08-01"}, trace, ctx))
    assert "authoritative_record" in out and "order" in out
    # the as_of parameter is never passed to the graph backend (parity and installed queries unchanged)
    assert trace.to_list()[0].get("params", {}).get("as_of") is None


def test_as_of_is_ignored_when_the_flag_is_off(mini):
    trace, ctx = TraceRecorder("q"), ToolContext()
    out = json.loads(run_tool(mini, "source_records", {"year": 2028, "as_of": "2028-08-01"}, trace, ctx))
    assert "error" not in out and "authoritative_record" not in out


def _search(i):
    return msg(call("find_events", f"c{i}", sport="Judo"))


def test_no_new_evidence_stop_notes_at_two_and_forces_at_three(mini, monkeypatch):
    monkeypatch.setenv("R2_NO_NEW_EVIDENCE_STOP", "1")
    model = FakeModel([_search(1), _search(2), _search(3), _search(4), _search(5),
                       msg(finish("answered", answer="x", explanation="e"))])
    rec = answer_question("q", "?", mini, model, CONFIG, max_steps=20)
    searches = [s for s in rec.trace if s.get("query")]
    assert len(searches) == 4  # turn 1 is new, turns 2-4 add nothing: forced after the third repeat
    texts = [m.content for m in model.sent[-1] if m.type == "human"]
    assert any("no new document" in t for t in texts)
    assert model.bindings[-1] == (["finish"], "finish")
    assert [s["tool"] for s in rec.trace].count("llm_answer") == 1


def test_no_new_evidence_stop_is_off_by_default(mini):
    model = FakeModel([_search(1), _search(2), _search(3), _search(4), msg(finish())])
    rec = answer_question("q", "?", mini, model, CONFIG, max_steps=20)
    assert len([s for s in rec.trace if s.get("query")]) == 4
    assert all("no new document" not in str(m.content) for m in model.sent[-1])


def test_parse_verdict():
    assert parse_verdict('ok {"found": "yes", "doc_id": "J3"} done') == (True, "J3")
    assert parse_verdict('{"found": "no", "doc_id": ""}') == (False, "")
    assert parse_verdict("garbage") == (False, "")


def _verify_script(verdict, redo):
    return [msg(call("find_events", "c1", sport="Judo")),
            msg(finish("not_in_corpus", answer="", explanation="not found")),
            msg(content=verdict, usage=(50, 5)), redo]


def test_status_verify_flips_only_on_yes_with_a_seen_doc_id(mini, monkeypatch):
    monkeypatch.setenv("R2_STATUS_VERIFY", "1")
    model = FakeModel(_verify_script('{"found": "yes", "doc_id": "J3"}',
                                     msg(finish("answered", answer="JPN", explanation="found", citations=["J3"]))))
    rec = answer_question("q", "?", mini, model, CONFIG)
    assert rec.status == "answered" and rec.answer == "JPN" and rec.citations == ["J3"]
    steps = [s["tool"] for s in rec.trace]
    assert "status_verify" in steps and steps.count("llm_answer") == 1
    assert rec.input_tokens == 100 * 3 + 50 and rec.output_tokens == 10 * 3 + 5  # exact: every call is a step


def test_status_verify_keeps_the_status_for_an_unseen_doc_or_a_no(mini, monkeypatch):
    monkeypatch.setenv("R2_STATUS_VERIFY", "1")
    for verdict in ('{"found": "yes", "doc_id": "NOT-SEEN"}', '{"found": "no", "doc_id": ""}', "unparseable"):
        model = FakeModel(_verify_script(verdict, msg(finish("answered", answer="x", explanation="e"))))
        rec = answer_question("q", "?", mini, model, CONFIG)
        assert rec.status == "not_in_corpus" and rec.answer is None
        assert "llm_answer" not in [s["tool"] for s in rec.trace]


def test_status_verify_does_not_run_for_answered_or_when_off(mini, monkeypatch):
    monkeypatch.setenv("R2_STATUS_VERIFY", "1")
    model = FakeModel([msg(call("find_events", "c1", sport="Judo")), msg(finish("answered", answer="x"))])
    rec = answer_question("q", "?", mini, model, CONFIG)
    assert "status_verify" not in [s["tool"] for s in rec.trace]
    monkeypatch.delenv("R2_STATUS_VERIFY")
    model = FakeModel([msg(call("find_events", "c1", sport="Judo")), msg(finish("partial", answer="x"))])
    rec = answer_question("q", "?", mini, model, CONFIG)
    assert rec.status == "partial" and "status_verify" not in [s["tool"] for s in rec.trace]
