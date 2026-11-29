"""Source-conflict resolution: the edge-derivation rules on hand-built records (no corpus text),
the resolved/header output, the optional tool, and the additive schema and loader."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from ogr.graph.schema import (
    QUERIES_DIR,
    R2_SOURCES_QUERY_FILE,
    R2_SOURCES_SCHEMA_PATH,
    has_r2_sources_schema,
    install_r2_sources,
)
from ogr.r2.build import load_r2_sources
from ogr.r2.corpus_model import CorpusModel, ReportsOn, SourceRecord
from ogr.r2.graph_backend import RESOLVE_QUERY_NAME
from ogr.r2.local_graph import LocalR2Graph
from ogr.r2.resolution import (
    EXCERPT_CHARS,
    derive_resolution,
    effective_at,
    extract_fields,
    parse_con_list,
    parse_edge_list,
    publisher_name,
    resolve_rows,
)
from ogr.r2.tools import active_tool_names

EV = "ev-1"


def rec(doc_id, authority, published, text, source="Desk", title="T"):
    return SourceRecord(doc_id=doc_id, title=title, source_name=source, published_text="",
                        published_at=published, authority=authority, text=text)


def model(*records, event=EV):
    m = CorpusModel()
    m.sources = list(records)
    m.links = [ReportsOn(r.doc_id, event, 1.0) for r in records]
    return m


def edges(m):
    res = derive_resolution(m)
    sup = {(e.winner, e.loser): (e.reason, e.field) for e in res.supersedes}
    con = {(e.a, e.b): e.field for e in res.contradicts}
    return sup, con


# --- field extraction ------------------------------------------------------------------------

def test_publisher_drops_a_trailing_qualifier():
    assert publisher_name("Jury (signed certificate)") == "Jury"
    assert publisher_name("Jury") == "Jury"
    assert publisher_name("") == ""


def test_effective_date_comes_from_the_text_else_publication():
    assert effective_at("Transfer approved, effective 1 February 2029.", "2029-01-20T10:00:00-08:00").startswith(
        "2029-02-01")
    assert effective_at("No date here.", "2028-07-01T09:00:00-07:00") == "2028-07-01T09:00:00-07:00"


def test_start_times_compare_as_instants_across_zones():
    a = extract_fields("Match start: 15 July 2028, 18:30 PDT.")
    b = extract_fields("Match start: 16 July 2028, 01:30 UTC.")
    assert a["start"] == b["start"]


def test_a_from_span_is_the_old_value_not_the_new_one():
    f = extract_fields("Start moved from 29 July, 19:00 PDT to 30 July, 09:00 PDT.")
    assert f["start"] == extract_fields("Start: 30 July 2028, 09:00 PDT.")["start"]


def test_head_counts_of_different_populations_do_not_conflict():
    registered = extract_fields("Registered entries: 42 entry slots.")
    competed = extract_fields("40 athletes competed.")
    assert "count.registered" in registered and "count.competed" in competed
    assert not registered.keys() & competed.keys()


def test_negated_durations_state_no_value():
    assert "duration" in extract_fields("Pause of about 14 min.")
    assert "duration" not in extract_fields("No stoppage entry; a 14 minute pause could not be verified.")


def test_podium_from_medal_words_ranks_and_ordinals():
    a = extract_fields("gold Ana Pop (ROU), silver Bo Lee (KOR), bronze Cy Dee (FRA) and Ed Fox (GBR)")
    assert a["podium.bronze"] == frozenset({"cy dee", "ed fox"})
    b = extract_fields("1 Ana Pop, 2 Bo Lee, 3 Cy Dee")
    assert b["podium.silver"] == frozenset({"bo lee"})
    c = extract_fields("Ana Pop first, Bo Lee second and Cy Dee third")
    assert c["podium.gold"] == frozenset({"ana pop"})


# --- edge derivation -------------------------------------------------------------------------

def test_higher_authority_and_later_wins_for_both_reasons():
    m = model(rec("a", "operational", "2028-06-15T13:00:00-07:00", "Women's omnium: Long Beach Arena."),
              rec("b", "official", "2028-07-01T09:00:00-07:00", "Women's omnium: Carson Velodrome."))
    sup, con = edges(m)
    assert sup == {("b", "a"): ("both", "venue")} and not con


def test_higher_authority_wins_even_when_older():
    m = model(rec("a", "official", "2028-07-27T19:00:00-07:00", "40 athletes competed."),
              rec("b", "secondary", "2028-07-28T09:00:00-07:00", "42 shooters lined up."))
    sup, _ = edges(m)
    assert sup == {("a", "b"): ("authority", "count.competed")}


def test_same_reliable_class_later_effective_wins():
    m = model(rec("a", "official", "2028-07-01T09:00:00-07:00", "Venue: Alpha Arena."),
              rec("b", "official", "2028-07-05T09:00:00-07:00", "Venue: Beta Arena."))
    sup, con = edges(m)
    assert sup == {("b", "a"): ("effective_date", "venue")} and not con


def test_rival_unreliable_records_contradict_and_neither_wins():
    m = model(rec("a", "unreliable", "2028-07-26T18:10:00-07:00", "A pause of about 11 minutes."),
              rec("b", "unreliable", "2028-07-26T21:55:00-07:00", "Pause approx. 14 min."))
    sup, con = edges(m)
    assert not sup and con == {("a", "b"): "duration"}


def test_agreeing_records_and_records_of_other_events_make_no_edge():
    same = model(rec("a", "official", "2028-07-01T09:00:00-07:00", "Venue: Alpha Arena."),
                 rec("b", "secondary", "2028-07-02T09:00:00-07:00", "Held at Alpha Arena."))
    assert edges(same) == ({}, {})
    other = CorpusModel(sources=[rec("a", "official", "2028-07-01T09:00:00-07:00", "Venue: Alpha Arena."),
                                 rec("b", "unreliable", "2028-07-02T09:00:00-07:00", "Venue: Beta Arena.")],
                        links=[ReportsOn("a", "ev-1", 1.0), ReportsOn("b", "ev-2", 1.0)])
    assert edges(other) == ({}, {})


def test_an_explicit_effective_date_orders_records():
    m = model(rec("a", "official", "2028-07-23T12:00:00-07:00", "Entered for Denmark (DEN)."),
              rec("b", "official", "2029-01-20T10:00:00-08:00",
                  "Transfer from Denmark (DEN) to Norway (NOR) approved, effective 1 February 2029."))
    sup, _ = edges(m)
    assert sup == {("b", "a"): ("effective_date", "noc")}


def test_sources_are_one_per_publisher_with_the_best_class():
    m = model(rec("a", "official", "2028-07-01T09:00:00-07:00", "x", source="Jury (signed)"),
              rec("b", "operational", "2028-07-02T09:00:00-07:00", "y", source="Jury"),
              rec("c", "unreliable", "2028-07-03T09:00:00-07:00", "z", source="Blog"))
    res = derive_resolution(m)
    assert [(n, c) for _, n, c in res.sources] == [("Blog", "unreliable"), ("Jury", "official")]
    assert len(res.from_source) == 3 and {s for _, s in res.from_source} == {sid for sid, _, _ in res.sources}


# --- resolved record and headers ---------------------------------------------------------------

def _rows(m, base, **kw):
    """Local tool rows for records linked to one of the mini corpus' events."""
    event_id = next(e.event_id for e in base.events if e.doc_id == "L1")
    m.events = base.events
    m.links = [ReportsOn(r.doc_id, event_id, 1.0) for r in m.sources]
    return LocalR2Graph(m).resolve_source_records("", 0, **kw).rows


