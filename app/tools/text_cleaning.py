"""Text cleaning and PII masking."""

import re
import unicodedata

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL_RE = re.compile(r"(?:https?://|www\.)\S+|(?:linkedin|github)\.com/\S+", re.I)
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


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


def mask_pii(text: str, name: str | None = None) -> str:
    """Replace emails, phone numbers, links and the candidate's name with tags."""
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = URL_RE.sub("[LINK]", text)
    text = PHONE_CANDIDATE_RE.sub(lambda m: "[PHONE]" if _is_phone(m.group(0)) else m.group(0), text)
    if name:
        text = re.sub(re.escape(name), "[NAME]", text, flags=re.I)
        for part in name.split():
            if len(part) > 2:
                text = re.sub(rf"\b{re.escape(part)}\b", "[NAME]", text, flags=re.I)
    return text
