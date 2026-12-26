"""Genie Se Jankari: IST time-of-day, estimated nutrition, weather picks, and spin-the-wheel."""

import logging
import random
import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Literal

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.clock import get_now, to_ist
from app.commerce.eta import estimate_eta_minutes, haversine_km
from app.commerce.hours import is_restaurant_open
from app.config import Settings, get_settings
from app.db.models import Cart, Dish, Profile, Restaurant
from app.safety.constraints import compute_effective_constraints, evaluate_dish_safety
from app.safety.diet import normalize_diet
from app.safety.sanitize import sanitize_text

logger = logging.getLogger(__name__)

TimeSlot = Literal["morning", "lunch", "evening", "late_night"]
WeatherBucket = Literal["hot", "rainy", "cold", "default"]

VALID_TIME_SLOTS: tuple[TimeSlot, ...] = ("morning", "lunch", "evening", "late_night")

# Dataset audit: twiggy_genie_v1 has NO calorie/protein, meal_slot, weather, chai, or soup fields.
MISSING_DATASET_FIELDS: tuple[str, ...] = (
    "calories / protein / nutrition values (shown as single-serving estimates only)",
    "time-of-day / meal-slot tags (mapped from real dish names)",
    "weather tags (mapped from real dish names)",
    "beverages / chai / pakora / soup items (none in twiggy_genie_v1 — closest real dishes used)",
)

TIME_SLOTS_META: dict[TimeSlot, dict[str, str]] = {
    "morning": {
        "id": "morning",
        "label": "Morning",
        "hours": "5–11",
        "greeting": "Good morning! Nashte mein kya khaana hai aaj?",
    },
    "lunch": {
        "id": "lunch",
        "label": "Lunch",
        "hours": "11–16",
        "greeting": "Good afternoon! Dopahar ke lunch mein kya laaun?",
    },
    "evening": {
        "id": "evening",
        "label": "Evening",
        "hours": "16–22",
        "greeting": "Good evening! Kya khaana hai aaj?",
    },
    "late_night": {
        "id": "late_night",
        "label": "Late night",
        "hours": "22–5",
        "greeting": "Late night cravings? Chaliye kuch mast khate hain!",
    },
}

# Approximate single-serving Indian dish reference estimates (kcal, protein_g).
# Explicitly labeled as ESTIMATES; dishes absent here return nutrition_status="unavailable".
NUTRITION_ESTIMATES: dict[str, tuple[int, int]] = {
    "Aloo Paratha": (320, 8),
    "Bhel Puri": (260, 6),
    "Butter Chicken": (490, 28),
    "Chettinad Chicken": (440, 30),
    "Chicken Kathi Roll": (410, 22),
    "Chilli Paneer": (390, 16),
    "Chocolate Brownie": (340, 5),
    "Chole Bhature": (560, 15),
    "Crab Masala": (360, 26),
    "Dabeli": (290, 6),
    "Dal Makhani": (420, 15),
    "Egg Biryani": (470, 18),
    "Egg Fried Rice": (430, 14),
    "Fish Fry": (330, 26),
    "Fruit Custard": (220, 5),
    "Grilled Chicken Bowl": (380, 36),
    "Gulab Jamun": (280, 4),
    "Hyderabadi Chicken Biryani": (560, 28),
    "Idli Sambar": (250, 9),
    "Jeera Rice": (290, 6),
    "Kadai Paneer": (430, 18),
    "Kung Pao Chicken": (410, 27),
    "Lemon Rice": (310, 6),
    "Masala Dosa": (370, 8),
    "Medu Vada": (280, 8),
    "Millet Khichdi": (290, 11),
    "Mutton Biryani": (620, 30),
    "Mysore Masala Dosa": (410, 9),
    "Paneer Biryani": (510, 19),
    "Paneer Butter Masala": (460, 18),
    "Paneer Tikka Salad": (270, 19),
    "Pani Puri": (210, 4),
    "Pav Bhaji": (440, 10),
    "Peanut Chikki": (260, 9),
    "Prawn Curry": (350, 25),
    "Quinoa Salad": (240, 10),
    "Rasmalai": (270, 7),
    "Rava Upma": (260, 7),
    "Rogan Josh": (510, 29),
    "Schezwan Fried Rice": (420, 9),
    "Sprouts Chaat": (190, 11),
    "Vada Pav": (310, 7),
    "Veg Dum Biryani": (450, 10),
    "Veg Hakka Noodles": (390, 10),
    "Veg Manchurian": (350, 9),
    "Veg Thali (Coastal)": (520, 16),
}

