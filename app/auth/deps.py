"""FastAPI authentication dependencies and eval-token rate limiter."""

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.sessions import SESSION_COOKIE_NAME, verify_session_cookie_value
from app.auth.tokens import lookup_active_token
from app.config import get_settings
from app.db.models import User
from app.db.session import get_db


def _extract_bearer_token(request: Request) -> str | None:
    auth_header = request.headers.get("authorization")
    if not auth_header:
        return None
    parts = auth_header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


async def require_bearer_user_id(
    request: Request,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> str:
    """Strictly require a valid Authorization: Bearer token (401 otherwise)."""
    token = _extract_bearer_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="UNAUTHORIZED: Missing bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    row = await lookup_active_token(db, token)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="UNAUTHORIZED: Invalid, expired, or revoked token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return row.user_id


async def require_current_user_id(
    request: Request,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> str:
    """Authenticate via Authorization: Bearer token OR signed HttpOnly session cookie."""
    bearer = _extract_bearer_token(request)
    if bearer is not None:
        row = await lookup_active_token(db, bearer)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="UNAUTHORIZED: Invalid, expired, or revoked token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return row.user_id

    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie:
        user_id = verify_session_cookie_value(cookie, get_settings().session_secret)
        if user_id is not None:
            user = await db.get(User, user_id)
            if user is not None:
                return user.id

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="UNAUTHORIZED: Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_optional_user_id(
    request: Request,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> str | None:
    """Return authenticated user_id when valid credentials are present, else None."""
    bearer = _extract_bearer_token(request)
    if bearer is not None:
        row = await lookup_active_token(db, bearer)
        return row.user_id if row is not None else None

    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie:
        user_id = verify_session_cookie_value(cookie, get_settings().session_secret)
        if user_id is not None:
            user = await db.get(User, user_id)
            return user.id if user is not None else None
    return None


class SlidingWindowRateLimiter:
    """Simple per-process sliding-window limiter for POST /api/eval/token."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, *, limit_per_min: int) -> bool:
        now = time.monotonic()
        cutoff = now - 60.0
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit_per_min:
            return False
        bucket.append(now)
        return True

    def reset(self) -> None:
        self._hits.clear()


eval_rate_limiter = SlidingWindowRateLimiter()
