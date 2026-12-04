"""Shared authentication state and role gates for the Streamlit pages."""

from __future__ import annotations

import streamlit as st

from ui.api_client import ApiClient, ApiError, AuthenticatedUser

TOKEN_KEY = "access_token"
USER_KEY = "user"
ROLE_KEY = "role"
EMAIL_KEY = "user_email"
HR_ROLES = frozenset({"hr_recruiter", "hr_manager", "admin"})
POLICY_ROLES = HR_ROLES | {"employee"}
_SESSION_KEYS = (
    TOKEN_KEY, "token_type", USER_KEY, ROLE_KEY, EMAIL_KEY, "messages",
    "candidate_token", "hr_token",
)


def clear_session() -> None:
    for key in _SESSION_KEYS:
        st.session_state.pop(key, None)


def set_authenticated_session(token: str, token_type: str, user: AuthenticatedUser) -> None:
    st.session_state[TOKEN_KEY] = token
    st.session_state["token_type"] = token_type
    st.session_state[USER_KEY] = user
    st.session_state[EMAIL_KEY] = user.email
    st.session_state[ROLE_KEY] = user.role
    st.session_state.setdefault("messages", [])
    st.session_state.pop("candidate_token", None)
    st.session_state.pop("hr_token", None)


def current_user() -> AuthenticatedUser | None:
    """Return the shared user, migrating a valid token from older page keys."""
    token = st.session_state.get(TOKEN_KEY)
    legacy_token = False
    if not token:
        token = st.session_state.get("candidate_token") or st.session_state.get("hr_token")
        legacy_token = bool(token)
    if not token:
        return None

    user = st.session_state.get(USER_KEY)
    if not isinstance(user, AuthenticatedUser) or legacy_token:
        try:
            user = ApiClient().current_user(token)
        except (ApiError, RuntimeError, ValueError):
            clear_session()
            return None
    st.session_state[TOKEN_KEY] = token
    st.session_state[USER_KEY] = user
    st.session_state[EMAIL_KEY] = user.email
    st.session_state[ROLE_KEY] = user.role
    st.session_state.pop("candidate_token", None)
    st.session_state.pop("hr_token", None)
    st.session_state.setdefault("token_type", "bearer")
    st.session_state.setdefault("messages", [])
    return user


def render_sidebar(user: AuthenticatedUser) -> None:
    with st.sidebar:
        st.caption(f"Signed in as {user.email}")
        st.caption(user.role.replace("_", " ").title())
        if st.button("Log out", key="shared_logout", use_container_width=True):
            clear_session()
            st.rerun()


def render_sign_in(*, title: str, description: str, allowed_roles: frozenset[str], form_key: str) -> None:
    st.title(title)
    st.caption(description)
    with st.form(form_key, clear_on_submit=False):
        email = st.text_input("Email", key=f"{form_key}_email", autocomplete="email")
        password = st.text_input("Password", type="password", key=f"{form_key}_password", autocomplete="current-password")
        submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
    if not submitted:
        return
    if not email.strip() or not password:
        st.error("Enter your email and password.")
        return
    try:
        client = ApiClient()
        token, token_type = client.login(email, password)
        user = client.current_user(token)
    except (ApiError, RuntimeError, ValueError) as exc:
        st.error(str(exc))
        return
    if user.role not in allowed_roles:
        st.error("This account cannot sign in on this page. Open the page assigned to your role.")
        return
    set_authenticated_session(token, token_type, user)
    st.rerun()