TIME_SLOT_DISHES: dict[TimeSlot, frozenset[str]] = {
    "morning": frozenset(
        {
            "Idli Sambar",
            "Masala Dosa",
            "Mysore Masala Dosa",
            "Medu Vada",
            "Rava Upma",
            "Aloo Paratha",
            "Sprouts Chaat",
            "Millet Khichdi",
            "Fruit Custard",
            "Lemon Rice",
            "Quinoa Salad",
            "Chole Bhature",
        }
    ),
    "lunch": frozenset(
        {
            "Dal Makhani",
            "Paneer Butter Masala",
            "Kadai Paneer",
            "Jeera Rice",
            "Veg Thali (Coastal)",
            "Veg Dum Biryani",
            "Hyderabadi Chicken Biryani",
            "Mutton Biryani",
            "Egg Biryani",
            "Paneer Biryani",
            "Butter Chicken",
            "Rogan Josh",
            "Chettinad Chicken",
            "Prawn Curry",
            "Crab Masala",
            "Fish Fry",
            "Grilled Chicken Bowl",
            "Paneer Tikka Salad",
            "Quinoa Salad",
            "Millet Khichdi",
            "Lemon Rice",
            "Chole Bhature",
            "Masala Dosa",
            "Mysore Masala Dosa",
        }
    ),
    "evening": frozenset(
        {
            "Vada Pav",
            "Pav Bhaji",
            "Pani Puri",
            "Bhel Puri",
            "Dabeli",
            "Chicken Kathi Roll",
            "Veg Hakka Noodles",
            "Veg Manchurian",
            "Chilli Paneer",
            "Schezwan Fried Rice",
            "Egg Fried Rice",
            "Kung Pao Chicken",
            "Sprouts Chaat",
            "Gulab Jamun",
            "Rasmalai",
            "Chocolate Brownie",
            "Fruit Custard",
            "Peanut Chikki",
            "Medu Vada",
            "Aloo Paratha",
        }
    ),
    "late_night": frozenset(
        {
            "Hyderabadi Chicken Biryani",
            "Veg Dum Biryani",
            "Paneer Biryani",
            "Egg Biryani",
            "Mutton Biryani",
            "Veg Hakka Noodles",
            "Schezwan Fried Rice",
            "Egg Fried Rice",
            "Chilli Paneer",
            "Veg Manchurian",
            "Kung Pao Chicken",
            "Chicken Kathi Roll",
            "Pav Bhaji",
            "Vada Pav",
            "Butter Chicken",
            "Dal Makhani",
            "Paneer Butter Masala",
            "Kadai Paneer",
            "Gulab Jamun",
            "Chocolate Brownie",
            "Rasmalai",
            "Millet Khichdi",
        }
    ),
}

# Mapped to real available dishes (dataset has no drinks, chai, pakora, or soup items).
WEATHER_DISHES: dict[str, tuple[frozenset[str], str]] = {
    "hot": (
        frozenset(
            {
                "Quinoa Salad",
                "Sprouts Chaat",
                "Paneer Tikka Salad",
                "Fruit Custard",
                "Lemon Rice",
                "Rava Upma",
                "Idli Sambar",
                "Pani Puri",
                "Bhel Puri",
                "Rasmalai",
            }
        ),
        "Light & refreshing for hot weather (no cold drinks in dataset — closest light picks).",
    ),
    "rainy": (
        frozenset(
            {
                "Vada Pav",
                "Pav Bhaji",
                "Medu Vada",
                "Chole Bhature",
                "Pani Puri",
                "Bhel Puri",
                "Dabeli",
                "Veg Manchurian",
                "Chilli Paneer",
                "Aloo Paratha",
                "Chicken Kathi Roll",
            }
        ),
        "Warm, crispy street-style comfort for rainy weather (no chai/pakora in dataset).",
    ),
    "cold": (
        frozenset(
            {
                "Dal Makhani",
                "Paneer Butter Masala",
                "Kadai Paneer",
                "Butter Chicken",
                "Rogan Josh",
                "Hyderabadi Chicken Biryani",
                "Veg Dum Biryani",
                "Millet Khichdi",
                "Aloo Paratha",
                "Chole Bhature",
                "Chettinad Chicken",
                "Prawn Curry",
                "Veg Hakka Noodles",
                "Veg Manchurian",
            }
        ),
        "Hot, hearty comfort food for chilly weather (no soups in dataset — closest warm picks).",
    ),
}

