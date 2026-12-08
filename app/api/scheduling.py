from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, require_roles
from app.models import InterviewBooking, InterviewOffer, InterviewSlot, UserRole
from app.repositories.scheduling import list_offers
from app.schemas.common import (
    BookingResponse,
    CancelledSlotResponse,
    InternalOfferResponse,
    InternalSlotResponse,
    OfferResponse,
    SlotResponse,
)
from app.services.audit import record_event
from app.services.scheduling import (
    confirm_offer,
    create_availability,
    decline_offer,
    list_available_slots,
    offer_slot,
    request_alternative,
)

router = APIRouter(prefix="/scheduling", tags=["Scheduling"])
HR = Depends(require_roles(UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value))


class AvailabilityCreate(BaseModel):
    starts_at: datetime
    ends_at: datetime
    interviewer_id: str | None = None
    timezone: str = "UTC"


class OfferCreate(BaseModel):
    application_id: str
    slot_id: str


class ReplacementOfferCreate(BaseModel):
    slot_id: str


def slot_view(slot: InterviewSlot, *, internal: bool = False) -> dict:
    data = {"id": slot.id, "starts_at": slot.starts_at, "ends_at": slot.ends_at, "status": slot.status}
    if internal:
        data["interviewer_id"] = slot.interviewer_id
    return data


def offer_view(offer: InterviewOffer, *, internal: bool = False) -> dict:
    data = {
        "id": offer.id,
        "slot_id": offer.slot_id,
        "application_id": offer.application_id,
        "job_title": offer.application.job.title,
        "starts_at": offer.slot.starts_at,
        "ends_at": offer.slot.ends_at,
        "status": offer.status,
        "offered_at": offer.offered_at,
        "responded_at": offer.responded_at,
    }
    if internal:
        data["candidate_id"] = offer.candidate_id
        data["offered_by"] = offer.offered_by
    return data


@router.post("/availability", response_model=InternalSlotResponse, status_code=status.HTTP_201_CREATED, dependencies=[HR])
def availability(payload: AvailabilityCreate, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        slot = create_availability(
            db,
            actor_id=user.id,
            interviewer_id=payload.interviewer_id or user.id,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            timezone_name=payload.timezone,
        )
        db.commit()
        return slot_view(slot, internal=True)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/availability", response_model=list[SlotResponse | InternalSlotResponse])
def available(user: CurrentUser, internal: bool = Query(False), db: Session = Depends(get_db)):
    if internal and user.role not in {UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value}:
        raise HTTPException(status_code=403, detail="Not authorized")
    return [slot_view(slot, internal=internal) for slot in list_available_slots(db, include_offered=internal)]


@router.delete("/availability/{slot_id}", response_model=CancelledSlotResponse, dependencies=[HR])
def cancel_availability(slot_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    slot = db.scalar(select(InterviewSlot).where(InterviewSlot.id == slot_id).with_for_update())
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found")
    active_booking = db.scalar(
        select(InterviewBooking).where(
            InterviewBooking.slot_id == slot_id,
            InterviewBooking.status == "active",
        )
    )
    if active_booking:
        raise HTTPException(status_code=409, detail="Booked availability cannot be removed")
    slot.status = "cancelled"
    if slot.availability:
        slot.availability.is_available = False
    record_event(db, user.id, "availability.cancelled", "interview_slot", slot.id, {})
    db.commit()
    return {"id": slot.id, "status": slot.status}


@router.post("/offers", response_model=InternalOfferResponse, status_code=status.HTTP_201_CREATED, dependencies=[HR])
def create_offer(payload: OfferCreate, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        offer = offer_slot(
            db,
            actor_id=user.id,
            application_id=payload.application_id,
            slot_id=payload.slot_id,
        )
        db.commit()
        return offer_view(offer, internal=True)
    except LookupError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Application or slot not found") from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/applications/{application_id}/reschedule", response_model=InternalOfferResponse, status_code=status.HTTP_201_CREATED, dependencies=[HR])
def create_replacement_offer(
    application_id: str,
    payload: ReplacementOfferCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    """Offer a replacement slot for an existing active booked interview."""
    try:
        offer = offer_slot(
            db,
            actor_id=user.id,
            application_id=application_id,
            slot_id=payload.slot_id,
        )
        db.commit()
        return offer_view(offer, internal=True)
    except LookupError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Application or slot not found") from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.get("/offers", response_model=list[OfferResponse | InternalOfferResponse])
def offers(user: CurrentUser, db: Session = Depends(get_db)):
    if user.role in {UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value}:
        return [offer_view(item, internal=True) for item in list_offers(db)]
    if user.role != UserRole.CANDIDATE.value:
        raise HTTPException(status_code=403, detail="Not authorized")
    return [offer_view(item) for item in list_offers(db, candidate_id=user.id)]


def _candidate_response(offer_id: str, user: CurrentUser, db: Session, action) -> dict:
    try:
        offer = action(db, actor_id=user.id, offer_id=offer_id)
        db.commit()
        return offer_view(offer)
    except (LookupError, PermissionError):
        # Do not disclose whether another candidate's offer exists.
        db.rollback()
        raise HTTPException(status_code=404, detail="Offer not found") from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/offers/{offer_id}/request-alternative", response_model=OfferResponse)
@router.post("/offers/{offer_id}/request-alternatives", response_model=OfferResponse, include_in_schema=False)
def alternative(offer_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    if user.role != UserRole.CANDIDATE.value:
        raise HTTPException(status_code=403, detail="Not authorized")
    return _candidate_response(offer_id, user, db, request_alternative)


@router.post("/offers/{offer_id}/decline", response_model=OfferResponse)
def decline(offer_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    if user.role != UserRole.CANDIDATE.value:
        raise HTTPException(status_code=403, detail="Not authorized")
    return _candidate_response(offer_id, user, db, decline_offer)


@router.post("/offers/{offer_id}/confirm", response_model=BookingResponse)
def confirm(offer_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    is_hr = user.role in {UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value}
    if user.role not in {
        UserRole.CANDIDATE.value,
        UserRole.HR_RECRUITER.value,
        UserRole.HR_MANAGER.value,
    }:
        raise HTTPException(status_code=403, detail="Not authorized")
    try:
        booking = confirm_offer(
            db,
            actor_id=user.id,
            offer_id=offer_id,
            candidate_request=not is_hr,
        )
        db.commit()
        return {
            "id": booking.id,
            "application_id": booking.application_id,
            "starts_at": booking.starts_at,
            "ends_at": booking.ends_at,
            "status": booking.status,
        }
    except LookupError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Offer not found") from None
    except PermissionError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Offer not found") from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
