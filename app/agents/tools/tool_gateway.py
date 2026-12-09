"""Tool Gateway: the only way the agent calls a tool.

Every call is checked before it runs:
  1. the tool exists in TOOL_REGISTRY,
  2. its arguments match TOOL_SCHEMAS (names and types),
  3. the user is allowed to use it (authorize_tool).
"""

from app.agents.core.exceptions import (
    AuthorizationError,
    ToolNotFoundError,
    ToolValidationError,
)
from app.agents.core.tracing import call_audit_log
from app.agents.tools.cv_tool import call_match_resume, call_parse_resume
from app.agents.tools.hr_tool import call_book_slot, call_get_available_slots, call_retrieve_job
from app.agents.tools.rag_tool import call_retrieve_policy

TOOL_REGISTRY = {
    "parse_resume": call_parse_resume,  # Team 2
    "match_resume": call_match_resume,  # Team 2
    "retrieve_job": call_retrieve_job,  # Team 1
    "retrieve_policy": call_retrieve_policy,  # Team 1 RAG
    "get_available_slots": call_get_available_slots,  # Team 1
    "book_slot": call_book_slot,  # Team 1
    "audit_log": call_audit_log,  # Team 1
}

# Required arguments of each tool and their types
TOOL_SCHEMAS = {
    "parse_resume": {"file_path": str},
    "match_resume": {"parsed_resume": dict, "job": dict},
    "retrieve_job": {"job_id": str},
    "retrieve_policy": {"question": str},
    "get_available_slots": {},
    "book_slot": {"slot_id": str, "candidate_id": str},
    "audit_log": {"event_type": str, "details": dict},
}

# Extra arguments any tool may receive: the database session, the API token and
# the optional fields of book_slot / audit_log
OPTIONAL_ARGUMENTS = {"db", "token", "offer_id", "actor_id", "entity_type", "entity_id"}

HR_ROLES = {"hr_recruiter", "hr_manager"}
POLICY_ROLES = {"employee", *HR_ROLES}


def validate_arguments(tool_name, arguments):
    if not isinstance(arguments, dict):
        raise ToolValidationError("Arguments must be a dictionary")

    schema = TOOL_SCHEMAS[tool_name]

    missing = set(schema) - set(arguments)
    unexpected = set(arguments) - set(schema) - OPTIONAL_ARGUMENTS

    if missing or unexpected:
        raise ToolValidationError("Missing or unexpected arguments")

    for key, expected_type in schema.items():
        value = arguments[key]

        if not isinstance(value, expected_type):
            raise ToolValidationError(f"{key} must be {expected_type.__name__}")

        if isinstance(value, str) and not value.strip():
            raise ToolValidationError(f"{key} cannot be empty")


def authorize_tool(tool_name, arguments, user_id, user_role):
    if not isinstance(user_id, str) or not user_id.strip():
        raise AuthorizationError("Authenticated user is required")

    if tool_name == "retrieve_policy" and user_role not in POLICY_ROLES:
        raise AuthorizationError("HR policies are for employees and HR staff only")

    if tool_name == "book_slot" and user_role not in HR_ROLES:
        if arguments["candidate_id"] != user_id:
            raise AuthorizationError("Booking for another candidate is denied")


def execute_tool(tool_name, arguments, user_id, user_role="candidate"):
    if tool_name not in TOOL_REGISTRY:
        raise ToolNotFoundError(f"Unknown tool: {tool_name}")

    validate_arguments(tool_name, arguments)
    authorize_tool(tool_name, arguments, user_id, user_role)

    tool_function = TOOL_REGISTRY[tool_name]
    result = tool_function(**arguments)

    return {
        "status": "success",
        "tool": tool_name,
        "data": result,
    }
