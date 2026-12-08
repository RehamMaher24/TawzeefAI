from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.core.config import get_settings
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
)
from app.services.scheduling import offer_slot


def _future_window(hours: int) -> tuple[datetime, datetime]:
    starts = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=hours)
    return starts, starts + timedelta(hours=1)


def _job(db, title: str = "API test job") -> JobRole:
    job = JobRole(
        title=title,
        description="A real persisted test role",
        required_skills=["testing"],
        experience_years=1,
        is_open=True,
    )
    db.add(job)
    db.flush()
    return job


def _scheduled_interview(db, users, *, suffix: str, hours: int = 12):
    starts, ends = _future_window(hours)
    job = _job(db, f"{suffix} job")
    application = Application(
        candidate_id=users["candidate"].id,
        job_id=job.id,
        status=ApplicationStatus.INTERVIEW_SCHEDULED.value,
    )
    slot = InterviewSlot(
        interviewer_id=users["employee"].id,
        starts_at=starts,
        ends_at=ends,
        status=SlotStatus.BOOKED.value,
    )
    offer = InterviewOffer(
        application_id=application.id,
        candidate_id=users["candidate"].id,
        offered_by=users["hr_recruiter"].id,
        status=OfferStatus.CONFIRMED.value,
    )
    db.add_all([application, slot])
    db.flush()
    offer.application_id = application.id
    offer.slot_id = slot.id
    db.add(offer)
    db.flush()
    booking = InterviewBooking(
        slot_id=slot.id,
        offer_id=offer.id,
        application_id=application.id,
        candidate_id=users["candidate"].id,
        interviewer_id=slot.interviewer_id,
        starts_at=starts,
        ends_at=ends,
        confirmed_by=users["candidate"].id,
        status=BookingStatus.ACTIVE.value,
    )
    db.add(booking)
    db.add(
        ApplicationStatusHistory(
            application_id=application.id,
            status=ApplicationStatus.INTERVIEW_SCHEDULED.value,
            changed_by=users["hr_recruiter"].id,
        )
    )
    db.commit()
    return application, slot, offer, booking


def _offered_application(db, users, *, suffix: str):
    starts, ends = _future_window(8)
    job = _job(db, f"{suffix} job")
    application = Application(
        candidate_id=users["candidate"].id,
        job_id=job.id,
        status=ApplicationStatus.SHORTLISTED.value,
    )
    slot = InterviewSlot(
        interviewer_id=users["employee"].id,
        starts_at=starts,
        ends_at=ends,
        status=SlotStatus.AVAILABLE.value,
    )
    db.add_all([application, slot])
    db.flush()
    offer = offer_slot(
        db,
        actor_id=users["hr_recruiter"].id,
        application_id=application.id,
        slot_id=slot.id,
    )
    db.commit()
    return application, slot, offer


def test_candidate_can_request_alternative_or_decline_only_own_offer(client, db, users, auth_headers):
    _application, _slot, offer = _offered_application(db, users, suffix="ownership")

    other = client.post(
        f"/api/v1/scheduling/offers/{offer.id}/request-alternative",
        headers=auth_headers["other_candidate"],
    )
    assert other.status_code == 404
    assert db.get(InterviewOffer, offer.id).status == OfferStatus.OFFERED.value

    response = client.post(
        f"/api/v1/scheduling/offers/{offer.id}/request-alternative",
        headers=auth_headers["candidate"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == OfferStatus.DECLINED.value
    assert db.get(InterviewOffer, offer.id).status == OfferStatus.DECLINED.value
    assert db.scalar(
        select(func.count()).select_from(AuditEvent).where(
            AuditEvent.event_type == "interview.alternative_requested",
            AuditEvent.entity_id == offer.id,
        )
    ) == 1

    _application2, _slot2, offer2 = _offered_application(db, users, suffix="decline")
    declined = client.post(
        f"/api/v1/scheduling/offers/{offer2.id}/decline",
        headers=auth_headers["candidate"],
    )
    assert declined.status_code == 200, declined.text
    assert declined.json()["status"] == OfferStatus.DECLINED.value


def test_candidate_offer_list_includes_schedule_and_job_title(client, db, users, auth_headers):
    application, slot, offer = _offered_application(db, users, suffix="candidate offer details")

    response = client.get(
        "/api/v1/scheduling/offers",
        headers=auth_headers["candidate"],
    )

    assert response.status_code == 200, response.text
    assert len(response.json()) == 1
    payload = response.json()[0]
    assert payload["id"] == offer.id
    assert payload["application_id"] == application.id
    assert payload["job_title"] == application.job.title
    assert datetime.fromisoformat(payload["starts_at"]).replace(tzinfo=UTC) == slot.starts_at.replace(
        tzinfo=UTC
    )
    assert datetime.fromisoformat(payload["ends_at"]).replace(tzinfo=UTC) == slot.ends_at.replace(
        tzinfo=UTC
    )
    assert "candidate_id" not in payload
    assert "offered_by" not in payload


def test_hr_can_apply_on_behalf_of_active_candidate_and_audit_hr_actor(client, db, users, auth_headers):
    job = _job(db, "on behalf role")
    response = client.post(
        "/api/v1/applications/on-behalf",
        headers=auth_headers["hr_recruiter"],
        json={"candidate_id": users["candidate"].id, "job_id": job.id},
    )
    assert response.status_code == 201, response.text
    application_id = response.json()["id"]
    application = db.get(Application, application_id)
    assert application.candidate_id == users["candidate"].id
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == "application.created",
            AuditEvent.entity_id == application_id,
        )
    )
    assert event.actor_id == users["hr_recruiter"].id


