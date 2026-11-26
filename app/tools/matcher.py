"""match_resume_to_role: score a parsed CV against a job and explain the score."""

import math
import re
from collections import Counter

from app.schemas.match import Evidence, JobDescription, MatchResult
from app.schemas.resume import ParsedResume
from app.tools.vocab import DEGREE_LEVELS, canonical, degree_level, extract_skills

# Share of the final score. Components that do not apply to a job are dropped
# and the rest are rescaled, so a job without a years requirement is not punished.
WEIGHTS = {"skills": 0.55, "experience": 0.20, "education": 0.10, "text_similarity": 0.15}

STOPWORDS = {
    "the", "and", "for", "with", "you", "our", "are", "will", "have", "has", "that", "this",
    "from", "your", "who", "can", "all", "any", "but", "not", "use", "using", "work", "team",
    "role", "job", "able", "years", "year", "experience", "strong", "good", "skills",
}


def _tokens(text: str) -> Counter:
    words = re.findall(r"[a-z][a-z+#.]{2,}", text.lower())
    return Counter(w for w in words if w not in STOPWORDS)


def _cosine(a: Counter, b: Counter) -> float:
    common = set(a) & set(b)
    dot = sum(a[w] * b[w] for w in common)
    norm = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / norm if norm else 0.0


def _snippet(text: str, term: str, width: int = 160) -> str:
    """Return the CV line that mentions the term."""
    pattern = re.compile(r"(?<![\w+#.])" + re.escape(term) + r"(?![\w+#])", re.I)
    for line in text.split("\n"):
        if pattern.search(line):
            line = line.strip(" -")
            return line if len(line) <= width else line[:width].rstrip() + "..."
    return ""


def _min_years(job: JobDescription) -> float | None:
    if job.min_years_experience is not None:
        return job.min_years_experience
    m = re.search(r"(\d+)\s*\+?\s*years", job.description, re.I)
    return float(m.group(1)) if m else None


def _recommendation(score: float) -> str:
    if score >= 75:
        return "strong"
    if score >= 50:
        return "possible"
    return "weak"


def match_resume_to_role(resume: ParsedResume, job: JobDescription) -> MatchResult:
    # Only masked text is used, so names or contact details can never change the score.
    cv_text = resume.masked_text
    cv_skills = {canonical(s) for s in resume.skills}

    required = [canonical(s) for s in job.required_skills] or extract_skills(job.description)
    nice = [canonical(s) for s in job.nice_to_have_skills if canonical(s) not in required]

    matched_req = [s for s in required if s in cv_skills]
    missing_req = [s for s in required if s not in cv_skills]
    matched_nice = [s for s in nice if s in cv_skills]

    parts: dict[str, float] = {}
    reasons: list[str] = []
    evidence: list[Evidence] = []

    # skills
    if required or nice:
        req_cov = len(matched_req) / len(required) if required else 1.0
        nice_cov = len(matched_nice) / len(nice) if nice else req_cov
        parts["skills"] = 0.75 * req_cov + 0.25 * nice_cov
        if required:
            reasons.append(f"Matches {len(matched_req)} of {len(required)} required skills.")
        if missing_req:
            reasons.append("Missing required skills: " + ", ".join(missing_req) + ".")
        if matched_nice:
            reasons.append("Also has nice-to-have skills: " + ", ".join(matched_nice) + ".")
        for skill in matched_req + matched_nice:
            evidence.append(Evidence(criterion=f"skill: {skill}",
                                     cv_snippet=_snippet(cv_text, skill)))

    # experience
    need_years = _min_years(job)
    if need_years:
        parts["experience"] = min(resume.total_experience_years / need_years, 1.0)
        verdict = "meets" if resume.total_experience_years >= need_years else "is below"
        reasons.append(f"Has {resume.total_experience_years:g} years of experience, "
                       f"which {verdict} the {need_years:g} year(s) asked for.")
        if resume.experience:
            first = resume.experience[0]
            evidence.append(Evidence(
                criterion="experience",
                cv_snippet=f"{first.title} {first.company} ({first.start} - {first.end})".strip()))

    # education
    need_level = DEGREE_LEVELS.get((job.min_education_level or "").lower(), 0)
    if need_level:
        have = max((degree_level(e.degree) for e in resume.education), default=0)
        parts["education"] = min(have / need_level, 1.0)
        reasons.append("Education meets the requirement." if have >= need_level
                       else "Education is below the requirement.")
        if resume.education:
            evidence.append(Evidence(criterion="education", cv_snippet=resume.education[0].degree))

    # overall wording similarity between the CV and the job description
    sim = _cosine(_tokens(cv_text), _tokens(f"{job.title} {job.description}"))
    parts["text_similarity"] = min(sim * 2, 1.0)  # CV vs job text rarely goes above 0.5

    total_weight = sum(WEIGHTS[k] for k in parts)
    score = 100 * sum(WEIGHTS[k] * v for k, v in parts.items()) / total_weight

    return MatchResult(
        job_id=job.job_id,
        score=round(score, 1),
        recommendation=_recommendation(score),
        reasons=reasons,
        evidence=evidence,
        matched_skills=matched_req + matched_nice,
        missing_skills=missing_req,
        sub_scores={k: round(v, 3) for k, v in parts.items()},
    )
