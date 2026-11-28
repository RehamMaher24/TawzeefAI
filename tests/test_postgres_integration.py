"""Integration coverage for PostgreSQL-only booking and audit guarantees.

Every test owns a fresh schema.  The application database URL is never used for
connections; only TEST_POSTGRES_URL is used, and Alembic is pointed at a
schema-qualified search_path for the duration of each test.
"""

from __future__ import annotations

import importlib
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, func, select, text, update
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    AuditEvent,
    BookingStatus,
    InterviewBooking,
    InterviewOffer,
    InterviewSlot,
    JobRole,
    OfferStatus,
    SlotStatus,
    User,
    UserRole,
)

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="TEST_POSTGRES_URL is required"),
]

ROOT = Path(__file__).resolve().parents[1]


def _schema_url(base: URL, schema: str) -> URL:
    """Add a per-test search_path without changing the supplied credentials."""
    query = dict(base.query)
    search_path = f"-csearch_path={schema},public"
    if query.get("options"):
        search_path = f"{query['options']} {search_path}"
    query["options"] = search_path
    return base.set(query=query)


def _upgrade_to_head(schema_url_text: str, schema: str) -> None:
    """Run the installed Alembic package, not this project's script directory."""
    original_path = sys.path[:]
    local_package = sys.modules.pop("alembic", None)
    root_text = str(ROOT)
    sys.path = [
        entry
        for entry in sys.path
        if entry and str(Path(entry or ".").resolve()) != root_text
    ]
    try:
        command = importlib.import_module("alembic.command")
        Config = importlib.import_module("alembic.config").Config

        alembic_config = Config(str(ROOT / "alembic.ini"))
        # ConfigParser treats percent as interpolation syntax.  Alembic's
        # env.py reads Settings as well, so this is defensive for URLs with
        # percent-escaped credentials.
        alembic_config.set_main_option(
            "sqlalchemy.url", schema_url_text.replace("%", "%%")
        )
        migration_engine = create_engine(make_url(schema_url_text), pool_pre_ping=True)
        try:
            with migration_engine.begin() as connection:
                escaped_schema = schema.replace('"', '""')
                connection.execute(text(f'SET search_path TO "{escaped_schema}", public'))
                alembic_config.attributes["connection"] = connection
                command.upgrade(alembic_config, "head")
        finally:
            migration_engine.dispose()
    finally:
        for name in list(sys.modules):
            if name == "alembic" or name.startswith("alembic."):
                sys.modules.pop(name, None)
        if local_package is not None:
            sys.modules["alembic"] = local_package
        sys.path = original_path


