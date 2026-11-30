#!/usr/bin/env python3
"""Remove the experimental graph layers added on top of the submitted graph. DRY-RUN BY DEFAULT.

    python3 scripts/remove_experimental_layers.py --layer vectors|sources|all            # dry run: plan only
    python3 scripts/remove_experimental_layers.py --layer all --execute [--baseline counts.json]

Layers (each is ADDITIVE to the graph the tagged submission serves; this undoes exactly that):

  vectors  (R2_SEMANTIC_SEARCH, `./build.sh --embeddings-only`)
           - every Embedding_BGELarge vertex, and with it its HAS_EMBEDDING / reverse edges
           - the query r2_semantic_search
           The vertex and edge TYPES are part of the Round-1 schema and stay (empty, as before).
  sources  (R2_SOURCE_RESOLUTION, branch r2-graph-sources: backend/scripts/r2_add_sources.py)
           - the query r2_event_resolution
           - the schema change job definition add_r2_sources (it blocks re-creating the edge types)
           - the edge types RECORD_SUPERSEDES (and reverse) and RECORD_CONTRADICTS, with their edges
           - every Source vertex, and with it its FROM_SOURCE / reverse edges
           The Source vertex type and FROM_SOURCE edge type exist in schema_round2.gsql and stay.

Safety:
  * Without --execute nothing is written: it connects read-only, prints the counts and the steps.
  * It only ever touches the objects named above. Before the submitted baseline, Source and
    Embedding_BGELarge held 0 vertices, so deleting all of their vertices removes only layer data;
    --baseline (a graph_counts.json taken before the layers) is compared with the counts afterwards and
    the exit code is 1 on any difference outside the layers' own types.
  * Steps are idempotent: an object that is already gone is reported and skipped.
  * Dropping the RECORD_* edge types is a schema change on the live graph; the script prints that step
    separately and --keep-edge-types skips it (the edges' data is then left in place, inert).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GRAPH_DEFAULT = "OlympicGraphRAG"

LAYER_VERTEX_TYPES = {"vectors": ["Embedding_BGELarge"], "sources": ["Source"]}
LAYER_QUERIES = {"vectors": ["r2_semantic_search"], "sources": ["r2_event_resolution"]}
SOURCES_EDGE_TYPES = ["RECORD_SUPERSEDES", "reverse_RECORD_SUPERSEDES", "RECORD_CONTRADICTS"]
# Counts that the layers legitimately change (everything else must equal the baseline).
LAYER_COUNT_KEYS = {
    "vertices": {"Embedding_BGELarge", "Source"},
    "edges": {"HAS_EMBEDDING", "reverse_HAS_EMBEDDING", "FROM_SOURCE", "reverse_FROM_SOURCE",
              "RECORD_SUPERSEDES", "reverse_RECORD_SUPERSEDES", "RECORD_CONTRADICTS"},
}


@dataclass
class Step:
    layer: str
    what: str
    present: Callable[[], bool]
    apply: Callable[[], str]
    schema_change: bool = False


def drop_edges_job(graph: str, edge_types: list[str]) -> str:
    """GSQL dropping the layer edge types (a reverse edge goes with its forward one)."""
    forward = [e for e in edge_types if not e.startswith("reverse_")]
    body = "\n".join(f"  DROP EDGE {e};" for e in forward)
    return (f"USE GRAPH {graph}\nDROP JOB remove_r2_sources\n"
            f"CREATE SCHEMA_CHANGE JOB remove_r2_sources FOR GRAPH {graph} {{\n{body}\n}}\n"
            f"RUN SCHEMA_CHANGE JOB remove_r2_sources\nDROP JOB remove_r2_sources")


def _job_exists(conn: Any, graph: str) -> bool:
    out = str(conn.gsql(f"USE GRAPH {graph}\nSHOW JOB add_r2_sources"))
    return "CREATE SCHEMA_CHANGE JOB add_r2_sources" in out


def build_plan(conn: Any, graph: str, layers: list[str], keep_edge_types: bool) -> list[Step]:
    def queries() -> set[str]:
        return {n.rsplit("/", 1)[-1] for n in (conn.getInstalledQueries() or [])}

    def edge_types() -> set[str]:
        try:
            return set(conn.getEdgeTypes(force=True))
        except TypeError:
            return set(conn.getEdgeTypes())

    def count(vtype: str) -> int:
        try:
            return int(conn.getVertexCount(vtype) or 0)
        except Exception:  # noqa: BLE001 - a missing type counts as 0
            return 0

    steps: list[Step] = []
    for layer in layers:
        if layer == "sources":   # the query reads the edges: drop it first
            steps.append(Step("sources", "DROP QUERY r2_event_resolution",
                              lambda: "r2_event_resolution" in queries(),
                              lambda: conn.gsql(f"USE GRAPH {graph}\nDROP QUERY r2_event_resolution")))
            if not keep_edge_types:
                steps.append(Step(
                    "sources", "DROP JOB add_r2_sources (the layer's schema change job definition, no data)",
                    lambda: _job_exists(conn, graph),
                    lambda: conn.gsql(f"USE GRAPH {graph}\nDROP JOB add_r2_sources")))
                steps.append(Step(
                    "sources", "schema change: DROP EDGE RECORD_SUPERSEDES (+reverse), RECORD_CONTRADICTS",
                    lambda: bool(set(SOURCES_EDGE_TYPES) & edge_types()),
                    lambda: conn.gsql(drop_edges_job(graph, SOURCES_EDGE_TYPES)), schema_change=True))
        for vtype in LAYER_VERTEX_TYPES[layer]:
            steps.append(Step(layer, f"delete all {vtype} vertices (and the edges touching them)",
                              lambda vtype=vtype: count(vtype) > 0,
                              lambda vtype=vtype: f"deleted {conn.delVertices(vtype)} {vtype} vertices"))
        if layer == "vectors":
            steps.append(Step("vectors", "DROP QUERY r2_semantic_search",
                              lambda: "r2_semantic_search" in queries(),
                              lambda: conn.gsql(f"USE GRAPH {graph}\nDROP QUERY r2_semantic_search")))
    return steps


def compare_counts(baseline: dict[str, dict[str, int]], now: dict[str, dict[str, int]]) -> dict[str, list]:
    """Counts that differ from the baseline outside the layers' own types."""
    drift: dict[str, list] = {}
    for kind in ("vertices", "edges"):
        for name in sorted(set(baseline.get(kind, {})) | set(now.get(kind, {}))):
            if name in LAYER_COUNT_KEYS[kind]:
                continue
            if baseline.get(kind, {}).get(name, 0) != now.get(kind, {}).get(name, 0):
                drift[f"{kind}.{name}"] = [baseline.get(kind, {}).get(name), now.get(kind, {}).get(name)]
    return drift


