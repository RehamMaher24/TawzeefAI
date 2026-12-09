"""Interview scheduling workflow: list the free slots or book one (tools via the Tool Gateway)."""

from typing import Any

from app.agents.config import settings as config
from app.agents.core.exceptions import AuthorizationError, DoubleBookingError
from app.agents.memory.memory_store import CandidateMemoryStore, default_memory
from app.agents.tools.tool_gateway import execute_tool


def run_scheduling_workflow(payload: dict[str, Any], memory: CandidateMemoryStore | None = None) -> dict[str, Any]:
    mem = memory or default_memory
    trace: list[str] = []

    candidate_id = str(payload.get("candidate_id") or payload.get("user_id") or "anonymous")
    user_id = str(payload.get("user_id") or candidate_id)
    user_role = str(payload.get("user_role") or "candidate")
    action = str(payload.get("action") or "list").lower()
    slot_id = payload.get("selected_slot_id") or payload.get("slot_id")
    offer_id = payload.get("offer_id")
    db = payload.get("db")
    token = payload.get("token")

    record = mem.get(candidate_id)
    trace.append(f"PLAN: Interview scheduling (action={action})")
    trace.append(f"MEMORY: Current candidate status = {record['status']}")

    if action == "list" or not slot_id:
        trace.append("ACT: Fetching available interview slots")
        slots = execute_tool("get_available_slots", {"db": db, "token": token}, user_id, user_role)["data"]
        mem.update(candidate_id, available_slots=slots)
        return {
            "status": "SLOTS_AVAILABLE" if slots else "NO_SLOTS",
            "available_slots": slots,
            "reason": "Select a slot ID to book your interview." if slots else "No interview slots available right now.",
            "trace": trace,
        }

    if config.USE_MOCK_SCHEDULING and record["status"] not in ("shortlisted", "interview_scheduled"):
        trace.append("DECIDE: Stop - candidate must be shortlisted before booking")
        return {
            "status": "NOT_ELIGIBLE_FOR_BOOKING",
            "reason": "Interview booking is only available after passing initial CV screening.",
            "trace": trace,
        }

    trace.append(f"ACT: Booking interview slot '{slot_id}'")
    try:
        booking = execute_tool(
            "book_slot",
            {"slot_id": str(slot_id), "candidate_id": candidate_id, "offer_id": offer_id, "db": db, "token": token},
            user_id,
            user_role,
        )["data"]
    except DoubleBookingError as exc:
        trace.append(f"ERROR: DoubleBookingError - {exc}")
        return {
            "status": "BOOKING_CONFLICT",
            "reason": str(exc),
            "available_slots": execute_tool(
                "get_available_slots", {"db": db, "token": token}, user_id, user_role
            )["data"],
            "trace": trace,
        }
    except AuthorizationError as exc:
        trace.append(f"DECIDE: Blocked - {exc}")
        return {"status": "UNAUTHORIZED", "reason": str(exc), "trace": trace}
    except Exception as exc:
        trace.append(f"ERROR: {type(exc).__name__} - {exc}")
        return {"status": "FAILED", "reason": f"Could not complete booking: {exc}", "trace": trace}

    mem.update(candidate_id, status="interview_scheduled", booked_slot=booking)
    mem.add_message(candidate_id, "assistant", f"Interview confirmed for slot {booking.get('starts_at')}.")
    execute_tool(
        "audit_log",
        {
            "event_type": "agent.interview_booked",
            "details": {"candidate_id": candidate_id, "slot_id": slot_id, "booking": booking},
            "actor_id": user_id,
            "entity_type": "interview_booking",
            "entity_id": str(booking.get("id", slot_id)),
            "db": db,
        },
        user_id,
        user_role,
    )
    trace.append("FINISH: Interview booked and saved to candidate memory")

    return {
        "status": "INTERVIEW_SCHEDULED",
        "reason": f"Interview confirmed for {booking.get('starts_at')}.",
        "booking": booking,
        "trace": trace,
    }
