"""The Round-2 agent over LocalR2Graph with a scripted fake chat model."""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage

from ogr.common.config import RunConfig
from ogr.r2.agent import answer_question
from ogr.r2.output import validate
from ogr.r2.querylog import QueryLog
from ogr.r2.tools import MAX_ROWS, ToolContext, run_tool
from ogr.r2.trace import TraceRecorder

CONFIG = RunConfig(llm_max_retries=2, llm_backoff_base_s=0.0)


def call(name, cid="c1", **args):
    return {"name": name, "args": args, "id": cid, "type": "tool_call"}


def msg(*calls, content="", usage=(100, 10)):
    m = AIMessage(content=content, tool_calls=list(calls))
    if usage:
        m.usage_metadata = {"input_tokens": usage[0], "output_tokens": usage[1], "total_tokens": sum(usage)}
    return m


class FakeModel:
    """Returns the scripted responses in order; records what it was sent and how it was bound."""

    def __init__(self, script):
        self.script = list(script)
        self.sent: list[list] = []
        self.bindings: list[tuple[list[str], object]] = []
        self._pending = None

    def bind_tools(self, specs, tool_choice=None, **_):
        clone = FakeModel.__new__(FakeModel)
        clone.__dict__ = self.__dict__  # share the script and logs
        self._pending = ([s["function"]["name"] for s in specs], tool_choice)
        self.bindings.append(self._pending)
        return clone

    def invoke(self, messages, **_):
        self.sent.append(list(messages))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class RateLimitError(Exception):
    """Named like the providers' exception so common/llm treats it as a retryable 429."""


def finish(status="answered", answer="x", explanation="e", citations=(), cid="f1"):
    return call("finish", cid, status=status, answer=answer, explanation=explanation,
                citations=list(citations))


def test_tool_loop_trace_tokens_and_validation(mini, tmp_path):
    model = FakeModel([
        msg(call("find_events", sport="Athletics", event_contains="800 metres")),
        msg(call("event_series", "c2", event_contains="Women's 800 metres"), usage=(200, 20)),
        msg(finish(answer='{"winner": "Ann Alpha"}', citations=["E1", "E2", "NOPE", "E1"]), usage=(300, 30)),
    ])
    log = QueryLog(tmp_path / "log.jsonl")
    rec = answer_question("q1", "Who won?", mini, model, CONFIG, querylog=log)
    assert rec.status == "answered" and rec.answer == {"winner": "Ann Alpha"}
    assert rec.citations == ["E1", "E2"]  # only doc_ids the tools returned, deduped, in order
    assert (rec.input_tokens, rec.output_tokens) == (600, 60)
    tools = [s["tool"] for s in rec.trace]
    assert tools == ["plan", "find_events", "llm_step", "event_series", "llm_step"]
    tg = [s for s in rec.trace if s.get("query")]
    # LocalR2Graph steps are never TigerGraph steps and never reach the query log
    assert all(s["tigergraph"] is False for s in tg)
    assert tg[0]["query"] == "r2_find_events" and tg[0]["params"]["sport"] == "Athletics"
    assert tg[0]["rows"] >= 1 and isinstance(tg[0]["ms"], int)
    assert not (tmp_path / "log.jsonl").exists()
    errors, _ = validate(rec)
    assert errors == []
    assert [b[1] for b in model.bindings] == [None]


def test_tigergraph_steps_hit_query_log(tmp_path):
    class Fake:
        def find_events(self, **kw):
            from ogr.r2.graph_backend import QueryResult
            return QueryResult("r2_find_events", kw, [{"doc_id": "D1", "title": "T"}], 12.0)

    log = QueryLog(tmp_path / "log.jsonl")
    trace = TraceRecorder("q", log)
    out = json.loads(run_tool(Fake(), "find_events", {"sport": "X", "year": "2012"}, trace))
    assert out["total_rows"] == 1
    step = trace.to_list()[0]
    assert step["tigergraph"] is True and step["query"] == "r2_find_events" and step["params"]["year"] == 2012
    line = json.loads((tmp_path / "log.jsonl").read_text())
    assert line["qid"] == "q" and line["rows"] == 1 and line["step"] == 1


