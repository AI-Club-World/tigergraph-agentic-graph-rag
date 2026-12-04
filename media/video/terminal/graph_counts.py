#!/usr/bin/env python3
"""Read-only check against the LIVE TigerGraph graph: vertex counts by type, compared with the counts shipped in
submission/round-2/graph_counts.json. It never writes to the graph and prints no host or credential.
Usage (repository root, TG_* in the environment or .env): python3 media/video/terminal/graph_counts.py"""
import json
import sys
from pathlib import Path

from ogr.common.config import get_default_config
from ogr.graph.client import TigerGraphClient
from ogr.r2.build import graph_counts

ROOT = Path(__file__).resolve().parents[3]
TYPES = ["Document", "Chunk", "OlympicEvent", "Athlete", "SourceRecord", "Entity", "Claim"]

shipped = json.loads((ROOT / "submission/round-2/graph_counts.json").read_text())["vertices"]
live = graph_counts(TigerGraphClient(get_default_config()))["vertices"]
if not live:
    sys.exit("no vertex counts returned by the live graph")
print(f"{'vertex type':<14}{'live':>9}{'shipped':>10}")
ok = True
for t in TYPES:
    same = live.get(t) == shipped.get(t)
    ok &= same
    print(f"{t:<14}{live.get(t, 0):>9,}{shipped.get(t, 0):>10,}   {'ok' if same else 'DIFFERS'}")
print("graph counts: " + ("MATCH the shipped graph_counts.json" if ok else "differ from graph_counts.json"))
sys.exit(0 if ok else 1)
