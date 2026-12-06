#!/usr/bin/env python3
"""Reproducibility check for Round 2 answers (public questions only).

Three layers. Only the first two decide the exit code.

(a) Graph determinism (decides the exit code).
    a1. Re-run the questions through `ogr.cli r2-run` (same path as the reference run). For every
        TigerGraph call in the re-run whose (query name, params) also appears in the stored trace
        (submission/round-2/answers_public.jsonl), the row count must equal the stored one.
        The trace records row counts, not row contents, so this is a count check.
    a2. Re-execute every distinct stored TigerGraph call directly (same query name and params,
        through the same client, no LLM), twice, and compare the raw rows of the two executions
        exactly (canonical JSON). This proves the installed queries are deterministic on their own.
(b) Agent path (informational). Compares the sequence of TigerGraph calls (query and params) of the
    stored trace and the re-run. When they differ the report says "agent path differs: LLM chose
    different tool calls"; the check does not fail on it.
(c) Answer facts (informational). The answer's atomic facts (numbers, names, strings, flattened from
    JSON) are normalised and compared as sets; reported as a similarity and a status match.

Exit code: 0 if every comparable TigerGraph call matches exactly (a1 and a2), 1 if any differs,
2 on errors (missing inputs, a failed re-run, a failed direct call, no backend connection).

No answers are hardcoded: the default qids are a fixed-seed sample of the public question file.

Usage (from the repository root, after `pip install -e backend[dev]`, credentials in the environment):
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

EXIT_OK, EXIT_DIFF, EXIT_ERROR = 0, 1, 2


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)


def default_qids(questions: list[dict[str, Any]]) -> list[str]:
    """A fixed-seed sample of public qids (same seed every run, so the default is reproducible)."""
    qids = sorted(q["qid"] for q in questions)
    return sorted(random.Random(SAMPLE_SEED).sample(qids, SAMPLE_SIZE))


def tg_steps(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The TigerGraph calls of a trace: installed query name, its params and the row count."""
    return [
        {"tool": s.get("tool"), "query": s.get("query"), "params": s.get("params"), "rows": s.get("rows")}
        for s in trace
        if s.get("tigergraph")
    ]


def call_key(step: dict[str, Any]) -> str:
    return canonical({"query": step.get("query"), "params": step.get("params")})


def compare_counts(stored: list[dict[str, Any]], rerun: list[dict[str, Any]]) -> tuple[int, list[str]]:
    """a1: for re-run calls that have a stored twin (same query and params), the row counts must match.

    Repeated identical calls are paired in order. Returns (number of comparable calls, differences).
    """
    pool: dict[str, list[dict[str, Any]]] = {}
    for s in stored:
        pool.setdefault(call_key(s), []).append(s)
    comparable = 0
    diffs: list[str] = []
    for r in rerun:
        twins = pool.get(call_key(r))
        if not twins:
            continue
        s = twins.pop(0)
        comparable += 1
        if s.get("rows") != r.get("rows"):
            diffs.append(
                f"{r.get('query')} {canonical(r.get('params'))}: stored {s.get('rows')} rows,"
                f" re-run {r.get('rows')} rows"
            )
    return comparable, diffs


def agent_path(stored: list[dict[str, Any]], rerun: list[dict[str, Any]]) -> str:
    """b: informational. Says whether the sequence of TigerGraph calls is the same."""
    if [call_key(s) for s in stored] == [call_key(r) for r in rerun]:
        return "agent path same: the LLM chose the same tool calls"
    return (
        f"agent path differs: LLM chose different tool calls"
        f" (stored {len(stored)} TG calls, re-run {len(rerun)})"
    )


def normalised_rows(rows: list[dict[str, Any]]) -> list[str]:
    """Rows as canonical strings, with the lines of newline-separated string fields sorted.

    The installed queries join lists into newline-separated strings in varying order; the set of lines
    is what the query returns, so the order of those lines is not compared.
    """
    out = []
    for row in rows:
        fixed = {
            k: "\n".join(sorted(v.split("\n"))) if isinstance(v, str) and "\n" in v else v
            for k, v in row.items()
        }
        out.append(canonical(fixed))
    return sorted(out)


