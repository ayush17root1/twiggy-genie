"""Tests for Safe Group Ordering + Per-Person Split Bill (per-friend safety enforcement)."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import Base
from app.db.models import GroupOrder
from app.db.session import create_async_db_engine, get_db
from app.main import create_app
from scripts.seed import seed_database

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_DATA_DIR = PROJECT_ROOT / "data" / "twiggy_genie_v1"
FIXED_NOW_ISO = "2026-12-22T20:00:00+05:30"


@pytest.mark.skipif(not REAL_DATA_DIR.exists(), reason="data/twiggy_genie_v1 not present locally")
@pytest.mark.asyncio
async def test_safe_group_order_per_friend_safety_split_and_host_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'groups.db'}")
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
            host_tok = (
                await http.post(
                    "/api/eval/token",
                    json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 1000},
                )
            ).json()["token"]
            other_tok = (
                await http.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]
            hh = {"Authorization": f"Bearer {host_tok}"}
            ho = {"Authorization": f"Bearer {other_tok}"}

            # Host creates an expiring group order link.
            created = (
                await http.post("/api/groups", json={"title": "Office Lunch"}, headers=hh)
            ).json()
            share_tok = created["share_token"]
            group_id = created["group_id"]
            assert share_tok.startswith("grp_")

            # Token MUST be stored hashed, never plaintext in DB.
            async with factory() as s:
                row = await s.get(GroupOrder, group_id)
                assert row is not None
                assert row.token_hash != share_tok

            # Invalid share token -> 404.
            assert (await http.get("/api/group/grp_does_not_exist")).status_code == 404

            # Guest HTML page loads cleanly.
            assert (await http.get(f"/group/{share_tok}")).status_code == 200

            # Friend A (veg, no gluten allergy) adds D0003 (Rava Upma: gluten + tree_nut).
            r_a = await http.post(
                f"/api/group/{share_tok}/items",
                json={
                    "participant_name": "Aarav",
                    "participant_diet": "veg",
                    "participant_allergens": [],
                    "dish_id": "D0003",
                    "quantity": 1,
                },
            )
            assert r_a.status_code == 201
            price_d3 = r_a.json()["items"][0]["unit_price"]

            # Friend B (gluten-allergic!) MUST be blocked from adding D0003.
            r_b_block = await http.post(
                f"/api/group/{share_tok}/items",
                json={
                    "participant_name": "Diya",
                    "participant_diet": "veg",
                    "participant_allergens": ["gluten"],
                    "dish_id": "D0003",
                    "quantity": 1,
                },
            )
            assert r_b_block.status_code == 400
            assert r_b_block.json()["error"]["code"] == "ALLERGEN_BLOCKED"

            # Friend B adds D0001 (Veg, check restaurant open & same restaurant).
            rest_d3 = r_a.json()["restaurant"]["id"]
            # Search menu of same restaurant for a gluten-free dish for Diya.
            menu = (
                await http.get(
                    f"/api/restaurants/{rest_d3}/menu",
                    params={"diet": "veg", "exclude_allergens": "gluten"},
                )
            ).json()["dishes"]
            assert menu, "Expected at least one safe gluten-free veg dish in same restaurant"
            safe_dish = menu[0]
            # After lock, guest search returns ONLY the locked restaurant with its full safe menu.
            locked_search = (
                await http.get(
                    f"/api/group/{share_tok}/restaurants",
                    params={"diet": "veg", "exclude_allergens": "gluten"},
                )
            ).json()
            assert locked_search["locked_restaurant_id"] == rest_d3
            assert [r["id"] for r in locked_search["restaurants"]] == [rest_d3]
            assert len(locked_search["restaurants"][0]["dishes"]) == len(menu)

            # Lowercase dish_id is normalized cleanly just like cart endpoints.
            r_b = await http.post(
                f"/api/group/{share_tok}/items",
                json={
                    "participant_name": "Diya",
                    "participant_diet": "veg",
                    "participant_allergens": ["gluten"],
                    "dish_id": safe_dish["dish_id"].lower(),
                    "quantity": 2,
                },
            )
            assert r_b.status_code == 201
            grp_state = r_b.json()

            # Per-person split bill MUST match exact DB prices.
            splits = {sp["participant_name"]: sp["total_due"] for sp in grp_state["splits"]}
            assert splits["Aarav"] == price_d3
            assert splits["Diya"] == safe_dish["price"] * 2
            assert grp_state["total"] == price_d3 + safe_dish["price"] * 2

            # Foreign user CANNOT import or close the host's group (404).
            assert (
                await http.post(f"/api/groups/{group_id}/import-to-cart", headers=ho)
            ).status_code == 404
            assert (await http.post(f"/api/groups/{group_id}/close", headers=ho)).status_code == 404

            # Host imports group to cart -> MUST still go through preview_order + place_order!
            imp = await http.post(f"/api/groups/{group_id}/import-to-cart", headers=hh)
            assert imp.status_code == 200
            assert imp.json()["total"] == grp_state["total"]
            assert imp.json()["item_count"] == 3
            assert "host_safety_warnings" in imp.json()

            # Group share link MUST NOT leak owner profile/email/address or allow ordering.
            pub_view = await http.get(f"/api/group/{share_tok}")
            assert pub_view.status_code == 200
            pub_json = pub_view.json()
            for forbidden_key in (
                "host_user_id",
                "user_id",
                "email",
                "address",
                "delivery_address",
                "diet",
                "allergens",
                "default_budget",
                "lat",
                "lng",
                "token_hash",
            ):
                assert forbidden_key not in pub_json
            assert (await http.post(f"/api/group/{share_tok}/order")).status_code in (404, 405)
            assert (await http.post(f"/api/group/{share_tok}/place")).status_code in (404, 405)

            # Closing group blocks any further friend additions (409).
            assert (await http.post(f"/api/groups/{group_id}/close", headers=hh)).status_code == 200
            closed_add = await http.post(
                f"/api/group/{share_tok}/items",
                json={
                    "participant_name": "Late Friend",
                    "participant_diet": "nonveg",
                    "participant_allergens": [],
                    "dish_id": "D0003",
                    "quantity": 1,
                },
            )
            assert closed_add.status_code == 409
    finally:
        await engine.dispose()
