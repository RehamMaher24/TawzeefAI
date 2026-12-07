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


# --- Arabic support ---------------------------------------------------------------------------
# CVs and job posts may be written in Arabic. Arabic skill names map to the same canonical English
# names, so matching works across languages. Text is normalised first (no diacritics, one form of
# alef, ya and ta marbuta), and the common one-letter prefixes (و ب ل ف ك) and "ال" are allowed.
_AR_NOISE = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u0640]")  # diacritics and tatweel
_AR_LETTERS = "\u0621-\u064a"


def normalize_arabic(text: str) -> str:
    text = _AR_NOISE.sub("", text)
    text = re.sub("[\u0622\u0623\u0625]", "\u0627", text)  # alef forms -> alef
    return text.replace("\u0649", "\u064a").replace("\u0629", "\u0647")  # alef maqsura -> ya, ta marbuta -> ha


_ARABIC_SKILLS_RAW = {
    "بايثون": "python", "بيثون": "python", "جافا سكريبت": "javascript", "جافاسكريبت": "javascript",
    "تايب سكريبت": "typescript", "جافا": "java", "سي شارب": "c#", "بي اتش بي": "php",
    "اس كيو ال": "sql", "إس كيو إل": "sql", "ماي اس كيو ال": "mysql", "بوستجرس": "postgresql",
    "بوستجريس": "postgresql", "مونجو": "mongodb", "ريدس": "redis", "رياكت": "react",
    "أنجولار": "angular", "فلاسك": "flask", "دجانجو": "django", "بانداس": "pandas",
    "نمباي": "numpy", "تنسورفلو": "tensorflow", "باي تورش": "pytorch", "كيراس": "keras",
    "تعلم الآلة": "machine learning", "التعلم الآلي": "machine learning",
    "التعلم العميق": "deep learning", "تعلم عميق": "deep learning",
    "معالجة اللغة الطبيعية": "nlp", "معالجة اللغات الطبيعية": "nlp",
    "الرؤية الحاسوبية": "computer vision", "رؤية الحاسوب": "computer vision",
    "تحليل البيانات": "data analysis", "علم البيانات": "data science",
    "تصور البيانات": "data visualization", "عرض البيانات": "data visualization",
    "هندسة الميزات": "feature engineering", "استرجاع المعلومات": "information retrieval",
    "إكسل": "excel", "اكسل": "excel", "باور بي آي": "power bi", "باور بي اي": "power bi",
    "تابلو": "tableau", "الإحصاء": "statistics", "احصاء": "statistics",
    "دوكر": "docker", "كوبرنيتس": "kubernetes", "جيت هاب": "github", "جيت": "git",
    "لينكس": "linux", "اجايل": "agile", "سكرم": "scrum",
}
ARABIC_SKILLS = {normalize_arabic(k): v for k, v in _ARABIC_SKILLS_RAW.items()}
_AR_TERMS = sorted(ARABIC_SKILLS, key=len, reverse=True)
_AR_SKILL_RE = re.compile(
    rf"(?<![{_AR_LETTERS}])(?:[\u0648\u0628\u0644\u0641\u0643]?(?:\u0627\u0644)?)("
    + "|".join(re.escape(t) for t in _AR_TERMS) + rf")(?![{_AR_LETTERS}])"
)
_HAS_ARABIC = re.compile(f"[{_AR_LETTERS}]")


def canonical(skill: str) -> str:
    s = skill.strip().lower()
    s = ALIASES.get(s, s)
    return ARABIC_SKILLS.get(normalize_arabic(s), s)


def extract_skills(text: str) -> list[str]:
    """Return the skills found in text, canonical names, in order of first appearance.
    Arabic skill names are recognised too and mapped to the same canonical English names."""
    hits = [(m.start(), canonical(m.group(1))) for m in _SKILL_RE.finditer(text)]
    if _HAS_ARABIC.search(text):
        hits += [(m.start(), ARABIC_SKILLS[m.group(1)])
                 for m in _AR_SKILL_RE.finditer(normalize_arabic(text))]
    found: list[str] = []
    for _, name in sorted(hits, key=lambda h: h[0]):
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