def test_resolved_record_is_full_and_the_rest_are_headers(mini_model):
    long_text = "Women's omnium: Long Beach Arena. " + "filler " * 80
    m = model(rec("a", "operational", "2028-06-15T13:00:00-07:00", long_text),
              rec("b", "official", "2028-07-01T09:00:00-07:00", "Women's omnium: Carson Velodrome."))
    rows = _rows(m, mini_model)
    assert rows[0]["doc_id"] == "b" and rows[0]["resolved"] and rows[0]["text"].endswith("Velodrome.")
    assert rows[0]["supersedes"] == ["a"]
    header = rows[1]
    assert header["doc_id"] == "a" and header["superseded_by"] == ["b"]
    assert "text" not in header and len(header["excerpt"]) == EXCERPT_CHARS


def test_as_of_before_the_winner_takes_effect_keeps_the_older_record(mini_model):
    m = model(rec("a", "operational", "2028-06-15T13:00:00-07:00", "Venue: Alpha Arena."),
              rec("b", "official", "2028-07-01T09:00:00-07:00", "Venue: Beta Arena."))
    before = _rows(m, mini_model, as_of="2028-06-20T00:00:00-07:00")
    assert before[0]["doc_id"] == "a"
    assert before[1]["doc_id"] == "b" and before[1]["after_as_of"] and before[1]["superseded_by"] == []
    after = _rows(m, mini_model, as_of="2028-07-02T00:00:00-07:00")
    assert after[0]["doc_id"] == "b" and after[1]["superseded_by"] == ["b"]


def test_contradicting_records_are_both_reported_not_settled(mini_model):
    m = model(rec("a", "unreliable", "2028-07-26T18:10:00-07:00", "A pause of about 11 minutes."),
              rec("b", "unreliable", "2028-07-26T21:55:00-07:00", "Pause approx. 14 min."))
    rows = _rows(m, mini_model)
    assert {r["doc_id"]: r["contradicts"] for r in rows} == {"a": ["b"], "b": ["a"]}


def test_no_rows_and_nothing_in_effect_resolve_to_no_record():
    assert resolve_rows([]) == []
    only = [{"doc_id": "a", "authority": "official", "published_at": "2030-01-01T00:00:00+00:00",
             "effective_at": "2030-01-01T00:00:00+00:00", "text": "x", "superseded_by": [], "contradicts": []}]
    out = resolve_rows(only, "2028-01-01T00:00:00+00:00")
    assert len(out) == 1 and out[0]["after_as_of"] and "resolved" not in out[0]


