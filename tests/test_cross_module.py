import io

from docx import Document

from app.models import Application, AuditEvent, JobRole, ScreeningDecision


def add_application(db, candidate):
    job = JobRole(title="Backend Developer", description="Build Python API services.", required_skills=["Python"])
    db.add(job)
    db.flush()
    application = Application(candidate_id=candidate.id, job_id=job.id)
    db.add(application)
    db.commit()
    return application


def test_candidate_cannot_read_policy_audit_or_metrics(client, users, auth_headers):
    headers = auth_headers["candidate"]
    assert client.post("/api/v1/chat/policy", headers=headers, json={"question": "What is the vacation policy?"}).status_code == 403
    assert client.get("/api/v1/metrics", headers=headers).status_code == 403
    assert client.get("/api/v1/audit", headers=headers).status_code in {403, 404}


def test_resume_upload_is_private_and_not_a_scoring_result(db, client, users, auth_headers):
    application = add_application(db, users["candidate"])
    document = Document()
    document.add_paragraph("I build Python services with PostgreSQL and Docker. My experience includes developing APIs, maintaining production systems, reviewing code, writing tests and collaborating with engineers for three years.")
    buffer = io.BytesIO()
    document.save(buffer)
    upload = client.post(f"/api/v1/applications/{application.id}/resume", headers=auth_headers["candidate"], files={"file": ("../../cv.docx", buffer.getvalue())})
    assert upload.status_code == 201, upload.text
    body = upload.json()
    assert body["filename"] == "cv.docx" and body["parse_status"] == "needs_review"
    resume_id = body["id"]
    assert client.get(f"/api/v1/resumes/{resume_id}/download", headers=auth_headers["candidate"]).status_code == 200
    assert client.get(f"/api/v1/resumes/{resume_id}/download", headers=auth_headers["other_candidate"]).status_code == 404
    assert client.get(f"/api/v1/resumes/{resume_id}/text", headers=auth_headers["candidate"]).status_code == 403
    assert client.get(f"/api/v1/resumes/{resume_id}/text", headers=auth_headers["hr_recruiter"]).status_code == 200
    assert db.query(ScreeningDecision).count() == 0
    assert db.query(AuditEvent).filter(AuditEvent.event_type == "resume.uploaded").count() == 1


def test_invalid_resume_does_not_create_file_or_score(db, client, users, auth_headers):
    application = add_application(db, users["candidate"])
    response = client.post(f"/api/v1/applications/{application.id}/resume", headers=auth_headers["candidate"], files={"file": ("cv.pdf", b"bad-pdf")})
    assert response.status_code == 422
    assert client.get(f"/api/v1/applications/{application.id}/resumes", headers=auth_headers["candidate"]).json() == []


def test_empty_metrics_are_not_fabricated(client, users, auth_headers):
    response = client.get("/api/v1/metrics", headers=auth_headers["hr_recruiter"])
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["average_screening_seconds"] is None
    assert data["average_time_to_hire_days"] is None
    assert data["screening_time_reduction_percent"] is None


def test_metrics_use_supplied_measurements(db, client, users, auth_headers):
    application = add_application(db, users["candidate"])
    db.add(ScreeningDecision(application_id=application.id, candidate_id=application.candidate_id, job_id=application.job_id, score=0.7, created_by=users["hr_recruiter"].id, duration_seconds=20, manual_baseline_seconds=80))
    db.commit()
    response = client.get("/api/v1/metrics", headers=auth_headers["hr_manager"])
    assert response.status_code == 200
    data = response.json()
    assert data["screening_volume"] == 1 and data["average_screening_seconds"] == 20
    assert data["screening_time_saved_seconds"] == 60
    assert data["screening_time_reduction_percent"] == 75


def test_jwt_role_change_is_immediate(db, client, users, auth_headers):
    headers = auth_headers["hr_manager"]
    user = users["hr_manager"]
    user.role = "candidate"
    db.commit()
    assert client.get("/api/v1/metrics", headers=headers).status_code == 403
    user.is_active = False
    db.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_response_headers_and_openapi(client):
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"]
    assert client.get("/api/v1/openapi.json").status_code == 200
