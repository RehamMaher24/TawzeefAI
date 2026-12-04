from app.models import JobRole, ResumeFile, ScreeningDecision
from app.services.applications import create_application


def test_agent_screening_persists_advisory_result_and_audit(client, db, users, auth_headers, monkeypatch, tmp_path):
    from app.api import workflows

    job = JobRole(title="Backend Engineer", description="Build APIs", required_skills=["Python"], experience_years=2)
    db.add(job)
    db.flush()
    application = create_application(db, candidate_id=users["candidate"].id, job=job)
    storage_path = tmp_path / "uploads" / "resume.pdf"
    storage_path.parent.mkdir(parents=True, exist_ok=True)
    storage_path.write_bytes(b"parser is mocked in this API contract test")
    resume = ResumeFile(
        application_id=application.id,
        candidate_id=users["candidate"].id,
        original_name="resume.pdf",
        content_type="application/pdf",
        storage_path=str(storage_path),
        content_hash="test-hash",
        parse_status="needs_review",
        extracted_text="Python backend engineer with 5 years experience.",
    )
    db.add(resume)
    db.commit()

    monkeypatch.setattr(workflows, "run_recruitment_workflow", lambda state: {
        "profile": {"skills": ["python"], "masked_text": "Python backend"},
        "match": {"job_id": "job", "score": 90.0, "sub_scores": {"skills": 1.0},
                  "reasons": ["Python evidence found."], "recommendation": "strong",
                  "matched_skills": ["python"], "missing_skills": [],
                  "evidence": [{"criterion": "skill: python", "cv_snippet": "Python backend"}]},
        "schedule_options": [],
    })
    response = client.post(
        f"/api/v1/workflows/applications/{application.id}/screen",
        headers=auth_headers["hr_recruiter"], json={"resume_id": resume.id},
    )
    assert response.status_code == 200, response.text
    assert response.json()["match"]["score"] == 90.0
    assert response.json()["screening_id"]
    assert db.get(ResumeFile, resume.id).parse_status == "ready"
    screening = db.get(ScreeningDecision, response.json()["screening_id"])
    assert float(screening.score) == 0.9


def test_agent_workflow_endpoint_is_hr_only(client, db, users, auth_headers):
    job = JobRole(title="Analyst", description="Analyze data", required_skills=["SQL"])
    db.add(job)
    db.flush()
    application = create_application(db, candidate_id=users["candidate"].id, job=job)
    db.add(ResumeFile(
        application_id=application.id, candidate_id=users["candidate"].id,
        original_name="resume.pdf", content_type="application/pdf", storage_path="/unused/file.pdf",
        content_hash="hash", parse_status="needs_review", extracted_text="SQL analyst experience",
    ))
    db.commit()
    response = client.post(f"/api/v1/workflows/applications/{application.id}/screen", headers=auth_headers["candidate"], json={})
    assert response.status_code == 403
