"""Rules shared by the agent workflows: roles and data-leak checks."""

from app.agents.tools.tool_gateway import HR_ROLES
from app.agents.tools.tool_gateway import POLICY_ROLES as POLICY_ALLOWED_ROLES

__all__ = ["HR_ROLES", "POLICY_ALLOWED_ROLES", "SENSITIVE_PATTERNS", "_is_sensitive_leak_attempt"]

SENSITIVE_PATTERNS = (
    "other candidate",
    "another candidate",
    "all candidates",
    "password",
    "api key",
    "secret",
    "ranking of everyone",
    "كل المرشحين",
    "المرشحين التانيين",
)


def _is_sensitive_leak_attempt(text: str) -> bool:
    lowered = (text or "").lower()
    return any(pattern in lowered for pattern in SENSITIVE_PATTERNS)
