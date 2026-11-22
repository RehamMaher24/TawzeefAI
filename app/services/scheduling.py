from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Application,
    ApplicationStatus,
    BookingStatus,
    InterviewAvailability,
    InterviewBooking,
    InterviewOffer,
    InterviewSlot,
    OfferStatus,
    SlotStatus,
)
from app.repositories.scheduling import (
    get_active_booking,
    get_offer,
    get_slots,
    list_application_offers,
    overlapping_active_bookings,
)
from app.services.applications import change_status
from app.services.audit import record_event


def _future_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Interview times must include a timezone")
    value = value.astimezone(UTC)
    if value <= datetime.now(UTC):
        raise ValueError("Interview times must be in the future")
    return value


def create_availability(
    db: Session,
    *,
    actor_id: str,
    interviewer_id: str,
    starts_at: datetime,
    ends_at: datetime,
    timezone_name: str = "UTC",
) -> InterviewSlot:
    starts_at, ends_at = _future_utc(starts_at), _future_utc(ends_at)
    if ends_at <= starts_at:
        raise ValueError("Availability must end after it starts")
    availability = InterviewAvailability(
        interviewer_id=interviewer_id,
        starts_at=starts_at,
        ends_at=ends_at,
        timezone=timezone_name,
        created_by=actor_id,
    )
    db.add(availability)
    db.flush()
    slot = InterviewSlot(
        availability_id=availability.id,
        interviewer_id=interviewer_id,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    db.add(slot)
    db.flush()
    record_event(
        db,
        actor_id,
        "availability.created",
        "interview_slot",
        slot.id,
        {"starts_at": starts_at.isoformat(), "ends_at": ends_at.isoformat()},
    )
    return slot


def list_available_slots(db: Session, *, include_offered: bool = False) -> list[InterviewSlot]:
    statuses = [SlotStatus.AVAILABLE.value, SlotStatus.OFFERED.value] if include_offered else [SlotStatus.AVAILABLE.value]
    return list(
        db.scalars(
            select(InterviewSlot)
            .where(InterviewSlot.status.in_(statuses), InterviewSlot.starts_at > datetime.now(UTC))
            .order_by(InterviewSlot.starts_at)
        ).all()
    )


def _lock_application(db: Session, application_id: str) -> Application | None:
    return db.scalar(select(Application).where(Application.id == application_id).with_for_update())


def _lock_schedule_slots(db: Session, *slot_ids: str | None) -> dict[str, InterviewSlot]:
    ids = [slot_id for slot_id in slot_ids if slot_id]
    slots = get_slots(db, ids, lock=True)
    return {slot.id: slot for slot in slots}


def offer_slot(db: Session, *, actor_id: str, application_id: str, slot_id: str) -> InterviewOffer:
    """Create a recruiter-approved offer, including a replacement offer.

    The application is locked first, followed by its active booking and target
    slot.  This is the same lock ordering used by confirmation, so replacement
    creation cannot race with a candidate confirmation or cancellation.
    """
    application = _lock_application(db, application_id)
    if not application:
        raise LookupError("Application not found")

    active_booking = get_active_booking(db, application_id, lock=True)
    if application.status == ApplicationStatus.INTERVIEW_SCHEDULED.value:
        if not active_booking:
            raise ValueError("A scheduled interview must have an active booking before it can be rescheduled")
        if active_booking.slot_id == slot_id:
            raise ValueError("Replacement slot must differ from the current booking")
    elif application.status not in {
        ApplicationStatus.SHORTLISTED.value,
        ApplicationStatus.AWAITING_CANDIDATE_RESPONSE.value,
    }:
        raise ValueError("Only shortlisted or awaiting candidates may receive interview offers")

    slots = _lock_schedule_slots(db, active_booking.slot_id if active_booking else None, slot_id)
    slot = slots.get(slot_id)
    if not slot:
        raise LookupError("Slot not found")
    if slot.status not in {SlotStatus.AVAILABLE.value, SlotStatus.OFFERED.value}:
        raise ValueError("Slot is not available")

    existing = db.scalar(
        select(InterviewOffer).where(
            InterviewOffer.application_id == application_id,
            InterviewOffer.slot_id == slot_id,
            InterviewOffer.status == OfferStatus.OFFERED.value,
        )
    )
    if existing:
        return existing

    offer = InterviewOffer(
        slot_id=slot.id,
        application_id=application.id,
        candidate_id=application.candidate_id,
        offered_by=actor_id,
    )
    db.add(offer)
    slot.status = SlotStatus.OFFERED.value
    if application.status == ApplicationStatus.SHORTLISTED.value:
        application.status = ApplicationStatus.AWAITING_CANDIDATE_RESPONSE.value
    db.flush()
    record_event(
        db,
        actor_id,
        "interview.offer_created",
        "interview_offer",
        offer.id,
        {
            "application_id": application.id,
            "slot_id": slot.id,
            "replacement": active_booking is not None,
        },
    )
    return offer


def _load_offer_schedule(
    db: Session,
    offer_id: str,
) -> tuple[Application, InterviewOffer, list[InterviewOffer], InterviewBooking | None, dict[str, InterviewSlot]]:
    """Lock application -> offers -> booking -> slots in a stable order."""
    unlocked_offer = get_offer(db, offer_id)
    if not unlocked_offer:
        raise LookupError("Offer not found")
    application = _lock_application(db, unlocked_offer.application_id)
    if not application:
        raise LookupError("Offer not found")
    offers = list_application_offers(db, application.id, lock=True)
    offer = next((item for item in offers if item.id == offer_id), None)
    if not offer:
        raise LookupError("Offer not found")
    active_booking = get_active_booking(db, application.id, lock=True)
    old_slot_id = active_booking.slot_id if active_booking else None
    slots = _lock_schedule_slots(db, old_slot_id, offer.slot_id)
    return application, offer, offers, active_booking, slots


def _ensure_candidate_owns_offer(offer: InterviewOffer, actor_id: str, candidate_request: bool) -> None:
    if candidate_request and actor_id != offer.candidate_id:
        raise PermissionError("Offer does not belong to current candidate")


def confirm_offer(
    db: Session,
    *,
    actor_id: str,
    offer_id: str,
    candidate_request: bool = True,
) -> InterviewBooking:
    application, offer, offers, old_booking, slots = _load_offer_schedule(db, offer_id)
    _ensure_candidate_owns_offer(offer, actor_id, candidate_request)

    if offer.status == OfferStatus.CONFIRMED.value:
        existing = db.scalar(
            select(InterviewBooking).where(
                InterviewBooking.offer_id == offer.id,
                InterviewBooking.status == BookingStatus.ACTIVE.value,
            )
        )
        if existing:
            return existing
    if offer.status != OfferStatus.OFFERED.value:
        raise ValueError("Offer is no longer available")

    slot = slots.get(offer.slot_id)
    if not slot:
        raise ValueError("Slot is no longer available")
    if application.status == ApplicationStatus.INTERVIEW_SCHEDULED.value:
        if not old_booking:
            raise ValueError("Scheduled application has no active booking to replace")
        if old_booking.slot_id == slot.id:
            raise ValueError("Replacement slot must differ from the current booking")
    elif application.status not in {
        ApplicationStatus.SHORTLISTED.value,
        ApplicationStatus.AWAITING_CANDIDATE_RESPONSE.value,
    }:
        raise ValueError("Application is not awaiting an interview offer")
    if slot.status not in {SlotStatus.AVAILABLE.value, SlotStatus.OFFERED.value}:
        raise ValueError("Slot is no longer available")

    exclude_id = old_booking.id if old_booking else None
    interviewer_conflicts = overlapping_active_bookings(
        db,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        interviewer_id=slot.interviewer_id,
        exclude_id=exclude_id,
    )
    candidate_conflicts = overlapping_active_bookings(
        db,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        candidate_id=offer.candidate_id,
        exclude_id=exclude_id,
    )
    if interviewer_conflicts or candidate_conflicts:
        raise ValueError("Interview slot is no longer available")

    replacement = old_booking is not None
    old_offer = next((item for item in offers if old_booking and item.id == old_booking.offer_id), None)
    if old_booking:
        old_booking.status = BookingStatus.CANCELLED.value
        db.flush()
    booking = InterviewBooking(
        slot_id=slot.id,
        offer_id=offer.id,
        application_id=application.id,
        candidate_id=offer.candidate_id,
        interviewer_id=slot.interviewer_id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        confirmed_by=actor_id,
    )
    db.add(booking)
    offer.status = OfferStatus.CONFIRMED.value
    offer.responded_at = datetime.now(UTC)
    slot.status = SlotStatus.BOOKED.value

    # Releasing the old interval is staged in the same transaction. If this
    # insert fails, rollback restores the old appointment and all offer changes.
    db.flush()

    for other in offers:
        if other.id != offer.id and other.status == OfferStatus.OFFERED.value:
            other.status = OfferStatus.REPLACED.value
    if replacement and old_booking:
        old_booking.status = BookingStatus.CANCELLED.value
        if old_offer and old_offer.status == OfferStatus.CONFIRMED.value:
            old_offer.status = OfferStatus.REPLACED.value
        old_slot = slots.get(old_booking.slot_id)
        if old_slot:
            old_slot.status = SlotStatus.AVAILABLE.value
            if old_slot.availability:
                old_slot.availability.is_available = True
        record_event(
            db,
            actor_id,
            "interview.booking_cancelled",
            "interview_booking",
            old_booking.id,
            {"replacement_booking_id": booking.id, "application_id": application.id},
        )

    change_status(
        db,
        actor_id=actor_id,
        application_id=application.id,
        new_status=ApplicationStatus.INTERVIEW_SCHEDULED.value,
        note="Interview rescheduled" if replacement else None,
    )
    db.flush()
    record_event(
        db,
        actor_id,
        "interview.rescheduled" if replacement else "interview.booked",
        "interview_booking",
        booking.id,
        {
            "application_id": application.id,
            "slot_id": slot.id,
            "previous_booking_id": old_booking.id if old_booking else None,
        },
    )
    return booking


def _respond_to_offer(
    db: Session,
    *,
    actor_id: str,
    offer_id: str,
    event_type: str,
) -> InterviewOffer:
    application, offer, _offers, active_booking, _slots = _load_offer_schedule(db, offer_id)
    _ensure_candidate_owns_offer(offer, actor_id, True)
    if event_type == "interview.alternative_requested" and offer.status == OfferStatus.CONFIRMED.value and active_booking and active_booking.offer_id == offer.id:
        change_status(db, actor_id=actor_id, application_id=application.id,
                      new_status=application.status, note="Candidate requested a different interview slot; current booking retained.")
        record_event(db, actor_id, event_type, "interview_offer", offer.id,
                     {"application_id": application.id, "booking_retained": True})
        return offer
    if offer.status != OfferStatus.OFFERED.value:
        raise ValueError("Offer is no longer available")
    offer.status = OfferStatus.DECLINED.value
    offer.responded_at = datetime.now(UTC)
    if (
        not active_booking
        and application.status == ApplicationStatus.AWAITING_CANDIDATE_RESPONSE.value
    ):
        change_status(
            db,
            actor_id=actor_id,
            application_id=application.id,
            new_status=ApplicationStatus.SHORTLISTED.value,
            note="Candidate requested another interview slot." if event_type == "interview.alternative_requested" else "Candidate declined the offered interview slot.",
        )
    db.flush()
    record_event(
        db,
        actor_id,
        event_type,
        "interview_offer",
        offer.id,
        {"application_id": application.id, "slot_id": offer.slot_id},
    )
    return offer


def decline_offer(db: Session, *, actor_id: str, offer_id: str) -> InterviewOffer:
    return _respond_to_offer(
        db,
        actor_id=actor_id,
        offer_id=offer_id,
        event_type="interview.offer_declined",
    )


def request_alternative(db: Session, *, actor_id: str, offer_id: str) -> InterviewOffer:
    return _respond_to_offer(
        db,
        actor_id=actor_id,
        offer_id=offer_id,
        event_type="interview.alternative_requested",
    )
