"""Agent settings.

Set an environment variable to change a value without editing code, for example
AGENT_USE_MOCK_RAG=false to answer policy questions from the real Team 1 RAG.
"""

import os
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


PROJECT_DIR = Path(__file__).resolve().parents[3]

# SQLite file for the agent's conversation memory (.runtime/ is git-ignored and writable in Docker)
DATABASE_PATH = Path(os.getenv("AGENT_DATABASE_PATH", PROJECT_DIR / ".runtime" / "agent.db"))

AGENT_NAME = "TawzeefAI Recruitment Agent"

MAX_AGENT_STEPS = 5

MAX_RETRIES = int(os.getenv("AGENT_MAX_RETRIES", "3"))

RETRY_BASE_DELAY = float(os.getenv("AGENT_RETRY_DELAY", "0.2"))

DEBUG = _env_bool("AGENT_DEBUG", False)

# Feature flags: False (default) = the real Team 1 RAG/backend and Team 2 tools.
# Set an AGENT_USE_MOCK_* variable to true only for offline demos without a database.
USE_MOCK_AI = _env_bool("AGENT_USE_MOCK_AI", False)
USE_MOCK_RAG = _env_bool("AGENT_USE_MOCK_RAG", False)
USE_MOCK_SCHEDULING = _env_bool("AGENT_USE_MOCK_SCHEDULING", False)
USE_MOCK_BACKEND = _env_bool("AGENT_USE_MOCK_BACKEND", False)

# Team 1 FastAPI server, used when the agent runs outside the API process
TEAM1_API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")

# A candidate with a match score at or above this is shortlisted
SHORTLIST_THRESHOLD = float(os.getenv("AGENT_SHORTLIST_THRESHOLD", "60.0"))
