"""REST endpoints for Genie Se Jankari (IST time-of-day, calories, weather, spin wheel)."""

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_optional_user_id
from app.commerce.jankari import (
    get_calorie_suggestions,
    get_jankari_meta,
    get_weather_suggestions,
    get_wheel_items,
)
from app.config import get_settings
from app.db.session import get_db

router = APIRouter(prefix="/api/jankari", tags=["jankari"])


@router.get("/meta")
async def jankari_meta() -> dict[str, Any]:
    return get_jankari_meta()


@router.get("/calories")
async def jankari_calories(
    calorie_limit: int = Query(default=500, ge=50, le=5000),
    budget: int | None = Query(default=None, ge=0),
    time_slot: str | None = Query(default=None),
    user_id: str | None = Depends(get_optional_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await get_calorie_suggestions(
        db,
        user_id,
        calorie_limit=calorie_limit,
        budget=budget,
        time_slot=time_slot,
        limit=3,
        settings=get_settings(),
    )


@router.get("/weather")
async def jankari_weather(
    request: Request,
    city: str | None = Query(default=None, max_length=120),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    time_slot: str | None = Query(default=None),
    user_id: str | None = Depends(get_optional_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    fetcher = getattr(request.app.state, "jankari_weather_fetcher", None)
    return await get_weather_suggestions(
        db,
        user_id,
        city=city,
        lat=lat,
        lng=lng,
        time_slot=time_slot,
        weather_fetcher=fetcher,
        limit=6,
        settings=get_settings(),
    )


@router.get("/wheel")
async def jankari_wheel(
    time_slot: str | None = Query(default=None),
    veg_only: bool = Query(default=False),
    budget: int | None = Query(default=None, ge=0),
    exclude_ids: list[str] = Query(default_factory=list),  # noqa: B008
    user_id: str | None = Depends(get_optional_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await get_wheel_items(
        db,
        user_id,
        time_slot=time_slot,
        veg_only=veg_only,
        budget=budget,
        exclude_ids=exclude_ids,
        count=8,
        settings=get_settings(),
    )
