"""Optional LLM extraction. It only ever sees the PII-masked text."""

import json

from pydantic import BaseModel, Field

from app.schemas.resume import EducationItem, ExperienceItem

MODEL = "claude-sonnet-5-5"

PROMPT = """You extract structured data from a CV. Reply with JSON only, no extra text, in this shape:
{"skills": ["..."],
 "experience": [{"title": "", "company": "", "start": "", "end": "", "description": ""}],
 "education": [{"degree": "", "institution": "", "year": 2020}]}
Use only information that is written in the CV. Do not guess. Use [] when something is missing.

CV:
"""


class LLMExtraction(BaseModel):
    skills: list[str] = Field(default_factory=list)
    experience: list[ExperienceItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)


def llm_extract(masked_text: str) -> LLMExtraction:
    import anthropic  # pip install anthropic; needs ANTHROPIC_API_KEY in the environment

    client = anthropic.Anthropic()
    reply = client.messages.create(
        model=MODEL,
        max_tokens=2000,
        messages=[{"role": "user", "content": PROMPT + masked_text}],
    )
    raw = reply.content[0].text.strip().removeprefix("```json").removesuffix("```").strip()
    return LLMExtraction.model_validate(json.loads(raw))
