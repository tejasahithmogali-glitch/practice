"""Environment-driven application settings."""

from __future__ import annotations

import os
from dataclasses import dataclass


_IS_VERCEL = bool(os.getenv("VERCEL"))
_DEFAULT_DB = "sqlite:////tmp/ev_finder.db" if _IS_VERCEL else "sqlite:///./ev_finder.db"
_DEFAULT_BG = "false" if _IS_VERCEL else "true"


@dataclass(frozen=True)
class Settings:
    app_name: str = "EV Charging Slot Finder API"
    app_version: str = "1.0.0"
    database_url: str = os.getenv("DATABASE_URL", _DEFAULT_DB)
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-only-secret-change-in-production")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

    # Booking rules
    hold_duration_seconds: int = int(os.getenv("HOLD_DURATION_SECONDS", "300"))  # 5 min
    checkin_grace_minutes: int = int(os.getenv("CHECKIN_GRACE_MINUTES", "10"))
    slot_duration_minutes: int = int(os.getenv("SLOT_DURATION_MINUTES", "30"))

    # Charger health & fault triage rules
    heartbeat_timeout_seconds: int = int(os.getenv("HEARTBEAT_TIMEOUT_SECONDS", "300"))  # 5 min
    fault_dedupe_hours: int = int(os.getenv("FAULT_DEDUPE_HOURS", "6"))
    fault_window_minutes: int = int(os.getenv("FAULT_WINDOW_MINUTES", "30"))
    fault_suspect_threshold: int = int(os.getenv("FAULT_SUSPECT_THRESHOLD", "2"))
    fault_confirm_threshold: int = int(os.getenv("FAULT_CONFIRM_THRESHOLD", "3"))

    # Wait-time fallback (minutes) when no live SoC telemetry or history exists
    default_session_minutes_dc: float = 28.0
    default_session_minutes_ac: float = 65.0
    overrun_buffer_minutes: float = 3.0

    # Background worker interval
    bg_sweep_interval_seconds: int = int(os.getenv("BG_SWEEP_INTERVAL_SECONDS", "30"))
    enable_bg_worker: bool = os.getenv("ENABLE_BG_WORKER", _DEFAULT_BG).lower() == "true"

    # Production CORS (comma-separated origins, or "*" for open demo)
    allowed_origins: str = os.getenv("ALLOWED_ORIGINS", "*")


settings = Settings()
