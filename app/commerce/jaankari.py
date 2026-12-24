"""Commerce & nutrition services for GENIE SE JAANKARI.

All menu items, prices, and nutrition estimates come strictly from the database.
Nothing here ever places an order or bypasses cart safety / confirmation gates.
"""

import random
from collections.abc import Iterable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.cart import effective_constraints_for_cart, get_or_create_cart
from app.commerce.clock import get_now
from app.commerce.errors import CommerceError
from app.commerce.eta import estimate_eta_minutes, haversine_km
from app.commerce.hours import is_restaurant_open
from app.config import Settings, get_settings
from app.db.models import (
    ChatSession,
    Dish,
    MealLog,
    NutritionItem,
    Profile,
    Restaurant,
    SurpriseShownDish,
)
from app.safety.constraints import evaluate_dish_safety
from app.safety.jaankari import (
    ESTIMATE_LABEL,
    MACRO_KEYS,
    MEDICAL_ADVICE_NOTICE,
    GoalType,
    compute_macro_totals,
    detect_health_condition,
    format_macro_value,
    normalize_food_slug,
    parse_meal_entry,
    scale_nutrition,
)
from app.safety.sanitize import sanitize_text

IST = ZoneInfo("Asia/Kolkata")

_PHOTO_FILES: dict[str, str] = {
    "aloo_paratha": "aloo_paratha.jpg",
    "bhel_puri": "bhel_puri.jpg",
    "butter_chicken": "butter_chicken.jpg",
    "chettinad_chicken": "chettinad_chicken.jpg",
    "chicken_kathi_roll": "chicken_kathi_roll.jpg",
    "chilli_paneer": "chilli_paneer.jpg",
    "chocolate_brownie": "chocolate_brownie.jpg",
    "chole_bhature": "chole_bhature.jpg",
    "crab_masala": "crab_masala.jpg",
    "dabeli": "dabeli.jpg",
    "dal_makhani": "dal_makhani.jpg",
    "egg_biryani": "biryani.jpg",
    "egg_fried_rice": "egg_fried_rice.jpg",
    "fish_fry": "fish_fry.jpg",
    "fruit_custard": "fruit_custard.jpg",
    "grilled_chicken_bowl": "grilled_chicken_bowl.jpg",
    "gulab_jamun": "dessert.jpg",
    "hyderabadi_chicken_biryani": "biryani.jpg",
    "idli_sambar": "idli_sambar.jpg",
    "jeera_rice": "jeera_rice.jpg",
    "kadai_paneer": "kadai_paneer.jpg",
    "kung_pao_chicken": "kung_pao_chicken.jpg",
    "lemon_rice": "lemon_rice.jpg",
    "masala_dosa": "south_indian.jpg",
    "medu_vada": "medu_vada.jpg",
    "millet_khichdi": "millet_khichdi.jpg",
    "mutton_biryani": "mutton_biryani.jpg",
    "mysore_masala_dosa": "mysore_masala_dosa.jpg",
    "paneer_biryani": "biryani.jpg",
    "paneer_butter_masala": "curry_paneer.jpg",
    "paneer_tikka_salad": "paneer_tikka_salad.jpg",
    "pani_puri": "street_chaat.jpg",
    "pav_bhaji": "pav_bhaji.jpg",
    "peanut_chikki": "peanut_chikki.jpg",
    "prawn_curry": "seafood.jpg",
    "quinoa_salad": "healthy_bowl.jpg",
    "rasmalai": "rasmalai.jpg",
    "rava_upma": "rava_upma.jpg",
    "rogan_josh": "rogan_josh.jpg",
    "schezwan_fried_rice": "egg_fried_rice.jpg",
    "sprouts_chaat": "sprouts_chaat.jpg",
    "vada_pav": "vada_pav.jpg",
    "veg_dum_biryani": "biryani.jpg",
    "veg_hakka_noodles": "chinese_noodles.jpg",
    "veg_manchurian": "veg_manchurian.jpg",
    "veg_thali": "thali.jpg",
    "veg_thali_coastal": "thali.jpg",
}


