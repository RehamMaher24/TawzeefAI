import io

import pytest
from docx import Document

from app.schemas.resume import ParsedResume
from app.tools.resume_parser import ResumeParseError, parse_experience, parse_resume

CV = """Mona Adel
mona@example.com
+20 111 222 3333
EXPERIENCE
Backend Developer - Acme
Jan 2020 - Dec 2021
- Built REST API with Django and PostgreSQL
Data Analyst at Beta
2021 - 2022
- Dashboards with Power BI
EDUCATION
BSc Computer Science
Cairo University
2019
SKILLS
Python, SQL, Docker
"""


def test_parses_txt_resume_to_structured_schema(tmp_path):
    path = tmp_path / "cv.txt"
    path.write_text(CV, encoding="utf-8")
    resume = parse_resume(path)
    assert isinstance(resume, ParsedResume)
    assert resume.full_name == "Mona Adel"
    assert resume.email == "mona@example.com"
    assert {"python", "django", "postgresql", "power bi"} <= set(resume.skills)
    assert len(resume.experience) == 2
    assert resume.experience[0].title == "Backend Developer"
    assert resume.education[0].year == 2019


def test_parses_docx_bytes():
    document = Document()
    for line in CV.splitlines():
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    resume = parse_resume(buffer.getvalue(), filename="cv.docx")
    assert resume.full_name == "Mona Adel"
    assert "docker" in resume.skills


def test_masked_text_removes_contact_name_and_links(tmp_path):
    path = tmp_path / "cv.txt"
    path.write_text(CV, encoding="utf-8")
    masked = parse_resume(path).masked_text
    for secret in ("Mona", "Adel", "mona@example.com", "222 3333", "linkedin.com"):
        assert secret not in masked


def test_overlapping_experience_is_not_double_counted():
    _, years = parse_experience("Dev - A\n2020 - 2021\nDev - B\n2021 - 2022")
    assert years == 2.9


def test_bad_file_and_incomplete_text_raise_safe_error(tmp_path):
    bad = tmp_path / "cv.png"
    bad.write_bytes(b"x")
    with pytest.raises(ResumeParseError):
        parse_resume(bad)
    with pytest.raises(ResumeParseError):
        parse_resume(tmp_path / "missing.pdf")
    short = tmp_path / "short.txt"
    short.write_text("Only a few words", encoding="utf-8")
    with pytest.raises(ResumeParseError):
        parse_resume(short)


def test_empty_file_raises(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_text("   ", encoding="utf-8")
    with pytest.raises(ResumeParseError):
        parse_resume(path)


def test_optional_llm_failure_uses_rule_based_parse(tmp_path, monkeypatch):
    path = tmp_path / "cv.txt"
    path.write_text(CV, encoding="utf-8")

    def fail(_masked_text):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr("app.tools.llm_extractor.llm_extract", fail)
    assert "python" in parse_resume(path, use_llm=True).skills
