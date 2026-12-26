"""Tests for Genie Se Jankari (IST slots, calories, weather fallbacks, wheel, UI safety)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.commerce.jankari import (
    classify_weather,
    detect_time_slot,
    get_jankari_meta,
    lookup_nutrition_estimate,
)
from app.config import Settings
from app.db.base import Base
from app.db.models import Dish, Restaurant
from app.db.session import create_async_db_engine, get_db
from app.main import create_app

WEB_DIR = Path(__file__).resolve().parent.parent / "app" / "web"

SAMPLE_RESTAURANTS = [
    ("R_DEL", "Delhi Kitchen", "Delhi", "North Indian", 28.6139, 77.2090, 4.4, "00:00-23:59", True),
    ("R_MUM", "Mumbai Bites", "Mumbai", "Street Food", 19.0760, 72.8777, 4.3, "00:00-23:59", True),
    ("R_CHN", "Chennai Fresh", "Chennai", "Healthy", 13.0827, 80.2707, 4.5, "00:00-23:59", True),
    ("R_CLS", "Closed Spot", "Delhi", "North Indian", 28.6200, 77.2100, 4.0, "00:00-23:59", False),
]

SAMPLE_DISHES = [
    ("D01", "R_DEL", "Idli Sambar", "veg", True, 1, [], 140, 15, 4.5),
    ("D02", "R_DEL", "Masala Dosa", "veg", False, 2, ["dairy"], 190, 18, 4.6),
    ("D03", "R_DEL", "Dal Makhani", "veg", False, 2, ["dairy"], 290, 25, 4.7),
    ("D04", "R_DEL", "Paneer Butter Masala", "veg", False, 2, ["dairy"], 320, 22, 4.6),
    ("D05", "R_DEL", "Quinoa Salad", "veg", True, 0, [], 260, 12, 4.4),
    ("D06", "R_DEL", "Sprouts Chaat", "veg", True, 1, [], 160, 10, 4.3),
    ("D07", "R_DEL", "Vada Pav", "veg", False, 3, ["gluten"], 110, 12, 4.5),
    ("D08", "R_DEL", "Pav Bhaji", "veg", False, 2, ["dairy", "gluten"], 210, 18, 4.6),
    ("D09", "R_DEL", "Veg Manchurian", "veg", False, 3, ["soy", "gluten"], 230, 20, 4.2),
    ("D10", "R_DEL", "Millet Khichdi", "veg", True, 1, [], 220, 20, 4.4),
    ("D11", "R_DEL", "Pani Puri", "veg", True, 2, ["gluten"], 120, 10, 4.5),
    ("D12", "R_DEL", "Bhel Puri", "veg", True, 2, ["gluten"], 130, 10, 4.4),
    ("D13", "R_DEL", "Peanut Chikki", "veg", True, 0, ["peanut"], 150, 5, 4.3),
    ("D14", "R_DEL", "Butter Chicken", "nonveg", False, 2, ["dairy"], 360, 28, 4.8),
    ("D15", "R_DEL", "Rogan Josh", "nonveg", False, 3, [], 420, 30, 4.6),
    ("D16", "R_DEL", "Veg Dum Biryani", "veg", False, 2, ["dairy"], 280, 25, 4.5),
    ("D17", "R_CLS", "Aloo Paratha", "veg", False, 2, ["gluten"], 150, 15, 4.9),
    ("D18", "R_MUM", "Vada Pav", "veg", False, 3, ["gluten"], 95, 10, 4.6),
    ("D19", "R_MUM", "Pav Bhaji", "veg", False, 2, ["dairy", "gluten"], 190, 16, 4.5),
    ("D20", "R_CHN", "Quinoa Salad", "veg", True, 0, [], 250, 12, 4.6),
    ("D21", "R_CHN", "Sprouts Chaat", "veg", True, 1, [], 150, 10, 4.5),
]


async def _seed_temp_db(db_path: Path) -> async_sessionmaker[AsyncSession]:
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        for rid, name, city, cuisine, lat, lng, rating, hours, is_open in SAMPLE_RESTAURANTS:
            session.add(
                Restaurant(
                    id=rid,
                    name=name,
                    city=city,
                    cuisine=cuisine,
                    description="",
                    lat=lat,
                    lng=lng,
                    rating=rating,
                    open_hours=hours,
                    is_open=is_open,
                    price_band=2,
                )
            )
        for did, rid, name, veg, jain, spice, allergens, price, prep, rating in SAMPLE_DISHES:
            session.add(
                Dish(
                    id=did,
                    restaurant_id=rid,
                    name=name,
                    veg_type=veg,
                    jain_friendly=jain,
                    spice_level=spice,
                    allergens=allergens,
                    price=price,
                    prep_minutes=prep,
                    rating=rating,
                )
            )
        await session.commit()
    return factory


@pytest.mark.parametrize(
    ("ist_hour", "ist_min", "expected_slot"),
    [
        (5, 0, "morning"),
        (8, 30, "morning"),
        (10, 59, "morning"),
        (11, 0, "lunch"),
        (13, 30, "lunch"),
        (15, 59, "lunch"),
        (16, 0, "evening"),
        (19, 15, "evening"),
        (21, 59, "evening"),
        (22, 0, "late_night"),
        (23, 45, "late_night"),
        (2, 30, "late_night"),
        (4, 59, "late_night"),
    ],
)
def test_detect_all_four_ist_time_slots(ist_hour: int, ist_min: int, expected_slot: str) -> None:
    total_utc_min = ist_hour * 60 + ist_min - 330
    day = 25 if total_utc_min >= 0 else 24
    total_utc_min %= 1440
    utc_dt = datetime(2026, 12, day, total_utc_min // 60, total_utc_min % 60, tzinfo=UTC)
    slot, ist_dt = detect_time_slot(utc_dt)
    assert slot == expected_slot
    assert ist_dt.hour == ist_hour


def test_weather_classification_and_nutrition_unavailable_guard() -> None:
    assert classify_weather(35.0, 0) == "hot"
    assert classify_weather(24.0, 61) == "rainy"
    assert classify_weather(32.0, 95) == "rainy"
    assert classify_weather(14.0, 1) == "cold"
    assert classify_weather(25.0, 2) == "default"

    est = lookup_nutrition_estimate("Paneer Butter Masala (Combo)")
    assert est["nutrition_status"] == "estimated"
    assert est["nutrition_is_estimate"] is True
    assert est["calories_est"] is not None

    missing = lookup_nutrition_estimate("Imaginary Dragon Soup")
    assert missing["nutrition_status"] == "unavailable"
    assert missing["calories_est"] is None
    assert missing["protein_g_est"] is None

    meta = get_jankari_meta(datetime(2026, 12, 25, 13, 30, tzinfo=UTC))
    assert meta["current_slot"] == "evening"
    assert len(meta["slots"]) == 4
    assert meta["missing_dataset_fields"]


@pytest.mark.asyncio
async def test_jankari_endpoints_calories_weather_fallbacks_and_wheel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", "2026-12-22T20:00:00+05:30")
    factory = await _seed_temp_db(tmp_path / "jankari.db")
    app = create_app(settings=Settings(_env_file=None, app_env="development"))

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        meta = client.get("/api/jankari/meta")
        assert meta.status_code == 200
        assert meta.json()["current_slot"] == "evening"

        # Closed restaurant dishes must never appear.
        for kcal in (300, 500, 700):
            res = client.get(f"/api/jankari/calories?calorie_limit={kcal}&time_slot=lunch")
            assert res.status_code == 200
            data = res.json()
            assert data["count"] <= 3
            for item in data["items"]:
                assert item["calories_est"] <= kcal
                assert item["nutrition_status"] == "estimated"
                assert item["restaurant_id"] != "R_CLS"

        empty_cal = client.get("/api/jankari/calories?calorie_limit=50&budget=10")
        assert empty_cal.status_code == 200
        assert empty_cal.json()["items"] == []
        assert empty_cal.json()["message"]

        async def hot_wx(_c, _lat, _lng):
            return {
                "ok": True,
                "city_label": "Chennai, India",
                "temp_c": 35.2,
                "condition": "Clear sky",
                "bucket": "hot",
            }

        app.state.jankari_weather_fetcher = hot_wx
        hot = client.get("/api/jankari/weather?city=Chennai&time_slot=lunch").json()
        assert hot["weather"]["temp_c"] == 35.2
        assert hot["weather"]["bucket"] == "hot"
        assert hot["items"] and all("hot weather" in i["why"].lower() for i in hot["items"])

        async def rainy_wx(_c, _lat, _lng):
            return {
                "ok": True,
                "city_label": "Mumbai, India",
                "temp_c": 24.5,
                "condition": "Rain",
                "bucket": "rainy",
            }

        app.state.jankari_weather_fetcher = rainy_wx
        rainy = client.get("/api/jankari/weather?city=Mumbai&time_slot=evening").json()
        assert rainy["weather"]["bucket"] == "rainy"
        assert rainy["items"] and all("rainy weather" in i["why"].lower() for i in rainy["items"])

        async def cold_wx(_c, _lat, _lng):
            return {
                "ok": True,
                "city_label": "Delhi, India",
                "temp_c": 12.1,
                "condition": "Foggy",
                "bucket": "cold",
            }

        app.state.jankari_weather_fetcher = cold_wx
        cold = client.get("/api/jankari/weather?city=Delhi&time_slot=late_night").json()
        assert cold["weather"]["bucket"] == "cold"
        assert cold["items"] and all("chilly weather" in i["why"].lower() for i in cold["items"])

        async def invalid_wx(_c, _lat, _lng):
            return {"ok": False, "reason": "invalid_city", "city_query": "NoSuchCityXYZ"}

        app.state.jankari_weather_fetcher = invalid_wx
        inv = client.get("/api/jankari/weather?city=NoSuchCityXYZ&time_slot=morning").json()
        assert inv["weather"]["invalid_city"] is True
        assert inv["weather"]["fallback_used"] is True
        assert inv["items"]

        async def no_loc_wx(_c, _lat, _lng):
            return {"ok": False, "reason": "no_location"}

        app.state.jankari_weather_fetcher = no_loc_wx
        denied = client.get("/api/jankari/weather?time_slot=evening").json()
        assert denied["weather"]["fallback_used"] is True
        assert denied["items"]

        async def boom_wx(_c, _lat, _lng):
            raise RuntimeError("Open-Meteo timeout")

        app.state.jankari_weather_fetcher = boom_wx
        down = client.get("/api/jankari/weather?city=Pune&time_slot=lunch").json()
        assert down["weather"]["fallback_used"] is True
        assert "unavailable" in (down["notice"] or "").lower()
        assert down["items"]

        w1 = client.get("/api/jankari/wheel?time_slot=evening&veg_only=true&budget=450").json()
        assert 6 <= w1["count"] <= 8
        assert all(i["veg_type"] == "veg" and i["price"] <= 450 for i in w1["items"])

        excluded = w1["items"][0]["dish_id"]
        w2 = client.get(
            f"/api/jankari/wheel?time_slot=evening&veg_only=true&exclude_ids={excluded}"
        ).json()
        assert all(i["dish_id"] != excluded for i in w2["items"])

        empty_w = client.get("/api/jankari/wheel?budget=10").json()
        assert empty_w["items"] == []
        assert empty_w["message"]

        # Authenticated user (exercises haversine_km + ETA + diet/allergen + city filtering).
        tok_r = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Delhi", "budget": 500},
        )
        assert tok_r.status_code == 200
        auth_h = {"Authorization": f"Bearer {tok_r.json()['token']}"}
        app.state.jankari_weather_fetcher = cold_wx
        auth_cal = client.get("/api/jankari/calories?calorie_limit=700", headers=auth_h)
        assert auth_cal.status_code == 200 and auth_cal.json()["items"]
        auth_wx = client.get("/api/jankari/weather?city=Delhi", headers=auth_h)
        assert auth_wx.status_code == 200 and auth_wx.json()["items"]
        auth_w = client.get("/api/jankari/wheel?veg_only=true", headers=auth_h)
        assert auth_w.status_code == 200 and auth_w.json()["items"]
        assert all(
            i["city"] == "Delhi"
            and i["veg_type"] == "veg"
            and "peanut" not in (i["allergens"] or [])
            for i in auth_w.json()["items"]
        )

        # Session-tightened constraints (e.g., chat narrowed diet to jain + excluded gluten)
        # MUST apply to Jankari calories, weather, and wheel immediately.
        tight = client.post(
            "/api/cart/constraints",
            json={"diet": "jain", "exclude_allergens": ["gluten"]},
            headers=auth_h,
        )
        assert tight.status_code == 200
        j_cal = client.get("/api/jankari/calories?calorie_limit=700", headers=auth_h).json()
        assert j_cal["items"]
        assert all(
            i["jain_friendly"] is True and "gluten" not in (i["allergens"] or [])
            for i in j_cal["items"]
        )
        j_w = client.get("/api/jankari/wheel", headers=auth_h).json()
        assert j_w["items"]
        assert all(
            i["jain_friendly"] is True and "gluten" not in (i["allergens"] or [])
            for i in j_w["items"]
        )


def test_jankari_web_files_use_safe_dom_only() -> None:
    js = (WEB_DIR / "jankari.js").read_text(encoding="utf-8")
    css = (WEB_DIR / "jankari.css").read_text(encoding="utf-8")
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for forbidden in ("innerHTML", "outerHTML", "document.write"):
        assert forbidden not in js
    assert "Tap to continue" in js
    assert "jg-float-body" in css
    assert "prefers-reduced-motion" in css
    assert 'data-tab="jankari"' in html
    assert "tab-jankari" in html


@pytest.mark.asyncio
async def test_weather_city_aliases_and_prefers_india(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from app.commerce.jankari import fetch_open_meteo_weather, normalize_weather_city

    assert normalize_weather_city("bangalore") == "Bengaluru"
    assert normalize_weather_city("  BLR ") == "Bengaluru"
    assert normalize_weather_city("Bombay") == "Mumbai"
    assert normalize_weather_city("Madras") == "Chennai"
    assert normalize_weather_city("London") == "London"

    seen_params: dict[str, object] = {}

    class FakeResp:
        def __init__(self, data: dict) -> None:
            self._data = data

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._data

    class FakeClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, url: str, params: dict | None = None):
            if "geocoding-api" in url:
                seen_params.update(params or {})
                return FakeResp(
                    {
                        "results": [
                            {
                                "name": "Bengaluru Town",
                                "country": "Pakistan",
                                "country_code": "PK",
                                "latitude": 24.8,
                                "longitude": 67.0,
                            },
                            {
                                "name": "Bengaluru",
                                "country": "India",
                                "country_code": "IN",
                                "latitude": 12.97,
                                "longitude": 77.59,
                            },
                        ]
                    }
                )
            return FakeResp({"current": {"temperature_2m": 24.0, "weather_code": 0}})

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    wx = await fetch_open_meteo_weather("bangalore", None, None)
    assert wx["ok"] is True
    assert seen_params["name"] == "Bengaluru"
    assert seen_params["count"] == 5
    assert wx["city_label"] == "Bengaluru, India"


@pytest.mark.asyncio
async def test_jankari_off_hours_shows_safe_previews_excluding_permanently_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 09:45 IST — before 10:00 opening; replace hours with 10:00-23:00 while keeping R_CLS False.
    monkeypatch.setenv("TWIGGY_NOW", "2026-12-26T09:45:00+05:30")
    factory = await _seed_temp_db(tmp_path / "jankari_offhours.db")
    async with factory() as session:
        from sqlalchemy import update

        await session.execute(update(Restaurant).values(open_hours="10:00-23:00"))
        await session.commit()

    app = create_app(settings=Settings(_env_file=None, app_env="development"))

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        wheel = client.get("/api/jankari/wheel?veg_only=true")
        assert wheel.status_code == 200
        data = wheel.json()
        assert data["preview_only"] is True
        assert 6 <= data["count"] <= 8
        assert "closed" in (data["message"] or "").lower()
        assert all(
            i["restaurant_id"] != "R_CLS" and i["veg_type"] == "veg" and i["is_open_now"] is False
            for i in data["items"]
        )

        cal = client.get("/api/jankari/calories?calorie_limit=500")
        assert cal.status_code == 200
        assert cal.json()["preview_only"] is True
        assert cal.json()["items"]
