#!/usr/bin/env python3
"""Offline token measurement for R2_COMPRESS (no model call, no TigerGraph call).

Counts, with the cl100k_base tokenizer (a proxy: the model's own tokenizer differs), the per-call fixed cost
(system prompt + tool specs) and the tool results the agent feeds back, with the flag off and on.
Usage (from backend/): python3 ../scripts/measure_compress.py ../docs/round-2/data/corpus.jsonl
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import tiktoken

from ogr.r2 import agent
from ogr.r2.compress import TERSE_SYSTEM_PROMPT, compressed_spec
from ogr.r2.corpus_model import build_model
from ogr.r2.local_graph import LocalR2Graph
from ogr.r2.tools import TOOL_SPECS, ToolContext, active_specs, run_tool
from ogr.r2.trace import TraceRecorder

ENC = tiktoken.get_encoding("cl100k_base")
CALLS = [
    ("find_events", {"sport": "Athletics", "event_contains": "800"}),
    ("medals_by_nation", {"sport": "Athletics", "medal": "gold"}),
    ("event_series", {"event_contains": "Men's 100 metres"}),
    ("source_records", {"event_contains": "Men's 100 metres"}),
    ("text_search", {"terms": ["Ereng"]}),
]


def tokens(text: str) -> int:
    return len(ENC.encode(text))


def results(graph, flag: str) -> list[int]:
    os.environ["R2_COMPRESS"] = flag
    out = []
    for name, args in CALLS:
        text = run_tool(graph, name, args, TraceRecorder("m"), ToolContext())
        out.append(tokens(text))
    return out


def main(corpus: str) -> int:
    graph = LocalR2Graph(build_model(corpus))
    report = {}
    for flag in ("0", "1"):
        os.environ["R2_COMPRESS"] = flag
        prompt = agent.system_prompt()
        specs = json.dumps(active_specs(), ensure_ascii=False)
        report[flag] = {"prompt_tokens": tokens(prompt), "tool_spec_tokens": tokens(specs),
                        "result_tokens": results(graph, flag)}
    off, on = report["0"], report["1"]
    fixed_off = off["prompt_tokens"] + off["tool_spec_tokens"]
    fixed_on = on["prompt_tokens"] + on["tool_spec_tokens"]
    print(json.dumps(report, indent=2))
    print(f"fixed per-call tokens: {fixed_off} -> {fixed_on} ({100 * (fixed_on - fixed_off) / fixed_off:+.1f}%)")
    print(f"result tokens (sum of {len(CALLS)} calls): {sum(off['result_tokens'])} -> {sum(on['result_tokens'])}")
    print(f"prompt tokens: {off['prompt_tokens']} -> {on['prompt_tokens']}; "
          f"terse prompt length {len(TERSE_SYSTEM_PROMPT)} chars; spec sample {compressed_spec(TOOL_SPECS[0])['function']['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else str(Path("docs/round-2/data/corpus.jsonl"))))
