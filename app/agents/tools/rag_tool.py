"""RAG tool: answer HR policy questions from the approved documents (Team 1 RAG, with mock mode)."""

from typing import Any

from app.agents.config import settings as config
from app.agents.core.retry import run_with_retry
from app.agents.data.mock_data import MOCK_POLICIES
from app.agents.tools.hr_tool import _http_client


def call_retrieve_policy(question: str, *, db: Any = None, token: str | None = None) -> dict[str, Any]:
    if db is not None and not config.USE_MOCK_RAG:
        def _run_db():
            from app.core.config import get_settings
            from app.rag.answers import grounded_answer
            from app.rag.retrieval import KnowledgeRetriever

            result = KnowledgeRetriever().retrieve_policy(question, db=db)
            answer = grounded_answer(result, question, get_settings())
            return {
                "supported": result.supported,
                "answer": answer,
                "sources": list(result.sources),
                "is_demo": result.is_demo,
                "reason": result.reason or result.clarification,
            }

        return run_with_retry(_run_db)

    if config.USE_MOCK_RAG:
        q = question.lower()
        for item in MOCK_POLICIES:
            if any(word in q for word in item["keywords"]):
                return {
                    "supported": True,
                    "answer": item["answer"],
                    "sources": [{"title": "HR Policy Manual", "source_uri": item["source"]}],
                    "is_demo": True,
                    "reason": None,
                }
        return {
            "supported": False,
            "answer": "I could not find a backed answer in the approved HR policy documents. Please contact HR.",
            "sources": [],
            "is_demo": True,
            "reason": "No matching policy chunk found.",
        }

    def _run_http():
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with _http_client() as client:
            resp = client.post(
                f"{config.TEAM1_API_BASE_URL}/api/v1/chat/policy",
                json={"question": question},
                headers=headers,
            )
            resp.raise_for_status()
            return resp.json()

    return run_with_retry(_run_http)
