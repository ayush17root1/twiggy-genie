"""Tests for Taste Memory: order history ratings, worth-repeating flags, and safety guards."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import Base
from app.db.session import create_async_db_engine, get_db
from app.genie.memory import compute_order_favorites
from app.main import create_app
from scripts.seed import seed_database

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_DATA_DIR = PROJECT_ROOT / "data" / "twiggy_genie_v1"
FIXED_NOW_ISO = "2026-12-22T20:00:00+05:30"


@pytest.mark.skipif(not REAL_DATA_DIR.exists(), reason="data/twiggy_genie_v1 not present locally")
@pytest.mark.asyncio
async def test_order_ratings_worth_repeating_sanitization_and_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'ratings.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        assert await seed_database(session, REAL_DATA_DIR) == (120, 3000)

    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    cfg = Settings(_env_file=None, twiggy_now=FIXED_NOW_ISO)
    app = create_app(settings=cfg, session_factory=factory)

    async def _ov() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _ov

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            tok_a = (
                await http.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]
            tok_b = (
                await http.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]
            ha = {"Authorization": f"Bearer {tok_a}"}
            hb = {"Authorization": f"Bearer {tok_b}"}

            # Place order 1 (D0003) and rate it 3 stars -> worth_repeating is True.
            await http.post("/api/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=ha)
            p1 = (await http.post("/api/orders/preview", headers=ha)).json()
            o1 = (
                await http.post(
                    "/api/orders", json={"confirmation_id": p1["confirmation_id"]}, headers=ha
                )
            ).json()

            # Cross-user rating MUST behave as 404.
            assert (
                await http.post(
                    f"/api/orders/{o1['order_id']}/rating",
                    json={"rating": 5, "note": "hack"},
                    headers=hb,
                )
            ).status_code == 404

            # Invalid rating bounds rejected (422).
            assert (
                await http.post(
                    f"/api/orders/{o1['order_id']}/rating",
                    json={"rating": 6},
                    headers=ha,
                )
            ).status_code == 422

            # Valid 3-star rating with HTML/script note gets sanitized & marks worth_repeating.
            r1 = await http.post(
                f"/api/orders/{o1['order_id']}/rating",
                json={"rating": 3, "note": "<script>x()</script> Worth doing again!"},
                headers=ha,
            )
            assert r1.status_code == 200
            body1 = r1.json()
            assert body1["user_rating"] == 3
            assert body1["worth_repeating"] is True
            assert "<script>" not in (body1["user_note"] or "")
            assert "Worth doing again!" in (body1["user_note"] or "")

            # Place order 2 (D0001) and rate it 1 star -> excluded from favorites.
            await http.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=ha)
            p2 = (await http.post("/api/orders/preview", headers=ha)).json()
            o2 = (
                await http.post(
                    "/api/orders", json={"confirmation_id": p2["confirmation_id"]}, headers=ha
                )
            ).json()
            r2 = await http.post(
                f"/api/orders/{o2['order_id']}/rating",
                json={"rating": 1, "note": "too oily"},
                headers=ha,
            )
            assert r2.status_code == 200
            assert r2.json()["worth_repeating"] is False

            # Cancelled order cannot be rated (409).
            await http.post("/api/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=ha)
            p3 = (await http.post("/api/orders/preview", headers=ha)).json()
            o3 = (
                await http.post(
                    "/api/orders", json={"confirmation_id": p3["confirmation_id"]}, headers=ha
                )
            ).json()
            await http.post(f"/api/orders/{o3['order_id']}/cancel", headers=ha)
            assert (
                await http.post(
                    f"/api/orders/{o3['order_id']}/rating",
                    json={"rating": 4},
                    headers=ha,
                )
            ).status_code == 409

            # Verify Taste Memory includes 3-star dish (D0003) and excludes 1-star dish (D0001).
            favs = (await http.get("/api/profile/favorites", headers=ha)).json()["favorites"]
            fav_ids = [f["dish_id"] for f in favs]
            assert "D0003" in fav_ids
            assert "D0001" not in fav_ids
            d3 = next(f for f in favs if f["dish_id"] == "D0003")
            assert d3["avg_rating"] == 3.0
            assert d3["worth_repeating"] is True

            # Also verify compute_order_favorites returns note safely.
            async with factory() as s:
                profile_id = (await http.get("/api/profile", headers=ha)).json()["user_id"]
                mem = await compute_order_favorites(s, profile_id)
                assert mem[0]["avg_rating"] == 3.0
                assert "Worth doing again!" in (mem[0]["last_note"] or "")
    finally:
        await engine.dispose()
