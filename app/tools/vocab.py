"""Skill vocabulary and degree levels used by both the CV parser and the matcher."""

import re

SKILLS = {
    "python", "java", "javascript", "typescript", "c++", "c#", "sql", "kotlin", "swift",
    "php", "ruby", "scala", "matlab", "bash", "html", "css", "react", "angular", "vue",
    "node.js", "django", "flask", "fastapi", "spring", "spring boot", ".net", "streamlit",
    "pandas", "numpy", "scikit-learn", "tensorflow", "pytorch", "keras", "opencv", "spacy",
    "nltk", "hugging face", "langchain", "langgraph", "machine learning", "deep learning",
    "nlp", "computer vision", "reinforcement learning", "data analysis", "data science",
    "data visualization", "feature engineering", "rag", "llm", "prompt engineering",
    "mysql", "postgresql", "mongodb", "sqlite", "redis", "elasticsearch", "docker",
    "kubernetes", "git", "github", "linux", "aws", "azure", "gcp", "ci/cd", "rest api",
    "pytest", "unit testing", "agile", "scrum", "power bi", "tableau", "android",
    "excel", "statistics","firebase", "figma", "bioinformatics", "information retrieval", "explainable ai",
}

ALIASES = {
    "js": "javascript",
    "ts": "typescript",
    "nodejs": "node.js",
    "node": "node.js",
    "postgres": "postgresql",
    "sklearn": "scikit-learn",
    "k8s": "kubernetes",
    "ml": "machine learning",
    "dl": "deep learning",
    "natural language processing": "nlp",
    "restful api": "rest api",
    "restful apis": "rest api",
    "rest apis": "rest api",
    "huggingface": "hugging face",
    "xai": "explainable ai",
    "large language models": "llm",
    "large language model": "llm",
    "llms": "llm",
}

_TERMS = sorted({*SKILLS, *ALIASES}, key=len, reverse=True)
_SKILL_RE = re.compile(
    r"(?<![\w+#.])(" + "|".join(re.escape(t) for t in _TERMS) + r")(?![\w+#])",
    re.IGNORECASE,
)


def canonical(skill: str) -> str:
    s = skill.strip().lower()
    return ALIASES.get(s, s)


def extract_skills(text: str) -> list[str]:
    """Return the skills found in text, canonical names, in order of first appearance."""
    found: list[str] = []
    for m in _SKILL_RE.finditer(text):
        name = canonical(m.group(1))
        if name and name not in found:
            found.append(name)
    return found


DEGREE_LEVELS = {"diploma": 1, "bachelor": 2, "master": 3, "phd": 4}

_DEGREE_PATTERNS = [
    (4, re.compile(r"\b(ph\.?d|doctorate|doctor of)\b", re.I)),
    (3, re.compile(r"\b(master|m\.?sc|msc|m\.?eng|mba)\b", re.I)),
    (2, re.compile(r"\b(bachelor|b\.?sc|bsc|b\.?eng|b\.?a\.?|faculty of)\b", re.I)),
    (1, re.compile(r"\b(diploma|associate)\b", re.I)),
]


def degree_level(text: str) -> int:
    """0 = no degree found, 1 = diploma, 2 = bachelor, 3 = master, 4 = phd."""
    for level, pattern in _DEGREE_PATTERNS:
        if pattern.search(text):
            return level
    return 0
