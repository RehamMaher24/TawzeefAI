from pathlib import Path

import pytest


def test_recruitment_graph_parses_masks_and_scores():
    pytest.importorskip("langgraph")
    from app.agents.recruitment import redact_demographic_fields, run_recruitment_workflow

    resume_path = Path(__file__).parents[1] / "evals/golden/cvs/cv_01_ml_engineer.txt"
    result = run_recruitment_workflow({
        "application_id": "graph-test-application",
        "resume_path": str(resume_path),
        "job": {"job_id": "job_01", "title": "Machine Learning Engineer",
                "description": "Build NLP models with Python and Docker.",
                "required_skills": ["Python", "machine learning", "nlp", "docker"],
                "nice_to_have_skills": [], "min_years_experience": 2,
                "min_education_level": "bachelor"},
        "history": [],
    })
    assert result["match"]["matched_skills"] == ["python", "machine learning", "nlp", "docker"]
    assert result["match"]["score"] > 75
    assert result["profile"]["email"] is None
    assert "sara.hassan@example.com" not in str(result["profile"])
    assert result["history"] == []
    assert redact_demographic_fields("Gender: female; Age: 34; Python developer") == "[REDACTED]; [REDACTED]; Python developer"
