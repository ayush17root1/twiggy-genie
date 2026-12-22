"""Auth business logic: signup, login, profile updates, and eval-user provisioning."""

from collections.abc import Iterable
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import create_api_token
from app.commerce.errors import CommerceError
from app.config import VALID_CITIES, get_settings
from app.db.models import Cart, Profile, Restaurant, User
from app.safety.allergens import normalize_allergens
from app.safety.diet import normalize_diet

# Case-insensitive lookup map -> canonical dataset spelling.
_CITY_LOOKUP: dict[str, str] = {city.lower(): city for city in VALID_CITIES}


def normalize_city(city: str) -> str:
    """Match city case-insensitively against VALID_CITIES or raise 422 CommerceError."""
    if not isinstance(city, str):
        raise CommerceError(
            "INVALID_CITY",
            f"Unknown city. Valid cities: {', '.join(VALID_CITIES)}.",
            status_code=422,
        )
    matched = _CITY_LOOKUP.get(city.strip().lower())
    if matched is None:
        raise CommerceError(
            "INVALID_CITY",
            f"Unknown city {city!r}. Valid cities: {', '.join(VALID_CITIES)}.",
            status_code=422,
        )
    return matched


async def get_city_centroid(db: AsyncSession, city: str) -> tuple[float, float]:
    """Compute centroid (avg lat, avg lng) of seeded restaurants in city."""
    canonical = normalize_city(city)
    result = await db.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(
            Restaurant.city == canonical
        )
    )
    row = result.one()
    avg_lat, avg_lng = row[0], row[1]
    if avg_lat is None or avg_lng is None:
        raise CommerceError(
            "CITY_NOT_SEEDED",
            f"No restaurants seeded for city {canonical!r}.",
            status_code=503,
        )
    return float(avg_lat), float(avg_lng)


async def list_city_localities(db: AsyncSession, city: str | None = None) -> list[dict]:
    """Return city centroids and restaurant localities so web users can pick coordinates."""
    cities = [normalize_city(city)] if city else list(VALID_CITIES)
    output: list[dict] = []
    for c in cities:
        res = await db.execute(
            select(Restaurant.id, Restaurant.name, Restaurant.lat, Restaurant.lng)
            .where(Restaurant.city == c)
            .order_by(Restaurant.name)
        )
        rows = res.all()
        if not rows:
            continue
        clat = sum(r.lat for r in rows) / len(rows)
        clng = sum(r.lng for r in rows) / len(rows)
        output.append(
            {
                "city": c,
                "centroid": {"lat": round(clat, 6), "lng": round(clng, 6)},
                "localities": [
                    {
                        "id": r.id,
                        "label": f"Near {r.name}",
                        "lat": r.lat,
                        "lng": r.lng,
                    }
                    for r in rows
                ],
            }
        )
    return output


def _normalize_profile_allergens(raw: Iterable[str]) -> tuple[list[str], str | None]:
    norm = normalize_allergens(raw)
    # Keep both tracked canonical allergens and any explicit untracked tokens so warnings persist.
    combined = sorted(set(norm.canonical) | set(norm.untracked))
    return combined, norm.warning


async def signup_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    city: str,
    diet: str = "veg",
    allergens: Iterable[str] = (),
    default_budget: int | None = None,
    address: str = "",
    lat: float | None = None,
    lng: float | None = None,
) -> tuple[User, Profile]:
    """Create a regular web user with hashed password, profile, and empty cart."""
    clean_email = email.strip().lower()
    if not clean_email or "@" not in clean_email:
        raise CommerceError("INVALID_EMAIL", "A valid email address is required.", status_code=422)
    if len(password) < 8:
        raise CommerceError(
            "WEAK_PASSWORD", "Password must be at least 8 characters.", status_code=422
        )

    existing = await db.execute(select(User).where(User.email == clean_email))
    if existing.scalar_one_or_none() is not None:
        raise CommerceError(
            "EMAIL_EXISTS", "An account with this email already exists.", status_code=409
        )

    try:
        canonical_diet = normalize_diet(diet)
    except ValueError as exc:
        raise CommerceError("INVALID_DIET", str(exc), status_code=422) from exc

    canonical_city = normalize_city(city)
    if lat is not None and lng is not None:
        user_lat, user_lng = float(lat), float(lng)
    else:
        user_lat, user_lng = await get_city_centroid(db, canonical_city)

    combined_allergens, _ = _normalize_profile_allergens(allergens)

    user = User(
        email=clean_email,
        password_hash=hash_password(password),
        is_eval=False,
    )
    db.add(user)
    await db.flush()

    profile = Profile(
        user_id=user.id,
        diet=canonical_diet,
        allergens=combined_allergens,
        default_budget=default_budget,
        city=canonical_city,
        address=address.strip()[:255] or f"{canonical_city} city centre",
        lat=user_lat,
        lng=user_lng,
    )
    db.add(profile)
    db.add(Cart(user_id=user.id))
    await db.commit()
    await db.refresh(user)
    await db.refresh(profile)
    return user, profile


