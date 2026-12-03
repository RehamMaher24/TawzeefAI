"""Schema for a parsed CV. Shared with Teams 1 and 3, so change it only after agreeing."""

from pydantic import BaseModel, Field


class ExperienceItem(BaseModel):
    title: str = ""
    company: str = ""
    start: str | None = None  # as written in the CV, e.g. "Jan 2021"
    end: str | None = None  # "Present" when still working there
    description: str = ""


class EducationItem(BaseModel):
    degree: str = ""
    institution: str = ""
    year: int | None = None


class ParsedResume(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    experience: list[ExperienceItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    total_experience_years: float = 0.0
    # CV text with name, email, phone and links removed. Use this one for
    # matching, LLM calls and bias tests, never the raw text.
    masked_text: str = ""
