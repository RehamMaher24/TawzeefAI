from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    Application,
    InterviewAvailability,
    InterviewBooking,
    InterviewOffer,
    InterviewSlot,
)


def get_slot(db: Session, slot_id: str, *, lock: bool = False) -> InterviewSlot | None:
    query = select(InterviewSlot).where(InterviewSlot.id == slot_id)
    if lock:
        query = query.with_for_update()
    return db.scalar(query)


def get_slots(db: Session, slot_ids: list[str], *, lock: bool = False) -> list[InterviewSlot]:
    if not slot_ids:
        return []
    query = select(InterviewSlot).where(InterviewSlot.id.in_(set(slot_ids))).order_by(InterviewSlot.id)
    if lock:
        query = query.with_for_update()
    return list(db.scalars(query).all())


def get_offer(db: Session, offer_id: str, *, lock: bool = False) -> InterviewOffer | None:
    query = select(InterviewOffer).where(InterviewOffer.id == offer_id)
    if lock:
        query = query.with_for_update()
    return db.scalar(query)


def list_application_offers(
    db: Session,
    application_id: str,
    *,
    lock: bool = False,
) -> list[InterviewOffer]:
    query = select(InterviewOffer).where(InterviewOffer.application_id == application_id).order_by(InterviewOffer.id)
    if lock:
        query = query.with_for_update()
    return list(db.scalars(query).all())


def list_offers(db: Session, *, candidate_id: str | None = None) -> list[InterviewOffer]:
    query = (
        select(InterviewOffer)
        .options(
            joinedload(InterviewOffer.slot),
            joinedload(InterviewOffer.application).joinedload(Application.job),
        )
        .order_by(InterviewOffer.offered_at.desc())
    )
    if candidate_id:
        query = query.where(InterviewOffer.candidate_id == candidate_id)
    return list(db.scalars(query).all())


def get_active_booking(
    db: Session,
    application_id: str,
    *,
    lock: bool = False,
) -> InterviewBooking | None:
    query = (
        select(InterviewBooking)
        .where(
            InterviewBooking.application_id == application_id,
            InterviewBooking.status == "active",
        )
        .order_by(InterviewBooking.id)
    )
    if lock:
        query = query.with_for_update()
    return db.scalar(query)


def overlapping_active_bookings(db: Session, *, starts_at, ends_at, interviewer_id: str | None = None, candidate_id: str | None = None, exclude_id: str | None = None) -> list[InterviewBooking]:
    query = select(InterviewBooking).where(
        InterviewBooking.status == "active",
        InterviewBooking.starts_at < ends_at,
        InterviewBooking.ends_at > starts_at,
    )
    if interviewer_id:
        query = query.where(InterviewBooking.interviewer_id == interviewer_id)
    if candidate_id:
        query = query.where(InterviewBooking.candidate_id == candidate_id)
    if exclude_id:
        query = query.where(InterviewBooking.id != exclude_id)
    return list(db.scalars(query.order_by(InterviewBooking.id).with_for_update()).all())


def active_availability(db: Session, *, starts_at=None, ends_at=None) -> list[InterviewAvailability]:
    query = select(InterviewAvailability).where(InterviewAvailability.is_available.is_(True))
    if starts_at is not None:
        query = query.where(InterviewAvailability.starts_at >= starts_at)
    if ends_at is not None:
        query = query.where(InterviewAvailability.ends_at <= ends_at)
    return list(db.scalars(query.order_by(InterviewAvailability.starts_at)).all())
