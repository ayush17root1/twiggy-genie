"""Pure confirmation gate helpers (TTL, version/price checks, >Rs.2,000, explicit yes)."""

import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

DEFAULT_CONFIRMATION_TTL_SECONDS = 300
DEFAULT_HIGH_VALUE_THRESHOLD = 2000

# Strict whole-message affirmatives allowed to trigger place_order in Genie.
# Qualified phrases like "yes but make it two" MUST return False.
_AFFIRMATIVE_RE = re.compile(
    r"^(?:"
    r"yes|yes\s+please|yep|yeah|yup|"
    r"confirm|confirmed|confirm\s+order|confirm\s+it|"
    r"place\s+it|place\s+(?:the\s+)?order|order\s+it|"
    r"go\s+ahead|proceed|"
    r"ok|okay|sure|"
    r"haan|han|ha|haanji|hanji|haan\s+ji|"
    r"kar\s+do|kardo|order\s+kar\s+do|confirm\s+kar\s+do|haan\s+kar\s+do|"
    r"theek\s+hai|thik\s+hai"
    r")$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ConfirmationRecord:
    id: str
    user_id: str
    cart_id: str
    cart_version: int
    total: int
    high_value: bool
    expires_at: datetime
    used_at: datetime | None = None


@dataclass(frozen=True)
class ConfirmationCheckResult:
    ok: bool
    code: str | None = None
    reason: str | None = None
    requires_high_value: bool = False


def generate_confirmation_id() -> str:
    """Generate a cryptographically random opaque confirmation identifier."""
    return f"conf_{secrets.token_urlsafe(24)}"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def compute_expiry(
    now: datetime,
    ttl_seconds: int = DEFAULT_CONFIRMATION_TTL_SECONDS,
) -> datetime:
    """Compute UTC expiration timestamp from current time and TTL."""
    if ttl_seconds <= 0:
        raise ValueError(f"ttl_seconds must be positive, got {ttl_seconds}")
    return _ensure_utc(now) + timedelta(seconds=ttl_seconds)


def requires_high_value_confirmation(
    total: int,
    threshold: int = DEFAULT_HIGH_VALUE_THRESHOLD,
) -> bool:
    """Return True strictly when total exceeds the high-value threshold (> Rs. 2,000)."""
    return total > threshold


def validate_confirmation(
    record: ConfirmationRecord | None,
    *,
    user_id: str,
    cart_id: str,
    cart_version: int,
    current_total: int,
    now: datetime,
    confirm_high_value: bool = False,
    threshold: int = DEFAULT_HIGH_VALUE_THRESHOLD,
) -> ConfirmationCheckResult:
    """Validate ownership, single-use, expiry, cart version, price, and >Rs.2,000 gate.

    Note: Phase 3 commerce layer MUST still execute the atomic conditional UPDATE
    (`WHERE id = :id AND user_id = :uid AND used_at IS NULL AND expires_at > :now`)
    and verify `rowcount == 1` to guarantee race-free single use.
    """
    if record is None or record.user_id != user_id:
        return ConfirmationCheckResult(
            ok=False,
            code="NOT_FOUND",
            reason="Confirmation ID not found.",
        )

    if record.used_at is not None:
        return ConfirmationCheckResult(
            ok=False,
            code="CONFIRMATION_USED",
            reason="Confirmation ID has already been used.",
        )

    if _ensure_utc(now) >= _ensure_utc(record.expires_at):
        return ConfirmationCheckResult(
            ok=False,
            code="CONFIRMATION_EXPIRED",
            reason="Confirmation ID has expired. Call preview_order again.",
        )

    if record.cart_id != cart_id or record.cart_version != cart_version:
        return ConfirmationCheckResult(
            ok=False,
            code="CONFIRMATION_STALE",
            reason="Cart changed after preview. Call preview_order again.",
        )

    if record.total != current_total:
        return ConfirmationCheckResult(
            ok=False,
            code="PRICE_CHANGED",
            reason=(
                f"Cart total changed from ₹{record.total} to ₹{current_total}. "
                "Call preview_order again."
            ),
        )

    is_high_value = record.high_value or requires_high_value_confirmation(current_total, threshold)
    if is_high_value and not confirm_high_value:
        return ConfirmationCheckResult(
            ok=False,
            code="HIGH_VALUE_CONFIRMATION_REQUIRED",
            reason=(
                f"Order total ₹{current_total} is above ₹{threshold}. "
                "Ask the user for a second explicit confirmation before setting "
                "confirm_high_value=true."
            ),
            requires_high_value=True,
        )

    return ConfirmationCheckResult(ok=True, requires_high_value=is_high_value)


def is_explicit_affirmative(message: str) -> bool:
    """Return True only for unambiguous whole-message confirmations.

    Qualified messages like 'yes but make it two' return False so Genie cancels
    the pending confirmation and lets the user modify their cart.
    """
    if not isinstance(message, str):
        return False
    # Strip trailing/leading punctuation and collapse internal whitespace.
    cleaned = re.sub(r"[.!?,।]+", " ", message).strip()
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return False
    return bool(_AFFIRMATIVE_RE.match(cleaned))
