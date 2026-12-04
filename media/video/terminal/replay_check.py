#!/usr/bin/env python3
"""Compare a strict replay of one answer with the run it replays. Prints the qid, the status and match lines only:
never the question or the answer text.
Usage: python3 media/video/terminal/replay_check.py QID recorded_answers.jsonl replay_answers.jsonl replay_tg_log.jsonl"""
import json
import sys
from pathlib import Path

qid, recorded_path, replay_path, log_path = sys.argv[1:5]
read = lambda p: [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]
shipped = next(r for r in read(recorded_path) if r["qid"] == qid)
replay = next(r for r in read(replay_path) if r["qid"] == qid)
calls = lambda r: [(s.get("query"), json.dumps(s.get("params"), sort_keys=True), s.get("rows")) for s in r["trace"] if s.get("tigergraph")]
checks = {
    "status": shipped["status"] == replay["status"],
    "answer": shipped["answer"] == replay["answer"],
    "citations": shipped["citations"] == replay["citations"],
    f"{len(calls(shipped))} TigerGraph calls (query, parameters, rows)": calls(shipped) == calls(replay),
}
print(f"{qid}: recorded status {shipped['status']}, replay status {replay['status']}")
for name, same in checks.items():
    print(f"  {name:<46}{'identical' if same else 'DIFFERENT'}")
logged = sum(1 for x in read(log_path) if x.get("qid") == qid)
print(f"  query log lines written by the replay: {logged}")
print("strict replay: " + ("MATCH" if all(checks.values()) else "MISMATCH"))
sys.exit(0 if all(checks.values()) else 1)
