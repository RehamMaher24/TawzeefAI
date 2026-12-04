"""Typed inputs and outputs for matching a resume to a job description."""

from pydantic import BaseModel, Field


class JobDescription(BaseModel):
    job_id: str
    title: str
    description: str = ""
    required_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    min_years_experience: float | None = Field(default=None, ge=0)
    min_education_level: str | None = None


class Evidence(BaseModel):
    criterion: str
    cv_snippet: str


class MatchResult(BaseModel):
    job_id: str
    score: float = Field(ge=0, le=100)
    recommendation: str
    reasons: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    sub_scores: dict[str, float] = Field(default_factory=dict)
