"""scripts/remove_experimental_layers.py against a fake connection: the dry run writes nothing, --execute
touches only the layers' own objects and is idempotent."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "remove_experimental_layers.py"
spec = importlib.util.spec_from_file_location("remove_layers", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["remove_layers"] = mod
spec.loader.exec_module(mod)


class FakeConn:
    def __init__(self):
        self.writes: list[str] = []
        self.v = {"Chunk": 18811, "Embedding_BGELarge": 5, "Source": 37, "Document": 3530}
        self.queries = ["GET /query/G/r2_text_search", "GET /query/G/r2_semantic_search",
                        "GET /query/G/r2_event_resolution"]
        self.edge_types = ["HAS_CHUNK", "RECORD_SUPERSEDES", "reverse_RECORD_SUPERSEDES", "RECORD_CONTRADICTS"]

    def getInstalledQueries(self):
        return list(self.queries)

    def getEdgeTypes(self, force=False):
        return list(self.edge_types)

    def getVertexCount(self, t):
        return dict(self.v) if t == "*" else self.v.get(t, 0)

    def getEdgeCount(self, t):
        return {"HAS_CHUNK": 18811}

    def delVertices(self, t):
        self.writes.append(f"delVertices {t}")
        n, self.v[t] = self.v[t], 0
        return n

    job = True

    def gsql(self, text):
        if "SHOW JOB add_r2_sources" in text:
            return "CREATE SCHEMA_CHANGE JOB add_r2_sources" if self.job else "none"
        if "DROP JOB add_r2_sources" in text:
            self.job = False
        self.writes.append(text.splitlines()[1] if text.startswith("USE") else text)
        if "DROP QUERY r2_semantic_search" in text:
            self.queries = [q for q in self.queries if "semantic" not in q]
        if "DROP QUERY r2_event_resolution" in text:
            self.queries = [q for q in self.queries if "resolution" not in q]
        if "RUN SCHEMA_CHANGE JOB" in text:
            self.edge_types = ["HAS_CHUNK"]
        return "ok"


def test_dry_run_is_the_default_and_writes_nothing(capsys):
    conn = FakeConn()
    assert mod.main(["--layer", "all"], conn=conn) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "no changes made" in out and conn.writes == []
    for text in ("DROP QUERY r2_semantic_search", "DROP QUERY r2_event_resolution", "delete all Source vertices",
                 "delete all Embedding_BGELarge vertices", "DROP EDGE RECORD_SUPERSEDES", "DROP JOB add_r2_sources"):
        assert text in out


def test_execute_removes_only_the_layers_and_is_idempotent(capsys, tmp_path):
    conn = FakeConn()
    base = tmp_path / "base.json"
    base.write_text(json.dumps({"vertices": {"Chunk": 18811, "Document": 3530, "Source": 0,
                                             "Embedding_BGELarge": 0}, "edges": {"HAS_CHUNK": 18811}}))
    assert mod.main(["--layer", "all", "--execute", "--baseline", str(base)], conn=conn) == 0
    assert conn.v == {"Chunk": 18811, "Embedding_BGELarge": 0, "Source": 0, "Document": 3530}
    assert "delVertices Chunk" not in conn.writes and "delVertices Document" not in conn.writes
    assert "r2_text_search" in "".join(conn.queries) and len(conn.queries) == 1
    assert "none" in capsys.readouterr().out
    writes = len(conn.writes)
    assert mod.main(["--layer", "all", "--execute"], conn=conn) == 0   # second run: nothing left to do
    assert len(conn.writes) == writes


def test_baseline_drift_outside_the_layers_fails(tmp_path):
    conn = FakeConn()
    base = tmp_path / "b.json"
    base.write_text(json.dumps({"vertices": {"Chunk": 1}, "edges": {}}))
    assert mod.main(["--layer", "vectors", "--execute", "--baseline", str(base)], conn=conn) == 1


def test_keep_edge_types_skips_the_schema_change(capsys):
    conn = FakeConn()
    mod.main(["--layer", "sources", "--execute", "--keep-edge-types"], conn=conn)
    assert not any("SCHEMA_CHANGE" in w for w in conn.writes)
