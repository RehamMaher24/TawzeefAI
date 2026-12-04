"""Text cleaning and PII masking."""

import re
import unicodedata

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL_RE = re.compile(r"(?:https?://|www\.)\S+|(?:linkedin|github)\.com/\S+", re.I)
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")

# Lines that state personal details a hiring score must not depend on. The label must start the line
# and be followed by ":" or "|", or by a dash with spaces around it ("Gender - Female"), so lines such as
# "Gender equality research", "Age verification" or "Nationality-based routing rules" are kept.
_PERSONAL_LABELS = (
    r"(?:gender|sex|nationality|citizenship|date of birth|birth ?date|dob|d\.o\.b\.?|place of birth|"
    r"age|marital status|religion|military status|military service|national id|id number|"
    r"passport(?: number| no\.?)?)"
)
PERSONAL_LINE_RE = re.compile(
    rf"^[ \t\-*\u2022]*{_PERSONAL_LABELS}(?:[ \t]*[:|]|[ \t]+[-\u2013\u2014][ \t])[^\n]*$", re.I | re.M
)
PERSONAL_HEADING_RE = re.compile(
    r"^[ \t]*personal[ \t]+(?:information|details|data|info)[ \t]*:?[ \t]*$", re.I | re.M
)


def clean_text(text: str) -> str:
    """Normalize unicode, bullets, dashes and whitespace."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[\u2022\u25cf\u25aa\u2023\u25e6\u2043]", "-", text)
    text = re.sub(r"[\u2013\u2014\u2212]", "-", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def find_email(text: str) -> str | None:
    m = EMAIL_RE.search(text)
    return m.group(0) if m else None


def _is_phone(candidate: str) -> bool:
    digits = re.sub(r"\D", "", candidate)
    return 9 <= len(digits) <= 15


def find_phone(text: str) -> str | None:
    for m in PHONE_CANDIDATE_RE.finditer(text):
        if _is_phone(m.group(0)):
            return m.group(0).strip()
    return None


def remove_personal_details(text: str) -> str:
    """Drop lines that state gender, nationality, age, date of birth, marital status, religion
    and similar details, plus a bare "Personal information" heading."""
    text = PERSONAL_LINE_RE.sub("", text)
    text = PERSONAL_HEADING_RE.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def mask_pii(text: str, name: str | None = None) -> str:
    """Replace emails, phone numbers, links and the candidate's name with tags, and drop
    personal-details lines (gender, nationality, age, marital status, ...)."""
    text = remove_personal_details(text)
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = URL_RE.sub("[LINK]", text)
    text = PHONE_CANDIDATE_RE.sub(lambda m: "[PHONE]" if _is_phone(m.group(0)) else m.group(0), text)
    if name:
        text = re.sub(re.escape(name), "[NAME]", text, flags=re.I)
        for part in name.split():
            if len(part) > 2:
                text = re.sub(rf"\b{re.escape(part)}\b", "[NAME]", text, flags=re.I)
    return text
