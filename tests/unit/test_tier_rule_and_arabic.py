"""Tier rule (required skills cap the tier) and Arabic skill / matching support."""

from app.schemas.match import JobDescription
from app.schemas.resume import EducationItem, ParsedResume
from app.tools.matcher import match_resume_to_role
from app.tools.vocab import canonical, extract_skills, normalize_arabic

JOB = JobDescription(
    job_id="j", title="ML Engineer", description="Build NLP models with Python and machine learning.",
    required_skills=["python", "machine learning", "nlp", "docker"],
    nice_to_have_skills=["fastapi", "aws"], min_years_experience=2, min_education_level="bachelor",
)


def cv(skills, text="Python machine learning NLP docker fastapi aws models", years=5.0):
    return ParsedResume(skills=skills, total_experience_years=years, masked_text=text,
                        education=[EducationItem(degree="BSc in Computer Science")])


def test_all_required_skills_can_be_strong():
    r = match_resume_to_role(cv(["python", "machine learning", "nlp", "docker", "fastapi", "aws"]), JOB)
    assert r.recommendation == "strong"


def test_missing_half_of_required_skills_is_weak_even_with_high_score():
    r = match_resume_to_role(cv(["python", "docker", "fastapi", "aws"]), JOB)
    assert r.recommendation == "weak"
    assert any("fewer than 75%" in reason for reason in r.reasons)


def test_missing_one_required_skill_is_at_most_possible():
    r = match_resume_to_role(cv(["python", "machine learning", "nlp", "fastapi", "aws"]), JOB)
    assert r.score >= 75  # the score alone would say strong
    assert r.recommendation == "possible"
    assert any("not strong" in reason for reason in r.reasons)


def test_job_without_required_skills_is_not_capped():
    job = JobDescription(job_id="x", title="Analyst", description="Reports.", min_years_experience=1)
    assert match_resume_to_role(cv(["python"], text="reports analyst", years=3), job).recommendation in {"strong", "possible", "weak"}


def test_english_extraction_is_unchanged():
    assert extract_skills("Built NLP pipelines with Python, PyTorch and Hugging Face") == [
        "nlp", "python", "pytorch", "hugging face"]


def test_arabic_skill_names_map_to_canonical_names():
    text = "أتقن بايثون وتعلم الآلة ومعالجة اللغة الطبيعية، وأعمل بالدوكر"
    assert extract_skills(text) == ["python", "machine learning", "nlp", "docker"]


def test_arabic_prefixes_diacritics_and_spelling_variants():
    assert extract_skills("خبرة في تحليل البيانات باستخدام إكسل و اس كيو ال") == ["data analysis", "excel", "sql"]
    assert extract_skills("بَايثُون") == ["python"]  # diacritics
    assert extract_skills("التعلم الآلى") == ["machine learning"]  # alef maqsura spelling


def test_arabic_javascript_is_not_read_as_java():
    assert extract_skills("أعمل بجافا سكريبت") == ["javascript"]


def test_mixed_arabic_and_english():
    assert extract_skills("Python و بايثون و docker و دوكر") == ["python", "docker"]


def test_arabic_words_that_are_not_skills_give_nothing():
    assert extract_skills("مهندس برمجيات لديه خبرة في العمل الجماعي") == []


def test_canonical_maps_arabic():
    assert canonical("بايثون") == "python"
    assert canonical("Python") == "python"
    assert normalize_arabic("أإآ") == "ااا"


def test_arabic_cv_against_english_job_skips_text_similarity_and_keeps_evidence():
    text = "مهندس تعلم الآلة\nأعمل بـ بايثون ومعالجة اللغة الطبيعية\nأستخدم دوكر وتعلم الآلة"
    resume = cv(["python", "machine learning", "nlp", "docker"], text=text)
    r = match_resume_to_role(resume, JOB)
    assert "text_similarity" not in r.sub_scores
    assert any("different languages" in reason for reason in r.reasons)
    assert r.recommendation in {"strong", "possible"} and not r.missing_skills
    python_evidence = next(e for e in r.evidence if e.criterion == "skill: python")
    assert "بايثون" in python_evidence.cv_snippet


def test_arabic_cv_and_arabic_job_use_text_similarity():
    job = JobDescription(job_id="a", title="مهندس تعلم الآلة", description="بناء نماذج تعلم الآلة ومعالجة اللغة الطبيعية",
                         required_skills=["بايثون", "تعلم الآلة"], min_years_experience=2, min_education_level="bachelor")
    resume = cv(["python", "machine learning"], text="مهندس تعلم الآلة يبني نماذج معالجة اللغة الطبيعية بايثون")
    r = match_resume_to_role(resume, job)
    assert "text_similarity" in r.sub_scores and r.sub_scores["text_similarity"] > 0
    assert r.matched_skills[:2] == ["python", "machine learning"]


def test_no_division_by_zero_when_nothing_applies():
    job = JobDescription(job_id="z", title="مهندس", description="وصف")
    r = match_resume_to_role(ParsedResume(masked_text="Python developer"), job)
    assert r.score == 0.0 and r.recommendation == "weak"