def test_not_in_corpus_answer_is_null_and_invalid_status_is_partial(mini):
    rec = answer_question("q", "?", mini, FakeModel([msg(finish("not_in_corpus", answer="a guess"))]), CONFIG)
    assert rec.status == "not_in_corpus" and rec.answer is None and validate(rec)[0] == []
    rec = answer_question("q", "?", mini, FakeModel([msg(finish("maybe", answer="a"))]), CONFIG)
    assert rec.status == "partial" and rec.answer == "a"
    rec = answer_question("q", "?", mini, FakeModel([msg(finish("answered", answer=""))]), CONFIG)
    assert rec.status == "not_in_corpus" and rec.answer is None


def test_forced_finish_at_max_steps(mini):
    model = FakeModel([
        msg(call("find_events", "a")), msg(call("find_events", "b")),
        msg(finish(answer="done"), usage=(50, 5)),
    ])
    rec = answer_question("q", "?", mini, model, CONFIG, max_steps=2)
    assert rec.answer == "done"
    assert [s["tool"] for s in rec.trace] == ["plan", "find_events", "llm_step", "find_events", "llm_answer"]
    assert model.bindings[-1] == (["finish"], "finish")
    assert "budget" in str(model.sent[-1][-1].content)


def test_calls_beyond_budget_are_skipped_but_answered(mini):
    model = FakeModel([msg(call("find_events", "a"), call("find_events", "b")), msg(finish(answer="ok"))])
    rec = answer_question("q", "?", mini, model, CONFIG, max_steps=1)
    assert sum(1 for s in rec.trace if s.get("query")) == 1
    tool_msgs = [m for m in model.sent[-1] if m.type == "tool"]
    assert len(tool_msgs) == 2 and "budget" in tool_msgs[1].content


def test_error_isolation_and_rate_limit_retry(mini):
    boom = answer_question("q", "?", mini, FakeModel([RuntimeError("provider down")]), CONFIG)
    assert boom.status == "partial" and boom.answer is None and "provider down" in boom.explanation
    assert boom.trace and boom.input_tokens == 0
    # a transient 429 is retried; the successful call's tokens are the ones counted
    flaky = FakeModel([RateLimitError("slow down"), msg(finish(answer="fine"))])
    rec = answer_question("q", "?", mini, flaky, CONFIG)
    assert rec.answer == "fine" and rec.input_tokens == 100
    # bounded: after the retries the failure is recorded as a partial record, the run goes on
    dead = FakeModel([RateLimitError("slow down")] * 3)
    rec = answer_question("q", "?", mini, dead, CONFIG)
    assert rec.status == "partial" and rec.answer is None and "rate limit" in rec.explanation.lower()


def test_estimated_tokens_are_marked(mini):
    model = FakeModel([msg(finish(answer="a"), usage=None)])
    rec = answer_question("q", "?", mini, model, CONFIG)
    assert rec.trace[0]["note"].startswith("tokens estimated") and rec.input_tokens > 0


def test_tool_errors_and_unknown_tools_do_not_raise(mini):
    trace = TraceRecorder("q")
    assert "unknown tool" in run_tool(mini, "nope", {}, trace)
    assert "missing required" in run_tool(mini, "event_series", {}, trace)
    assert trace.to_list() == []


