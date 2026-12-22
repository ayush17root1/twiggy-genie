"""Single-restaurant cart management with server-side safety constraints & versioning."""

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.clock import get_now
from app.commerce.errors import CommerceError
from app.commerce.eta import estimate_eta_minutes, haversine_km
from app.commerce.hours import is_restaurant_open
from app.config import Settings, get_settings
from app.db.models import Cart, CartItem, Dish, Profile, Restaurant
from app.safety.allergens import ALLERGEN_DISCLAIMER
from app.safety.constraints import (
    EffectiveConstraints,
    compute_effective_constraints,
    evaluate_dish_safety,
)
from app.safety.diet import normalize_diet
from app.safety.sanitize import sanitize_restaurant_for_model, sanitize_text


async def get_or_create_cart(db: AsyncSession, user_id: str) -> Cart:
    """Fetch user's single active cart, creating it if absent."""
    res = await db.execute(select(Cart).where(Cart.user_id == user_id))
    cart = res.scalar_one_or_none()
    if cart is None:
        cart = Cart(user_id=user_id, session_allergens=[])
        db.add(cart)
        await db.commit()
        await db.refresh(cart)
    return cart


async def load_cart_bundle(
    db: AsyncSession,
    user_id: str,
) -> tuple[Profile, Cart, list[tuple[CartItem, Dish]], Restaurant | None]:
    """Load profile, cart, items+dishes, and cart's restaurant."""
    profile = await db.get(Profile, user_id)
    if profile is None:
        raise CommerceError("NOT_FOUND", "User profile not found.", status_code=404)
    cart = await get_or_create_cart(db, user_id)

    rows = (
        await db.execute(
            select(CartItem, Dish)
            .join(Dish, CartItem.dish_id == Dish.id)
            .where(CartItem.cart_id == cart.id)
            .order_by(CartItem.dish_id)
        )
    ).all()
    items = [(ci, dish) for ci, dish in rows]
    rest = await db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    return profile, cart, items, rest


def effective_constraints_for_cart(
    profile: Profile,
    cart: Cart,
    *,
    request_diet: str | None = None,
    request_allergens: Iterable[str] = (),
    request_budget: int | None = None,
    request_max_eta_min: int | None = None,
) -> EffectiveConstraints:
    req_diet: str | None = None
    if request_diet is not None:
        try:
            req_diet = normalize_diet(request_diet)
        except ValueError as exc:
            raise CommerceError("INVALID_DIET", str(exc), status_code=422) from exc
    try:
        return compute_effective_constraints(
            profile_diet=profile.diet,
            profile_allergens=profile.allergens,
            profile_budget=profile.default_budget,
            session_diet=cart.session_diet,
            session_allergens=cart.session_allergens or [],
            session_budget=cart.session_budget,
            session_max_eta_min=cart.session_max_eta_min,
            request_diet=req_diet,
            request_allergens=request_allergens,
            request_budget=request_budget,
            request_max_eta_min=request_max_eta_min,
        )
    except ValueError as exc:
        raise CommerceError("INVALID_CONSTRAINT", str(exc), status_code=422) from exc


