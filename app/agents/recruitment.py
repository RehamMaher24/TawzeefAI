"""LangGraph-backed recruitment workflow with explicit state and routing."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, TypedDict

from app.tools.registry import match_resume_to_role_tool, parse_resume_tool


class RecruitmentState(TypedDict, total=False):
    application_id: str
    resume_path: str
    job: dict[str, Any]
    question: str
    history: list[dict[str, str]]
    profile: dict[str, Any]
    match: dict[str, Any]
    policy_result: dict[str, Any]
    next_step: str
    error: str
    schedule_options: list[dict[str, Any]]
    schedule_requested: bool


_DEMOGRAPHIC_FIELDS = re.compile(
    r"(?i)\b(?:date of birth|dob)\s*[:=-]?\s*\d{1,4}[/-]\d{1,2}[/-]\d{1,4}|"
    r"\bage\s*[:=-]\s*\d{1,3}\b|"
    r"\b(?:gender|sex)\s*[:=-]\s*(?:female|male|non[- ]?binary|woman|man|other)\b|"
    r"\bmarital status\s*[:=-]\s*(?:single|married|divorced|widowed)\b"
)


def redact_demographic_fields(text: str) -> str:
    """Mask job-irrelevant demographic labels missing from the parser's PII rules."""
    return _DEMOGRAPHIC_FIELDS.sub("[REDACTED]", text)


def _parse(state: RecruitmentState) -> dict[str, Any]:
    parsed = parse_resume_tool(state["resume_path"])
    if "error" in parsed:
        return {"error": parsed["error"]}
    # The matcher uses masked_text; remove raw identifiers and unmasked summaries
    # from the graph checkpoint before state is persisted by LangGraph.
    parsed["full_name"] = None
    parsed["email"] = None
    parsed["phone"] = None
    parsed["summary"] = ""
    parsed["masked_text"] = redact_demographic_fields(parsed.get("masked_text", ""))
    for item in parsed.get("experience", []):
        item["description"] = ""
    return {"profile": parsed}


def _match(state: RecruitmentState) -> dict[str, Any]:
    result = match_resume_to_role_tool(state["profile"], state["job"])
    if "error" in result:
        return {"error": result["error"]}
    return {"match": result}


def _parse_route(state: RecruitmentState) -> str:
    return "error" if state.get("error") else "match"


def _match_route(state: RecruitmentState) -> str:
    if state.get("error"):
        return "error"
    return _route_schedule(state)


def _route(state: RecruitmentState) -> str:
    return "policy" if state.get("question") else "done"


def _policy(state: RecruitmentState) -> dict[str, Any]:
    # Resolve policy via Team 1's existing RAG retriever and keep source IDs.
    from app.rag.retrieval import retrieve_policy

    try:
        result = retrieve_policy(state["question"])
        return {"policy_result": {"supported": result.supported, "reason": result.reason,
                                  "sources": [source.model_dump() if hasattr(source, "model_dump") else source.__dict__
                                              for source in result.evidence]}}
    except Exception:
        return {"policy_result": {"supported": False,
                                  "reason": "Policy retrieval is unavailable. Please contact HR.",
                                  "sources": []}}


def _schedule(state: RecruitmentState) -> dict[str, Any]:
    return {"schedule_requested": True}


def _route_schedule(state: RecruitmentState) -> str:
    return "schedule" if state.get("next_step") == "schedule" else _route(state)


@lru_cache(maxsize=1)
def build_recruitment_graph():
    """Compile the StateGraph; import fails clearly if LangGraph isn't installed."""
    try:
        from langgraph.checkpoint.memory import MemorySaver
        from langgraph.graph import END, StateGraph
    except ImportError as exc:
        raise RuntimeError("Install the project dependencies to enable LangGraph workflows.") from exc
    graph = StateGraph(RecruitmentState)
    graph.add_node("parse_resume", _parse)
    graph.add_node("match_resume_to_role", _match)
    graph.add_node("retrieve_policy", _policy)
    graph.add_node("schedule_options", _schedule)
    graph.set_entry_point("parse_resume")
    graph.add_conditional_edges("parse_resume", _parse_route,
                                {"error": END, "match": "match_resume_to_role"})
    graph.add_conditional_edges("match_resume_to_role", _match_route,
                                {"error": END, "policy": "retrieve_policy", "schedule": "schedule_options", "done": END})
    graph.add_edge("retrieve_policy", END)
    graph.add_edge("schedule_options", END)
    return graph.compile(checkpointer=MemorySaver())


def run_recruitment_workflow(state: RecruitmentState) -> RecruitmentState:
    state = dict(state)
    db = state.pop("db", None)
    thread_id = state.get("application_id", "local-demo")
    result = build_recruitment_graph().invoke(
        {**state, "history": list(state.get("history", []))},
        config={"configurable": {"thread_id": thread_id}},
    )
    if result.get("schedule_requested") and db is not None:
        from app.services.scheduling import list_available_slots

        slots = list_available_slots(db)
        result["schedule_options"] = [{"id": slot.id, "starts_at": slot.starts_at.isoformat(),
                                       "ends_at": slot.ends_at.isoformat()} for slot in slots]
    return result
