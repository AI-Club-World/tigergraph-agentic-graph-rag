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
        {"step": 2, "tool": "repeat_winners", "tigergraph": True, "query": "r2_repeat_winners",
         "params": {"sport": "judo", "medal": "gold"}, "rows": 6, "ms": 700},
        {"step": 3, "tool": "text_search", "tigergraph": False, "params": {"q": "x"}, "rows": 2},
    ]


def test_tg_steps_keeps_only_tigergraph_steps_and_required_fields(rc):
    steps = rc.tg_steps(_trace())
    assert steps == [{"tool": "repeat_winners", "query": "r2_repeat_winners",
                      "params": {"sport": "judo", "medal": "gold"}, "rows": 6}]


def test_compare_tg_identical_is_empty(rc):
    steps = rc.tg_steps(_trace())
    assert rc.compare_tg(steps, steps) == []


def test_compare_tg_reports_row_count_and_param_changes(rc):
    stored = rc.tg_steps(_trace())
    changed = [dict(stored[0], rows=5)]
    diffs = rc.compare_tg(stored, changed)
    assert len(diffs) == 1 and diffs[0].startswith("TG step 1:")
    other_params = [dict(stored[0], params={"sport": "judo", "medal": ""})]
    assert rc.compare_tg(stored, other_params)


def test_compare_tg_reports_step_count_difference(rc):
    stored = rc.tg_steps(_trace())
    diffs = rc.compare_tg(stored, [])
    assert diffs == ["TG step count 1 stored vs 0 re-run"]


def test_atoms_normalises_case_punctuation_and_nesting(rc):
    value = {"rows": [{"athlete": "Shohei  Ono!", "years": [2016, 2020]}], "note": None}
    assert rc.atoms(value) == {"shohei ono", "2016", "2020"}


def test_fact_similarity_bounds(rc):
    assert rc.fact_similarity({"a": "X"}, {"a": "x"}) == 1.0
    assert rc.fact_similarity(None, None) == 1.0
    assert rc.fact_similarity(["alpha"], ["beta"]) == 0.0
    assert 0.0 < rc.fact_similarity(["alpha", "beta"], ["alpha"]) < 1.0


def test_default_qids_is_fixed_seed_sample_of_public_questions(rc):
    questions = [{"qid": f"r2-pub-{i:03d}"} for i in range(1, 51)]
    first = rc.default_qids(questions)
    assert first == rc.default_qids(questions)
    assert len(first) == rc.SAMPLE_SIZE
    assert set(first) <= {q["qid"] for q in questions}