def build_cart_payload(
    *,
    profile: Profile,
    cart: Cart,
    items: list[tuple[CartItem, Dish]],
    restaurant: Restaurant | None,
    now: datetime,
    settings: Settings,
) -> dict[str, Any]:
    """Build sanitized JSON-serializable cart summary using live dish prices & ETA."""
    constraints = effective_constraints_for_cart(profile, cart)
    item_payloads: list[dict[str, Any]] = []
    subtotal = 0
    max_prep = 0

    for ci, dish in items:
        line_total = dish.price * ci.quantity
        subtotal += line_total
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes
        item_payloads.append(
            {
                "dish_id": dish.id,
                "name": sanitize_text(dish.name),
                "quantity": ci.quantity,
                "unit_price": dish.price,
                "line_total": line_total,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "prep_minutes": dish.prep_minutes,
                "allergens": dish.allergens,
            }
        )

    delivery_fee = settings.delivery_fee if item_payloads else 0
    total = subtotal + delivery_fee

    eta_minutes = 0
    is_open: bool | None = None
    sanitized_rest: dict[str, Any] | None = None
    if restaurant is not None and item_payloads:
        is_open = is_restaurant_open(restaurant.is_open, restaurant.open_hours, now)
        dist_km = haversine_km(profile.lat, profile.lng, restaurant.lat, restaurant.lng)
        eta_minutes = estimate_eta_minutes(max_prep, dist_km, speed_kmh=settings.avg_speed_kmh)
        sanitized_rest = sanitize_restaurant_for_model(
            {
                "id": restaurant.id,
                "name": restaurant.name,
                "city": restaurant.city,
                "cuisine": restaurant.cuisine,
                "rating": restaurant.rating,
                "open_hours": restaurant.open_hours,
                "is_open": is_open,
                "price_band": restaurant.price_band,
                "distance_km": round(dist_km, 2),
                "eta_minutes": eta_minutes,
            }
        )

    return {
        "cart_id": cart.id,
        "version": cart.version,
        "restaurant": sanitized_rest,
        "items": item_payloads,
        "item_count": sum(ci.quantity for ci, _ in items),
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "eta_minutes": eta_minutes,
        "is_open": is_open,
        "effective_constraints": {
            "diet": constraints.diet,
            "allergens": list(constraints.allergens),
            "untracked_allergens": list(constraints.untracked_allergens),
            "budget": constraints.budget,
            "max_eta_min": constraints.max_eta_min,
        },
        "untracked_warning": constraints.untracked_warning,
        "disclaimer": ALLERGEN_DISCLAIMER,
    }


async def view_cart(
    db: AsyncSession,
    user_id: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Return user's current cart with live prices, fees, total, and ETA."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    profile, cart, items, rest = await load_cart_bundle(db, user_id)
    return build_cart_payload(
        profile=profile,
        cart=cart,
        items=items,
        restaurant=rest,
        now=current_now,
        settings=cfg,
    )


async def add_or_update_cart_item(
    db: AsyncSession,
    user_id: str,
    *,
    dish_id: str,
    quantity: int = 1,
    mode: str = "add",
    replaces_dish_id: str | None = None,
    clear_other_restaurant: bool = False,
    diet: str | None = None,
    exclude_allergens: Iterable[str] = (),
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Add, set quantity (0 removes), or atomically swap a dish with full safety checks."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)

    if mode not in ("add", "set"):
        raise CommerceError("INVALID_MODE", "mode must be 'add' or 'set'.", status_code=422)
    if quantity < 0:
        raise CommerceError("INVALID_QUANTITY", "quantity must be >= 0.", status_code=422)
    if mode == "add" and quantity == 0:
        raise CommerceError(
            "INVALID_QUANTITY",
            "quantity must be >= 1 when mode='add'. Use mode='set' with quantity=0 to remove.",
            status_code=422,
        )

    profile, cart, existing_items, _ = await load_cart_bundle(db, user_id)
    constraints = effective_constraints_for_cart(
        profile,
        cart,
        request_diet=diet,
        request_allergens=exclude_allergens,
    )

    clean_dish_id = dish_id.strip().upper()
    existing_by_dish = {ci.dish_id: (ci, d) for ci, d in existing_items}

    # Removal branch: mode="set" with quantity=0.
    if mode == "set" and quantity == 0:
        pair = existing_by_dish.get(clean_dish_id)
        if pair is None:
            raise CommerceError("NOT_FOUND", f"Dish {clean_dish_id!r} is not in your cart.", 404)
        await db.delete(pair[0])
        if len(existing_items) == 1:
            cart.restaurant_id = None
        cart.version += 1
        await db.commit()
        return await view_cart(db, user_id, now=current_now, settings=cfg)

    # Validate dish + restaurant exist.
    dish = await db.get(Dish, clean_dish_id)
    if dish is None:
        raise CommerceError("NOT_FOUND", f"Dish {dish_id!r} not found.", status_code=404)
    restaurant = await db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise CommerceError("NOT_FOUND", "Restaurant not found.", status_code=404)

    # Check restaurant open BEFORE mutating cart (protects replaces_dish_id too).
    if not is_restaurant_open(restaurant.is_open, restaurant.open_hours, current_now):
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"{sanitize_text(restaurant.name)} is currently closed and cannot accept orders.",
            status_code=409,
        )

    # Fail-closed safety check BEFORE mutating cart or deleting replaces_dish_id.
    safety = evaluate_dish_safety(
        dish_name=sanitize_text(dish.name),
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=dish.allergens,
        constraints=constraints,
    )
    if not safety.allowed:
        raise CommerceError(safety.code or "SAFETY_BLOCKED", safety.reason or "Dish blocked.", 400)

    # Single-restaurant check.
    has_other_rest = (
        bool(existing_items)
        and cart.restaurant_id is not None
        and cart.restaurant_id != restaurant.id
    )
    if has_other_rest and not clear_other_restaurant:
        raise CommerceError(
            "OTHER_RESTAURANT_IN_CART",
            "Your cart contains items from another restaurant. "
            "Pass clear_other_restaurant=true to replace them.",
            status_code=409,
        )

    if has_other_rest and clear_other_restaurant:
        await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        existing_by_dish.clear()
        cart.restaurant_id = restaurant.id

    # Atomic swap: remove old item only after the new dish passed ALL checks.
    if replaces_dish_id:
        old_id = replaces_dish_id.strip().upper()
        if old_id != dish.id and old_id in existing_by_dish:
            await db.delete(existing_by_dish[old_id][0])
            existing_by_dish.pop(old_id, None)

    cart.restaurant_id = restaurant.id
    if dish.id in existing_by_dish:
        ci, _ = existing_by_dish[dish.id]
        ci.quantity = (ci.quantity + quantity) if mode == "add" else quantity
        ci.unit_price = dish.price
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=dish.price,
            )
        )

    # Persist tightened session diet/allergens on the cart (never loosens).
    if constraints.diet != profile.diet or cart.session_diet is not None:
        cart.session_diet = constraints.diet
    all_session_allergens = sorted(
        set(constraints.allergens) | set(constraints.untracked_allergens)
    )
    if all_session_allergens:
        cart.session_allergens = all_session_allergens

    cart.version += 1
    await db.commit()
    return await view_cart(db, user_id, now=current_now, settings=cfg)


