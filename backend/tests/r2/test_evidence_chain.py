"""scripts/evidence_chain.py: offline Markdown evidence chain; never reads hidden questions."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "evidence_chain.py"
spec = importlib.util.spec_from_file_location("evidence_chain", SCRIPT)
ec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ec)

REC = {"qid": "q1", "status": "answered", "answer": {"venue": "Carson | Velodrome"}, "explanation": "why",
       "citations": ["D1", "D9"], "input_tokens": 30, "output_tokens": 5, "latency_ms": 900,
       "trace": [
           {"step": 1, "tool": "plan", "tigergraph": False, "input_tokens": 30, "output_tokens": 5, "ms": 400,
            "provider": "primary", "model": "m"},
           {"step": 2, "tool": "find_events", "tigergraph": True, "query": "r2_find_events",
            "params": {"sport": "x"}, "rows": 3, "ms": 40}]}


def _write(path: Path, rows) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def test_renders_steps_log_citations_and_result(tmp_path, capsys):
    answers = _write(tmp_path / "a.jsonl", [REC])
    log = _write(tmp_path / "log.jsonl", [{"qid": "q1", "step": 2, "ts": "2026-01-01T00:00:00.000Z", "ok": True}])
    corpus = _write(tmp_path / "c.jsonl", [{"doc_id": "D1", "title": "Venue assignment", "text": "x"}])
    questions = _write(tmp_path / "questions_public.jsonl", [{"qid": "q1", "question": "Where?"}])
    assert ec.main(["--answers", str(answers), "--query-log", str(log), "--corpus", str(corpus),
                    "--questions", str(questions)]) == 0
    out = capsys.readouterr().out
    assert "**Question:** Where?" in out and "r2_find_events @ 2026-01-01T00:00:00.000Z" in out
    assert "`D1` — Venue assignment" in out and "`D9`" in out
    assert "primary" in out and "Carson \\| Velodrome" in out and "**Status:** answered" in out


def test_out_file_and_unknown_qid(tmp_path):
    answers = _write(tmp_path / "a.jsonl", [REC])
    target = tmp_path / "chain.md"
    assert ec.main(["--answers", str(answers), "--qid", "q1", "--out", str(target)]) == 0
    assert target.read_text(encoding="utf-8").startswith("# Evidence chain")
    assert ec.main(["--answers", str(answers), "--qid", "nope"]) == 2


def test_hidden_questions_file_is_refused(tmp_path):
    answers = _write(tmp_path / "a.jsonl", [REC])
    hidden = _write(tmp_path / "questions_hidden.jsonl", [{"qid": "q1", "question": "secret"}])
    with pytest.raises(SystemExit):
        ec.main(["--answers", str(answers), "--questions", str(hidden)])
