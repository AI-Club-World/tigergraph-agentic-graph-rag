"""POST /r2/ask and GET /r2/status with a scripted model over the in-process corpus graph."""

from __future__ import annotations


import pytest
from fastapi.testclient import TestClient

import ogr.api.main as api_main
from ogr.common.trials import TrialLog
from ogr.r2.local_graph import LocalR2Graph
from tests.r2.conftest import mini_corpus, mini_model  # noqa: F401  (fixtures)
from tests.r2.test_agent_core import FakeModel, call, finish, msg


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(api_main, "OUT_DIR", tmp_path)
    return TestClient(api_main.app)


def _patch(monkeypatch, mini_model, script):  # noqa: F811
    monkeypatch.setattr(api_main.r2_run, "make_model", lambda config: FakeModel(script))
    monkeypatch.setattr(api_main.r2_run, "make_graph", lambda backend, corpus, config: LocalR2Graph(mini_model))


def test_ask_returns_record_and_history(client, monkeypatch, mini_model, tmp_path):  # noqa: F811
    _patch(monkeypatch, mini_model, [
        msg(call("find_events", sport="Athletics", event_contains="800 metres")),
        msg(finish(answer="Ann Alpha", citations=["E1", "NOPE"]), usage=(50, 5)),
    ])
    r = client.post("/r2/ask", json={"question": "Who won?", "backend": "local"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "answered" and body["answer"] == "Ann Alpha"
    assert body["graph_backend"] == "local" and body["citations"] == ["E1"]
    assert body["trace"] and body["input_tokens"] == 150
    entries = TrialLog(tmp_path / "history.jsonl").read("query")
    assert entries[0]["subject"] == "Who won?" and entries[0]["status"] == "done"


def test_blank_question_rejected(client):
    assert client.post("/r2/ask", json={"question": "  "}).status_code == 422


def test_model_not_configured_is_503(client, monkeypatch):
    def boom(config):
        raise RuntimeError("LLM_API_KEY is not set")

    monkeypatch.setattr(api_main.r2_run, "make_model", boom)
    r = client.post("/r2/ask", json={"question": "q"})
    assert r.status_code == 503 and "not configured" in r.json()["detail"]


def test_graph_unreachable_is_503(client, monkeypatch, mini_model):  # noqa: F811
    monkeypatch.setattr(api_main.r2_run, "make_model", lambda config: FakeModel([]))

    def boom(backend, corpus, config):
        raise ConnectionError("cannot reach TigerGraph")

    monkeypatch.setattr(api_main.r2_run, "make_graph", boom)
    r = client.post("/r2/ask", json={"question": "q"})
    assert r.status_code == 503 and "TigerGraph" in r.json()["detail"]


def test_agent_failure_is_error_not_answer(client, monkeypatch, mini_model, tmp_path):  # noqa: F811
    _patch(monkeypatch, mini_model, [ValueError("bad payload")])
    r = client.post("/r2/ask", json={"question": "q", "backend": "local"})
    assert r.status_code == 500 and "bad payload" in r.json()["detail"]
    assert "status" not in r.json()
    assert TrialLog(tmp_path / "history.jsonl").read("query")[0]["status"] == "error"


def test_status(client, monkeypatch):
    import ogr.graph.schema as schema

    monkeypatch.setattr(schema, "has_r2_answer_schema", lambda c: True)
    monkeypatch.setattr(api_main, "_get_client", lambda config: object())
    body = client.get("/r2/status").json()
    assert body["schema_installed"] is True and body["model"]


def test_unknown_mechanism_name_is_422(client):
    r = client.post("/r2/ask", json={"question": "q", "mechanisms": {"R2_EMPTY_PROBE": False}})
    assert r.status_code == 422


def test_non_default_mechanism_runs_and_reports_switches(client, monkeypatch, mini_model, tmp_path):  # noqa: F811
    _patch(monkeypatch, mini_model, [msg(finish(answer="Ann Alpha", citations=["E1"]), usage=(10, 1))])
    r = client.post("/r2/ask", json={"question": "q", "backend": "local", "mechanisms": {"graph_off": True}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mechanisms"] == {"probe_hygiene": True, "graph_off": True, "vector_search": False}
    assert any(s["tool"] == "mechanisms" for s in body["trace"])


def test_replay_with_non_default_switch_is_422(client, monkeypatch, mini_model, tmp_path):  # noqa: F811
    _patch(monkeypatch, mini_model, [])
    monkeypatch.setenv("R2_LLM_CACHE", "replay")
    r = client.post("/r2/ask", json={"question": "q", "backend": "local", "mechanisms": {"graph_off": True}})
    assert r.status_code == 422 and "replay" in r.json()["detail"]


def test_default_mechanisms_run_as_before(client, monkeypatch, mini_model, tmp_path):  # noqa: F811
    _patch(monkeypatch, mini_model, [msg(finish(answer="Ann Alpha", citations=["E1"]), usage=(10, 1))])
    r = client.post("/r2/ask", json={"question": "q", "backend": "local",
                                     "mechanisms": {"probe_hygiene": True, "graph_off": False}})
    assert r.status_code == 200, r.text


def test_status_reports_mechanism_defaults(client, monkeypatch):
    import ogr.graph.schema as schema

    monkeypatch.setattr(schema, "has_r2_answer_schema", lambda c: True)
    monkeypatch.setattr(api_main, "_get_client", lambda config: object())
    body = client.get("/r2/status").json()
    assert body["mechanism_defaults"] == {"probe_hygiene": True, "graph_off": False, "vector_search": False}
    assert body["mechanisms_available"]["vector_search"] is False  # no TigerGraph/embedding host in tests
    assert body["vector_search"]["available"] is False and body["vector_search"]["reason"]


def test_vector_search_unavailable_is_503_with_the_reason_never_a_silent_fallback(client, monkeypatch,
                                                                                 mini_model):  # noqa: F811
    from ogr.r2 import vector_status

    _patch(monkeypatch, mini_model, [msg(finish(answer="x", citations=["E1"]), usage=(10, 1))])
    monkeypatch.setattr(vector_status, "availability", lambda *a, **k: vector_status.VectorStatus(
        False, "the embedding service did not answer (OSError)", True, False))
    r = client.post("/r2/ask", json={"question": "q", "backend": "local", "mechanisms": {"vector_search": True}})
    assert r.status_code == 503, r.text
    assert "vector_search is unavailable" in r.json()["detail"] and "embedding service" in r.json()["detail"]


def test_vector_search_available_runs_and_reports_the_switch(client, monkeypatch, mini_model):  # noqa: F811
    from ogr.r2 import vector_status

    _patch(monkeypatch, mini_model, [msg(finish(answer="Ann Alpha", citations=["E1"]), usage=(10, 1))])
    monkeypatch.setattr(vector_status, "availability",
                        lambda *a, **k: vector_status.VectorStatus(True, None, True, True))
    r = client.post("/r2/ask", json={"question": "q", "backend": "local", "mechanisms": {"vector_search": True}})
    assert r.status_code == 200, r.text
    assert r.json()["mechanisms"]["vector_search"] is True


def test_status_reports_vector_search_available_only_when_both_checks_pass(client, monkeypatch):
    import ogr.graph.schema as schema
    from ogr.r2 import vector_status

    monkeypatch.setattr(schema, "has_r2_answer_schema", lambda c: True)
    monkeypatch.setattr(api_main, "_get_client", lambda config: object())
    monkeypatch.setattr(vector_status, "availability",
                        lambda *a, **k: vector_status.VectorStatus(True, None, True, True))
    body = client.get("/r2/status").json()
    assert body["mechanisms_available"]["vector_search"] is True and body["vector_search"]["reason"] is None
    monkeypatch.setattr(vector_status, "availability", lambda *a, **k: vector_status.VectorStatus(
        False, "the r2_semantic_search query is not installed (run ./build.sh --embeddings)", False, True))
    body = client.get("/r2/status").json()
    assert body["mechanisms_available"]["vector_search"] is False
    assert "not installed" in body["vector_search"]["reason"]
