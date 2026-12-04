"""Structured resume schema shared by the optional tools package."""

from pydantic import BaseModel, Field


class ExperienceItem(BaseModel):
    title: str = ""
    company: str = ""
    start: str | None = None
    end: str | None = None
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
    total_experience_years: float = Field(default=0, ge=0, le=80)
    masked_text: str = ""