async def authenticate_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
) -> User:
    """Verify email/password credentials or raise 401 CommerceError."""
    clean_email = email.strip().lower()
    result = await db.execute(select(User).where(User.email == clean_email))
    user = result.scalar_one_or_none()
    if user is None or not user.password_hash or not verify_password(user.password_hash, password):
        raise CommerceError("INVALID_CREDENTIALS", "Invalid email or password.", status_code=401)
    return user


async def get_profile(db: AsyncSession, user_id: str) -> Profile:
    """Load a user's profile or raise 404 CommerceError."""
    profile = await db.get(Profile, user_id)
    if profile is None:
        raise CommerceError("NOT_FOUND", "User profile not found.", status_code=404)
    return profile


async def update_profile(
    db: AsyncSession,
    user_id: str,
    *,
    diet: str | None = None,
    allergens: Iterable[str] | None = None,
    default_budget: int | None = None,
    clear_default_budget: bool = False,
    city: str | None = None,
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> tuple[Profile, str | None]:
    """Update a user's persisted profile (never callable via MCP tools)."""
    profile = await get_profile(db, user_id)
    untracked_warning: str | None = None

    if diet is not None:
        try:
            profile.diet = normalize_diet(diet)
        except ValueError as exc:
            raise CommerceError("INVALID_DIET", str(exc), status_code=422) from exc

    if allergens is not None:
        combined, untracked_warning = _normalize_profile_allergens(allergens)
        profile.allergens = combined

    if clear_default_budget:
        profile.default_budget = None
    elif default_budget is not None:
        if default_budget < 0:
            raise CommerceError("INVALID_BUDGET", "Budget must be non-negative.", status_code=422)
        profile.default_budget = default_budget

    city_changed = False
    if city is not None:
        canonical_city = normalize_city(city)
        city_changed = canonical_city != profile.city
        profile.city = canonical_city

    if address is not None:
        profile.address = address.strip()[:255]

    if lat is not None and lng is not None:
        profile.lat = float(lat)
        profile.lng = float(lng)
    elif city_changed:
        clat, clng = await get_city_centroid(db, profile.city)
        profile.lat = clat
        profile.lng = clng

    await db.commit()
    await db.refresh(profile)
    return profile, untracked_warning


async def create_eval_user_and_token(
    db: AsyncSession,
    *,
    diet: str,
    allergens: Iterable[str],
    city: str,
    budget: int | None = None,
) -> tuple[User, str]:
    """Exact contract for POST /api/eval/token: fresh user at city centroid + bearer token."""
    try:
        canonical_diet = normalize_diet(diet)
    except ValueError as exc:
        raise CommerceError("INVALID_DIET", str(exc), status_code=422) from exc

    canonical_city = normalize_city(city)
    if budget is not None and budget < 0:
        raise CommerceError("INVALID_BUDGET", "Budget must be non-negative.", status_code=422)

    clat, clng = await get_city_centroid(db, canonical_city)
    combined_allergens, _ = _normalize_profile_allergens(allergens)

    user = User(email=None, password_hash=None, is_eval=True)
    db.add(user)
    await db.flush()

    db.add(
        Profile(
            user_id=user.id,
            diet=canonical_diet,
            allergens=combined_allergens,
            default_budget=budget,
            city=canonical_city,
            address=f"{canonical_city} city centroid (eval)",
            lat=clat,
            lng=clng,
        )
    )
    db.add(Cart(user_id=user.id))
    await db.commit()
    await db.refresh(user)

    settings = get_settings()
    _, plaintext = await create_api_token(
        db,
        user.id,
        name="eval",
        is_ephemeral=True,
        ttl=timedelta(days=settings.api_token_ttl_days),
    )
    return user, plaintext
