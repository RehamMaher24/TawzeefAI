import json
import logging
import threading
import time
from collections import OrderedDict
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders

from app.core.config import get_settings

logger = logging.getLogger("tawzeefai.requests")


class RequestProtectionMiddleware:
    def __init__(self, app):
        self.app = app
        self.buckets = OrderedDict()
        self.lock = threading.Lock()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = get_settings()
        path = scope["path"]
        request_id = str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        started = time.monotonic()
        login = path.endswith("/auth/token")
        limit = settings.login_rate_limit_per_minute if login else settings.rate_limit_per_minute
        peer = scope.get("client") or ("unknown", 0)
        key = (peer[0], "login" if login else "api")
        blocked = False
        if not path.startswith("/health") and scope["method"] != "OPTIONS":
            with self.lock:
                bucket = self.buckets.get(key)
                if bucket is None or started - bucket[0] >= 60:
                    bucket = [started, 0]
                    self.buckets[key] = bucket
                bucket[1] += 1
                blocked = bucket[1] > limit
                self.buckets.move_to_end(key)
                while len(self.buckets) > 10000:
                    self.buckets.popitem(last=False)
        status_code = 500

        async def protected_send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Cache-Control"] = "no-store"
            await send(message)

        if blocked:
            body = json.dumps({"detail": "Too many requests. Please try again in a minute."}).encode()
            await protected_send({"type": "http.response.start", "status": 429, "headers": [
                (b"content-type", b"application/json"), (b"retry-after", b"60")
            ]})
            await protected_send({"type": "http.response.body", "body": body})
            return
        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length:
            try:
                oversized = int(content_length) > settings.max_upload_bytes + 1024 * 1024
            except ValueError:
                oversized = True
            if oversized:
                body = b'{"detail":"Request body exceeds the upload limit."}'
                await protected_send({"type": "http.response.start", "status": 413, "headers": [
                    (b"content-type", b"application/json")
                ]})
                await protected_send({"type": "http.response.body", "body": body})
                return
        try:
            await self.app(scope, receive, protected_send)
        finally:
            logger.info(json.dumps({
                "event": "http_request", "request_id": request_id,
                "method": scope["method"], "path": path,
                "status": status_code, "duration_ms": round((time.monotonic() - started) * 1000, 2),
            }))
