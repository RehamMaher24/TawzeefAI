from pathlib import Path

from app.schemas.match import JobDescription
from app.tools.matcher import match_resume_to_role
from app.tools.resume_parser import parse_resume

GOLDEN = Path(__file__).resolve().parents[2] / "evals" / "golden"


def test_golden_resume_parses_and_scores_across_roles():
    resume = parse_resume(GOLDEN / "cvs" / "cv_01_ml_engineer.txt")
    assert resume.skills
    jobs = [JobDescription.model_validate_json(path.read_text(encoding="utf-8"))
            for path in sorted((GOLDEN / "jobs").glob("*.json"))]
    results = [match_resume_to_role(resume, job) for job in jobs]
    assert len(results) == len(jobs)
    assert all(0 <= result.score <= 100 for result in results)
    ml = next(result for result in results if result.job_id == "job_01")
    frontend = next(result for result in results if result.job_id == "job_02")
    assert ml.score > frontend.score
