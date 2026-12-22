"""Opaque bearer token generation, SHA-256 hashed storage, lookup, and revocation."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiToken

TOKEN_PREFIX = "twg_"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def hash_token(plaintext_token: str) -> str:
    """Return lowercase hex SHA-256 digest of a bearer token."""
    return hashlib.sha256(plaintext_token.encode("utf-8")).hexdigest()


def generate_opaque_token() -> str:
    """Generate a high-entropy opaque bearer token."""
    return f"{TOKEN_PREFIX}{secrets.token_urlsafe(32)}"


async def create_api_token(
    db: AsyncSession,
    user_id: str,
    *,
    name: str = "mcp",
    is_ephemeral: bool = False,
    ttl: timedelta | None = None,
    now: datetime | None = None,
) -> tuple[ApiToken, str]:
    """Create and persist a hashed API token, returning (row, plaintext_shown_once)."""
    current_now = _ensure_utc(now or datetime.now(UTC))
    effective_ttl = ttl if ttl is not None else timedelta(days=30)
    plaintext = generate_opaque_token()
    row = ApiToken(
        user_id=user_id,
        name=name[:100] or "mcp",
        token_hash=hash_token(plaintext),
        is_ephemeral=is_ephemeral,
        expires_at=current_now + effective_ttl,
        created_at=current_now,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row, plaintext


async def lookup_active_token(
    db: AsyncSession,
    plaintext_token: str,
    *,
    now: datetime | None = None,
) -> ApiToken | None:
    """Look up an active (unrevoked, unexpired) ApiToken by SHA-256 hash."""
    if not plaintext_token or not plaintext_token.strip():
        return None
    current_now = _ensure_utc(now or datetime.now(UTC))
    digest = hash_token(plaintext_token.strip())
    result = await db.execute(
        select(ApiToken).where(
            ApiToken.token_hash == digest,
            ApiToken.revoked_at.is_(None),
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        return None
    if _ensure_utc(row.expires_at) <= current_now:
        return None
    return row


async def list_user_tokens(db: AsyncSession, user_id: str) -> list[ApiToken]:
    """List non-ephemeral API tokens for a user (never exposing token hashes)."""
    result = await db.execute(
        select(ApiToken)
        .where(ApiToken.user_id == user_id, ApiToken.is_ephemeral.is_(False))
        .order_by(ApiToken.created_at.desc())
    )
    return list(result.scalars().all())


async def revoke_user_token(
    db: AsyncSession,
    user_id: str,
    token_id: str,
    *,
    now: datetime | None = None,
) -> bool:
    """Revoke a token belonging to user_id. Returns True if revoked, False if not found."""
    current_now = _ensure_utc(now or datetime.now(UTC))
    result = await db.execute(
        update(ApiToken)
        .where(
            ApiToken.id == token_id,
            ApiToken.user_id == user_id,
            ApiToken.revoked_at.is_(None),
        )
        .values(revoked_at=current_now)
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    return result.rowcount == 1
