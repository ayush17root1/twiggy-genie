"""In-memory short-lived MCP session token cache for Genie (never sent to browser/model)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.tokens import create_api_token
from app.config import Settings, get_settings


class SessionTokenStore:
    """Caches plaintext ephemeral bearer tokens in server memory only, keyed by chat session_id.

    Tokens in the DB are stored SHA-256 hashed, so Genie cannot recover an existing token.
    After a process restart, the cache is empty and Genie transparently mints a new token.
    """

    def __init__(self) -> None:
        self._tokens: dict[str, tuple[str, str, datetime]] = {}

    async def get_or_mint(
        self,
        db: AsyncSession,
        *,
        session_id: str,
        user_id: str,
        settings: Settings | None = None,
        now: datetime | None = None,
    ) -> str:
        cfg = settings or get_settings()
        current_now = (now or datetime.now(UTC)).astimezone(UTC)
        cached = self._tokens.get(session_id)
        if cached is not None:
            cached_uid, plaintext, expires_at = cached
            if cached_uid == user_id and expires_at > current_now + timedelta(seconds=60):
                return plaintext

        ttl = timedelta(hours=max(1, cfg.session_token_ttl_hours))
        row, plaintext = await create_api_token(
            db,
            user_id,
            name=f"genie:{session_id[:8]}",
            is_ephemeral=True,
            ttl=ttl,
            now=current_now,
        )
        exp = row.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=UTC)
        self._tokens[session_id] = (user_id, plaintext, exp.astimezone(UTC))
        return plaintext

    def drop(self, session_id: str) -> None:
        self._tokens.pop(session_id, None)

    def clear(self) -> None:
        self._tokens.clear()


session_token_store = SessionTokenStore()
