"""Agent workflow endpoints that join resume screening and Team 1 services."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.agents.recruitment import run_recruitment_workflow
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_roles
from app.models import Application, JobRole, ResumeFile, User
from app.services.applications import record_screening
from app.services.audit import record_event
from app.services.files import resolve_private_path
from app.tools.vocab import degree_level

router = APIRouter(prefix="/workflows", tags=["Recruitment Workflows"])
HRUser = Annotated[User, Depends(require_roles("hr_recruiter", "hr_manager"))]
Database = Annotated[Session, Depends(get_db)]


class ScreeningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resume_id: str | None = None
    question: str | None = Field(default=None, max_length=4000)
    next_step: str | None = Field(default=None, pattern="^(schedule)?$")
    history: list[dict[str, str]] = Field(default_factory=list, max_length=50)


@router.post("/applications/{application_id}/screen")
def screen_application(application_id: str, payload: ScreeningRequest, user: HRUser, db: Database):
    settings = get_settings()
    if not settings.agent_workflows_enabled:
        raise HTTPException(503, "Agent workflows are disabled.")
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(404, "Application not found.")
    resume_query = db.query(ResumeFile).filter(ResumeFile.application_id == application_id)
    if payload.resume_id:
        resume_query = resume_query.filter(ResumeFile.id == payload.resume_id)
    resume = resume_query.order_by(ResumeFile.created_at.desc()).first()
    job = db.get(JobRole, application.job_id)
    if resume is None or job is None:
        raise HTTPException(409, "An uploaded resume and job description are required.")
    resume_path = resolve_private_path(resume.storage_path)
    try:
        qualifications = degree_level(job.qualifications or "")
        education_name = {1: "diploma", 2: "bachelor", 3: "master", 4: "phd"}.get(qualifications)
        state = run_recruitment_workflow({
            "application_id": application_id,
            "resume_path": str(resume_path),
            "job": {"job_id": job.id, "title": job.title, "description": job.description,
                    "required_skills": job.required_skills, "nice_to_have_skills": [],
                    "min_years_experience": job.experience_years,
                    "min_education_level": education_name},
            "question": payload.question or "",
            "next_step": payload.next_step or "",
            "history": payload.history,
            "db": db,
        })
    except Exception as exc:
        logging.getLogger("tawzeefai.workflows").error("screening_workflow_failed type=%s", type(exc).__name__)
        db.rollback()
        raise HTTPException(503, "Screening is temporarily unavailable. Please try again.") from None
    match = state.get("match")
    if state.get("error") or not match:
        db.rollback()
        raise HTTPException(422, state.get("error", "The resume could not be scored."))
    resume.parse_status = "ready"
    screening = record_screening(db, actor_id=user.id, application_id=application_id,
                                 score=match["score"] / 100,
                                 breakdown=match["sub_scores"],
                                 explanation=" ".join(match["reasons"]),
                                 recommendation=match["recommendation"])
    record_event(db, user.id, "agent.screening_completed", "application", application_id,
                 {"screening_id": screening.id, "workflow": "resume_match_v1"})
    db.commit()
    return {"application_id": application_id, "profile": state["profile"], "match": match,
            "screening_id": screening.id, "policy_result": state.get("policy_result"),
            "schedule_options": state.get("schedule_options", []),
            "history": payload.history + [{"role": "assistant", "content": " ".join(match["reasons"])}]}
