"""POST /r2/ask and GET /r2/status with a scripted model over the in-process corpus graph."""

from __future__ import annotations


import pytest
from fastapi.testclient import TestClient

import ogr.api.main as api_main
from ogr.common.trials import TrialLog
from ogr.r2.local_graph import LocalR2Graph
from tests.r2.conftest import mini_corpus, mini_model  # noqa: F401  (fixtures)
from tests.r2.test_agent_core import FakeModel, call, finish, msg


@pytest.fixture(autouse=True)
def _fresh_status_cache():
    """GET /r2/status keeps its last result for a while; no test may see another's."""
    api_main._r2_status_state.update(value=None, at=0.0, running=None)
    api_main._r2_runs.clear()
    yield
    api_main._r2_status_state.update(value=None, at=0.0, running=None)
    api_main._r2_runs.clear()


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
    api_main._r2_status_state.update(value=None, at=0.0)  # drop the cached answer
    monkeypatch.setattr(vector_status, "availability", lambda *a, **k: vector_status.VectorStatus(
        False, "the r2_semantic_search query is not installed (run ./build.sh --embeddings)", False, True))
    body = client.get("/r2/status").json()
    assert body["mechanisms_available"]["vector_search"] is False
    assert "not installed" in body["vector_search"]["reason"]


# --- /r2/status never blocks on a slow check; /r2/ask/start + /r2/ask/{id} stream the trace --------------

def test_status_answers_at_once_with_a_checking_placeholder_while_a_slow_check_runs(client, monkeypatch):
    import threading
    import time

    release = threading.Event()

    def slow(config):
        release.wait(5)
        return {"schema_installed": True, "error": None,
                "vector_search": {"available": False, "reason": "no embedding host", "query_installed": True,
                                  "embedding_host": False}}

    monkeypatch.setattr(api_main, "_r2_status_compute", slow)
    monkeypatch.setattr(api_main, "_R2_STATUS_WAIT_S", 0.05)
    started = time.monotonic()
    body = client.get("/r2/status").json()
    assert time.monotonic() - started < 2  # the page load is not held by the slow check
    assert body["checking"] is True and body["schema_installed"] is None
    assert body["vector_search"]["reason"] == "checking availability"
    assert body["mechanisms_available"]["vector_search"] is False
    release.set()
    for _ in range(100):
        body = client.get("/r2/status").json()
        if not body["checking"]:
            break
        time.sleep(0.02)
    assert body["checking"] is False and body["schema_installed"] is True
    assert body["vector_search"]["reason"] == "no embedding host"


def test_status_is_served_from_the_cache_within_its_ttl(client, monkeypatch):
    calls = []

    def compute(config):
        calls.append(1)
        return {"schema_installed": True, "error": None, "vector_search": {
            "available": False, "reason": "r", "query_installed": False, "embedding_host": False}}

    monkeypatch.setattr(api_main, "_r2_status_compute", compute)
    client.get("/r2/status")
    client.get("/r2/status")
    client.get("/r2/status")
    assert calls == [1]


def test_round_2_works_with_no_embedding_host_only_vector_search_is_unavailable(client, monkeypatch, mini_model):  # noqa: F811
    monkeypatch.setenv("EMBEDDING_HOST_URL", "")
    _patch(monkeypatch, mini_model, [msg(finish(answer="Ann Alpha", citations=["E1"]), usage=(10, 1))])
    r = client.post("/r2/ask", json={"question": "q", "backend": "local"})
    assert r.status_code == 200, r.text
    r = client.post("/r2/ask", json={"question": "q", "backend": "local", "mechanisms": {"vector_search": True}})
    assert r.status_code == 503 and "vector_search is unavailable" in r.json()["detail"]


def _poll(client, run_id, tries=200):
    import time

    for _ in range(tries):
        body = client.get(f"/r2/ask/{run_id}").json()
        if body["state"] != "running":
            return body
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def test_ask_start_streams_the_steps_and_ends_with_the_same_record(client, monkeypatch, mini_model):  # noqa: F811
    _patch(monkeypatch, mini_model, [
        msg(call("find_events", sport="athletics"), usage=(100, 10)),
        msg(finish(answer="Ann Alpha", citations=["E1"]), usage=(120, 20)),
    ])
    run_id = client.post("/r2/ask/start", json={"question": "q", "backend": "local"}).json()["run_id"]
    body = _poll(client, run_id)
    assert body["state"] == "done" and body["error"] is None
    assert [s["tool"] for s in body["steps"]][:3] == ["plan", "find_events", "llm_step"]
    assert body["result"]["status"] == "answered" and body["result"]["citations"] == ["E1"]
    assert [s["tool"] for s in body["result"]["trace"]] == [s["tool"] for s in body["steps"]]
    assert body["elapsed_s"] >= 0


def test_ask_start_reports_the_same_error_as_ask(client, monkeypatch, mini_model):  # noqa: F811
    monkeypatch.setattr(api_main.r2_run, "make_model", lambda config: FakeModel([]))

    def boom(backend, corpus, config):
        raise RuntimeError("TigerGraph returned non-JSON; is the workspace paused?")

    monkeypatch.setattr(api_main.r2_run, "make_graph", boom)
    run_id = client.post("/r2/ask/start", json={"question": "q", "backend": "tigergraph"}).json()["run_id"]
    body = _poll(client, run_id)
    assert body["state"] == "error" and body["result"] is None
    assert body["error"]["status"] == 503 and "workspace paused" in body["error"]["detail"]


def test_ask_start_validates_like_ask_and_unknown_runs_are_404(client):
    assert client.post("/r2/ask/start", json={"question": "  "}).status_code == 422
    assert client.post("/r2/ask/start", json={"question": "q", "mechanisms": {"nope": True}}).status_code == 422
    assert client.get("/r2/ask/doesnotexist").status_code == 404


def test_a_failing_step_listener_never_breaks_an_answer(mini_model):  # noqa: F811
    from ogr.common.config import RunConfig
    from ogr.r2.agent import answer_question
    from ogr.r2.trace import STEP_SINK

    def bad(step):
        raise RuntimeError("watcher bug")

    token = STEP_SINK.set(bad)
    try:
        rec = answer_question("q", "?", LocalR2Graph(mini_model),
                              FakeModel([msg(finish(answer="x", citations=["E1"]), usage=(1, 1))]),
                              RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0))
    finally:
        STEP_SINK.reset(token)
    assert rec.status == "answered" and rec.error is None
