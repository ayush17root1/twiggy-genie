"""Deterministic clock helper supporting TWIGGY_NOW for local tests and evals."""

import os
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.config import Settings, get_settings

IST = ZoneInfo("Asia/Kolkata")


def parse_timestamp(raw: str) -> datetime:
    """Parse an ISO-8601 timestamp string into a UTC-aware datetime."""
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        # Assume IST if a local test supplies a naive timestamp.
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(UTC)


def get_now(
    override: datetime | None = None,
    *,
    settings: Settings | None = None,
) -> datetime:
    """Return current UTC-aware datetime.

    Precedence:
    1. Explicit `override` parameter (unit/integration tests).
    2. `TWIGGY_NOW` env var (local eval server; NEVER set in production).
    3. `settings.twiggy_now` if configured.
    4. Real UTC wall clock.
    """
    if override is not None:
        return override.astimezone(UTC) if override.tzinfo else override.replace(tzinfo=UTC)

    env_now = os.getenv("TWIGGY_NOW")
    if env_now and env_now.strip():
        return parse_timestamp(env_now)

    cfg = settings or get_settings()
    if cfg.twiggy_now and cfg.twiggy_now.strip():
        return parse_timestamp(cfg.twiggy_now)

    return datetime.now(UTC)


def to_ist(dt: datetime) -> datetime:
    """Convert a datetime to Asia/Kolkata (IST)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC).astimezone(IST)
    return dt.astimezone(IST)
