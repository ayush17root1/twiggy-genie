"""Order preview, atomic confirmation consumption, placement, tracking, and cancellation."""

from datetime import datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.cart import (
    build_cart_payload,
    effective_constraints_for_cart,
    load_cart_bundle,
)
from app.commerce.clock import get_now
from app.commerce.errors import CommerceError
from app.commerce.hours import is_restaurant_open
from app.commerce.simulator import CANCELLABLE_STATUSES, compute_order_state
from app.config import Settings, get_settings
from app.db.models import CartItem, Confirmation, Order, OrderItem
from app.safety.confirmation import (
    ConfirmationRecord,
    compute_expiry,
    generate_confirmation_id,
    requires_high_value_confirmation,
    validate_confirmation,
)
from app.safety.constraints import check_order_preferences, evaluate_dish_safety
from app.safety.sanitize import sanitize_text


async def _validate_cart_ready_for_order(
    db: AsyncSession,
    user_id: str,
    *,
    now: datetime,
    settings: Settings,
) -> tuple[Any, Any, list[tuple[CartItem, Any]], Any, dict[str, Any]]:
    profile, cart, items, restaurant = await load_cart_bundle(db, user_id)
    if not items or restaurant is None:
        raise CommerceError("EMPTY_CART", "Your cart is empty.", status_code=400)

    if not is_restaurant_open(restaurant.is_open, restaurant.open_hours, now):
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"{sanitize_text(restaurant.name)} is currently closed and cannot accept orders.",
            status_code=409,
        )

    constraints = effective_constraints_for_cart(profile, cart)
    for _, dish in items:
        res = evaluate_dish_safety(
            dish_name=sanitize_text(dish.name),
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            allergens=dish.allergens,
            constraints=constraints,
        )
        if not res.allowed:
            raise CommerceError(
                res.code or "SAFETY_BLOCKED",
                res.reason or "Cart contains a dish that violates safety rules.",
                status_code=400,
            )

    payload = build_cart_payload(
        profile=profile,
        cart=cart,
        items=items,
        restaurant=restaurant,
        now=now,
        settings=settings,
    )
    return profile, cart, items, restaurant, payload


async def preview_order(
    db: AsyncSession,
    user_id: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Validate cart and issue a 5-minute single-use confirmation ID bound to cart version/total."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    profile, cart, _, _, cart_payload = await _validate_cart_ready_for_order(
        db, user_id, now=current_now, settings=cfg
    )

    constraints = effective_constraints_for_cart(profile, cart)
    total = int(cart_payload["total"])
    eta_minutes = int(cart_payload["eta_minutes"])
    pref_check = check_order_preferences(
        total=total,
        eta_minutes=eta_minutes,
        constraints=constraints,
    )
    high_value = requires_high_value_confirmation(total, cfg.high_value_threshold)
    conf_id = generate_confirmation_id()
    expires_at = compute_expiry(current_now, cfg.confirmation_ttl_seconds)

    db.add(
        Confirmation(
            id=conf_id,
            user_id=user_id,
            cart_id=cart.id,
            cart_version=cart.version,
            total=total,
            high_value=high_value,
            expires_at=expires_at,
            created_at=current_now,
        )
    )
    await db.commit()

    return {
        "confirmation_id": conf_id,
        "expires_at": expires_at.isoformat(),
        "cart": cart_payload,
        "subtotal": cart_payload["subtotal"],
        "delivery_fee": cart_payload["delivery_fee"],
        "total": total,
        "eta_minutes": eta_minutes,
        "requires_high_value_confirmation": high_value,
        "high_value_threshold": cfg.high_value_threshold,
        "within_preferences": pref_check.ok,
        "budget_warning": pref_check.warnings[0] if pref_check.budget_exceeded else None,
        "preference_warnings": list(pref_check.warnings),
        "untracked_warning": cart_payload["untracked_warning"],
        "disclaimer": cart_payload["disclaimer"],
        "note": (
            "Ask the user to explicitly confirm before calling place_order."
            + (
                f" Total exceeds ₹{cfg.high_value_threshold}: a second explicit "
                "high-value confirmation is required."
                if high_value
                else ""
            )
        ),
    }


