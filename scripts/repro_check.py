#!/usr/bin/env python3
"""Reproducibility check for Round 2 answers (public questions only).

Re-runs a few questions through the same path as the submission (`ogr.cli r2-run`), then compares
each re-run with the stored answers in submission/round-2/answers_public.jsonl:

(a) TigerGraph tool steps: for each step with tigergraph=true, the tool name, the query name, the
    params and the row count must match the stored trace step exactly, in the same order. The trace
    records row counts, not row contents, so this is the strongest check the trace supports.
    The query log entries for the re-run are also listed (query, params, rows, ok).
(b) Answer facts: the answer's atomic facts (numbers, names, strings, flattened from JSON) are
    normalised (lower case, punctuation and spacing collapsed) and compared as sets. Reported as a
    similarity and a status match; this check is informational and does not decide the exit code.

Prints a PASS/DIFF report. Exit 0 when every re-run question's TigerGraph steps match (or it made no
TigerGraph steps at all, which is reported); exit 1 when any TigerGraph step differs; exit 2 when a
re-run fails or the inputs are missing.

No answers are hardcoded: the default qids are a fixed-seed sample of the public question file.

Usage (from the repository root, after `pip install -e backend[dev]`):
    python3 scripts/repro_check.py --backend tigergraph
    python3 scripts/repro_check.py --qids r2-pub-001,r2-pub-017,r2-pub-028 --backend tigergraph
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUESTIONS = ROOT / "docs" / "round-2" / "data" / "questions_public.jsonl"
DEFAULT_ANSWERS = ROOT / "submission" / "round-2" / "answers_public.jsonl"
SAMPLE_SEED = 20261129
SAMPLE_SIZE = 3


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def default_qids(questions: list[dict[str, Any]]) -> list[str]:
    """A fixed-seed sample of public qids (same seed every run, so the default is reproducible)."""
    qids = sorted(q["qid"] for q in questions)
    return sorted(random.Random(SAMPLE_SEED).sample(qids, SAMPLE_SIZE))


def tg_steps(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The TigerGraph tool steps of a trace, reduced to the fields that must match."""
    return [
        {"tool": s.get("tool"), "query": s.get("query"), "params": s.get("params"), "rows": s.get("rows")}
        for s in trace
        if s.get("tigergraph")
    ]


def compare_tg(stored: list[dict[str, Any]], rerun: list[dict[str, Any]]) -> list[str]:
    """Differences between the stored and re-run TigerGraph steps; empty list means exact match."""
    diffs: list[str] = []
    if len(stored) != len(rerun):
        diffs.append(f"TG step count {len(stored)} stored vs {len(rerun)} re-run")
    for i, (a, b) in enumerate(zip(stored, rerun, strict=False), start=1):
        if a != b:
            diffs.append(
                f"TG step {i}: stored {json.dumps(a, sort_keys=True)}"
                f" vs re-run {json.dumps(b, sort_keys=True)}"
            )
    return diffs


def atoms(value: Any) -> set[str]:
    """Flatten a JSON answer into normalised atomic strings (lower case, punctuation collapsed)."""
    out: set[str] = set()

    def walk(v: Any) -> None:
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif v is None:
            return
        else:
            text = str(v).lower()
            text = re.sub(r"[^\w\s.+-]", " ", text)
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                out.add(text)

    walk(value)
    return out


def fact_similarity(stored: Any, rerun: Any) -> float:
    """Jaccard similarity of the normalised atoms of two answers (1.0 when both are empty)."""
    a, b = atoms(stored), atoms(rerun)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def run_questions(
    qids: list[str], backend: str, questions: Path, workdir: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Re-run the qids through `ogr.cli r2-run`; returns (answers, query log entries, exit code)."""
    workdir = workdir.resolve()  # the subprocess runs from backend/, so relative paths would break
    questions = questions.resolve()
    answers_path = workdir / "rerun_answers.jsonl"
    log_path = workdir / "rerun_query_log.jsonl"
    env = dict(os.environ)
    env.pop("R2_TOOLSET", None)  # the reproduction uses the default toolset, like the submission run
    env["R2_QUERY_LOG"] = str(log_path)
    env["PYTHONPATH"] = str(ROOT / "backend" / "src") + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [
        sys.executable,
        "-m",
        "ogr.cli",
        "r2-run",
        "--backend",
        backend,
        "--questions",
        str(questions),
        "--out",
        str(answers_path),
        "--qids",
        ",".join(qids),
        "--workers",
        "1",
    ]
    proc = subprocess.run(cmd, cwd=ROOT / "backend", env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr[-2000:])
    answers = load_jsonl(answers_path) if answers_path.exists() else []
    log = load_jsonl(log_path) if log_path.exists() else []
    return answers, log, proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--qids", help="comma-separated public qids (default: fixed-seed sample of 3)")
    parser.add_argument("--backend", choices=["tigergraph", "local"], default="tigergraph")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--answers", type=Path, default=DEFAULT_ANSWERS, help="stored submission answers")
    parser.add_argument("--workdir", type=Path, default=None, help="scratch directory (default: a temp dir)")
    args = parser.parse_args(argv)

    for path in (args.questions, args.answers):
        if not path.exists():
            print(f"missing input: {path}", file=sys.stderr)
            return 2
    questions = load_jsonl(args.questions)
    stored = {r["qid"]: r for r in load_jsonl(args.answers)}
    qids = [q.strip() for q in args.qids.split(",") if q.strip()] if args.qids else default_qids(questions)
    unknown = [q for q in qids if q not in stored]
    if unknown:
        print(f"qids not in stored answers: {unknown}", file=sys.stderr)
        return 2

    workdir = (args.workdir or Path(tempfile.mkdtemp(prefix="repro_check_"))).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    rerun, log, code = run_questions(qids, args.backend, args.questions, workdir)
    if code != 0:
        print(f"re-run failed with exit {code}; see stderr", file=sys.stderr)
        return 2
    by_qid = {r["qid"]: r for r in rerun}
    missing = [q for q in qids if q not in by_qid]
    if missing:
        print(f"re-run produced no answer for: {missing}", file=sys.stderr)
        return 2

    print(
        f"repro_check: backend={args.backend} qids={','.join(qids)} stored={args.answers.relative_to(ROOT)}"
    )
    graph_ok = True
    for qid in qids:
        s, r = stored[qid], by_qid[qid]
        tg_diffs = compare_tg(tg_steps(s.get("trace", [])), tg_steps(r.get("trace", [])))
        n_tg = len(tg_steps(r.get("trace", [])))
        tg_status = "PASS" if not tg_diffs else "DIFF"
        graph_ok = graph_ok and not tg_diffs
        sim = fact_similarity(s.get("answer"), r.get("answer"))
        status_note = (
            "same" if s.get("status") == r.get("status") else f"{s.get('status')} -> {r.get('status')}"
        )
        print(
            f"\n[{qid}] graph rows: {tg_status} ({n_tg} TG steps re-run)"
            f"  answer facts: similarity {sim:.2f}  status: {status_note}"
        )
        for d in tg_diffs:
            print(f"    - {d}")
        for entry in (e for e in log if e.get("qid") == qid):
            print(
                f"    log: step {entry.get('step')} {entry.get('query')}"
                f" rows={entry.get('rows')} ok={entry.get('ok')}"
            )

    print(f"\nOVERALL graph rows: {'PASS' if graph_ok else 'DIFF'}")
    return 0 if graph_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