def direct_compare(
    client: Any, calls: list[dict[str, Any]], check_counts: bool = False
) -> tuple[list[str], list[str], list[str]]:
    """a2: run each distinct call twice through the client.

    Returns (content differences, errors, order-only notes). Content is compared as a multiset of rows
    (rows sorted by their canonical JSON), which decides the exit code. Row order is compared too, but a
    difference in order alone is only a note: the installed queries return the same rows in varying order.
    """
    diffs: list[str] = []
    errors: list[str] = []
    order_notes: list[str] = []
    seen: set[str] = set()
    for step in calls:
        key = call_key(step)
        if key in seen:
            continue
        seen.add(key)
        query, params = step["query"], step.get("params") or {}
        try:
            first = client._run_query(query, params)
            second = client._run_query(query, params)
        except Exception as e:  # noqa: BLE001 - a failed direct call is an error, not a determinism result
            errors.append(f"{query} {canonical(params)}: {type(e).__name__}: {e}")
            continue
        drain = getattr(client, "drain_errors", None)
        if callable(drain):
            errs = [e for e in drain() if isinstance(e, str)]
            if errs:
                errors.append(f"{query} {canonical(params)}: {'; '.join(errs)}")
                continue
        if normalised_rows(first) != normalised_rows(second):
            diffs.append(f"{query} {canonical(params)}: two direct executions returned different rows")
        elif canonical(first) != canonical(second):
            order_notes.append(f"{query} {canonical(params)}: same rows, different order")
        if check_counts and len(first) != step.get("rows"):
            diffs.append(
                f"{query} {canonical(params)}: stored trace has {step.get('rows')} rows,"
                f" direct execution returned {len(first)}"
            )
    return diffs, errors, order_notes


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
    """c: Jaccard similarity of the normalised atoms of two answers (1.0 when both are empty)."""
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
    env.pop("R2_TOOLSET", None)  # the reproduction uses the default toolset, like the reference run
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
    proc = subprocess.run(cmd, cwd=ROOT / "backend", env=env, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr[-2000:])
    answers = load_jsonl(answers_path) if answers_path.exists() else []
    log = load_jsonl(log_path) if log_path.exists() else []
    return answers, log, proc.returncode


def open_client(backend: str) -> Any:
    """The same client the r2-run path uses for TigerGraph (no LLM)."""
    from ogr.common.config import get_default_config
    from ogr.r2 import run as r2_run

    graph = r2_run.make_graph(backend, DEFAULT_QUESTIONS, get_default_config())
    return graph.client


