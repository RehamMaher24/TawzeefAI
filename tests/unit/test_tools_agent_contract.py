"""Checks that the tools give the agent (Team 3) exactly what it expects.

Tests marked xfail are known gaps in the tools code (Team 2). The fix is proposed in
docs/proposed_tools_fixes.patch; once it is applied they pass and the marks can go.
"""

from pathlib import Path

import pytest

from app.agents.agent.agent_loop import run_task
from app.agents.memory.memory_store import CandidateMemoryStore
from app.schemas.match import JobDescription
from app.tools.matcher import match_resume_to_role
from app.tools.registry import TOOLS
from app.tools.resume_parser import parse_resume

GOLDEN = Path(__file__).resolve().parents[2] / "evals" / "golden"
DATA_CV = GOLDEN / "cvs" / "cv_03_data_analyst.pdf"

PARSED_KEYS = {"full_name", "email", "phone", "summary", "skills", "experience",
               "education", "total_experience_years", "masked_text"}
MATCH_KEYS = {"job_id", "score", "recommendation", "reasons", "evidence",
              "matched_skills", "missing_skills", "sub_scores"}


def test_tool_registry_has_what_the_gateway_calls():
    assert {"parse_resume", "match_resume_to_role"} <= set(TOOLS)


def test_parse_tool_returns_the_keys_the_agent_reads():
    out = TOOLS["parse_resume"](str(DATA_CV))
    assert PARSED_KEYS <= set(out)


KNOWN_GAP = pytest.mark.xfail(reason="tools gap, fix in docs/proposed_tools_fixes.patch", strict=False)


def test_parse_tool_returns_error_dict_instead_of_raising(tmp_path):
    bad = tmp_path / "cv.exe"
    bad.write_bytes(b"MZ")
    out = TOOLS["parse_resume"](str(bad))
    assert set(out) == {"error"}


@KNOWN_GAP
def test_parse_error_has_no_trailing_dot(tmp_path):
    bad = tmp_path / "cv.exe"
    bad.write_bytes(b"MZ")
    assert not TOOLS["parse_resume"](str(bad))["error"].endswith(".")  # the agent appends its own sentence


def test_match_tool_returns_the_keys_the_agent_reads():
    resume = TOOLS["parse_resume"](str(DATA_CV))
    job = {"job_id": "j", "title": "Data Analyst", "required_skills": ["sql"]}
    out = TOOLS["match_resume_to_role"](resume, job)
    assert MATCH_KEYS <= set(out)
    assert 0 <= out["score"] <= 100


def test_match_tool_returns_error_dict_for_bad_job():
    out = TOOLS["match_resume_to_role"]({}, {"title": "no job_id"})
    assert "error" in out


@KNOWN_GAP
def test_excel_in_cv_is_not_reported_missing():
    resume = parse_resume(DATA_CV)
    assert "excel" in resume.skills
    job = JobDescription(job_id="j", title="Data Analyst", required_skills=["Excel", "SQL"])
    result = match_resume_to_role(resume, job)
    assert result.missing_skills == []


@KNOWN_GAP
def test_skill_outside_vocabulary_is_matched_from_cv_text(tmp_path):
    cv = tmp_path / "cv.txt"
    cv.write_text("Ahmed Ali\nSKILLS\nSAP, Communication, SQL\n", encoding="utf-8")
    job = JobDescription(job_id="j", title="ERP", required_skills=["SAP", "Oracle"])
    result = match_resume_to_role(parse_resume(cv), job)
    assert result.matched_skills == ["sap"]
    assert result.missing_skills == ["oracle"]
    assert any(e.criterion == "skill: sap" and "SAP" in e.cv_snippet for e in result.evidence)


@pytest.mark.usefixtures("offline_agent")
def test_agent_screening_uses_real_tools_end_to_end():
    result = run_task(
        {
            "task_type": "candidate_screening",
            "candidate_id": "c-contract",
            "user_id": "c-contract",
            "user_role": "candidate",
            "job_id": "job_04",
            "resume_path": str(DATA_CV),
        },
        
        memory=CandidateMemoryStore(),
    )
    assert result["status"] in {"AWAITING_CONFIRMATION", "SCREENED_NOT_SHORTLISTED"}
    assert {"sql", "data analysis"} <= set(result["matched_skills"])
    assert "score" not in result  # candidates never see the raw score
