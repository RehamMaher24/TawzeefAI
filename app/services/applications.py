from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    JobRole,
    ScreeningDecision,
)
from app.repositories.applications import add, add_history, add_screening, get
from app.services.audit import record_event

# These transitions intentionally require an HR caller. No score or background
# task can advance an application without a human-approved API request.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    ApplicationStatus.APPLIED.value: {ApplicationStatus.SCREENED.value, ApplicationStatus.WITHDRAWN.value},
    ApplicationStatus.SCREENED.value: {ApplicationStatus.SHORTLISTED.value, ApplicationStatus.REJECTED.value, ApplicationStatus.WITHDRAWN.value},
    ApplicationStatus.SHORTLISTED.value: {ApplicationStatus.AWAITING_CANDIDATE_RESPONSE.value, ApplicationStatus.REJECTED.value, ApplicationStatus.WITHDRAWN.value},
    ApplicationStatus.AWAITING_CANDIDATE_RESPONSE.value: {ApplicationStatus.INTERVIEW_SCHEDULED.value, ApplicationStatus.SHORTLISTED.value, ApplicationStatus.WITHDRAWN.value},
    ApplicationStatus.INTERVIEW_SCHEDULED.value: {ApplicationStatus.INTERVIEWED.value, ApplicationStatus.WITHDRAWN.value},
    ApplicationStatus.INTERVIEWED.value: {ApplicationStatus.OFFERED.value, ApplicationStatus.REJECTED.value, ApplicationStatus.WITHDRAWN.value},
    ApplicationStatus.OFFERED.value: {ApplicationStatus.HIRED.value, ApplicationStatus.REJECTED.value, ApplicationStatus.WITHDRAWN.value},
    ApplicationStatus.HIRED.value: set(),
    ApplicationStatus.REJECTED.value: set(),
    ApplicationStatus.WITHDRAWN.value: set(),
}


def create_application(
    db: Session,
    *,
    candidate_id: str,
    job: JobRole,
    resume_path: str | None = None,
    actor_id: str | None = None,
) -> Application:
    if not job.is_open:
        raise ValueError("Job is not open")
    existing = db.scalar(
        select(Application).where(
            Application.candidate_id == candidate_id,
            Application.job_id == job.id,
        )
    )
    if existing:
        raise ValueError("Application already exists")
    actor_id = actor_id or candidate_id
    application = add(db, Application(candidate_id=candidate_id, job_id=job.id, resume_path=resume_path))
    add_history(
        db,
        ApplicationStatusHistory(
            application_id=application.id,
            status=application.status,
            changed_by=actor_id,
        ),
    )
    record_event(db, actor_id, "application.created", "application", application.id, {"job_id": job.id})
    return application


def change_status(db: Session, *, actor_id: str, application_id: str, new_status: str, note: str | None = None) -> Application:
    application = get(db, application_id, lock=True)
    if not application:
        raise LookupError("Application not found")
    if new_status not in {item.value for item in ApplicationStatus}:
        raise ValueError("Invalid application status")
    if new_status != application.status and new_status not in ALLOWED_TRANSITIONS.get(application.status, set()):
        raise ValueError("Status transition is not allowed")
    application.status = new_status
    add_history(db, ApplicationStatusHistory(application_id=application.id, status=new_status, changed_by=actor_id, note=note))
    record_event(db, actor_id, "application.status_changed", "application", application.id, {"status": new_status})
    return application


def record_screening(
    db: Session,
    *,
    actor_id: str,
    application_id: str,
    score: float | None,
    breakdown: dict[str, Any],
    explanation: str | None,
    recommendation: str | None,
    override_decision: str | None = None,
    override_reason: str | None = None,
    duration_seconds: float | None = None,
    manual_baseline_seconds: float | None = None,
) -> ScreeningDecision:
    application = get(db, application_id, lock=True)
    if not application:
        raise LookupError("Application not found")
    if override_decision and not override_reason:
        raise ValueError("Override reason is required")
    if score is not None and not 0 <= score <= 1:
        raise ValueError("Score must be between 0 and 1")
    decision = add_screening(db, ScreeningDecision(
        application_id=application.id,
        candidate_id=application.candidate_id,
        job_id=application.job_id,
        score=Decimal(str(score)) if score is not None else None,
        breakdown=breakdown,
        explanation=explanation,
        recommendation=recommendation,
        override_decision=override_decision,
        override_reason=override_reason,
        duration_seconds=duration_seconds,
        manual_baseline_seconds=manual_baseline_seconds,
        created_by=actor_id,
    ))
    # Screening itself does not advance status. This is a recommendation only;
    # a separate HR status request supplies the human approval.
    record_event(db, actor_id, "screening.recorded", "screening_decision", decision.id, {
        "application_id": application.id,
        "job_id": application.job_id,
        "candidate_id": application.candidate_id,
        "score": score,
        "breakdown": breakdown,
        "explanation": explanation,
        "recommendation": recommendation,
        "override_decision": override_decision,
        "override_reason": override_reason,
    })
    return decision
