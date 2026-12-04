"""Parse PDF, DOCX or plain-text resumes into a validated structured profile."""

import io
import logging
import re
import zipfile
from datetime import date
from pathlib import Path

from app.schemas.resume import EducationItem, ExperienceItem, ParsedResume
from app.tools.text_cleaning import clean_text, find_email, find_phone, mask_pii
from app.tools.vocab import extract_skills

logger = logging.getLogger(__name__)
SUPPORTED = {".pdf", ".docx", ".txt"}
MAX_FILE_BYTES = 20 * 1024 * 1024


class ResumeParseError(Exception):
    """Raised when a CV cannot be read or contains too little text."""


def _read_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted or len(reader.pages) > 30:
        raise ValueError("encrypted PDF or page limit exceeded")
    pieces = []
    expanded = 0
    for page in reader.pages:
        streams = page.get_contents()
        if streams:
            expanded += len(streams.get_data())
            if expanded > MAX_FILE_BYTES:
                raise ValueError("expanded PDF exceeds limit")
        pieces.append(page.extract_text() or "")
    return "\n".join(pieces)


def _read_docx(data: bytes) -> str:
    from docx import Document

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        items = archive.infolist()
        if len(items) > 1000 or sum(item.file_size for item in items) > MAX_FILE_BYTES:
            raise ValueError("expanded DOCX exceeds limit")
        if "word/document.xml" not in archive.namelist():
            raise ValueError("missing Word document body")
    document = Document(io.BytesIO(data))
    lines = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            lines.append(" ".join(cell.text for cell in row.cells))
    return "\n".join(lines)


def extract_text(source: str | Path | bytes, filename: str | None = None) -> str:
    if isinstance(source, bytes):
        data, suffix = source, Path(filename or "").suffix.lower()
    else:
        path = Path(source)
        if not path.exists():
            raise ResumeParseError("Resume file was not found.")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ResumeParseError("Resume exceeds the configured size limit.")
        data, suffix = path.read_bytes(), path.suffix.lower()
    if len(data) > MAX_FILE_BYTES:
        raise ResumeParseError("Resume exceeds the configured size limit.")
    if suffix not in SUPPORTED:
        raise ResumeParseError(f"Unsupported file type '{suffix}'. Use PDF, DOCX or TXT.")
    try:
        if suffix == ".pdf":
            if not data.startswith(b"%PDF-"):
                raise ValueError("invalid PDF header")
            return _read_pdf(data)
        if suffix == ".docx":
            return _read_docx(data)
        return data.decode("utf-8", errors="strict")
    except Exception as exc:
        raise ResumeParseError("Resume could not be read. Upload a text-based PDF, DOCX or TXT file.") from exc


SECTION_HEADINGS = {
    "summary": {"summary", "profile", "professional summary", "objective", "about me"},
    "experience": {"experience", "work experience", "professional experience", "employment history", "work history", "internships"},
    "education": {"education", "academic background", "qualifications"},
    "skills": {"skills", "technical skills", "key skills", "core competencies", "technologies"},
    "other": {"projects", "certifications", "courses", "languages", "awards", "references", "interests", "publications", "activities", "volunteering"},
}
_HEADING_TO_SECTION = {heading: section for section, headings in SECTION_HEADINGS.items() for heading in headings}


def split_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.split("\n"):
        key = line.strip().rstrip(":").lower()
        if key in _HEADING_TO_SECTION:
            current = _HEADING_TO_SECTION[key]
            sections.setdefault(current, [])
        else:
            sections[current].append(line)
    return {key: "\n".join(lines).strip() for key, lines in sections.items()}


def find_name(text: str) -> str | None:
    for line in text.split("\n")[:6]:
        line = line.strip()
        words = line.split()
        if not 2 <= len(words) <= 4 or re.search(r"[\d@:/]", line):
            continue
        if line.lower().rstrip(":") in _HEADING_TO_SECTION:
            continue
        if all(word.replace("-", "").replace("'", "").replace(".", "").isalpha() for word in words):
            return line
    return None