def today_ist_date(now: datetime | None = None, *, settings: Settings | None = None) -> str:
    return get_now(now, settings=settings).astimezone(IST).strftime("%Y-%m-%d")


def dish_photo_url(dish_name: str, cuisine: str = "") -> str:
    slug = normalize_food_slug(dish_name)
    fname = _PHOTO_FILES.get(slug)
    if fname:
        return f"/static/photos/{fname}"
    c = cuisine.lower()
    if "biryani" in c:
        return "/static/photos/biryani.jpg"
    if "south indian" in c:
        return "/static/photos/south_indian.jpg"
    if "chinese" in c:
        return "/static/photos/chinese_noodles.jpg"
    if "seafood" in c:
        return "/static/photos/seafood.jpg"
    if "dessert" in c:
        return "/static/photos/dessert.jpg"
    if "healthy" in c:
        return "/static/photos/healthy_bowl.jpg"
    if "street" in c:
        return "/static/photos/street_chaat.jpg"
    return "/static/photos/thali.jpg"


def _nutrition_row_to_dict(item: NutritionItem | None) -> dict[str, Any] | None:
    if item is None:
        return None
    return {
        "slug": item.slug,
        "display_name": item.display_name,
        "serving_unit": item.serving_unit,
        "serving_grams": item.serving_grams,
        "calories_kcal": item.calories_kcal,
        "protein_g": item.protein_g,
        "carbs_g": item.carbs_g,
        "sugar_g": item.sugar_g,
        "fat_g": item.fat_g,
        "source": item.source,
        "is_estimate": True,
        "display": {
            "calories": format_macro_value(item.calories_kcal, " kcal"),
            "protein": format_macro_value(item.protein_g, "g"),
            "carbs": format_macro_value(item.carbs_g, "g"),
            "sugar": format_macro_value(item.sugar_g, "g"),
            "fat": format_macro_value(item.fat_g, "g"),
        },
    }


def _format_totals(totals: dict[str, float | None]) -> dict[str, Any]:
    return {
        **totals,
        "display": {
            "calories": format_macro_value(totals["calories_kcal"], " kcal"),
            "protein": format_macro_value(totals["protein_g"], "g"),
            "carbs": format_macro_value(totals["carbs_g"], "g"),
            "sugar": format_macro_value(totals["sugar_g"], "g"),
            "fat": format_macro_value(totals["fat_g"], "g"),
        },
    }


def _serialize_meal_log(row: MealLog) -> dict[str, Any]:
    macros = {k: getattr(row, k) for k in MACRO_KEYS}
    return {
        "id": row.id,
        "food_slug": row.food_slug,
        "food_name": sanitize_text(row.food_name),
        "meal_slot": row.meal_slot,
        "quantity": row.quantity,
        "unit": sanitize_text(row.unit),
        **macros,
        "display": {
            "calories": format_macro_value(row.calories_kcal, " kcal"),
            "protein": format_macro_value(row.protein_g, "g"),
            "carbs": format_macro_value(row.carbs_g, "g"),
            "sugar": format_macro_value(row.sugar_g, "g"),
            "fat": format_macro_value(row.fat_g, "g"),
        },
        "nutrition_source": row.nutrition_source,
        "is_estimate": True,
        "log_date": row.log_date,
    }


async def find_nutrition_item(db: AsyncSession, query: str) -> NutritionItem | None:
    """Match a food name or dish title to a real DB nutrition_items row (never invents)."""
    cleaned = (query or "").strip().lower()
    if not cleaned:
        return None
    slug = normalize_food_slug(cleaned)
    direct = await db.get(NutritionItem, slug)
    if direct is not None:
        return direct

    rows = list((await db.execute(select(NutritionItem))).scalars().all())
    # 1. Exact display name or alias match
    for row in rows:
        if row.display_name.lower() == cleaned:
            return row
        if any(str(alias).lower() == cleaned for alias in (row.aliases or [])):
            return row
    # 2. Longest alias substring match (e.g. "masala dosa with chutney" -> "masala dosa")
    best: tuple[int, NutritionItem] | None = None
    for row in rows:
        for candidate in [row.display_name.lower(), *[str(a).lower() for a in (row.aliases or [])]]:
            if (
                len(candidate) >= 3
                and candidate in cleaned
                and (best is None or len(candidate) > best[0])
            ):
                best = (len(candidate), row)
    return best[1] if best is not None else None


