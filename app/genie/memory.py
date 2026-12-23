"""Structured preference & rating memory derived from a user's past orders."""

from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Order, OrderItem
from app.safety.sanitize import sanitize_text


async def compute_order_favorites(
    db: AsyncSession,
    user_id: str,
    *,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Summarize top previously ordered dishes enriched with the user's own star ratings.

    Excludes dishes whose average user rating is <= 2 stars so low-rated orders are not
    suggested as favorites. Does NOT bypass safety checks: re-ordering still calls MCP
    tools which re-validate current diet, allergens, price, and opening hours.
    """
    rows = (
        await db.execute(
            select(
                Order.restaurant_id,
                Order.restaurant_name,
                OrderItem.dish_id,
                OrderItem.dish_name,
                Order.user_rating,
                Order.user_note,
            )
            .join(OrderItem, Order.id == OrderItem.order_id)
            .where(Order.user_id == user_id, Order.status != "CANCELLED")
            .order_by(Order.placed_at.desc())
            .limit(100)
        )
    ).all()
    if not rows:
        return []

    counts: Counter[tuple[str, str, str, str]] = Counter()
    ratings: dict[tuple[str, str, str, str], list[int]] = {}
    notes: dict[tuple[str, str, str, str], str] = {}
    for r_id, r_name, d_id, d_name, u_rating, u_note in rows:
        key = (r_id, r_name, d_id, d_name)
        counts[key] += 1
        if isinstance(u_rating, int) and 1 <= u_rating <= 5:
            ratings.setdefault(key, []).append(u_rating)
        if u_note and key not in notes:
            notes[key] = sanitize_text(u_note, max_length=120)

    favorites: list[dict[str, Any]] = []
    for key, cnt in counts.most_common(limit * 3):
        r_list = ratings.get(key, [])
        avg_rating = round(sum(r_list) / len(r_list), 1) if r_list else None
        if avg_rating is not None and avg_rating < 3.0:
            continue
        r_id, r_name, d_id, d_name = key
        favorites.append(
            {
                "restaurant_id": r_id,
                "restaurant_name": r_name,
                "dish_id": d_id,
                "dish_name": d_name,
                "times_ordered": cnt,
                "avg_rating": avg_rating,
                "worth_repeating": (avg_rating >= 3.0) if avg_rating is not None else None,
                "last_note": notes.get(key),
            }
        )
        if len(favorites) >= limit:
            break
    return favorites
