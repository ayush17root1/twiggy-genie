"""Restaurant search and menu browsing with shared safety filtering and sanitization."""

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.service import get_city_centroid, normalize_city
from app.commerce.clock import get_now
from app.commerce.errors import CommerceError
from app.commerce.eta import estimate_eta_minutes, haversine_km
from app.commerce.hours import is_restaurant_open
from app.config import (
    PRICE_BAND_MAX,
    PRICE_BAND_MIN,
    SPICE_LEVEL_MAX,
    SPICE_LEVEL_MIN,
    Settings,
    get_settings,
)
from app.db.models import Cart, Dish, Profile, Restaurant
from app.safety.allergens import ALLERGEN_DISCLAIMER
from app.safety.constraints import (
    EffectiveConstraints,
    compute_effective_constraints,
    evaluate_dish_safety,
)
from app.safety.diet import normalize_diet
from app.safety.sanitize import sanitize_dish_for_model, sanitize_restaurant_for_model


async def _load_user_context(
    db: AsyncSession,
    user_id: str | None,
    *,
    fallback_city: str | None = None,
) -> tuple[Profile | None, Cart | None, tuple[float, float] | None, str | None]:
    if user_id is None:
        if fallback_city is not None:
            canonical = normalize_city(fallback_city)
            centroid = await get_city_centroid(db, canonical)
            return None, None, centroid, canonical
        return None, None, None, None

    profile = await db.get(Profile, user_id)
    if profile is None:
        raise CommerceError("NOT_FOUND", "User profile not found.", status_code=404)
    res = await db.execute(select(Cart).where(Cart.user_id == user_id))
    cart = res.scalar_one_or_none()
    return profile, cart, (profile.lat, profile.lng), profile.city


def _build_constraints(
    profile: Profile | None,
    cart: Cart | None,
    *,
    veg_only: bool = False,
    diet: str | None = None,
    exclude_allergens: Iterable[str] = (),
    max_price: int | None = None,
    max_eta_min: int | None = None,
) -> EffectiveConstraints:
    req_diet: str | None = None
    if diet is not None:
        try:
            req_diet = normalize_diet(diet)
        except ValueError as exc:
            raise CommerceError("INVALID_DIET", str(exc), status_code=422) from exc
    if veg_only:
        req_diet = "jain" if req_diet == "jain" else "veg"

    try:
        return compute_effective_constraints(
            profile_diet=profile.diet if profile else "nonveg",
            profile_allergens=profile.allergens if profile else (),
            profile_budget=profile.default_budget if profile else None,
            session_diet=cart.session_diet if cart else None,
            session_allergens=cart.session_allergens if cart else (),
            session_budget=cart.session_budget if cart else None,
            session_max_eta_min=cart.session_max_eta_min if cart else None,
            request_diet=req_diet,
            request_allergens=exclude_allergens,
            request_budget=max_price,
            request_max_eta_min=max_eta_min,
        )
    except ValueError as exc:
        raise CommerceError("INVALID_CONSTRAINT", str(exc), status_code=422) from exc


def _validate_spice_bounds(spice_min: int | None, spice_max: int | None) -> None:
    for val, name in ((spice_min, "spice_min"), (spice_max, "spice_max")):
        if val is not None and not (SPICE_LEVEL_MIN <= val <= SPICE_LEVEL_MAX):
            raise CommerceError(
                "INVALID_SPICE_LEVEL",
                f"{name} must be between {SPICE_LEVEL_MIN} and {SPICE_LEVEL_MAX}.",
                status_code=422,
            )


def _format_dish(dish: Dish, eta_minutes: int | None = None) -> dict[str, Any]:
    raw = {
        "id": dish.id,
        "dish_id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": dish.allergens,
        "price": dish.price,
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
    }
    safe = sanitize_dish_for_model(raw)
    if eta_minutes is not None:
        safe["eta_minutes"] = eta_minutes
    return safe


