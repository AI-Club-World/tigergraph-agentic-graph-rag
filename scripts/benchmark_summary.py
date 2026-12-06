#!/usr/bin/env python3
"""Summarise the three pipelines on the public questions for the submission form.

Reads only the public-set files (answers, scores, metrics) of the agent and of the two baselines and
writes two files, both computed here and not typed by hand:

- BENCHMARK.md: the submission form values (one number per field) with notes, detail and checks;
- benchmark.json: the same numbers in machine-readable form.

Per pipeline: accuracy (the partial-credit mean in score_public.json), average tokens per question
(input + output, averaged over the answer rows) and average latency per question in seconds (the mean of
latency_ms over the answer rows). Each is checked against the value recorded in that pipeline's
metrics.json; a mismatch is reported in the checks table and makes the script exit with status 1.

Usage (from the repository root):

    python3 scripts/benchmark_summary.py

Standard library only; reads no TigerGraph or LLM endpoint and no hidden-set file.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SUBMISSION = ROOT / "submission" / "round-2"
DEFAULT_QUESTIONS = ROOT / "docs" / "round-2" / "data" / "questions_public.jsonl"

# Form order. The directory is relative to the submission folder; the date is the day the
# pipeline's public answers were produced (from each RUN-INFO.md).
PIPELINES: list[dict[str, str]] = [
    {"key": "rag", "label": "Basic RAG", "dir": "baselines/rag", "measured": "2026-12-04"},
    {"key": "graphrag", "label": "GraphRAG", "dir": "baselines/graphrag", "measured": "2026-12-04"},
    {"key": "agent", "label": "Agentic GraphRAG", "dir": ".", "measured": "2026-11-30"},
]

# The public-set files each pipeline's numbers come from (hidden-set files are never read).
SOURCE_FILES = ("answers_public.jsonl", "score_public.json", "metrics.json")

ACCURACY_TOL = 0.05  # points, against the reported accuracy_pct (one decimal)
TOKEN_TOL = 0.5  # tokens per question, against tokens_per_question_avg (one decimal)
LATENCY_TOL_MS = 0.1  # milliseconds, against latency_ms_avg (one decimal)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def summarise(submission: Path, spec: dict[str, str]) -> dict[str, Any]:
    directory = submission / spec["dir"]
    answers = load_jsonl(directory / "answers_public.jsonl")
    score = load_json(directory / "score_public.json")
    metrics = load_json(directory / "metrics.json")["public"]

    per_question = score["per_question"]
    accuracy_reported = float(score["accuracy_pct"])
    accuracy_recomputed = 100.0 * sum(per_question.values()) / len(per_question)

    tokens = [int(a.get("input_tokens") or 0) + int(a.get("output_tokens") or 0) for a in answers]
    tokens_avg = statistics.fmean(tokens)
    latency_ms = [float(a["latency_ms"]) for a in answers]
    latency_avg_ms = statistics.fmean(latency_ms)

    models = sorted({m for p in metrics.get("llm_providers", {}).values() for m in p.get("models", [])})
    return {
        "key": spec["key"],
        "label": spec["label"],
        "directory": spec["dir"],
        "measured": spec["measured"],
        "questions": len(answers),
        "qids": [a["qid"] for a in answers],
        "accuracy_pct": accuracy_reported,
        "accuracy_pct_recomputed": accuracy_recomputed,
        "tokens_per_question": tokens_avg,
        "tokens_per_question_metrics": float(metrics["tokens_per_question_avg"]),
        "latency_s": latency_avg_ms / 1000.0,
        "latency_ms_avg_metrics": float(metrics["latency_ms_avg"]),
        "latency_ms_avg_recomputed": latency_avg_ms,
        "models": models,
        "not_in_corpus_answers": metrics.get("not_in_corpus_answers"),
        "files": [str((directory / name).relative_to(submission)) for name in SOURCE_FILES],
    }


def run_checks(rows: list[dict[str, Any]], question_qids: set[str]) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []
    for r in rows:
        name = r["label"]
        checks.append(
            (
                f"{name}: question count",
                r["questions"] == 50 and len(set(r["qids"])) == r["questions"],
                f"{r['questions']} answer rows, {len(set(r['qids']))} distinct qids",
            )
        )
        checks.append(
            (
                f"{name}: qids equal the public question set",
                set(r["qids"]) == question_qids,
                f"{len(set(r['qids']) & question_qids)} of {len(question_qids)} public qids matched",
            )
        )
        d = abs(r["accuracy_pct"] - r["accuracy_pct_recomputed"])
        checks.append(
            (
                f"{name}: accuracy equals the mean of per-question scores",
                d <= ACCURACY_TOL,
                f"score file {r['accuracy_pct']:.1f}, recomputed {r['accuracy_pct_recomputed']:.2f}",
            )
        )
        d = abs(r["tokens_per_question"] - r["tokens_per_question_metrics"])
        checks.append(
            (
                f"{name}: tokens per question equal metrics.json",
                d <= TOKEN_TOL,
                f"computed {r['tokens_per_question']:.1f}, metrics {r['tokens_per_question_metrics']:.1f}",
            )
        )
        d = abs(r["latency_ms_avg_recomputed"] - r["latency_ms_avg_metrics"])
        checks.append(
            (
                f"{name}: latency equals metrics.json",
                d <= LATENCY_TOL_MS,
                f"computed {r['latency_ms_avg_recomputed']:.1f} ms, "
                f"metrics {r['latency_ms_avg_metrics']:.1f} ms",
            )
        )
    model_sets = {tuple(r["models"]) for r in rows}
    checks.append(
        (
            "same LLM in all three pipelines (metrics.json)",
            len(model_sets) == 1 and all(model_sets),
            ", ".join(sorted({m for r in rows for m in r["models"]})) or "no model recorded",
        )
    )
    return checks


def form_values(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "pipeline": r["label"],
            "accuracy_pct": round(r["accuracy_pct"], 1),
            "tokens_per_question": round(r["tokens_per_question"]),
            "latency_s": round(r["latency_s"], 1),
        }
        for r in rows
    ]


def render_markdown(rows: list[dict[str, Any]], checks: list[tuple[str, bool, str]]) -> str:
    models = sorted({m for r in rows for m in r["models"]})
    form = form_values(rows)
    by = {v["pipeline"]: v for v in form}
    agent, graphrag, rag = by["Agentic GraphRAG"], by["GraphRAG"], by["Basic RAG"]
    lines: list[str] = [
        "# Benchmark: three pipelines on the public questions",
        "",
        "On the 50 public questions, with the same LLM and the same TigerGraph graph, the agentic "
        f"pipeline scores {agent['accuracy_pct']:.1f}%: "
        f"{agent['accuracy_pct'] - graphrag['accuracy_pct']:.0f} points above GraphRAG "
        f"({graphrag['accuracy_pct']:.1f}%) and {agent['accuracy_pct'] - rag['accuracy_pct']:.0f} above "
        f"basic RAG ({rag['accuracy_pct']:.1f}%), for "
        f"{agent['tokens_per_question'] / graphrag['tokens_per_question']:.1f} times GraphRAG's tokens "
        "per question. The accuracy comes from a deterministic scorer, every figure below is computed "
        "from the committed files, and the baselines are fixed pipelines that anyone can replay from "
        "their recorded model responses.",
        "",
        "Generated by `scripts/benchmark_summary.py` from the answer, score and metrics files in this folder "
        "and in `baselines/`. Do not edit the numbers by hand; rerun the script.",
        "",
        "## Submission form values",
        "",
        'Form: "Accuracy, tokens and latency for all 3 pipelines (RAG, GraphRAG, Agentic GraphRAG) on the 50 '
        'public questions ... Enter one number per field."',
        "",
        "| Pipeline | Accuracy (%) | Average tokens per question | Average latency per question (s) |",
        "|---|---:|---:|---:|",
    ]
    for v in form:
        lines.append(
            f"| {v['pipeline']} | {v['accuracy_pct']:.1f} | "
            f"{v['tokens_per_question']:,} | {v['latency_s']:.1f} |"
        )
    lines += [
        "",
        f"- Same LLM and same graph, public set: all three pipelines use `{', '.join(models)}` "
        "(the model id recorded in each metrics.json) and the same TigerGraph graph "
        "(`graph_counts.json`). Questions: 50 public questions; hidden questions were not run "
        "for the baselines.",
        "- Basic RAG used lexical TigerGraph retrieval (`text_search` with the question's words), "
        "because the embedding service was unavailable and no vector search was run. Its figures "
        "are for that retrieval.",
        "- Agent latency was measured on its submission run day (2026-11-30); the baselines on "
        "2026-12-04. Provider response times vary with load, so latency differences are "
        "indicative only.",
        "",
        "Accuracy is the partial-credit mean of our own scorer (`ogr.r2.score`, public set only; "
        "self-scored). Tokens are input + output as reported by the provider, averaged over the 50 "
        "answers. Latency is the mean of `latency_ms` over the 50 answers. The full table with "
        "status counts, latency percentiles, calls and run times is in "
        "[`baselines/COMPARISON.md`](baselines/COMPARISON.md).",
        "",
        "## Detail",
        "",
        "| Pipeline | Folder | Measured | Questions | Not in corpus | Accuracy (score file) "
        "| Tokens (computed) | Latency s (computed) |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        folder = "submission/round-2" if r["directory"] == "." else f"submission/round-2/{r['directory']}"
        lines.append(
            f"| {r['label']} | `{folder}` | {r['measured']} | {r['questions']} | "
            f"{r['not_in_corpus_answers']} | {r['accuracy_pct']:.1f} | "
            f"{r['tokens_per_question']:,.1f} | {r['latency_s']:.2f} |"
        )
    lines += ["", "## Source files", ""]
    for r in rows:
        lines.append(f"- {r['label']}: " + ", ".join(f"`{f}`" for f in r["files"]))
    lines += ["", "## Consistency checks", "", "| Check | Result | Detail |", "|---|---|---|"]
    for name, ok, detail in checks:
        lines.append(f"| {name} | {'PASS' if ok else '**MISMATCH**'} | {detail} |")
    lines += [
        "",
        "## Regenerate",
        "",
        "```",
        "python3 scripts/benchmark_summary.py",
        "```",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--submission", type=Path, default=DEFAULT_SUBMISSION, help="submission/round-2 folder"
    )
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS, help="public questions file")
    parser.add_argument("--out-md", type=Path, default=None, help="default: <submission>/BENCHMARK.md")
    parser.add_argument("--out-json", type=Path, default=None, help="default: <submission>/benchmark.json")
    args = parser.parse_args(argv)
    submission = args.submission.resolve()
    out_md = args.out_md or submission / "BENCHMARK.md"
    out_json = args.out_json or submission / "benchmark.json"

    rows = [summarise(submission, spec) for spec in PIPELINES]
    question_qids = {
        json.loads(line)["qid"]
        for line in args.questions.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    checks = run_checks(rows, question_qids)

    out_md.write_text(render_markdown(rows, checks), encoding="utf-8")
    payload = {
        "generated_by": "scripts/benchmark_summary.py",
        "set": "public",
        "questions": 50,
        "form": form_values(rows),
        "pipelines": {
            r["key"]: {
                "label": r["label"],
                "accuracy_pct": r["accuracy_pct"],
                "tokens_per_question": r["tokens_per_question"],
                "latency_s": r["latency_s"],
                "not_in_corpus_answers": r["not_in_corpus_answers"],
                "models": r["models"],
                "measured": r["measured"],
                "folder": r["directory"],
                "files": r["files"],
            }
            for r in rows
        },
        "checks": [{"check": n, "ok": ok, "detail": d} for n, ok, d in checks],
    }
    out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    failed = [name for name, ok, _ in checks if not ok]
    for v in form_values(rows):
        print(
            f"{v['pipeline']}: accuracy {v['accuracy_pct']:.1f}%, "
            f"tokens {v['tokens_per_question']:,}, latency {v['latency_s']:.1f} s"
        )
    print(f"wrote {out_md} and {out_json}")
    if failed:
        print("MISMATCH: " + "; ".join(failed), file=sys.stderr)
        return 1
    print(f"all {len(checks)} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