@contextmanager
def _isolated_database():
    raw_url = os.environ["TEST_POSTGRES_URL"]
    base_url = make_url(raw_url)
    if base_url.get_backend_name() != "postgresql":
        pytest.fail("TEST_POSTGRES_URL must use a PostgreSQL URL")

    schema = f"tawzeefai_test_{uuid.uuid4().hex}"
    identifier = '"' + schema.replace('"', '""') + '"'
    admin_engine = create_engine(base_url, pool_pre_ping=True)
    schema_url = _schema_url(base_url, schema)
    schema_url_text = schema_url.render_as_string(hide_password=False)
    # Alembic's project env.py writes Settings.database_url through a basic
    # ConfigParser.  Keep this temporary URL equivalent but free of percent
    # escapes from the options query so ConfigParser accepts it.
    schema_url_text = schema_url_text.replace("%3D", "=").replace("%2C", ",")

    try:
        # The role used by TEST_POSTGRES_URL owns this disposable schema only for
        # the test run; no application tables are created in the default schema.
        with admin_engine.begin() as connection:
            connection.execute(text(f"CREATE SCHEMA {identifier}"))

        try:
            _upgrade_to_head(schema_url_text, schema)
        except Exception:
            with admin_engine.begin() as connection:
                connection.execute(text(f"DROP SCHEMA IF EXISTS {identifier} CASCADE"))
            raise

        engine = create_engine(schema_url, pool_pre_ping=True)
        escaped_schema = schema.replace('"', '""')

        @event.listens_for(engine, "connect")
        def set_test_search_path(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute(f'SET search_path TO "{escaped_schema}", public')
            finally:
                cursor.close()

        try:
            yield engine
        finally:
            engine.dispose()
    finally:
        # Drop is deliberately qualified and runs through the test role, rather
        # than truncating tables or touching any other schema/database objects.
        with admin_engine.begin() as connection:
            connection.execute(text(f"DROP SCHEMA IF EXISTS {identifier} CASCADE"))
        admin_engine.dispose()


@pytest.fixture
def db() -> Session:
    with _isolated_database() as engine:
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        with factory() as session:
            yield session
            session.rollback()


def _user(db: Session, email: str, role: str = UserRole.CANDIDATE.value) -> User:
    user = User(email=email, password_hash="integration-test-hash", role=role)
    db.add(user)
    db.flush()
    return user


def _application(db: Session, candidate: User, suffix: str, status: str) -> Application:
    job = JobRole(
        title=f"Integration role {suffix}",
        description="PostgreSQL integration test role",
        required_skills=["testing"],
        experience_years=0,
    )
    db.add(job)
    db.flush()
    application = Application(candidate_id=candidate.id, job_id=job.id, status=status)
    db.add(application)
    db.flush()
    return application


def _slot(
    db: Session,
    interviewer: User,
    starts_at: datetime,
    ends_at: datetime,
    suffix: str,
) -> InterviewSlot:
    slot = InterviewSlot(
        interviewer_id=interviewer.id,
        starts_at=starts_at,
        ends_at=ends_at,
        status=SlotStatus.BOOKED.value,
    )
    db.add(slot)
    db.flush()
    return slot


def _offer(
    db: Session,
    application: Application,
    slot: InterviewSlot,
    recruiter: User,
) -> InterviewOffer:
    offer = InterviewOffer(
        slot_id=slot.id,
        application_id=application.id,
        candidate_id=application.candidate_id,
        offered_by=recruiter.id,
        status=OfferStatus.CONFIRMED.value,
    )
    db.add(offer)
    db.flush()
    return offer


def _booking(
    db: Session,
    application: Application,
    slot: InterviewSlot,
    offer: InterviewOffer,
    candidate: User,
    interviewer: User,
    starts_at: datetime,
    ends_at: datetime,
) -> InterviewBooking:
    booking = InterviewBooking(
        slot_id=slot.id,
        offer_id=offer.id,
        application_id=application.id,
        candidate_id=candidate.id,
        interviewer_id=interviewer.id,
        starts_at=starts_at,
        ends_at=ends_at,
        status=BookingStatus.ACTIVE.value,
        confirmed_by=interviewer.id,
    )
    db.add(booking)
    db.flush()
    return booking


def _future_window(offset_hours: int = 24) -> tuple[datetime, datetime]:
    starts = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=offset_hours)
    return starts, starts + timedelta(hours=1)


def test_exclusion_rejects_overlapping_bookings_for_same_interviewer_different_slots(db: Session):
    recruiter = _user(db, "recruiter-interviewer@example.test", UserRole.HR_RECRUITER.value)
    candidate_one = _user(db, "interviewer-conflict-one@example.test")
    candidate_two = _user(db, "interviewer-conflict-two@example.test")
    first_start, first_end = _future_window()
    second_start = first_start + timedelta(minutes=30)
    second_end = second_start + timedelta(hours=1)
    app_one = _application(db, candidate_one, "same-interviewer-one", ApplicationStatus.INTERVIEW_SCHEDULED.value)
    app_two = _application(db, candidate_two, "same-interviewer-two", ApplicationStatus.INTERVIEW_SCHEDULED.value)
    slot_one = _slot(db, recruiter, first_start, first_end, "one")
    slot_two = _slot(db, recruiter, second_start, second_end, "two")
    offer_one = _offer(db, app_one, slot_one, recruiter)
    offer_two = _offer(db, app_two, slot_two, recruiter)
    _booking(db, app_one, slot_one, offer_one, candidate_one, recruiter, first_start, first_end)
    db.commit()

    conflicting = InterviewBooking(
        slot_id=slot_two.id,
        offer_id=offer_two.id,
        application_id=app_two.id,
        candidate_id=candidate_two.id,
        interviewer_id=recruiter.id,
        starts_at=second_start,
        ends_at=second_end,
        confirmed_by=recruiter.id,
    )
    db.add(conflicting)
    with pytest.raises(DBAPIError):
        db.flush()
    db.rollback()

    assert db.scalar(select(func.count()).select_from(InterviewBooking)) == 1


