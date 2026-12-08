"""Small HTTP client for the employee policy chat UI.

The client deliberately does not cache responses or persist credentials. A Streamlit
session owns the token and conversation history for one browser session.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

DEFAULT_API_BASE_URL = "http://localhost:8000"
ALLOWED_ROLES = frozenset({"candidate", "employee", "hr_recruiter", "hr_manager", "admin"})


class ApiError(RuntimeError):
    """A safe, user-facing API failure that never contains a server response body."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    email: str
    role: str
    full_name: str | None = None


@dataclass(frozen=True)
class Source:
    title: str
    section: str
    text: str
    source_uri: str
    version: str
    score: float | None
    document_id: str


@dataclass(frozen=True)
class ChatReply:
    answer: str
    sources: tuple[Source, ...]
    supported: bool
    is_demo: bool
    reason: str | None


def configured_api_base_url() -> str:
    """Return the only API origin the UI can use: its process environment setting."""

    raw_url = os.getenv("API_BASE_URL", DEFAULT_API_BASE_URL).strip()
    parsed = urlsplit(raw_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise RuntimeError("API_BASE_URL must be an http(s) URL with a hostname.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError("API_BASE_URL must not contain credentials, query parameters, or fragments.")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


def _safe_error_for_status(status_code: int) -> str:
    if status_code == 401:
        return "Your session has expired. Please sign in again."
    if status_code == 403:
        return "This account is not permitted to use this service."
    if status_code == 503:
        return "The policy service is temporarily unavailable. Please try again shortly."
    if 400 <= status_code < 500:
        return "The request could not be accepted. Check the question and try again."
    return "The policy service returned an unexpected response. Please try again later."


class ApiClient:
    """Synchronous API client used by one Streamlit session."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout_seconds: float = 15.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = _validate_base_url(base_url or configured_api_base_url())
        self.timeout = httpx.Timeout(timeout_seconds)
        self._http_client = http_client

    def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        data: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request_kwargs: dict[str, Any] = {"headers": headers, "timeout": self.timeout}
        if data is not None:
            request_kwargs["data"] = data
        if json is not None:
            request_kwargs["json"] = json
        try:
            if self._http_client is not None:
                response = self._http_client.request(method, f"{self.base_url}{path}", **request_kwargs)
            else:
                with httpx.Client() as client:
                    response = client.request(method, f"{self.base_url}{path}", **request_kwargs)
        except httpx.TimeoutException as exc:
            raise ApiError("The policy service took too long to respond. Please try again.") from exc
        except httpx.RequestError as exc:
            raise ApiError("The policy service could not be reached. Please try again later.") from exc

        if response.status_code >= 400:
            message = _safe_error_for_status(response.status_code)
            if response.status_code in {400, 404, 422}:
                try:
                    detail = response.json().get("detail")
                except ValueError:
                    detail = None
                if isinstance(detail, str) and detail.strip():
                    message = detail.strip()[:300]
            raise ApiError(message, status_code=response.status_code)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ApiError("The policy service returned an unreadable response.") from exc
        if not isinstance(payload, dict):
            raise ApiError("The policy service returned an invalid response.")
        return payload

    def login(self, email: str, password: str) -> tuple[str, str]:
        """Exchange the email/password form for an OAuth2 bearer token."""

        payload = self._request(
            "POST",
            "/api/v1/auth/token",
            data={"username": email.strip(), "password": password},
        )
        token = payload.get("access_token")
        token_type = payload.get("token_type", "bearer")
        if not isinstance(token, str) or not token or not isinstance(token_type, str):
            raise ApiError("Sign-in did not return a valid session. Please try again.")
        return token, token_type

    def register(self, full_name: str, email: str, password: str) -> AuthenticatedUser:
        """Create a candidate account through the public registration endpoint."""

        payload = self._request(
            "POST",
            "/api/v1/auth/register",
            json={"full_name": full_name.strip(), "email": email.strip(), "password": password},
        )
        user_id = payload.get("id")
        registered_email = payload.get("email")
        role = payload.get("role")
        if not isinstance(user_id, str) or not isinstance(registered_email, str):
            raise ApiError("The policy service returned an invalid registration response.")
        if role != "candidate":
            raise ApiError("The policy service returned an invalid account role.")
        registered_name = payload.get("full_name")
        return AuthenticatedUser(
            id=user_id,
            email=registered_email,
            role=role,
            full_name=registered_name if isinstance(registered_name, str) else None,
        )

    def current_user(self, token: str) -> AuthenticatedUser:
        payload = self._request("GET", "/api/v1/auth/me", token=token)
        role = payload.get("role")
        if role not in ALLOWED_ROLES:
            raise ApiError("This account role is not supported by the application.", status_code=403)
        user_id = payload.get("id")
        email = payload.get("email")
        if not isinstance(user_id, str) or not isinstance(email, str):
            raise ApiError("The policy service returned an invalid user profile.")
        full_name = payload.get("full_name")
        return AuthenticatedUser(
            id=user_id,
            email=email,
            role=role,
            full_name=full_name if isinstance(full_name, str) else None,
        )

    def chat(self, token: str, question: str) -> ChatReply:
        question = question.strip()
        if not question:
            raise ApiError("Enter a policy question before sending it.")
        payload = self._request("POST", "/api/v1/chat/policy", token=token, json={"question": question})
        answer = payload.get("answer")
        if not isinstance(answer, str):
            raise ApiError("The policy service returned an invalid answer.")
        raw_sources = payload.get("sources", [])
        if not isinstance(raw_sources, list):
            raw_sources = []
        sources = tuple(_parse_source(item) for item in raw_sources if isinstance(item, dict))
        supported = payload.get("supported")
        is_demo = payload.get("is_demo")
        reason = payload.get("reason")
        if not isinstance(supported, bool) or not isinstance(is_demo, bool):
            raise ApiError("The policy service returned an invalid answer status.")
        return ChatReply(
            answer=answer,
            sources=sources,
            supported=supported,
            is_demo=is_demo,
            reason=reason if isinstance(reason, str) else None,
        )


def _validate_base_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("base_url must be an http(s) URL with a hostname")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("base_url must not contain credentials, query parameters, or fragments")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


def _parse_source(raw: dict[str, Any]) -> Source:
    score = raw.get("score")
    if not isinstance(score, (int, float)):
        score = None
    return Source(
        title=str(raw.get("title") or "Untitled source"),
        section=str(raw.get("section") or ""),
        text=str(raw.get("text") or ""),
        source_uri=str(raw.get("source_uri") or ""),
        version=str(raw.get("version") or ""),
        score=float(score) if score is not None else None,
        document_id=str(raw.get("document_id") or ""),
    )
