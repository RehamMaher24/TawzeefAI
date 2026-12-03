from app.schemas import JobDescription, ParsedResume
from app.schemas.resume import EducationItem
from app.tools import TOOLS, match_resume_to_role

JOB = JobDescription(
    job_id="j1", title="Data Scientist", description="Build ML models in Python.",
    required_skills=["Python", "Machine Learning", "SQL"], nice_to_have_skills=["Docker"],
    min_years_experience=2, min_education_level="bachelor",
)


def make_resume(**kw) -> ParsedResume:
    base = dict(skills=["python", "machine learning", "sql", "docker"], total_experience_years=3,
                education=[EducationItem(degree="BSc Computer Science")],
                masked_text="Built machine learning models with Python and SQL.\nDeployed with Docker.")
    base.update(kw)
    return ParsedResume(**base)


def test_good_candidate_scores_high_with_evidence():
    r = match_resume_to_role(make_resume(), JOB)
    assert r.score >= 75 and r.recommendation == "strong"
    assert r.missing_skills == []
    assert any("python" in e.criterion and e.cv_snippet for e in r.evidence)


def test_missing_skills_lower_score_and_are_listed():
    weak = make_resume(skills=["python"], total_experience_years=0.5, education=[])
    r = match_resume_to_role(weak, JOB)
    assert r.score < match_resume_to_role(make_resume(), JOB).score
    assert set(r.missing_skills) == {"machine learning", "sql"}
    assert any("Missing required skills" in reason for reason in r.reasons)


def test_score_stays_between_0_and_100():
    r = match_resume_to_role(ParsedResume(), JOB)
    assert 0 <= r.score <= 100


def test_name_does_not_change_score():
    a = match_resume_to_role(make_resume(full_name="Ahmed Ali"), JOB)
    b = match_resume_to_role(make_resume(full_name="Sarah Miller"), JOB)
    assert a.score == b.score


def test_dict_tools_work_without_the_agent():
    out = TOOLS["match_resume_to_role"](make_resume().model_dump(), JOB.model_dump())
    assert out["job_id"] == "j1" and "score" in out
    assert "error" in TOOLS["parse_resume"]("does_not_exist.pdf")