# Open-Meteo WMO weather interpretation codes
_RAIN_CODES: frozenset[int] = frozenset(
    {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
)

_VARIANT_RE = re.compile(
    r"\s*\((?:Regular|Large|Combo|Small|Half|Full|Family|Mini|Jain|Special)\)\s*$",
    re.IGNORECASE,
)

WeatherFetcher = Callable[[str | None, float | None, float | None], Awaitable[dict[str, Any]]]


def base_dish_name(raw_name: str) -> str:
    name = (raw_name or "").strip()
    for _ in range(2):
        stripped = _VARIANT_RE.sub("", name).strip()
        if stripped == name:
            break
        name = stripped
    return name


def lookup_nutrition_estimate(dish_name: str) -> dict[str, Any]:
    base = base_dish_name(dish_name)
    entry = NUTRITION_ESTIMATES.get(base)
    if entry is None:
        return {
            "calories_est": None,
            "protein_g_est": None,
            "nutrition_status": "unavailable",
            "nutrition_is_estimate": True,
        }
    kcal, protein_g = entry
    return {
        "calories_est": kcal,
        "protein_g_est": protein_g,
        "nutrition_status": "estimated",
        "nutrition_is_estimate": True,
    }


def detect_time_slot(now_utc: datetime | None = None) -> tuple[TimeSlot, datetime]:
    ist_dt = to_ist(now_utc or get_now())
    hour = ist_dt.hour
    if 5 <= hour < 11:
        return "morning", ist_dt
    if 11 <= hour < 16:
        return "lunch", ist_dt
    if 16 <= hour < 22:
        return "evening", ist_dt
    return "late_night", ist_dt


def normalize_time_slot(raw: str | None, *, now_utc: datetime | None = None) -> TimeSlot:
    if raw:
        candidate = raw.strip().lower().replace("-", "_").replace(" ", "_")
        if candidate in VALID_TIME_SLOTS:
            return candidate  # type: ignore[return-value]
    slot, _ = detect_time_slot(now_utc)
    return slot


def describe_weather_code(code: int) -> str:
    if code == 0:
        return "Clear sky"
    if code in (1, 2, 3):
        return "Partly cloudy"
    if code in (45, 48):
        return "Foggy"
    if code in (51, 53, 55, 56, 57):
        return "Drizzle"
    if code in (61, 63, 65, 66, 67):
        return "Rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "Snow / very cold"
    if code in (80, 81, 82):
        return "Rain showers"
    if code in (95, 96, 99):
        return "Thunderstorm"
    return "Mixed weather"


def classify_weather(temp_c: float | None, weather_code: int | None) -> WeatherBucket:
    if weather_code is not None and weather_code in _RAIN_CODES:
        return "rainy"
    if temp_c is not None and temp_c >= 30.0:
        return "hot"
    if temp_c is not None and temp_c <= 20.0:
        return "cold"
    return "default"


_CITY_ALIASES: dict[str, str] = {
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "bengalore": "Bengaluru",
    "bombay": "Mumbai",
    "madras": "Chennai",
    "calcutta": "Kolkata",
    "poona": "Pune",
    "new delhi": "Delhi",
    "delhi ncr": "Delhi",
    "hyd": "Hyderabad",
    "gurgaon": "Gurugram",
    "vizag": "Visakhapatnam",
    "cochin": "Kochi",
    "trivandrum": "Thiruvananthapuram",
}


def normalize_weather_city(raw_city: str | None) -> str:
    cleaned = " ".join((raw_city or "").strip().split())
    if not cleaned:
        return ""
    return _CITY_ALIASES.get(cleaned.lower(), cleaned)


async def fetch_open_meteo_weather(
    city: str | None,
    lat: float | None,
    lng: float | None,
) -> dict[str, Any]:
    """Fetch live weather from Open-Meteo (free, no API key required)."""
    raw_label = (city or "").strip()
    resolved_label = normalize_weather_city(raw_label) or None
    target_lat = lat
    target_lng = lng

    async with httpx.AsyncClient(timeout=8.0) as client:
        if target_lat is None or target_lng is None:
            if not resolved_label:
                return {"ok": False, "reason": "no_location"}
            geo = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": resolved_label, "count": 5, "format": "json"},
            )
            geo.raise_for_status()
            results = geo.json().get("results") or []
            if not results:
                return {"ok": False, "reason": "invalid_city", "city_query": raw_label}
            # Prefer Indian city matches when names collide (e.g. avoid Pakistan towns).
            hit = next(
                (
                    r
                    for r in results
                    if str(r.get("country_code") or "").upper() == "IN"
                    or str(r.get("country") or "").strip().lower() == "india"
                ),
                results[0],
            )
            target_lat = float(hit["latitude"])
            target_lng = float(hit["longitude"])
            country = str(hit.get("country") or "").strip()
            name = str(hit.get("name") or resolved_label).strip()
            resolved_label = f"{name}, {country}" if country else name

        wx = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": target_lat,
                "longitude": target_lng,
                "current": "temperature_2m,weather_code",
            },
        )
        wx.raise_for_status()
        cur = wx.json().get("current") or {}
        temp_c = cur.get("temperature_2m")
        code = cur.get("weather_code")
        temp_val = round(float(temp_c), 1) if temp_c is not None else None
        code_val = int(code) if code is not None else None
        return {
            "ok": True,
            "city_label": resolved_label or "Your location",
            "lat": target_lat,
            "lng": target_lng,
            "temp_c": temp_val,
            "weather_code": code_val,
            "condition": describe_weather_code(code_val) if code_val is not None else "Unknown",
            "bucket": classify_weather(temp_val, code_val),
        }


