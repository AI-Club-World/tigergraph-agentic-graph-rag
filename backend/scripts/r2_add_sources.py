"""Add the source-resolution layer to an existing Round-2 graph, additively.

    python scripts/r2_add_sources.py [--corpus docs/round-2/data/corpus.jsonl] [--dry-run]

Writes nothing but new data: one schema change job that ADDS two edge types (when missing), the
query r2_event_resolution, Source vertices, Document -FROM_SOURCE-> Source edges and the
RECORD_SUPERSEDES / RECORD_CONTRADICTS edges. Nothing is dropped, no existing type or query is
altered or reinstalled. It prints the graph counts before and after and fails (exit 1) when any
count that should not change did change.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ogr.common.config import get_default_config
from ogr.graph.client import TigerGraphClient
from ogr.graph.schema import install_r2_sources
from ogr.r2.build import load_r2_sources, settled_graph_counts
from ogr.r2.corpus_model import build_model
from ogr.r2.resolution import derive_resolution

NEW_OR_GROWING = {"vertices": {"Source"}, "edges": {"FROM_SOURCE", "reverse_FROM_SOURCE", "RECORD_SUPERSEDES",
                                      "reverse_RECORD_SUPERSEDES", "RECORD_CONTRADICTS"}}


def main() -> int:
    ap = argparse.ArgumentParser()
    root = Path(__file__).resolve().parents[2]
    ap.add_argument("--corpus", default=str(root / "docs/round-2/data/corpus.jsonl"))
    ap.add_argument("--dry-run", action="store_true", help="derive and print the edges; touch nothing")
    args = ap.parse_args()
    model = build_model(args.corpus)
    res = derive_resolution(model)
    derived = {"Source": len(res.sources), "FROM_SOURCE": len(res.from_source),
               "RECORD_SUPERSEDES": len(res.supersedes), "RECORD_CONTRADICTS": len(res.contradicts)}
    if args.dry_run:
        print(json.dumps(derived, indent=2))
        return 0
    client = TigerGraphClient(get_default_config())
    before = settled_graph_counts(client)
    install_r2_sources(client)
    load_r2_sources(client, model)
    after = settled_graph_counts(client)
    changed = {}
    for kind in ("vertices", "edges"):
        for name in sorted(set(before[kind]) | set(after[kind])):
            if before[kind].get(name) != after[kind].get(name):
                changed[f"{kind}.{name}"] = [before[kind].get(name), after[kind].get(name)]
    unexpected = {k: v for k, v in changed.items()
                  if k.split(".", 1)[1] not in NEW_OR_GROWING[k.split(".", 1)[0]]}
    print(json.dumps({"derived": derived, "changed": changed, "unexpected_changes": unexpected,
                      "after": {k: after[k] for k in after}}, indent=2, sort_keys=True))
    return 1 if unexpected else 0


if __name__ == "__main__":
    sys.exit(main())
