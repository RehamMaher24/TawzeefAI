"""Relational records shared by recruitment services and knowledge retrieval.

IDs are UUID strings to keep the HTTP contract portable across PostgreSQL and
SQLite tests. PostgreSQL-specific overlap protection is installed by the
Alembic migrations. SQLite tests exercise business rules, not distributed locking.
"""
from __future__ import annotations

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def uuid_str() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class UserRole(enum.StrEnum):
    CANDIDATE = "candidate"
    EMPLOYEE = "employee"
    HR_RECRUITER = "hr_recruiter"
    HR_MANAGER = "hr_manager"


class ApplicationStatus(enum.StrEnum):
    APPLIED = "applied"
    SCREENED = "screened"
    SHORTLISTED = "shortlisted"
    AWAITING_CANDIDATE_RESPONSE = "awaiting_candidate_response"
    INTERVIEW_SCHEDULED = "interview_scheduled"
    INTERVIEWED = "interviewed"
    OFFERED = "offered"
    HIRED = "hired"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class SlotStatus(enum.StrEnum):
    AVAILABLE = "available"
    OFFERED = "offered"
    BOOKED = "booked"
    CANCELLED = "cancelled"


class OfferStatus(enum.StrEnum):
    OFFERED = "offered"
    CONFIRMED = "confirmed"
    DECLINED = "declined"
    EXPIRED = "expired"
    REPLACED = "replaced"