def _format_off_hours_notice(ist_time: str) -> str:
    return (
        f"Kitchens are currently closed ({ist_time} — most open at 10:00 IST). "
        "Showing safe menu previews; ordering unlocks when kitchens open."
    )


async def _load_safe_open_dishes(
    db: AsyncSession,
    user_id: str | None,
    *,
    veg_only: bool = False,
    budget: int | None = None,
    settings: Settings | None = None,
) -> tuple[list[dict[str, Any]], Profile | None, bool, str]:
    """Load real, diet/allergen-safe dishes; prefer open kitchens, preview active if all closed."""
    cfg = settings or get_settings()
    now_utc = get_now(settings=cfg)
    ist_str = to_ist(now_utc).strftime("%H:%M IST")

    profile: Profile | None = None
    cart: Cart | None = None
    if user_id:
        profile = await db.get(Profile, user_id)
        cart_res = await db.execute(select(Cart).where(Cart.user_id == user_id))
        cart = cart_res.scalar_one_or_none()

    request_diet = "veg" if veg_only else None
    constraints = compute_effective_constraints(
        profile_diet=normalize_diet(profile.diet) if profile else "nonveg",
        profile_allergens=list(profile.allergens or []) if profile else (),
        profile_budget=profile.default_budget if profile else None,
        session_diet=cart.session_diet if cart else None,
        session_allergens=list(cart.session_allergens or []) if cart else (),
        request_diet=request_diet,
        request_budget=budget,
    )

    stmt = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .order_by(Dish.rating.desc(), Dish.price.asc())
    )
    if profile and profile.city:
        stmt = stmt.where(Restaurant.city == profile.city)

    rows = (await db.execute(stmt)).all()
    open_items: list[dict[str, Any]] = []
    preview_items: list[dict[str, Any]] = []
    any_open_restaurant = False

    for dish, rest in rows:
        rest_open_now = is_restaurant_open(rest.is_open, rest.open_hours, now_utc)
        if rest_open_now:
            any_open_restaurant = True
        elif not rest.is_open:
            # Permanently closed venues (is_open=False) are NEVER suggested, even as previews.
            continue
        if budget is not None and dish.price > budget:
            continue
        clean_dish_name = sanitize_text(dish.name)
        safety = evaluate_dish_safety(
            dish_name=clean_dish_name,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            allergens=dish.allergens,
            constraints=constraints,
        )
        if not safety.allowed:
            continue

        eta_min = (
            estimate_eta_minutes(
                dish.prep_minutes,
                haversine_km(profile.lat, profile.lng, rest.lat, rest.lng),
                speed_kmh=cfg.avg_speed_kmh,
            )
            if profile
            else dish.prep_minutes + 15
        )
        nutr = lookup_nutrition_estimate(clean_dish_name)
        payload = {
            "dish_id": dish.id,
            "name": clean_dish_name,
            "base_name": base_dish_name(clean_dish_name),
            "restaurant_id": rest.id,
            "restaurant_name": sanitize_text(rest.name),
            "city": sanitize_text(rest.city),
            "cuisine": sanitize_text(rest.cuisine),
            "price": dish.price,
            "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly,
            "spice_level": dish.spice_level,
            "allergens": list(dish.allergens) if isinstance(dish.allergens, list) else None,
            "prep_minutes": dish.prep_minutes,
            "eta_minutes": eta_min,
            "rating": dish.rating,
            "is_open_now": rest_open_now,
            "open_hours": rest.open_hours,
            **nutr,
        }
        if rest_open_now:
            open_items.append(payload)
        else:
            preview_items.append(payload)

    # Strictly return open dishes whenever ANY kitchen in scope is currently open.
    # Only fall back to safe previews during off-hours (e.g. 02:00–10:00 IST) so the wheel works.
    if any_open_restaurant or not preview_items:
        return open_items, profile, False, ist_str
    return preview_items, profile, True, ist_str