def test_exclusion_rejects_overlapping_bookings_for_same_candidate_different_interviewers(db: Session):
    recruiter = _user(db, "candidate-overlap-recruiter@example.test", UserRole.HR_RECRUITER.value)
    interviewer_one = _user(db, "candidate-overlap-interviewer-one@example.test", UserRole.EMPLOYEE.value)
    interviewer_two = _user(db, "candidate-overlap-interviewer-two@example.test", UserRole.EMPLOYEE.value)
    candidate = _user(db, "candidate-overlap@example.test")
    first_start, first_end = _future_window(26)
    second_start = first_start + timedelta(minutes=15)
    second_end = second_start + timedelta(hours=1)
    app_one = _application(db, candidate, "same-candidate-one", ApplicationStatus.INTERVIEW_SCHEDULED.value)
    app_two = _application(db, candidate, "same-candidate-two", ApplicationStatus.INTERVIEW_SCHEDULED.value)
    slot_one = _slot(db, interviewer_one, first_start, first_end, "one")
    slot_two = _slot(db, interviewer_two, second_start, second_end, "two")
    offer_one = _offer(db, app_one, slot_one, recruiter)
    offer_two = _offer(db, app_two, slot_two, recruiter)
    _booking(db, app_one, slot_one, offer_one, candidate, interviewer_one, first_start, first_end)
    db.commit()

    db.add(
        InterviewBooking(
            slot_id=slot_two.id,
            offer_id=offer_two.id,
            application_id=app_two.id,
            candidate_id=candidate.id,
            interviewer_id=interviewer_two.id,
            starts_at=second_start,
            ends_at=second_end,
            confirmed_by=recruiter.id,
        )
    )
    with pytest.raises(DBAPIError):
        db.flush()
    db.rollback()

    assert db.scalar(select(func.count()).select_from(InterviewBooking)) == 1


def test_partial_unique_index_rejects_two_active_bookings_for_one_slot_even_nonoverlapping(db: Session):
    recruiter = _user(db, "slot-unique-recruiter@example.test", UserRole.HR_RECRUITER.value)
    interviewer = _user(db, "slot-unique-interviewer@example.test", UserRole.EMPLOYEE.value)
    candidate_one = _user(db, "slot-unique-candidate-one@example.test")
    candidate_two = _user(db, "slot-unique-candidate-two@example.test")
    first_start, first_end = _future_window(28)
    second_start = first_start + timedelta(hours=2)
    second_end = second_start + timedelta(hours=1)
    app_one = _application(db, candidate_one, "same-slot-one", ApplicationStatus.INTERVIEW_SCHEDULED.value)
    app_two = _application(db, candidate_two, "same-slot-two", ApplicationStatus.INTERVIEW_SCHEDULED.value)
    slot = _slot(db, interviewer, first_start, first_end, "shared")
    offer_one = _offer(db, app_one, slot, recruiter)
    offer_two = _offer(db, app_two, slot, recruiter)
    _booking(db, app_one, slot, offer_one, candidate_one, interviewer, first_start, first_end)
    db.commit()

    db.add(
        InterviewBooking(
            slot_id=slot.id,
            offer_id=offer_two.id,
            application_id=app_two.id,
            candidate_id=candidate_two.id,
            interviewer_id=interviewer.id,
            starts_at=second_start,
            ends_at=second_end,
            confirmed_by=recruiter.id,
        )
    )
    with pytest.raises(DBAPIError):
        db.flush()
    db.rollback()

    assert db.scalar(select(func.count()).select_from(InterviewBooking)) == 1


