"""Signed HttpOnly session cookies using HMAC-SHA256 (stdlib only)."""

import base64
import hashlib
import hmac
import json
import time

SESSION_COOKIE_NAME = "twiggy_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7  # 7 days


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + padding).encode("ascii"))


def _sign(payload_b64: str, secret: str) -> str:
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(sig)


def create_session_cookie_value(
    user_id: str,
    secret: str,
    *,
    max_age_seconds: int = SESSION_MAX_AGE_SECONDS,
    now_ts: int | None = None,
) -> str:
    """Create a signed session token encoding user_id and expiry timestamp."""
    exp = int(time.time() if now_ts is None else now_ts) + max_age_seconds
    payload = json.dumps({"uid": user_id, "exp": exp}, separators=(",", ":")).encode("utf-8")
    payload_b64 = _b64encode(payload)
    signature = _sign(payload_b64, secret)
    return f"{payload_b64}.{signature}"


def verify_session_cookie_value(
    cookie_value: str | None,
    secret: str,
    *,
    now_ts: int | None = None,
) -> str | None:
    """Verify signature and expiry of a session cookie; returns user_id or None."""
    if not cookie_value or "." not in cookie_value:
        return None
    parts = cookie_value.split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig = parts
    expected = _sign(payload_b64, secret)
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(_b64decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    uid = data.get("uid")
    exp = data.get("exp")
    if not isinstance(uid, str) or not isinstance(exp, int):
        return None
    current_ts = int(time.time() if now_ts is None else now_ts)
    if current_ts >= exp:
        return None
    return uid
