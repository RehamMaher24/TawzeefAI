from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, require_roles
from app.models import JobRole, UserRole
from app.repositories.jobs import get_job, list_jobs
from app.schemas.common import JobResponse
from app.services.jobs import close_job, create_job, update_job

router = APIRouter(prefix="/jobs", tags=["Jobs"])
HR = Depends(require_roles(UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value))


class JobCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    required_skills: list[str] = []
    experience_years: int = Field(default=0, ge=0)
    qualifications: str | None = None
    department: str | None = None


class JobUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    description: str | None = None
    required_skills: list[str] | None = None
    experience_years: int | None = Field(default=None, ge=0)
    qualifications: str | None = None
    department: str | None = None
    is_open: bool | None = None


def serialize(job: JobRole) -> dict:
    return {"id": job.id, "title": job.title, "description": job.description, "required_skills": job.required_skills, "experience_years": job.experience_years, "qualifications": job.qualifications, "department": job.department, "is_open": job.is_open, "created_at": job.created_at}


@router.get("", response_model=list[JobResponse])
def jobs(user: CurrentUser, open_only: bool = Query(False), db: Session = Depends(get_db)):
    return [serialize(job) for job in list_jobs(db, open_only=open_only)]


@router.get("/{job_id}", response_model=JobResponse)
def job(job_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    result = get_job(db, job_id)
    if not result:
        raise HTTPException(status_code=404, detail="Job not found") from None
    return serialize(result)


@router.post("", response_model=JobResponse, status_code=status.HTTP_201_CREATED, dependencies=[HR])
def create(payload: JobCreate, user: CurrentUser, db: Session = Depends(get_db)):
    result = create_job(db, actor_id=user.id, **payload.model_dump())
    db.commit()
    return serialize(result)


@router.patch("/{job_id}", response_model=JobResponse, dependencies=[HR])
def update(job_id: str, payload: JobUpdate, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        result = update_job(db, actor_id=user.id, job_id=job_id, values=payload.model_dump(exclude_unset=True))
        db.commit()
        return serialize(result)
    except LookupError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Job not found") from None


@router.post("/{job_id}/close", response_model=JobResponse, dependencies=[HR])
def close(job_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        result = close_job(db, actor_id=user.id, job_id=job_id)
        db.commit()
        return serialize(result)
    except LookupError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Job not found") from None
