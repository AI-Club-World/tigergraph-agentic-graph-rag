"""The `vector_search` live switch: allowlist, availability, the tool in the specs only when on, the traced
embed step, isolation between concurrent requests, and the CLI/API refusal when it is unavailable."""

from __future__ import annotations

import hashlib
import json
import threading

import pytest

from ogr.common.config import RunConfig
from ogr.r2 import semantic, vector_status
from ogr.r2.agent import SYSTEM_PROMPT, answer_question
from ogr.r2.features import (
    MECHANISM_DEFAULTS,
    MECHANISM_VARS,
    MechanismError,
    effective_mechanisms,
    mechanisms,
    parse_mechanisms,
    pinned_settings,
)
from ogr.r2.local_graph import LocalR2Graph
from ogr.r2.tools import TOOL_NAMES, active_specs, active_tool_names
from tests.r2.test_agent_core import FakeModel, call, finish, msg
from tests.r2.test_semantic import fake_vector

CONFIG = RunConfig(llm_max_retries=0, llm_backoff_base_s=0.0)


@pytest.fixture(autouse=True)
def _embedder_reset():
    semantic.set_embedder(None)
    yield
    semantic.set_embedder(None)


# --- allowlist ------------------------------------------------------------------------------------

def test_vector_search_is_a_third_switch_default_off():
    assert MECHANISM_DEFAULTS == {"probe_hygiene": True, "graph_off": False, "vector_search": False}
    assert MECHANISM_VARS["vector_search"][True] == {"R2_SEMANTIC_SEARCH": "tool"}
    assert parse_mechanisms("vector_search=on") == {"vector_search": True}
    with pytest.raises(MechanismError, match="unknown mechanism"):
        parse_mechanisms("semantic=on")
    with pytest.raises(MechanismError, match="true or false"):
        with mechanisms({"vector_search": "yes"}):  # type: ignore[dict-item]
            pass


def test_switch_sets_and_restores_the_setting_and_is_pinned():
    assert effective_mechanisms()["vector_search"] is False
    with mechanisms({"vector_search": True}) as eff:
        assert eff["vector_search"] is True
        with pinned_settings() as frozen:
            assert frozen["R2_SEMANTIC_SEARCH"] == "tool"
    assert effective_mechanisms()["vector_search"] is False


def test_env_value_other_than_tool_does_not_enable_it(monkeypatch):
    monkeypatch.setenv("R2_SEMANTIC_SEARCH", "fallback")  # fallback mode does not exist any more
    assert effective_mechanisms()["vector_search"] is False
    assert "semantic_search" not in active_tool_names()


# --- the default path is unchanged ------------------------------------------------------------------

def test_default_prompt_and_specs_are_those_of_the_reference_run():
    assert hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest().startswith("ffc09d83d722")
    names = active_tool_names()
    assert names == TOOL_NAMES and "semantic_search" not in names
    assert "semantic_search" not in json.dumps(active_specs())


def test_tool_appears_in_the_specs_only_when_on():
    with mechanisms({"vector_search": True}):
        names = [s["function"]["name"] for s in active_specs()]
        assert names == [*TOOL_NAMES, "semantic_search"]
    with mechanisms({"vector_search": True, "graph_off": True}):
        assert active_tool_names() == ["text_search", "read_document", "semantic_search"]
    assert "semantic_search" not in active_tool_names()


# --- the tool run through the agent: record, trace, embed step ----------------------------------------

def test_agent_run_records_the_switch_and_traces_the_embed_step(mini_model):
    semantic.set_embedder(fake_vector)
    graph = LocalR2Graph(mini_model)
    graph._vectors = {c.chunk_id: fake_vector(c.text) for c in mini_model.chunks}
    model = FakeModel([msg(call("semantic_search", query="judo gold", k=3)),
                       msg(finish(answer="done", citations=[]))])
    with mechanisms({"vector_search": True}):
        rec = answer_question("q", "?", graph, model, CONFIG)
    assert rec.mechanisms["vector_search"] is True
    tools_used = [s["tool"] for s in rec.trace]
    assert "semantic_search_embed" in tools_used and "semantic_search" in tools_used
    embed = next(s for s in rec.trace if s["tool"] == "semantic_search_embed")
    assert embed["tokens_source"] in ("counted", "approx") and embed["input_tokens"] > 0
    step = next(s for s in rec.trace if s["tool"] == "mechanisms")
    assert "vector_search=on" in step["note"]


def test_default_record_never_offers_or_uses_the_tool(mini_model):
    rec = answer_question("q", "?", LocalR2Graph(mini_model), FakeModel([msg(finish(answer="x"))]), CONFIG)
    assert rec.mechanisms["vector_search"] is False
    assert not any("semantic" in s["tool"] for s in rec.trace)


# --- isolation --------------------------------------------------------------------------------------