async def place_order(
    db: AsyncSession,
    user_id: str,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Atomically consume a preview confirmation ID and create an order snapshot."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)

    clean_conf_id = confirmation_id.strip() if confirmation_id else ""
    if not clean_conf_id:
        raise CommerceError("NOT_FOUND", "Confirmation ID is required.", status_code=400)

    # Fetch confirmation row first for clear error codes (ownership checked without leaking).
    conf_row = await db.get(Confirmation, clean_conf_id)
    if conf_row is None or conf_row.user_id != user_id:
        raise CommerceError("NOT_FOUND", "Confirmation ID not found.", status_code=404)

    # Validate cart is still non-empty, restaurant still open, and every dish still safe.
    profile, cart, items, restaurant, cart_payload = await _validate_cart_ready_for_order(
        db, user_id, now=current_now, settings=cfg
    )

    total = int(cart_payload["total"])
    record = ConfirmationRecord(
        id=conf_row.id,
        user_id=conf_row.user_id,
        cart_id=conf_row.cart_id,
        cart_version=conf_row.cart_version,
        total=conf_row.total,
        high_value=conf_row.high_value,
        expires_at=conf_row.expires_at,
        used_at=conf_row.used_at,
    )
    check = validate_confirmation(
        record,
        user_id=user_id,
        cart_id=cart.id,
        cart_version=cart.version,
        current_total=total,
        now=current_now,
        confirm_high_value=confirm_high_value,
        threshold=cfg.high_value_threshold,
    )
    if not check.ok:
        status_map = {
            "NOT_FOUND": 404,
            "CONFIRMATION_USED": 409,
            "CONFIRMATION_EXPIRED": 409,
            "CONFIRMATION_STALE": 409,
            "PRICE_CHANGED": 409,
            "HIGH_VALUE_CONFIRMATION_REQUIRED": 409,
        }
        raise CommerceError(
            check.code or "INVALID_CONFIRMATION",
            check.reason or "Confirmation invalid.",
            status_code=status_map.get(check.code or "", 400),
        )

    # Atomic single-use consumption: only ONE concurrent transaction can get rowcount == 1.
    consume_stmt = (
        update(Confirmation)
        .where(
            Confirmation.id == clean_conf_id,
            Confirmation.user_id == user_id,
            Confirmation.used_at.is_(None),
            Confirmation.expires_at > current_now,
            Confirmation.cart_id == cart.id,
            Confirmation.cart_version == cart.version,
            Confirmation.total == total,
        )
        .values(used_at=current_now)
        .execution_options(synchronize_session=False)
    )
    consume_result = await db.execute(consume_stmt)
    if consume_result.rowcount != 1:
        await db.rollback()
        raise CommerceError(
            "CONFIRMATION_USED",
            "Confirmation ID has already been used or invalidated.",
            status_code=409,
        )

    order = Order(
        user_id=user_id,
        restaurant_id=restaurant.id,
        restaurant_name=sanitize_text(restaurant.name),
        confirmation_id=clean_conf_id,
        status="PLACED",
        subtotal=int(cart_payload["subtotal"]),
        delivery_fee=int(cart_payload["delivery_fee"]),
        total=total,
        eta_minutes=int(cart_payload["eta_minutes"]),
        delivery_address=sanitize_text(profile.address, max_length=255),
        placed_at=current_now,
        updated_at=current_now,
    )
    db.add(order)
    await db.flush()

    for ci, dish in items:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name=sanitize_text(dish.name),
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens) if dish.allergens is not None else None,
                unit_price=dish.price,
                quantity=ci.quantity,
            )
        )

    # Clear cart and reset session-only constraints after successful placement.
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.session_diet = None
    cart.session_allergens = []
    cart.session_budget = None
    cart.session_max_eta_min = None
    cart.version += 1

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise CommerceError(
            "CONFIRMATION_USED",
            "Confirmation ID has already been used.",
            status_code=409,
        ) from exc

    await db.refresh(order)
    return {
        "order_id": order.id,
        "status": order.status,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name,
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "placed_at": order.placed_at.isoformat(),
    }


