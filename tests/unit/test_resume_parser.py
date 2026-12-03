import pytest
from docx import Document

from app.schemas import ParsedResume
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


def test_parses_txt_file(tmp_path):
    f = tmp_path / "cv.txt"
    f.write_text(CV, encoding="utf-8")
    r = parse_resume(f)
    assert isinstance(r, ParsedResume)
    assert r.full_name == "Mona Adel"
    assert r.email == "mona@example.com"
    assert {"python", "django", "postgresql", "power bi"} <= set(r.skills)
    assert len(r.experience) == 2
    assert r.experience[0].title == "Backend Developer"
    assert r.education[0].year == 2019


def test_parses_docx_bytes():
    import io

    doc = Document()
    for line in CV.split("\n"):
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    r = parse_resume(buf.getvalue(), filename="cv.docx")
    assert r.full_name == "Mona Adel"
    assert "docker" in r.skills


def test_masked_text_has_no_pii(tmp_path):
    f = tmp_path / "cv.txt"
    f.write_text(CV, encoding="utf-8")
    r = parse_resume(f)
    for secret in ("Mona", "Adel", "mona@example.com", "222 3333"):
        assert secret not in r.masked_text


def test_overlapping_jobs_are_not_double_counted():
    section = "Dev - A\n2020 - 2021\nDev - B\n2021 - 2022"
    _, years = parse_experience(section)
    assert years == 2.9  # 35 months, Jan 2020 to Dec 2022, counted once


def test_unsupported_and_missing_files(tmp_path):
    bad = tmp_path / "cv.png"
    bad.write_bytes(b"x")
    with pytest.raises(ResumeParseError):
        parse_resume(bad)
    with pytest.raises(ResumeParseError):
        parse_resume(tmp_path / "missing.pdf")


def test_empty_file_raises(tmp_path):
    f = tmp_path / "empty.txt"
    f.write_text("   ")
    with pytest.raises(ResumeParseError):
        parse_resume(f)


def test_llm_failure_falls_back_to_rules(tmp_path, monkeypatch):
    f = tmp_path / "cv.txt"
    f.write_text(CV, encoding="utf-8")

    def boom(_):
        raise RuntimeError("no api key")

    monkeypatch.setattr("app.tools.llm_extractor.llm_extract", boom)
    r = parse_resume(f, use_llm=True)
    assert "python" in r.skills
