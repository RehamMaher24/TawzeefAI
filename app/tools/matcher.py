"""Explainable 0–100 scoring against a validated job description."""

import math
import re
from collections import Counter

from app.schemas.match import Evidence, JobDescription, MatchResult
from app.schemas.resume import ParsedResume
from app.tools.vocab import DEGREE_LEVELS, canonical, degree_level, extract_skills

WEIGHTS = {"skills": 0.55, "experience": 0.20, "education": 0.10, "text_similarity": 0.15}
STOPWORDS = {
    "the", "and", "for", "with", "you", "our", "are", "will", "have", "has", "that", "this",
    "from", "your", "who", "can", "all", "any", "but", "not", "use", "using", "work", "team",
    "role", "job", "able", "years", "year", "experience", "strong", "good", "skills",
}


def _tokens(text: str) -> Counter:
    words = re.findall(r"[a-z][a-z+#.]{2,}", text.lower())
    return Counter(word for word in words if word not in STOPWORDS)


def _cosine(left: Counter, right: Counter) -> float:
    common = set(left) & set(right)
    dot = sum(left[word] * right[word] for word in common)
    norm = math.sqrt(sum(value * value for value in left.values())) * math.sqrt(sum(value * value for value in right.values()))
    return dot / norm if norm else 0.0


def _snippet(text: str, term: str, width: int = 160) -> str:
    pattern = re.compile(r"(?<![\w+#.])" + re.escape(term) + r"(?![\w+#])", re.I)
    for line in text.split("\n"):
        if pattern.search(line):
            line = line.strip(" -")
            return line if len(line) <= width else line[:width].rstrip() + "..."
    return ""


def _min_years(job: JobDescription) -> float | None:
    if job.min_years_experience is not None:
        return job.min_years_experience
    match = re.search(r"(\d+)\s*\+?\s*years", job.description, re.I)
    return float(match.group(1)) if match else None


def _recommendation(score: float) -> str:
    return "strong" if score >= 75 else "possible" if score >= 50 else "weak"


def match_resume_to_role(resume: ParsedResume, job: JobDescription) -> MatchResult:
    cv_text = resume.masked_text
    cv_skills = {canonical(skill) for skill in resume.skills}
    required = [canonical(skill) for skill in job.required_skills] or extract_skills(job.description)
    nice = [canonical(skill) for skill in job.nice_to_have_skills if canonical(skill) not in required]
    matched_required = [skill for skill in required if skill in cv_skills]
    missing_required = [skill for skill in required if skill not in matched_required]
    matched_nice = [skill for skill in nice if skill in cv_skills]
    parts: dict[str, float] = {}
    reasons: list[str] = []
    evidence: list[Evidence] = []
    if required or nice:
        required_coverage = len(matched_required) / len(required) if required else 1.0
        nice_coverage = len(matched_nice) / len(nice) if nice else required_coverage
        parts["skills"] = 0.75 * required_coverage + 0.25 * nice_coverage
        if required:
            reasons.append(f"Matches {len(matched_required)} of {len(required)} required skills.")
        if missing_required:
            reasons.append("Missing required skills: " + ", ".join(missing_required) + ".")
        if matched_nice:
            reasons.append("Also has nice-to-have skills: " + ", ".join(matched_nice) + ".")
        for skill in matched_required + matched_nice:
            evidence.append(Evidence(criterion=f"skill: {skill}", cv_snippet=_snippet(cv_text, skill)))
    needed_years = _min_years(job)
    if needed_years:
        parts["experience"] = min(resume.total_experience_years / needed_years, 1.0)
        verdict = "meets" if resume.total_experience_years >= needed_years else "is below"
        reasons.append(f"Has {resume.total_experience_years:g} years of experience, which {verdict} the {needed_years:g} year(s) asked for.")
        if resume.experience:
            experience = resume.experience[0]
            evidence.append(Evidence(criterion="experience", cv_snippet=f"{experience.title} {experience.company} ({experience.start} - {experience.end})".strip()))
    needed_education = DEGREE_LEVELS.get((job.min_education_level or "").lower(), 0)
    if needed_education:
        achieved_education = max((degree_level(item.degree) for item in resume.education), default=0)
        parts["education"] = min(achieved_education / needed_education, 1.0)
        reasons.append("Education meets the requirement." if achieved_education >= needed_education else "Education is below the requirement.")
        if resume.education:
            evidence.append(Evidence(criterion="education", cv_snippet=resume.education[0].degree))
    similarity = _cosine(_tokens(cv_text), _tokens(f"{job.title} {job.description}"))
    parts["text_similarity"] = min(similarity * 2, 1.0)
    total_weight = sum(WEIGHTS[key] for key in parts)
    score = 100 * sum(WEIGHTS[key] * value for key, value in parts.items()) / total_weight
    return MatchResult(
        job_id=job.job_id,
        score=round(score, 1),
        recommendation=_recommendation(score),
        reasons=reasons,
        evidence=evidence,
        matched_skills=matched_required + matched_nice,
        missing_skills=missing_required,
        sub_scores={key: round(value, 3) for key, value in parts.items()},
    )
