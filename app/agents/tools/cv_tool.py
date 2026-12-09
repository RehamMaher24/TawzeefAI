"""CV tools: parse a resume and match it to a role (Team 2 tools, with mock mode)."""

from typing import Any

from app.agents.config import settings as config
from app.agents.core.exceptions import InvalidResumeError, ToolExecutionError
from app.agents.core.retry import run_with_retry
from app.agents.tools.adapters import job_role_to_job_description


def call_parse_resume(file_path: str) -> dict[str, Any]:
    if not file_path or not isinstance(file_path, str):
        raise InvalidResumeError("Please provide a valid CV file path.")

    if config.USE_MOCK_AI:
        if "corrupted" in file_path.lower() or not file_path.lower().endswith((".pdf", ".docx", ".txt")):
            raise InvalidResumeError("Mock CV check failed: file is corrupted or unsupported (use PDF/DOCX/TXT).")
        return {
            "full_name": "Demo Candidate",
            "email": "candidate@demo.local",
            "phone": "01000000000",
            "summary": "Backend and data developer.",
            "skills": ["python", "sql", "fastapi", "docker", "data analysis"],
            "experience": [],
            "education": [{"degree": "BSc Computer Science", "institution": "Cairo University", "year": 2023}],
            "total_experience_years": 2.5,
            "masked_text": "[NAME] Backend developer skilled in Python, SQL, FastAPI, Docker, and Data Analysis.",
        }

    def _run():
        from app.tools.registry import parse_resume_tool

        result = parse_resume_tool(file_path)
        if "error" in result:
            raise InvalidResumeError(result["error"])
        return result

    return run_with_retry(_run, non_retryable=(InvalidResumeError,))


def call_match_resume(parsed_resume: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    adapted_job = job_role_to_job_description(job)

    if config.USE_MOCK_AI:
        req = {s.lower() for s in adapted_job.get("required_skills", [])}
        cand = {s.lower() for s in parsed_resume.get("skills", [])}
        matched = sorted(req & cand)
        missing = sorted(req - cand)
        score = round((len(matched) / max(len(req), 1)) * 100.0, 1)
        rec = "strong" if score >= 75 else ("possible" if score >= 50 else "weak")
        return {
            "job_id": adapted_job["job_id"],
            "score": score,
            "recommendation": rec,
            "reasons": [f"Matches {len(matched)} of {len(req)} required skills."],
            "evidence": [{"criterion": f"skill: {s}", "cv_snippet": s} for s in matched],
            "matched_skills": matched,
            "missing_skills": missing,
            "sub_scores": {"skills": round(score / 100.0, 3)},
        }

    def _run():
        from app.tools.registry import match_resume_to_role_tool

        result = match_resume_to_role_tool(parsed_resume, adapted_job)
        if "error" in result:
            raise ToolExecutionError(result["error"])
        return result

    return run_with_retry(_run, non_retryable=(ToolExecutionError,))
