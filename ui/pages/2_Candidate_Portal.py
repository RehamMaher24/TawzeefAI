"""Candidate workspace for job applications and interview offers."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import streamlit as st

from ui.api_client import AuthenticatedUser
from ui.recruitment_client import RecruitmentClient
from ui.session import current_user


def _parse_utc_datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _format_utc_datetime(value: object) -> str | None:
    parsed = _parse_utc_datetime(value)
    if parsed is None:
        return None
    date = parsed.strftime("%A, %B %d, %Y").replace(" 0", " ")
    time = parsed.strftime("%I:%M %p").lstrip("0")
    return f"{date} · {time} UTC"


def _format_interview_schedule(offer: dict) -> str | None:
    starts_at = _parse_utc_datetime(offer.get("starts_at"))
    ends_at = _parse_utc_datetime(offer.get("ends_at"))
    if starts_at is None or ends_at is None or ends_at <= starts_at:
        return None

    start_time = starts_at.strftime("%I:%M %p").lstrip("0")
    end_time = ends_at.strftime("%I:%M %p").lstrip("0")
    if starts_at.date() == ends_at.date():
        date = starts_at.strftime("%A, %B %d, %Y").replace(" 0", " ")
        return f"{date} · {start_time}–{end_time} UTC"

    start = _format_utc_datetime(offer.get("starts_at"))
    end = _format_utc_datetime(offer.get("ends_at"))
    return f"{start} – {end}" if start and end else None


def _render_jobs(api: RecruitmentClient, jobs: list[dict]) -> None:
    if not jobs:
        st.info("There are no open roles at the moment.")
        return

    role = st.selectbox(
        "Open role",
        jobs,
        format_func=lambda item: item["title"],
        index=None,
        key="candidate_role",
    )
    if role is None:
        return

    st.subheader(role["title"])
    st.write(role.get("description", ""))
    skills = role.get("required_skills") or []
    st.caption("Required skills: " + (", ".join(skills) or "See role description"))

    with st.form("candidate_apply", clear_on_submit=False):
        resume = st.file_uploader("Resume (PDF or DOCX)", type=["pdf", "docx"])
        submitted = st.form_submit_button("Apply for this role", type="primary")
    if submitted:
        if resume is None:
            st.error("Upload your resume before applying.")
        else:
            try:
                application = api.post("/applications", {"job_id": role["id"]})
            except (RuntimeError, httpx.HTTPError) as exc:
                st.error(f"Could not submit your application: {exc}")
            else:
                try:
                    api.request(
                        "POST",
                        f"/applications/{application['id']}/resume",
                        files={
                            "file": (
                                resume.name,
                                resume.getvalue(),
                                resume.type or "application/octet-stream",
                            )
                        },
                    )
                except (RuntimeError, httpx.HTTPError) as exc:
                    st.error(
                        f"Your application was created, but the resume upload failed: {exc}"
                    )
                else:
                    st.success("Application submitted. HR will review it.")
                    st.rerun()

    question = st.chat_input("Ask a question about this role")
    history_key = f"candidate_chat_{role['id']}"
    if question:
        history = st.session_state.setdefault(history_key, [])
        history.append({"role": "user", "content": question})
        try:
            answer = api.post(
                "/retrieval/jobs",
                {"question": question, "job_id": role["id"]},
            )
        except (RuntimeError, httpx.HTTPError) as exc:
            st.error(f"Could not answer that question: {exc}")
        else:
            history.append({"role": "assistant", "answer": answer})

    for message in st.session_state.get(history_key, []):
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.write(message["content"])
            else:
                st.write(message["answer"].get("answer", "I could not find an answer for this role."))
                for source in message["answer"].get("sources", []):
                    st.caption(f"Source: {source.get('title')} · {source.get('section')}")


def _render_applications(applications: list[dict]) -> None:
    st.subheader("My applications")
    if not applications:
        st.info("You have not applied for any roles yet.")
        return

    for application in applications:
        with st.container(border=True):
            st.markdown(f"**{application.get('job_title') or 'Job application'}**")
            status = str(application.get("status", "unknown")).replace("_", " ").title()
            st.caption(f"Status: {status}")
            created_at = _format_utc_datetime(application.get("created_at"))
            if created_at:
                st.caption(f"Applied: {created_at}")


def _render_offers(api: RecruitmentClient, offers: list[dict]) -> None:
    st.subheader("Interview offers")
    if not offers:
        st.info("No interview offers yet.")
        return

    for offer in offers:
        with st.container(border=True):
            job_title = offer.get("job_title")
            if job_title:
                st.markdown(f"### {job_title}")
            else:
                st.markdown("### Interview")
                st.warning("The role for this interview could not be loaded.")

            status = offer.get("status", "unknown")
            if status == "offered":
                st.warning("Response needed — please review this interview time.")
            elif status == "confirmed":
                st.success("Interview confirmed")
            elif status == "declined":
                st.info("This offer was declined.")
            else:
                st.info(f"Offer status: {str(status).replace('_', ' ').title()}")

            schedule = _format_interview_schedule(offer)
            if schedule:
                st.markdown("**Interview time (UTC)**")
                st.write(schedule)
            else:
                st.warning("The interview schedule is unavailable. Please contact HR.")

            responded_at = _format_utc_datetime(offer.get("responded_at"))
            if responded_at:
                st.caption(f"Responded: {responded_at}")
            st.caption(f"Offer reference: {offer['id'][:8]}")

            if status == "offered":
                confirm, alternative, decline = st.columns([1, 1, 1])
                actions = (
                    (confirm, "Confirm interview", "confirm", "primary"),
                    (alternative, "Request a different time", "request-alternative", "secondary"),
                    (decline, "Decline offer", "decline", "secondary"),
                )
                for column, label, action, button_type in actions:
                    with column:
                        if st.button(
                            label,
                            key=f"{action}-{offer['id']}",
                            type=button_type,
                            use_container_width=True,
                        ):
                            try:
                                api.post(f"/scheduling/offers/{offer['id']}/{action}", {})
                            except (RuntimeError, httpx.HTTPError) as exc:
                                st.error(f"Could not update the offer: {exc}")
                            else:
                                st.success("Your response was saved.")
                                st.rerun()


def main() -> None:
    user: AuthenticatedUser | None = current_user()
    if user is None:
        st.info("Sign in from the TawzeefAI home page to access your workspace.")
        return
    if user.role != "candidate":
        st.error("Access denied. The Candidate Portal is for candidate accounts only.")
        return

    st.title("Candidate portal")
    st.caption("Find open roles, track your applications, and respond to interview offers.")
    api = RecruitmentClient(st.session_state["access_token"])
    try:
        jobs = api.get("/jobs?open_only=true")
        applications = api.get("/applications")
        offers = api.get("/scheduling/offers")
    except (RuntimeError, httpx.HTTPError) as exc:
        st.error(f"Could not load your candidate workspace: {exc}")
        return

    open_offers = sum(offer.get("status") == "offered" for offer in offers)
    confirmed_offers = sum(offer.get("status") == "confirmed" for offer in offers)
    overview = st.columns(3)
    overview[0].metric("Open roles", len(jobs))
    overview[1].metric("My applications", len(applications))
    overview[2].metric("Interviews confirmed", confirmed_offers)
    if open_offers:
        st.info(f"You have {open_offers} interview offer(s) waiting for your response.")

    jobs_tab, applications_tab, offers_tab = st.tabs(
        ["Find jobs", "My applications", "Interview offers"]
    )
    with jobs_tab:
        _render_jobs(api, jobs)
    with applications_tab:
        _render_applications(applications)
    with offers_tab:
        _render_offers(api, offers)


if __name__ == "__main__":
    main()
