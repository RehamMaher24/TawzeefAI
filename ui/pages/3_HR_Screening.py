"""HR screening dashboard; final decisions remain human-authored API actions."""

import streamlit as st

from ui.api_client import ApiClient, ApiError
from ui.recruitment_client import RecruitmentClient


def main() -> None:
    st.set_page_config(page_title="HR Screening", layout="wide")
    st.title("HR screening")
    st.caption("Evidence-backed decision support. Scores are advisory; HR owns each decision.")
    if "hr_token" not in st.session_state:
        with st.form("hr_login"):
            email, password = st.text_input("HR email"), st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", type="primary")
        if submitted:
            try:
                api = ApiClient()
                token, _ = api.login(email, password)
                user = api.current_user(token)
                if user.role not in {"hr_recruiter", "hr_manager"}:
                    raise ApiError("HR access is required.")
                st.session_state.hr_token = token
                st.rerun()
            except (ApiError, RuntimeError, ValueError) as exc:
                st.error(str(exc))
        return
    api = RecruitmentClient(st.session_state.hr_token)
    if st.button("Sign out"):
        st.session_state.pop("hr_token", None)
        st.rerun()
    try:
        jobs = api.get("/jobs")
        job = st.selectbox("Role", jobs, format_func=lambda item: item["title"], index=None)
        if not job:
            return
        applications = api.get(f"/applications?job_id={job['id']}")
        metrics = api.get(f"/metrics?job_id={job['id']}")
        metric_columns = st.columns(5)
        metric_columns[0].metric("Applications", metrics["applications_total"])
        metric_columns[1].metric("Screenings", metrics["screening_volume"])
        metric_columns[2].metric("Open roles", metrics["open_roles"])
        metric_columns[3].metric("Avg screening seconds", round(metrics["average_screening_seconds"]) if metrics["average_screening_seconds"] is not None else "—")
        metric_columns[4].metric("Avg time to hire (days)", round(metrics["average_time_to_hire_days"]) if metrics["average_time_to_hire_days"] is not None else "—")
        st.bar_chart({"stage": list(metrics["pipeline"]), "count": list(metrics["pipeline"].values())}, x="stage", y="count")
        rows = []
        for application in applications:
            try:
                resumes = api.get(f"/applications/{application['id']}/resumes")
                if not resumes:
                    rows.append({"application": application, "resume": None, "match": None})
                    continue
                latest = resumes[-1]
                cache_key = f"screening-{application['id']}-{latest['id']}"
                if cache_key not in st.session_state:
                    st.session_state[cache_key] = api.post(
                        f"/workflows/applications/{application['id']}/screen", {"resume_id": latest["id"]}
                    )["match"]
                result = st.session_state[cache_key]
                rows.append({"application": application, "resume": latest, "match": result})
            except Exception as exc:
                rows.append({"application": application, "resume": None, "match": None, "error": str(exc)})
        status_filter = st.multiselect("Application status", sorted({row["application"]["status"] for row in rows}))
        rows = [row for row in rows if not status_filter or row["application"]["status"] in status_filter]
        order = st.selectbox("Sort candidates", ["Highest score", "Lowest score", "Newest application"])
        if order == "Newest application":
            rows.sort(key=lambda row: row["application"]["created_at"], reverse=True)
        else:
            rows.sort(key=lambda row: (row["match"] or {}).get("score", -1), reverse=order == "Highest score")
        for row in rows:
            application, result = row["application"], row["match"]
            with st.expander(f"{application.get('candidate_email', application['candidate_id'])} · {result['score']:.0f}%" if result else f"{application.get('candidate_email', application['candidate_id'])} · No resume"):
                if result:
                    st.write(" ".join(result["reasons"]) or "No additional rationale supplied.")
                    st.write("Matched:", ", ".join(result["matched_skills"]) or "None")
                    st.write("Missing:", ", ".join(result["missing_skills"]) or "None")
                    for evidence in result["evidence"]:
                        st.caption(f"{evidence['criterion']}: {evidence['cv_snippet']}")
                    st.caption("Screening is saved and audit logged when results load.")
                note = st.text_input("HR note", key=f"note-{application['id']}")
                col1, col2 = st.columns(2)
                if col1.button("Shortlist", key=f"short-{application['id']}"):
                    if application["status"] == "applied":
                        api.post(f"/applications/{application['id']}/status", {"status": "screened", "note": note or "AI screening reviewed by HR"})
                    api.post(f"/applications/{application['id']}/status", {"status": "shortlisted", "note": note})
                    st.success("Shortlist decision saved.")
                    st.rerun()
                if col2.button("Reject", key=f"reject-{application['id']}"):
                    if application["status"] == "applied":
                        api.post(f"/applications/{application['id']}/status", {"status": "screened", "note": note or "AI screening reviewed by HR"})
                    api.post(f"/applications/{application['id']}/status", {"status": "rejected", "note": note})
                    st.success("Decision saved.")
                    st.rerun()
    except Exception as exc:
        st.error(str(exc))


if __name__ == "__main__":
    main()
