"""API-key guard for stored endpoints. Missing, wrong, or unconfigured key: identical 401."""
from __future__ import annotations

import hmac

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)  # adds the Authorize button in /docs

_DENIED = "Invalid or missing API key."


def require_api_key(
    request: Request, provided: str | None = Depends(api_key_header)
) -> None:
    from .limits import WINDOW_S, client_ip, deny_429

    settings = request.app.state.settings
    limiter = request.app.state.limiter
    # Too many failures from this IP: 429 for the whole IP until the window passes.
    wait = limiter.blocked_for(f"authfail:{client_ip(request)}",
                               settings.rate_authfail_per_min, WINDOW_S)
    if wait > 0:
        raise deny_429("Too many failed attempts. Slow down for a minute.", wait)
    expected = settings.api_key
    if expected and provided and hmac.compare_digest(
            provided.encode("utf-8"), expected.encode("utf-8")):  # bytes: str raises on non-ASCII
        return
    limiter.allow(f"authfail:{client_ip(request)}", settings.rate_authfail_per_min, WINDOW_S)
    raise HTTPException(401, _DENIED)
