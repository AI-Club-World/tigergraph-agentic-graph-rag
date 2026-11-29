"""Unit tests for scripts/repro_check.py (pure functions only; no TigerGraph or LLM calls)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "repro_check.py"


@pytest.fixture(scope="module")
def rc():
    spec = importlib.util.spec_from_file_location("repro_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _trace() -> list[dict]:
    return [
        {"step": 1, "tool": "plan", "input_tokens": 10, "output_tokens": 2},
        {
            "step": 2,
            "tool": "repeat_winners",
            "tigergraph": True,
            "query": "r2_repeat_winners",
            "params": {"sport": "judo", "medal": "gold"},
            "rows": 6,
            "ms": 700,
        },
        {"step": 3, "tool": "text_search", "tigergraph": False, "params": {"q": "x"}, "rows": 2},
    ]


def _call(query: str, rows: int, **params) -> dict:
    return {"tool": query.removeprefix("r2_"), "query": query, "params": params, "rows": rows}


def test_tg_steps_keeps_only_tigergraph_steps_and_required_fields(rc):
    assert rc.tg_steps(_trace()) == [
        {
            "tool": "repeat_winners",
            "query": "r2_repeat_winners",
            "params": {"sport": "judo", "medal": "gold"},
            "rows": 6,
        }
    ]


def test_compare_counts_identical_calls_are_comparable_and_match(rc):
    stored = [_call("r2_find_events", 4, sport="judo")]
    comparable, diffs = rc.compare_counts(stored, [_call("r2_find_events", 4, sport="judo")])
    assert comparable == 1 and diffs == []


def test_compare_counts_reports_row_count_difference_for_matching_call(rc):
    stored = [_call("r2_find_events", 4, sport="judo")]
    comparable, diffs = rc.compare_counts(stored, [_call("r2_find_events", 5, sport="judo")])
    assert comparable == 1
    assert len(diffs) == 1 and "stored 4 rows, re-run 5 rows" in diffs[0]


def test_compare_counts_skips_calls_without_a_stored_twin(rc):
    stored = [_call("r2_find_events", 4, sport="judo")]
    comparable, diffs = rc.compare_counts(stored, [_call("r2_text_search", 9, t1=["gold"])])
    assert comparable == 0 and diffs == []


def test_compare_counts_pairs_repeated_identical_calls_in_order(rc):
    stored = [_call("r2_find_events", 4, sport="judo"), _call("r2_find_events", 4, sport="judo")]
    rerun = [_call("r2_find_events", 4, sport="judo"), _call("r2_find_events", 7, sport="judo")]
    comparable, diffs = rc.compare_counts(stored, rerun)
    assert comparable == 2 and len(diffs) == 1


def test_agent_path_same_and_different(rc):
    a = [_call("r2_find_events", 4, sport="judo")]
    assert rc.agent_path(a, list(a)).startswith("agent path same")
    b = [_call("r2_find_events", 4, sport="judo"), _call("r2_text_search", 1, t1=["x"])]
    text = rc.agent_path(a, b)
    assert text.startswith("agent path differs: LLM chose different tool calls")


def test_call_key_ignores_tool_name_and_row_count(rc):
    assert rc.call_key(_call("r2_find_events", 4, sport="judo")) == rc.call_key(
        _call("r2_find_events", 9, sport="judo")
    )
    assert rc.call_key(_call("r2_find_events", 4, sport="judo")) != rc.call_key(
        _call("r2_find_events", 4, sport="golf")
    )


def test_atoms_normalises_case_punctuation_and_nesting(rc):
    value = {"rows": [{"athlete": "Shohei  Ono!", "years": [2016, 2020]}], "note": None}
    assert rc.atoms(value) == {"shohei ono", "2016", "2020"}


def test_fact_similarity_bounds(rc):
    assert rc.fact_similarity({"a": "X"}, {"a": "x"}) == 1.0
    assert rc.fact_similarity(None, None) == 1.0
    assert rc.fact_similarity(["alpha"], ["beta"]) == 0.0
    assert 0.0 < rc.fact_similarity(["alpha", "beta"], ["alpha"]) < 1.0


class _FakeClient:
    """Stands in for the TigerGraph client: returns the rows it is told to, one list per call."""

    def __init__(self, responses: list[list[dict]]) -> None:
        self.responses = list(responses)

    def _run_query(self, query: str, params: dict) -> list[dict]:
        return self.responses.pop(0)

    def drain_errors(self) -> list[str]:
        return []


def test_direct_compare_identical_executions_have_no_diffs(rc):
    rows = [{"athlete": "A", "n": 1}]
    client = _FakeClient([rows, rows])
    diffs, errors, _order = rc.direct_compare(client, [_call("r2_find_events", 1, sport="judo")])
    assert diffs == [] and errors == []


def test_direct_compare_same_rows_in_other_order_is_a_note_not_a_diff(rc):
    client = _FakeClient([[{"n": 1}, {"n": 2}], [{"n": 2}, {"n": 1}]])
    diffs, errors, order = rc.direct_compare(client, [_call("r2_find_events", 2, sport="judo")])
    assert diffs == [] and errors == []
    assert len(order) == 1 and "different order" in order[0]


def test_direct_compare_flags_non_deterministic_rows(rc):
    client = _FakeClient([[{"n": 1}], [{"n": 2}]])
    diffs, errors, _order = rc.direct_compare(client, [_call("r2_find_events", 1, sport="judo")])
    assert len(diffs) == 1 and errors == []


def test_direct_compare_runs_each_distinct_call_once(rc):
    rows = [{"n": 1}]
    client = _FakeClient([rows, rows])  # only two responses: a second distinct call would raise
    calls = [_call("r2_find_events", 1, sport="judo"), _call("r2_find_events", 1, sport="judo")]
    diffs, errors, _order = rc.direct_compare(client, calls)
    assert diffs == [] and errors == []


def test_direct_compare_reports_client_exceptions_as_errors(rc):
    class Broken:
        def _run_query(self, query, params):
            raise RuntimeError("connection refused")

    diffs, errors, _order = rc.direct_compare(Broken(), [_call("r2_find_events", 1, sport="judo")])
    assert diffs == [] and len(errors) == 1 and "connection refused" in errors[0]


def test_default_qids_is_fixed_seed_sample_of_public_questions(rc):
    questions = [{"qid": f"r2-pub-{i:03d}"} for i in range(1, 51)]
    first = rc.default_qids(questions)
    assert first == rc.default_qids(questions)
    assert len(first) == rc.SAMPLE_SIZE
    assert set(first) <= {q["qid"] for q in questions}
