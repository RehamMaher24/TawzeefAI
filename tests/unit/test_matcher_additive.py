from app.schemas.match import JobDescription
from app.schemas.resume import EducationItem, ParsedResume
from app.tools.matcher import match_resume_to_role

JOB = JobDescription(
    job_id="j1", title="Data Scientist", description="Build ML models in Python.",
    required_skills=["Python", "Machine Learning", "SQL"], nice_to_have_skills=["Docker"],
    min_years_experience=2, min_education_level="bachelor",
)


def make_resume(**updates):
    values = {
        "skills": ["python", "machine learning", "sql", "docker"],
        "total_experience_years": 3,
        "education": [EducationItem(degree="BSc Computer Science")],
        "masked_text": "Built machine learning models with Python and SQL.\nDeployed with Docker.",
    }
    values.update(updates)
    return ParsedResume(**values)


def test_matcher_explains_good_candidate_with_evidence():
    result = match_resume_to_role(make_resume(), JOB)
    assert result.score >= 75 and result.recommendation == "strong"
    assert result.missing_skills == []
    assert any("python" in item.criterion and item.cv_snippet for item in result.evidence)


def test_missing_skills_reduce_score_and_are_listed():
    weak = match_resume_to_role(make_resume(skills=["python"], total_experience_years=0.5, education=[]), JOB)
    assert weak.score < match_resume_to_role(make_resume(), JOB).score
    assert set(weak.missing_skills) == {"machine learning", "sql"}


def test_name_does_not_affect_masked_text_score():
    first = make_resume(full_name="Ahmed Ali")
    second = make_resume(full_name="Sarah Miller")
    assert match_resume_to_role(first, JOB).score == match_resume_to_role(second, JOB).score
