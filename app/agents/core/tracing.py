"""Tracing and audit logging for agent workflows (every decision is recorded)."""

from datetime import UTC, datetime
from typing import Any

from app.agents.data.mock_data import MOCK_AUDIT_LOG


def call_audit_log(
    event_type: str,
    details: dict[str, Any],
    *,
    actor_id: str | None = None,
    entity_type: str = "agent",
    entity_id: str = "workflow",
    db: Any = None,
) -> dict[str, Any]:
    if db is not None:
        try:
            from app.services.audit import record_event

            record_event(db, actor_id, event_type, entity_type, entity_id, details)
            db.commit()
            return {"logged": True, "backend": "database", "event_type": event_type}
        except Exception:
            db.rollback()

    entry = {
        "timestamp": datetime.now(UTC).isoformat(),
        "actor_id": actor_id,
        "event_type": event_type,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "details": details,
    }
    MOCK_AUDIT_LOG.append(entry)
    return {"logged": True, "backend": "mock", "event_type": event_type}