class BookingStatus(enum.StrEnum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint("doc_type IN ('policy', 'job_description', 'hire_pattern')", name="ck_doc_type"),
        CheckConstraint("version >= 1", name="ck_document_version_positive"),
        Index("ix_knowledge_documents_active_type", "active", "doc_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("job_roles.id", ondelete="SET NULL"), nullable=True)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    license: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    index_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    index_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    job: Mapped[JobRole | None] = relationship(back_populates="documents")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('candidate', 'employee', 'hr_recruiter', 'hr_manager')", name="ck_user_role"),
        Index("ix_users_role_active", "role", "is_active"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=UserRole.CANDIDATE.value)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    applications: Mapped[list[Application]] = relationship(
        back_populates="candidate", foreign_keys="Application.candidate_id"
    )


class JobRole(Base):
    __tablename__ = "job_roles"
    __table_args__ = (
        CheckConstraint("experience_years >= 0", name="ck_job_experience_nonnegative"),
        Index("ix_job_roles_open", "is_open"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    required_skills: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    experience_years: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    qualifications: Mapped[str | None] = mapped_column(Text, nullable=True)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    applications: Mapped[list[Application]] = relationship(back_populates="job")
    documents: Mapped[list[KnowledgeDocument]] = relationship(back_populates="job")


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("candidate_id", "job_id", name="uq_application_candidate_job"),
        CheckConstraint(
            "status IN ('applied', 'screened', 'shortlisted', 'awaiting_candidate_response', 'interview_scheduled', 'interviewed', 'offered', 'hired', 'rejected', 'withdrawn')",
            name="ck_application_status",
        ),
        Index("ix_applications_status_job", "status", "job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    job_id: Mapped[str] = mapped_column(ForeignKey("job_roles.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default=ApplicationStatus.APPLIED.value)
    resume_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    candidate: Mapped[User] = relationship(back_populates="applications", foreign_keys=[candidate_id])
    job: Mapped[JobRole] = relationship(back_populates="applications")
    history: Mapped[list[ApplicationStatusHistory]] = relationship(
        back_populates="application", cascade="all, delete-orphan", order_by="ApplicationStatusHistory.created_at"
    )
    screenings: Mapped[list[ScreeningDecision]] = relationship(back_populates="application")
    offers: Mapped[list[InterviewOffer]] = relationship(back_populates="application")
    bookings: Mapped[list[InterviewBooking]] = relationship(back_populates="application")
    resume_files: Mapped[list[ResumeFile]] = relationship(back_populates="application")


class ResumeFile(Base):
    __tablename__ = "resume_files"
    __table_args__ = (
        CheckConstraint("parse_status IN ('ready', 'needs_review')", name="ck_resume_parse_status"),
        Index("ix_resume_files_application", "application_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    parse_status: Mapped[str] = mapped_column(String(32), nullable=False, default="needs_review")
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    application: Mapped[Application] = relationship(back_populates="resume_files")


class ApplicationStatusHistory(Base):
    __tablename__ = "application_status_history"
    __table_args__ = (Index("ix_application_history_application_time", "application_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    changed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    application: Mapped[Application] = relationship(back_populates="history")


class ScreeningDecision(Base):
    __tablename__ = "screening_decisions"
    __table_args__ = (
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 1)", name="ck_screening_score_range"),
        Index("ix_screening_candidate_job", "candidate_id", "job_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    job_id: Mapped[str] = mapped_column(ForeignKey("job_roles.id", ondelete="RESTRICT"), nullable=False)
    score: Mapped[float | None] = mapped_column(Numeric(6, 5), nullable=True)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str | None] = mapped_column(String(32), nullable=True)
    override_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)
    manual_baseline_seconds: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    application: Mapped[Application] = relationship(back_populates="screenings")


class InterviewAvailability(Base):
    __tablename__ = "interview_availability"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ck_availability_end_after_start"),
        Index("ix_availability_interviewer_time", "interviewer_id", "starts_at", "ends_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    interviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    slot: Mapped[InterviewSlot | None] = relationship(back_populates="availability", uselist=False)


class InterviewSlot(Base):
    __tablename__ = "interview_slots"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ck_slot_end_after_start"),
        CheckConstraint("status IN ('available', 'offered', 'booked', 'cancelled')", name="ck_slot_status"),
        Index("ix_interview_slots_status_time", "status", "starts_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    availability_id: Mapped[str | None] = mapped_column(
        ForeignKey("interview_availability.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    interviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=SlotStatus.AVAILABLE.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    availability: Mapped[InterviewAvailability | None] = relationship(back_populates="slot")
    offers: Mapped[list[InterviewOffer]] = relationship(back_populates="slot")
    bookings: Mapped[list[InterviewBooking]] = relationship(back_populates="slot")


class InterviewOffer(Base):
    __tablename__ = "interview_offers"
    __table_args__ = (
        CheckConstraint("status IN ('offered', 'confirmed', 'declined', 'expired', 'replaced')", name="ck_offer_status"),
        Index("ix_interview_offers_candidate_status", "candidate_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    slot_id: Mapped[str] = mapped_column(ForeignKey("interview_slots.id", ondelete="RESTRICT"), nullable=False)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    offered_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=OfferStatus.OFFERED.value)
    offered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    slot: Mapped[InterviewSlot] = relationship(back_populates="offers")
    application: Mapped[Application] = relationship(back_populates="offers")


class InterviewBooking(Base):
    __tablename__ = "interview_bookings"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ck_booking_end_after_start"),
        CheckConstraint("status IN ('active', 'cancelled')", name="ck_booking_status"),
        Index("ix_bookings_application_status", "application_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    slot_id: Mapped[str] = mapped_column(ForeignKey("interview_slots.id", ondelete="RESTRICT"), nullable=False)
    offer_id: Mapped[str] = mapped_column(ForeignKey("interview_offers.id", ondelete="RESTRICT"), nullable=False, unique=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    interviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=BookingStatus.ACTIVE.value)
    confirmed_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    slot: Mapped[InterviewSlot] = relationship(back_populates="bookings")
    application: Mapped[Application] = relationship(back_populates="bookings")


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_created_at", "created_at"),
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


# ORM-level defense for SQLite and accidental writes from application code.
@event.listens_for(AuditEvent, "before_update", propagate=True)
def _audit_immutable_update(_mapper, _connection, _target):
    raise ValueError("Audit events are append-only")


@event.listens_for(AuditEvent, "before_delete", propagate=True)
def _audit_immutable_delete(_mapper, _connection, _target):
    raise ValueError("Audit events are append-only")
