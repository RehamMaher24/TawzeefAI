"""parse_resume: turn a PDF, DOCX or TXT CV into a validated ParsedResume."""

import io
import logging
import re
from datetime import date
from pathlib import Path

from app.schemas.resume import EducationItem, ExperienceItem, ParsedResume
from app.tools.text_cleaning import clean_text, find_email, find_phone, mask_pii
from app.tools.vocab import extract_skills

logger = logging.getLogger(__name__)

SUPPORTED = {".pdf", ".docx", ".txt"}


class ResumeParseError(Exception):
    """Raised when a CV file cannot be read or has no text."""


# ---------- reading files ----------

def _read_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _read_docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            lines.append(" ".join(cell.text for cell in row.cells))
    return "\n".join(lines)


def extract_text(source: str | Path | bytes, filename: str | None = None) -> str:
    if isinstance(source, bytes):
        data, suffix = source, Path(filename or "").suffix.lower()
    else:
        path = Path(source)
        if not path.exists():
            raise ResumeParseError(f"File not found: {path}")
        data, suffix = path.read_bytes(), path.suffix.lower()

    if suffix not in SUPPORTED:
        raise ResumeParseError(f"Unsupported file type '{suffix}'. Use PDF, DOCX or TXT.")
    try:
        if suffix == ".pdf":
            return _read_pdf(data)
        if suffix == ".docx":
            return _read_docx(data)
        return data.decode("utf-8", errors="ignore")
    except Exception as exc:
        raise ResumeParseError(f"Could not read the file: {exc}") from exc


# ---------- sections ----------

SECTION_HEADINGS = {
    "summary": {"summary", "profile", "professional summary", "objective", "about me"},
    "experience": {"experience", "work experience", "professional experience",
                   "employment history", "work history", "internships"},
    "education": {"education", "academic background", "qualifications"},
    "skills": {"skills", "technical skills", "key skills", "core competencies", "technologies"},
    "other": {"projects", "certifications", "courses", "languages", "awards",
              "references", "interests", "publications", "activities", "volunteering"},
}
_HEADING_TO_SECTION = {h: sec for sec, hs in SECTION_HEADINGS.items() for h in hs}


def split_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.split("\n"):
        key = line.strip().rstrip(":").lower()
        if key in _HEADING_TO_SECTION:
            current = _HEADING_TO_SECTION[key]
            sections.setdefault(current, [])
            continue
        sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


# ---------- name ----------

def find_name(text: str) -> str | None:
    for line in text.split("\n")[:6]:
        line = line.strip()
        words = line.split()
        if not 2 <= len(words) <= 4 or re.search(r"[\d@:/]", line):
            continue
        if line.lower().rstrip(":") in _HEADING_TO_SECTION:
            continue
        if all(w.replace("-", "").replace("'", "").replace(".", "").isalpha() for w in words):
            return line
    return None


# ---------- experience ----------

_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH_RE = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_YEAR_RE = r"(?:19|20)\d{2}"
DATE_RANGE_RE = re.compile(
    rf"((?:{_MONTH_RE}\s+)?{_YEAR_RE})\s*(?:-|to)\s*((?:{_MONTH_RE}\s+)?{_YEAR_RE}|present|current|now)",
    re.IGNORECASE,
)


def _to_month_index(text: str, is_end: bool) -> int:
    """Convert 'Jan 2020', '2020' or 'Present' into a month count (year * 12 + month)."""
    text = text.strip().lower()
    if text in {"present", "current", "now"}:
        today = date.today()
        return today.year * 12 + today.month
    year = int(re.search(_YEAR_RE, text).group(0))
    month = 12 if is_end else 1
    for i, name in enumerate(_MONTHS, start=1):
        if text.startswith(name):
            month = i
            break
    return year * 12 + month


def _split_title_company(header: str) -> tuple[str, str]:
    header = header.strip(" |,-()")
    for sep in (" at ", " | ", " - ", ", "):
        if sep in header:
            title, company = header.split(sep, 1)
            return title.strip(), company.strip()
    return header, ""