def test_compact_output_caps_rows_and_states_truncation():
    class Big:
        def find_events(self, **kw):
            from ogr.r2.graph_backend import QueryResult
            rows = [{"doc_id": f"D{i}", "title": "T", "empty": "", "none": None, "n": 0, "text": "x" * 5000}
                    for i in range(200)]
            return QueryResult("r2_find_events", kw, rows, 1.0)

    ctx = ToolContext()
    out = json.loads(run_tool(Big(), "find_events", {}, TraceRecorder("q"), ctx))
    assert out["total_rows"] == 200 and out["shown_rows"] < MAX_ROWS + 1 and "truncated" in out
    assert "empty" not in out["rows"][0] and "none" not in out["rows"][0] and "n" not in out["rows"][0]
    assert len(ctx.seen_doc_ids) == out["shown_rows"]  # only shown rows count as seen


def test_rank_rows_is_a_local_step(mini):
    trace = TraceRecorder("q")
    ctx = ToolContext()
    first = json.loads(run_tool(mini, "medals_by_nation", {"sport": "Athletics"}, trace, ctx))
    ranked = json.loads(run_tool(mini, "rank_rows", {"result_id": first["result_id"], "field": "count",
                                                     "order": "asc", "top_n": 1}, trace, ctx))
    counts = [r["count"] for r in ranked["rows"]]
    assert len(counts) == 1 and counts[0] == min(r["count"] for r in ctx.results[first["result_id"]])
    steps = trace.to_list()
    assert steps[1]["tool"] == "rank_rows" and steps[1]["tigergraph"] is False and "query" not in steps[1]
    assert "unknown result_id" in run_tool(mini, "rank_rows", {"result_id": "zz", "field": "x"}, trace, ctx)


def test_event_series_carries_extremes(mini):
    out = json.loads(run_tool(mini, "event_series", {"event_contains": "800 metres"}, TraceRecorder("q")))
    assert "extremes" in out and out["extremes"]["nations"]["max"]


@pytest.mark.parametrize("answer", ["[1, 2]", "not json {", "plain"])
def test_json_string_answers_are_parsed_when_valid(mini, answer):
    rec = answer_question("q", "?", mini, FakeModel([msg(finish(answer=answer))]), CONFIG)
    assert rec.answer == (json.loads(answer) if answer == "[1, 2]" else answer)


def test_compact_drops_fields_that_repeat_another_field():
    from ogr.r2.tools import compact_result

    row = {"event_id": "x", "title": "Sport at the Games - E", "event_name": "E", "games": "2024-Summer",
           "year": 2024, "athlete_id": "a b", "athlete": "A B", "doc_id": "Q1"}
    text, shown = compact_result([row], "r1")
    assert shown[0] == {"event_name": "E", "year": 2024, "athlete": "A B", "doc_id": "Q1"}
    entity = {"title": "Some Film", "doc_id": "Q2"}  # no event_name: the title is the identity
    assert compact_result([entity], "r2")[1][0]["title"] == "Some Film"


def test_truncation_note_points_to_rank_rows_over_all_rows():
    from ogr.r2.tools import compact_result

    text, _ = compact_result([{"n": i, "doc_id": f"D{i}"} for i in range(5)], "r7", max_rows=2)
    assert "rank_rows on r7" in text and "all 5 rows" in text


def _empty_search(cid):
    return msg(call("text_search", cid, terms=["zzzz qqqq"]))


def test_stop_note_after_three_empty_retrievals_then_forced_finish(mini):
    model = FakeModel([_empty_search("a"), _empty_search("b"), _empty_search("c"), _empty_search("d"),
                       _empty_search("e"), msg(finish("not_in_corpus", answer="", explanation="none"))])
    rec = answer_question("q", "?", mini, model, CONFIG, max_steps=20)
    assert rec.status == "not_in_corpus"
    searches = [s for s in rec.trace if s.get("query")]
    assert len(searches) == 5  # forced to finish after five empty results, well within the budget
    tool_texts = [m.content for turn in model.sent[-1:] for m in turn if m.type == "tool"]
    assert "note" not in tool_texts[0] and "note" not in tool_texts[1]
    assert "Call finish now" in tool_texts[2] and "Call finish now" in tool_texts[4]
    assert model.bindings[-1] == (["finish"], "finish")
    # token accounting stays exact: one llm step per model call (5 loop calls + the forced answer)
    assert rec.input_tokens == 600 and rec.output_tokens == 60
    assert [s["tool"] for s in rec.trace].count("llm_answer") == 1


