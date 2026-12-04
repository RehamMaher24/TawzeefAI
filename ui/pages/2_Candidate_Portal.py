"""Candidate application portal backed by Team 1 APIs."""

import streamlit as st

from ui.api_client import ApiClient, ApiError
from ui.recruitment_client import RecruitmentClient


def main() -> None:
    st.set_page_config(page_title="Candidate Portal", layout="wide")
    st.title("Candidate portal")
    st.caption("Apply for an open role, track your application, and respond to interview offers.")
    if "candidate_token" not in st.session_state:
        with st.form("candidate_login"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            register = st.checkbox("Create a candidate account")
            submit = st.form_submit_button("Continue", type="primary")
        if submit:
            try:
                client = ApiClient()
                if register:
                    client.register(email, password)
                token, _ = client.login(email, password)
                st.session_state.candidate_token = token
                st.rerun()
            except (ApiError, RuntimeError, ValueError) as exc:
                st.error(str(exc))
        return
    api = RecruitmentClient(st.session_state.candidate_token)
    if st.button("Sign out"):
        st.session_state.pop("candidate_token", None)
        st.rerun()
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
