"""Agent exceptions."""


class AgentError(Exception):
    """Base error for agent failures."""


# Tool gateway errors

class ToolNotFoundError(AgentError):
    pass


class ToolValidationError(AgentError):
    pass


class AuthorizationError(AgentError):
    pass


# Tool and workflow errors

class ToolExecutionError(AgentError):
    """Raised when a tool fails even after retries."""


class InvalidResumeError(AgentError):
    """Raised when a CV file is missing, unreadable, or malformed."""


class DoubleBookingError(AgentError):
    """Raised when trying to book an interview slot that is already taken."""
