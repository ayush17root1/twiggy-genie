"""REST endpoints for GENIE SE JAANKARI (Surprise Me + Nutrition Tracker & Suggestions)."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_current_user_id
from app.commerce.jaankari import (
    delete_meal,
    list_meals,
    log_meal,
    suggest_by_goal,
    surprise_me,
    update_meal,
)
from app.db.session import get_db
from app.safety.jaankari import (
    MEDICAL_ADVICE_NOTICE,
    detect_health_condition,
    detect_jaankari_intent,
    detect_nutrition_goal,
)

router = APIRouter(prefix="/api/jaankari", tags=["jaankari"])

DietOpt = Literal["veg", "jain", "eggetarian", "nonveg"] | None
MealSlotOpt = Literal["breakfast", "lunch", "dinner", "snack"] | None
GoalLiteral = Literal["more_protein", "less_sugar", "more_sugar", "fewer_calories"]


class SurpriseRequest(BaseModel):
    session_id: str | None = None
    budget: int | None = Field(default=None, ge=0)
    diet: DietOpt = None
    allergens: list[str] = Field(default_factory=list)
    city: str | None = Field(default=None, max_length=64)
    reset_history: bool = False


class MealLogRequest(BaseModel):
    text: str = Field(default="", max_length=500)
    food_name: str | None = Field(default=None, max_length=160)
    quantity: float | None = Field(default=None, gt=0)
    meal_slot: MealSlotOpt = None
    session_id: str | None = None
    log_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class MealUpdateRequest(BaseModel):
    quantity: float | None = Field(default=None, gt=0)
    food_name: str | None = Field(default=None, max_length=160)
    meal_slot: MealSlotOpt = None


class SuggestRequest(BaseModel):
    goal: GoalLiteral
    text: str = Field(default="", max_length=500)
    budget: int | None = Field(default=None, ge=0)
    city: str | None = Field(default=None, max_length=64)
    limit: int = Field(default=3, ge=1, le=3)


class ChatRouteRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None
    budget: int | None = Field(default=None, ge=0)


@router.post("/surprise")
async def post_surprise(
    body: SurpriseRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await surprise_me(
        db,
        user_id,
        session_id=body.session_id,
        budget=body.budget,
        request_diet=body.diet,
        request_allergens=body.allergens,
        city=body.city,
        reset_history=body.reset_history,
    )


@router.get("/meals")
async def get_meals(
    date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await list_meals(db, user_id, log_date=date)


@router.post("/meals")
async def post_meal(
    body: MealLogRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await log_meal(
        db,
        user_id,
        text=body.text,
        food_name=body.food_name,
        quantity=body.quantity,
        meal_slot=body.meal_slot,
        session_id=body.session_id,
        log_date=body.log_date,
    )


@router.patch("/meals/{meal_id}")
async def patch_meal(
    meal_id: str,
    body: MealUpdateRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await update_meal(
        db,
        user_id,
        meal_id,
        quantity=body.quantity,
        food_name=body.food_name,
        meal_slot=body.meal_slot,
    )


@router.delete("/meals/{meal_id}")
async def remove_meal(
    meal_id: str,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await delete_meal(db, user_id, meal_id)


@router.post("/suggest")
async def post_suggest(
    body: SuggestRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await suggest_by_goal(
        db,
        user_id,
        goal=body.goal,
        raw_text=body.text,
        budget=body.budget,
        city=body.city,
        limit=body.limit,
    )


@router.post("/route")
async def post_route(
    body: ChatRouteRequest,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Deterministic chat router handling Surprise Me, meal logs & goals without the LLM."""
    health_hit = detect_health_condition(body.message)
    if health_hit:
        return {
            "handled": True,
            "kind": "medical_notice",
            "result": {
                "status": "medical_notice",
                "condition_detected": health_hit,
                "message": MEDICAL_ADVICE_NOTICE,
                "medical_notice": MEDICAL_ADVICE_NOTICE,
            },
        }
    intent = detect_jaankari_intent(body.message)
    if intent is None:
        return {"handled": False, "kind": None, "result": None}
    if intent in ("surprise", "try_another"):
        res = await surprise_me(
            db,
            user_id,
            session_id=body.session_id,
            budget=body.budget,
        )
        return {"handled": True, "kind": intent, "result": res}
    if intent == "view_log":
        res = await list_meals(db, user_id)
        return {"handled": True, "kind": "view_log", "result": res}
    if intent == "nutrition_goal":
        goal = detect_nutrition_goal(body.message) or "more_protein"
        res = await suggest_by_goal(
            db,
            user_id,
            goal=goal,
            raw_text=body.message,
            budget=body.budget,
        )
        return {"handled": True, "kind": "nutrition_goal", "result": res}
    if intent == "nutrition_log":
        res = await log_meal(
            db,
            user_id,
            text=body.message,
            session_id=body.session_id,
        )
        return {"handled": True, "kind": "nutrition_log", "result": res}
    return {"handled": False, "kind": None, "result": None}
