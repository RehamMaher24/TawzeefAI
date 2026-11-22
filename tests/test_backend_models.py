
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import AuditEvent, UserRole
from app.services.auth import register_candidate


def make_db():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return engine


def test_candidate_registration_cannot_choose_privileged_role():
    engine = make_db()
    with Session(engine) as db:
        user = register_candidate(db, email="candidate@example.com", password="long-enough-password")
        assert user.role == UserRole.CANDIDATE.value
        assert user.password_hash != "long-enough-password"


def test_audit_events_are_immutable_in_orm():
    engine = make_db()
    with Session(engine) as db:
        event = AuditEvent(actor_id=None, event_type="x", entity_type="x", entity_id="id", details={})
        db.add(event)
        db.commit()
        event.event_type = "changed"
        with pytest.raises(ValueError):
            db.commit()
        db.rollback()
        db.delete(event)
        with pytest.raises(ValueError):
            db.commit()