_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH_RE = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_YEAR_RE = r"(?:19|20)\d{2}"
DATE_RANGE_RE = re.compile(rf"((?:{_MONTH_RE}\s+)?{_YEAR_RE})\s*(?:-|to)\s*((?:{_MONTH_RE}\s+)?{_YEAR_RE}|present|current|now)", re.I)


def _to_month_index(value: str, is_end: bool) -> int:
    value = value.strip().lower()
    if value in {"present", "current", "now"}:
        today = date.today()
        return today.year * 12 + today.month
    year_match = re.search(_YEAR_RE, value)
    if not year_match:
        return 0
    year = int(year_match.group(0))
    month = 12 if is_end else 1
    for index, name in enumerate(_MONTHS, start=1):
        if value.startswith(name):
            month = index
            break
    return year * 12 + month


def _split_title_company(header: str) -> tuple[str, str]:
    header = header.strip(" |,-()")
    for separator in (" at ", " | ", " - ", ", "):
        if separator in header:
            title, company = header.split(separator, 1)
            return title.strip(), company.strip()
    return header, ""


def parse_experience(section: str) -> tuple[list[ExperienceItem], float]:
    lines = [line.strip() for line in section.split("\n")]
    date_indices = [index for index, line in enumerate(lines) if DATE_RANGE_RE.search(line)]
    items: list[ExperienceItem] = []
    intervals: list[tuple[int, int]] = []
    header_starts: list[int] = []
    headers: list[str] = []
    for index in date_indices:
        match = DATE_RANGE_RE.search(lines[index])
        assert match is not None
        header = (lines[index][:match.start()] + " " + lines[index][match.end():]).strip(" |,-()")
        start_line = index
        if not header and index > 0 and lines[index - 1]:
            header, start_line = lines[index - 1], index - 1
        header_starts.append(start_line)
        headers.append(header)
    for number, index in enumerate(date_indices):
        match = DATE_RANGE_RE.search(lines[index])
        assert match is not None
        end_line = header_starts[number + 1] if number + 1 < len(date_indices) else len(lines)
        description = " ".join(line.lstrip("- ").strip() for line in lines[index + 1:end_line] if line)
        title, company = _split_title_company(headers[number])
        items.append(ExperienceItem(title=title, company=company, start=match.group(1), end=match.group(2), description=description))
        start, end = _to_month_index(match.group(1), False), _to_month_index(match.group(2), True)
        if end >= start:
            intervals.append((start, end))
    merged: list[list[int]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    months = sum(end - start for start, end in merged)
    return items, round(months / 12, 1)


_DEGREE_LINE_RE = re.compile(r"\b(bachelor|b\.?sc|bsc|b\.?eng|master|m\.?sc|msc|m\.?eng|mba|ph\.?d|diploma|faculty of)\b", re.I)
_INSTITUTION_RE = re.compile(r"\b(university|college|institute|academy|school)\b", re.I)


def parse_education(section: str) -> list[EducationItem]:
    lines = [line.strip() for line in section.split("\n") if line.strip()]
    items = []
    for index, line in enumerate(lines):
        if not _DEGREE_LINE_RE.search(line):
            continue
        nearby = lines[index:index + 3]
        institution = next((candidate for candidate in nearby if _INSTITUTION_RE.search(candidate)), "")
        years = re.findall(_YEAR_RE, " ".join(nearby))
        items.append(EducationItem(degree=line, institution=institution, year=int(years[-1]) if years else None))
    return items


def parse_resume(source: str | Path | bytes, filename: str | None = None, use_llm: bool = False) -> ParsedResume:
    raw = extract_text(source, filename)
    text = clean_text(raw)
    if len(text.split()) < 20:
        raise ResumeParseError("Resume has too little readable text. Add experience, education and skills.")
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
        except Exception as exc:
            logger.warning("Optional resume extraction failed (%s); using rule-based result", type(exc).__name__)
    return resume
