"""Candidate application portal backed by Team 1 APIs."""

import streamlit as st

from ui.api_client import ApiClient, ApiError
from ui.recruitment_client import RecruitmentClient
from ui.session import current_user, render_sidebar, set_authenticated_session


def _candidate_login(client: ApiClient, email: str, password: str) -> None:
    token, token_type = client.login(email, password)
    user = client.current_user(token)
    if user.role != "candidate":
        st.error("Only candidate accounts can use the Candidate Portal.")
        return
    set_authenticated_session(token, token_type, user)
    st.rerun()


def _render_auth() -> None:
    st.subheader("Sign in or create a candidate account")
    login_tab, signup_tab = st.tabs(["Sign In", "Sign Up"])
    with login_tab:
        with st.form("candidate_login", clear_on_submit=False):
            email = st.text_input("Email", key="candidate_login_email", autocomplete="email")
            password = st.text_input("Password", type="password", key="candidate_login_password", autocomplete="current-password")
            submit = st.form_submit_button("Sign in", type="primary")
        if submit:
            try:
                _candidate_login(ApiClient(), email, password)
            except (ApiError, RuntimeError, ValueError) as exc:
                st.error(str(exc))
    with signup_tab:
        with st.form("candidate_signup", clear_on_submit=False):
            email = st.text_input("Email", key="candidate_signup_email", autocomplete="email")
            password = st.text_input("Password", key="candidate_signup_password", type="password", autocomplete="new-password")
            confirm = st.text_input("Confirm password", type="password", key="candidate_signup_confirm", autocomplete="new-password")
            submit = st.form_submit_button("Create candidate account", type="primary")
        if submit:
            if not email.strip() or not password or not confirm:
                st.error("Enter your email and both password fields.")
            elif password != confirm:
                st.error("Passwords do not match.")
            elif len(password) < 10:
                st.error("Password must contain at least 10 characters.")
            else:
                try:
                    client = ApiClient()
                    client.register(email, password)
                    _candidate_login(client, email, password)
                except (ApiError, RuntimeError, ValueError) as exc:
                    st.error(str(exc))


def main() -> None:
    st.set_page_config(page_title="Candidate Portal", layout="wide")
    st.title("Candidate portal")
    st.caption("Apply for an open role, track your application, and respond to interview offers.")
    user = current_user()
    if user is None:
        _render_auth()
        return
    render_sidebar(user)
    if user.role != "candidate":
        st.error("Access denied. Only candidate accounts can use the Candidate Portal.")
        return
    api = RecruitmentClient(st.session_state["access_token"])
    try:
        jobs = api.get("/jobs?open_only=true")
        applications = api.get("/applications")
        offers = api.get("/scheduling/offers")
    except Exception as exc:
        st.error(str(exc))
        return
    with st.form("apply"):
        role = st.selectbox("Open role", jobs, format_func=lambda item: item["title"], key="role", index=None)
        resume = st.file_uploader("Resume (PDF or DOCX)", type=["pdf", "docx"])
        submit = st.form_submit_button("Submit application", type="primary")
    if submit:
        if not role or not resume:
            st.error("Choose a role and upload your resume.")
        else:
            try:
                application = api.post("/applications", {"job_id": role["id"]})
                api.request("POST", f"/applications/{application['id']}/resume", files={"file": (resume.name, resume.getvalue(), resume.type)})
                st.success("Application submitted. HR will review it.")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
    if role:
        st.subheader(role["title"])
        st.write(role.get("description", ""))
        st.caption("Required skills: " + (", ".join(role.get("required_skills") or []) or "See role description"))
        chat_key = f"candidate_chat_{role['id']}"
        question = st.chat_input("Ask about this role")
        if question:
            st.session_state.setdefault(chat_key, []).append({"role": "user", "content": question})
            try:
                answer = api.post("/retrieval/jobs", {"question": question, "job_id": role["id"]})
                st.session_state[chat_key].append({"role": "assistant", "answer": answer})
            except Exception as exc:
                st.error(str(exc))
        for message in st.session_state.get(chat_key, []):
            with st.chat_message(message["role"]):
                if message["role"] == "user":
                    st.write(message["content"])
                else:
                    st.write(message["answer"].get("answer", "I could not find an answer for this role."))
                    for source in message["answer"].get("sources", []):
                        st.caption(f"Source: {source.get('title')} · {source.get('section')}")
    st.subheader("My applications")
    st.dataframe(applications, use_container_width=True, hide_index=True)
    st.subheader("Interview offers")
    if not offers:
        st.info("No interview offers yet.")
    for offer in offers:
        st.write(f"Offer {offer['id'][:8]} · {offer['status']}")
        col1, col2 = st.columns(2)
        if offer["status"] == "offered":
            with col1:
                if st.button("Confirm interview", key=f"confirm-{offer['id']}"):
                    api.post(f"/scheduling/offers/{offer['id']}/confirm", {})
                    st.rerun()
            with col2:
                if st.button("Request another time", key=f"alt-{offer['id']}"):
                    api.post(f"/scheduling/offers/{offer['id']}/request-alternative", {})
                    st.rerun()


if __name__ == "__main__":
    main()
