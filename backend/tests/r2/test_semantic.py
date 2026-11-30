"""R2_SEMANTIC_SEARCH: the embedding build (cache, batches, retry), the r2_semantic_search query, the
semantic_search tool and its fallback mode, and the LocalR2Graph cosine mirror. Offline: fake embeddings."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from ogr.graph.schema import QUERIES_DIR
from ogr.r2 import embed_build, semantic
from ogr.r2.embed_build import EmbeddingCache, EmbedReport, cosine_top, embed_chunks_cached, ordered_chunks
from ogr.r2.graph_backend import TigerGraphR2
from ogr.r2.local_graph import LocalR2Graph
from ogr.r2.querylog import QueryLog
from ogr.r2.tools import ToolContext, active_specs, active_tool_names, run_tool
from ogr.r2.trace import TraceRecorder

DIM = 8


def fake_vector(text: str) -> list[float]:
    """Hashed bag of words: texts sharing words are close, deterministic, no network."""
    v = [0.0] * DIM
    for w in re.findall(r"\w+", text.lower()):
        v[sum(map(ord, w)) % DIM] += 1.0
    return v


class Chunk:
    def __init__(self, cid, doc, seq, text):
        self.chunk_id, self.doc_id, self.seq, self.text = cid, doc, seq, text


CHUNKS = [Chunk("d2_0", "d2", 0, "judo gold medal"), Chunk("d1_1", "d1", 1, "swimming relay final"),
          Chunk("d1_0", "d1", 0, "athletics women eight hundred")]


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.delenv("R2_SEMANTIC_SEARCH", raising=False)
    semantic.set_embedder(None)
    yield
    semantic.set_embedder(None)


# --- build: order, batches, cache, retry -----------------------------------------------------------

def test_chunks_are_embedded_in_deterministic_order_in_batches_and_cached(tmp_path):
    seen: list[list[str]] = []

    def embed(texts):
        seen.append(list(texts))
        return [fake_vector(t) for t in texts]

    cache = EmbeddingCache(tmp_path, DIM)
    report = EmbedReport()
    embed_chunks_cached(CHUNKS, cache, embed, report, batch=2, workers=1)
    assert [c.chunk_id for c in ordered_chunks(CHUNKS)] == ["d1_0", "d1_1", "d2_0"]
    assert seen == [["athletics women eight hundred", "swimming relay final"], ["judo gold medal"]]
    assert report.embedded_now == 3 and report.est_input_tokens > 0 and len(cache) == 3
    assert cache.vector("d2_0") == pytest.approx(fake_vector("judo gold medal"))

    # A rebuild reads the cache: no call to the embedding host at all.
    again = EmbedReport()
    embed_chunks_cached(CHUNKS, EmbeddingCache(tmp_path, DIM), lambda t: pytest.fail("re-embedded"), again)
    assert again.embedded_now == 0 and again.from_cache == 3


def test_a_changed_text_is_re_embedded_and_a_torn_tail_is_ignored(tmp_path):
    cache = EmbeddingCache(tmp_path, DIM)
    embed_chunks_cached(CHUNKS, cache, lambda ts: [fake_vector(t) for t in ts], EmbedReport(), workers=1)
    with (tmp_path / "vectors.f32").open("ab") as fh:   # a crashed write: half a row, no index line
        fh.write(b"\x00" * 10)
    reloaded = EmbeddingCache(tmp_path, DIM)
    assert len(reloaded) == 3
    changed = [Chunk("d1_0", "d1", 0, "a different text"), *CHUNKS[:2]]
    seen = []
    embed_chunks_cached(changed, reloaded, lambda ts: seen.extend(ts) or [fake_vector(t) for t in ts],
                        EmbedReport(), workers=1)
    assert seen == ["a different text"]
    assert EmbeddingCache(tmp_path, DIM).vector("d1_0") == pytest.approx(fake_vector("a different text"))


def test_retry_with_backoff_then_success_and_final_failure():
    calls, waits = [], []

    def flaky(texts):
        calls.append(1)
        if len(calls) < 3:
            raise OSError("host down")
        return [fake_vector(t) for t in texts]

    assert len(embed_build._embed_with_retry(flaky, ["x"], waits.append)) == 1
    assert waits == [2.0, 4.0]
    with pytest.raises(RuntimeError, match="after 6 attempts"):
        embed_build._embed_with_retry(lambda t: (_ for _ in ()).throw(OSError("down")), ["x"], lambda s: None)


def test_dimension_mismatch_is_refused(tmp_path):
    with pytest.raises(ValueError, match="expected 8"):
        EmbeddingCache(tmp_path, DIM).append([("c", "t", [0.0] * 3)])


class FakeGraphClient:
    def __init__(self):
        self.stored: dict[str, list[float]] = {}
        self.config = None
        self.conn = None

    def count_embeddings(self, model):
        return len(self.stored)

    def upsert_embeddings(self, model, rows):
        self.stored.update(dict(rows))
        return len(rows)


def test_upload_writes_every_cached_vector_once_and_skips_when_present(tmp_path, monkeypatch):
    monkeypatch.setattr("ogr.graph.vector_status.wait_until_ready", lambda *a, **k: None)
    monkeypatch.setattr(embed_build, "UPLOAD_BATCH", 2)
    cache = EmbeddingCache(tmp_path, DIM)
    cache.append([(c.chunk_id, c.text, fake_vector(c.text)) for c in CHUNKS])
    client, report = FakeGraphClient(), EmbedReport()
    # The model's dimension (1024) is not DIM, so the fake client skips the check upsert_embeddings does.
    embed_build.upload(client, CHUNKS, cache, report)
    assert sorted(client.stored) == ["d1_0", "d1_1", "d2_0"] and report.uploaded == 3
    again = EmbedReport()
    embed_build.upload(client, CHUNKS, cache, again)
    assert again.uploaded == 0 and "skipped" in again.notes[0]


# --- query: GSQL is additive and well formed --------------------------------------------------------

def test_semantic_query_is_additive_and_has_the_expected_parameters():
    text = (QUERIES_DIR / "r2_semantic_search.gsql").read_text(encoding="utf-8")
    assert "CREATE OR REPLACE QUERY r2_semantic_search(" in text and "INSTALL QUERY r2_semantic_search" in text
    body = "\n".join(line for line in text.splitlines() if not line.strip().startswith("//"))
    assert not re.search(r"\b(DROP|DELETE|ALTER|UPSERT|INSERT|UPDATE)\b", body, re.IGNORECASE)
    for param in ("LIST<FLOAT> query_vector", "INT k", "SET<STRING> doc_ids"):
        assert param in text
    assert "Embedding_BGELarge.emb" in text and "PRINT @@rows AS results;" in text


def test_tigergraph_semantic_search_maps_rows_and_logs_the_vector_by_size():
    class Client:
        def __init__(self):
            self.calls = []

        def _run_query(self, q, p):
            self.calls.append((q, p))
            return [
                {"distance": 0.30, "doc_id": "d2", "seq": 0, "title": "T2", "chunk_id": "d2_0", "text": "b"},
                {"distance": 0.10, "doc_id": "d1", "seq": 1, "title": "T1", "chunk_id": "d1_1", "text": "a"}]

        def drain_errors(self):
            return []

    client = Client()
    result = TigerGraphR2(client).semantic_search([0.5] * 1024, k=50)
    assert client.calls[0][0] == "r2_semantic_search" and client.calls[0][1]["k"] == 8   # k <= 8
    assert len(client.calls[0][1]["query_vector"]) == 1024
    assert client.calls[0][1]["doc_ids"] == []   # a GSQL SET parameter cannot be omitted: [] = no filter
    assert [r["chunk_id"] for r in result.rows] == ["d1_1", "d2_0"]
    assert result.rows[0] == {"doc_id": "d1", "title": "T1", "chunk_id": "d1_1", "seq": 1, "score": 0.9,
                              "text": "a"}
    assert isinstance(result.params["query_vector"], str) and "1024-dim" in result.params["query_vector"]


# --- tool: off by default, tool mode, fallback mode -------------------------------------------------

def local_with_vectors(mini_model):
    g = LocalR2Graph(mini_model)
    g._vectors = {c.chunk_id: fake_vector(c.text) for c in mini_model.chunks}
    return g


def test_off_by_default_nothing_changes():
    assert "semantic_search" not in active_tool_names()
    assert all(s["function"]["name"] != "semantic_search" for s in active_specs())
    out = json.loads(run_tool(LocalR2Graph.__new__(LocalR2Graph), "semantic_search", {"query": "x"},
                              TraceRecorder("q")))
    assert "unknown tool" in out["error"]


def test_tool_mode_offers_one_line_spec_and_traces_an_llm_step_and_a_tigergraph_step(mini_model, tmp_path,
                                                                                    monkeypatch):
    monkeypatch.setenv("R2_SEMANTIC_SEARCH", "tool")
    semantic.set_embedder(fake_vector)
    spec = [s for s in active_specs() if s["function"]["name"] == "semantic_search"][0]["function"]
    assert "\n" not in spec["description"]
    graph = local_with_vectors(mini_model)
    trace = TraceRecorder("q1")
    out = json.loads(run_tool(graph, "semantic_search", {"query": "Judo Men's 73 kg gold", "k": 3}, trace,
                              ToolContext()))
    assert out["shown_rows"] == out["total_rows"] <= 3 > 0
    row = out["rows"][0]
    assert {"doc_id", "title", "chunk_id", "text"} <= set(row)
    llm, query = trace.to_list()
    assert llm["tool"] == "semantic_search_embed" and llm["tigergraph"] is False
    assert llm["input_tokens"] > 0 and llm["output_tokens"] == 0 and llm["tokens_source"] in ("counted", "approx")
    assert query["tool"] == "semantic_search" and query["query"] == "r2_semantic_search"
    assert trace.totals()["input_tokens"] == llm["input_tokens"]


def test_tigergraph_semantic_step_is_a_tg_step_in_the_query_log(tmp_path, monkeypatch):
    monkeypatch.setenv("R2_SEMANTIC_SEARCH", "tool")
    semantic.set_embedder(fake_vector)

    class Client:
        def _run_query(self, q, p):
            return [{"distance": 0.2, "doc_id": "d1", "seq": 0, "title": "T", "chunk_id": "c", "text": "t"}]

        def drain_errors(self):
            return []

    log = QueryLog(tmp_path / "log.jsonl", run_id="r")
    trace = TraceRecorder("q9", log)
    run_tool(TigerGraphR2(Client()), "semantic_search", {"query": "anything"}, trace, ToolContext())
    steps = trace.to_list()
    assert [s["tigergraph"] for s in steps] == [False, True] and steps[1]["rows"] == 1
    [line] = [json.loads(x) for x in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert line["query"] == "r2_semantic_search" and line["qid"] == "q9" and line["step"] == 2
    assert "1024" not in json.dumps(line) or len(json.dumps(line)) < 600   # the vector is not logged


def test_fallback_mode_only_runs_when_text_search_returns_nothing(mini_model, monkeypatch):
    monkeypatch.setenv("R2_SEMANTIC_SEARCH", "fallback")
    semantic.set_embedder(fake_vector)
    assert "semantic_search" not in active_tool_names()   # not offered as a tool
    graph = local_with_vectors(mini_model)

    hit = TraceRecorder("a")
    out = json.loads(run_tool(graph, "text_search", {"terms": ["Ann Alpha"]}, hit, ToolContext()))
    assert out["total_rows"] > 0 and "semantic_fallback" not in out
    assert [s["tool"] for s in hit.to_list()] == ["text_search"]

    miss = TraceRecorder("b")
    ctx = ToolContext()
    out = json.loads(run_tool(graph, "text_search", {"terms": ["zzzqqq Alpha"]}, miss, ctx))
    assert out["total_rows"] > 0 and "semantic" in out["semantic_fallback"]
    assert [s["tool"] for s in miss.to_list()] == ["text_search", "semantic_search_embed", "semantic_search"]
    assert miss.to_list()[0]["rows"] == 0   # the empty text_search is still on the record
    assert ctx.zero_streak == 0


def test_fallback_failure_keeps_the_empty_text_result(mini_model, monkeypatch):
    monkeypatch.setenv("R2_SEMANTIC_SEARCH", "fallback")
    semantic.set_embedder(lambda q: (_ for _ in ()).throw(OSError("host down")))
    trace = TraceRecorder("c")
    out = json.loads(run_tool(local_with_vectors(mini_model), "text_search", {"terms": ["zzzqqq"]}, trace,
                              ToolContext()))
    assert out["total_rows"] == 0
    names = [s["tool"] for s in trace.to_list()]
    assert names == ["text_search", "semantic_search_embed", "semantic_fallback_failed"]


def test_tool_failure_is_reported_not_raised(mini_model, monkeypatch):
    monkeypatch.setenv("R2_SEMANTIC_SEARCH", "tool")
    semantic.set_embedder(lambda q: (_ for _ in ()).throw(OSError("host down")))
    out = json.loads(run_tool(local_with_vectors(mini_model), "semantic_search", {"query": "x"},
                              TraceRecorder("d"), ToolContext()))
    assert "semantic_search failed" in out["error"]


# --- LocalR2Graph mirror ----------------------------------------------------------------------------

def test_local_cosine_mirror_ranks_by_cosine_and_matches_the_cache(mini_model, tmp_path, monkeypatch):
    graph = local_with_vectors(mini_model)
    q = fake_vector("Judo gold")
    result = graph.semantic_search(q, k=3)
    expect = cosine_top(q, graph._vectors, 3)
    assert [r["chunk_id"] for r in result.rows] == [cid for cid, _ in expect]
    assert result.rows[0]["score"] == round(expect[0][1], 6) and result.query == "r2_semantic_search"
    # Without vectors: an error, never silent empty rows.
    monkeypatch.setenv("R2_EMBED_CACHE_DIR", str(tmp_path / "none"))
    bare = LocalR2Graph(mini_model).semantic_search(q)
    assert bare.rows == [] and "no cached chunk vectors" in bare.error
    # From a real cache file.
    cache = EmbeddingCache(Path(tmp_path / "none") / embed_build.MODEL_KEY, DIM)
    cache.append([(c.chunk_id, c.text, fake_vector(c.text)) for c in mini_model.chunks])
    loaded = LocalR2Graph(mini_model).semantic_search(q, k=3)
    assert [r["chunk_id"] for r in loaded.rows] == [r["chunk_id"] for r in result.rows]
