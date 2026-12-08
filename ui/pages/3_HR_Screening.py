"""HR screening dashboard; final decisions remain human-authored API actions."""

from datetime import UTC, datetime, time, timedelta

import httpx
import streamlit as st

from ui.recruitment_client import RecruitmentClient
from ui.session import HR_ROLES, current_user


def _format_datetime(value: str | None) -> str:
    if not value:
        return "Unknown"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return parsed.strftime("%b %d, %Y %H:%M %Z").strip()


def _candidate_label(row: dict) -> str:
    application = row["application"]
    name = (application.get("candidate_name") or "").strip()
    email = (application.get("candidate_email") or "").strip()
    if name and email:
        candidate = f"{name} ({email})"
    else:
        candidate = name or email or application["candidate_id"]
    match = row["match"]
    score = f"{match['score']:.0f}%" if match else "No score"
    return f"{candidate} · {score} · {application['status'].replace('_', ' ').title()}"


def _match_from_screening(screening: dict | None) -> dict | None:
    if not screening or screening.get("score") is None:
        return None
    breakdown = screening.get("breakdown") or {}
    return {
        "score": float(screening["score"]) * 100,
        "recommendation": screening.get("recommendation"),
        "matched_skills": breakdown.get("matched_skills", []),
        "missing_skills": breakdown.get("missing_skills", []),
        "reasons": breakdown.get("reasons") or ([screening["explanation"]] if screening.get("explanation") else []),
        "evidence": breakdown.get("evidence", []),
        "parsed_profile": breakdown.get("parsed_profile", {}),
    }


def _render_availability_manager(api: RecruitmentClient) -> None:
    st.subheader("Interview availability")
    st.caption("Add future interview slots for candidates. All times are in UTC.")
    with st.form("create_interview_availability", clear_on_submit=True):
        slot_date = st.date_input(
            "Interview date (UTC)",
            value=datetime.now(UTC).date() + timedelta(days=1),
        )
        start_column, end_column = st.columns(2)
        with start_column:
            starts_at = st.time_input("Start time (UTC)", value=time(9, 0))
        with end_column:
            ends_at = st.time_input("End time (UTC)", value=time(10, 0))
        submitted = st.form_submit_button("Add availability slot", type="primary")

    if submitted:
        start_datetime = datetime.combine(slot_date, starts_at, tzinfo=UTC)
        end_datetime = datetime.combine(slot_date, ends_at, tzinfo=UTC)
        if end_datetime <= start_datetime:
            st.error("The end time must be after the start time.")
        else:
            try:
                api.post(
                    "/scheduling/availability",
                    {
                        "starts_at": start_datetime.isoformat(),
                        "ends_at": end_datetime.isoformat(),
                        "timezone": "UTC",
                    },
                )
            except (RuntimeError, httpx.HTTPError) as exc:
                st.error(f"Could not add interview availability: {exc}")
            else:
                st.success("Interview availability added.")
                st.rerun()

    try:
        slots = api.get("/scheduling/availability?internal=true")
    except (RuntimeError, httpx.HTTPError) as exc:
        st.error(f"Could not load interview availability: {exc}")
        return
    if not slots:
        st.info("No future interview slots are available.")
        return
    st.dataframe(
        [
            {
                "Starts at (UTC)": _format_datetime(slot["starts_at"]),
                "Ends at (UTC)": _format_datetime(slot["ends_at"]),
                "Status": slot["status"].replace("_", " ").title(),
            }
            for slot in slots
        ],
        use_container_width=True,
        hide_index=True,
    )