def test_a_non_empty_result_resets_the_empty_streak(mini):
    model = FakeModel([_empty_search("a"), _empty_search("b"),
                       msg(call("find_events", "c", sport="Athletics", event_contains="800 metres")),
                       _empty_search("d"), _empty_search("e"), msg(finish(answer="ok"))])
    rec = answer_question("q", "?", mini, model, CONFIG, max_steps=20)
    assert len([s for s in rec.trace if s.get("query")]) == 5 and rec.answer == "ok"
    assert "Call finish now" not in " ".join(m.content for m in model.sent[-1] if m.type == "tool")


def test_text_only_toolset_exposes_two_tools_and_rejects_the_others(mini, monkeypatch):
    monkeypatch.setenv("R2_TOOLSET", "text_only")
    model = FakeModel([msg(call("find_events", "a", sport="Athletics")), msg(finish(answer="ok"))])
    rec = answer_question("q", "?", mini, model, CONFIG)
    assert model.bindings[0][0] == ["text_search", "read_document", "finish"]
    assert "unknown tool find_events" in model.sent[-1][-1].content
    assert not [s for s in rec.trace if s.get("query")] and rec.answer == "ok"


def test_default_toolset_is_all_tools(mini, monkeypatch):
    monkeypatch.delenv("R2_TOOLSET", raising=False)
    model = FakeModel([msg(finish(answer="ok"))])
    answer_question("q", "?", mini, model, CONFIG)
    assert len(model.bindings[0][0]) == 12


def test_prompt_has_the_source_record_rules():
    from ogr.r2.agent import SYSTEM_PROMPT

    assert "call source_records" in SYSTEM_PROMPT and "not recency" in SYSTEM_PROMPT
    assert "effective date" in SYSTEM_PROMPT and "partial also covers" in SYSTEM_PROMPT


def test_read_document_defaults_to_a_short_read_and_caps_a_long_request(mini):
    seen = []

    class Spy:
        def read_document(self, doc_id, max_chars=6000):
            from ogr.r2.graph_backend import QueryResult
            seen.append(max_chars)
            return QueryResult("r2_read_document", {"doc_id": doc_id}, [], 1.0)

    trace = TraceRecorder("q", None)
    run_tool(Spy(), "read_document", {"doc_id": "d"}, trace)
    run_tool(Spy(), "read_document", {"doc_id": "d", "max_chars": 50000}, trace)
    run_tool(Spy(), "read_document", {"doc_id": "d", "max_chars": 2000}, trace)
    assert seen == [4000, 6000, 2000]


def test_token_flags_default_off_and_compact_table(monkeypatch):
    from ogr.r2.tools import compact_result

    rows = [{"athlete": "A", "year": 2000, "gold": [{"name": "x", "noc": "FRA"}]}, {"athlete": "B", "year": 2004}]
    rows += [{"athlete": f"C{i}", "year": 2008} for i in range(8)]
    plain, _ = compact_result(rows, "r1")
    assert plain.startswith("{") and '"rows":[' in plain
    monkeypatch.setenv("R2_COMPACT", "1")
    table, shown = compact_result(rows, "r1")
    head, body = table.split("\n", 1)
    assert '"result_id":"r1"' in head and "athlete|year|gold" in body and "B|2004|" in body
    assert len(table) < len(plain) and shown == rows


