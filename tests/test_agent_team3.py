"""End-to-End & Unit Tests for Team 3 (Agent Orchestration & Integration)."""

from __future__ import annotations

import json
from pathlib import Path

from app.agents.agent.agent_loop import run_task
from app.agents.agent.planner import detect_task_type
from app.agents.config import settings as config
from app.agents.core.idempotency import reset_booked_slots
from app.agents.core.retry import run_with_retry
from app.agents.memory.memory_store import CandidateMemoryStore
from app.agents.tools.adapters import job_role_to_job_description, match_result_to_team1_screening
import pytest

pytestmark = pytest.mark.usefixtures("offline_agent")

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_CV_PDF = str(ROOT / "evals" / "golden" / "cvs" / "cv_03_data_analyst.pdf")
GOLDEN_CV_TXT = str(ROOT / "evals" / "golden" / "cvs" / "cv_01_ml_engineer.txt")
GOLDEN_JOB_ML = json.loads((ROOT / "evals" / "golden" / "jobs" / "job_01_ml_engineer.json").read_text(encoding="utf-8"))


def test_adapters_bridge_team1_and_team2_contracts():
    team1_job = {
        "id": "uuid-job-1",
        "title": "Python Engineer",
        "description": "Build FastAPI services.",
        "required_skills": ["Python", "FastAPI"],
        "experience_years": 2,
        "qualifications": "Bachelor degree in Computer Science",
    }
    adapted = job_role_to_job_description(team1_job)
    assert adapted["job_id"] == "uuid-job-1"
    assert adapted["min_years_experience"] == 2.0
    assert adapted["min_education_level"] == "bachelor"

    team2_match = {
        "job_id": "uuid-job-1",
        "score": 82.5,
        "recommendation": "strong",
        "reasons": ["Matches 2 of 2 required skills."],
        "evidence": [{"criterion": "skill: python", "cv_snippet": "Python FastAPI"}],
        "matched_skills": ["python", "fastapi"],
        "missing_skills": [],
        "sub_scores": {"skills": 1.0},
    }
    team1_screening = match_result_to_team1_screening(team2_match, duration_seconds=0.45, manual_baseline_seconds=300.0)
    assert 0.0 <= team1_screening["score"] <= 1.0
    assert team1_screening["score"] == 0.825
    assert team1_screening["recommendation"] == "strong"
    assert team1_screening["breakdown"]["score_out_of_100"] == 82.5


def test_end_to_end_screening_memory_and_booking():
    reset_booked_slots()
    mem = CandidateMemoryStore()

    step1 = run_task(
        {
            "task_type": "candidate_screening",
            "candidate_id": "cand-1",
            "user_id": "cand-1",
            "user_role": "candidate",
            "job_id": GOLDEN_JOB_ML["job_id"],
            "job_data": GOLDEN_JOB_ML,
            "resume_path": GOLDEN_CV_TXT,
            "user_confirmed": False,
        },
        
        memory=mem,
    )
    assert step1["status"] == "AWAITING_CONFIRMATION"
    assert step1["recommendation"] in ("strong", "possible")
    assert len(step1["available_slots"]) >= 1
    assert "score" not in step1
    assert any(line.startswith("PLAN:") for line in step1["trace"])

    chosen_slot = step1["available_slots"][0]["id"]
    step2 = run_task(
        {
            "task_type": "interview_scheduling",
            "candidate_id": "cand-1",
            "user_id": "cand-1",
            "user_role": "candidate",
            "action": "book",
            "selected_slot_id": chosen_slot,
        },
        
        memory=mem,
    )
    assert step2["status"] == "INTERVIEW_SCHEDULED"
    assert mem.get("cand-1")["status"] == "interview_scheduled"

    mem.update("cand-2", status="shortlisted")
    step3 = run_task(
        {
            "task_type": "interview_scheduling",
            "candidate_id": "cand-2",
            "user_id": "cand-2",
            "user_role": "candidate",
            "action": "book",
            "selected_slot_id": chosen_slot,
        },
        
        memory=mem,
    )
    assert step3["status"] == "BOOKING_CONFLICT"

    step4 = run_task(
        {
            "task_type": "auto",
            "message": "What is my application status?",
            "candidate_id": "cand-1",
            "user_id": "cand-1",
            "user_role": "candidate",
        },
        
        memory=mem,
    )
    assert step4["status"] == "SUCCESS"
    assert step4["candidate_status"] == "interview_scheduled"
    assert step4["booked_slot"] is not None


