"""Agent loop: memory -> plan -> run each step -> save memory -> result."""

from app.agents.agent.planner import create_plan
from app.agents.config.settings import DEBUG, MAX_AGENT_STEPS
from app.agents.memory.memory_store import (
    default_memory,
    initialize_database,
    retrieve_memories,
    save_memory,
)
from app.agents.workflows import (
    run_policy_workflow,
    run_scheduling_workflow,
    run_screening_workflow,
    run_status_workflow,
)

WORKFLOW_REGISTRY = {
    "candidate_screening": run_screening_workflow,
    "interview_scheduling": run_scheduling_workflow,
    "policy_qa": run_policy_workflow,
    "candidate_status": run_status_workflow,
}


def _log(title, value=None):

    if DEBUG:

        print(f"\n[{title}]")

        if value is not None:

            print(value)


def run_agent(user_input, user_id, *, user_role="candidate", task_type="auto", memory=None, **context):

    _log("AGENT STARTED")

    initialize_database()

    # 1. Retrieve previous memories

    memories = retrieve_memories(user_id)

    _log("MEMORY RETRIEVED", memories)

    # 2. Generate execution plan

    plan = create_plan(user_input, user_id, task_type, context)

    _log("PLAN GENERATED", plan)

    # 3. Initialize execution state

    observations = []

    steps = 0

    # 4. Execute planned steps

    for step in plan:

        # Check execution limit

        if steps >= MAX_AGENT_STEPS:

            return {
                "status": "max_steps_reached",
                "observations": observations
            }

        steps += 1

        workflow_name = step["workflow"]

        _log(f"STEP {steps}", f"Running workflow: {workflow_name}")

        workflow_input = {
            "candidate_id": user_id,
            "user_role": user_role,
            "question": user_input,
            **context,
            **step["arguments"],
        }

        try:

            # The workflow calls its tools through the Tool Gateway

            result = WORKFLOW_REGISTRY[workflow_name](
                workflow_input,
                memory=memory or default_memory
            )

            observations.append(result)

            _log("OBSERVATION", result)

        except Exception as error:

            return {
                "status": "failed",
                "error": str(error),
                "observations": observations
            }

    # 5. Save episodic memory

    if user_input:

        save_memory(
            user_id,
            "episodic",
            user_input
        )

    # 6. Return final execution result

    return {
        "status": "success",
        "steps": steps,
        "plan": [step["workflow"] for step in plan],
        "observations": observations,
        "result": observations[-1]
    }


def run_task(task, *, memory=None):
    """Run one task given as a dict (task_type, user_id, user_role, ...) and return the workflow result."""

    context = dict(task)

    user_input = context.pop("message", "") or context.get("question", "")

    user_id = str(context.pop("user_id", None) or context.get("candidate_id") or "anonymous")

    output = run_agent(
        user_input,
        user_id,
        user_role=context.pop("user_role", "candidate"),
        task_type=context.pop("task_type", "auto"),
        memory=memory,
        **context
    )

    if output["status"] != "success":

        raise RuntimeError(output.get("error") or output["status"])

    return output["result"]
