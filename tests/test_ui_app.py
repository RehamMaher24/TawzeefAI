from __future__ import annotations

from ui.streamlit_app import _clear_session


def test_clear_session_removes_credentials_and_history(monkeypatch):
    class SessionState(dict):
        pass

    state = SessionState(
        access_token="token",
        token_type="bearer",
        user="user",
        messages=[{"role": "user", "content": "private question"}],
    )
    monkeypatch.setattr("streamlit.session_state", state)
    _clear_session()
    assert state == {}
