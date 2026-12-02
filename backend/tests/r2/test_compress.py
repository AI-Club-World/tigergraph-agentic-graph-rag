"""R2_COMPRESS (token compression, off by default): the flag-off path is unchanged; the flag-on path keeps
every rule, field name, status and enum, and removes only representation (words, a repeated header count)."""

from __future__ import annotations

import json

from ogr.r2 import agent
from ogr.r2.compress import TERSE_SYSTEM_PROMPT, compress_enabled, compressed_spec
from ogr.r2.features import pinned_settings
from ogr.r2.tools import TOOL_SPECS, active_specs, compact_result
from tests.r2.conftest import mini, mini_model  # noqa: F401  (fixtures)
from tests.r2.test_agent_core import CONFIG, FakeModel, finish, msg


def _on(monkeypatch):
    monkeypatch.setenv("R2_COMPRESS", "1")


def test_flag_off_keeps_the_submitted_prompt_and_specs(monkeypatch):
    monkeypatch.delenv("R2_COMPRESS", raising=False)
    assert compress_enabled() is False
    assert agent.system_prompt() == agent.SYSTEM_PROMPT
    assert active_specs() == TOOL_SPECS


def test_flag_on_uses_a_shorter_prompt_that_keeps_the_contract(monkeypatch):
    _on(monkeypatch)
    assert agent.system_prompt() == TERSE_SYSTEM_PROMPT
    assert len(TERSE_SYSTEM_PROMPT) < len(agent.SYSTEM_PROMPT)
    for term in ("answered", "partial", "not_in_corpus", "source_records", "rank_rows", "read_document",
                 "official > operational > secondary > unreliable", "Registered is not competed",
                 "athlete", "event", "year", "years", "medal", "nations", "noc", "citations", "doc_id",
                 "{rows: [{year, value}], max_year, min_year}", "NOC", "finish", "'won' = gold",
                 "Blank value = unknown, not zero", "Unknown is not negative", "Never guess"):
        assert term in TERSE_SYSTEM_PROMPT, term
    assert "terse" in TERSE_SYSTEM_PROMPT and "finish call stays normal" in TERSE_SYSTEM_PROMPT


def test_compressed_specs_keep_names_params_enums_and_required(monkeypatch):
    _on(monkeypatch)
    specs = active_specs()
    assert [s["function"]["name"] for s in specs] == [s["function"]["name"] for s in TOOL_SPECS]
    for before, after in zip(TOOL_SPECS, specs, strict=True):
        b, a = before["function"], after["function"]
        assert len(a["description"]) <= len(b["description"]), a["name"]
        assert a["parameters"]["required"] == b["parameters"].get("required")
        assert set(a["parameters"]["properties"]) == set(b["parameters"]["properties"])
        for key, prop in b["parameters"]["properties"].items():
            assert a["parameters"]["properties"][key].get("enum") == prop.get("enum")
            assert a["parameters"]["properties"][key].get("type") == prop.get("type")


def test_compressed_specs_are_smaller(monkeypatch):
    before = len(json.dumps(TOOL_SPECS, ensure_ascii=False))
    after = len(json.dumps([compressed_spec(s) for s in TOOL_SPECS], ensure_ascii=False))
    assert after < before


def test_result_header_drops_only_the_repeated_count(monkeypatch):
    rows = [{"noc": "USA", "gold": 1}, {"noc": "KEN", "gold": 2}]
    monkeypatch.delenv("R2_COMPRESS", raising=False)
    off, off_rows = compact_result(rows, "r9")
    _on(monkeypatch)
    on, on_rows = compact_result(rows, "r9")
    assert "shown_rows" in json.loads(off) and "shown_rows" not in json.loads(on)
    assert json.loads(on)["rows"] == json.loads(off)["rows"] == rows
    assert on_rows == off_rows


def test_a_cut_result_keeps_its_shown_rows_and_notice(monkeypatch):
    _on(monkeypatch)
    rows = [{"n": i} for i in range(300)]
    text, shown = compact_result(rows, "r3", max_rows=50)
    head = json.loads(text)
    assert head["shown_rows"] == len(shown) == 50 and head["total_rows"] == 300
    assert "rank_rows on r3" in head["truncated"]


def test_pinned_settings_include_the_flag(monkeypatch):
    monkeypatch.setenv("R2_COMPRESS", "0")
    with pinned_settings():
        monkeypatch.setenv("R2_COMPRESS", "1")
        assert compress_enabled() is False


def test_the_model_is_sent_the_terse_prompt(mini, monkeypatch):  # noqa: F811
    _on(monkeypatch)
    model = FakeModel([msg(finish(answer="done", citations=[]), usage=(5, 1))])
    agent.answer_question("q-c", "?", mini, model, CONFIG)
    first = model.sent[0][0]
    assert first.content == TERSE_SYSTEM_PROMPT