async def _load_nutrition_map(db: AsyncSession) -> dict[str, NutritionItem]:
    rows = list((await db.execute(select(NutritionItem))).scalars().all())
    return {r.slug: r for r in rows}


async def _validate_session_ownership(
    db: AsyncSession, user_id: str, session_id: str | None
) -> str | None:
    if not session_id:
        return None
    sess = await db.get(ChatSession, session_id)
    if sess is None or sess.user_id != user_id:
        raise CommerceError("NOT_FOUND", "Chat session not found.", status_code=404)
    return sess.id


def _format_dish_card(
    dish: Dish,
    rest: Restaurant,
    *,
    profile: Profile,
    settings: Settings,
    nutrition: NutritionItem | None,
    is_open_now: bool,
) -> dict[str, Any]:
    dist = haversine_km(profile.lat, profile.lng, rest.lat, rest.lng)
    eta = estimate_eta_minutes(dish.prep_minutes, dist, speed_kmh=settings.avg_speed_kmh)
    delivery_fee = int(settings.delivery_fee)
    tax = 0
    total = int(dish.price) + delivery_fee + tax
    return {
        "dish_id": dish.id,
        "name": sanitize_text(dish.name),
        "restaurant_id": rest.id,
        "restaurant_name": sanitize_text(rest.name),
        "cuisine": sanitize_text(rest.cuisine),
        "city": rest.city,
        "is_open": is_open_now,
        "price": int(dish.price),
        "delivery_fee": delivery_fee,
        "tax": tax,
        "total": total,
        "eta_minutes": eta,
        "veg_type": dish.veg_type,
        "jain_friendly": bool(dish.jain_friendly),
        "spice_level": int(dish.spice_level),
        "allergens": list(dish.allergens) if isinstance(dish.allergens, list) else None,
        "rating": float(dish.rating),
        "photo_url": dish_photo_url(dish.name, rest.cuisine),
        "nutrition": _nutrition_row_to_dict(nutrition),
    }


