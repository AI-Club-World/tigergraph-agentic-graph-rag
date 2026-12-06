#!/usr/bin/env python3
"""Multi-run evaluation analysis (offline only: reads saved answers and scores, calls nothing).

Each run is a directory holding the files `r2-run` and `r2-score` write, by default
`answers_public.jsonl` (status and token counts per qid) and `score_public.json` (accuracy_pct and
per-qid scores). Runs are grouped into arms, for example:

    python3 scripts/instability.py --arm BASE out/eval/A1 out/eval/A2 out/eval/A3 \
        --arm D out/eval/D1 out/eval/D2 out/eval/D3 --pair BASE D --out out/eval/report.md

Report sections (Markdown):
- per arm: mean accuracy over runs, sample standard deviation, mean tokens per question;
- per-qid mean score per arm;
- instability index per arm: the number of qids whose status differs across that arm's runs, or whose
  score range across runs is greater than the threshold (default 0.2), and the qids themselves;
- paired per-qid difference between two arms (mean over runs, qid by qid), with a bootstrap 95%
  confidence interval over qids (fixed seed);
- the flipping qids of each arm, with their statuses and scores per run.

Qids that are missing from a run are reported as coverage; a qid is compared only across the runs in
which it appears. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_ANSWERS = "answers_public.jsonl"
DEFAULT_SCORES = "score_public.json"
FLIP_THRESHOLD = 0.2
BOOTSTRAP_RESAMPLES = 10000
BOOTSTRAP_SEED = 20261129


@dataclass
class Run:
    name: str
    accuracy_pct: float | None
    scores: dict[str, float]  # qid -> score in [0, 1]
    statuses: dict[str, str]  # qid -> status
    tokens: dict[str, int]  # qid -> input + output tokens
    answered: int = 0
    notes: list[str] = field(default_factory=list)


def load_run(directory: Path, answers_name: str = DEFAULT_ANSWERS, scores_name: str = DEFAULT_SCORES) -> Run:
    """Read one run directory. Raises FileNotFoundError when a file is missing."""
    answers_path = directory / answers_name
    scores_path = directory / scores_name
    statuses: dict[str, str] = {}
    tokens: dict[str, int] = {}
    for line in answers_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        qid = record["qid"]
        statuses[qid] = record.get("status", "")
        tokens[qid] = int(record.get("input_tokens") or 0) + int(record.get("output_tokens") or 0)
    score_doc = json.loads(scores_path.read_text(encoding="utf-8"))
    scores = {qid: float(v) for qid, v in score_doc.get("per_question", {}).items()}
    return Run(
        name=str(directory),
        accuracy_pct=score_doc.get("accuracy_pct"),
        scores=scores,
        statuses=statuses,
        tokens=tokens,
        answered=len(statuses),
    )


@dataclass
class Arm:
    name: str
    runs: list[Run]

    def qids(self) -> set[str]:
        out: set[str] = set()
        for run in self.runs:
            out |= set(run.scores)
        return out


def arm_summary(arm: Arm) -> dict[str, Any]:
    accuracies = [r.accuracy_pct for r in arm.runs if r.accuracy_pct is not None]
    per_run_tok = [statistics.fmean(r.tokens.values()) for r in arm.runs if r.tokens]
    return {
        "runs": len(arm.runs),
        "accuracy_mean": statistics.fmean(accuracies) if accuracies else None,
        "accuracy_sd": statistics.stdev(accuracies) if len(accuracies) > 1 else None,
        "tokens_per_question_mean": statistics.fmean(per_run_tok) if per_run_tok else None,
        "answered": [r.answered for r in arm.runs],
    }


def qid_mean_scores(arm: Arm) -> dict[str, float]:
    """Mean score per qid over the runs of the arm in which the qid appears."""
    out: dict[str, float] = {}
    for qid in sorted(arm.qids()):
        values = [r.scores[qid] for r in arm.runs if qid in r.scores]
        out[qid] = statistics.fmean(values)
    return out


def flagged(arm: Arm, threshold: float = FLIP_THRESHOLD) -> dict[str, dict[str, Any]]:
    """qids that flip within the arm: status differs across runs, or score range exceeds the threshold.

    Only qids present in every run of the arm are compared, so a missing run never causes a flip.
    """
    out: dict[str, dict[str, Any]] = {}
    if not arm.runs:
        return out
    for qid in sorted(arm.qids()):
        if not all(qid in r.scores for r in arm.runs):
            continue
        statuses = [r.statuses.get(qid, "") for r in arm.runs]
        scores = [r.scores[qid] for r in arm.runs]
        status_differs = len(set(statuses)) > 1
        score_range = max(scores) - min(scores)
        if status_differs or score_range > threshold:
            out[qid] = {
                "statuses": statuses,
                "scores": scores,
                "status_differs": status_differs,
                "score_range": score_range,
            }
    return out


def instability_index(arm: Arm, threshold: float = FLIP_THRESHOLD) -> int:
    return len(flagged(arm, threshold))


def paired_difference(
    a: Arm, b: Arm, seed: int = BOOTSTRAP_SEED, resamples: int = BOOTSTRAP_RESAMPLES
) -> dict[str, Any]:
    """Per-qid mean(B) - mean(A) over the qids both arms answered, with a bootstrap 95% CI over qids."""
    mean_a = qid_mean_scores(a)
    mean_b = qid_mean_scores(b)
    common = sorted(set(mean_a) & set(mean_b))
    diffs = [mean_b[q] - mean_a[q] for q in common]
    if not diffs:
        return {"qids": 0, "mean": None, "ci_low": None, "ci_high": None, "per_qid": {}}
    rng = random.Random(seed)
    n = len(diffs)
    boots = sorted(statistics.fmean(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(resamples))
    low = boots[int(0.025 * (resamples - 1))]
    high = boots[int(0.975 * (resamples - 1))]
    return {
        "qids": n,
        "mean": statistics.fmean(diffs),
        "ci_low": low,
        "ci_high": high,
        "per_qid": dict(zip(common, diffs, strict=True)),
    }


def _f(value: float | None, digits: int = 1) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render(arms: list[Arm], pairs: list[tuple[str, str]], threshold: float, seed: int, resamples: int) -> str:
    by_name = {a.name: a for a in arms}
    lines: list[str] = ["# Multi-run evaluation analysis", ""]
    lines += [
        (f"Flip threshold: score range > {threshold} or status differs across runs. "
         f"Bootstrap: {resamples} resamples over qids, seed {seed}."),
        "",
        "## Per arm",
        "",
        ("| Arm | Runs | Accuracy mean (%) | Accuracy SD | Tokens/q mean "
         "| Answered per run | Instability index |"),
        "|---|---:|---:|---:|---:|---|---:|",
    ]
    for arm in arms:
        s = arm_summary(arm)
        lines.append(
            f"| {arm.name} | {s['runs']} | {_f(s['accuracy_mean'])} | {_f(s['accuracy_sd'], 2)} | "
            f"{_f(s['tokens_per_question_mean'], 0)} | {', '.join(str(x) for x in s['answered'])} | "
            f"{instability_index(arm, threshold)} |"
        )
    lines.append("")

    lines += ["## Per-qid mean score", ""]
    names = [a.name for a in arms]
    qids = sorted(set().union(*(a.qids() for a in arms)))
    lines.append("| qid | " + " | ".join(names) + " |")
    lines.append("|---|" + "---:|" * len(names))
    means = {a.name: qid_mean_scores(a) for a in arms}
    for qid in qids:
        cells = [f"{means[n][qid]:.2f}" if qid in means[n] else "-" for n in names]
        lines.append(f"| {qid} | " + " | ".join(cells) + " |")
    lines.append("")

    lines += ["## Instability index", ""]
    for arm in arms:
        f = flagged(arm, threshold)
        listing = ", ".join(sorted(f)) if f else "none"
        lines.append(f"- **{arm.name}**: {len(f)} qid(s): {listing}")
    lines.append("")

    lines += ["## Paired difference (mean over runs, B minus A)", ""]
    lines.append("| A | B | qids | mean diff | 95% CI low | 95% CI high |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for a_name, b_name in pairs:
        if a_name not in by_name or b_name not in by_name:
            lines.append(f"| {a_name} | {b_name} | unknown arm | | | |")
            continue
        p = paired_difference(by_name[a_name], by_name[b_name], seed=seed, resamples=resamples)
        lines.append(
            f"| {a_name} | {b_name} | {p['qids']} | {_f(p['mean'], 3)} | {_f(p['ci_low'], 3)} | "
            f"{_f(p['ci_high'], 3)} |"
        )
    lines.append("")

    lines += ["## Flipping qids", ""]
    any_flip = False
    for arm in arms:
        f = flagged(arm, threshold)
        if not f:
            continue
        any_flip = True
        lines.append(f"### {arm.name}")
        lines.append("")
        lines.append("| qid | statuses per run | scores per run | range |")
        lines.append("|---|---|---|---:|")
        for qid, info in f.items():
            lines.append(
                f"| {qid} | {', '.join(info['statuses'])} | "
                f"{', '.join(f'{s:.2f}' for s in info['scores'])} | {info['score_range']:.2f} |"
            )
        lines.append("")
    if not any_flip:
        lines.append("No qid flips in any arm.")
        lines.append("")
    return "\n".join(lines)


def parse_arms(values: list[list[str]]) -> list[Arm]:
    arms: list[Arm] = []
    for group in values:
        name, dirs = group[0], group[1:]
        if not dirs:
            raise SystemExit(f"--arm {name} needs at least one run directory")
        arms.append(Arm(name=name, runs=[load_run(Path(d)) for d in dirs]))
    return arms


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--arm",
        nargs="+",
        action="append",
        required=True,
        metavar=("NAME", "DIR"),
        help="arm name followed by its run directories (repeat for each arm)",
    )
    parser.add_argument(
        "--pair",
        nargs=2,
        action="append",
        default=[],
        metavar=("A", "B"),
        help="paired difference B minus A (repeat for each pair)",
    )
    parser.add_argument(
        "--threshold", type=float, default=FLIP_THRESHOLD, help="score range that counts as a flip"
    )
    parser.add_argument("--seed", type=int, default=BOOTSTRAP_SEED)
    parser.add_argument("--resamples", type=int, default=BOOTSTRAP_RESAMPLES)
    parser.add_argument(
        "--out", type=Path, default=None, help="write the Markdown report here (default: stdout)"
    )
    args = parser.parse_args(argv)
    arms = parse_arms(args.arm)
    report = render(arms, [tuple(p) for p in args.pair], args.threshold, args.seed, args.resamples)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