def test_dedup_and_masking(mini, monkeypatch):
    import json as _json

    from langchain_core.messages import ToolMessage

    from ogr.r2.agent import _mask_old
    monkeypatch.setenv("R2_DEDUP", "1")
    trace, ctx = TraceRecorder("q"), ToolContext()
    first = run_tool(mini, "medals_by_nation", {"year": 2024}, trace, ctx)
    again = _json.loads(run_tool(mini, "medals_by_nation", {"year": 2024}, trace, ctx))
    assert "identical call already returned at step 1" in again["repeat"] and len(trace.to_list()) == 1
    msgs = [ToolMessage(content=first + " " * 800, tool_call_id="a"), ToolMessage(content="{}", tool_call_id="b")]
    _mask_old(msgs, 1, ctx)
    assert msgs[0].content.startswith("[earlier result r1 of medals_by_nation") and msgs[1].content == "{}"


def test_block_select_keeps_best_blocks_in_order_and_says_so():
    from ogr.r2.blocks import select_blocks

    rows = [{"event_name": f"E{i}", "athlete": "Zed" if i in (11, 12) else f"A{i}", "doc_id": f"D{i}"}
            for i in range(30)]
    shown, footer = select_blocks(rows, "what did Zed win", {})
    assert len(shown) == 15 and {"Zed"} <= {r["athlete"] for r in shown}
    assert [r["doc_id"] for r in shown] == sorted((r["doc_id"] for r in shown), key=lambda d: int(d[1:]))
    assert "15 of 30 rows omitted" in footer and "rank_rows" in footer
    assert select_blocks(rows[:12], "x", {}) == (rows[:12], "")


def test_block_select_in_run_tool_exempts_aggregates_and_flags_footer(mini, monkeypatch):
    import json as _json
    monkeypatch.setenv("R2_BLOCK_SELECT", "1")
    trace, ctx = TraceRecorder("q"), ToolContext()
    out = _json.loads(run_tool(mini, "medals_by_nation", {"year": 2024}, trace, ctx))
    assert "blocks shown" not in _json.dumps(out)


def test_split_windows_marks_omissions():
    from ogr.r2.blocks import split_windows, words

    text = " ".join(f"Sentence number {i} is filler text about nothing." for i in range(40)) + \
        " The quorum figure of 42 was stated here."
    out = split_windows(text, words("quorum figure"))
    assert "quorum" in out and " ... " in out and len(out) < len(text)


def test_ngram_index_finds_names_from_the_corpus_only(mini):
    from ogr.r2.ngram_index import index_hits

    model = mini.model
    ev = model.events[0]
    hits = index_hits(model, f"Tell me about {ev.event_name} please")
    assert ev.event_name in hits and hits.startswith("Index hits")
    assert index_hits(model, "zzqq nothing matches xxyy") == ""


def test_ngram_hits_identical_for_local_and_tigergraph_style_graphs(mini, mini_corpus, monkeypatch):
    from ogr.r2.agent import answer_question
    from ogr.r2.run import attach_ngram_model

    monkeypatch.setenv("R2_NGRAM_INDEX", "1")

    class NoModelGraph:  # stands in for TigerGraphR2: no in-memory model of its own
        def __getattr__(self, name):
            raise AttributeError(name)

    tg = attach_ngram_model(NoModelGraph(), mini_corpus)
    assert tg.ngram_model is not mini.model  # built from the corpus file, not borrowed
    local = attach_ngram_model(mini, mini_corpus)
    question = f"Tell me about {mini.model.events[0].event_name}"
    from ogr.r2.ngram_index import index_hits
    assert index_hits(tg.ngram_model, question) == index_hits(local.ngram_model, question) != ""

    seen = []

    class Stub:
        def bind_tools(self, *a, **k):
            return self

        def bind(self, **k):
            return self

        def invoke(self, messages, **k):
            seen.append(messages[1].content)
            from langchain_core.messages import AIMessage
            return AIMessage(content="", tool_calls=[{"name": "finish", "id": "1", "args": {
                "status": "answered", "answer": "x", "explanation": "e"}}])

    answer_question("q", question, tg, Stub())
    assert "Index hits" in seen[0]
