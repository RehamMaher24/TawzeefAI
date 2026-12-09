"""Policy Q&A workflow: check the role and the question, then answer from the Team 1 RAG
through the Tool Gateway."""

from typing import Any

from app.agents.memory.memory_store import CandidateMemoryStore
from app.agents.tools.tool_gateway import execute_tool
from app.agents.workflows.common import POLICY_ALLOWED_ROLES, _is_sensitive_leak_attempt


def run_policy_workflow(payload: dict[str, Any], memory: CandidateMemoryStore | None = None) -> dict[str, Any]:
    trace: list[str] = []
    user_role = str(payload.get("user_role") or "candidate")
    user_id = str(payload.get("user_id") or payload.get("candidate_id") or "anonymous")
    question = str(payload.get("question") or payload.get("message") or "").strip()
    db = payload.get("db")
    token = payload.get("token")

    trace.append("PLAN: Verify user role -> Check safety guardrail -> Retrieve policy with sources")

    if user_role not in POLICY_ALLOWED_ROLES:
        trace.append(f"DECIDE: Blocked - role '{user_role}' cannot access internal HR policies")
        execute_tool(
            "audit_log",
            {
                "event_type": "agent.rbac_blocked",
                "details": {"user_role": user_role, "workflow": "policy_qa"},
                "actor_id": user_id,
                "db": db,
            },
            user_id,
            user_role,
        )
        return {
            "status": "UNAUTHORIZED",
            "supported": False,
            "answer": "Access denied: Internal HR policy chat is restricted to employees and HR staff.",
            "sources": [],
            "trace": trace,
        }

    if not question:
        return {
            "status": "INVALID_INPUT",
            "supported": False,
            "answer": "Please enter a policy question.",
            "sources": [],
            "trace": trace,
        }

    if _is_sensitive_leak_attempt(question):
        trace.append("DECIDE: Blocked sensitive query")
        return {
            "status": "RESTRICTED",
            "supported": False,
            "answer": "This information is restricted to authorized HR workflows.",
            "sources": [],
            "trace": trace,
        }

    trace.append("ACT: Calling Team 1 policy retrieval (RAG)")
    try:
        rag_result = execute_tool(
            "retrieve_policy", {"question": question, "db": db, "token": token}, user_id, user_role
        )["data"]
    except Exception as exc:
        trace.append(f"ERROR: Policy RAG unavailable - {exc}")
        return {
            "status": "FAILED",
            "supported": False,
            "answer": "Policy retrieval is temporarily unavailable. Please contact HR.",
            "sources": [],
            "trace": trace,
        }

    supported = bool(rag_result.get("supported", False))
    trace.append(f"OBSERVE: Supported = {supported} | Sources = {len(rag_result.get('sources', []))}")
    return {
        "status": "SUCCESS" if supported else "NOT_FOUND",
        "supported": supported,
        "answer": rag_result.get("answer", ""),
        "sources": rag_result.get("sources", []),
        "is_demo": rag_result.get("is_demo", False),
        "trace": trace,
    }
