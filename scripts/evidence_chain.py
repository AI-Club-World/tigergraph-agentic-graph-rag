#!/usr/bin/env python3
"""Evidence chain of a Round 2 answer, offline: question -> tool calls -> cited documents -> answer.

Reads an answers file (each line carries its trace), optionally the TigerGraph query log (adds the
call timestamp and ok flag) and, optionally, the corpus (adds each cited document's title and, for the
dated source records, authority, published time and any "effective ..." statement). Nothing is
called: no LLM, no TigerGraph.

The answers file does not store the question text. Pass `--questions` with a PUBLIC questions file to
show it; a file whose name contains "hidden" is refused, so this script never opens the hidden
questions.

Usage:
    python3 scripts/evidence_chain.py --answers submission/round-2/answers_public.jsonl --qid r2-pub-006
    python3 scripts/evidence_chain.py --answers ... --corpus docs/round-2/data/corpus.jsonl --out chain.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_EFFECTIVE = re.compile(r"effective[^.\n]{0,120}", re.IGNORECASE)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def load_questions(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    if "hidden" in path.name.lower():
        raise SystemExit("refusing to read a hidden questions file")
    return {r["qid"]: r.get("question", "") for r in _load_jsonl(path) if r.get("qid")}


def load_log(path: Path | None) -> dict[tuple[str, int], dict[str, Any]]:
    if path is None or not path.exists():
        return {}
    return {(r.get("qid", ""), int(r.get("step", 0))): r for r in _load_jsonl(path)}


def load_corpus(path: Path | None) -> dict[str, dict[str, str]]:
    """doc_id -> {title, authority, published, effective}; authority/published only for source records."""
    if path is None or not path.exists():
        return {}
    docs: dict[str, dict[str, str]] = {}
    for rec in _load_jsonl(path):
        doc_id = str(rec.get("doc_id", ""))
        if doc_id:
            docs[doc_id] = {"title": str(rec.get("title", "")), "text": str(rec.get("text", ""))}
    try:  # enrich dated source records with their classified authority and publication time
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))
        from ogr.r2.corpus_model import build_model

        for s in build_model(path).sources:
            info = docs.setdefault(s.doc_id, {"title": s.title, "text": s.text})
            info["authority"] = s.authority
            info["published"] = s.published_at or s.published_text
            m = _EFFECTIVE.search(s.text)
            if m:
                info["effective"] = m.group(0).strip()
    except Exception as e:  # noqa: BLE001 - enrichment is optional; the chain still renders
        print(f"note: source-record details unavailable ({type(e).__name__}: {e})", file=sys.stderr)
    return docs


def _cell(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text.replace("|", "\\|").replace("\n", " ")


def render(rec: dict[str, Any], question: str, log: dict[tuple[str, int], dict[str, Any]],
           corpus: dict[str, dict[str, str]]) -> str:
    qid = rec["qid"]
    shown_question = question or "(not stored in the answers file; pass --questions)"
    out = [f"## {qid}", "", f"**Question:** {shown_question}", ""]
    out += ["### Steps", "", "| # | tool | TigerGraph | query | params | rows | ms | tokens in/out | note |",
            "|---|---|---|---|---|---|---|---|---|"]
    for s in rec.get("trace", []):
        entry = log.get((qid, int(s.get("step", 0))))
        query = s.get("query", "")
        if s.get("tigergraph") and entry:
            query = f"{query} @ {entry.get('ts', '')}" + ("" if entry.get("ok", True) else " (FAILED)")
        tokens = f"{s['input_tokens']}/{s['output_tokens']}" if "input_tokens" in s else ""
        who = f" [{s['provider']}]" if s.get("provider") else ""
        out.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            s.get("step", ""), _cell(str(s.get("tool", "")) + who), "yes" if s.get("tigergraph") else "no",
            _cell(query), _cell(s.get("params", "")), s.get("rows", ""), s.get("ms", ""), tokens,
            _cell(s.get("note", ""))))
    out += ["", "### Cited documents", ""]
    cites = rec.get("citations") or []
    if not cites:
        out.append("_none_")
    for d in cites:
        info = corpus.get(d, {})
        bits = [f"`{d}`"]
        if info.get("title"):
            bits.append(info["title"])
        for key in ("authority", "published", "effective"):
            if info.get(key):
                bits.append(f"{key}: {info[key]}")
        out.append("- " + " — ".join(bits))
    out += ["", "### Result", "", f"**Status:** {rec.get('status')}", "",
            f"**Answer:** {_cell(rec.get('answer')) if rec.get('answer') is not None else 'null'}", "",
            f"**Explanation:** {rec.get('explanation', '')}", "",
            (f"Tokens {rec.get('input_tokens', 0)} in / {rec.get('output_tokens', 0)} out; "
             f"latency {rec.get('latency_ms', 0)} ms."), ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render the evidence chain of Round 2 answers as Markdown.")
    ap.add_argument("--answers", required=True, type=Path, help="answers JSONL (traces inside)")
    ap.add_argument("--qid", default="all", help="one qid, or 'all' (default)")
    ap.add_argument("--query-log", type=Path, default=None,
                    help="tg_query_log.jsonl (adds timestamps)")
    ap.add_argument("--corpus", type=Path, default=None,
                    help="corpus.jsonl (adds titles, authority, dates)")
    ap.add_argument("--questions", type=Path, default=None,
                    help="a PUBLIC questions file (adds the question)")
    ap.add_argument("--out", type=Path, default=None, help="write here instead of stdout")
    args = ap.parse_args(argv)

    records = _load_jsonl(args.answers)
    if args.qid != "all":
        records = [r for r in records if r.get("qid") == args.qid]
        if not records:
            print(f"qid {args.qid} not found in {args.answers}", file=sys.stderr)
            return 2
    questions = load_questions(args.questions)
    log = load_log(args.query_log)
    corpus = load_corpus(args.corpus)
    rendered = (render(r, questions.get(r["qid"], ""), log, corpus) for r in records)
    text = "# Evidence chain\n\n" + "\n".join(rendered)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
