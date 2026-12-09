"""End-to-End Terminal Demo for Team 3 (Agent Orchestration & Integration).

Run directly with:
    python scripts/demo_agent.py
"""

import os

# Offline demo: no database or embedding model, so use the agent's built-in demo data.
# (Inside the API the agent uses the real Team 1 RAG and backend by default.)
for _flag in ("AGENT_USE_MOCK_RAG", "AGENT_USE_MOCK_SCHEDULING", "AGENT_USE_MOCK_BACKEND"):
    os.environ.setdefault(_flag, "true")

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agents.agent.agent_loop import run_task  # noqa: E402
from app.agents.core.idempotency import reset_booked_slots  # noqa: E402
from app.agents.memory.memory_store import default_memory  # noqa: E402

CV_PDF = str(ROOT / "evals" / "golden" / "cvs" / "cv_03_data_analyst.pdf")
JOB_JSON = json.loads((ROOT / "evals" / "golden" / "jobs" / "job_03_data_analyst.json").read_text(encoding="utf-8"))


def section(title: str) -> None:
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


def main() -> None:
    default_memory.clear()
    reset_booked_slots()

    section("1. Multi-Step Screening Workflow (Real PDF CV + Team 2 Matcher)")
    step1 = run_task(
        {
            "task_type": "candidate_screening",
            "candidate_id": "CAND-MARIAM",
            "user_id": "CAND-MARIAM",
            "user_role": "candidate",
            "job_id": JOB_JSON["job_id"],
            "job_data": JOB_JSON,
            "resume_path": CV_PDF,
            "user_confirmed": False,
        },
        
    )
    print("Status:", step1["status"])
    print("Recommendation:", step1.get("recommendation"))
    print("Matched Skills:", step1.get("matched_skills"))
    print("Missing Skills:", step1.get("missing_skills"))
    print("Available Slots:", [s["id"] for s in step1.get("available_slots", [])])

    section("2. Confirming Interview Slot (Memory Tracking)")
    step2 = run_task(
        {
            "task_type": "interview_scheduling",
            "candidate_id": "CAND-MARIAM",
            "user_id": "CAND-MARIAM",
            "user_role": "candidate",
            "action": "book",
            "selected_slot_id": "SLOT-101",
        },
        
    )
    print("Status:", step2["status"])
    print("Reason:", step2["reason"])

    section("3. Double-Booking Prevention Test")
    default_memory.update("CAND-OTHER", status="shortlisted")
    step3 = run_task(
        {
            "task_type": "interview_scheduling",
            "candidate_id": "CAND-OTHER",
            "user_id": "CAND-OTHER",
            "user_role": "candidate",
            "action": "book",
            "selected_slot_id": "SLOT-101",
        },
        
    )
    print("Status:", step3["status"])
    print("Reason:", step3["reason"])

    section("4. Candidate Status Query (Conversation Memory)")
    step4 = run_task(
        {
            "task_type": "auto",
            "message": "What is my application status?",
            "candidate_id": "CAND-MARIAM",
            "user_id": "CAND-MARIAM",
            "user_role": "candidate",
        },
        
    )
    print("Reply:", step4["message"])

    section("5. RBAC & Zero Data Leaks Verification")
    leak_policy = run_task(
        {
            "task_type": "policy_qa",
            "question": "What is the company leave policy?",
            "user_id": "CAND-MARIAM",
            "user_role": "candidate",
        },
        
    )
    print("Candidate asking HR Policy ->", leak_policy["status"], "|", leak_policy["answer"])

    leak_other = run_task(
        {
            "task_type": "candidate_status",
            "user_id": "CAND-MARIAM",
            "target_candidate_id": "CAND-OTHER",
            "user_role": "candidate",
        },
        
    )
    print("Candidate asking other candidate's status ->", leak_other["status"], "|", leak_other["reason"])

    emp_policy = run_task(
        {
            "task_type": "policy_qa",
            "question": "What is the company leave policy?",
            "user_id": "EMP-01",
            "user_role": "employee",
        },
        
    )
    print("Employee asking HR Policy ->", emp_policy["status"], "|", emp_policy["answer"])

    section("6. Malformed / Corrupted CV Error Handling")
    bad_cv = run_task(
        {
            "task_type": "candidate_screening",
            "candidate_id": "CAND-BAD",
            "user_id": "CAND-BAD",
            "user_role": "candidate",
            "job_id": "job_01",
            "resume_path": "corrupted_resume.exe",
        },
        
    )
    print("Status:", bad_cv["status"])
    print("Reason:", bad_cv["reason"])
    print("\nAll 6 Team 3 E2E demo scenarios completed cleanly!")


if __name__ == "__main__":
    main()
