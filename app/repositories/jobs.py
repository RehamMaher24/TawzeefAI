from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import JobRole


def list_jobs(db: Session, *, open_only: bool = False) -> list[JobRole]:
    query = select(JobRole).order_by(JobRole.created_at.desc())
    if open_only:
        query = query.where(JobRole.is_open.is_(True))
    return list(db.scalars(query).all())


def get_job(db: Session, job_id: str) -> JobRole | None:
    return db.get(JobRole, job_id)


def add(db: Session, job: JobRole) -> JobRole:
    db.add(job)
    db.flush()
    return job
