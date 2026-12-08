from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, require_roles
from app.models import Application, ApplicationStatusHistory, ScreeningDecision, User, UserRole
from app.repositories.applications import get, list_all, list_for_candidate
from app.repositories.jobs import get_job
from app.schemas.common import (
    ApplicationHistoryResponse,
    ApplicationResponse,
    HRApplicationResponse,
    ScreeningResponse,
)
from app.services.applications import change_status, create_application, record_screening
from app.services.screening import ScreeningInputError, run_application_screening
from app.tools.resume_parser import ResumeParseError

router = APIRouter(prefix="/applications", tags=["Applications"])
HR = Depends(require_roles(UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value))


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str


class ApplicationOnBehalfCreate(ApplicationCreate):
    candidate_id: str


class StatusChange(BaseModel):
    status: str
    note: str | None = Field(default=None, max_length=2000)


class ScreeningCreate(BaseModel):
    score: float | None = Field(default=None, ge=0, le=1)
    breakdown: dict = {}
    explanation: str | None = None
    recommendation: str | None = None
    override_decision: str | None = None
    override_reason: str | None = None
    duration_seconds: float | None = Field(default=None, ge=0)
    manual_baseline_seconds: float | None = Field(default=None, ge=0)


def candidate_view(app: Application) -> dict:
    return {"id": app.id, "job_id": app.job_id, "job_title": app.job.title if app.job else None, "status": app.status, "created_at": app.created_at, "updated_at": app.updated_at}


def hr_view(app: Application) -> dict:
    data = candidate_view(app)
    data["candidate_id"] = app.candidate_id
    data["candidate_email"] = app.candidate.email if app.candidate else None
    data["candidate_name"] = app.candidate.full_name if app.candidate else None
    return data


@router.post("", response_model=ApplicationResponse, status_code=status.HTTP_201_CREATED)
def apply(payload: ApplicationCreate, user: CurrentUser, db: Session = Depends(get_db)):
    if user.role != UserRole.CANDIDATE.value:
        raise HTTPException(status_code=403, detail="Not authorized")
    job = get_job(db, payload.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    try:
        app = create_application(db, candidate_id=user.id, job=job)
        db.commit()
        return candidate_view(app)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/on-behalf", response_model=HRApplicationResponse, status_code=status.HTTP_201_CREATED, dependencies=[HR])
def apply_on_behalf(
    payload: ApplicationOnBehalfCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    target = db.scalar(
        select(User).where(
            User.id == payload.candidate_id,
            User.role == UserRole.CANDIDATE.value,
            User.is_active.is_(True),
        ).with_for_update()
    )
    if not target:
        raise HTTPException(status_code=404, detail="Candidate not found")
    job = get_job(db, payload.job_id)
    if not job or not job.is_open:
        raise HTTPException(status_code=404, detail="Job not found")
    try:
        application = create_application(
            db,
            candidate_id=target.id,
            job=job,
            actor_id=user.id,
        )
        db.commit()
        return hr_view(application)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.get("", response_model=list[ApplicationResponse | HRApplicationResponse])
def applications(user: CurrentUser, job_id: str | None = Query(None), db: Session = Depends(get_db)):
    if user.role in {UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value}:
        return [hr_view(app) for app in list_all(db, job_id=job_id)]
    if user.role != UserRole.CANDIDATE.value:
        raise HTTPException(status_code=403, detail="Not authorized")
    return [candidate_view(app) for app in list_for_candidate(db, user.id)]


@router.get("/{application_id}", response_model=ApplicationResponse | HRApplicationResponse)
def application(application_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    app = get(db, application_id)
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    if user.role == UserRole.CANDIDATE.value:
        if app.candidate_id != user.id:
            raise HTTPException(status_code=404, detail="Application not found")
        return candidate_view(app)
    if user.role not in {UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value}:
        raise HTTPException(status_code=403, detail="Not authorized")
    return hr_view(app)


@router.get("/{application_id}/history", response_model=list[ApplicationHistoryResponse], dependencies=[HR])
def application_history(application_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    if db.get(Application, application_id) is None:
        raise HTTPException(404, "Application not found")
    rows = db.scalars(select(ApplicationStatusHistory).where(ApplicationStatusHistory.application_id == application_id).order_by(ApplicationStatusHistory.created_at)).all()
    return [{"status": row.status, "note": row.note, "changed_by": row.changed_by, "created_at": row.created_at} for row in rows]


@router.post("/{application_id}/status", response_model=HRApplicationResponse, dependencies=[HR])
def status_change(application_id: str, payload: StatusChange, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        app = change_status(db, actor_id=user.id, application_id=application_id, new_status=payload.status, note=payload.note)
        db.commit()
        return hr_view(app)
    except LookupError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Application not found") from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/{application_id}/screening", response_model=ScreeningResponse, dependencies=[HR])
def screening(application_id: str, payload: ScreeningCreate, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        result = record_screening(db, actor_id=user.id, application_id=application_id, **payload.model_dump())
        db.commit()
        return {"id": result.id, "application_id": result.application_id, "score": result.score, "breakdown": result.breakdown, "explanation": result.explanation, "recommendation": result.recommendation, "override_decision": result.override_decision, "override_reason": result.override_reason, "duration_seconds": result.duration_seconds, "manual_baseline_seconds": result.manual_baseline_seconds, "created_at": result.created_at}
    except LookupError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Application not found") from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post(
    "/{application_id}/screening/run",
    response_model=ScreeningResponse,
    dependencies=[HR],
)
def run_screening(application_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        result = run_application_screening(
            db,
            actor_id=user.id,
            application_id=application_id,
        )
        db.commit()
    except LookupError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Application not found") from None
    except ScreeningInputError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except ResumeParseError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {
        "id": result.id,
        "application_id": result.application_id,
        "score": result.score,
        "breakdown": result.breakdown,
        "explanation": result.explanation,
        "recommendation": result.recommendation,
        "override_decision": result.override_decision,
        "override_reason": result.override_reason,
        "duration_seconds": result.duration_seconds,
        "manual_baseline_seconds": result.manual_baseline_seconds,
        "created_at": result.created_at,
    }


@router.get("/{application_id}/screening", response_model=ScreeningResponse | None, dependencies=[HR])
def latest_screening(application_id: str, db: Session = Depends(get_db)):
    if db.get(Application, application_id) is None:
        raise HTTPException(status_code=404, detail="Application not found")
    result = db.scalar(
        select(ScreeningDecision)
        .where(ScreeningDecision.application_id == application_id)
        .order_by(ScreeningDecision.created_at.desc())
        .limit(1)
    )
    if result is None:
        return None
    return {
        "id": result.id,
        "application_id": result.application_id,
        "score": result.score,
        "breakdown": result.breakdown,
        "explanation": result.explanation,
        "recommendation": result.recommendation,
        "override_decision": result.override_decision,
        "override_reason": result.override_reason,
        "duration_seconds": result.duration_seconds,
        "manual_baseline_seconds": result.manual_baseline_seconds,
        "created_at": result.created_at,
    }
