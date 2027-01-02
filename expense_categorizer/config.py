"""All settings live here and come from environment variables (or a local .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from .definitions import DEFAULT_DEFINITIONS, DEFINITIONS

VALID_MODES = ("fake", "jev")


@dataclass(frozen=True)
class Settings:
    # "fake" never calls Jev, so development and tests cost nothing.
    categorizer_mode: str = "fake"
    jev_model: str = "jev-1.13.0"
    definitions_version: str = DEFAULT_DEFINITIONS
    confidence_threshold: float = 0.8
    max_note_length: int = 200
    max_batch_rows: int = 200
    max_upload_bytes: int = 1_000_000
    database_url: str | None = None   # unset = in-memory store (data lost on restart)
    live_total_cap: int = 24000       # hard cap on live calls, all time
    live_daily_cap: int = 2400        # hard cap on live calls per UTC day
    demo_recording: str = "recordings/synthetic_v2.json"  # frozen synthetic answers for demo mode
    api_key: str | None = None  # X-API-Key for stored endpoints; unset = deny all (fail closed)
    rate_demo_per_min: int = 60       # demo requests per minute per IP
    rate_key_per_min: int = 10        # stored POSTs per minute per API key
    rate_ip_backstop_per_min: int = 60  # stored POSTs per minute per IP (backstop)
    rate_authfail_per_min: int = 5    # failed auths per minute per IP before 429
    live_batch_max_rows: int = 10     # rows per batch in jev mode (demo stays at 40)

    def __post_init__(self) -> None:
        if self.categorizer_mode not in VALID_MODES:
            raise ValueError(f"CATEGORIZER_MODE must be one of {VALID_MODES}, got {self.categorizer_mode!r}")
        if self.definitions_version not in DEFINITIONS:
            raise ValueError(f"DEFINITIONS_VERSION must be one of {sorted(DEFINITIONS)}, got {self.definitions_version!r}")
        if not 0.0 <= self.confidence_threshold <= 1.0:
            raise ValueError("CONFIDENCE_THRESHOLD must be between 0 and 1")
        if self.max_note_length < 1 or self.max_batch_rows < 1 or self.max_upload_bytes < 1:
            raise ValueError("size limits must be positive")
        if (self.rate_demo_per_min < 1 or self.rate_key_per_min < 1
                or self.rate_ip_backstop_per_min < 1 or self.rate_authfail_per_min < 1
                or self.live_batch_max_rows < 1):
            raise ValueError("rate limits must be positive")
        if self.live_total_cap < 1 or self.live_daily_cap < 1:
            raise ValueError("live caps must be positive")

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()  # reads a local .env if present; does nothing otherwise
        d = cls()
        return cls(
            categorizer_mode=os.getenv("CATEGORIZER_MODE", d.categorizer_mode).strip().lower(),
            jev_model=os.getenv("JEV_MODEL", d.jev_model),
            definitions_version=os.getenv("DEFINITIONS_VERSION", d.definitions_version),
            confidence_threshold=float(os.getenv("CONFIDENCE_THRESHOLD", d.confidence_threshold)),
            max_note_length=int(os.getenv("MAX_NOTE_LENGTH", d.max_note_length)),
            max_batch_rows=int(os.getenv("MAX_BATCH_ROWS", d.max_batch_rows)),
            max_upload_bytes=int(os.getenv("MAX_UPLOAD_BYTES", d.max_upload_bytes)),
            database_url=(os.getenv("DATABASE_URL") or "").strip() or None,
            live_total_cap=int(os.getenv("LIVE_TOTAL_CAP", d.live_total_cap)),
            live_daily_cap=int(os.getenv("LIVE_DAILY_CAP", d.live_daily_cap)),
            demo_recording=os.getenv("DEMO_RECORDING", d.demo_recording),
            api_key=(os.getenv("API_KEY") or "").strip() or None,
            rate_demo_per_min=int(os.getenv("RATE_DEMO_PER_MIN", d.rate_demo_per_min)),
            rate_key_per_min=int(os.getenv("RATE_KEY_PER_MIN", d.rate_key_per_min)),
            rate_ip_backstop_per_min=int(os.getenv("RATE_IP_BACKSTOP_PER_MIN", d.rate_ip_backstop_per_min)),
            rate_authfail_per_min=int(os.getenv("RATE_AUTHFAIL_PER_MIN", d.rate_authfail_per_min)),
            live_batch_max_rows=int(os.getenv("LIVE_BATCH_MAX_ROWS", d.live_batch_max_rows)),
        )
