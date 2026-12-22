"""Structured preference memory derived from a user's past orders (re-validated on use)."""

from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Order, OrderItem


async def compute_order_favorites(
    db: AsyncSession,
    user_id: str,
    *,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Summarize top previously ordered dishes for prompt context.

    Does NOT bypass safety checks: when re-ordering a favorite, Genie still calls MCP
    tools which re-validate current diet, allergens, price, and opening hours.
    """
    rows = (
        await db.execute(
            select(
                Order.restaurant_id, Order.restaurant_name, OrderItem.dish_id, OrderItem.dish_name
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
    for r_id, r_name, d_id, d_name in rows:
        counts[(r_id, r_name, d_id, d_name)] += 1

    favorites: list[dict[str, Any]] = []
    for (r_id, r_name, d_id, d_name), cnt in counts.most_common(limit):
        favorites.append(
            {
                "restaurant_id": r_id,
                "restaurant_name": r_name,
                "dish_id": d_id,
                "dish_name": d_name,
                "times_ordered": cnt,
            }
        )
    return favorites