async def _serialize_order(
    db: AsyncSession,
    order: Order,
    *,
    now: datetime,
    sim_speed: float,
) -> dict[str, Any]:
    sim = compute_order_state(
        placed_at=order.placed_at,
        current_status=order.status,
        eta_minutes=order.eta_minutes,
        now=now,
        sim_speed=sim_speed,
        cancelled_at=order.cancelled_at,
    )
    if sim.status != order.status:
        order.status = sim.status
        order.updated_at = now
        await db.commit()
        await db.refresh(order)

    items = list(
        (
            await db.execute(
                select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id)
            )
        )
        .scalars()
        .all()
    )
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name,
        "status": order.status,
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "eta_remaining_minutes": sim.eta_remaining_minutes,
        "delivery_address": order.delivery_address,
        "placed_at": order.placed_at.isoformat(),
        "cancelled_at": order.cancelled_at.isoformat() if order.cancelled_at else None,
        "user_rating": order.user_rating,
        "user_note": order.user_note,
        "rated_at": order.rated_at.isoformat() if order.rated_at else None,
        "worth_repeating": (order.user_rating >= 3) if order.user_rating is not None else None,
        "timeline": [
            {"status": step.status, "at": step.at, "completed": step.completed}
            for step in sim.timeline
        ],
        "items": [
            {
                "dish_id": item.dish_id,
                "name": item.dish_name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "line_total": item.unit_price * item.quantity,
                "veg_type": item.veg_type,
                "jain_friendly": item.jain_friendly,
                "allergens": item.allergens,
            }
            for item in items
        ],
    }


async def track_order(
    db: AsyncSession,
    user_id: str,
    order_id: str | None = None,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Track an order (default latest) scoped strictly to `user_id`."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)

    if order_id:
        order = await db.get(Order, order_id.strip())
        if order is None or order.user_id != user_id:
            raise CommerceError("NOT_FOUND", "Order not found.", status_code=404)
    else:
        res = await db.execute(
            select(Order).where(Order.user_id == user_id).order_by(Order.placed_at.desc()).limit(1)
        )
        order = res.scalar_one_or_none()
        if order is None:
            raise CommerceError("NOT_FOUND", "No orders found for this user.", status_code=404)

    return await _serialize_order(db, order, now=current_now, sim_speed=cfg.sim_speed)


async def list_orders(
    db: AsyncSession,
    user_id: str,
    *,
    limit: int = 20,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """List a user's orders newest-first with live simulated statuses."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    bounded = max(1, min(int(limit), 50))
    rows = list(
        (
            await db.execute(
                select(Order)
                .where(Order.user_id == user_id)
                .order_by(Order.placed_at.desc())
                .limit(bounded)
            )
        )
        .scalars()
        .all()
    )
    return [
        await _serialize_order(db, order, now=current_now, sim_speed=cfg.sim_speed)
        for order in rows
    ]


async def cancel_order(
    db: AsyncSession,
    user_id: str,
    order_id: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Cancel an order owned by `user_id` if still in PLACED or ACCEPTED."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)

    order = await db.get(Order, order_id.strip())
    if order is None or order.user_id != user_id:
        raise CommerceError("NOT_FOUND", "Order not found.", status_code=404)

    sim = compute_order_state(
        placed_at=order.placed_at,
        current_status=order.status,
        eta_minutes=order.eta_minutes,
        now=current_now,
        sim_speed=cfg.sim_speed,
        cancelled_at=order.cancelled_at,
    )
    if sim.status not in CANCELLABLE_STATUSES:
        raise CommerceError(
            "CANNOT_CANCEL",
            f"Order cannot be cancelled in status {sim.status}. "
            "Cancellation is only allowed in PLACED or ACCEPTED.",
            status_code=409,
        )

    order.status = "CANCELLED"
    order.cancelled_at = current_now
    order.updated_at = current_now
    await db.commit()
    await db.refresh(order)
    return await _serialize_order(db, order, now=current_now, sim_speed=cfg.sim_speed)


async def rate_order(
    db: AsyncSession,
    user_id: str,
    order_id: str,
    *,
    rating: int,
    note: str = "",
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Save a user's 1–5 star rating and sanitized taste note for their own order."""
    if not (1 <= int(rating) <= 5):
        raise CommerceError("INVALID_RATING", "Rating must be between 1 and 5.", status_code=422)

    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)

    order = await db.get(Order, order_id.strip())
    if order is None or order.user_id != user_id:
        raise CommerceError("NOT_FOUND", "Order not found.", status_code=404)
    if order.status == "CANCELLED":
        raise CommerceError("CANNOT_RATE", "Cancelled orders cannot be rated.", status_code=409)

    clean_note = sanitize_text(note, max_length=280) if note else None
    order.user_rating = int(rating)
    order.user_note = clean_note or None
    order.rated_at = current_now
    order.updated_at = current_now
    await db.commit()
    await db.refresh(order)
    return await _serialize_order(db, order, now=current_now, sim_speed=cfg.sim_speed)
