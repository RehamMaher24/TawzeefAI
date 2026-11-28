from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, require_roles
from app.models import UserRole
from app.repositories.audit import list_events
from app.schemas.common import AuditEventResponse

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get("", response_model=list[AuditEventResponse], dependencies=[Depends(require_roles(UserRole.HR_MANAGER.value))])
def audit_log(user: CurrentUser, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    return [{"id": event.id, "actor_id": event.actor_id, "event_type": event.event_type, "entity_type": event.entity_type, "entity_id": event.entity_id, "details": event.details, "created_at": event.created_at} for event in list_events(db, limit=limit, offset=offset)]