def main() -> None:
    st.title("HR screening")
    st.caption("Evidence-backed decision support. Scores are advisory; HR owns each decision.")
    user = current_user()
    if user is None:
        st.info("Sign in from the TawzeefAI home page to access your workspace.")
        return
    if user.role not in HR_ROLES:
        st.error("Access denied. HR Screening is available to HR recruiters and managers only.")
        return
    api = RecruitmentClient(st.session_state["access_token"])
    _render_availability_manager(api)
    try:
        jobs = api.get("/jobs")
        if not jobs:
            st.info("No roles are currently available.")
            return

        applications_by_job = {}
        default_role_index = 0
        for index, role in enumerate(jobs):
            role_applications = api.get(f"/applications?job_id={role['id']}")
            applications_by_job[role["id"]] = role_applications
            if role_applications:
                default_role_index = index
                break

        job = st.selectbox(
            "Role",
            jobs,
            format_func=lambda item: item["title"],
            index=default_role_index,
            key="hr_screening_role",
        )
        applications = applications_by_job.get(job["id"])
        if applications is None:
            applications = api.get(f"/applications?job_id={job['id']}")

        metrics = api.get(f"/metrics?job_id={job['id']}")

        rows = []
        for application in applications:
            try:
                resumes = api.get(f"/applications/{application['id']}/resumes")
                if not resumes:
                    rows.append({"application": application, "resume": None, "match": None})
                    continue
                latest = resumes[0]
                result = _match_from_screening(
                    api.get(f"/applications/{application['id']}/screening")
                )
                rows.append({"application": application, "resume": latest, "match": result})
            except Exception as exc:
                rows.append({"application": application, "resume": None, "match": None, "error": str(exc)})

        scores = [row["match"]["score"] for row in rows if row["match"]]
        shortlisted = sum(row["application"]["status"] == "shortlisted" for row in rows)
        pending = sum(row["application"]["status"] == "applied" for row in rows)
        average_score = sum(scores) / len(scores) if scores else None
        metric_columns = st.columns(4)
        metric_columns[0].metric("Total Applicants", len(applications))
        metric_columns[1].metric("Shortlisted", shortlisted)
        metric_columns[2].metric("Pending / Applied", pending)
        metric_columns[3].metric("Average Match Score", f"{average_score:.1f}%" if average_score is not None else "—")

        overview_tab, decision_tab = st.tabs(["Applicants Overview", "Review & Decision"])
        with overview_tab:
            statuses = sorted({row["application"]["status"] for row in rows})
            filter_column, sort_column = st.columns(2)
            with filter_column:
                status_filter = st.multiselect(
                    "Filter by status",
                    statuses,
                    key=f"hr_status_filter_{job['id']}",
                )
            with sort_column:
                order = st.selectbox(
                    "Sort applicants",
                    ["Match score (high to low)", "Match score (low to high)", "Newest application"],
                    key=f"hr_sort_order_{job['id']}",
                )
            visible_rows = [
                row
                for row in rows
                if not status_filter or row["application"]["status"] in status_filter
            ]
            if order == "Newest application":
                visible_rows.sort(
                    key=lambda row: row["application"].get("created_at") or "",
                    reverse=True,
                )
            elif order == "Match score (high to low)":
                visible_rows.sort(
                    key=lambda row: (
                        row["match"] is not None,
                        (row["match"] or {}).get("score", -1),
                    ),
                    reverse=True,
                )
            else:
                visible_rows.sort(
                    key=lambda row: (
                        row["match"] is None,
                        (row["match"] or {}).get("score", float("inf")),
                    )
                )

            table_rows = []
            for row in visible_rows:
                application, result = row["application"], row["match"]
                table_rows.append({
                    "Name": (application.get("candidate_name") or "").strip() or "—",
                    "Email": application.get("candidate_email") or "—",
                    "Candidate ID": application["candidate_id"],
                    "Match Score": f"{result['score']:.0f}%" if result else "—",
                    "Status": application["status"].replace("_", " ").title(),
                    "Applied": _format_datetime(application.get("created_at")),
                })
            if table_rows:
                st.dataframe(table_rows, use_container_width=True, hide_index=True)
            else:
                st.info("No applicants match this role and status filter.")

            with st.expander("Application pipeline", expanded=False):
                pipeline = metrics.get("pipeline", {})
                if pipeline:
                    st.bar_chart(
                        {"stage": list(pipeline), "count": list(pipeline.values())},
                        x="stage",
                        y="count",
                    )
                else:
                    st.info("No application pipeline activity yet.")

        with decision_tab:
            review_rows = sorted(
                rows,
                key=lambda row: (row["match"] or {}).get("score", -1),
                reverse=True,
            )
            if not review_rows:
                st.info("There are no applicants to review for this role yet.")
            else:
                selected_row = st.selectbox(
                    "Candidate",
                    review_rows,
                    format_func=_candidate_label,
                    key=f"hr_candidate_{job['id']}",
                )
                application, result = selected_row["application"], selected_row["match"]
                cv_column, decision_column = st.columns(2)

                with cv_column:
                    st.subheader("CV & Evidence")
                    st.metric(
                        "Match score",
                        f"{result['score']:.1f}%" if result else "No score",
                    )
                    if result:
                        if result["recommendation"]:
                            st.caption(
                                f"Recommendation: {result['recommendation'].title()}"
                            )
                        st.write("**Matched skills**")
                        st.write(", ".join(result["matched_skills"]) or "None")
                        st.write("**Missing skills**")
                        st.write(", ".join(result["missing_skills"]) or "None")
                        st.write("**Rationale**")
                        st.write(" ".join(result["reasons"]) or "No additional rationale supplied.")
                        profile = result["parsed_profile"]
                        if profile:
                            with st.expander("Parsed CV profile", expanded=False):
                                st.write(
                                    "**Extracted skills:** "
                                    + (", ".join(profile.get("skills", [])) or "None")
                                )
                                st.write(
                                    "**Estimated experience:** "
                                    f"{profile.get('experience_years', 0):g} years"
                                )
                                st.write(
                                    "**Education:** "
                                    + (", ".join(profile.get("education", [])) or "None")
                                )
                        with st.expander("View CV evidence", expanded=False):
                            if result["evidence"]:
                                for evidence in result["evidence"]:
                                    st.caption(
                                        f"{evidence['criterion']}: {evidence['cv_snippet']}"
                                    )
                            else:
                                st.info("No CV evidence was returned.")
                        st.caption("Screening results are saved and audit logged when generated.")
                    elif selected_row.get("resume"):
                        st.info(
                            "A resume is available, but screening has not been run for this application."
                        )
                        if st.button(
                            "Run CV screening",
                            key=f"run_screening_{application['id']}",
                            type="primary",
                        ):
                            try:
                                api.post(
                                    f"/applications/{application['id']}/screening/run",
                                    {},
                                )
                            except (RuntimeError, httpx.HTTPError) as exc:
                                st.error(f"CV screening could not be completed: {exc}")
                            else:
                                st.success("CV parsed and screening results saved.")
                                st.rerun()
                    elif selected_row.get("error"):
                        st.warning(f"Screening data could not be loaded: {selected_row['error']}")
                    else:
                        st.info("No resume is available for this applicant.")

                with decision_column:
                    st.subheader("HR Decision")
                    st.caption(
                        f"Current status: {application['status'].replace('_', ' ').title()}"
                    )
                    with st.form(f"hr_decision_{application['id']}"):
                        decision = st.selectbox(
                            "Update status",
                            ["Shortlisted", "Rejected"],
                            index=1 if application["status"] == "rejected" else 0,
                            key=f"hr_decision_status_{application['id']}",
                        )
                        note = st.text_area(
                            "HR notes",
                            key=f"hr_note_{application['id']}",
                            max_chars=2000,
                        )
                        save_decision = st.form_submit_button("Save decision", type="primary")
                    if save_decision:
                        target_status = "shortlisted" if decision == "Shortlisted" else "rejected"
                        if application["status"] == "applied":
                            api.post(
                                f"/applications/{application['id']}/status",
                                {
                                    "status": "screened",
                                    "note": note or "AI screening reviewed by HR",
                                },
                            )
                        api.post(
                            f"/applications/{application['id']}/status",
                            {"status": target_status, "note": note},
                        )
                        st.success("HR decision saved.")
                        st.rerun()

                    st.subheader("Interview Offer")
                    try:
                        offers = api.get("/scheduling/offers")
                        slots = api.get("/scheduling/availability?internal=true")
                    except Exception as exc:
                        st.error(f"Interview scheduling could not be loaded: {exc}")
                    else:
                        application_offers = [
                            offer for offer in offers
                            if offer["application_id"] == application["id"]
                        ]
                        slot_by_id = {slot["id"]: slot for slot in slots}
                        if application_offers:
                            st.caption("Offers for this applicant")
                            for offer in application_offers:
                                slot = slot_by_id.get(offer["slot_id"])
                                slot_time = (
                                    _format_datetime(slot["starts_at"])
                                    if slot
                                    else "Scheduled time unavailable"
                                )
                                st.write(f"{offer['status'].title()} · {slot_time}")
                                if offer["status"] == "offered" and st.button(
                                    "Confirm interview",
                                    key=f"confirm_offer_{offer['id']}",
                                ):
                                    api.post(
                                        f"/scheduling/offers/{offer['id']}/confirm",
                                        {},
                                    )
                                    st.success("Interview confirmed.")
                                    st.rerun()

                        available_slots = [
                            slot for slot in slots if slot["status"] == "available"
                        ]
                        eligible_statuses = {
                            "shortlisted",
                            "awaiting_candidate_response",
                            "interview_scheduled",
                        }
                        if application["status"] in eligible_statuses and available_slots:
                            selected_slot = st.selectbox(
                                "Available interview slot",
                                available_slots,
                                format_func=lambda slot: (
                                    f"{_format_datetime(slot['starts_at'])} – "
                                    f"{_format_datetime(slot['ends_at'])}"
                                ),
                                key=f"interview_slot_{application['id']}",
                            )
                            is_reschedule = application["status"] == "interview_scheduled"
                            button_label = (
                                "Offer replacement slot" if is_reschedule else "Send interview offer"
                            )
                            if st.button(
                                button_label,
                                key=f"send_offer_{application['id']}",
                                type="primary",
                            ):
                                if is_reschedule:
                                    api.post(
                                        f"/scheduling/applications/{application['id']}/reschedule",
                                        {"slot_id": selected_slot["id"]},
                                    )
                                else:
                                    api.post(
                                        "/scheduling/offers",
                                        {
                                            "application_id": application["id"],
                                            "slot_id": selected_slot["id"],
                                        },
                                    )
                                st.success("Interview offer sent.")
                                st.rerun()
                        elif application["status"] in eligible_statuses:
                            st.info("No future interview slots are available.")
                        else:
                            st.caption(
                                "Interview offers are available after an applicant is shortlisted."
                            )
    except Exception as exc:
        st.error(str(exc))


if __name__ == "__main__":
    main()
