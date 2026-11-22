from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import JobRole
from app.repositories.jobs import add, get_job
from app.services.audit import record_event


def create_job(db: Session, *, actor_id: str, title: str, description: str, required_skills: list[str], experience_years: int, qualifications: str | None, department: str | None) -> JobRole:
    job = add(db, JobRole(title=title.strip(), description=description.strip(), required_skills=required_skills, experience_years=experience_years, qualifications=qualifications, department=department))
    record_event(db, actor_id, "job.created", "job_role", job.id, {"title": job.title, "department": department})
    return job


def update_job(db: Session, *, actor_id: str, job_id: str, values: dict) -> JobRole:
    job = get_job(db, job_id)
    if not job:
        raise LookupError("Job not found")
    for key, value in values.items():
        if value is not None and key in {"title", "description", "required_skills", "experience_years", "qualifications", "department", "is_open"}:
            setattr(job, key, value.strip() if isinstance(value, str) and key in {"title", "description", "qualifications", "department"} else value)
    record_event(db, actor_id, "job.updated", "job_role", job.id, {"fields": sorted(values)})
    return job


def close_job(db: Session, *, actor_id: str, job_id: str) -> JobRole:
    job = get_job(db, job_id)
    if not job:
        raise LookupError("Job not found")
    job.is_open = False
    record_event(db, actor_id, "job.closed", "job_role", job.id, {})
    return job
