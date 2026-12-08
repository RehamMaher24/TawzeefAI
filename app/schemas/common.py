"""Schemas shared by multiple API domains."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str


class PublicUserResponse(BaseModel):
    id: str
    email: str
    full_name: str | None = None
    role: str
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    user: PublicUserResponse


class JobResponse(BaseModel):
    id: str
    title: str
    description: str
    required_skills: list[str]
    experience_years: int
    qualifications: str | None
    department: str | None
    is_open: bool
    created_at: datetime


class ApplicationResponse(BaseModel):
    id: str
    job_id: str
    job_title: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class HRApplicationResponse(ApplicationResponse):
    candidate_id: str
    candidate_email: str | None
    candidate_name: str | None = None


class ApplicationHistoryResponse(BaseModel):
    status: str
    note: str | None
    changed_by: str | None
    created_at: datetime


class ScreeningResponse(BaseModel):
    id: str
    application_id: str
    score: float | None
    breakdown: dict[str, Any]
    explanation: str | None
    recommendation: str | None
    override_decision: str | None
    override_reason: str | None
    duration_seconds: float | None
    manual_baseline_seconds: float | None
    created_at: datetime


class RecruitmentMetricsResponse(BaseModel):
    as_of: datetime
    job_id: str | None
    open_roles: int | None
    applications_total: int
    pipeline: dict[str, int]
    screening_volume: int
    screening_measured_count: int
    average_screening_seconds: float | None
    hired_count_with_history: int
    average_time_to_hire_days: float | None
    manual_baseline_paired_count: int
    screening_time_saved_seconds: float | None
    screening_time_reduction_percent: float | None
    measurement_note: str


class AuditEventResponse(BaseModel):
    id: str
    actor_id: str | None
    event_type: str
    entity_type: str
    entity_id: str
    details: dict[str, Any]
    created_at: datetime


class SlotResponse(BaseModel):
    id: str
    starts_at: datetime
    ends_at: datetime
    status: str


class InternalSlotResponse(SlotResponse):
    interviewer_id: str


class CancelledSlotResponse(BaseModel):
    id: str
    status: str


class OfferResponse(BaseModel):
    id: str
    slot_id: str
    application_id: str
    job_title: str
    starts_at: datetime
    ends_at: datetime
    status: str
    offered_at: datetime
    responded_at: datetime | None


class InternalOfferResponse(OfferResponse):
    candidate_id: str
    offered_by: str


class BookingResponse(BaseModel):
    id: str
    application_id: str
    starts_at: datetime
    ends_at: datetime
    status: str


class ResumeUploadResponse(BaseModel):
    id: str
    application_id: str
    filename: str
    parse_status: str
    message: str


class ResumeListResponse(BaseModel):
    id: str
    filename: str
    parse_status: str
    created_at: datetime


class ResumeTextResponse(BaseModel):
    id: str
    application_id: str
    text: str | None
    parse_status: str
    warning: str
