"""Small in-process rate limiter for the API.

It protects login, AI generation, live search and upload endpoints from bursts and abuse.
Limits are per client IP and per minute. For multi-worker deployments the limit is per
worker process, which is enough to stop accidental floods and simple abuse on free hosting.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

AUTH_PATHS = ("/api/auth/login", "/api/auth/register", "/api/auth/forgot-password", "/api/auth/reset-password")
UPLOAD_PATHS = ("/api/documents/upload", "/api/documents/paste", "/api/documents/url", "/api/books/admin/books")
SEARCH_PATHS = ("/api/books/discover/live", "/api/books/external/search")
AI_HINTS = ("/ai/", "/generate", "/messages", "/translate", "/regenerate", "/recommend", "/quick", "/decks", "/quizzes")


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64] or "unknown"
    return (request.client.host if request.client else "unknown")[:64]


def bucket_for(path: str, method: str) -> str:
    if method == "GET":
        if path in SEARCH_PATHS:
            return "search"
        return "global"
    if path in AUTH_PATHS:
        return "auth"
    if any(path.startswith(p) for p in UPLOAD_PATHS):
        return "upload"
    if path in SEARCH_PATHS:
        return "search"
    if path.startswith("/api/") and any(h in path for h in AI_HINTS):
        return "ai"
    return "global"


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: tuple[str, str], limit: int, window: float = 60.0) -> tuple[bool, int]:
        now = time.time()
        with self._lock:
            dq = self._hits[key]
            while dq and now - dq[0] > window:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(window - (now - dq[0])) + 1)
                return False, retry_after
            dq.append(now)
            if len(self._hits) > 20000:  # trim stale keys if the process runs for a long time
                for k in list(self._hits)[:5000]:
                    if not self._hits[k]:
                        self._hits.pop(k, None)
            return True, 0

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def _limit_for(bucket: str, settings) -> int:
    return int({
        "auth": settings.rate_limit_auth,
        "ai": settings.rate_limit_ai,
        "search": settings.rate_limit_search,
        "upload": settings.rate_limit_upload,
    }.get(bucket, settings.rate_limit_global))


def check_rate_limit(request: Request, settings) -> JSONResponse | None:
    if not settings.rate_limit_enabled:
        return None
    path = request.url.path
    if not path.startswith("/api/"):
        return None
    bucket = bucket_for(path, request.method)
    ip = client_ip(request)
    ok, retry_after = limiter.allow((bucket, ip), _limit_for(bucket, settings))
    if ok:
        return None
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please wait a moment and try again."},
        headers={"Retry-After": str(retry_after)},
    )