def test_concurrent_confirmation_of_competing_candidate_offers_allows_one_booking(db: Session):
    from app.services.scheduling import confirm_offer, offer_slot

    recruiter = _user(db, "concurrent-recruiter@example.test", UserRole.HR_RECRUITER.value)
    interviewer = _user(db, "concurrent-interviewer@example.test", UserRole.EMPLOYEE.value)
    candidate_one = _user(db, "concurrent-candidate-one@example.test")
    candidate_two = _user(db, "concurrent-candidate-two@example.test")
    starts_at, ends_at = _future_window(30)
    app_one = _application(db, candidate_one, "concurrent-one", ApplicationStatus.SHORTLISTED.value)
    app_two = _application(db, candidate_two, "concurrent-two", ApplicationStatus.SHORTLISTED.value)
    slot = _slot(db, interviewer, starts_at, ends_at, "concurrent")
    slot.status = SlotStatus.AVAILABLE.value
    db.flush()
    first_offer = offer_slot(db, actor_id=recruiter.id, application_id=app_one.id, slot_id=slot.id)
    second_offer = offer_slot(db, actor_id=recruiter.id, application_id=app_two.id, slot_id=slot.id)
    db.commit()
    first_offer_id, second_offer_id = first_offer.id, second_offer.id
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)

    def confirm(offer_id: str) -> tuple[bool, str | None]:
        from threading import BrokenBarrierError

        try:
            barrier.wait(timeout=15)
        except BrokenBarrierError as exc:  # pragma: no cover - diagnostic guard
            return False, type(exc).__name__
        with factory() as worker_db:
            try:
                confirm_offer(
                    worker_db,
                    actor_id=recruiter.id,
                    offer_id=offer_id,
                    candidate_request=False,
                )
                worker_db.commit()
                return True, None
            except Exception as exc:  # one loser is expected after the row lock
                worker_db.rollback()
                return False, type(exc).__name__

    from threading import Barrier

    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(confirm, (first_offer_id, second_offer_id)))

    assert sum(succeeded for succeeded, _ in results) == 1, results
    assert db.scalar(
        select(func.count()).select_from(InterviewBooking).where(InterviewBooking.status == BookingStatus.ACTIVE.value)
    ) == 1
    assert db.scalar(
        select(func.count()).select_from(InterviewOffer).where(InterviewOffer.status == OfferStatus.CONFIRMED.value)
    ) == 1


def test_failed_rescheduling_preserves_old_active_booking_and_status_history(db: Session):
    recruiter = _user(db, "reschedule-recruiter@example.test", UserRole.HR_RECRUITER.value)
    interviewer = _user(db, "reschedule-interviewer@example.test", UserRole.EMPLOYEE.value)
    candidate = _user(db, "reschedule-candidate@example.test")
    blocker_candidate = _user(db, "reschedule-blocker@example.test")
    old_start, old_end = _future_window(32)
    target_start = old_start + timedelta(hours=3)
    target_end = target_start + timedelta(hours=1)
    old_app = _application(db, candidate, "reschedule-old", ApplicationStatus.INTERVIEW_SCHEDULED.value)
    old_slot = _slot(db, interviewer, old_start, old_end, "old")
    old_offer = _offer(db, old_app, old_slot, recruiter)
    db.add_all(
        [
            ApplicationStatusHistory(
                application_id=old_app.id,
                status=ApplicationStatus.SHORTLISTED.value,
                changed_by=recruiter.id,
            ),
            ApplicationStatusHistory(
                application_id=old_app.id,
                status=ApplicationStatus.INTERVIEW_SCHEDULED.value,
                changed_by=recruiter.id,
            ),
        ]
    )
    old_booking = _booking(
        db,
        old_app,
        old_slot,
        old_offer,
        candidate,
        interviewer,
        old_start,
        old_end,
    )
    db.commit()
    old_booking_id = old_booking.id
    history_count = db.scalar(
        select(func.count()).select_from(ApplicationStatusHistory).where(
            ApplicationStatusHistory.application_id == old_app.id
        )
    )
    old_start_persisted = old_booking.starts_at

    blocker_app = _application(
        db, blocker_candidate, "reschedule-blocker", ApplicationStatus.INTERVIEW_SCHEDULED.value
    )
    blocker_slot = _slot(db, interviewer, target_start, target_end, "blocker")
    blocker_offer = _offer(db, blocker_app, blocker_slot, recruiter)
    _booking(
        db,
        blocker_app,
        blocker_slot,
        blocker_offer,
        blocker_candidate,
        interviewer,
        target_start,
        target_end,
    )
    db.commit()

    with pytest.raises(DBAPIError):
        db.execute(
            update(InterviewBooking)
            .where(InterviewBooking.id == old_booking_id)
            .values(starts_at=target_start, ends_at=target_end)
        )
        db.commit()
    db.rollback()

    preserved = db.get(InterviewBooking, old_booking_id)
    assert preserved is not None
    assert preserved.status == BookingStatus.ACTIVE.value
    assert preserved.starts_at == old_start_persisted
    assert db.scalar(
        select(func.count()).select_from(ApplicationStatusHistory).where(
            ApplicationStatusHistory.application_id == old_app.id
        )
    ) == history_count


