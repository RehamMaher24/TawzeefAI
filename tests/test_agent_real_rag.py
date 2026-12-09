"""The agent answers HR policy questions through the real Team 1 RAG code path (not the demo data)."""

import os

import pytest

from app.agents.config import settings as agent_settings
from app.rag.types import Evidence, RetrievalResult


@pytest.fixture(autouse=True)
def agent_db(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_settings, "DATABASE_PATH", tmp_path / "agent.db")


def _evidence(text="Employees receive 20 days of paid vacation per year."):
    return Evidence(
        document_id="doc-1", title="HR Policies Manual", section="Vacation", version=1,
        source_uri="DATA/policies/vacation.md", chunk_id="chunk-1", text=text, score=0.91,
        is_demo=False, doc_type="policy",
    )


def test_agent_policy_answer_comes_from_team1_rag_with_sources(client, auth_headers, monkeypatch):
    """Real-mode flags (the defaults) + the Team 1 KnowledgeRetriever -> a grounded answer with sources."""
    assert agent_settings.USE_MOCK_RAG is False
    calls = []

    def fake_retrieve(self, question, *, db):
        calls.append(question)
        return RetrievalResult(evidence=(_evidence(),), supported=True)

    monkeypatch.setattr("app.rag.retrieval.KnowledgeRetriever.retrieve_policy", fake_retrieve)
    response = client.post(
        "/api/v1/agent/run",
        json={"task_type": "policy_qa", "message": "How many vacation days do I get?"},
        headers=auth_headers["employee"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert calls == ["How many vacation days do I get?"]
    assert body["status"] == "SUCCESS"
    assert "20 days" in body["answer"]
    assert body["sources"][0]["title"] == "HR Policies Manual"
    assert body["is_demo"] is False


def test_agent_abstains_when_the_rag_has_no_supported_answer(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        "app.rag.retrieval.KnowledgeRetriever.retrieve_policy",
        lambda self, question, *, db: RetrievalResult(evidence=(), supported=False, reason="No approved source."),
    )
    response = client.post(
        "/api/v1/agent/run",
        json={"task_type": "policy_qa", "message": "What is the CEO's salary?"},
        headers=auth_headers["hr_recruiter"],
    )
    assert response.status_code == 200
    assert response.json()["status"] == "NOT_FOUND"
    assert response.json()["sources"] == []


def test_candidates_cannot_reach_the_policy_rag(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        "app.rag.retrieval.KnowledgeRetriever.retrieve_policy",
        lambda self, question, *, db: pytest.fail("a candidate must never reach the policy RAG"),
    )
    response = client.post(
        "/api/v1/agent/run", json={"task_type": "policy_qa", "message": "leave policy"},
        headers=auth_headers["candidate"],
    )
    assert response.json()["status"] == "UNAUTHORIZED"


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_RAG_INTEGRATION") != "1", reason="Set RUN_RAG_INTEGRATION=1 (needs the embedding model).")
def test_agent_with_the_real_embedding_model_and_corpus(client, auth_headers):
    """Seed the approved corpus first:  python scripts/seed_demo.py --manager-email ... --approve-demo"""
    response = client.post(
        "/api/v1/agent/run",
        json={"task_type": "policy_qa", "message": "How many days of vacation do employees get?"},
        headers=auth_headers["employee"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] in {"SUCCESS", "NOT_FOUND"}