def test_hr_role_receives_explainable_score_and_evidence():
    mem = CandidateMemoryStore()
    res = run_task(
        {
            "task_type": "candidate_screening",
            "candidate_id": "cand-pdf",
            "user_id": "hr-1",
            "user_role": "hr_recruiter",
            "job_id": "job_04",
            "resume_path": GOLDEN_CV_PDF,
        },
        
        memory=mem,
    )
    assert "score" in res
    assert 0 <= res["score"] <= 100
    assert 0 <= res["team1_screening"]["score"] <= 1
    assert len(res["evidence"]) >= 1


def test_zero_data_leaks_rbac():
    mem = CandidateMemoryStore()
    mem.update("cand-secret", status="shortlisted", job_title="Secret Role")

    policy_res = run_task(
        {
            "task_type": "policy_qa",
            "question": "What is the leave policy?",
            "user_id": "cand-1",
            "user_role": "candidate",
        },
        memory=mem,
    )
    assert policy_res["status"] == "UNAUTHORIZED"
    assert policy_res["supported"] is False

    other_res = run_task(
        {
            "task_type": "candidate_status",
            "user_id": "cand-1",
            "target_candidate_id": "cand-secret",
            "user_role": "candidate",
        },
        memory=mem,
    )
    assert other_res["status"] == "UNAUTHORIZED"

    emp_res = run_task(
        {
            "task_type": "policy_qa",
            "question": "How does vacation and sick leave work?",
            "user_id": "emp-1",
            "user_role": "employee",
        },
        memory=mem,
    )
    assert emp_res["status"] == "SUCCESS"
    assert emp_res["supported"] is True
    assert len(emp_res["sources"]) >= 1


def test_malformed_resume_error_handling():
    mem = CandidateMemoryStore()
    res = run_task(
        {
            "task_type": "candidate_screening",
            "candidate_id": "cand-bad",
            "user_id": "cand-bad",
            "user_role": "candidate",
            "job_id": "job_01",
            "resume_path": "definitely_missing_or_corrupted.xyz",
        },
        memory=mem,
    )
    assert res["status"] == "FAILED"
    assert mem.get("cand-bad")["status"] == "parsing_failed"


def test_retry_helper_recovers_from_transient_failure():
    attempts = {"count": 0}

    def flaky():
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("temporary network glitch")
        return "ok"

    assert run_with_retry(flaky, retries=3, delay=0) == "ok"
    assert attempts["count"] == 3


def test_feature_flag_mock_ai_toggle():
    original = config.USE_MOCK_AI
    try:
        config.USE_MOCK_AI = True
        mem = CandidateMemoryStore()
        res = run_task(
            {
                "task_type": "candidate_screening",
                "candidate_id": "cand-mock",
                "user_id": "cand-mock",
                "user_role": "candidate",
                "job_id": "job_01",
                "resume_path": "fake_demo_cv.pdf",
            },
            memory=mem,
        )
        assert res["status"] in ("AWAITING_CONFIRMATION", "SCREENED_NOT_SHORTLISTED")
    finally:
        config.USE_MOCK_AI = original


def test_intent_detection_and_auto_task():
    assert detect_task_type("I want to book my interview slot") == "interview_scheduling"
    assert detect_task_type("What is the remote work policy?") == "policy_qa"
    assert detect_task_type("Check my application status") == "candidate_status"

    out = run_task(
        {"task_type": "auto", "message": "What is my status?", "user_id": "c-10", "user_role": "candidate"},
        memory=CandidateMemoryStore(),
    )
    assert out["status"] == "SUCCESS"
