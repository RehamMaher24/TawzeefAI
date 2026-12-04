"""Small authenticated API client shared by candidate and HR pages."""

from __future__ import annotations

from typing import Any

import httpx

from ui.api_client import configured_api_base_url


class RecruitmentClient:
    def __init__(self, token: str):
        self.base = configured_api_base_url()
        self.token = token

    def request(self, method: str, path: str, *, json: dict[str, Any] | None = None,
                files: dict[str, Any] | None = None) -> Any:
        response = httpx.request(method, self.base + "/api/v1" + path, timeout=20,
                                  headers={"Authorization": f"Bearer {self.token}"}, json=json, files=files)
        if response.is_error:
            detail = response.json().get("detail", "Request failed")
            raise RuntimeError(str(detail)[:300])
        return response.json() if response.content else None

    def get(self, path: str) -> Any:
        return self.request("GET", path)

    def post(self, path: str, payload: dict[str, Any]) -> Any:
        return self.request("POST", path, json=payload)

