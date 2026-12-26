"""REST routes for Safe Group Ordering + Per-Person Split Bill."""

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import DietLiteral
from app.auth.deps import require_current_user_id
from app.commerce.catalog import get_restaurant_menu, search_restaurants
from app.commerce.groups import (
    add_group_item,
    close_group_order,
    create_group_order,
    get_group_by_token,
    import_group_to_host_cart,
    list_host_groups,
)
from app.db.session import get_db

router = APIRouter(tags=["groups"])


class CreateGroupRequest(BaseModel):
    title: str = Field(default="Group Feast", min_length=1, max_length=100)
    ttl_hours: int = Field(default=2, ge=1, le=24)


class AddGroupItemRequest(BaseModel):
    participant_name: str = Field(..., min_length=1, max_length=60)
    participant_diet: DietLiteral = "veg"
    participant_allergens: list[str] = Field(default_factory=list)
    dish_id: str = Field(..., min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=20)


@router.post("/api/groups", status_code=status.HTTP_201_CREATED)
async def api_create_group(
    body: CreateGroupRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await create_group_order(db, user_id, title=body.title, ttl_hours=body.ttl_hours)


@router.get("/api/groups")
async def api_list_groups(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return {"groups": await list_host_groups(db, user_id)}


@router.post("/api/groups/{group_id}/import-to-cart")
async def api_import_group_to_cart(
    group_id: str,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await import_group_to_host_cart(db, user_id, group_id)


@router.post("/api/groups/{group_id}/close")
async def api_close_group(
    group_id: str,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await close_group_order(db, user_id, group_id)


@router.get("/api/group/{token}")
async def api_get_group_by_token(
    token: str,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await get_group_by_token(db, token)


@router.get("/api/group/{token}/restaurants")
async def api_group_search_restaurants(
    token: str,
    query: str | None = Query(default=None),
    diet: DietLiteral = Query(default="veg"),  # noqa: B008
    exclude_allergens: list[str] = Query(default_factory=list),  # noqa: B008
    limit: int = Query(default=6, ge=1, le=12),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    group = await get_group_by_token(db, token)
    locked = group.get("restaurant")
    if locked and locked.get("id"):
        menu = await get_restaurant_menu(
            db,
            locked["id"],
            None,
            query=query,
            diet=diet,
            exclude_allergens=exclude_allergens,
        )
        rest = dict(menu["restaurant"])
        rest["dishes"] = menu["dishes"]
        rest["matching_safe_dish_count"] = len(menu["dishes"])
        return {
            "restaurants": [rest] if menu["dishes"] else [],
            "total_found": 1 if menu["dishes"] else 0,
            "locked_restaurant_id": locked["id"],
            "effective_diet": menu["effective_diet"],
            "excluded_allergens": menu["excluded_allergens"],
            "untracked_warning": menu["untracked_warning"],
            "disclaimer": menu["disclaimer"],
        }
    return await search_restaurants(
        db,
        None,
        city=group["city"],
        query=query,
        diet=diet,
        exclude_allergens=exclude_allergens,
        open_now=True,
        limit=limit,
    )


@router.post("/api/group/{token}/items", status_code=status.HTTP_201_CREATED)
async def api_add_group_item(
    token: str,
    body: AddGroupItemRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await add_group_item(
        db,
        token,
        participant_name=body.participant_name,
        participant_diet=body.participant_diet,
        participant_allergens=body.participant_allergens,
        dish_id=body.dish_id,
        quantity=body.quantity,
    )
