"""Dict-in / dict-out versions of the tools, for Team 3's LangGraph agent."""

from typing import Any

from app.schemas.match import JobDescription
from app.schemas.resume import ParsedResume
from app.tools.matcher import match_resume_to_role
from app.tools.resume_parser import ResumeParseError, parse_resume


def parse_resume_tool(file_path: str) -> dict[str, Any]:
    """Input: path to a CV file. Output: ParsedResume as a dict, or {"error": "..."}."""
    try:
        return parse_resume(file_path).model_dump()
    except ResumeParseError as exc:
        return {"error": str(exc)}


def match_resume_to_role_tool(resume: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    """Input: ParsedResume dict and JobDescription dict. Output: MatchResult as a dict."""
    try:
        result = match_resume_to_role(ParsedResume(**resume), JobDescription(**job))
        return result.model_dump()
    except ValueError as exc:  # pydantic validation errors
        return {"error": str(exc)}


TOOLS = {
    "parse_resume": parse_resume_tool,
    "match_resume_to_role": match_resume_to_role_tool,
}
