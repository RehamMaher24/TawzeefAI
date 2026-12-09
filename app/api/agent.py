"""Thin FastAPI endpoints exposing the Team 3 recruitment agent."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.agent.agent_loop import run_agent
from app.agents.memory.memory_store import default_memory
from app.core.database import get_db
from app.core.security import CurrentUser, require_roles
from app.models import Application, JobRole, ResumeFile, UserRole
from app.services.files import resolve_private_path

router = APIRouter(prefix="/agent", tags=["Agent Orchestration"])
HR = Depends(require_roles(UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value))


class AgentRunRequest(BaseModel):
    task_type: str = Field(
        default="auto",
        description="One of: auto, candidate_screening, interview_scheduling, policy_qa, candidate_status",
    )
    message: str = Field(default="", max_length=4000)
    job_id: str | None = None
    application_id: str | None = None
    resume_path: str | None = None
    action: str | None = None
    selected_slot_id: str | None = None
    offer_id: str | None = None
    user_confirmed: bool = False
    target_candidate_id: str | None = None


class ScreenApplicationRequest(BaseModel):
    manual_baseline_seconds: float | None = Field(default=300.0, ge=0)


def _agent_result(output: dict[str, Any]) -> dict[str, Any]:
    if output["status"] != "success":
        raise HTTPException(status_code=500, detail=output.get("error") or output["status"])
    result = output["result"]
    if len(output.get("plan", [])) > 1:
        # A compound request: the last step's fields stay on top, plus every step's result.
        result = {**result, "plan": output["plan"], "steps": output["observations"]}
    return result


@router.post("/run")
def run_agent_endpoint(
    payload: AgentRunRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    context = payload.model_dump(exclude={"task_type", "message"})
    try:
        output = run_agent(
            payload.message,
            user.id,
            user_role=user.role,
            task_type=payload.task_type,
            actor_id=user.id,
            db=db,
            **context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return _agent_result(output)


@router.post("/screen/{application_id}", dependencies=[HR])
def screen_application_with_agent(
    application_id: str,
    user: CurrentUser,
    body: ScreenApplicationRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found.")

    job = db.get(JobRole, application.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job role not found.")

    latest_resume = db.scalar(
        select(ResumeFile)
        .where(ResumeFile.application_id == application.id)
        .order_by(ResumeFile.created_at.desc())
    )
    if latest_resume is None:
        raise HTTPException(status_code=400, detail="No résumé uploaded for this application yet.")

    safe_path = str(resolve_private_path(latest_resume.storage_path))
    manual_baseline = body.manual_baseline_seconds if body else 300.0

    result = _agent_result(
        run_agent(
            "",
            user.id,
            user_role=user.role,
            task_type="candidate_screening",
            candidate_id=application.candidate_id,
            actor_id=user.id,
            application_id=application.id,
            job_id=job.id,
            resume_path=safe_path,
            manual_baseline_seconds=manual_baseline,
            db=db,
        )
    )

    if result.get("status") != "FAILED":
        latest_resume.parse_status = "ready"
        db.commit()

    return result


@router.get("/memory/me")
def my_agent_memory(user: CurrentUser, db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.agents.workflows.status_workflow import sync_candidate_memory_from_db

    record = sync_candidate_memory_from_db(user.id, db, memory=default_memory)
    return {
        "candidate_id": record["candidate_id"],
        "status": record["status"],
        "job_title": record["job_title"],
        "booked_slot": record["booked_slot"],
        "messages": record["messages"],
        "updated_at": record["updated_at"],
    }
