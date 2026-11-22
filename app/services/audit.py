from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditEvent
from app.repositories.audit import add


def record_event(
    db: Session,
    actor_id: str | None,
    event_type: str,
    entity_type: str,
    entity_id: str,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append an event without committing; caller commits with its business change."""
    safe_details = details or {}
    # Callers must pass structured, non-sensitive metadata. Explicitly reject common leaks.
    forbidden = {"password", "password_hash", "token", "secret", "raw_document", "resume_bytes", "api_key"}
    if forbidden.intersection(safe_details):
        raise ValueError("Sensitive credential or raw document data cannot be audited")
    return add(db, AuditEvent(
        actor_id=actor_id,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        details=safe_details,
    ))
