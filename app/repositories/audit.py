from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent


def add(db: Session, event: AuditEvent) -> AuditEvent:
    db.add(event)
    db.flush()
    return event


def list_events(db: Session, *, limit: int = 100, offset: int = 0) -> list[AuditEvent]:
    query = select(AuditEvent).order_by(AuditEvent.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(query).all())
