"""Tests for Genie Se Jankari (IST slots, calories, weather fallbacks, wheel, UI safety)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.commerce.jankari import (
    classify_weather,
    detect_time_slot,
    get_jankari_meta,
    lookup_nutrition_estimate,
)
from app.config import Settings
from app.main import create_app

WEB_DIR = Path(__file__).resolve().parent.parent / "app" / "web"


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
    # IST = UTC + 05:30 -> convert IST hh:mm into UTC timestamp on 2026-12-25.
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


def test_jankari_endpoints_calories_weather_fallbacks_and_wheel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", "2026-12-22T20:00:00+05:30")
    app = create_app(settings=Settings(_env_file=None, app_env="development"))

    with TestClient(app) as client:
        # Meta
        meta = client.get("/api/jankari/meta")
        assert meta.status_code == 200
        assert meta.json()["current_slot"] == "evening"

        # Calorie presets (300, 500, 700) + impossible limit (no matching items)
        for kcal in (300, 500, 700):
            res = client.get(f"/api/jankari/calories?calorie_limit={kcal}&time_slot=lunch")
            assert res.status_code == 200
            data = res.json()
            assert data["count"] <= 3
            for item in data["items"]:
                assert item["calories_est"] <= kcal
                assert item["nutrition_status"] == "estimated"

        empty_cal = client.get("/api/jankari/calories?calorie_limit=50&budget=10")
        assert empty_cal.status_code == 200
        assert empty_cal.json()["items"] == []
        assert empty_cal.json()["message"]

        # Weather: hot, rainy, cold, pleasant, invalid city, denied/no location, network error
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

        # Wheel: 6-8 items, veg_only + budget, repeated spin exclusion, empty result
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

        # Authenticated user (with real profile lat/lng -> exercises haversine_km + ETA formula!)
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
