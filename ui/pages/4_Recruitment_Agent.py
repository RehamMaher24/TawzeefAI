"""TawzeefAI Recruitment Assistant — conversational interface for candidates, employees, and HR."""

from __future__ import annotations

from datetime import datetime, timezone

import streamlit as st

from ui.recruitment_client import RecruitmentClient
from ui.session import HR_ROLES, current_user

HISTORY_KEY = "agent_messages"

STATUS_LABELS = {
    "applied": "Applied",
    "parsing_failed": "Action Required",
    "screened": "Screened",
    "shortlisted": "Shortlisted",
    "awaiting_candidate_response": "Interview Invitation Sent",
    "interview_scheduled": "Interview Scheduled",
    "interviewed": "Interview Completed",
    "offered": "Offer Extended",
    "hired": "Hired",
    "rejected": "Not Selected",
    "withdrawn": "Withdrawn",
}

OUTCOME_LABELS = {
    "SUCCESS": "Request completed.",
    "SLOTS_AVAILABLE": "Here are the available interview slots:",
    "AWAITING_CONFIRMATION": "Your application has been shortlisted. Please choose an interview slot.",
    "SCREENED_NOT_SHORTLISTED": "Your application has been screened.",
    "INTERVIEW_SCHEDULED": "Your interview has been confirmed.",
    "BOOKING_CONFLICT": "That time slot was just taken. Please pick another available time.",
    "UNAUTHORIZED": "This action is not available for your account role.",
    "RESTRICTED": "This information is restricted to authorized HR staff.",
    "NOT_FOUND": "No matching information was found in the approved documents.",
    "FAILED": "Unable to complete this request right now. Please try again.",
}


def _format_dt(value: str | None) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        parsed = parsed.astimezone(timezone.utc)
        return parsed.strftime("%b %d, %Y · %I:%M %p UTC").replace(" 0", " ")
    except ValueError:
        return value


def _summary(result: dict) -> str:
    for key in ("answer", "message", "reason"):
        if result.get(key):
            return str(result[key])
    return OUTCOME_LABELS.get(result.get("status", ""), "Request completed.")


def _render_result(result: dict) -> None:
    status = result.get("status", "")
    text = _summary(result)
    if status in {"UNAUTHORIZED", "RESTRICTED"}:
        st.warning(text)
    elif status in {"FAILED", "BOOKING_CONFLICT"}:
        st.error(text)
    else:
        st.markdown(text)

    if result.get("available_slots"):
        st.caption("Available interview slots")
        st.dataframe(
            [
                {
                    "Starts": _format_dt(s.get("starts_at")),
                    "Ends": _format_dt(s.get("ends_at")),
                }
                for s in result["available_slots"]
            ],
            use_container_width=True,
            hide_index=True,
        )

    if result.get("sources"):
        with st.expander(f"Sources ({len(result['sources'])})"):
            for source in result["sources"]:
                title = source.get("title", "Policy Document")
                section = source.get("section", "")
                st.markdown(f"**{title}**" + (f" · {section}" if section else ""))
                if source.get("text"):
                    st.caption(source["text"][:400])

    if result.get("matched_skills") or result.get("missing_skills"):
        if result.get("matched_skills"):
            st.caption("Matched skills: " + ", ".join(result["matched_skills"]))
        if result.get("missing_skills"):
            st.caption("Missing skills: " + ", ".join(result["missing_skills"]))


def main() -> None:
    user = current_user()
    if user is None:
        st.title("Recruitment Assistant")
        st.info("Sign in from the TawzeefAI home page to use the assistant.")
        return

    st.title("Recruitment Assistant")
    if user.role == "candidate":
        st.caption("Check your application status and view upcoming interview availability.")
        placeholder = "Ask about your application status or available interview times..."
    elif user.role in HR_ROLES:
        st.caption("Ask about HR policies, interview availability, or recruitment workflows.")
        placeholder = "Ask an HR policy question or check interview slot availability..."
    else:
        st.caption("Ask about company HR policies, leave, benefits, or remote work.")
        placeholder = "Ask an HR policy question..."

    api = RecruitmentClient(st.session_state["access_token"])
    history = st.session_state.setdefault(HISTORY_KEY, [])

    with st.sidebar:
        if user.role == "candidate":
            try:
                memory = api.get("/agent/memory/me")
                st.divider()
                st.subheader("Application Summary")
                raw_status = memory.get("status") or "applied"
                friendly = STATUS_LABELS.get(raw_status, raw_status.replace("_", " ").title())
                st.write(f"**Status:** {friendly}")
                if memory.get("job_title"):
                    st.write(f"**Position:** {memory['job_title']}")
                if memory.get("booked_slot"):
                    st.write(f"**Interview:** {_format_dt(memory['booked_slot'].get('starts_at'))}")
            except (RuntimeError, OSError):
                st.caption("Application summary is temporarily unavailable.")

        if history and st.button("Clear conversation", key="clear_agent_chat", use_container_width=True):
            st.session_state[HISTORY_KEY] = []
            st.rerun()

    for item in history:
        with st.chat_message(item["role"]):
            if item["role"] == "assistant":
                for step in item["results"]:
                    _render_result(step)
            else:
                st.markdown(item["text"])

    prompt = st.chat_input(placeholder)
    if not prompt:
        return
    history.append({"role": "user", "text": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        try:
            result = api.post("/agent/run", {"message": prompt})
        except (RuntimeError, OSError) as exc:
            result = {"status": "FAILED", "reason": f"The assistant is currently unavailable: {exc}"}
        steps = result.get("steps") or [result]
        for step in steps:
            _render_result(step)
    history.append({"role": "assistant", "results": steps})


main()
