"""Planner: decides which workflow handles a user request.

The plan is a list of steps for the agent loop. Each step names a workflow and its arguments;
the workflow then calls the tools it needs through the Tool Gateway.
"""

WORKFLOW_NAMES = (
    "candidate_screening",
    "interview_scheduling",
    "policy_qa",
    "candidate_status",
)

SCHEDULING_WORDS = ("slot", "schedule", "interview", "book", "موعد", "مقابلة", "احجز")
POLICY_WORDS = ("policy", "leave", "vacation", "remote", "holiday", "إجازة", "اجازة", "سياسة")
STATUS_WORDS = ("status", "application", "my request", "حالة", "طلبي", "النتيجة")
SCREENING_WORDS = ("screen", "cv", "resume", "apply", "قدم", "سيرة")


MAX_PLAN_STEPS = 3

# Intent keywords in priority order (used for the single-task default)
INTENT_WORDS = (
    ("interview_scheduling", SCHEDULING_WORDS),
    ("policy_qa", POLICY_WORDS),
    ("candidate_status", STATUS_WORDS),
    ("candidate_screening", SCREENING_WORDS),
)


def detect_task_types(user_input, context=None):
    """Return every workflow the request needs, in the order the user asked for them.

    "What is my status and book an interview?" -> ["candidate_status", "interview_scheduling"].
    A request with a CV and a job always starts with screening.
    """

    context = context or {}

    text = (user_input or "").lower().strip()

    found = []

    if context.get("resume_path") and context.get("job_id"):

        found.append((-1, "candidate_screening"))

    for workflow, words in INTENT_WORDS:

        positions = [text.find(word) for word in words if word in text]

        if positions:

            found.append((min(positions), workflow))

    ordered = []

    for _, workflow in sorted(found, key=lambda item: item[0]):

        if workflow not in ordered:

            ordered.append(workflow)

    return ordered[:MAX_PLAN_STEPS] or ["candidate_status"]


def detect_task_type(user_input, context=None):
    """The single most likely workflow (kept for callers that need exactly one)."""

    context = context or {}

    text = (user_input or "").lower().strip()

    if context.get("resume_path") and context.get("job_id"):

        return "candidate_screening"

    for workflow, words in INTENT_WORDS:

        if any(word in text for word in words):

            return workflow

    return "candidate_status"


def create_plan(user_input, user_id, task_type="auto", context=None):
    """Build the list of steps for the agent loop (one step per workflow)."""

    if task_type == "auto":

        task_types = detect_task_types(user_input, context)

    else:

        task_types = [task_type]

    for name in task_types:

        if name not in WORKFLOW_NAMES:

            raise ValueError(f"No agent workflow registered for '{name}'.")

    return [
        {
            "workflow": name,
            "arguments": {
                "user_id": user_id,
                "message": user_input
            }
        }
        for name in task_types
    ]