def test_concurrent_requests_see_only_their_own_vector_switch():
    barrier = threading.Barrier(2)
    seen: dict[str, list[str]] = {}

    def run(name: str, on: bool) -> None:
        with mechanisms({"vector_search": on}):
            barrier.wait()
            seen[name] = active_tool_names()
            barrier.wait()

    threads = [threading.Thread(target=run, args=("on", True)), threading.Thread(target=run, args=("off", False))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert "semantic_search" in seen["on"] and "semantic_search" not in seen["off"]


# --- availability: query installed AND embedding host answers, cached ~60 s -------------------------

class _Conn:
    def __init__(self, names, vectors=18811):
        self.names = names
        self.vectors = vectors

    def getVertexCount(self, vertex_type):  # noqa: N802 - pyTigerGraph's name
        assert vertex_type == "Embedding_BGELarge"
        return self.vectors

    def getInstalledQueries(self):  # noqa: N802 - pyTigerGraph's name
        return [f"GET /query/OlympicGraphRAG/{n}" for n in self.names]


class _Client:
    def __init__(self, names, vectors=18811):
        self.conn = _Conn(names, vectors)

    def _ensure_connection(self):
        pass


@pytest.fixture
def host(monkeypatch):
    state = {"up": True, "calls": 0}

    def answers(url, timeout):
        state["calls"] += 1
        if not state["up"]:
            raise OSError("connection refused")
        return True

    monkeypatch.setattr(vector_status, "_host_answers", answers)
    cfg = type("Cfg", (), {"embedding_remote": True, "embedding_host_url": "http://embed.invalid"})()
    monkeypatch.setattr("ogr.common.config.get_default_config", lambda: cfg)
    return state


def test_available_only_when_query_installed_and_host_answers(host):
    ok = vector_status.availability(_Client(["r2_semantic_search"]), force=True)
    assert ok.available and ok.reason is None
    missing = vector_status.availability(_Client(["r2_text_search"]), force=True)
    assert not missing.available and "r2_semantic_search query is not installed" in missing.reason
    host["up"] = False
    down = vector_status.availability(_Client(["r2_semantic_search"]), force=True)
    assert not down.available and "did not answer" in down.reason and down.query_installed
    assert "http" not in down.reason  # the host name is never in the reason


def test_query_installed_but_no_vectors_loaded_is_unavailable(host):
    status = vector_status.availability(_Client(["r2_semantic_search"], vectors=0), force=True)
    assert not status.available and not status.query_installed and "no vectors are loaded" in status.reason


def test_host_not_configured_is_unavailable(monkeypatch):
    cfg = type("Cfg", (), {"embedding_remote": True, "embedding_host_url": ""})()
    monkeypatch.setattr("ogr.common.config.get_default_config", lambda: cfg)
    status = vector_status.availability(_Client(["r2_semantic_search"]), force=True)
    assert not status.available and "not configured" in status.reason


def test_answer_is_cached_for_about_a_minute(host):
    now = [1000.0]
    client = _Client(["r2_semantic_search"])
    vector_status.availability(client, clock=lambda: now[0])
    vector_status.availability(client, clock=lambda: now[0] + 59)
    assert host["calls"] == 1  # second call inside the TTL: cached
    host["up"] = False
    assert vector_status.availability(client, clock=lambda: now[0] + 59).available  # still the cached answer
    assert not vector_status.availability(client, clock=lambda: now[0] + 61).available  # expired: re-checked
    assert host["calls"] == 2


def test_require_available_raises_with_the_reason(host):
    host["up"] = False
    with pytest.raises(vector_status.VectorUnavailable, match="vector_search is unavailable"):
        vector_status.require_available(_Client(["r2_semantic_search"]))


def test_real_host_probe_is_one_short_embed_call(monkeypatch):
    seen = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"embeddings": [[0.1, 0.2]]}).encode()

    def fake_open(request, timeout):
        seen["url"], seen["timeout"] = request.full_url, timeout
        seen["body"] = json.loads(request.data)
        return Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_open)
    assert vector_status._host_answers("http://h.invalid/", 4.0) is True
    assert seen["url"] == "http://h.invalid/embed" and seen["timeout"] == 4.0 and seen["body"]["texts"] == ["ok"]


# --- CLI and API: refused with the reason when unavailable, never a silent fallback ----------------------

def test_cli_refuses_vector_search_when_unavailable(tmp_path, monkeypatch, capsys):
    from ogr.cli import main
    from tests.r2.test_agent_cli_prompt import _setup

    corpus, questions = _setup(tmp_path, monkeypatch)
    out = tmp_path / "a.jsonl"
    monkeypatch.setenv("R2_EMBED_CACHE_DIR", str(tmp_path / "no-vectors"))
    rc = main(["r2-run", "--questions", str(questions), "--out", str(out), "--backend", "local",
               "--corpus", str(corpus), "--mechanisms", "vector_search=on"])
    assert rc == 2
    assert "vector_search is unavailable" in capsys.readouterr().err
    assert not out.exists() or not out.read_text().strip()  # nothing was answered


def test_cli_runs_with_vector_search_when_available(tmp_path, monkeypatch, capsys):
    from ogr.cli import main
    from tests.r2.test_agent_cli_prompt import _setup

    corpus, questions = _setup(tmp_path, monkeypatch)
    out = tmp_path / "a.jsonl"
    monkeypatch.setattr(vector_status, "availability",
                        lambda *a, **k: vector_status.VectorStatus(True, None, True, True))
    rc = main(["r2-run", "--questions", str(questions), "--out", str(out), "--backend", "local",
               "--corpus", str(corpus), "--mechanisms", "vector_search=on", "--limit", "1"])
    assert rc == 0
    assert json.loads(out.read_text().splitlines()[0])["mechanisms"]["vector_search"] is True