def test_registration_disabled_returns_before_user_write(client, db, monkeypatch):
    monkeypatch.setenv("ENABLE_REGISTRATION", "false")
    get_settings.cache_clear()
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "disabled-registration@example.com",
            "password": "Test-password-2026!",
            "full_name": "Disabled Candidate",
        },
    )
    assert response.status_code == 404, response.text
    assert db.scalar(
        select(func.count()).select_from(User).where(
            User.email == "disabled-registration@example.com"
        )
    ) == 0


def test_candidate_registration_requires_nonempty_full_name(client, db, monkeypatch):
    monkeypatch.setenv("ENABLE_REGISTRATION", "true")
    get_settings.cache_clear()

    missing_name_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "missing-name@example.com",
            "password": "Test-password-2026!",
        },
    )
    assert missing_name_response.status_code == 422

    blank_name_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "blank-name@example.com",
            "password": "Test-password-2026!",
            "full_name": "   ",
        },
    )
    assert blank_name_response.status_code == 422

    named_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "named-candidate@example.com",
            "password": "Test-password-2026!",
            "full_name": " Ada Lovelace ",
        },
    )
    assert named_response.status_code == 201, named_response.text
    assert named_response.json()["full_name"] == "Ada Lovelace"
    named_user = db.scalar(
        select(User).where(User.email == "named-candidate@example.com")
    )
    assert named_user.full_name == "Ada Lovelace"


def test_hr_application_response_includes_candidate_name(client, db, users, auth_headers):
    users["candidate"].full_name = "Ada Lovelace"
    job = _job(db, "Named candidate role")
    application = Application(
        candidate_id=users["candidate"].id,
        job_id=job.id,
        status="applied",
    )
    db.add(application)
    db.commit()

    response = client.get(
        f"/api/v1/applications?job_id={job.id}",
        headers=auth_headers["hr_recruiter"],
    )

    assert response.status_code == 200, response.text
    assert response.json()[0]["candidate_name"] == "Ada Lovelace"
    assert response.json()[0]["candidate_email"] == users["candidate"].email


def test_successful_reschedule_cancels_old_booking_after_new_booking_is_staged(
    client, db, users, auth_headers
):
    application, old_slot, old_offer, old_booking = _scheduled_interview(
        db, users, suffix="successful reschedule"
    )
    starts, ends = _future_window(16)
    replacement_slot = InterviewSlot(
        interviewer_id=users["employee"].id,
        starts_at=starts,
        ends_at=ends,
        status=SlotStatus.AVAILABLE.value,
    )
    db.add(replacement_slot)
    db.commit()

    offered = client.post(
        f"/api/v1/scheduling/applications/{application.id}/reschedule",
        headers=auth_headers["hr_recruiter"],
        json={"slot_id": replacement_slot.id},
    )
    assert offered.status_code == 201, offered.text
    replacement_offer_id = offered.json()["id"]
    history_before = db.scalar(
        select(func.count()).select_from(ApplicationStatusHistory).where(
            ApplicationStatusHistory.application_id == application.id
        )
    )

    confirmed = client.post(
        f"/api/v1/scheduling/offers/{replacement_offer_id}/confirm",
        headers=auth_headers["candidate"],
    )
    assert confirmed.status_code == 200, confirmed.text
    db.expire_all()
    assert db.get(InterviewBooking, old_booking.id).status == BookingStatus.CANCELLED.value
    assert db.get(InterviewSlot, old_slot.id).status == SlotStatus.AVAILABLE.value
    assert db.get(InterviewOffer, old_offer.id).status == OfferStatus.REPLACED.value
    assert db.get(InterviewSlot, replacement_slot.id).status == SlotStatus.BOOKED.value
    assert db.scalar(
        select(func.count()).select_from(InterviewBooking).where(
            InterviewBooking.application_id == application.id,
            InterviewBooking.status == BookingStatus.ACTIVE.value,
        )
    ) == 1
    assert db.scalar(
        select(func.count()).select_from(ApplicationStatusHistory).where(
            ApplicationStatusHistory.application_id == application.id
        )
    ) == history_before + 1
    assert db.scalar(
        select(func.count()).select_from(AuditEvent).where(
            AuditEvent.event_type == "interview.rescheduled",
            AuditEvent.entity_id == confirmed.json()["id"],
        )
    ) == 1