async def surprise_me(
    db: AsyncSession,
    user_id: str,
    *,
    session_id: str | None = None,
    budget: int | None = None,
    request_diet: str | None = None,
    request_allergens: Iterable[str] = (),
    city: str | None = None,
    reset_history: bool = False,
    rng: random.Random | None = None,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Randomly pick one safe available menu dish matching user constraints & budget.

    Never repeats a dish already shown in the same chat session.
    If nothing fits the budget, returns the cheapest safe available dish instead.
    """
    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    profile = await db.get(Profile, user_id)
    if profile is None:
        raise CommerceError("NOT_FOUND", "User profile not found.", status_code=404)
    cart = await get_or_create_cart(db, user_id)
    valid_session_id = await _validate_session_ownership(db, user_id, session_id)

    constraints = effective_constraints_for_cart(
        profile,
        cart,
        request_diet=request_diet,
        request_allergens=request_allergens,
        request_budget=budget,
    )

    if constraints.budget is None:
        allergen_note = (
            f" and no {', '.join(constraints.allergens)}" if constraints.allergens else ""
        )
        return {
            "status": "needs_info",
            "missing": ["budget"],
            "message": (
                f"Got your diet ({constraints.diet.upper()}){allergen_note}! "
                "What's your budget (in ₹) so I can pick a surprise dish that fits?"
            ),
            "item": None,
            "cheapest_alternative": None,
            "estimate_label": ESTIMATE_LABEL,
        }

    if valid_session_id and reset_history:
        await db.execute(
            delete(SurpriseShownDish).where(SurpriseShownDish.session_id == valid_session_id)
        )
        await db.commit()

    shown_ids: set[str] = set()
    if valid_session_id:
        shown_ids = set(
            (
                await db.execute(
                    select(SurpriseShownDish.dish_id).where(
                        SurpriseShownDish.session_id == valid_session_id
                    )
                )
            )
            .scalars()
            .all()
        )

    target_city = (city or profile.city).strip()
    rest_rows = list(
        (await db.execute(select(Restaurant).where(Restaurant.city == target_city))).scalars().all()
    )
    open_rest_map: dict[str, Restaurant] = {
        r.id: r for r in rest_rows if is_restaurant_open(r.is_open, r.open_hours, current_now)
    }
    if not open_rest_map:
        return {
            "status": "unavailable",
            "message": (
                f"No kitchens in {target_city} are open right now (real IST hours). "
                "Check back when kitchens open or switch cities in Explore Menu."
            ),
            "item": None,
            "cheapest_alternative": None,
            "shown_count": len(shown_ids),
            "estimate_label": ESTIMATE_LABEL,
        }

    dishes = list(
        (await db.execute(select(Dish).where(Dish.restaurant_id.in_(list(open_rest_map.keys())))))
        .scalars()
        .all()
    )
    nut_map = await _load_nutrition_map(db)

    safe_open: list[tuple[Dish, Restaurant, int]] = []
    for d in dishes:
        safety = evaluate_dish_safety(
            dish_name=d.name,
            veg_type=d.veg_type,
            jain_friendly=d.jain_friendly,
            allergens=d.allergens,
            constraints=constraints,
        )
        if not safety.allowed:
            continue
        total_cost = int(d.price) + int(cfg.delivery_fee)
        safe_open.append((d, open_rest_map[d.restaurant_id], total_cost))

    if not safe_open:
        return {
            "status": "unavailable",
            "message": (
                "No open dishes match your current diet and allergen safety rules. "
                "Try checking another city or time — I won't loosen your safety rules."
            ),
            "item": None,
            "cheapest_alternative": None,
            "shown_count": len(shown_ids),
            "estimate_label": ESTIMATE_LABEL,
        }

    within_budget = [t for t in safe_open if t[2] <= constraints.budget]
    if not within_budget:
        safe_open.sort(key=lambda t: (t[2], t[0].id))
        cheapest_d, cheapest_r, cheapest_total = safe_open[0]
        alt_card = _format_dish_card(
            cheapest_d,
            cheapest_r,
            profile=profile,
            settings=cfg,
            nutrition=nut_map.get(normalize_food_slug(cheapest_d.name)),
            is_open_now=True,
        )
        gap = cheapest_total - constraints.budget
        return {
            "status": "budget_too_low",
            "message": (
                f"Nothing open & safe fits within ₹{constraints.budget} "
                f"(incl. ₹{cfg.delivery_fee} fee). "
                f"Here's the cheapest safe option: {alt_card['name']} at ₹{cheapest_total} "
                f"(₹{gap} above budget)."
            ),
            "item": None,
            "cheapest_alternative": alt_card,
            "budget": constraints.budget,
            "budget_gap": gap,
            "shown_count": len(shown_ids),
            "estimate_label": ESTIMATE_LABEL,
        }

    unseen = [t for t in within_budget if t[0].id not in shown_ids]
    if not unseen:
        return {
            "status": "exhausted",
            "message": (
                f"You've seen all {len(within_budget)} safe open surprise options under "
                f"₹{constraints.budget} in this chat! Raise your budget or start a new chat "
                "to browse again."
            ),
            "item": None,
            "cheapest_alternative": None,
            "shown_count": len(shown_ids),
            "remaining_count": 0,
            "estimate_label": ESTIMATE_LABEL,
        }

    picker = rng or random.SystemRandom()
    chosen_d, chosen_r, _ = picker.choice(unseen)
    if valid_session_id:
        db.add(SurpriseShownDish(session_id=valid_session_id, dish_id=chosen_d.id))
        await db.commit()

    card = _format_dish_card(
        chosen_d,
        chosen_r,
        profile=profile,
        settings=cfg,
        nutrition=nut_map.get(normalize_food_slug(chosen_d.name)),
        is_open_now=True,
    )
    return {
        "status": "picked",
        "message": (
            f"Surprise pick: {card['name']} from {card['restaurant_name']} for ₹{card['total']} "
            f"(delivery ₹{card['delivery_fee']}, tax ₹0 · ETA {card['eta_minutes']} min). "
            "Want to add it to your cart or try another?"
        ),
        "item": card,
        "cheapest_alternative": None,
        "budget": constraints.budget,
        "shown_count": len(shown_ids) + (1 if valid_session_id else 0),
        "remaining_count": len(unseen) - 1,
        "estimate_label": ESTIMATE_LABEL,
    }


async def list_meals(
    db: AsyncSession,
    user_id: str,
    *,
    log_date: str | None = None,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    target_date = log_date or today_ist_date(now, settings=settings)
    rows = list(
        (
            await db.execute(
                select(MealLog)
                .where(MealLog.user_id == user_id, MealLog.log_date == target_date)
                .order_by(MealLog.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    serialized = [_serialize_meal_log(r) for r in rows]
    totals = compute_macro_totals(serialized)
    return {
        "log_date": target_date,
        "meals": serialized,
        "totals": _format_totals(totals),
        "estimate_label": ESTIMATE_LABEL,
    }


async def log_meal(
    db: AsyncSession,
    user_id: str,
    *,
    text: str = "",
    food_name: str | None = None,
    quantity: float | None = None,
    meal_slot: str | None = None,
    session_id: str | None = None,
    log_date: str | None = None,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Log a meal using DB nutrition values only; asks when quantity is missing."""
    raw = text or (food_name or "")
    health_hit = detect_health_condition(raw)
    if health_hit:
        return {
            "status": "medical_notice",
            "condition_detected": health_hit,
            "message": MEDICAL_ADVICE_NOTICE,
            "medical_notice": MEDICAL_ADVICE_NOTICE,
            "estimate_label": ESTIMATE_LABEL,
        }

    parsed = parse_meal_entry(raw, explicit_quantity=quantity)
    chosen_food = (food_name or parsed.food_query or "").strip()
    if not chosen_food:
        return {
            "status": "needs_food",
            "message": (
                "What did you eat? Tell me the dish and quantity (e.g. '2 idlis for breakfast')."
            ),
            "estimate_label": ESTIMATE_LABEL,
        }
    if quantity is None and parsed.needs_quantity:
        return {
            "status": "needs_quantity",
            "food_name": sanitize_text(chosen_food),
            "meal_slot": meal_slot or parsed.meal_slot,
            "followup_question": parsed.followup_question,
            "message": parsed.followup_question,
            "estimate_label": ESTIMATE_LABEL,
        }

    qty = float(quantity if quantity is not None else parsed.quantity)
    if qty <= 0:
        raise CommerceError("INVALID_QUANTITY", "Quantity must be positive.", status_code=422)

    valid_session_id = await _validate_session_ownership(db, user_id, session_id)
    nut_item = await find_nutrition_item(db, chosen_food)
    item_dict = _nutrition_row_to_dict(nut_item)
    scaled = scale_nutrition(item_dict, qty)
    unit = parsed.unit or (nut_item.serving_unit if nut_item else "serving")
    source = nut_item.source if nut_item else "unavailable"
    display_name = nut_item.display_name if nut_item else sanitize_text(chosen_food)
    target_date = log_date or today_ist_date(now, settings=settings)

    row = MealLog(
        user_id=user_id,
        session_id=valid_session_id,
        food_slug=nut_item.slug if nut_item else None,
        food_name=display_name,
        meal_slot=(meal_slot or parsed.meal_slot),
        quantity=qty,
        unit=unit,
        calories_kcal=scaled["calories_kcal"],
        protein_g=scaled["protein_g"],
        carbs_g=scaled["carbs_g"],
        sugar_g=scaled["sugar_g"],
        fat_g=scaled["fat_g"],
        nutrition_source=source,
        log_date=target_date,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)

    day_summary = await list_meals(db, user_id, log_date=target_date, now=now, settings=settings)
    meal_data = _serialize_meal_log(row)
    unknown = nut_item is None or all(scaled[k] is None for k in MACRO_KEYS)
    if unknown:
        msg = (
            f"Logged {qty:g} × {display_name} ({row.meal_slot}). "
            "Nutrition data for this food is unavailable in our reference table, "
            "so no values were invented."
        )
    else:
        d = meal_data["display"]
        t = day_summary["totals"]["display"]
        msg = (
            f"Logged {qty:g} × {display_name} ({row.meal_slot}) — est. "
            f"{d['calories']}, P {d['protein']}, C {d['carbs']}, Sugar {d['sugar']}, F {d['fat']}. "
            f"Today's total: {t['calories']} (P {t['protein']}, Sugar {t['sugar']})."
        )
    return {
        "status": "logged",
        "unknown_food": unknown,
        "message": msg,
        "meal": meal_data,
        "totals": day_summary["totals"],
        "log_date": target_date,
        "estimate_label": ESTIMATE_LABEL,
    }


async def update_meal(
    db: AsyncSession,
    user_id: str,
    meal_id: str,
    *,
    quantity: float | None = None,
    food_name: str | None = None,
    meal_slot: str | None = None,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    row = await db.get(MealLog, meal_id)
    if row is None or row.user_id != user_id:
        raise CommerceError("NOT_FOUND", "Meal log entry not found.", status_code=404)

    if quantity is not None:
        if quantity <= 0:
            raise CommerceError("INVALID_QUANTITY", "Quantity must be positive.", status_code=422)
        row.quantity = float(quantity)
    if meal_slot is not None:
        row.meal_slot = meal_slot
    if food_name is not None and food_name.strip():
        nut_item = await find_nutrition_item(db, food_name)
        row.food_slug = nut_item.slug if nut_item else None
        row.food_name = nut_item.display_name if nut_item else sanitize_text(food_name.strip())
        row.unit = nut_item.serving_unit if nut_item else row.unit
        row.nutrition_source = nut_item.source if nut_item else "unavailable"
    else:
        nut_item = await db.get(NutritionItem, row.food_slug) if row.food_slug else None

    scaled = scale_nutrition(_nutrition_row_to_dict(nut_item), row.quantity)
    for k in MACRO_KEYS:
        setattr(row, k, scaled[k])
    await db.commit()
    await db.refresh(row)

    day_summary = await list_meals(db, user_id, log_date=row.log_date, now=now, settings=settings)
    return {
        "status": "updated",
        "meal": _serialize_meal_log(row),
        "totals": day_summary["totals"],
        "estimate_label": ESTIMATE_LABEL,
    }


async def delete_meal(
    db: AsyncSession,
    user_id: str,
    meal_id: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    row = await db.get(MealLog, meal_id)
    if row is None or row.user_id != user_id:
        raise CommerceError("NOT_FOUND", "Meal log entry not found.", status_code=404)
    target_date = row.log_date
    await db.delete(row)
    await db.commit()
    day_summary = await list_meals(db, user_id, log_date=target_date, now=now, settings=settings)
    return {
        "status": "deleted",
        "deleted_id": meal_id,
        "totals": day_summary["totals"],
        "estimate_label": ESTIMATE_LABEL,
    }


async def suggest_by_goal(
    db: AsyncSession,
    user_id: str,
    *,
    goal: GoalType,
    raw_text: str = "",
    budget: int | None = None,
    city: str | None = None,
    limit: int = 3,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Suggest 2–3 real safe open menu dishes matching a nutrition goal & budget."""
    health_hit = detect_health_condition(raw_text)
    medical_notice = MEDICAL_ADVICE_NOTICE if health_hit else None
    if health_hit:
        return {
            "status": "medical_notice",
            "goal": goal,
            "suggestions": [],
            "message": MEDICAL_ADVICE_NOTICE,
            "medical_notice": MEDICAL_ADVICE_NOTICE,
            "estimate_label": ESTIMATE_LABEL,
        }

    cfg = settings or get_settings()
    current_now = get_now(now, settings=cfg)
    profile = await db.get(Profile, user_id)
    if profile is None:
        raise CommerceError("NOT_FOUND", "User profile not found.", status_code=404)
    cart = await get_or_create_cart(db, user_id)
    constraints = effective_constraints_for_cart(profile, cart, request_budget=budget)

    target_city = (city or profile.city).strip()
    rest_rows = list(
        (await db.execute(select(Restaurant).where(Restaurant.city == target_city))).scalars().all()
    )
    open_rest_map: dict[str, Restaurant] = {
        r.id: r for r in rest_rows if is_restaurant_open(r.is_open, r.open_hours, current_now)
    }
    if not open_rest_map:
        return {
            "status": "unavailable",
            "goal": goal,
            "suggestions": [],
            "message": (
                f"No kitchens in {target_city} are open right now. "
                "Try again when kitchens open or switch cities."
            ),
            "medical_notice": medical_notice,
            "estimate_label": ESTIMATE_LABEL,
        }

    dishes = list(
        (await db.execute(select(Dish).where(Dish.restaurant_id.in_(list(open_rest_map.keys())))))
        .scalars()
        .all()
    )
    nut_map = await _load_nutrition_map(db)

    candidates: list[tuple[tuple[float, float], str, Dish, Restaurant, NutritionItem]] = []
    for d in dishes:
        safety = evaluate_dish_safety(
            dish_name=d.name,
            veg_type=d.veg_type,
            jain_friendly=d.jain_friendly,
            allergens=d.allergens,
            constraints=constraints,
        )
        if not safety.allowed:
            continue
        total_cost = int(d.price) + int(cfg.delivery_fee)
        if constraints.budget is not None and total_cost > constraints.budget:
            continue
        slug = normalize_food_slug(d.name)
        nut = nut_map.get(slug)
        if nut is None:
            continue
        if goal == "more_protein" and nut.protein_g is not None:
            rank = (-float(nut.protein_g), float(nut.calories_kcal or 9999))
        elif goal == "less_sugar" and nut.sugar_g is not None:
            rank = (float(nut.sugar_g), float(nut.calories_kcal or 9999))
        elif goal == "more_sugar" and nut.sugar_g is not None:
            rank = (-float(nut.sugar_g), float(nut.calories_kcal or 9999))
        elif goal == "fewer_calories" and nut.calories_kcal is not None:
            rank = (float(nut.calories_kcal), -float(nut.protein_g or 0))
        else:
            continue
        candidates.append((rank, slug, d, open_rest_map[d.restaurant_id], nut))

    candidates.sort(key=lambda item: (item[0], item[2].price))
    picked_slugs: set[str] = set()
    results: list[dict[str, Any]] = []
    bounded = max(1, min(int(limit), 3))
    for _, slug, d, r, nut in candidates:
        if slug in picked_slugs:
            continue
        picked_slugs.add(slug)
        results.append(
            _format_dish_card(
                d,
                r,
                profile=profile,
                settings=cfg,
                nutrition=nut,
                is_open_now=True,
            )
        )
        if len(results) >= bounded:
            break

    labels = {
        "more_protein": "higher protein",
        "less_sugar": "lower sugar",
        "more_sugar": "sweeter / higher sugar",
        "fewer_calories": "fewer calories",
    }
    if not results:
        return {
            "status": "no_match",
            "goal": goal,
            "suggestions": [],
            "message": (
                f"No open safe items match '{labels[goal]}'"
                f"{f' under ₹{constraints.budget}' if constraints.budget is not None else ''}. "
                "Try raising your budget — diet and allergen safety stay enforced."
            ),
            "estimate_label": ESTIMATE_LABEL,
        }

    return {
        "status": "suggested",
        "goal": goal,
        "goal_label": labels[goal],
        "suggestions": results,
        "message": (
            f"Here are {len(results)} safe open menu picks for {labels[goal]}"
            f"{f' under ₹{constraints.budget}' if constraints.budget is not None else ''} "
            "(estimated nutrition from DB):"
        ),
        "estimate_label": ESTIMATE_LABEL,
    }
