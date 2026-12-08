"""Shared authentication state and role gates for the Streamlit pages."""

from __future__ import annotations

import streamlit as st

from ui.api_client import ApiClient, ApiError, AuthenticatedUser

TOKEN_KEY = "access_token"
USER_KEY = "user"
ROLE_KEY = "role"
EMAIL_KEY = "user_email"
HR_ROLES = frozenset({"hr_recruiter", "hr_manager"})
POLICY_ROLES = HR_ROLES | {"employee"}
UI_ROLES = POLICY_ROLES | {"candidate", "admin"}
_SESSION_KEYS = (
    TOKEN_KEY, "token_type", USER_KEY, ROLE_KEY, EMAIL_KEY, "messages",
    "hr_token",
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
    st.session_state.pop("hr_token", None)


def current_user() -> AuthenticatedUser | None:
    """Return the shared user, migrating a valid token from older page keys."""
    token = st.session_state.get(TOKEN_KEY)
    if not token:
        token = st.session_state.get("hr_token")
    if not token:
        return None

    user = st.session_state.get(USER_KEY)
    if not isinstance(user, AuthenticatedUser):
        try:
            user = ApiClient().current_user(token)
        except (ApiError, RuntimeError, ValueError):
            clear_session()
            return None
    st.session_state[TOKEN_KEY] = token
    st.session_state[USER_KEY] = user
    st.session_state[EMAIL_KEY] = user.email
    st.session_state[ROLE_KEY] = user.role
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


def render_sign_in(
    *,
    title: str,
    description: str,
    allowed_roles: frozenset[str],
    form_key: str,
    show_sign_up: bool = False,
) -> None:
    st.title(title)
    st.caption(description)

    def render_login_form() -> None:
        with st.form(form_key, clear_on_submit=False):
            email = st.text_input("Email", key=f"{form_key}_email", autocomplete="email")
            password = st.text_input(
                "Password",
                type="password",
                key=f"{form_key}_password",
                autocomplete="current-password",
            )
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

    def render_sign_up_form() -> None:
        with st.form(f"{form_key}_sign_up", clear_on_submit=False):
            full_name = st.text_input("Full name", key=f"{form_key}_sign_up_name", autocomplete="name")
            email = st.text_input("Email", key=f"{form_key}_sign_up_email", autocomplete="email")
            password = st.text_input(
                "Password",
                type="password",
                key=f"{form_key}_sign_up_password",
                autocomplete="new-password",
            )
            confirm_password = st.text_input(
                "Confirm password",
                type="password",
                key=f"{form_key}_sign_up_confirm",
                autocomplete="new-password",
            )
            submitted = st.form_submit_button(
                "Create account",
                type="primary",
                use_container_width=True,
            )
        if not submitted:
            return
        if not full_name.strip() or not email.strip() or not password:
            st.error("Enter your name, email, and password.")
            return
        if len(password) < 10:
            st.error("Your password must be at least 10 characters long.")
            return
        if password != confirm_password:
            st.error("The passwords do not match.")
            return
        try:
            ApiClient().register(full_name, email, password)
        except (ApiError, RuntimeError, ValueError) as exc:
            st.error(str(exc))
            return
        st.success("Candidate account created. Sign in to open the Candidate Portal.")

    if show_sign_up:
        sign_in_tab, sign_up_tab = st.tabs(["Sign in", "Sign up"])
        with sign_in_tab:
            render_login_form()
        with sign_up_tab:
            render_sign_up_form()
    else:
        render_login_form()
