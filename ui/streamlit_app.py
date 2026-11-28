"""Authenticated employee policy chat UI."""

from __future__ import annotations

import streamlit as st

from ui.api_client import ApiClient, ApiError, AuthenticatedUser, ChatReply, Source

_SESSION_KEYS = ("access_token", "token_type", "user", "messages")


def _client() -> ApiClient:
    return ApiClient()


def _clear_session() -> None:
    for key in _SESSION_KEYS:
        st.session_state.pop(key, None)


def _render_register() -> None:
    st.caption("Create a candidate account.")
    with st.form("register_form", clear_on_submit=False):
        email = st.text_input("Work email", key="register_email", autocomplete="email")
        password = st.text_input(
            "Password",
            type="password",
            key="register_password",
            autocomplete="new-password",
        )
        confirm = st.text_input(
            "Confirm password",
            type="password",
            key="register_confirm",
            autocomplete="new-password",
        )
        submitted = st.form_submit_button("Create account", type="primary", use_container_width=True)
    if not submitted:
        return
    if not email.strip() or not password or not confirm:
        st.error("Enter your email and both password fields.")
        return
    if password != confirm:
        st.error("Passwords do not match.")
        return
    if len(password) < 10:
        st.error("Password must be at least 10 characters.")
        return
    try:
        user = _client().register(email, password)
    except (ApiError, RuntimeError, ValueError) as exc:
        st.error(str(exc))
        return
    st.success(f"Account created for {user.email}. You can now sign in.")

def _render_login() -> None:
    st.title("TawzeefAI policy chat")
    st.caption("Sign in with an employee or authorized HR account to ask about company policy.")
    login_tab, register_tab = st.tabs(["Log In", "Sign Up"])
    with login_tab:
        with st.form("login_form", clear_on_submit=False):
            email = st.text_input("Work email", autocomplete="email")
            password = st.text_input("Password", type="password", autocomplete="current-password")
            submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
        if submitted:
            if not email.strip() or not password:
                st.error("Enter your work email and password.")
                return
            try:
                token, token_type = _client().login(email, password)
                user = _client().current_user(token)
            except (ApiError, RuntimeError, ValueError) as exc:
                st.error(str(exc))
                return
            st.session_state.access_token = token
            st.session_state.token_type = token_type
            st.session_state.user = user
            st.session_state.messages = []
            st.rerun()
    with register_tab:
        _render_register()


def _render_header(user: AuthenticatedUser) -> None:
    left, right = st.columns([5, 1])
    with left:
        st.title("Employee policy chat")
        st.caption(f"Signed in as {user.email} · {user.role.replace('_', ' ').title()}")
    with right:
        if st.button("Log out", use_container_width=True):
            _clear_session()
            st.rerun()


def _render_source(source: Source, index: int) -> None:
    label = source.title
    if source.section:
        label += f" · {source.section}"
    with st.expander(f"{index}. {label}"):
        if source.text:
            st.markdown(source.text)
        details = []
        if source.source_uri:
            details.append(f"Source: {source.source_uri}")
        if source.version:
            details.append(f"Version: {source.version}")
        if source.score is not None:
            details.append(f"Retrieval score: {source.score:.3f}")
        if source.document_id:
            details.append(f"Document ID: {source.document_id}")
        if details:
            st.caption(" · ".join(details))


def _render_reply(reply: ChatReply) -> None:
    if reply.supported:
        st.markdown(reply.answer)
    else:
        st.warning(reply.answer or "I could not find a backed answer in the approved policy documents.")
        st.info("Please contact HR for an authoritative answer.")
        if reply.reason:
            st.caption(reply.reason)
    if reply.is_demo:
        st.warning("Demo knowledge base: confirm this information with HR before relying on it.")
    if reply.sources:
        with st.expander("Evidence from approved policy documents"):
            for index, source in enumerate(reply.sources, start=1):
                _render_source(source, index)


def _render_history() -> None:
    for message in st.session_state.get("messages", []):
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.markdown(message["content"])
            else:
                _render_reply(message["reply"])


def _render_chat(user: AuthenticatedUser) -> None:
    _render_header(user)
    st.write("Ask about leave, benefits, working hours, or another policy covered by the approved documents.")
    _render_history()
    question = st.chat_input("Ask an HR policy question")
    if not question:
        return
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        try:
            reply = _client().chat(st.session_state.access_token, question)
        except ApiError as exc:
            if exc.status_code == 401:
                _clear_session()
            st.error(exc.message)
            if exc.status_code == 401:
                st.info("Please sign in again to continue.")
            return
        _render_reply(reply)
    st.session_state.messages.append({"role": "assistant", "reply": reply})


def main() -> None:
    st.set_page_config(page_title="TawzeefAI Policy Chat", page_icon=None, layout="centered")
    st.markdown(
        """
        <style>
        .block-container { max-width: 900px; padding-top: 2rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if "access_token" not in st.session_state or "user" not in st.session_state:
        _render_login()
        return
    _render_chat(st.session_state.user)


if __name__ == "__main__":
    main()