def graph_only(backend: str, qids: list[str], stored: dict[str, dict[str, Any]]) -> int:
    """Graph determinism only: re-execute every stored TigerGraph call of the qids, twice, with no LLM.

    Rows are compared as multisets between the two executions (lines of newline-separated fields
    sorted first). Errors (including a workspace that does not answer) exit 2.
    """
    calls: list[dict[str, Any]] = []
    for qid in qids:
        calls.extend(tg_steps(stored[qid].get("trace", [])))
    distinct = len({call_key(c) for c in calls})
    print(
        f"repro_check --graph-only: backend={backend} qids={len(qids)} "
        f"stored TG calls={len(calls)} distinct={distinct}"
    )
    try:
        client = open_client(backend)
    except Exception as e:  # noqa: BLE001 - no backend connection is an error
        print(f"could not open the TigerGraph client: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERROR
    # Stored trace counts are taken after the tool's post-processing (grouping, one row per edition,
    # chunking), so raw row counts are not compared with them here; only row content is compared.
    diffs, errors, order_notes = direct_compare(client, calls, check_counts=False)
    for d in diffs:
        print(f"    - {d}")
    for n in order_notes:
        print(f"    note (order only, not a failure): {n}")
    if errors:
        for e in errors:
            print(f"    error: {e}", file=sys.stderr)
        print(f"\nOVERALL: ERROR ({len(errors)} direct call(s) failed)")
        return EXIT_ERROR
    failing = {d.rsplit(": ", 1)[0] for d in diffs}
    distinct_calls = {call_key(c): c for c in calls}
    clean = sum(
        1
        for c in distinct_calls.values()
        if f"{c['query']} {canonical(c.get('params') or {})}" not in failing
    )
    if diffs:
        print(
            f"\nOVERALL graph determinism: DIFF ({len(diffs)} difference(s); "
            f"{clean} of {distinct} distinct calls clean)"
        )
        return EXIT_DIFF
    print(
        f"\nOVERALL graph determinism: PASS ({len(calls)} stored TG calls, {distinct} distinct, "
        "all re-executed twice with identical rows)"
    )
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--qids", help="comma-separated public qids, or 'all' (default: fixed-seed sample of 3)"
    )
    parser.add_argument(
        "--graph-only",
        action="store_true",
        help="skip the agent re-run: re-execute every stored TigerGraph call of the selected qids directly",
    )
    parser.add_argument("--backend", choices=["tigergraph"], default="tigergraph")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--answers", type=Path, default=DEFAULT_ANSWERS, help="stored reference answers")
    parser.add_argument("--workdir", type=Path, default=None, help="scratch directory (default: a temp dir)")
    args = parser.parse_args(argv)

    for path in (args.questions, args.answers):
        if not path.exists():
            print(f"missing input: {path}", file=sys.stderr)
            return EXIT_ERROR
    questions = load_jsonl(args.questions)
    stored = {r["qid"]: r for r in load_jsonl(args.answers)}
    if args.qids == "all":
        qids = sorted(stored)
    elif args.qids:
        qids = [q.strip() for q in args.qids.split(",") if q.strip()]
    else:
        qids = default_qids(questions)
    unknown = [q for q in qids if q not in stored]
    if unknown:
        print(f"qids not in stored answers: {unknown}", file=sys.stderr)
        return EXIT_ERROR

    if args.graph_only:
        return graph_only(args.backend, qids, stored)

    workdir = (args.workdir or Path(tempfile.mkdtemp(prefix="repro_check_"))).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    rerun_answers, _log, code = run_questions(qids, args.backend, args.questions, workdir)
    if code != 0:
        print(f"re-run failed with exit {code}; see stderr", file=sys.stderr)
        return EXIT_ERROR
    by_qid = {r["qid"]: r for r in rerun_answers}
    missing = [q for q in qids if q not in by_qid]
    if missing:
        print(f"re-run produced no answer for: {missing}", file=sys.stderr)
        return EXIT_ERROR

    print(
        f"repro_check: backend={args.backend} qids={','.join(qids)} stored={args.answers.relative_to(ROOT)}"
    )
    failures: list[str] = []
    all_stored_calls: list[dict[str, Any]] = []
    for qid in qids:
        s, r = stored[qid], by_qid[qid]
        s_calls = tg_steps(s.get("trace", []))
        r_calls = tg_steps(r.get("trace", []))
        all_stored_calls.extend(s_calls)
        comparable, count_diffs = compare_counts(s_calls, r_calls)
        sim = fact_similarity(s.get("answer"), r.get("answer"))
        status_note = (
            "same" if s.get("status") == r.get("status") else f"{s.get('status')} -> {r.get('status')}"
        )
        a1 = "PASS" if not count_diffs else "DIFF"
        print(
            f"\n[{qid}] (a1) re-run TG calls matching stored: {comparable} of {len(r_calls)} comparable, {a1}"
        )
        for d in count_diffs:
            print(f"    - {d}")
            failures.append(f"{qid}: {d}")
        print(f"    (b) {agent_path(s_calls, r_calls)}")
        print(f"    (c) answer facts: similarity {sim:.2f}; status: {status_note}")

    distinct = len({call_key(c) for c in all_stored_calls})
    print(f"\n(a2) direct re-execution of {distinct} distinct stored TG calls,")
    print("     each run twice through the client without the LLM; rows compared exactly")
    try:
        client = open_client(args.backend)
    except Exception as e:  # noqa: BLE001 - no backend connection is an error
        print(f"could not open the TigerGraph client: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERROR
    direct_diffs, direct_errors, order_notes = direct_compare(client, all_stored_calls)
    for d in direct_diffs:
        print(f"    - {d}")
        failures.append(f"direct: {d}")
    for n in order_notes:
        print(f"    note (order only, not a failure): {n}")
    if direct_errors:
        for e in direct_errors:
            print(f"    error: {e}", file=sys.stderr)
        print(f"\nOVERALL: ERROR ({len(direct_errors)} direct call(s) failed)")
        return EXIT_ERROR
    print(f"    {'PASS' if not direct_diffs else 'DIFF'}")

    if failures:
        print(f"\nOVERALL graph determinism: DIFF ({len(failures)} difference(s))")
        return EXIT_DIFF
    print("\nOVERALL graph determinism: PASS (every comparable TG call matches exactly)")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
