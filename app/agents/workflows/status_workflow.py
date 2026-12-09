"""Candidate status workflow: a candidate reads only their own status from the agent memory."""

from typing import Any

from app.agents.memory.memory_store import CandidateMemoryStore, default_memory
from app.agents.workflows.common import _is_sensitive_leak_attempt


def run_status_workflow(payload: dict[str, Any], memory: CandidateMemoryStore | None = None) -> dict[str, Any]:
    mem = memory or default_memory
    trace: list[str] = []

    user_role = str(payload.get("user_role") or "candidate")
    caller_id = str(payload.get("user_id") or payload.get("candidate_id") or "")
    target_candidate_id = str(payload.get("target_candidate_id") or payload.get("candidate_id") or caller_id)
    message = str(payload.get("message") or "")

    trace.append("PLAN: Verify candidate ownership -> Read candidate memory")

    if user_role == "candidate" and (target_candidate_id != caller_id or _is_sensitive_leak_attempt(message)):
        trace.append("DECIDE: Blocked cross-candidate data access attempt")
        return {
            "status": "UNAUTHORIZED",
            "reason": "Access denied: You can only view your own application status.",
            "trace": trace,
        }

    record = mem.get(target_candidate_id)
    trace.append(f"OBSERVE: Loaded status = {record['status']}")

    booked = record.get("booked_slot")
    summary = f"Your current application status is: {record['status']}."
    if record.get("job_title"):
        summary += f" Role: {record['job_title']}."
    if booked:
        summary += f" Confirmed interview: {booked.get('starts_at')}."

    return {
        "status": "SUCCESS",
        "candidate_status": record["status"],
        "job_title": record.get("job_title"),
        "booked_slot": booked,
        "available_slots": record.get("available_slots", []),
        "message": summary,
        "history_count": len(record.get("messages", [])),
        "trace": trace,
    }
