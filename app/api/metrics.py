from collections import Counter
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models import Application, ApplicationStatusHistory, JobRole, ScreeningDecision, User
from app.schemas.common import RecruitmentMetricsResponse

router = APIRouter(prefix="/metrics", tags=["HR Metrics"])


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


@router.get("", response_model=RecruitmentMetricsResponse)
def recruitment_metrics(
    job_id: str | None = Query(default=None),
    _user: User = Depends(require_roles("hr_recruiter", "hr_manager")),
    db: Session = Depends(get_db),
):
    app_query = select(Application)
    screening_query = select(ScreeningDecision)
    if job_id:
        app_query = app_query.where(Application.job_id == job_id)
        screening_query = screening_query.where(ScreeningDecision.job_id == job_id)
    applications = db.scalars(app_query).all()
    decisions = db.scalars(screening_query).all()
    stages = Counter(application.status for application in applications)
    durations = [float(row.duration_seconds) for row in decisions if row.duration_seconds is not None]
    paired = [row for row in decisions if row.duration_seconds is not None and row.manual_baseline_seconds is not None and row.manual_baseline_seconds > 0]
    manual_total = sum(float(row.manual_baseline_seconds) for row in paired)
    assisted_total = sum(float(row.duration_seconds) for row in paired)
    time_to_hire = []
    for application in applications:
        if application.status == "hired":
            hired_at = db.scalar(select(func.min(ApplicationStatusHistory.created_at)).where(
                ApplicationStatusHistory.application_id == application.id,
                ApplicationStatusHistory.status == "hired",
            ))
            if hired_at:
                time_to_hire.append((utc(hired_at) - utc(application.created_at)).total_seconds() / 86400)
    open_jobs_query = select(func.count()).select_from(JobRole).where(JobRole.is_open.is_(True))
    if job_id:
        open_jobs_query = open_jobs_query.where(JobRole.id == job_id)
    return {
        "as_of": datetime.now(UTC), "job_id": job_id,
        "open_roles": db.scalar(open_jobs_query), "applications_total": len(applications),
        "pipeline": dict(sorted(stages.items())), "screening_volume": len(decisions),
        "screening_measured_count": len(durations),
        "average_screening_seconds": sum(durations) / len(durations) if durations else None,
        "hired_count_with_history": len(time_to_hire),
        "average_time_to_hire_days": sum(time_to_hire) / len(time_to_hire) if time_to_hire else None,
        "manual_baseline_paired_count": len(paired),
        "screening_time_saved_seconds": manual_total - assisted_total if paired else None,
        "screening_time_reduction_percent": (1 - assisted_total / manual_total) * 100 if paired else None,
        "measurement_note": "Null means no measured records. Time-to-hire uses the first HR-confirmed hired status; screening savings use paired, supplied measurements only.",
    }