def parse_experience(section: str) -> tuple[list[ExperienceItem], float]:
    lines = [l.strip() for l in section.split("\n")]
    date_idx = [i for i, l in enumerate(lines) if DATE_RANGE_RE.search(l)]
    items: list[ExperienceItem] = []
    intervals: list[tuple[int, int]] = []
    header_starts: list[int] = []
    headers: list[str] = []

    for i in date_idx:
        m = DATE_RANGE_RE.search(lines[i])
        header = (lines[i][: m.start()] + " " + lines[i][m.end():]).strip(" |,-()")
        start_line = i
        if not header and i > 0 and lines[i - 1]:  # date sits on its own line under the title
            header, start_line = lines[i - 1], i - 1
        header_starts.append(start_line)
        headers.append(header)

    for n, i in enumerate(date_idx):
        m = DATE_RANGE_RE.search(lines[i])
        end_line = header_starts[n + 1] if n + 1 < len(date_idx) else len(lines)
        desc = " ".join(l.lstrip("- ").strip() for l in lines[i + 1:end_line] if l)
        title, company = _split_title_company(headers[n])
        items.append(ExperienceItem(title=title, company=company, start=m.group(1),
                                    end=m.group(2), description=desc))
        start, end = _to_month_index(m.group(1), False), _to_month_index(m.group(2), True)
        if end >= start:
            intervals.append((start, end))

    # merge overlapping jobs so the same months are not counted twice
    intervals.sort()
    merged: list[list[int]] = []
    for s, e in intervals:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    months = sum(e - s for s, e in merged)
    return items, round(months / 12, 1)


# ---------- education ----------

_DEGREE_LINE_RE = re.compile(
    r"\b(bachelor|b\.?sc|bsc|b\.?eng|master|m\.?sc|msc|m\.?eng|mba|ph\.?d|diploma|faculty of)\b", re.I)
_INSTITUTION_RE = re.compile(r"\b(university|college|institute|academy|school)\b", re.I)


def parse_education(section: str) -> list[EducationItem]:
    lines = [l.strip() for l in section.split("\n") if l.strip()]
    items: list[EducationItem] = []
    for i, line in enumerate(lines):
        if not _DEGREE_LINE_RE.search(line):
            continue
        nearby = lines[i:i + 3]
        institution = next((l for l in nearby if _INSTITUTION_RE.search(l)), "")
        years = re.findall(_YEAR_RE, " ".join(nearby))
        items.append(EducationItem(degree=line, institution=institution,
                                   year=int(years[-1]) if years else None))
    return items


# ---------- main entry ----------

def parse_resume(source: str | Path | bytes, filename: str | None = None,
                 use_llm: bool = False) -> ParsedResume:
    """Parse a CV file (path or raw bytes) into a ParsedResume."""
    raw = extract_text(source, filename)
    text = clean_text(raw)
    if len(text) < 20:
        raise ResumeParseError("The file has no readable text (is it a scanned image?).")

    sections = split_sections(text)
    name = find_name(text)
    masked = mask_pii(text, name)

    experience, years = parse_experience(sections.get("experience", ""))
    education = parse_education(sections.get("education", ""))

    resume = ParsedResume(
        full_name=name,
        email=find_email(text),
        phone=find_phone(text),
        summary=mask_pii(sections.get("summary", ""), name),
        skills=extract_skills(text),
        experience=experience,
        education=education,
        total_experience_years=years,
        masked_text=masked,
    )

    if use_llm:
        try:
            from app.tools.llm_extractor import llm_extract

            extra = llm_extract(masked)
            resume.skills = extra.skills or resume.skills
            resume.experience = extra.experience or resume.experience
            resume.education = extra.education or resume.education
        except Exception as exc:  # the rule-based result is still valid
            logger.warning("LLM extraction failed, using rule-based result: %s", exc)
    return resume