def current_counts(conn: Any) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {"vertices": {}, "edges": {}}
    for key, method in (("vertices", "getVertexCount"), ("edges", "getEdgeCount")):
        counts = getattr(conn, method)("*")
        out[key] = {k: int(v) for k, v in sorted(counts.items())}
    return out


def main(argv: list[str] | None = None, conn: Any | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--layer", choices=["vectors", "sources", "all"], required=True)
    ap.add_argument("--execute", action="store_true", help="actually remove (default: dry run)")
    ap.add_argument("--baseline", type=Path, default=None,
                    help="graph_counts.json from before the layers; checked after --execute")
    ap.add_argument("--keep-edge-types", action="store_true",
                    help="sources: do not drop the RECORD_* edge types (no schema change)")
    ap.add_argument("--graph", default=GRAPH_DEFAULT)
    args = ap.parse_args(argv)
    layers = ["vectors", "sources"] if args.layer == "all" else [args.layer]

    if conn is None:
        repo = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(repo / "backend" / "src"))
        from ogr.common.config import get_default_config
        from ogr.graph.client import TigerGraphClient
        client = TigerGraphClient(get_default_config())
        client._ensure_connection()
        conn = client.conn
        if conn is None:
            print("no TigerGraph connection (TG_* variables)", file=sys.stderr)
            return 2

    mode = "EXECUTE" if args.execute else "DRY RUN (nothing is written)"
    print(f"remove_experimental_layers: layers={layers} mode={mode}")
    before = current_counts(conn)
    watched = {t for layer in layers for t in LAYER_VERTEX_TYPES[layer]}
    print("layer vertex counts now:", json.dumps({t: before["vertices"].get(t, 0) for t in sorted(watched)}))
    steps = build_plan(conn, args.graph, layers, args.keep_edge_types)
    failed = 0
    for n, step in enumerate(steps, 1):
        here = step.present()
        tag = "  [schema change on the live graph]" if step.schema_change else ""
        print(f"{n}. [{step.layer}] {step.what}: {'PRESENT' if here else 'already absent, skipped'}{tag}")
        if args.execute and here:
            try:
                print("   ->", str(step.apply())[:200].replace("\n", " "))
            except Exception as e:  # noqa: BLE001 - report and continue with the other steps
                failed += 1
                print(f"   -> FAILED: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr)
    if not args.execute:
        print("dry run: no changes made. Re-run with --execute to apply.")
        return 0
    after = current_counts(conn)
    print("counts after:", json.dumps(after, sort_keys=True))
    if args.baseline:
        drift = compare_counts(json.loads(args.baseline.read_text(encoding="utf-8")), after)
        print("drift from baseline outside the layers:", json.dumps(drift) if drift else "none")
        failed += bool(drift)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
