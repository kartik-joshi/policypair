"""Protection for a public demo that spends a real API key.

All configuration is by environment variable (see DEPLOY.md):
  PP_RATE_PER_MIN    /api/ask requests per client IP per minute      (default 8)
  PP_DAILY_BUDGET    uncached answers per UTC day, 0 = unlimited      (default 200)
  PP_DEMO_USER/PP_DEMO_PASSWORD   if both set, HTTP Basic auth on everything but /api/health
  PP_TRUST_PROXY     1 = take the client IP from X-Forwarded-For (Cloud Run, Azure)
  PP_TRUSTED_HOPS    proxies you run in front of the app (default 1)
"""
from __future__ import annotations

import base64
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; "
                                "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
                                "form-action 'self'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class RateLimiter:
    """Sliding one-minute window per key."""

    def __init__(self, per_minute: int, clock=time.monotonic):
        self.per_minute = per_minute
        self.clock = clock
        self.max_keys = 10_000
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        """(allowed, seconds until the next slot frees)."""
        if self.per_minute <= 0:
            return True, 0
        now = self.clock()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] >= 60:
                q.popleft()
            if len(q) >= self.per_minute:
                return False, max(1, int(60 - (now - q[0])) + 1)
            q.append(now)
            if len(self.hits) > self.max_keys:    # bound memory under a flood of IPs
                for k in [k for k, v in self.hits.items() if not v or now - v[-1] >= 60]:
                    del self.hits[k]
            return True, 0


class DailyBudget:
    """Caps uncached (billed) answers per UTC day."""

    def __init__(self, limit: int, today=lambda: datetime.now(timezone.utc).date()):
        self.limit = limit
        self.today = today
        self.day = today()
        self.used = 0
        self.lock = threading.Lock()

    def _roll(self):
        d = self.today()
        if d != self.day:
            self.day, self.used = d, 0

    def available(self, n: int = 1) -> bool:
        with self.lock:
            self._roll()
            return self.limit <= 0 or self.used + n <= self.limit

    def spend(self, n: int = 1) -> None:
        with self.lock:
            self._roll()
            self.used += n

    def status(self) -> dict:
        with self.lock:
            self._roll()
            return {"limit": self.limit, "used": self.used, "day": self.day.isoformat()}


def client_ip(request, trust_proxy: bool, hops: int = 1) -> str:
    """Each proxy APPENDS the address it saw, so only the last `hops` entries are ours.
    Anything further left was sent by the client and can be forged to dodge the limit."""
    if trust_proxy:
        parts = [p.strip() for p in ",".join(request.headers.getlist("x-forwarded-for")).split(",")]
        parts = [p for p in parts if p]
        if parts:
            return parts[-min(max(hops, 1), len(parts))]
    return request.client.host if request.client else "unknown"


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp


class BasicAuth(BaseHTTPMiddleware):
    """Optional shared-password gate for a private demo. /api/health stays open for probes."""

    def __init__(self, app, user: str, password: str):
        super().__init__(app)
        self.user, self.password = user.encode(), password.encode()

    async def dispatch(self, request, call_next):
        if request.url.path == "/api/health":
            return await call_next(request)
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("basic "):
            try:
                u, _, p = base64.b64decode(auth[6:]).partition(b":")
            except ValueError:
                u, p = b"", b""
            if secrets.compare_digest(u, self.user) and secrets.compare_digest(p, self.password):
                return await call_next(request)
        return Response("Authentication required", status_code=401,
                        headers={"WWW-Authenticate": 'Basic realm="PolicyPair demo", charset="UTF-8"'})


def problem(status: int, code: str, message: str, retry_after: int | None = None) -> JSONResponse:
    """Error body with a stable `code`, which the UI translates into EN or FR."""
    return JSONResponse({"detail": message, "code": code}, status_code=status,
                        headers={"Retry-After": str(retry_after)} if retry_after else None)
