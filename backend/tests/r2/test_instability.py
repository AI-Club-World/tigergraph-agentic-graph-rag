"""Unit tests for scripts/instability.py (offline; small fixture run directories)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "instability.py"


@pytest.fixture(scope="module")
def ins():
    spec = importlib.util.spec_from_file_location("instability", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses looks the module up by name while it executes
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def make_run(root: Path, name: str, rows: dict[str, tuple[str, float, int, int]], accuracy: float) -> Path:
    """rows: qid -> (status, score, input_tokens, output_tokens)."""
    directory = root / name
    directory.mkdir(parents=True)
    with (directory / "answers_public.jsonl").open("w", encoding="utf-8") as fh:
        for qid, (status, _score, tin, tout) in rows.items():
            fh.write(
                json.dumps({"qid": qid, "status": status, "input_tokens": tin, "output_tokens": tout}) + "\n"
            )
    scores = {qid: score for qid, (_s, score, _i, _o) in rows.items()}
    (directory / "score_public.json").write_text(
        json.dumps({"accuracy_pct": accuracy, "per_question": scores, "method": "test"}), encoding="utf-8"
    )
    return directory


@pytest.fixture
def arms_dirs(tmp_path):
    # q1 stable 1.0; q2 status flips; q3 score range 0.5 (flip by threshold); q4 stable 0.0
    a1 = make_run(
        tmp_path,
        "a1",
        {
            "q1": ("answered", 1.0, 100, 10),
            "q2": ("answered", 1.0, 100, 10),
            "q3": ("answered", 1.0, 100, 10),
            "q4": ("not_in_corpus", 0.0, 100, 10),
        },
        accuracy=75.0,
    )
    a2 = make_run(
        tmp_path,
        "a2",
        {
            "q1": ("answered", 1.0, 200, 20),
            "q2": ("partial", 0.5, 200, 20),
            "q3": ("answered", 0.5, 200, 20),
            "q4": ("not_in_corpus", 0.0, 200, 20),
        },
        accuracy=50.0,
    )
    b1 = make_run(
        tmp_path,
        "b1",
        {
            "q1": ("answered", 0.0, 50, 5),
            "q2": ("answered", 1.0, 50, 5),
            "q3": ("answered", 1.0, 50, 5),
            "q4": ("answered", 1.0, 50, 5),
        },
        accuracy=50.0,
    )
    return {"A": [a1, a2], "B": [b1]}


def load_arms(ins, arms_dirs):
    return [ins.Arm(name=n, runs=[ins.load_run(d) for d in dirs]) for n, dirs in arms_dirs.items()]


def test_load_run_reads_status_tokens_and_scores(ins, arms_dirs):
    run = ins.load_run(arms_dirs["A"][0])
    assert run.accuracy_pct == 75.0
    assert run.statuses["q2"] == "answered"
    assert run.tokens["q1"] == 110
    assert run.scores["q4"] == 0.0
    assert run.answered == 4


def test_arm_summary_mean_sd_and_tokens(ins, arms_dirs):
    a = ins.Arm("A", [ins.load_run(d) for d in arms_dirs["A"]])
    s = ins.arm_summary(a)
    assert s["runs"] == 2
    assert s["accuracy_mean"] == pytest.approx(62.5)
    assert s["accuracy_sd"] == pytest.approx(17.6776695, rel=1e-6)
    # tokens per question: run 1 averages 110, run 2 averages 220 -> mean 165
    assert s["tokens_per_question_mean"] == pytest.approx(165.0)


def test_single_run_has_no_sd(ins, arms_dirs):
    b = ins.Arm("B", [ins.load_run(arms_dirs["B"][0])])
    assert ins.arm_summary(b)["accuracy_sd"] is None


def test_qid_mean_scores_average_over_runs(ins, arms_dirs):
    a = ins.Arm("A", [ins.load_run(d) for d in arms_dirs["A"]])
    means = ins.qid_mean_scores(a)
    assert means["q1"] == pytest.approx(1.0)
    assert means["q2"] == pytest.approx(0.75)
    assert means["q3"] == pytest.approx(0.75)


def test_flagged_catches_status_flip_and_score_range_above_threshold(ins, arms_dirs):
    a = ins.Arm("A", [ins.load_run(d) for d in arms_dirs["A"]])
    flips = ins.flagged(a)
    assert set(flips) == {"q2", "q3"}
    assert flips["q2"]["status_differs"] is True
    assert flips["q3"]["status_differs"] is False
    assert flips["q3"]["score_range"] == pytest.approx(0.5)


def test_instability_index_counts_flagged_qids(ins, arms_dirs):
    a = ins.Arm("A", [ins.load_run(d) for d in arms_dirs["A"]])
    assert ins.instability_index(a) == 2
    # a looser threshold than the score range keeps only the status flip
    assert ins.instability_index(a, threshold=0.6) == 1


def test_flagged_considers_only_qids_present_in_every_run(ins, tmp_path):
    full = make_run(tmp_path, "full", {"q1": ("answered", 1.0, 1, 1), "q2": ("answered", 1.0, 1, 1)}, 100.0)
    partial = make_run(tmp_path, "partial", {"q1": ("answered", 1.0, 1, 1)}, 50.0)
    arm = ins.Arm("A", [ins.load_run(full), ins.load_run(partial)])
    assert ins.flagged(arm) == {}


def test_paired_difference_mean_and_bootstrap_interval_are_deterministic(ins, arms_dirs):
    a = ins.Arm("A", [ins.load_run(d) for d in arms_dirs["A"]])
    b = ins.Arm("B", [ins.load_run(d) for d in arms_dirs["B"]])
    p1 = ins.paired_difference(a, b, seed=7, resamples=500)
    p2 = ins.paired_difference(a, b, seed=7, resamples=500)
    assert p1 == p2
    assert p1["qids"] == 4
    # per-qid diffs (B - A): q1 -1.0, q2 +0.25, q3 +0.25, q4 +1.0 -> mean 0.125
    assert p1["mean"] == pytest.approx(0.125)
    assert p1["per_qid"]["q1"] == pytest.approx(-1.0)
    assert p1["ci_low"] <= p1["mean"] <= p1["ci_high"]


def test_paired_difference_with_no_common_qids_is_empty(ins, tmp_path):
    x = make_run(tmp_path, "x", {"q1": ("answered", 1.0, 1, 1)}, 100.0)
    y = make_run(tmp_path, "y", {"q9": ("answered", 1.0, 1, 1)}, 100.0)
    p = ins.paired_difference(ins.Arm("X", [ins.load_run(x)]), ins.Arm("Y", [ins.load_run(y)]))
    assert p["qids"] == 0 and p["mean"] is None


def test_render_contains_all_sections_and_flip_list(ins, arms_dirs):
    arms = load_arms(ins, arms_dirs)
    report = ins.render(arms, [("A", "B")], threshold=0.2, seed=1, resamples=200)
    for heading in (
        "## Per arm",
        "## Per-qid mean score",
        "## Instability index",
        "## Paired difference",
        "## Flipping qids",
    ):
        assert heading in report
    assert "q2" in report and "q3" in report


def test_main_writes_report_and_parses_repeated_arms(ins, arms_dirs, tmp_path):
    out = tmp_path / "report.md"
    args = [
        "--arm",
        "A",
        *map(str, arms_dirs["A"]),
        "--arm",
        "B",
        *map(str, arms_dirs["B"]),
        "--pair",
        "A",
        "B",
        "--resamples",
        "100",
        "--out",
        str(out),
    ]
    assert ins.main(args) == 0
    text = out.read_text(encoding="utf-8")
    assert "| A |" in text and "| B |" in text


def test_main_rejects_an_arm_without_runs(ins):
    with pytest.raises(SystemExit):
        ins.main(["--arm", "LONELY"])
