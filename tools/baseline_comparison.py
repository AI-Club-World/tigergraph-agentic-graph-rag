#!/usr/bin/env python3
"""Print the agent / graphrag / rag comparison table (Markdown) from the committed answer, score and
metrics files."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "submission" / "round-2"
GOLD = ROOT.parent.parent / "docs" / "round-2" / "data" / "questions_public.jsonl"
ARMS = [("Agent (submitted)", ROOT), ("GraphRAG", ROOT / "baselines" / "graphrag"),
        ("Basic RAG", ROOT / "baselines" / "rag")]


def rows(p):
    return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]


gold = {g["qid"]: g for g in rows(GOLD)}
cells = {}
for name, d in ARMS:
    answers = {a["qid"]: a for a in rows(d / "answers_public.jsonl")}
    m = json.loads((d / "metrics.json").read_text())["public"]
    per_q = json.loads((d / "score_public.json").read_text())["per_question"]
    status_ok = sum(1 for q, g in gold.items() if answers[q]["status"] == g["status"])
    exact = sum(1 for v in per_q.values() if v >= 0.999)
    cells[name] = {
        "Accuracy, partial credit (own scorer, mean per question)": f"{m['accuracy_pct']:.1f}%",
        "Exact (per-question score 1.0)": f"{exact} / {len(per_q)}",
        "Status accuracy (status equals gold)": f"{status_ok} / {len(gold)}",
        "Statuses answered / partial / not_in_corpus": " / ".join(
            str(sum(1 for a in answers.values() if a["status"] == s))
            for s in ("answered", "partial", "not_in_corpus")),
        "Tokens per question (average)": f"{m['tokens_per_question_avg']:,.0f}",
        "Tokens, total": f"{m['input_tokens_total'] + m['output_tokens_total']:,}",
        "Latency average (s)": f"{m['latency_ms_avg'] / 1000:.1f}",
        "Latency p50 (s)": f"{m['latency_ms_p50'] / 1000:.1f}",
        "Latency p95 (s)": f"{m['latency_ms_p95'] / 1000:.1f}",
        "LLM calls per question": f"{m['llm_calls_per_question_avg']:.2f}",
        "TigerGraph queries per question": f"{m['tigergraph_queries_per_question_avg']:.2f}",
        "Trace steps per question": f"{m['trace_steps_per_question_avg']:.2f}",
        "Run time (s)": f"{m['total_run_time_s']:.0f}",
        "Cost (USD, from configured prices)": (
            f"{m['cost_usd_total']:.4f}" if m["cost_usd_total"] else "not computed (no prices configured)"),
    }
names = [n for n, _ in ARMS]
print("| | " + " | ".join(names) + " |")
print("|---|" + "---:|" * len(names))
for key in cells[names[0]]:
    print(f"| {key} | " + " | ".join(cells[n][key] for n in names) + " |")
