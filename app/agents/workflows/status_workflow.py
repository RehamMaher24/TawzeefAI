"""Candidate status workflow: reads live DB application status when available, backed by agent memory."""

from typing import Any

from app.agents.memory.memory_store import CandidateMemoryStore, default_memory
from app.agents.workflows.common import _is_sensitive_leak_attempt

STATUS_LABELS = {
    "applied": "Applied",
    "parsing_failed": "Action Required (CV Upload)",
    "screened": "Screened",
    "shortlisted": "Shortlisted",
    "awaiting_candidate_response": "Interview Invitation Sent",
    "interview_scheduled": "Interview Scheduled",
    "interviewed": "Interview Completed",
    "offered": "Offer Extended",
    "hired": "Hired",
    "rejected": "Not Selected",
    "withdrawn": "Withdrawn",
}


def sync_candidate_memory_from_db(
    candidate_id: str,
    db: Any,
    memory: CandidateMemoryStore | None = None,
) -> dict[str, Any]:
    """Load the candidate's latest application & booking from the database into agent memory."""
    mem = memory or default_memory
    if db is None or not candidate_id:
        return mem.get(candidate_id)

    try:
        from sqlalchemy import select

        from app.models import Application, InterviewBooking, JobRole

        latest_app = db.scalar(
            select(Application)
            .where(Application.candidate_id == candidate_id)
            .order_by(Application.updated_at.desc(), Application.created_at.desc())
        )
        if latest_app is None:
            return mem.get(candidate_id)

        job = db.get(JobRole, latest_app.job_id)
        booking = db.scalar(
            select(InterviewBooking)
            .where(
                InterviewBooking.application_id == latest_app.id,
                InterviewBooking.status == "active",
            )
            .order_by(InterviewBooking.starts_at.asc())
        )
        booked_slot = (
            {
                "id": booking.id,
                "slot_id": booking.slot_id,
                "starts_at": booking.starts_at.isoformat(),
                "ends_at": booking.ends_at.isoformat(),
                "status": booking.status,
            }
            if booking is not None
            else None
        )
        return mem.update(
            candidate_id,
            status=latest_app.status,
            application_id=latest_app.id,
            job_id=latest_app.job_id,
            job_title=job.title if job is not None else None,
            booked_slot=booked_slot,
        )
    except Exception:
        return mem.get(candidate_id)


def run_status_workflow(payload: dict[str, Any], memory: CandidateMemoryStore | None = None) -> dict[str, Any]:
    mem = memory or default_memory
    trace: list[str] = []

    user_role = str(payload.get("user_role") or "candidate")
    caller_id = str(payload.get("user_id") or payload.get("candidate_id") or "")
    target_candidate_id = str(payload.get("target_candidate_id") or payload.get("candidate_id") or caller_id)
    message = str(payload.get("message") or "")
    db = payload.get("db")

    trace.append("PLAN: Verify candidate ownership -> Read candidate memory")

    if user_role == "candidate" and (target_candidate_id != caller_id or _is_sensitive_leak_attempt(message)):
        trace.append("DECIDE: Blocked cross-candidate data access attempt")
        return {
            "status": "UNAUTHORIZED",
            "reason": "Access denied: You can only view your own application status.",
            "trace": trace,
        }

    record = sync_candidate_memory_from_db(target_candidate_id, db, memory=mem)
    trace.append(f"OBSERVE: Loaded status = {record['status']}")

    friendly_status = STATUS_LABELS.get(record["status"], record["status"].replace("_", " ").title())
    booked = record.get("booked_slot")
    summary = f"Your current application status is: **{friendly_status}**."
    if record.get("job_title"):
        summary += f" Position: **{record['job_title']}**."
    if booked:
        summary += f" Confirmed interview: **{booked.get('starts_at')}**."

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