async def search_restaurants(
    db: AsyncSession,
    user_id: str | None = None,
    *,
    city: str | None = None,
    query: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    diet: str | None = None,
    exclude_allergens: Iterable[str] = (),
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_min: int | None = None,
    spice_min: int | None = None,
    spice_max: int | None = None,
    price_band: int | None = None,
    open_now: bool = False,
    sort_by: str = "rating",
    limit: int = 5,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Search restaurants with safety-filtered matching dishes (never returns `description`)."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    _validate_spice_bounds(spice_min, spice_max)
    if price_band is not None and not (PRICE_BAND_MIN <= price_band <= PRICE_BAND_MAX):
        raise CommerceError(
            "INVALID_PRICE_BAND",
            f"price_band must be between {PRICE_BAND_MIN} and {PRICE_BAND_MAX}.",
            status_code=422,
        )

    bounded_limit = max(1, min(int(limit), 20))
    profile, cart, user_coords, default_city = await _load_user_context(
        db, user_id, fallback_city=city
    )
    constraints = _build_constraints(
        profile,
        cart,
        veg_only=veg_only,
        diet=diet,
        exclude_allergens=exclude_allergens,
        max_price=max_price,
        max_eta_min=max_eta_min,
    )

    target_city = normalize_city(city) if city is not None else default_city
    if target_city is not None and (profile is None or target_city != profile.city):
        user_coords = await get_city_centroid(db, target_city)

    stmt = select(Restaurant)
    if target_city is not None:
        stmt = stmt.where(Restaurant.city == target_city)
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if price_band is not None:
        stmt = stmt.where(Restaurant.price_band == price_band)

    rest_rows = list((await db.execute(stmt)).scalars().all())
    if not rest_rows:
        return {
            "restaurants": [],
            "total_found": 0,
            "effective_diet": constraints.diet,
            "excluded_allergens": list(constraints.allergens),
            "untracked_warning": constraints.untracked_warning,
            "disclaimer": ALLERGEN_DISCLAIMER,
        }

    rest_ids = [r.id for r in rest_rows]
    dish_rows = list(
        (await db.execute(select(Dish).where(Dish.restaurant_id.in_(rest_ids)))).scalars().all()
    )
    dishes_by_rest: dict[str, list[Dish]] = {rid: [] for rid in rest_ids}
    for dish in dish_rows:
        dishes_by_rest[dish.restaurant_id].append(dish)

    q_clean = query.strip().lower() if query and query.strip() else None
    results: list[dict[str, Any]] = []

    for rest in rest_rows:
        is_open = is_restaurant_open(rest.is_open, rest.open_hours, current_now)
        if open_now and not is_open:
            continue

        dist_km = (
            haversine_km(user_coords[0], user_coords[1], rest.lat, rest.lng)
            if user_coords is not None
            else 0.0
        )
        rest_matches_query = (
            q_clean is None
            or q_clean in rest.name.lower()
            or q_clean in rest.cuisine.lower()
            or q_clean == rest.id.lower()
        )

        safe_dishes: list[tuple[int, int, float, dict[str, Any]]] = []
        min_dish_eta: int | None = None
        min_dish_price: int | None = None

        for dish in dishes_by_rest.get(rest.id, []):
            safety = evaluate_dish_safety(
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=dish.allergens,
                constraints=constraints,
            )
            if not safety.allowed:
                continue
            if not rest_matches_query and q_clean is not None and q_clean not in dish.name.lower():
                continue
            if max_price is not None and dish.price > max_price:
                continue
            if spice_min is not None and dish.spice_level < spice_min:
                continue
            if spice_max is not None and dish.spice_level > spice_max:
                continue
            dish_eta = estimate_eta_minutes(dish.prep_minutes, dist_km, speed_kmh=cfg.avg_speed_kmh)
            if max_eta_min is not None and dish_eta > max_eta_min:
                continue

            if min_dish_eta is None or dish_eta < min_dish_eta:
                min_dish_eta = dish_eta
            if min_dish_price is None or dish.price < min_dish_price:
                min_dish_price = dish.price
            safe_dishes.append(
                (
                    dish_eta,
                    dish.price,
                    -dish.rating,
                    _format_dish(dish, eta_minutes=dish_eta),
                )
            )

        if not safe_dishes:
            continue

        # Sort dishes inside each restaurant cleanly based on caller's sort preference.
        if sort_by == "price":
            safe_dishes.sort(key=lambda t: (t[1], t[2]))
        elif sort_by == "eta":
            safe_dishes.sort(key=lambda t: (t[0], t[2]))
        else:
            safe_dishes.sort(key=lambda t: (t[2], t[1]))

        top_dishes = [item[3] for item in safe_dishes[:3]]
        sanitized = sanitize_restaurant_for_model(
            {
                "id": rest.id,
                "name": rest.name,
                "city": rest.city,
                "cuisine": rest.cuisine,
                "lat": rest.lat,
                "lng": rest.lng,
                "rating": rest.rating,
                "open_hours": rest.open_hours,
                "is_open": is_open,
                "price_band": rest.price_band,
                "eta_minutes": min_dish_eta,
                "distance_km": round(dist_km, 2),
            },
            safe_dishes=top_dishes,
        )
        sanitized["matching_safe_dish_count"] = len(safe_dishes)
        sanitized["_min_price"] = min_dish_price or 0
        results.append(sanitized)

    if sort_by == "price":
        results.sort(key=lambda r: (r["_min_price"], -r["rating"]))
    elif sort_by == "eta":
        results.sort(key=lambda r: (r["eta_minutes"] or 999, -r["rating"]))
    else:
        results.sort(key=lambda r: (-r["rating"], r["eta_minutes"] or 999))

    total_found = len(results)
    trimmed = results[:bounded_limit]
    for item in trimmed:
        item.pop("_min_price", None)

    return {
        "restaurants": trimmed,
        "total_found": total_found,
        "effective_diet": constraints.diet,
        "excluded_allergens": list(constraints.allergens),
        "untracked_warning": constraints.untracked_warning,
        "disclaimer": ALLERGEN_DISCLAIMER,
    }


async def get_restaurant_menu(
    db: AsyncSession,
    restaurant_id: str,
    user_id: str | None = None,
    *,
    query: str | None = None,
    veg_only: bool = False,
    diet: str | None = None,
    exclude_allergens: Iterable[str] = (),
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_min: int | None = None,
    spice_min: int | None = None,
    spice_max: int | None = None,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Return safe dishes for a restaurant plus hidden count (never returns `description`)."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    _validate_spice_bounds(spice_min, spice_max)

    rest = await db.get(Restaurant, restaurant_id.strip().upper())
    if rest is None:
        raise CommerceError("NOT_FOUND", f"Restaurant {restaurant_id!r} not found.", 404)

    profile, cart, user_coords, _ = await _load_user_context(db, user_id)
    if user_coords is None:
        user_coords = (rest.lat, rest.lng)
    constraints = _build_constraints(
        profile,
        cart,
        veg_only=veg_only,
        diet=diet,
        exclude_allergens=exclude_allergens,
        max_price=max_price,
        max_eta_min=max_eta_min,
    )

    is_open = is_restaurant_open(rest.is_open, rest.open_hours, current_now)
    dist_km = haversine_km(user_coords[0], user_coords[1], rest.lat, rest.lng)

    dish_rows = list(
        (await db.execute(select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id)))
        .scalars()
        .all()
    )

    q_clean = query.strip().lower() if query and query.strip() else None
    safe_dishes: list[dict[str, Any]] = []
    hidden_count = 0

    for dish in dish_rows:
        safety = evaluate_dish_safety(
            dish_name=dish.name,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            allergens=dish.allergens,
            constraints=constraints,
        )
        if not safety.allowed:
            hidden_count += 1
            continue
        if q_clean is not None and q_clean not in dish.name.lower():
            hidden_count += 1
            continue
        if max_price is not None and dish.price > max_price:
            hidden_count += 1
            continue
        if min_rating is not None and dish.rating < min_rating:
            hidden_count += 1
            continue
        if spice_min is not None and dish.spice_level < spice_min:
            hidden_count += 1
            continue
        if spice_max is not None and dish.spice_level > spice_max:
            hidden_count += 1
            continue

        dish_eta = estimate_eta_minutes(dish.prep_minutes, dist_km, speed_kmh=cfg.avg_speed_kmh)
        if max_eta_min is not None and dish_eta > max_eta_min:
            hidden_count += 1
            continue

        safe_dishes.append(_format_dish(dish, eta_minutes=dish_eta))

    sanitized_rest = sanitize_restaurant_for_model(
        {
            "id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "cuisine": rest.cuisine,
            "lat": rest.lat,
            "lng": rest.lng,
            "rating": rest.rating,
            "open_hours": rest.open_hours,
            "is_open": is_open,
            "price_band": rest.price_band,
            "distance_km": round(dist_km, 2),
        }
    )
    return {
        "restaurant": sanitized_rest,
        "dishes": safe_dishes,
        "hidden_count": hidden_count,
        "effective_diet": constraints.diet,
        "excluded_allergens": list(constraints.allergens),
        "untracked_warning": constraints.untracked_warning,
        "disclaimer": ALLERGEN_DISCLAIMER,
    }
