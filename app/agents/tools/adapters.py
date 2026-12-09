"""Adapters that connect Team 1 (Backend/RAG) and Team 2 (AI Tools) without editing their code."""


def extract_education_level(qualifications: str | None) -> str | None:
    if not qualifications:
        return None
    text = qualifications.lower()
    for level in ("phd", "master", "bachelor", "diploma"):
        if level in text:
            return level
    if "b.sc" in text or "bsc" in text or "b.eng" in text:
        return "bachelor"
    if "m.sc" in text or "msc" in text or "mba" in text:
        return "master"
    return None


def job_role_to_job_description(job: dict) -> dict:
    """Convert a Team 1 JobRole dict into Team 2 JobDescription format."""
    job_id = str(job.get("job_id") or job.get("id") or "unknown_job")
    min_years = job.get("min_years_experience")
    if min_years is None and job.get("experience_years") is not None:
        exp_val = float(job["experience_years"])
        min_years = exp_val if exp_val > 0 else None

    min_edu = job.get("min_education_level") or extract_education_level(job.get("qualifications"))

    return {
        "job_id": job_id,
        "title": job.get("title", "Open Role"),
        "description": job.get("description", ""),
        "required_skills": list(job.get("required_skills") or []),
        "nice_to_have_skills": list(job.get("nice_to_have_skills") or []),
        "min_years_experience": min_years,
        "min_education_level": min_edu,
    }


def match_result_to_team1_screening(
    match_result: dict,
    duration_seconds: float | None = None,
    manual_baseline_seconds: float | None = None,
) -> dict:
    """Convert Team 2 MatchResult (score 0..100) into Team 1 ScreeningCreate payload (score 0..1)."""
    raw_score = float(match_result.get("score", 0.0))
    normalized_score = round(max(0.0, min(1.0, raw_score / 100.0)), 4)

    reasons = match_result.get("reasons") or []
    explanation = " ".join(reasons) if reasons else "Automated resume screening completed."

    breakdown = {
        "score_out_of_100": raw_score,
        "sub_scores": match_result.get("sub_scores") or {},
        "matched_skills": match_result.get("matched_skills") or [],
        "missing_skills": match_result.get("missing_skills") or [],
        "evidence": match_result.get("evidence") or [],
    }

    return {
        "score": normalized_score,
        "breakdown": breakdown,
        "explanation": explanation,
        "recommendation": match_result.get("recommendation", "possible"),
        "duration_seconds": round(duration_seconds, 3) if duration_seconds is not None else None,
        "manual_baseline_seconds": manual_baseline_seconds,
    }
