"""Authenticated employee policy chat UI."""

from __future__ import annotations

import streamlit as st

from ui.api_client import ApiClient, ApiError, AuthenticatedUser, ChatReply, Source
from ui.session import POLICY_ROLES, clear_session, current_user, render_sidebar, render_sign_in


def _client() -> ApiClient:
    return ApiClient()


def _clear_session() -> None:
    clear_session()


def _render_login() -> None:
    render_sign_in(
        title="TawzeefAI policy chat",
        description="Sign in with an employee or authorized HR account to ask about company policy.",
        allowed_roles=POLICY_ROLES,
        form_key="policy_login",
    )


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
    st.title("Employee policy chat")
    st.caption(f"Signed in as {user.email} · {user.role.replace('_', ' ').title()}")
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
    user = current_user()
    if user is None:
        _render_login()
        return
    render_sidebar(user)
    if user.role not in POLICY_ROLES:
        st.title("Employee policy chat")
        st.error("Access denied. Candidate accounts can use the Candidate Portal only.")
        return
    _render_chat(user)


if __name__ == "__main__":
    main()
