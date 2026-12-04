"""Turn an HR decision on a match result into the calls Team 1's API expects.

Rules taken from the backend (app/api/applications.py and app/services/applications.py):
  * the screening score must be between 0 and 1 (the matcher gives 0 to 100);
  * recording a screening does NOT change the application status;
  * an override needs a reason;
  * status changes must follow ALLOWED_TRANSITIONS, so rejecting an application that is still
    "applied" takes two steps: applied -> screened -> rejected.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from ui.api_client import ApiError

# Copy of ALLOWED_TRANSITIONS in app/services/applications.py. tests/unit/test_decision_flow.py
# compares the two whenever the backend code can be imported, so a drift is caught.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "applied": {"screened", "withdrawn"},
    "screened": {"shortlisted", "rejected", "withdrawn"},
    "shortlisted": {"awaiting_candidate_response", "rejected", "withdrawn"},
    "awaiting_candidate_response": {"interview_scheduled", "shortlisted", "withdrawn"},
    "interview_scheduled": {"interviewed", "withdrawn"},
    "interviewed": {"offered", "rejected", "withdrawn"},
    "offered": {"hired", "rejected", "withdrawn"},
    "hired": set(),
    "rejected": set(),
    "withdrawn": set(),
}

DECISIONS = {"shortlist": "shortlisted", "reject": "rejected"}


class DecisionError(RuntimeError):
    """The decision could not be completed. screening_saved says whether part of it went through."""

    def __init__(self, message: str, *, screening_saved: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.screening_saved = screening_saved


@dataclass(frozen=True)
class DecisionPlan:
    decision: str
    target_status: str
    screening: dict[str, Any]
    status_steps: list[tuple[str, str | None]]
    is_override: bool


def friendly_message(exc: ApiError) -> str:
    """Team 1's client words some errors for the policy chat; give HR clearer text for this page."""
    code = exc.status_code
    if code == 409:
        return "That status change is not allowed from the application's current status."
    if code == 403:
        return "This account is not allowed to record screening decisions."
    if code == 401:
        return "Your session has expired. Please sign in again."
    if code in {400, 422, 404}:
        return exc.message  # the backend's own explanation, for example "Application not found"
    return "The server could not complete the request. Please try again."


def to_screening_payload(result: dict[str, Any], *, override_decision: str | None = None,
                         override_reason: str | None = None) -> dict[str, Any]:
    """MatchResult (as a dict) -> body of POST /applications/{id}/screening."""
    score = max(0.0, min(1.0, round(float(result["score"]) / 100, 4)))
    return {
        "score": score,
        "breakdown": {
            "sub_scores": result.get("sub_scores", {}),
            "matched_skills": result.get("matched_skills", []),
            "missing_skills": result.get("missing_skills", []),
            "job_id": result.get("job_id"),
        },
        "explanation": " ".join(result.get("reasons", [])) or None,
        "recommendation": result.get("recommendation"),
        "override_decision": override_decision,
        "override_reason": override_reason,
    }


def disagrees_with_ai(recommendation: str | None, decision: str) -> bool:
    """HR shortlists a 'weak' match or rejects a 'strong' one. 'possible' is a judgement call."""
    return (decision == "shortlist" and recommendation == "weak") or (decision == "reject" and recommendation == "strong")


def status_path(current: str, target: str) -> list[str] | None:
    """Shortest list of statuses to move through, ending at target. [] if already there, None if impossible."""
    if current == target:
        return []
    queue = deque([(current, [])])
    seen = {current}
    while queue:
        status, path = queue.popleft()
        for nxt in sorted(ALLOWED_TRANSITIONS.get(status, set())):
            if nxt in seen or nxt == "withdrawn":
                continue
            if nxt == target:
                return path + [nxt]
            seen.add(nxt)
            queue.append((nxt, path + [nxt]))
    return None


def plan_decision(result: dict[str, Any], decision: str, note: str | None, current_status: str) -> DecisionPlan:
    if decision not in DECISIONS:
        raise ValueError("Decision must be 'shortlist' or 'reject'.")
    note = (note or "").strip() or None
    override = disagrees_with_ai(result.get("recommendation"), decision)
    if override and not note:
        raise ValueError("A reason is required when you disagree with the AI recommendation.")
    target = DECISIONS[decision]
    path = status_path(current_status, target)
    if path is None:
        raise ValueError(f"An application that is '{current_status}' cannot be moved to '{target}'.")
    steps = [(status, note if status == target else "Screening recorded") for status in path]
    screening = to_screening_payload(
        result,
        override_decision=decision if override else None,
        override_reason=note if override else None,
    )
    return DecisionPlan(decision, target, screening, steps, override)


def execute_decision(client: Any, token: str, application_id: str, result: dict[str, Any],
                     decision: str, note: str | None) -> dict[str, Any]:
    """Look up the application, check the move is allowed, then save the screening and change the status.

    Nothing is sent if the move is not allowed. If the screening is saved but a status change
    then fails, DecisionError(screening_saved=True) says so.
    """
    try:
        application = client.get_application(token, application_id)
    except ApiError as exc:
        raise DecisionError(friendly_message(exc)) from exc
    current = application.get("status", "")
    try:
        plan = plan_decision(result, decision, note, current)
    except ValueError as exc:
        raise DecisionError(str(exc)) from exc

    try:
        saved = client.record_screening(token, application_id, plan.screening)
    except ApiError as exc:
        raise DecisionError(friendly_message(exc)) from exc
    final_status = current
    for status, step_note in plan.status_steps:
        try:
            updated = client.change_status(token, application_id, status, step_note)
        except ApiError as exc:
            raise DecisionError(
                f"The screening was saved, but the status could not be changed: {friendly_message(exc)}",
                screening_saved=True,
            ) from exc
        final_status = updated.get("status", status)
    return {"plan": plan, "screening_id": saved.get("id"), "previous_status": current, "final_status": final_status}
