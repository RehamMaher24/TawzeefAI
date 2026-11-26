"""Runs the tools over evals/golden. Skips on its own if the folder is empty."""

import json
from pathlib import Path

import pytest

from app.schemas import JobDescription
from app.tools import match_resume_to_role, parse_resume

GOLDEN = Path(__file__).resolve().parents[2] / "evals" / "golden"
CVS = sorted(p for p in (GOLDEN / "cvs").glob("*") if p.suffix.lower() in {".pdf", ".docx", ".txt"})
JOBS = [JobDescription(**json.loads(p.read_text(encoding="utf-8")))
        for p in sorted((GOLDEN / "jobs").glob("*.json"))]

pytestmark = pytest.mark.skipif(not CVS or not JOBS, reason="golden dataset is empty")


@pytest.mark.parametrize("cv_path", CVS, ids=lambda p: p.name)
def test_every_golden_cv_parses_and_matches(cv_path):
    resume = parse_resume(cv_path)
    assert resume.skills, "no skills found"
    for job in JOBS:
        assert 0 <= match_resume_to_role(resume, job).score <= 100


def test_ml_cv_ranks_above_web_cv_for_ml_job():
    ml = parse_resume(GOLDEN / "cvs" / "cv_01_ml_engineer.txt")
    web = parse_resume(GOLDEN / "cvs" / "cv_02_web_developer.docx")
    data = parse_resume(GOLDEN / "cvs" / "cv_03_data_analyst.pdf")
    job = next(j for j in JOBS if j.job_id == "job_01")
    assert match_resume_to_role(ml, job).score > match_resume_to_role(web, job).score 
    assert match_resume_to_role(ml, job).score > match_resume_to_role(data, job).score