def _pick_unique_bases(
    candidates: list[dict[str, Any]],
    limit: int,
    *,
    shuffle: bool = False,
) -> list[dict[str, Any]]:
    pool = list(candidates)
    if shuffle:
        random.shuffle(pool)
    picked: list[dict[str, Any]] = []
    seen_bases: set[str] = set()
    for item in pool:
        if item["base_name"] in seen_bases:
            continue
        seen_bases.add(item["base_name"])
        picked.append(item)
        if len(picked) >= limit:
            break
    return picked


def get_jankari_meta(now_utc: datetime | None = None) -> dict[str, Any]:
    slot, ist_dt = detect_time_slot(now_utc)
    return {
        "current_slot": slot,
        "ist_time": ist_dt.strftime("%H:%M IST"),
        "greeting": TIME_SLOTS_META[slot]["greeting"],
        "slots": [TIME_SLOTS_META[s] for s in VALID_TIME_SLOTS],
        "missing_dataset_fields": list(MISSING_DATASET_FIELDS),
    }


async def get_calorie_suggestions(
    db: AsyncSession,
    user_id: str | None,
    *,
    calorie_limit: int,
    budget: int | None = None,
    time_slot: str | None = None,
    limit: int = 3,
    settings: Settings | None = None,
) -> dict[str, Any]:
    slot = normalize_time_slot(time_slot)
    slot_bases = TIME_SLOT_DISHES[slot]
    all_safe, _, preview_only, ist_str = await _load_safe_open_dishes(
        db, user_id, budget=budget, settings=settings
    )

    eligible = [
        item
        for item in all_safe
        if item["nutrition_status"] == "estimated"
        and item["calories_est"] is not None
        and item["calories_est"] <= calorie_limit
    ]
    slot_first = [item for item in eligible if item["base_name"] in slot_bases]
    ordered = slot_first + [item for item in eligible if item["base_name"] not in slot_bases]
    picked = _pick_unique_bases(ordered, limit, shuffle=False)

    message: str | None = None
    if not picked:
        message = "No open safe menu items fit that calorie and budget limit right now."
    elif preview_only:
        message = _format_off_hours_notice(ist_str)

    return {
        "time_slot": slot,
        "calorie_limit": calorie_limit,
        "budget": budget,
        "preview_only": preview_only,
        "items": picked,
        "count": len(picked),
        "message": message,
        "disclaimer": (
            "Calories and protein are single-serving estimates (dataset has no nutrition columns)."
        ),
    }


