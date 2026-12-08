from __future__ import annotations

import httpx
import pytest

from ui.api_client import ApiClient, ApiError, configured_api_base_url


def make_client(handler):
    transport = httpx.MockTransport(handler)
    return ApiClient("http://api.test", http_client=httpx.Client(transport=transport))


def test_login_uses_oauth2_username_form_and_me_allows_employee():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/token"):
            assert request.headers["content-type"].startswith("application/x-www-form-urlencoded")
            assert request.read().decode() == "username=employee%40example.com&password=secret"
            return httpx.Response(200, json={"access_token": "token", "token_type": "bearer"})
        assert request.url.path.endswith("/auth/me")
        assert request.headers["authorization"] == "Bearer token"
        return httpx.Response(200, json={"id": "u1", "email": "employee@example.com", "role": "employee"})

    client = make_client(handler)
    token, token_type = client.login("employee@example.com", "secret")
    user = client.current_user(token)
    assert token == "token"
    assert token_type == "bearer"
    assert user.role == "employee"


def test_candidate_role_is_accepted_from_auth_api():
    client = make_client(
        lambda request: httpx.Response(
            200,
            json={"id": "u1", "email": "candidate@example.com", "role": "candidate"},
        )
    )
    assert client.current_user("token").role == "candidate"


def test_register_sends_full_name_and_returns_candidate_profile():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path.endswith("/auth/register")
        assert request.read() == (
            b'{"full_name":"Ada Lovelace","email":"ada@example.com","password":"long-password"}'
        )
        return httpx.Response(
            201,
            json={
                "id": "u1",
                "full_name": "Ada Lovelace",
                "email": "ada@example.com",
                "role": "candidate",
            },
        )

    user = make_client(handler).register(" Ada Lovelace ", " ada@example.com ", "long-password")
    assert user.id == "u1"
    assert user.email == "ada@example.com"
    assert user.role == "candidate"
    assert user.full_name == "Ada Lovelace"


def test_admin_role_is_recognized_as_hr():
    client = make_client(
        lambda request: httpx.Response(
            200,
            json={"id": "u2", "email": "admin@example.com", "role": "admin"},
        )
    )
    assert client.current_user("token").role == "admin"


def test_chat_parses_contract_and_source_fields():
    client = make_client(
        lambda request: httpx.Response(
            200,
            json={
                "answer": "Use the leave request form.",
                "supported": True,
                "is_demo": False,
                "reason": None,
                "sources": [
                    {
                        "title": "Leave policy",
                        "section": "Requests",
                        "text": "Submit the form.",
                        "source_uri": "policies/leave.pdf",
                        "version": "2026-01",
                        "score": 0.91,
                        "document_id": "doc-1",
                    }
                ],
            },
        )
    )
    reply = client.chat("token", "How do I request leave?")
    assert reply.supported is True
    assert reply.sources[0].document_id == "doc-1"
    assert reply.sources[0].score == 0.91


def test_status_messages_do_not_expose_response_body():
    client = make_client(lambda request: httpx.Response(503, text="database password leaked"))
    with pytest.raises(ApiError) as raised:
        client.chat("token", "question")
    assert raised.value.message == "The policy service is temporarily unavailable. Please try again shortly."
    assert "database password" not in str(raised.value)


def test_base_url_rejects_user_supplied_query_and_credentials():
    with pytest.raises(ValueError):
        ApiClient("https://user:pass@example.test")
    with pytest.raises(ValueError):
        ApiClient("https://example.test/?next=https://evil.test")


def test_configured_api_url_uses_safe_default(monkeypatch):
    monkeypatch.delenv("API_BASE_URL", raising=False)
    assert configured_api_base_url() == "http://localhost:8000"
