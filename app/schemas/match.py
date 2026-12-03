"""Schemas for a job description and the match result. Shared with Teams 1 and 3."""

from pydantic import BaseModel, Field


class JobDescription(BaseModel):
    job_id: str
    title: str
    description: str = ""
    required_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    min_years_experience: float | None = None
    min_education_level: str | None = None  # diploma, bachelor, master or phd


class Evidence(BaseModel):
    criterion: str  # what was checked, e.g. "skill: python"
    cv_snippet: str  # the part of the CV that supports it


class MatchResult(BaseModel):
    job_id: str
    score: float = Field(ge=0, le=100)
    recommendation: str  # "strong", "possible" or "weak"
    reasons: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    sub_scores: dict[str, float] = Field(default_factory=dict)
