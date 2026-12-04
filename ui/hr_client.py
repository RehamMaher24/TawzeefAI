"""HTTP calls the HR screening page needs, built on Team 1's ApiClient.

Kept in its own module so ui/api_client.py (Team 1) stays untouched. Only endpoints that
return a single JSON object are used, because ApiClient._request rejects list responses.
"""

from __future__ import annotations

import re
from typing import Any

from ui.api_client import ApiClient, ApiError

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
NOTE_MAX = 2000  # the API limits status-change notes to 2000 characters


def _check_id(application_id: str) -> str:
    application_id = (application_id or "").strip()
    if not _ID_RE.match(application_id):
        raise ApiError("That is not a valid application ID.")
    return application_id


class HRClient(ApiClient):
    """Application, screening and status calls for signed-in HR staff."""

    def get_application(self, token: str, application_id: str) -> dict[str, Any]:
        app_id = _check_id(application_id)
        return self._request("GET", f"/api/v1/applications/{app_id}", token=token)

    def record_screening(self, token: str, application_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        app_id = _check_id(application_id)
        return self._request("POST", f"/api/v1/applications/{app_id}/screening", token=token, json=payload)

    def change_status(self, token: str, application_id: str, status: str, note: str | None = None) -> dict[str, Any]:
        app_id = _check_id(application_id)
        body: dict[str, Any] = {"status": status}
        if note:
            body["note"] = note[:NOTE_MAX]
        return self._request("POST", f"/api/v1/applications/{app_id}/status", token=token, json=body)