async def tighten_cart_constraints(
    db: AsyncSession,
    user_id: str,
    *,
    diet: str | None = None,
    exclude_allergens: Iterable[str] = (),
    budget: int | None = None,
    max_eta_min: int | None = None,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Apply session constraints to the cart and re-check existing items immediately.

    - Diet & allergens can only tighten.
    - Budget & max ETA update to latest explicit preference.
    - Any existing cart item violating the newly tightened diet/allergens is rejected (400)
      so the caller can swap or remove it (cart stays consistent and never unsafe).
    """
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    profile, cart, items, _ = await load_cart_bundle(db, user_id)

    constraints = effective_constraints_for_cart(
        profile,
        cart,
        request_diet=diet,
        request_allergens=exclude_allergens,
        request_budget=budget,
        request_max_eta_min=max_eta_min,
    )

    removed_conflicts: list[str] = []
    for ci, dish in items:
        res = evaluate_dish_safety(
            dish_name=sanitize_text(dish.name),
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            allergens=dish.allergens,
            constraints=constraints,
        )
        if not res.allowed:
            removed_conflicts.append(f"{dish.id} ({res.reason})")
            await db.delete(ci)

    cart.session_diet = constraints.diet
    cart.session_allergens = sorted(
        set(constraints.allergens) | set(constraints.untracked_allergens)
    )
    if budget is not None:
        cart.session_budget = budget
    if max_eta_min is not None:
        cart.session_max_eta_min = max_eta_min

    if removed_conflicts:
        remaining = len(items) - len(removed_conflicts)
        if remaining == 0:
            cart.restaurant_id = None
        cart.version += 1

    await db.commit()
    payload = await view_cart(db, user_id, now=current_now, settings=cfg)
    payload["removed_for_safety"] = removed_conflicts
    return payload


async def clear_cart(
    db: AsyncSession,
    user_id: str,
    *,
    reset_session_constraints: bool = False,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Clear all items from the user's cart and bump version (invalidating previews)."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    cart = await get_or_create_cart(db, user_id)
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    if reset_session_constraints:
        cart.session_diet = None
        cart.session_allergens = []
        cart.session_budget = None
        cart.session_max_eta_min = None
    cart.version += 1
    await db.commit()
    return await view_cart(db, user_id, now=current_now, settings=cfg)
