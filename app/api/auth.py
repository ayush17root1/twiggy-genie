"""Auth, profile, API token management, and eval-token REST endpoints."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    CreateTokenRequest,
    CreateTokenResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    SignupRequest,
    TokenMetadataResponse,
)
from app.auth.deps import eval_rate_limiter, require_current_user_id
from app.auth.service import (
    authenticate_user,
    create_eval_user_and_token,
    get_profile,
    signup_user,
    update_profile,
)
from app.auth.sessions import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_cookie_value,
)
from app.auth.tokens import create_api_token, list_user_tokens, revoke_user_token
from app.commerce.errors import CommerceError
from app.config import get_settings
from app.db.models import Profile, User
from app.db.session import get_db
from app.genie.memory import compute_order_favorites

router = APIRouter(prefix="/api", tags=["auth"])


def _set_session_cookie(response: Response, user_id: str) -> None:
    settings = get_settings()
    value = create_session_cookie_value(user_id, settings.session_secret)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=value,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def _profile_response(
    user: User,
    profile: Profile,
    *,
    untracked_warning: str | None = None,
) -> ProfileResponse:
    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        is_eval=user.is_eval,
        diet=profile.diet,  # type: ignore[arg-type]
        allergens=list(profile.allergens or []),
        default_budget=profile.default_budget,
        city=profile.city,
        address=profile.address,
        lat=profile.lat,
        lng=profile.lng,
        untracked_warning=untracked_warning,
    )


@router.post("/auth/signup", response_model=ProfileResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    body: SignupRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ProfileResponse:
    user, profile = await signup_user(
        db,
        email=body.email,
        password=body.password,
        city=body.city,
        diet=body.diet,
        allergens=body.allergens,
        default_budget=body.default_budget,
        address=body.address,
        lat=body.lat,
        lng=body.lng,
    )
    _set_session_cookie(response, user.id)
    return _profile_response(user, profile)


@router.post("/auth/login", response_model=ProfileResponse)
async def login(
    body: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ProfileResponse:
    user = await authenticate_user(db, email=body.email, password=body.password)
    profile = await get_profile(db, user.id)
    _set_session_cookie(response, user.id)
    return _profile_response(user, profile)


@router.post("/auth/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/profile", response_model=ProfileResponse)
async def read_profile(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ProfileResponse:
    user = await db.get(User, user_id)
    if user is None:
        raise CommerceError("NOT_FOUND", "User not found.", status_code=404)
    profile = await get_profile(db, user_id)
    return _profile_response(user, profile)


@router.get("/profile/favorites")
async def read_profile_favorites(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, list[dict]]:
    """G2 preference memory: top past non-cancelled dishes (re-validated before ordering)."""
    favorites = await compute_order_favorites(db, user_id, limit=5)
    return {"favorites": favorites}


@router.put("/profile", response_model=ProfileResponse)
async def write_profile(
    body: ProfileUpdateRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ProfileResponse:
    user = await db.get(User, user_id)
    if user is None:
        raise CommerceError("NOT_FOUND", "User not found.", status_code=404)
    profile, untracked_warning = await update_profile(
        db,
        user_id,
        diet=body.diet,
        allergens=body.allergens,
        default_budget=body.default_budget,
        clear_default_budget=body.clear_default_budget,
        city=body.city,
        address=body.address,
        lat=body.lat,
        lng=body.lng,
    )
    return _profile_response(user, profile, untracked_warning=untracked_warning)


@router.get("/tokens", response_model=list[TokenMetadataResponse])
async def list_tokens(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[TokenMetadataResponse]:
    rows = await list_user_tokens(db, user_id)
    return [
        TokenMetadataResponse(
            id=row.id,
            name=row.name,
            expires_at=row.expires_at.isoformat(),
            revoked_at=row.revoked_at.isoformat() if row.revoked_at else None,
            created_at=row.created_at.isoformat(),
        )
        for row in rows
    ]


@router.post("/tokens", response_model=CreateTokenResponse, status_code=status.HTTP_201_CREATED)
async def issue_token(
    body: CreateTokenRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CreateTokenResponse:
    row, plaintext = await create_api_token(
        db,
        user_id,
        name=body.name,
        is_ephemeral=False,
        ttl=timedelta(days=body.ttl_days),
    )
    return CreateTokenResponse(
        id=row.id,
        name=row.name,
        token=plaintext,
        expires_at=row.expires_at.isoformat(),
        revoked_at=None,
        created_at=row.created_at.isoformat(),
    )


@router.delete("/tokens/{token_id}")
async def revoke_token(
    token_id: str,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, bool]:
    revoked = await revoke_user_token(db, user_id, token_id)
    if not revoked:
        raise CommerceError("NOT_FOUND", "Token not found.", status_code=404)
    return {"revoked": True}


@router.post("/eval/token", response_model=EvalTokenResponse)
async def issue_eval_token(
    body: EvalTokenRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> EvalTokenResponse:
    """Required contract: create a fresh eval user and return its MCP bearer token."""
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    if not eval_rate_limiter.check(client_ip, limit_per_min=settings.eval_rate_limit_per_min):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="RATE_LIMITED: Too many eval token requests. Try again shortly.",
        )

    _, plaintext = await create_eval_user_and_token(
        db,
        diet=body.diet,
        allergens=body.allergens,
        city=body.city,
        budget=body.budget,
    )
    return EvalTokenResponse(token=plaintext)
