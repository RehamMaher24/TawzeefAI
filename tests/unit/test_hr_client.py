"""Tests for ui/hr_client.py using a fake HTTP transport (no server needed)."""

import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # make `ui` importable

from ui.api_client import ApiError
from ui.hr_client import HRClient


def make_client(handler):
    return HRClient("http://test", http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_get_application_sends_bearer_token_to_the_right_path():
    seen = {}

    def handler(request):
        seen["method"], seen["path"], seen["auth"] = request.method, request.url.path, request.headers["authorization"]
        return httpx.Response(200, json={"id": "a1", "status": "applied"})

    out = make_client(handler).get_application("tok", "a1")
    assert out["status"] == "applied"
    assert seen == {"method": "GET", "path": "/api/v1/applications/a1", "auth": "Bearer tok"}


def test_record_screening_posts_the_payload():
    seen = {}

    def handler(request):
        seen["path"], seen["body"] = request.url.path, json.loads(request.content)
        return httpx.Response(200, json={"id": "s1"})

    make_client(handler).record_screening("tok", "a1", {"score": 0.5, "breakdown": {}})
    assert seen["path"] == "/api/v1/applications/a1/screening"
    assert seen["body"] == {"score": 0.5, "breakdown": {}}


def test_change_status_sends_status_and_note():
    seen = {}

    def handler(request):
        seen["path"], seen["body"] = request.url.path, json.loads(request.content)
        return httpx.Response(200, json={"status": "rejected"})

    make_client(handler).change_status("tok", "a1", "rejected", "Not enough experience")
    assert seen["path"] == "/api/v1/applications/a1/status"
    assert seen["body"] == {"status": "rejected", "note": "Not enough experience"}


def test_note_is_cut_to_the_api_limit():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"status": "rejected"})

    make_client(handler).change_status("tok", "a1", "rejected", "x" * 5000)
    assert len(seen["body"]["note"]) == 2000


def test_backend_error_message_is_passed_through():
    def handler(request):
        return httpx.Response(409, json={"detail": "Status transition is not allowed"})

    with pytest.raises(ApiError) as err:
        make_client(handler).change_status("tok", "a1", "hired")
    assert err.value.status_code == 409  # the page words this one itself (see friendly_message)


def test_unsafe_application_ids_are_refused_before_any_request():
    def handler(request):  # pragma: no cover - must never be reached
        raise AssertionError("no request should be sent")

    client = make_client(handler)
    for bad in ["", "../auth/me", "a/b", "a b", "x" * 65]:
        with pytest.raises(ApiError):
            client.get_application("tok", bad)
