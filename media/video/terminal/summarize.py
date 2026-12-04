#!/usr/bin/env python3
"""One line per answer: qid, status, tokens in/out, latency, TigerGraph queries, citations. No question text.
Usage: python3 media/video/terminal/summarize.py answers.jsonl"""
import json
import sys

print(f"{'qid':<12}{'status':<15}{'tokens in/out':<16}{'latency':>9}  {'TG queries':<11}citations")
for line in open(sys.argv[1], encoding="utf-8"):
    if not line.strip():
        continue
    r = json.loads(line)
    tg = sum(1 for s in r.get("trace", []) if s.get("tigergraph"))
    print(f"{r['qid']:<12}{r['status']:<15}{r['input_tokens']:>6,} / {r['output_tokens']:<6,}{r['latency_ms'] / 1000:>7.1f} s  {tg:<11}{len(r.get('citations') or [])}")
