"""The deterministic name index: hits come from the corpus only, and are identical for the local and
the TigerGraph-style backend."""

from langchain_core.messages import AIMessage

from ogr.r2.agent import answer_question
from ogr.r2.ngram_index import attach_ngram_model, enabled, index_hits


def test_hits_name_corpus_entries_and_nothing_else(mini):
    ev = mini.model.events[0]
    hits = index_hits(mini.model, f"Tell me about {ev.event_name} please")
    assert hits.startswith("Index hits") and ev.event_name in hits
    assert index_hits(mini.model, "zzqq nothing matches xxyy") == ""


def test_hits_identical_for_local_and_tigergraph_style_graphs(mini, mini_corpus, monkeypatch):
    monkeypatch.setenv("R2_NGRAM_INDEX", "1")
    class NoModelGraph:  # stands in for TigerGraphR2: no in-memory model of its own
        pass

    tg = attach_ngram_model(NoModelGraph(), mini_corpus)
    local = attach_ngram_model(mini, mini_corpus)
    assert tg.ngram_model is not mini.model  # built from the corpus file
    q = f"Tell me about {mini.model.events[0].event_name}"
    assert index_hits(tg.ngram_model, q) == index_hits(local.ngram_model, q) != ""


def test_index_is_added_to_the_first_prompt_and_can_be_turned_off(mini, mini_corpus, monkeypatch):
    seen = []

    class Stub:
        def bind_tools(self, *a, **k):
            return self

        def invoke(self, messages, **k):
            seen.append(messages[1].content)
            return AIMessage(content="", tool_calls=[{"name": "finish", "id": "1", "args": {
                "status": "answered", "answer": "x", "explanation": "e"}}])

    monkeypatch.setenv("R2_NGRAM_INDEX", "1")
    graph = attach_ngram_model(mini, mini_corpus)
    q = f"Tell me about {mini.model.events[0].event_name}"
    answer_question("q", q, graph, Stub())
    assert "Index hits" in seen[0]
    monkeypatch.delenv("R2_NGRAM_INDEX")  # default is off here
    assert not enabled()
    answer_question("q", q, graph, Stub())
    assert seen[1] == q


def test_missing_corpus_means_no_hits_not_a_crash(monkeypatch, tmp_path):
    monkeypatch.setenv("R2_NGRAM_INDEX", "1")
    monkeypatch.setattr("ogr.r2.ngram_index.DEFAULT_CORPUS", tmp_path / "none.jsonl")

    class G:
        pass

    assert attach_ngram_model(G(), tmp_path / "also-none.jsonl").ngram_model is None