def test_failed_reschedule_preserves_old_booking_and_history_on_conflict(
    client, db, users, auth_headers
):
    application, old_slot, _old_offer, old_booking = _scheduled_interview(
        db, users, suffix="failed reschedule", hours=24
    )
    starts, ends = _future_window(28)
    replacement_slot = InterviewSlot(
        interviewer_id=users["employee"].id,
        starts_at=starts,
        ends_at=ends,
        status=SlotStatus.AVAILABLE.value,
    )
    blocker_job = _job(db, "blocker job")
    blocker_app = Application(
        candidate_id=users["other_candidate"].id,
        job_id=blocker_job.id,
        status=ApplicationStatus.INTERVIEW_SCHEDULED.value,
    )
    blocker_slot = InterviewSlot(
        interviewer_id=users["employee"].id,
        starts_at=starts,
        ends_at=ends,
        status=SlotStatus.BOOKED.value,
    )
    blocker_offer = InterviewOffer(
        application_id=blocker_app.id,
        candidate_id=users["other_candidate"].id,
        offered_by=users["hr_recruiter"].id,
        status=OfferStatus.CONFIRMED.value,
    )
    db.add_all([replacement_slot, blocker_app, blocker_slot])
    db.flush()
    blocker_offer.application_id = blocker_app.id
    blocker_offer.slot_id = blocker_slot.id
    db.add(blocker_offer)
    db.flush()
    db.add(
        InterviewBooking(
            slot_id=blocker_slot.id,
            offer_id=blocker_offer.id,
            application_id=blocker_app.id,
            candidate_id=users["other_candidate"].id,
            interviewer_id=users["employee"].id,
            starts_at=starts,
            ends_at=ends,
            confirmed_by=users["other_candidate"].id,
            status=BookingStatus.ACTIVE.value,
        )
    )
    db.commit()

    offered = client.post(
        f"/api/v1/scheduling/applications/{application.id}/reschedule",
        headers=auth_headers["hr_recruiter"],
        json={"slot_id": replacement_slot.id},
    )
    assert offered.status_code == 201, offered.text
    replacement_offer_id = offered.json()["id"]
    history_before = db.scalar(
        select(func.count()).select_from(ApplicationStatusHistory).where(
            ApplicationStatusHistory.application_id == application.id
        )
    )

    failed = client.post(
        f"/api/v1/scheduling/offers/{replacement_offer_id}/confirm",
        headers=auth_headers["candidate"],
    )
    assert failed.status_code == 409, failed.text
    db.expire_all()
    preserved = db.get(InterviewBooking, old_booking.id)
    assert preserved.status == BookingStatus.ACTIVE.value
    assert preserved.slot_id == old_slot.id
    assert db.get(InterviewSlot, old_slot.id).status == SlotStatus.BOOKED.value
    assert db.get(InterviewOffer, replacement_offer_id).status == OfferStatus.OFFERED.value
    assert db.scalar(
        select(func.count()).select_from(ApplicationStatusHistory).where(
            ApplicationStatusHistory.application_id == application.id
        )
    ) == history_before


def test_booked_candidate_can_request_alternative_without_losing_appointment(client, db, users, auth_headers):
    application, _slot, offer, booking = _scheduled_interview(db, users, suffix="booked alternative", hours=48)
    response = client.post(f"/api/v1/scheduling/offers/{offer.id}/request-alternative", headers=auth_headers["candidate"])
    assert response.status_code == 200, response.text
    assert db.get(InterviewBooking, booking.id).status == "active"
    history = client.get(f"/api/v1/applications/{application.id}/history", headers=auth_headers["hr_recruiter"])
    assert history.status_code == 200
    assert any("requested a different" in (row["note"] or "") for row in history.json())
    assert client.get(f"/api/v1/applications/{application.id}/history", headers=auth_headers["candidate"]).status_code == 403


def test_application_rejects_caller_supplied_server_resume_path(client, db, users, auth_headers):
    job = JobRole(title="Path safety role", description="Use the protected upload endpoint.", required_skills=[])
    db.add(job)
    db.commit()
    response = client.post("/api/v1/applications", headers=auth_headers["candidate"], json={"job_id": job.id, "resume_path": "/etc/passwd"})
    assert response.status_code == 422
    assert db.query(Application).filter(Application.job_id == job.id).count() == 0
