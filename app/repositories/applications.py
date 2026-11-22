from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Application, ApplicationStatusHistory, ScreeningDecision


def get(db: Session, application_id: str, *, lock: bool = False) -> Application | None:
    query = select(Application).where(Application.id == application_id).options(joinedload(Application.job))
    if lock:
        query = query.with_for_update(of=Application)
    return db.scalar(query)


def list_for_candidate(db: Session, candidate_id: str) -> list[Application]:
    return list(db.scalars(select(Application).where(Application.candidate_id == candidate_id).order_by(Application.created_at.desc())).all())


def list_all(db: Session, *, job_id: str | None = None) -> list[Application]:
    query = select(Application).options(joinedload(Application.job), joinedload(Application.candidate)).order_by(Application.updated_at.desc())
    if job_id:
        query = query.where(Application.job_id == job_id)
    return list(db.scalars(query).unique().all())


def add(db: Session, application: Application) -> Application:
    db.add(application)
    db.flush()
    return application


def add_history(db: Session, history: ApplicationStatusHistory) -> ApplicationStatusHistory:
    db.add(history)
    db.flush()
    return history


def add_screening(db: Session, decision: ScreeningDecision) -> ScreeningDecision:
    db.add(decision)
    db.flush()
    return decision
