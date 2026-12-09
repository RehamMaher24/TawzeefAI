"""The agent through the real API: login, roles, the project database and Team 1 / Team 2 code."""

import io

import pytest
from docx import Document

from app.agents.config import settings
from app.models import JobRole, ScreeningDecision
from app.services.applications import create_application


@pytest.fixture(autouse=True)
def agent_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_PATH", tmp_path / "agent.db")


def _application_with_resume(client, db, users, auth_headers):
    job = JobRole(
        title="Backend Engineer",
        description="Build Python APIs with SQL.",
        required_skills=["Python", "SQL"],
        experience_years=2,
    )
    db.add(job)
    db.flush()
    application = create_application(db, candidate_id=users["candidate"].id, job=job)
    db.commit()

    document = Document()
    for line in (
        "Mona Adel",
        "EXPERIENCE",
        "Backend Engineer at Example Co",
        "Jan 2020 - Dec 2024",
        "Built Python services, SQL queries, REST APIs and Docker deployments.",
        "EDUCATION",
        "BSc Computer Science",
        "SKILLS",
        "Python, SQL, Docker",
    ):
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    upload = client.post(
        f"/api/v1/applications/{application.id}/resume",
        headers=auth_headers["candidate"],
        files={"file": ("cv.docx", buffer.getvalue())},
    )
    assert upload.status_code == 201, upload.text
    return application


def test_hr_screens_an_uploaded_resume_with_the_agent(client, db, users, auth_headers):
    application = _application_with_resume(client, db, users, auth_headers)

    denied = client.post(f"/api/v1/agent/screen/{application.id}", headers=auth_headers["candidate"])
    assert denied.status_code == 403

    response = client.post(f"/api/v1/agent/screen/{application.id}", headers=auth_headers["hr_recruiter"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] in {"AWAITING_CONFIRMATION", "SCREENED_NOT_SHORTLISTED"}
    assert {"python", "sql"} <= set(body["matched_skills"])
    assert 0 <= body["score"] <= 100
    assert db.query(ScreeningDecision).filter_by(application_id=application.id).count() == 1


@pytest.mark.usefixtures("offline_agent")
def test_agent_run_applies_roles(client, auth_headers):
    employee = client.post(
        "/api/v1/agent/run",
        json={"task_type": "policy_qa", "message": "How does vacation and sick leave work?"},
        headers=auth_headers["employee"],
    )
    assert employee.status_code == 200, employee.text
    assert employee.json()["status"] == "SUCCESS"

    candidate = client.post(
        "/api/v1/agent/run",
        json={"message": "What is the leave policy?"},
        headers=auth_headers["candidate"],
    )
    assert candidate.status_code == 200
    assert candidate.json()["status"] == "UNAUTHORIZED"

    unknown = client.post(
        "/api/v1/agent/run", json={"task_type": "delete_everything"}, headers=auth_headers["candidate"]
    )
    assert unknown.status_code == 400

    assert client.post("/api/v1/agent/run", json={"message": "status"}).status_code == 401


def test_candidate_status_and_memory(client, auth_headers):
    status = client.post(
        "/api/v1/agent/run", json={"message": "What is my application status?"}, headers=auth_headers["candidate"]
    )
    assert status.status_code == 200, status.text
    assert status.json()["status"] == "SUCCESS"

    other = client.post(
        "/api/v1/agent/run",
        json={"task_type": "candidate_status", "target_candidate_id": "someone-else"},
        headers=auth_headers["candidate"],
    )
    assert other.json()["status"] == "UNAUTHORIZED"

    memory = client.get("/api/v1/agent/memory/me", headers=auth_headers["candidate"])
    assert memory.status_code == 200
    assert memory.json()["status"]


@pytest.mark.usefixtures("offline_agent")
def test_agent_run_compound_request_returns_every_step(client, auth_headers):
    response = client.post(
        "/api/v1/agent/run",
        json={"message": "What is my application status and show interview slots?"},
        headers=auth_headers["candidate"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan"] == ["candidate_status", "interview_scheduling"]
    assert len(body["steps"]) == 2
