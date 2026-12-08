"""Resume parsing and explainable job-match screening."""

from __future__ import annotations

from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Application, ResumeFile, ScreeningDecision
from app.schemas.match import JobDescription
from app.services.applications import record_screening
from app.services.audit import record_event
from app.tools.matcher import match_resume_to_role
from app.tools.resume_parser import parse_resume


class ScreeningInputError(ValueError):
    """Raised when an application cannot be screened with its available resume."""


def run_application_screening(
    db: Session,
    *,
    actor_id: str,
    application_id: str,
) -> ScreeningDecision:
    application = db.scalar(
        select(Application)
        .where(Application.id == application_id)
        .options(joinedload(Application.job))
    )
    if application is None:
        raise LookupError("Application not found.")

    resume = db.scalar(
        select(ResumeFile)
        .where(ResumeFile.application_id == application_id)
        .order_by(ResumeFile.created_at.desc(), ResumeFile.id.desc())
        .limit(1)
    )
    if resume is None or not resume.extracted_text or not resume.extracted_text.strip():
        raise ScreeningInputError("Upload a readable résumé before running screening.")

    started_at = perf_counter()
    parsed_resume = parse_resume(resume.extracted_text.encode("utf-8"), filename="resume.txt")
    job = JobDescription(
        job_id=application.job.id,
        title=application.job.title,
        description=application.job.description,
        required_skills=application.job.required_skills or [],
        min_years_experience=(
            float(application.job.experience_years)
            if application.job.experience_years > 0
            else None
        ),
    )
    match = match_resume_to_role(parsed_resume, job)
    elapsed_seconds = perf_counter() - started_at

    breakdown = {
        "matched_skills": match.matched_skills,
        "missing_skills": match.missing_skills,
        "reasons": match.reasons,
        "evidence": [item.model_dump() for item in match.evidence],
        "sub_scores": match.sub_scores,
        "parsed_profile": {
            "skills": parsed_resume.skills,
            "experience_years": parsed_resume.total_experience_years,
            "education": [item.degree for item in parsed_resume.education],
        },
    }
    explanation = " ".join(match.reasons)
    if not explanation:
        similarity = match.sub_scores.get("text_similarity", 0.0)
        explanation = (
            "No structured job criteria were supplied; "
            f"text similarity was {similarity:.0%}."
        )

    resume.parse_status = "ready"
    record_event(
        db,
        actor_id,
        "resume.text_accessed",
        "resume",
        resume.id,
        {"application_id": application_id, "purpose": "screening"},
    )
    return record_screening(
        db,
        actor_id=actor_id,
        application_id=application_id,
        score=match.score / 100,
        breakdown=breakdown,
        explanation=explanation,
        recommendation=match.recommendation,
        duration_seconds=elapsed_seconds,
    )
