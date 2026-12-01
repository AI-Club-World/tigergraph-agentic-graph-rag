"""GET /r2/doc/{doc_id} and GET /r2/submission/public: read-only provenance for the Round-2 page."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

import ogr.api.main as api_main


@pytest.fixture
def client(monkeypatch, tmp_path):
    corpus = tmp_path / "corpus.jsonl"
    rows = [
        {"doc_id": "Q1", "title": "First event", "url": "https://example.org/a", "text": "x" * 700},
        {"doc_id": "Q2", "title": "Second", "url": "http://insecure.example/b", "text": "short text"},
    ]
    corpus.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    submission = tmp_path / "answers_public.jsonl"
    submission.write_text(json.dumps({"qid": "r2-pub-001", "status": "answered"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(api_main, "R2_LOCAL_CORPUS", corpus)
    monkeypatch.setattr(api_main, "_r2_docs_cache", None)
    monkeypatch.setattr(api_main, "R2_SUBMISSION_PUBLIC", submission)
    hidden = tmp_path / "answers_hidden.jsonl"
    hidden.write_text(json.dumps({"qid": "r2-001", "status": "partial"}) + "\n")
    monkeypatch.setattr(api_main, "R2_SUBMISSION_HIDDEN", hidden)
    return TestClient(api_main.app)


def test_doc_returns_title_and_capped_excerpt(client):
    body = client.get("/r2/doc/Q1").json()
    assert body["doc_id"] == "Q1"
    assert body["title"] == "First event"
    assert body["url"] == "https://example.org/a"
    assert body["excerpt"].endswith("…")
    assert len(body["excerpt"]) == 601  # 600 characters plus the ellipsis


def test_doc_short_text_is_not_truncated_and_non_https_url_is_dropped(client):
    body = client.get("/r2/doc/Q2").json()
    assert body["excerpt"] == "short text"
    assert body["url"] is None


def test_doc_unknown_or_malformed_id_is_404(client):
    assert client.get("/r2/doc/NOPE").status_code == 404
    assert client.get("/r2/doc/..%2Fetc").status_code == 404


def test_submission_public_serves_the_committed_records(client):
    body = client.get("/r2/submission/public").json()
    assert body == [{"qid": "r2-pub-001", "status": "answered"}]


def test_submission_is_read_only(client):
    assert client.post("/r2/submission/public", json={}).status_code == 405


def test_submission_hidden_serves_the_shipped_answers_only(client, monkeypatch, tmp_path):
    assert client.get("/r2/submission/hidden").json() == [{"qid": "r2-001", "status": "partial"}]
    assert client.post("/r2/submission/hidden", json={}).status_code == 405
    monkeypatch.setattr(api_main, "R2_SUBMISSION_HIDDEN", tmp_path / "absent.jsonl")
    assert client.get("/r2/submission/hidden").status_code == 404
