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
    expected = request.app.state.settings.api_key
    if not expected or not provided:
        raise HTTPException(401, _DENIED)
    # Bytes: str comparison raises TypeError on non-ASCII input.
    if not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(401, _DENIED)
