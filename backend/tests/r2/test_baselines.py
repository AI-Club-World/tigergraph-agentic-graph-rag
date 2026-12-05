"""The two baselines (`r2-run --pipeline rag|graphrag`) over the local backend with a scripted model."""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage

from ogr.r2 import baselines
from ogr.r2.output import validate
from ogr.r2.run import answer_function, run_questions
from tests.r2.test_agent_core import CONFIG, FakeModel, call, msg


def text(payload: dict | str, usage=(500, 50)) -> AIMessage:
    m = AIMessage(content=payload if isinstance(payload, str) else json.dumps(payload))
    m.usage_metadata = {"input_tokens": usage[0], "output_tokens": usage[1], "total_tokens": sum(usage)}
    return m


@pytest.fixture(autouse=True)
def _lexical(monkeypatch):
    monkeypatch.setenv("R2_BASELINE_RETRIEVAL", "lexical")
    monkeypatch.delenv("R2_BASELINE_K", raising=False)


def names(rec):
    return [s["tool"] for s in rec.trace]


def test_rag_is_retrieval_then_one_call(mini):
    model = FakeModel([text({"status": "answered", "answer": "Ann Alpha", "explanation": "e",
                             "citations": ["E1", "NOPE"]})])
    rec = baselines.answer_question_rag("q", "Who won the women's 800 metres?", mini, model, CONFIG)
    assert names(rec) == ["text_search", "retrieval", "answer"]
    assert len(model.sent) == 1 and not model.bindings  # one call, no tools bound
    assert rec.status == "answered" and rec.answer == "Ann Alpha"
    assert "NOPE" not in rec.citations
    assert (rec.input_tokens, rec.output_tokens) == (500, 50)
    errors, _ = validate(rec)
    assert errors == []
    assert "lexical" in rec.trace[1]["note"]


def test_rag_unparseable_reply_becomes_partial_with_the_text(mini):
    rec = baselines.answer_question_rag("q", "Who won?", mini, FakeModel([text("I think Ann.")]), CONFIG)
    assert rec.status == "partial" and rec.answer == "I think Ann."


def test_rag_accepts_a_fenced_json_reply(mini):
    reply = '```json\n{"status": "not_in_corpus", "answer": null, "explanation": "none", "citations": []}\n```'
    rec = baselines.answer_question_rag("q", "Who won?", mini, FakeModel([text(reply)]), CONFIG)
    assert rec.status == "not_in_corpus" and rec.answer is None


def test_graphrag_is_two_calls_one_graph_query_plus_chunks(mini):
    model = FakeModel([
        msg(call("find_events", sport="Athletics", event_contains="800 metres"), usage=(300, 20)),
        text({"status": "answered", "answer": "x", "explanation": "e", "citations": ["E1"]}, usage=(900, 40)),
    ])
    rec = baselines.answer_question_graphrag("q", "Who won the women's 800 metres?", mini, model, CONFIG)
    assert names(rec) == ["plan", "find_events", "text_search", "retrieval", "answer"]
    assert len(model.sent) == 2
    assert model.bindings[0][1] == "required"
    bound_tools = model.bindings[0][0]
    assert "find_events" in bound_tools and "read_document" not in bound_tools and "rank_rows" not in bound_tools
    assert (rec.input_tokens, rec.output_tokens) == (1200, 60)
    sent_context = model.sent[1][1].content
    assert "Graph query result" in sent_context and "Retrieved chunks" in sent_context
    assert validate(rec)[0] == []


def test_graphrag_without_a_tool_choice_falls_back_to_chunks_only(mini):
    model = FakeModel([text("no tool"), text({"status": "partial", "answer": "a", "explanation": "e",
                                              "citations": []})])
    rec = baselines.answer_question_graphrag("q", "Who won?", mini, model, CONFIG)
    assert "plan_no_tool" in names(rec) and "Graph query result" not in model.sent[1][1].content


def test_a_failing_model_yields_an_error_record_not_an_exception(mini):
    rec = baselines.answer_question_rag("q", "Who won?", mini, FakeModel([RuntimeError("down")]), CONFIG)
    assert rec.error and rec.status == "partial"


def test_query_terms_are_the_questions_own_words_and_capped():
    terms = baselines.query_terms("Which nation won the most wrestling gold medals at the 2024 Summer Olympics?")
    assert len(terms) <= 6 and "wrestling" in terms and "the" not in terms and "at" not in terms
    assert baselines.query_terms("the of and") == []


def test_k_is_bounded(monkeypatch):
    monkeypatch.setenv("R2_BASELINE_K", "50")
    assert baselines.baseline_k() == 8
    monkeypatch.setenv("R2_BASELINE_K", "x")
    assert baselines.baseline_k() == 5


def test_pipeline_selection_defaults_to_the_agent_function():
    from ogr.r2.agent import answer_question

    assert answer_function("agent") is answer_question
    assert answer_function("rag") is baselines.answer_question_rag
    assert answer_function("graphrag") is baselines.answer_question_graphrag


def test_run_questions_writes_baseline_records(mini, tmp_path):
    model = FakeModel([text({"status": "answered", "answer": "a", "explanation": "e", "citations": ["E1"]})])
    out = tmp_path / "a.jsonl"
    s = run_questions([{"qid": "q1", "question": "Who won?"}], out, mini, model, CONFIG, pipeline="rag")
    assert s["answered_now"] == 1 and json.loads(out.read_text())["qid"] == "q1"
