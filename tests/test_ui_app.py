from __future__ import annotations

from ui.api_client import AuthenticatedUser
from ui.streamlit_app import _clear_session
from ui.session import set_authenticated_session


def test_clear_session_removes_credentials_and_history(monkeypatch):
    class SessionState(dict):
        pass

    state = SessionState(
        access_token="token",
        token_type="bearer",
        user="user",
        user_email="employee@example.com",
        role="employee",
        messages=[{"role": "user", "content": "private question"}],
        hr_token="old-hr-token",
        candidate_token="old-candidate-token",
    )
    monkeypatch.setattr("streamlit.session_state", state)
    _clear_session()
    assert state == {}


def test_session_is_stored_in_shared_keys_and_clears_page_tokens(monkeypatch):
    state = {}
    monkeypatch.setattr("streamlit.session_state", state)
    state["candidate_token"] = "legacy-token"
    user = AuthenticatedUser(id="u1", email="candidate@example.com", role="candidate")
    set_authenticated_session("shared-token", "bearer", user)
    assert state["access_token"] == "shared-token"
    assert state["user_email"] == user.email
    assert state["role"] == "candidate"
    assert state["user"] == user
    assert "candidate_token" not in state
