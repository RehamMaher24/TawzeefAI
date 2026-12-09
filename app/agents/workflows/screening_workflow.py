"""Candidate screening workflow: parse the CV, load the job, match them, decide, then book.

PLAN -> ACT -> OBSERVE -> DECIDE -> CONFIRM -> FINISH. Every tool is called through the Tool Gateway."""

import time
from typing import Any

from app.agents.config import settings as config
from app.agents.core.exceptions import InvalidResumeError, ToolValidationError
from app.agents.memory.memory_store import CandidateMemoryStore, default_memory
from app.agents.tools.adapters import match_result_to_team1_screening
from app.agents.tools.tool_gateway import execute_tool
from app.agents.workflows.common import HR_ROLES
from app.agents.workflows.scheduling_workflow import run_scheduling_workflow


def run_screening_workflow(payload: dict[str, Any], memory: CandidateMemoryStore | None = None) -> dict[str, Any]:
    mem = memory or default_memory
    trace: list[str] = []

    candidate_id = str(payload.get("candidate_id") or payload.get("user_id") or "anonymous")
    user_role = str(payload.get("user_role") or "candidate")
    job_id = str(payload.get("job_id") or "")
    resume_path = payload.get("resume_path")
    job_override = payload.get("job_data")
    application_id = payload.get("application_id")
    user_confirmed = bool(payload.get("user_confirmed", False))
    selected_slot_id = payload.get("selected_slot_id")
    offer_id = payload.get("offer_id")
    db = payload.get("db")
    token = payload.get("token")
    actor_id = str(payload.get("actor_id") or candidate_id)
    user_id = str(payload.get("user_id") or candidate_id)
    manual_baseline_seconds = payload.get("manual_baseline_seconds")

    # 1. PLAN
    plan = [
        "Parse candidate resume (Team 2)",
        "Retrieve target job description (Team 1)",
        "Match resume to role with explainable scoring (Team 2 + Adapter)",
        "Log audit event and update candidate memory",
        "Check confirmation and schedule interview if shortlisted",
    ]
    trace.append("PLAN: " + " -> ".join(plan))

    # 2. ACT — Parse CV
    start_time = time.perf_counter()
    trace.append("ACT: Parsing candidate resume")
    try:
        parsed_resume = execute_tool(
            "parse_resume", {"file_path": resume_path}, user_id, user_role
        )["data"]
    except (InvalidResumeError, ToolValidationError) as exc:
        trace.append(f"ERROR: InvalidResumeError - {exc}")
        mem.update(candidate_id, status="parsing_failed", job_id=job_id)
        mem.add_message(candidate_id, "assistant", f"Could not read CV: {exc}")
        execute_tool(
            "audit_log",
            {
                "event_type": "agent.resume_parse_failed",
                "details": {"candidate_id": candidate_id, "error": str(exc)},
                "actor_id": actor_id,
                "entity_type": "application",
                "entity_id": str(application_id or candidate_id),
                "db": db,
            },
            user_id,
            user_role,
        )
        return {
            "status": "FAILED",
            "reason": f"Could not read the CV file: {exc}. Please upload a valid PDF or DOCX file.",
            "trace": trace,
        }
    except Exception as exc:
        trace.append(f"ERROR: {type(exc).__name__} - {exc}")
        return {"status": "FAILED", "reason": f"Resume parser failed: {exc}", "trace": trace}

    # 2b. ACT — Retrieve Job Description
    trace.append(f"ACT: Retrieving job description for '{job_id}'")
    try:
        if isinstance(job_override, dict):
            job_data = job_override
        else:
            job_data = execute_tool(
                "retrieve_job", {"job_id": job_id, "db": db, "token": token}, user_id, user_role
            )["data"]
    except Exception as exc:
        trace.append(f"ERROR: Job retrieval failed - {exc}")
        return {"status": "FAILED", "reason": f"Could not load job details: {exc}", "trace": trace}

    # 2c. ACT — Match CV to Role
    trace.append("ACT: Matching resume to job description")
    try:
        match_result = execute_tool(
            "match_resume", {"parsed_resume": parsed_resume, "job": job_data}, user_id, user_role
        )["data"]
    except Exception as exc:
        trace.append(f"ERROR: Matching failed - {exc}")
        return {"status": "FAILED", "reason": f"Matching tool failed: {exc}", "trace": trace}

    duration_seconds = round(time.perf_counter() - start_time, 3)

    # 3. OBSERVE
    score = float(match_result.get("score", 0.0))
    recommendation = match_result.get("recommendation", "weak")
    shortlisted = score >= config.SHORTLIST_THRESHOLD
    trace.append(
        f"OBSERVE: Score = {score}/100 | Recommendation = {recommendation} | "
        f"Shortlisted = {shortlisted} | Duration = {duration_seconds}s"
    )

    team1_screening_payload = match_result_to_team1_screening(
        match_result,
        duration_seconds=duration_seconds,
        manual_baseline_seconds=manual_baseline_seconds,
    )

    saved_screening_id = None
    if db is not None and application_id and user_role in HR_ROLES:
        trace.append("ACT: Saving screening decision to Team 1 PostgreSQL via record_screening")
        from app.services.applications import record_screening

        decision = record_screening(
            db,
            actor_id=actor_id,
            application_id=application_id,
            **team1_screening_payload,
        )
        db.commit()
        saved_screening_id = decision.id
    else:
        execute_tool(
            "audit_log",
            {
                "event_type": "agent.screening_completed",
                "details": {
                    "candidate_id": candidate_id,
                    "job_id": job_data.get("id") or job_data.get("job_id"),
                    "score_normalized": team1_screening_payload["score"],
                    "recommendation": recommendation,
                    "duration_seconds": duration_seconds,
                },
                "actor_id": actor_id,
                "entity_type": "application",
                "entity_id": str(application_id or candidate_id),
                "db": db,
            },
            user_id,
            user_role,
        )

    # 4. DECIDE
    job_title = job_data.get("title", "Open Role")
    if not shortlisted:
        trace.append("DECIDE: Candidate score is below shortlist threshold")
        mem.update(
            candidate_id,
            status="screened",
            application_id=application_id,
            job_id=job_data.get("id") or job_data.get("job_id"),
            job_title=job_title,
            match_summary={
                "recommendation": recommendation,
                "matched_skills": match_result.get("matched_skills", []),
                "missing_skills": match_result.get("missing_skills", []),
            },
        )
        mem.add_message(candidate_id, "assistant", f"Application screened for {job_title}. Current status: screened.")

        response = {
            "status": "SCREENED_NOT_SHORTLISTED",
            "job_title": job_title,
            "recommendation": recommendation,
            "matched_skills": match_result.get("matched_skills", []),
            "missing_skills": match_result.get("missing_skills", []),
            "reasons": match_result.get("reasons", []),
            "duration_seconds": duration_seconds,
            "trace": trace,
        }
        if user_role in HR_ROLES:
            response["score"] = score
            response["team1_screening"] = team1_screening_payload
            response["screening_id"] = saved_screening_id
            response["evidence"] = match_result.get("evidence", [])
        return response

    trace.append("DECIDE: Candidate meets shortlist criteria")
    slots = execute_tool("get_available_slots", {"db": db, "token": token}, user_id, user_role)["data"]
    mem.update(
        candidate_id,
        status="shortlisted",
        application_id=application_id,
        job_id=job_data.get("id") or job_data.get("job_id"),
        job_title=job_title,
        available_slots=slots,
        match_summary={
            "recommendation": recommendation,
            "matched_skills": match_result.get("matched_skills", []),
            "missing_skills": match_result.get("missing_skills", []),
        },
    )

    # 5. CONFIRM
    if not user_confirmed or not selected_slot_id:
        trace.append("CONFIRM: Waiting for candidate to pick and confirm an interview slot")
        mem.add_message(
            candidate_id,
            "assistant",
            f"Great news! You were shortlisted for {job_title}. Please choose an interview slot.",
        )
        response = {
            "status": "AWAITING_CONFIRMATION",
            "reason": "Candidate is shortlisted. Select an interview slot and confirm to finish booking.",
            "job_title": job_title,
            "recommendation": recommendation,
            "matched_skills": match_result.get("matched_skills", []),
            "missing_skills": match_result.get("missing_skills", []),
            "reasons": match_result.get("reasons", []),
            "available_slots": slots,
            "duration_seconds": duration_seconds,
            "trace": trace,
        }
        if user_role in HR_ROLES:
            response["score"] = score
            response["team1_screening"] = team1_screening_payload
            response["screening_id"] = saved_screening_id
            response["evidence"] = match_result.get("evidence", [])
        return response

    # 6. FINISH
    trace.append(f"CONFIRM: Candidate confirmed slot {selected_slot_id}")
    booking_res = run_scheduling_workflow(
        {
            "candidate_id": candidate_id,
            "user_id": user_id,
            "user_role": user_role,
            "action": "book",
            "selected_slot_id": selected_slot_id,
            "offer_id": offer_id,
            "db": db,
            "token": token,
        },
        memory=mem,
    )
    trace.extend(booking_res.get("trace", []))
    booking_res["trace"] = trace
    if user_role in HR_ROLES:
        booking_res["score"] = score
        booking_res["team1_screening"] = team1_screening_payload
        booking_res["screening_id"] = saved_screening_id
    return booking_res