def test_gsql_list_strings_parse():
    assert parse_edge_list("b|both|venue|2028-07-01T09:00:00-07:00\n") == [
        {"doc_id": "b", "reason": "both", "field": "venue", "effective_from": "2028-07-01T09:00:00-07:00"}]
    assert parse_con_list("b|duration\nc|duration\n") == [{"doc_id": "b", "field": "duration"},
                                                          {"doc_id": "c", "field": "duration"}]
    assert parse_edge_list("") == [] and parse_con_list("") == []


# --- the optional tool ---------------------------------------------------------------------------

def test_the_tool_is_off_unless_the_flag_is_set(monkeypatch):
    monkeypatch.delenv("R2_SOURCE_RESOLUTION", raising=False)
    assert "resolve_source_records" not in active_tool_names()
    monkeypatch.setenv("R2_SOURCE_RESOLUTION", "1")
    assert "resolve_source_records" in active_tool_names()


# --- additive schema, query and loader -------------------------------------------------------------

def test_schema_job_and_query_only_add():
    schema = R2_SOURCES_SCHEMA_PATH.read_text(encoding="utf-8")
    code = "\n".join(line for line in schema.splitlines() if not line.lstrip().startswith("//"))
    assert not re.search(r"\b(DROP|ALTER|DELETE)\b", code, re.I)
    assert code.count("ADD DIRECTED EDGE") == 1 and code.count("ADD UNDIRECTED EDGE") == 1
    assert "ADD VERTEX" not in code
    query = (QUERIES_DIR / R2_SOURCES_QUERY_FILE).read_text(encoding="utf-8")
    assert f"CREATE OR REPLACE QUERY {RESOLVE_QUERY_NAME}" in query
    assert not re.search(r"\b(INSERT|DELETE|UPSERT)\b", query, re.I)
    assert Path(QUERIES_DIR / R2_SOURCES_QUERY_FILE).name == "r2_event_resolution.gsql"


class FakeConn:
    def __init__(self, edge_types=()):
        self.edge_types = list(edge_types)
        self.gsql_calls: list[str] = []
        self.installed: set[str] = set()
        self.vertices: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}

    def getEdgeTypes(self, force=False):
        return list(self.edge_types)

    def gsql(self, text):
        self.gsql_calls.append(text)
        if "add_r2_sources" in text:
            self.edge_types += ["RECORD_SUPERSEDES", "RECORD_CONTRADICTS"]
        self.installed.update(re.findall(r"INSTALL QUERY (\w+)", text))
        return "ok"

    def getInstalledQueries(self):
        return {f"GET /query/OlympicGraphRAG/{n}": {} for n in self.installed}

    def upsertVertices(self, vtype, rows):
        self.vertices.setdefault(vtype, {}).update({v: a for v, a in rows})

    def upsertEdges(self, src, edge, tgt, rows, **_):
        self.edges.setdefault(edge, {}).update({(s, t): a for s, t, a in rows})


class FakeClient:
    def __init__(self, conn):
        self.conn = conn

    def _ensure_connection(self):
        pass

    def _require_conn(self):
        return self.conn


def test_install_adds_the_job_once_and_only_this_query():
    conn = FakeConn()
    client = FakeClient(conn)
    install_r2_sources(client)
    assert has_r2_sources_schema(client)
    assert conn.installed == {RESOLVE_QUERY_NAME}
    install_r2_sources(client)  # again: no second schema job, the query is replaced
    assert sum("add_r2_sources" in c and "SCHEMA_CHANGE" in c for c in conn.gsql_calls) == 1
    assert conn.installed == {RESOLVE_QUERY_NAME}


def test_loader_upserts_sources_and_edges_and_is_idempotent():
    m = model(rec("a", "operational", "2028-06-15T13:00:00-07:00", "Venue: Alpha Arena.", source="Plan (draft)"),
              rec("b", "official", "2028-07-01T09:00:00-07:00", "Venue: Beta Arena.", source="Ops"),
              rec("c", "unreliable", "2028-07-26T18:10:00-07:00", "About 11 minutes.", source="Blog"),
              rec("d", "unreliable", "2028-07-26T21:55:00-07:00", "About 14 min.", source="Notes"))
    conn = FakeConn()
    client = FakeClient(conn)
    vertices, edge_counts = load_r2_sources(client, m)
    assert vertices == {"Source": 4}
    assert edge_counts == {"FROM_SOURCE": 4, "RECORD_SUPERSEDES": 1, "RECORD_CONTRADICTS": 1}
    assert conn.edges["RECORD_SUPERSEDES"][("b", "a")]["reason"] == "both"
    assert conn.vertices["Source"]["r2src:plan"]["source_class"] == "operational"
    again = load_r2_sources(client, m)
    assert again == (vertices, edge_counts)
    assert len(conn.edges["FROM_SOURCE"]) == 4 and len(conn.vertices["Source"]) == 4


@pytest.mark.parametrize("name", ["resolve_source_records"])
def test_protocol_has_the_method(name):
    from ogr.r2.graph_backend import R2Graph, TigerGraphR2

    assert hasattr(R2Graph, name) and hasattr(TigerGraphR2, name) and hasattr(LocalR2Graph, name)
