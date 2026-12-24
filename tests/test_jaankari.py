"""Comprehensive tests for GENIE SE JAANKARI (Surprise Me + Nutrition Tracker)."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import Base
from app.db.session import create_async_db_engine
from app.main import create_app
from app.safety.jaankari import (
    detect_health_condition,
    detect_jaankari_intent,
    detect_nutrition_goal,
    format_macro_value,
    parse_meal_entry,
)
from scripts.seed import seed_database
from scripts.seed_nutrition import DEFAULT_NUTRITION_FILE, seed_nutrition

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "twiggy_genie_v1"


def test_all_menu_base_dishes_covered_in_nutrition_seed() -> None:
    dishes = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
    nut_rows = json.loads(DEFAULT_NUTRITION_FILE.read_text(encoding="utf-8"))
    nut_slugs = {r["slug"] for r in nut_rows}
    for d in dishes:
        raw = d["name"].strip().lower()
        if raw == "veg thali (coastal)":
            slug = "veg_thali_coastal"
        else:
            base = re.sub(r"\s*\((?:combo|large|regular|special|mini|half|full)\)\s*$", "", raw)
            slug = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
        assert slug in nut_slugs, f"Missing nutrition entry for {d['name']} -> {slug}"


def test_pure_jaankari_parsers_and_medical_guardrails() -> None:
    assert detect_health_condition("I have diabetes, suggest dinner") == "diabetes"
    assert detect_health_condition("I am pregnant and craving sweet") == "pregnant"
    assert detect_health_condition("recovering from an eating disorder") == "eating disorder"
    assert detect_health_condition("I want paneer biryani") is None

    assert detect_jaankari_intent("I don't know what to order") == "surprise"
    assert detect_jaankari_intent("kuch bhi mangwa de") == "surprise"
    assert detect_jaankari_intent("try another") == "try_another"
    assert detect_jaankari_intent("koi aur") == "try_another"
    assert detect_jaankari_intent("I had idli for breakfast") == "nutrition_log"
    assert detect_jaankari_intent("more protein please") == "nutrition_goal"
    assert detect_jaankari_intent("today's nutrition total") == "view_log"

    assert detect_nutrition_goal("zyada protein") == "more_protein"
    assert detect_nutrition_goal("kam meetha") == "less_sugar"
    assert detect_nutrition_goal("more sugar") == "more_sugar"
    assert detect_nutrition_goal("fewer calories") == "fewer_calories"

    missing_qty = parse_meal_entry("I had idli for breakfast")
    assert missing_qty.needs_quantity is True
    assert missing_qty.meal_slot == "breakfast"
    assert missing_qty.followup_question and "sambar" in missing_qty.followup_question.lower()

    with_qty = parse_meal_entry("I had 2 idlis for breakfast")
    assert with_qty.needs_quantity is False
    assert with_qty.quantity == 2.0
    assert format_macro_value(None, "g") == "unavailable"
    assert format_macro_value(12.0, "g") == "12g"


async def test_jaankari_end_to_end_surprise_nutrition_and_edge_cases(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "jaankari.db"
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with factory() as db:
        await seed_database(db, DATA_DIR)
        await seed_nutrition(db)

    # Pin IST evening so normal restaurants are open
    cfg = Settings(
        _env_file=None,
        app_env="testing",
        database_url=f"sqlite+aiosqlite:///{db_file}",
        twiggy_now="2026-12-22T20:00:00+05:30",
        delivery_fee=0,
        session_secret="test-secret",
    )
    monkeypatch.setattr("app.commerce.jaankari.get_settings", lambda: cfg)

    class ExplodingLLM:
        async def complete(self, _messages, _tools):
            raise RuntimeError("Simulated upstream AI failure (HTTP 429)")

    app = create_app(settings=cfg, session_factory=factory)
    from app.db.session import get_db
    from app.genie.agent import GenieAgent

    async def _override_db():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db
    # Attach failing LLM to prove Jaankari deterministic routes work even if AI fails
    app.state.genie_agent = GenieAgent(settings=cfg, llm=ExplodingLLM())

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Create User A (veg, peanut allergy, NO default budget) and User B
            tok_a = (
                await client.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
                )
            ).json()["token"]
            tok_b = (
                await client.post(
                    "/api/eval/token",
                    json={
                        "diet": "nonveg",
                        "allergens": [],
                        "city": "Bengaluru",
                        "budget": 600,
                    },
                )
            ).json()["token"]
            ha = {"Authorization": f"Bearer {tok_a}"}
            hb = {"Authorization": f"Bearer {tok_b}"}
            sess_a = (await client.post("/api/chat/sessions", headers=ha)).json()["session_id"]

            # 1. Missing budget asks ONLY for budget (skips known diet & allergens)
            ask = (
                await client.post(
                    "/api/jaankari/surprise",
                    json={"session_id": sess_a},
                    headers=ha,
                )
            ).json()
            assert ask["status"] == "needs_info"
            assert ask["missing"] == ["budget"]

            # 2. Budget too low returns cheapest safe open option + gap
            low = (
                await client.post(
                    "/api/jaankari/surprise",
                    json={"session_id": sess_a, "budget": 10},
                    headers=ha,
                )
            ).json()
            assert low["status"] == "budget_too_low"
            assert low["cheapest_alternative"] is not None
            assert low["budget_gap"] == low["cheapest_alternative"]["total"] - 10
            assert low["cheapest_alternative"]["veg_type"] == "veg"
            assert "peanut" not in (low["cheapest_alternative"]["allergens"] or [])

            # 3. Try another NEVER repeats a dish shown in the same chat
            seen: set[str] = set()
            for _ in range(5):
                pick = (
                    await client.post(
                        "/api/jaankari/surprise",
                        json={"session_id": sess_a, "budget": 450},
                        headers=ha,
                    )
                ).json()
                assert pick["status"] == "picked"
                did = pick["item"]["dish_id"]
                assert did not in seen
                seen.add(did)
                assert pick["item"]["total"] <= 450
                assert pick["item"]["delivery_fee"] == 0
                assert pick["item"]["tax"] == 0
                assert pick["item"]["photo_url"].startswith("/static/photos/")

            # 4. Missing quantity asks follow-up and does NOT log prematurely
            mq = (
                await client.post(
                    "/api/jaankari/route",
                    json={"message": "I had idli for breakfast", "session_id": sess_a},
                    headers=ha,
                )
            ).json()
            assert mq["handled"] is True
            assert mq["result"]["status"] == "needs_quantity"
            assert "sambar" in mq["result"]["followup_question"].lower()
            assert (await client.get("/api/jaankari/meals", headers=ha)).json()["meals"] == []

            # 5. Log known meal (2 idlis) + sambar -> accurate running totals
            log1 = (
                await client.post(
                    "/api/jaankari/meals",
                    json={"text": "I had 2 idlis for breakfast", "session_id": sess_a},
                    headers=ha,
                )
            ).json()
            assert log1["status"] == "logged"
            meal1_id = log1["meal"]["id"]
            assert log1["meal"]["calories_kcal"] == 116.0
            assert log1["totals"]["protein_g"] == 4.0

            log2 = (
                await client.post(
                    "/api/jaankari/meals",
                    json={"food_name": "sambar", "quantity": 1, "meal_slot": "breakfast"},
                    headers=ha,
                )
            ).json()
            assert log2["totals"]["calories_kcal"] == 201.0

            # 6. Edit meal quantity -> recalculates running total; cross-user gets 404
            assert (
                await client.patch(
                    f"/api/jaankari/meals/{meal1_id}", json={"quantity": 4}, headers=hb
                )
            ).status_code == 404
            upd = (
                await client.patch(
                    f"/api/jaankari/meals/{meal1_id}", json={"quantity": 4}, headers=ha
                )
            ).json()
            assert upd["meal"]["calories_kcal"] == 232.0
            assert upd["totals"]["calories_kcal"] == 317.0

            # 7. Unknown food & missing-macro item never invent numbers
            unk = (
                await client.post(
                    "/api/jaankari/meals",
                    json={"food_name": "unicorn galaxy halwa", "quantity": 1},
                    headers=ha,
                )
            ).json()
            assert unk["unknown_food"] is True
            assert unk["meal"]["calories_kcal"] is None
            assert unk["meal"]["display"]["calories"] == "unavailable"

            sab = (
                await client.post(
                    "/api/jaankari/meals",
                    json={"food_name": "sabudana khichdi", "quantity": 1},
                    headers=ha,
                )
            ).json()
            assert sab["meal"]["calories_kcal"] == 340.0
            assert sab["meal"]["sugar_g"] is None
            assert sab["meal"]["display"]["sugar"] == "unavailable"

            # 8. Delete meal updates running total; cross-user delete gets 404
            assert (
                await client.delete(f"/api/jaankari/meals/{meal1_id}", headers=hb)
            ).status_code == 404
            deleted = (await client.delete(f"/api/jaankari/meals/{meal1_id}", headers=ha)).json()
            assert deleted["status"] == "deleted"

            # 9. Health condition triggers doctor/dietitian deflection
            med = (
                await client.post(
                    "/api/jaankari/route",
                    json={"message": "I have diabetes, what should I eat?"},
                    headers=ha,
                )
            ).json()
            assert med["handled"] is True
            assert med["result"]["status"] == "medical_notice"
            assert "doctor" in med["result"]["message"].lower()

            # 10. Nutrition goal suggestions respect diet, allergens, budget & return 2-3 dishes
            for goal in ("more_protein", "less_sugar", "more_sugar", "fewer_calories"):
                sug = (
                    await client.post(
                        "/api/jaankari/suggest",
                        json={"goal": goal, "budget": 500},
                        headers=ha,
                    )
                ).json()
                assert sug["status"] == "suggested"
                assert 2 <= len(sug["suggestions"]) <= 3
                for item in sug["suggestions"]:
                    assert item["veg_type"] == "veg"
                    assert "peanut" not in (item["allergens"] or [])
                    assert item["total"] <= 500
                    assert item["nutrition"] is not None

            # 11. Closed-hours / out-of-stock check (03:30 AM IST -> no open restaurants)
            from app.commerce.jaankari import surprise_me

            async with factory() as db:
                closed_res = await surprise_me(
                    db,
                    (await client.get("/api/profile", headers=ha)).json()["user_id"],
                    budget=500,
                    now=datetime(2026, 12, 22, 22, 0, tzinfo=UTC),  # 03:30 AM IST
                    settings=Settings(_env_file=None, delivery_fee=0),
                )
                assert closed_res["status"] == "unavailable"
    finally:
        await engine.dispose()
