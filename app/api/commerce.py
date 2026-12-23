"""Commerce REST endpoints: health, cities, restaurants, menus, cart, orders, and SSE."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AddCartItemRequest,
    DietLiteral,
    PlaceOrderRequest,
    RateOrderRequest,
    TightenConstraintsRequest,
)
from app.auth.deps import get_optional_user_id, require_current_user_id
from app.auth.service import list_city_localities
from app.commerce.cart import (
    add_or_update_cart_item,
    clear_cart,
    tighten_cart_constraints,
    view_cart,
)
from app.commerce.catalog import get_restaurant_menu, search_restaurants
from app.commerce.orders import (
    cancel_order,
    list_orders,
    place_order,
    preview_order,
    rate_order,
    track_order,
)
from app.config import (
    PRICE_BAND_MAX,
    PRICE_BAND_MIN,
    SPICE_LEVEL_MAX,
    SPICE_LEVEL_MIN,
    VALID_CITIES,
)
from app.db.session import get_db

router = APIRouter(tags=["commerce"])


@router.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "service": "twiggy-genie"}


@router.get("/api/cities")
async def cities(
    city: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return {
        "valid_cities": list(VALID_CITIES),
        "locations": await list_city_localities(db, city=city),
    }


@router.get("/api/restaurants")
async def get_restaurants(
    city: str | None = Query(default=None),
    query: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    veg_only: bool = Query(default=False),
    diet: DietLiteral | None = Query(default=None),  # noqa: B008
    exclude_allergens: list[str] = Query(default_factory=list),  # noqa: B008
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    max_eta_min: int | None = Query(default=None, gt=0),
    spice_min: int | None = Query(default=None, ge=SPICE_LEVEL_MIN, le=SPICE_LEVEL_MAX),
    spice_max: int | None = Query(default=None, ge=SPICE_LEVEL_MIN, le=SPICE_LEVEL_MAX),
    price_band: int | None = Query(default=None, ge=PRICE_BAND_MIN, le=PRICE_BAND_MAX),
    open_now: bool = Query(default=False),
    sort_by: Literal["rating", "eta", "price"] = Query(default="rating"),
    limit: int = Query(default=5, ge=1, le=20),
    user_id: str | None = Depends(get_optional_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await search_restaurants(
        db,
        user_id,
        city=city,
        query=query,
        cuisine=cuisine,
        veg_only=veg_only,
        diet=diet,
        exclude_allergens=exclude_allergens,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_min=max_eta_min,
        spice_min=spice_min,
        spice_max=spice_max,
        price_band=price_band,
        open_now=open_now,
        sort_by=sort_by,
        limit=limit,
    )


@router.get("/api/restaurants/{restaurant_id}/menu")
async def get_menu(
    restaurant_id: str,
    query: str | None = Query(default=None),
    veg_only: bool = Query(default=False),
    diet: DietLiteral | None = Query(default=None),  # noqa: B008
    exclude_allergens: list[str] = Query(default_factory=list),  # noqa: B008
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    max_eta_min: int | None = Query(default=None, gt=0),
    spice_min: int | None = Query(default=None, ge=SPICE_LEVEL_MIN, le=SPICE_LEVEL_MAX),
    spice_max: int | None = Query(default=None, ge=SPICE_LEVEL_MIN, le=SPICE_LEVEL_MAX),
    user_id: str | None = Depends(get_optional_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await get_restaurant_menu(
        db,
        restaurant_id,
        user_id,
        query=query,
        veg_only=veg_only,
        diet=diet,
        exclude_allergens=exclude_allergens,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_min=max_eta_min,
        spice_min=spice_min,
        spice_max=spice_max,
    )


@router.get("/api/cart")
async def read_cart(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await view_cart(db, user_id)


@router.post("/api/cart/items")
async def upsert_cart_item(
    body: AddCartItemRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await add_or_update_cart_item(
        db,
        user_id,
        dish_id=body.dish_id,
        quantity=body.quantity,
        mode=body.mode,
        replaces_dish_id=body.replaces_dish_id,
        clear_other_restaurant=body.clear_other_restaurant,
        diet=body.diet,
        exclude_allergens=body.exclude_allergens,
    )


@router.post("/api/cart/constraints")
async def apply_cart_constraints(
    body: TightenConstraintsRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await tighten_cart_constraints(
        db,
        user_id,
        diet=body.diet,
        exclude_allergens=body.exclude_allergens,
        budget=body.budget,
        max_eta_min=body.max_eta_min,
    )


@router.delete("/api/cart")
async def empty_cart(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await clear_cart(db, user_id)


@router.post("/api/orders/preview")
async def api_preview_order(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await preview_order(db, user_id)


@router.post("/api/orders", status_code=201)
async def api_place_order(
    body: PlaceOrderRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await place_order(
        db,
        user_id,
        confirmation_id=body.confirmation_id,
        confirm_high_value=body.confirm_high_value,
    )


@router.get("/api/orders")
async def api_list_orders(
    limit: int = Query(default=20, ge=1, le=50),
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return {"orders": await list_orders(db, user_id, limit=limit)}


@router.get("/api/orders/{order_id}")
async def api_get_order(
    order_id: str,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await track_order(db, user_id, order_id=order_id)


@router.post("/api/orders/{order_id}/cancel")
async def api_cancel_order(
    order_id: str,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await cancel_order(db, user_id, order_id=order_id)


@router.post("/api/orders/{order_id}/rating")
async def api_rate_order(
    order_id: str,
    body: RateOrderRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await rate_order(db, user_id, order_id=order_id, rating=body.rating, note=body.note)


@router.get("/api/orders/{order_id}/events")
async def api_order_events(
    order_id: str,
    poll_seconds: float = Query(default=2.0, ge=0.1, le=30.0),
    max_events: int = Query(default=30, ge=1, le=200),
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> StreamingResponse:
    """Server-Sent Events stream pushing order lifecycle status updates."""
    # Validate ownership immediately before starting stream so foreign IDs return 404.
    initial = await track_order(db, user_id, order_id=order_id)

    async def event_stream() -> AsyncIterator[str]:
        sent = 0
        last_status: str | None = None
        current = initial
        while sent < max_events:
            if current["status"] != last_status:
                last_status = current["status"]
                yield f"event: status\ndata: {json.dumps(current)}\n\n"
                sent += 1
            if current["status"] in ("DELIVERED", "CANCELLED"):
                break
            await asyncio.sleep(poll_seconds)
            current = await track_order(db, user_id, order_id=order_id)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