async def get_weather_suggestions(
    db: AsyncSession,
    user_id: str | None,
    *,
    city: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    time_slot: str | None = None,
    weather_fetcher: WeatherFetcher | None = None,
    limit: int = 6,
    settings: Settings | None = None,
) -> dict[str, Any]:
    slot = normalize_time_slot(time_slot)
    fetcher = weather_fetcher or fetch_open_meteo_weather
    wx: dict[str, Any] = {"ok": False, "reason": "no_location"}
    try:
        wx = await fetcher(city, lat, lng)
    except Exception as exc:
        logger.warning("Open-Meteo weather lookup failed: %s", type(exc).__name__)
        wx = {"ok": False, "reason": "weather_unavailable"}

    fallback_used = not bool(wx.get("ok")) or wx.get("bucket") == "default"
    bucket: WeatherBucket = (
        wx["bucket"] if wx.get("ok") and wx.get("bucket") in WEATHER_DISHES else "default"
    )

    all_safe, _, preview_only, ist_str = await _load_safe_open_dishes(
        db, user_id, settings=settings
    )
    if bucket in WEATHER_DISHES:
        target_bases, bucket_reason = WEATHER_DISHES[bucket]
        matched = [item for item in all_safe if item["base_name"] in target_bases]
        why_label = bucket_reason
    else:
        slot_bases = TIME_SLOT_DISHES[slot]
        matched = [item for item in all_safe if item["base_name"] in slot_bases]
        slot_label = TIME_SLOTS_META[slot]["label"]
        why_label = f"Great match for {slot_label} ({TIME_SLOTS_META[slot]['hours']} IST)."

    picked = _pick_unique_bases(matched, limit, shuffle=False)
    for item in picked:
        item["why"] = why_label

    notice: str | None = None
    reason_code = wx.get("reason")
    if reason_code == "invalid_city":
        notice = (
            f"Couldn't find city '{wx.get('city_query')}'. Showing time-of-day suggestions instead."
        )
    elif reason_code == "weather_unavailable":
        notice = "Weather service is unavailable right now — showing time-of-day suggestions."
    elif reason_code == "no_location":
        notice = "Share location or type a city for live weather — showing time-of-day picks."
    elif bucket == "default" and wx.get("ok"):
        notice = (
            f"Pleasant {wx.get('temp_c')}°C weather in {wx.get('city_label')} — "
            f"showing {TIME_SLOTS_META[slot]['label']} picks."
        )
    if preview_only and picked:
        off_note = _format_off_hours_notice(ist_str)
        notice = f"{notice} {off_note}" if notice else off_note

    return {
        "time_slot": slot,
        "preview_only": preview_only,
        "weather": {
            "ok": bool(wx.get("ok")),
            "city_label": wx.get("city_label"),
            "temp_c": wx.get("temp_c"),
            "condition": wx.get("condition"),
            "bucket": bucket,
            "fallback_used": fallback_used,
            "invalid_city": reason_code == "invalid_city",
        },
        "notice": notice,
        "items": picked,
        "count": len(picked),
        "message": None if picked else "No open safe menu items match right now.",
    }


async def get_wheel_items(
    db: AsyncSession,
    user_id: str | None,
    *,
    time_slot: str | None = None,
    veg_only: bool = False,
    budget: int | None = None,
    exclude_ids: list[str] | None = None,
    count: int = 8,
    settings: Settings | None = None,
) -> dict[str, Any]:
    slot = normalize_time_slot(time_slot)
    slot_bases = TIME_SLOT_DISHES[slot]
    all_safe, _, preview_only, ist_str = await _load_safe_open_dishes(
        db, user_id, veg_only=veg_only, budget=budget, settings=settings
    )
    excluded = {i.strip() for i in (exclude_ids or []) if i and i.strip()}
    filtered = [item for item in all_safe if item["dish_id"] not in excluded]
    target_count = max(6, min(count, 8))
    # Prioritize unique time-of-day dishes; fill with other safe dishes if fewer than 6 unique.
    slot_items = [item for item in filtered if item["base_name"] in slot_bases]
    picked = _pick_unique_bases(slot_items, target_count, shuffle=True)
    if len(picked) < 6:
        used_bases = {i["base_name"] for i in picked}
        extras = [item for item in filtered if item["base_name"] not in used_bases]
        picked.extend(_pick_unique_bases(extras, target_count - len(picked), shuffle=True))

    message: str | None = None
    if not picked:
        message = "No open safe menu items match these filters — try raising the budget."
    elif preview_only:
        message = _format_off_hours_notice(ist_str)

    return {
        "time_slot": slot,
        "veg_only": veg_only,
        "budget": budget,
        "preview_only": preview_only,
        "items": picked,
        "count": len(picked),
        "message": message,
    }