def test_audit_rows_are_immutable_even_via_sql_and_business_audit_is_atomic(db: Session):
    recruiter = _user(db, "audit-recruiter@example.test", UserRole.HR_RECRUITER.value)
    event = AuditEvent(
        actor_id=recruiter.id,
        event_type="integration.created",
        entity_type="integration",
        entity_id=str(uuid.uuid4()),
        details={"safe": True},
    )
    db.add(event)
    db.commit()
    event_id = event.id

    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE audit_events SET event_type = 'tampered' WHERE id = :id"), {"id": event_id})
        db.commit()
    db.rollback()
    assert db.scalar(select(AuditEvent.event_type).where(AuditEvent.id == event_id)) == "integration.created"

    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM audit_events WHERE id = :id"), {"id": event_id})
        db.commit()
    db.rollback()
    assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.id == event_id)) == 1

    from app.services.applications import create_application

    candidate = _user(db, "audit-atomic-candidate@example.test")
    job = JobRole(
        title="Audit atomic role",
        description="The business row and its audit event must commit together.",
        required_skills=[],
        experience_years=0,
    )
    db.add(job)
    db.flush()
    application = create_application(db, candidate_id=candidate.id, job=job)
    db.flush()  # Ensure the application, history, and audit rows are staged together.
    db.add(
        User(
            email=recruiter.email,
            password_hash="duplicate-user",
            role=UserRole.HR_RECRUITER.value,
        )
    )
    with pytest.raises(DBAPIError):
        db.commit()
    db.rollback()

    assert db.scalar(select(Application).where(Application.id == application.id)) is None
    assert db.scalar(
        select(func.count()).select_from(AuditEvent).where(
            AuditEvent.event_type == "application.created",
            AuditEvent.entity_id == application.id,
        )
    ) == 0


def _replacement_setup(db):
    from app.services.scheduling import confirm_offer, offer_slot

    recruiter = _user(db, "replacement-recruiter@example.com", UserRole.HR_RECRUITER.value)
    interviewer = _user(db, "replacement-interviewer@example.com", UserRole.EMPLOYEE.value)
    candidate = _user(db, "replacement-candidate@example.com")
    application = _application(db, candidate, "actual-replacement", ApplicationStatus.SHORTLISTED.value)
    start, end = _future_window(48)
    old_slot = _slot(db, interviewer, start, end, "old-replacement")
    new_slot = _slot(db, interviewer, start + timedelta(minutes=30), end + timedelta(minutes=30), "new-replacement")
    old_slot.status = new_slot.status = SlotStatus.AVAILABLE.value
    db.flush()
    old_offer = offer_slot(db, actor_id=recruiter.id, application_id=application.id, slot_id=old_slot.id)
    db.commit()
    old_booking = confirm_offer(db, actor_id=candidate.id, offer_id=old_offer.id)
    db.commit()
    new_offer = offer_slot(db, actor_id=recruiter.id, application_id=application.id, slot_id=new_slot.id)
    db.commit()
    return candidate, old_booking, new_offer


def test_service_replacement_can_overlap_its_old_interval_without_double_booking(db):
    from app.services.scheduling import confirm_offer

    candidate, old_booking, new_offer = _replacement_setup(db)
    new_booking = confirm_offer(db, actor_id=candidate.id, offer_id=new_offer.id)
    db.commit()
    assert old_booking.status == BookingStatus.CANCELLED.value
    assert new_booking.status == BookingStatus.ACTIVE.value
    assert db.scalar(select(func.count()).select_from(InterviewBooking).where(InterviewBooking.status == BookingStatus.ACTIVE.value)) == 1


def test_database_failure_after_old_interval_release_restores_old_appointment(db):
    from app.services.scheduling import confirm_offer

    candidate, old_booking, new_offer = _replacement_setup(db)
    old_id, new_offer_id = old_booking.id, new_offer.id
    db.execute(text(f"ALTER TABLE interview_bookings ADD CONSTRAINT ck_test_replacement_rejection CHECK (slot_id <> '{new_offer.slot_id}')"))
    db.commit()
    with pytest.raises(DBAPIError):
        confirm_offer(db, actor_id=candidate.id, offer_id=new_offer_id)
        db.commit()
    db.rollback()
    assert db.get(InterviewBooking, old_id).status == BookingStatus.ACTIVE.value
    assert db.get(InterviewOffer, new_offer_id).status == OfferStatus.OFFERED.value
    assert db.scalar(select(func.count()).select_from(InterviewBooking).where(InterviewBooking.status == BookingStatus.ACTIVE.value)) == 1
