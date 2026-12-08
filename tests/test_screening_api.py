import io
from datetime import UTC, datetime, timedelta

from docx import Document

from app.models import AuditEvent, JobRole, ScreeningDecision
from app.services.applications import create_application


def _create_application(db, candidate):
    job = JobRole(title="Backend Engineer", description="Build APIs", required_skills=["Python"])
    db.add(job)
    db.flush()
    return create_application(db, candidate_id=candidate.id, job=job)


def test_hr_can_read_latest_saved_screening(client, db, users, auth_headers):
    application = _create_application(db, users["candidate"])
    now = datetime.now(UTC)
    db.add_all(
        [
            ScreeningDecision(
                application_id=application.id,
                candidate_id=application.candidate_id,
                job_id=application.job_id,
                score=0.65,
                created_by=users["hr_recruiter"].id,
                created_at=now,
            ),
            ScreeningDecision(
                application_id=application.id,
                candidate_id=application.candidate_id,
                job_id=application.job_id,
                score=0.865,
                breakdown={"matched_skills": ["Python"]},
                explanation="Strong backend experience.",
                created_by=users["hr_recruiter"].id,
                created_at=now + timedelta(seconds=1),
            ),
        ]
    )
    db.commit()

    response = client.get(
        f"/api/v1/applications/{application.id}/screening",
        headers=auth_headers["hr_recruiter"],
    )

    assert response.status_code == 200
    assert response.json()["score"] == 0.865
    assert response.json()["breakdown"] == {"matched_skills": ["Python"]}
    assert response.json()["explanation"] == "Strong backend experience."


def test_screening_read_is_hr_only_and_empty_for_unscored_application(
    client, db, users, auth_headers
):
    application = _create_application(db, users["candidate"])
    db.commit()

    candidate_response = client.get(
        f"/api/v1/applications/{application.id}/screening",
        headers=auth_headers["candidate"],
    )
    hr_response = client.get(
        f"/api/v1/applications/{application.id}/screening",
        headers=auth_headers["hr_recruiter"],
    )

    assert candidate_response.status_code == 403
    assert hr_response.status_code == 200
    assert hr_response.json() is None


def test_screening_read_returns_not_found_for_unknown_application(client, auth_headers):
    response = client.get(
        "/api/v1/applications/missing/screening",
        headers=auth_headers["hr_manager"],
    )

    assert response.status_code == 404


def test_hr_can_parse_uploaded_resume_run_match_and_read_cv_evidence(
    client, db, users, auth_headers
):
    application = _create_application(db, users["candidate"])
    application.job.required_skills = ["Python", "SQL"]
    application.job.experience_years = 2
    db.commit()

    document = Document()
    for line in (
        "Mona Adel",
        "mona@example.test",
        "EXPERIENCE",
        "Backend Engineer at Example Co",
        "Jan 2020 - Dec 2024",
        "Built Python services, SQL queries, REST APIs and Docker deployments.",
        "EDUCATION",
        "BSc Computer Science",
        "Example University",
        "2019",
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

    before_run = client.get(
        f"/api/v1/applications/{application.id}/screening",
        headers=auth_headers["hr_recruiter"],
    )
    assert before_run.status_code == 200
    assert before_run.json() is None
    assert db.query(ScreeningDecision).count() == 0

    denied = client.post(
        f"/api/v1/applications/{application.id}/screening/run",
        headers=auth_headers["candidate"],
    )
    assert denied.status_code == 403

    response = client.post(
        f"/api/v1/applications/{application.id}/screening/run",
        headers=auth_headers["hr_recruiter"],
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert 0 < result["score"] <= 1
    assert result["recommendation"] in {"strong", "possible", "weak"}
    assert "Matches" in result["explanation"]
    assert "python" in result["breakdown"]["matched_skills"]
    assert result["breakdown"]["parsed_profile"]["experience_years"] > 0
    assert any(
        evidence["criterion"] == "skill: python" and evidence["cv_snippet"]
        for evidence in result["breakdown"]["evidence"]
    )
    assert "mona@example.test" not in str(result["breakdown"]).lower()
    assert "mona adel" not in str(result["breakdown"]).lower()

    latest = client.get(
        f"/api/v1/applications/{application.id}/screening",
        headers=auth_headers["hr_recruiter"],
    )
    resumes = client.get(
        f"/api/v1/applications/{application.id}/resumes",
        headers=auth_headers["hr_recruiter"],
    )
    assert latest.status_code == 200
    assert latest.json()["breakdown"]["evidence"] == result["breakdown"]["evidence"]
    assert resumes.status_code == 200
    assert resumes.json()[0]["parse_status"] == "ready"
    assert db.query(AuditEvent).filter_by(event_type="screening.recorded").count() == 1
    assert db.query(AuditEvent).filter_by(event_type="resume.text_accessed").count() == 1


def test_run_screening_requires_resume(client, db, users, auth_headers):
    application = _create_application(db, users["candidate"])
    db.commit()

    response = client.post(
        f"/api/v1/applications/{application.id}/screening/run",
        headers=auth_headers["hr_manager"],
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Upload a readable résumé before running screening."
    assert db.query(ScreeningDecision).count() == 0
