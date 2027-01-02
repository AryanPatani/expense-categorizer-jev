"""Rate-limit dependencies. Limits come from Settings; the limiter lives on
app.state so each app instance has its own counters."""
from __future__ import annotations

import math

from fastapi import HTTPException, Request

WINDOW_S = 60.0


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def deny_429(detail: str, retry_after: float) -> HTTPException:
    return HTTPException(429, detail, headers={"Retry-After": str(max(math.ceil(retry_after), 1))})


def check(request: Request, key: str, limit: int, detail: str) -> None:
    allowed, retry_after = request.app.state.limiter.allow(key, limit, WINDOW_S)
    if not allowed:
        raise deny_429(detail, retry_after)


def require_demo_limit(request: Request) -> None:
    check(request, f"demo:{client_ip(request)}", request.app.state.settings.rate_demo_per_min,
          "Demo rate limit exceeded. Slow down for a minute.")


def require_expenses_limit(request: Request) -> None:
    settings = request.app.state.settings
    key = request.headers.get("x-api-key", "")  # auth already passed, so this is the valid key
    check(request, f"key:{key}", settings.rate_key_per_min,
          "Rate limit exceeded. Slow down for a minute.")
    check(request, f"ipx:{client_ip(request)}", settings.rate_ip_backstop_per_min,
          "Rate limit exceeded. Slow down for a minute.")
