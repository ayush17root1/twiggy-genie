"""Safe Group Ordering + Per-Person Split Bill service (host-controlled checkout)."""

import hashlib
import secrets
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.cart import get_or_create_cart, view_cart
from app.commerce.clock import get_now
from app.commerce.errors import CommerceError
from app.commerce.hours import is_restaurant_open
from app.config import Settings, get_settings
from app.db.models import CartItem, Dish, GroupItem, GroupOrder, Profile, Restaurant
from app.safety.allergens import ALLERGEN_DISCLAIMER, normalize_allergens
from app.safety.constraints import compute_effective_constraints, evaluate_dish_safety
from app.safety.diet import normalize_diet
from app.safety.sanitize import sanitize_text


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def hash_group_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def _generate_group_token() -> str:
    return f"grp_{secrets.token_urlsafe(24)}"


async def _serialize_group(
    db: AsyncSession,
    group: GroupOrder,
    *,
    now: datetime,
    settings: Settings,
) -> dict[str, Any]:
    rows = list(
        (
            await db.execute(
                select(GroupItem)
                .where(GroupItem.group_id == group.id)
                .order_by(GroupItem.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    rest = await db.get(Restaurant, group.restaurant_id) if group.restaurant_id else None

    items_out: list[dict[str, Any]] = []
    by_person: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "participant_name": "",
            "diet": "veg",
            "allergens": [],
            "items_count": 0,
            "subtotal": 0,
        }
    )
    subtotal = 0
    for it in rows:
        line_total = it.unit_price * it.quantity
        subtotal += line_total
        items_out.append(
            {
                "id": it.id,
                "participant_name": it.participant_name,
                "participant_diet": it.participant_diet,
                "participant_allergens": list(it.participant_allergens or []),
                "dish_id": it.dish_id,
                "dish_name": it.dish_name,
                "unit_price": it.unit_price,
                "quantity": it.quantity,
                "line_total": line_total,
            }
        )
        bucket = by_person[it.participant_name.lower()]
        bucket["participant_name"] = it.participant_name
        bucket["diet"] = it.participant_diet
        bucket["allergens"] = sorted(set(bucket["allergens"]) | set(it.participant_allergens or []))
        bucket["items_count"] += it.quantity
        bucket["subtotal"] += line_total

    delivery_fee = settings.delivery_fee if items_out else 0
    total = subtotal + delivery_fee
    person_count = len(by_person)
    fee_share_base = delivery_fee // person_count if person_count > 0 else 0
    splits = []
    for idx, bucket in enumerate(by_person.values()):
        extra = delivery_fee % person_count if idx == 0 and person_count > 0 else 0
        share_fee = fee_share_base + extra
        splits.append(
            {
                **bucket,
                "delivery_fee_share": share_fee,
                "total_due": bucket["subtotal"] + share_fee,
            }
        )

    expired = _ensure_utc(group.expires_at) <= _ensure_utc(now)
    return {
        "group_id": group.id,
        "title": group.title,
        "city": group.city,
        "status": "EXPIRED" if (group.status == "OPEN" and expired) else group.status,
        "expires_at": _ensure_utc(group.expires_at).isoformat(),
        "restaurant": (
            {
                "id": rest.id,
                "name": sanitize_text(rest.name),
                "cuisine": sanitize_text(rest.cuisine),
                "is_open": is_restaurant_open(rest.is_open, rest.open_hours, now),
            }
            if rest is not None
            else None
        ),
        "items": items_out,
        "item_count": sum(it.quantity for it in rows),
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "splits": splits,
        "disclaimer": ALLERGEN_DISCLAIMER,
    }


async def create_group_order(
    db: AsyncSession,
    host_user_id: str,
    *,
    title: str,
    ttl_hours: int = 2,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Create a new expiring safe group-order session owned by `host_user_id`."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    profile = await db.get(Profile, host_user_id)
    if profile is None:
        raise CommerceError("NOT_FOUND", "Host profile not found.", status_code=404)

    clean_title = sanitize_text(title, max_length=100) or "Group Order"
    bounded_hours = max(1, min(int(ttl_hours), 24))
    raw_token = _generate_group_token()
    group = GroupOrder(
        host_user_id=host_user_id,
        token_hash=hash_group_token(raw_token),
        title=clean_title,
        city=profile.city,
        status="OPEN",
        expires_at=current_now + timedelta(hours=bounded_hours),
        created_at=current_now,
    )
    db.add(group)
    await db.commit()
    await db.refresh(group)
    payload = await _serialize_group(db, group, now=current_now, settings=cfg)
    payload["share_token"] = raw_token
    payload["share_path"] = f"/group/{raw_token}"
    return payload


async def list_host_groups(
    db: AsyncSession,
    host_user_id: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    rows = list(
        (
            await db.execute(
                select(GroupOrder)
                .where(GroupOrder.host_user_id == host_user_id)
                .order_by(GroupOrder.created_at.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    return [await _serialize_group(db, g, now=current_now, settings=cfg) for g in rows]


async def _load_active_group_by_token(
    db: AsyncSession,
    raw_token: str,
    *,
    now: datetime,
    require_open: bool = False,
) -> GroupOrder:
    if not raw_token or not raw_token.strip():
        raise CommerceError("NOT_FOUND", "Group link not found.", status_code=404)
    digest = hash_group_token(raw_token)
    res = await db.execute(select(GroupOrder).where(GroupOrder.token_hash == digest))
    group = res.scalar_one_or_none()
    if group is None:
        raise CommerceError("NOT_FOUND", "Group link not found.", status_code=404)
    if require_open:
        if _ensure_utc(group.expires_at) <= _ensure_utc(now):
            raise CommerceError(
                "GROUP_EXPIRED", "This group order link has expired.", status_code=410
            )
        if group.status != "OPEN":
            raise CommerceError(
                "GROUP_CLOSED", f"This group order is {group.status}.", status_code=409
            )
    return group


async def get_group_by_token(
    db: AsyncSession,
    raw_token: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    group = await _load_active_group_by_token(db, raw_token, now=current_now, require_open=False)
    return await _serialize_group(db, group, now=current_now, settings=cfg)


async def add_group_item(
    db: AsyncSession,
    raw_token: str,
    *,
    participant_name: str,
    participant_diet: str,
    participant_allergens: list[str],
    dish_id: str,
    quantity: int = 1,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Validate and add a friend's dish strictly under THEIR OWN diet and allergen rules."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    group = await _load_active_group_by_token(db, raw_token, now=current_now, require_open=True)

    clean_name = sanitize_text(participant_name, max_length=60)
    if not clean_name:
        raise CommerceError("INVALID_NAME", "Please enter your name.", status_code=422)
    try:
        diet = normalize_diet(participant_diet)
    except ValueError as exc:
        raise CommerceError("INVALID_DIET", str(exc), status_code=422) from exc
    norm_allg = normalize_allergens(participant_allergens or [])
    if quantity <= 0 or quantity > 20:
        raise CommerceError(
            "INVALID_QUANTITY", "Quantity must be between 1 and 20.", status_code=422
        )

    dish = await db.get(Dish, dish_id.strip().upper())
    if dish is None:
        raise CommerceError("NOT_FOUND", "Dish not found.", status_code=404)
    rest = await db.get(Restaurant, dish.restaurant_id)
    if rest is None:
        raise CommerceError("NOT_FOUND", "Restaurant not found.", status_code=404)
    if rest.city.lower() != group.city.lower():
        raise CommerceError(
            "CITY_MISMATCH",
            f"This group order is for {group.city}; {sanitize_text(rest.name)} is in {rest.city}.",
            status_code=409,
        )
    if not is_restaurant_open(rest.is_open, rest.open_hours, current_now):
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"{sanitize_text(rest.name)} is currently closed and cannot accept orders.",
            status_code=409,
        )
    if group.restaurant_id is not None and group.restaurant_id != rest.id:
        existing_rest = await db.get(Restaurant, group.restaurant_id)
        existing_name = sanitize_text(existing_rest.name) if existing_rest else group.restaurant_id
        raise CommerceError(
            "OTHER_RESTAURANT_IN_CART",
            f"This group is ordering from {existing_name}. Pick a dish from {existing_name}.",
            status_code=409,
        )

    # Enforce THIS participant's own safety constraints in code.
    constraints = compute_effective_constraints(
        profile_diet=diet,
        profile_allergens=norm_allg.canonical,
    )
    if norm_allg.untracked:
        raise CommerceError(
            "UNKNOWN_ALLERGEN",
            f"Cannot guarantee safety for untracked allergen(s): {', '.join(norm_allg.untracked)}.",
            status_code=400,
        )
    safety = evaluate_dish_safety(
        dish_name=sanitize_text(dish.name),
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=dish.allergens,
        constraints=constraints,
    )
    if not safety.allowed:
        raise CommerceError(
            safety.code or "SAFETY_BLOCKED",
            safety.reason or "Dish blocked by your diet or allergen rules.",
            status_code=400,
        )

    group.restaurant_id = rest.id
    db.add(
        GroupItem(
            group_id=group.id,
            participant_name=clean_name,
            participant_diet=diet,
            participant_allergens=sorted(set(norm_allg.canonical)),
            dish_id=dish.id,
            dish_name=sanitize_text(dish.name),
            unit_price=dish.price,
            quantity=int(quantity),
            created_at=current_now,
        )
    )
    await db.commit()
    return await _serialize_group(db, group, now=current_now, settings=cfg)


async def import_group_to_host_cart(
    db: AsyncSession,
    host_user_id: str,
    group_id: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Pull group items into the host's cart so preview_order + 'yes' confirmation still apply."""
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)

    group = await db.get(GroupOrder, group_id.strip())
    if group is None or group.host_user_id != host_user_id:
        raise CommerceError("NOT_FOUND", "Group order not found.", status_code=404)
    if group.restaurant_id is None:
        raise CommerceError(
            "EMPTY_GROUP", "No items have been added to this group yet.", status_code=400
        )

    rest = await db.get(Restaurant, group.restaurant_id)
    if rest is None or not is_restaurant_open(rest.is_open, rest.open_hours, current_now):
        raise CommerceError("RESTAURANT_CLOSED", "Restaurant is currently closed.", status_code=409)

    rows = list(
        (await db.execute(select(GroupItem).where(GroupItem.group_id == group.id))).scalars().all()
    )
    if not rows:
        raise CommerceError(
            "EMPTY_GROUP", "No items have been added to this group yet.", status_code=400
        )

    # Aggregate quantities per dish_id using live DB dish prices.
    qty_by_dish: dict[str, int] = defaultdict(int)
    for it in rows:
        qty_by_dish[it.dish_id] += it.quantity

    cart = await get_or_create_cart(db, host_user_id)
    host_profile = await db.get(Profile, host_user_id)
    host_constraints = (
        compute_effective_constraints(
            profile_diet=host_profile.diet,
            profile_allergens=host_profile.allergens or [],
            session_diet=cart.session_diet,
            session_allergens=cart.session_allergens or [],
        )
        if host_profile is not None
        else None
    )
    host_safety_warnings: list[str] = []

    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = rest.id
    for dish_id, qty in qty_by_dish.items():
        dish = await db.get(Dish, dish_id)
        if dish is None:
            continue
        if host_constraints is not None:
            check = evaluate_dish_safety(
                dish_name=sanitize_text(dish.name),
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=dish.allergens,
                constraints=host_constraints,
            )
            if not check.allowed:
                host_safety_warnings.append(
                    f"{sanitize_text(dish.name)} conflicts with host profile: {check.reason}"
                )
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=qty,
                unit_price=dish.price,
            )
        )
    cart.version += 1
    await db.commit()
    payload = await view_cart(db, host_user_id, now=current_now, settings=cfg)
    payload["host_safety_warnings"] = host_safety_warnings
    return payload


async def close_group_order(
    db: AsyncSession,
    host_user_id: str,
    group_id: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    group = await db.get(GroupOrder, group_id.strip())
    if group is None or group.host_user_id != host_user_id:
        raise CommerceError("NOT_FOUND", "Group order not found.", status_code=404)
    group.status = "CLOSED"
    await db.commit()
    await db.refresh(group)
    return await _serialize_group(db, group, now=current_now, settings=cfg)
