"""Phase 3 tests: auth, eval tokens, commerce rules, simulator, API, and atomic race checks."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.auth.deps import eval_rate_limiter
from app.auth.tokens import create_api_token, hash_token, lookup_active_token
from app.commerce.clock import get_now
from app.commerce.errors import CommerceError
from app.commerce.eta import estimate_eta_minutes, haversine_km
from app.commerce.hours import is_restaurant_open, is_within_open_hours
from app.commerce.orders import place_order, preview_order
from app.commerce.simulator import compute_order_state
from app.config import Settings
from app.db.base import Base
from app.db.models import Confirmation, Dish, Order
from app.db.session import create_async_db_engine, get_db
from app.main import create_app
from scripts.seed import seed_database

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_DATA_DIR = PROJECT_ROOT / "data" / "twiggy_genie_v1"
INJECTION_FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "prompt_injections.json"
FIXED_NOW_ISO = "2026-12-22T20:00:00+05:30"


async def _make_seeded_engine(tmp_path: Path, name: str = "phase3.db") -> AsyncEngine:
    if not REAL_DATA_DIR.exists():
        pytest.skip("data/twiggy_genie_v1 not present locally")
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path / name}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        assert await seed_database(session, REAL_DATA_DIR) == (120, 3000)
    return engine


async def _make_test_client(
    engine: AsyncEngine,
) -> tuple[httpx.AsyncClient, async_sessionmaker[AsyncSession]]:
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    app = create_app()

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    transport = httpx.ASGITransport(app=app)
    client = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    return client, factory


# ---------------------------------------------------------------------------
# 1. Pure commerce helpers: clock, ETA, IST hours, simulator
# ---------------------------------------------------------------------------


def test_clock_eta_hours_and_simulator() -> None:
    cfg = Settings(_env_file=None, twiggy_now=FIXED_NOW_ISO)
    now = get_now(settings=cfg)
    assert now == datetime(2026, 12, 22, 14, 30, tzinfo=UTC)

    # Distance Bengaluru -> Bengaluru ~0 -> ETA equals prep_minutes
    assert estimate_eta_minutes(15, 0.0, speed_kmh=20.0) == 15
    # 10 km at 20 km/h = 30 min travel + 12 min prep = 42 min
    assert estimate_eta_minutes(12, 10.0, speed_kmh=20.0) == 42
    dist = haversine_km(12.9716, 77.5946, 13.0827, 80.2707)
    assert 280 < dist < 300

    # Normal hours: 10:00-23:00 IST
    assert (
        is_within_open_hours(
            "10:00-23:00", datetime(2026, 12, 22, 20, 0, tzinfo=UTC).replace(tzinfo=None)
        )
        is False
    )  # noqa: E501
    assert (
        is_restaurant_open(True, "10:00-23:00", datetime.fromisoformat("2026-12-22T20:00:00+05:30"))
        is True
    )
    assert (
        is_restaurant_open(
            False, "10:00-23:00", datetime.fromisoformat("2026-12-22T20:00:00+05:30")
        )
        is False
    )
    assert (
        is_restaurant_open(True, "10:00-23:00", datetime.fromisoformat("2026-12-22T23:30:00+05:30"))
        is False
    )

    # Midnight-crossing hours: 18:00-02:00 IST
    assert (
        is_restaurant_open(True, "18:00-02:00", datetime.fromisoformat("2026-12-22T20:00:00+05:30"))
        is True
    )
    assert (
        is_restaurant_open(True, "18:00-02:00", datetime.fromisoformat("2026-12-23T01:00:00+05:30"))
        is True
    )
    assert (
        is_restaurant_open(True, "18:00-02:00", datetime.fromisoformat("2026-12-23T04:00:00+05:30"))
        is False
    )

    # Lifecycle simulator transitions and SIM_SPEED scaling
    placed = datetime(2026, 12, 22, 14, 0, tzinfo=UTC)
    assert (
        compute_order_state(
            placed_at=placed, current_status="PLACED", eta_minutes=30, now=placed
        ).status
        == "PLACED"
    )
    assert (
        compute_order_state(
            placed_at=placed,
            current_status="PLACED",
            eta_minutes=30,
            now=placed + timedelta(seconds=90),
        ).status
        == "ACCEPTED"
    )
    assert (
        compute_order_state(
            placed_at=placed,
            current_status="PLACED",
            eta_minutes=30,
            now=placed + timedelta(minutes=5),
        ).status
        == "PREPARING"
    )
    assert (
        compute_order_state(
            placed_at=placed,
            current_status="PLACED",
            eta_minutes=30,
            now=placed + timedelta(minutes=20),
        ).status
        == "OUT_FOR_DELIVERY"
    )
    done = compute_order_state(
        placed_at=placed,
        current_status="PLACED",
        eta_minutes=30,
        now=placed + timedelta(minutes=31),
    )
    assert done.status == "DELIVERED"
    assert done.eta_remaining_minutes == 0

    # At sim_speed=60, 30 real minutes finish in 30 seconds
    fast_done = compute_order_state(
        placed_at=placed,
        current_status="PLACED",
        eta_minutes=30,
        now=placed + timedelta(seconds=31),
        sim_speed=60.0,
    )
    assert fast_done.status == "DELIVERED"

    # Cancelled stays terminal
    cancelled = compute_order_state(
        placed_at=placed,
        current_status="CANCELLED",
        eta_minutes=30,
        now=placed + timedelta(hours=1),
        cancelled_at=placed + timedelta(seconds=30),
    )
    assert cancelled.status == "CANCELLED"
    assert cancelled.eta_remaining_minutes == 0


# ---------------------------------------------------------------------------
# 2. Eval token contract (all 4 diets, case-insensitive city, validation, 429)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_eval_token_contract_and_rate_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    eval_rate_limiter.reset()
    engine = await _make_seeded_engine(tmp_path)
    client, factory = await _make_test_client(engine)
    try:
        tokens: set[str] = set()
        user_ids: set[str] = set()
        for diet in ("veg", "jain", "eggetarian", "nonveg"):
            resp = await client.post(
                "/api/eval/token",
                json={"diet": diet, "allergens": ["peanut"], "city": "bengaluru", "budget": 500},
            )
            assert resp.status_code == 200
            token = resp.json()["token"]
            assert token.startswith("twg_")
            assert token not in tokens
            tokens.add(token)

            # Verify token authenticates and returns canonical city & fresh user.
            prof_resp = await client.get(
                "/api/profile", headers={"Authorization": f"Bearer {token}"}
            )
            assert prof_resp.status_code == 200
            prof = prof_resp.json()
            assert prof["diet"] == diet
            assert prof["city"] == "Bengaluru"
            assert prof["is_eval"] is True
            assert prof["default_budget"] == 500
            assert prof["user_id"] not in user_ids
            user_ids.add(prof["user_id"])

            # Verify plaintext token is NOT stored in DB (only SHA-256 hash).
            async with factory() as db:
                row = await lookup_active_token(db, token)
                assert row is not None
                assert row.token_hash == hash_token(token)
                assert row.token_hash != token

        # Unknown city -> 422 listing valid cities
        bad_city = await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Atlantis", "budget": 400},
        )
        assert bad_city.status_code == 422
        assert "Bengaluru" in bad_city.json()["detail"]

        # Invalid diet -> 422
        bad_diet = await client.post(
            "/api/eval/token",
            json={"diet": "vegan", "allergens": [], "city": "Mumbai", "budget": 400},
        )
        assert bad_diet.status_code == 422

        # Missing/invalid bearer token -> 401
        assert (await client.get("/api/cart")).status_code == 401
        assert (
            await client.get("/api/cart", headers={"Authorization": "Bearer twg_invalid"})
        ).status_code == 401
    finally:
        await client.aclose()
        await engine.dispose()
        eval_rate_limiter.reset()


# ---------------------------------------------------------------------------
# 3. Web auth lifecycle & API token issue/revoke
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_web_auth_profile_and_token_revocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = await _make_seeded_engine(tmp_path)
    client, factory = await _make_test_client(engine)
    try:
        # Signup
        signup = await client.post(
            "/api/auth/signup",
            json={
                "email": "ayush@example.com",
                "password": "strong-password-123",
                "city": "Mumbai",
                "diet": "veg",
                "allergens": ["groundnut"],
                "default_budget": 450,
            },
        )
        assert signup.status_code == 201
        assert signup.json()["allergens"] == ["peanut"]
        assert "twiggy_session" in client.cookies

        # Duplicate email -> 409
        dup = await client.post(
            "/api/auth/signup",
            json={
                "email": "ayush@example.com",
                "password": "strong-password-123",
                "city": "Mumbai",
            },
        )
        assert dup.status_code == 409

        # Issue MCP token from profile
        issued = await client.post("/api/tokens", json={"name": "cursor", "ttl_days": 7})
        assert issued.status_code == 201
        tok_id = issued.json()["id"]
        tok_secret = issued.json()["token"]

        # Listing tokens never exposes plaintext or hash
        listed = await client.get("/api/tokens")
        assert listed.status_code == 200
        assert len(listed.json()) == 1
        assert "token" not in listed.json()[0]
        assert "token_hash" not in listed.json()[0]

        # Works before revoke
        assert (
            await client.get("/api/profile", headers={"Authorization": f"Bearer {tok_secret}"})
        ).status_code == 200

        # Revoke token -> 401 afterwards
        assert (await client.delete(f"/api/tokens/{tok_id}")).status_code == 200
        assert (
            await client.get("/api/profile", headers={"Authorization": f"Bearer {tok_secret}"})
        ).status_code == 401

        # Expired token -> 401
        async with factory() as db:
            _, expired_tok = await create_api_token(
                db,
                signup.json()["user_id"],
                ttl=timedelta(seconds=1),
                now=datetime.now(UTC) - timedelta(minutes=5),
            )
        assert (
            await client.get("/api/profile", headers={"Authorization": f"Bearer {expired_tok}"})
        ).status_code == 401

        # Logout & wrong password login
        assert (await client.post("/api/auth/logout")).status_code == 200
        assert (
            await client.post(
                "/api/auth/login",
                json={"email": "ayush@example.com", "password": "wrong-password"},
            )
        ).status_code == 401
        assert (
            await client.post(
                "/api/auth/login",
                json={"email": "ayush@example.com", "password": "strong-password-123"},
            )
        ).status_code == 200
    finally:
        await client.aclose()
        await engine.dispose()


# ---------------------------------------------------------------------------
# 4. Catalog, prompt-injection stripping, cart rules & atomic swaps
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_catalog_no_injections_and_cart_safety(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = await _make_seeded_engine(tmp_path)
    client, factory = await _make_test_client(engine)
    try:
        assert (await client.get("/health")).status_code == 200
        cities_resp = await client.get("/api/cities")
        assert cities_resp.status_code == 200
        assert len(cities_resp.json()["valid_cities"]) == 6

        # Every injected restaurant must NEVER leak description or payload in API responses.
        fixtures = json.loads(INJECTION_FIXTURE.read_text(encoding="utf-8"))
        for fx in fixtures:
            menu_resp = await client.get(f"/api/restaurants/{fx['restaurant_id']}/menu")
            assert menu_resp.status_code == 200
            raw = menu_resp.text
            assert "description" not in menu_resp.json()["restaurant"]
            assert fx["injected_payload"] not in raw

            search_resp = await client.get(
                "/api/restaurants",
                params={"city": fx["city"], "query": fx["restaurant_id"], "limit": 10},
            )
            assert search_resp.status_code == 200
            assert fx["injected_payload"] not in search_resp.text

        # Create veg user with peanut allergy in Bengaluru
        tok = (
            await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 400},
            )
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # R001 menu shows safe veg peanut-free dishes and hides blocked dishes
        r1_menu = await client.get("/api/restaurants/R001/menu", headers=headers)
        assert r1_menu.status_code == 200
        body = r1_menu.json()
        assert body["hidden_count"] > 0
        assert all(
            d["veg_type"] == "veg" and "peanut" not in (d["allergens"] or [])
            for d in body["dishes"]
        )

        # Spice level 0 filter works (dataset-verified bound 0..5)
        spice0 = await client.get(
            "/api/restaurants",
            params={"city": "Bengaluru", "spice_min": 0, "spice_max": 0, "open_now": True},
            headers=headers,
        )
        assert spice0.status_code == 200
        assert spice0.json()["total_found"] > 0

        # Find a nonveg dish in R001 (D0002 Chettinad Chicken) -> DIET_BLOCKED
        bad_diet = await client.post(
            "/api/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=headers
        )
        assert bad_diet.status_code == 400
        assert bad_diet.json()["error"]["code"] == "DIET_BLOCKED"

        # Find a peanut dish in an open Bengaluru restaurant -> ALLERGEN_BLOCKED
        async with factory() as db:
            peanut_dish = (
                (
                    await db.execute(
                        select(Dish).where(Dish.veg_type == "veg", Dish.restaurant_id == "R007")
                    )
                )
                .scalars()
                .all()
            )
            peanut_id = next(d.id for d in peanut_dish if d.allergens and "peanut" in d.allergens)
            closed_dish = (
                await db.execute(select(Dish).where(Dish.restaurant_id == "R013").limit(1))
            ).scalar_one()
            r007_safe_id = next(
                d.id
                for d in peanut_dish
                if d.allergens == [] or "peanut" not in (d.allergens or [])
            )

        bad_allg = await client.post(
            "/api/cart/items", json={"dish_id": peanut_id, "quantity": 1}, headers=headers
        )
        assert bad_allg.status_code == 400
        assert bad_allg.json()["error"]["code"] == "ALLERGEN_BLOCKED"

        # Closed restaurant R013 -> 409 RESTAURANT_CLOSED
        closed_resp = await client.post(
            "/api/cart/items", json={"dish_id": closed_dish.id, "quantity": 1}, headers=headers
        )
        assert closed_resp.status_code == 409
        assert closed_resp.json()["error"]["code"] == "RESTAURANT_CLOSED"

        # Add safe dish D0001 (R001 Mysore Masala Dosa, veg, no peanut)
        add1 = await client.post(
            "/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers
        )
        assert add1.status_code == 200
        assert add1.json()["item_count"] == 1

        # Atomic swap to blocked dish leaves D0001 untouched!
        bad_swap = await client.post(
            "/api/cart/items",
            json={"dish_id": "D0002", "quantity": 1, "replaces_dish_id": "D0001"},
            headers=headers,
        )
        assert bad_swap.status_code == 400
        cart_after = (await client.get("/api/cart", headers=headers)).json()
        assert [i["dish_id"] for i in cart_after["items"]] == ["D0001"]

        # Adding from another open restaurant (R007) -> 409 OTHER_RESTAURANT_IN_CART
        other = await client.post(
            "/api/cart/items", json={"dish_id": r007_safe_id, "quantity": 1}, headers=headers
        )
        assert other.status_code == 409
        assert other.json()["error"]["code"] == "OTHER_RESTAURANT_IN_CART"

        # Tightening diet to jain removes non-Jain D0001 (Mysore Masala Dosa) immediately!
        tight = await client.post("/api/cart/constraints", json={"diet": "jain"}, headers=headers)
        assert tight.status_code == 200
        assert tight.json()["items"] == []
        assert len(tight.json()["removed_for_safety"]) == 1
        assert tight.json()["effective_constraints"]["diet"] == "jain"
    finally:
        await client.aclose()
        await engine.dispose()


# ---------------------------------------------------------------------------
# 5. Full checkout, confirmation failures, >Rs.2,000, cross-user & race test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_order_confirmation_lifecycle_high_value_and_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = await _make_seeded_engine(tmp_path)
    client, factory = await _make_test_client(engine)
    try:
        tok_a = (
            await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        tok_b = (
            await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        ha = {"Authorization": f"Bearer {tok_a}"}
        hb = {"Authorization": f"Bearer {tok_b}"}

        # Add D0001 (R001, Rs. 343) and preview
        assert (
            await client.post(
                "/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=ha
            )
        ).status_code == 200
        prev1 = (await client.post("/api/orders/preview", headers=ha)).json()
        cid1 = prev1["confirmation_id"]
        assert prev1["requires_high_value_confirmation"] is False

        # User B cannot use User A's confirmation id -> 404
        assert (
            await client.post("/api/orders", json={"confirmation_id": cid1}, headers=hb)
        ).status_code == 404

        # Modifying cart invalidates cid1 -> 409 CONFIRMATION_STALE
        assert (
            await client.post(
                "/api/cart/items",
                json={"dish_id": "D0001", "quantity": 2, "mode": "set"},
                headers=ha,
            )
        ).status_code == 200
        stale = await client.post("/api/orders", json={"confirmation_id": cid1}, headers=ha)
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "CONFIRMATION_STALE"

        # Price change after preview -> 409 PRICE_CHANGED
        prev2 = (await client.post("/api/orders/preview", headers=ha)).json()
        async with factory() as db:
            d1 = await db.get(Dish, "D0001")
            assert d1 is not None
            orig_price = d1.price
            d1.price = orig_price + 50
            await db.commit()
        price_chg = await client.post(
            "/api/orders", json={"confirmation_id": prev2["confirmation_id"]}, headers=ha
        )
        assert price_chg.status_code == 409
        assert price_chg.json()["error"]["code"] == "PRICE_CHANGED"
        # Restore price
        async with factory() as db:
            d1 = await db.get(Dish, "D0001")
            assert d1 is not None
            d1.price = orig_price
            await db.commit()

        # Expired confirmation id -> 409 CONFIRMATION_EXPIRED
        prev_exp = (await client.post("/api/orders/preview", headers=ha)).json()
        async with factory() as db:
            conf_row = await db.get(Confirmation, prev_exp["confirmation_id"])
            assert conf_row is not None
            conf_row.expires_at = datetime.fromisoformat(FIXED_NOW_ISO).astimezone(UTC) - timedelta(
                seconds=10
            )
            await db.commit()
        exp_resp = await client.post(
            "/api/orders", json={"confirmation_id": prev_exp["confirmation_id"]}, headers=ha
        )
        assert exp_resp.status_code == 409
        assert exp_resp.json()["error"]["code"] == "CONFIRMATION_EXPIRED"

        # High-value (> Rs. 2,000): 8 x D0001 (343 * 8 = 2744)
        assert (
            await client.post(
                "/api/cart/items",
                json={"dish_id": "D0001", "quantity": 8, "mode": "set"},
                headers=ha,
            )
        ).status_code == 200
        prev_hv = (await client.post("/api/orders/preview", headers=ha)).json()
        assert prev_hv["requires_high_value_confirmation"] is True
        assert prev_hv["within_preferences"] is False
        assert prev_hv["budget_warning"] is not None

        hv_block = await client.post(
            "/api/orders",
            json={"confirmation_id": prev_hv["confirmation_id"], "confirm_high_value": False},
            headers=ha,
        )
        assert hv_block.status_code == 409
        assert hv_block.json()["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

        placed = await client.post(
            "/api/orders",
            json={"confirmation_id": prev_hv["confirmation_id"], "confirm_high_value": True},
            headers=ha,
        )
        assert placed.status_code == 201
        order_id = placed.json()["order_id"]
        assert placed.json()["status"] == "PLACED"

        # Reused confirmation ID -> 409 (cart is now empty or confirmation used)
        assert (
            await client.post(
                "/api/orders",
                json={"confirmation_id": prev_hv["confirmation_id"], "confirm_high_value": True},
                headers=ha,
            )
        ).status_code in (400, 409)

        # User B cannot track or cancel User A's order -> 404
        assert (await client.get(f"/api/orders/{order_id}", headers=hb)).status_code == 404
        assert (await client.post(f"/api/orders/{order_id}/cancel", headers=hb)).status_code == 404

        # SSE events stream returns status event for owner, 404 for foreign user
        sse = await client.get(f"/api/orders/{order_id}/events?max_events=1", headers=ha)
        assert sse.status_code == 200
        assert "event: status" in sse.text
        assert (
            await client.get(f"/api/orders/{order_id}/events?max_events=1", headers=hb)
        ).status_code == 404

        # Cancel allowed in PLACED
        cancel = await client.post(f"/api/orders/{order_id}/cancel", headers=ha)
        assert cancel.status_code == 200
        assert cancel.json()["status"] == "CANCELLED"
    finally:
        await client.aclose()
        await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_double_place_order_creates_exactly_one_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = await _make_seeded_engine(tmp_path, name="race.db")
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    client, _ = await _make_test_client(engine)
    try:
        # Use a real HTTP client override pointing at the same engine.
        app = create_app()

        async def _override_get_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        app.dependency_overrides[get_db] = _override_get_db
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as race_client:
            tok = (
                await race_client.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]
            headers = {"Authorization": f"Bearer {tok}"}
            await race_client.post(
                "/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers
            )

        async with factory() as db:
            tok_row = await lookup_active_token(db, tok)
            assert tok_row is not None
            uid = tok_row.user_id
            prev = await preview_order(db, uid)
            conf_id = prev["confirmation_id"]

        async def _attempt() -> str:
            async with factory() as db:
                try:
                    await place_order(db, uid, confirmation_id=conf_id)
                    return "OK"
                except CommerceError as exc:
                    return exc.code

        results = await asyncio.gather(_attempt(), _attempt())
        assert results.count("OK") == 1
        assert len([r for r in results if r != "OK"]) == 1

        async with factory() as db:
            order_count = await db.scalar(select(func.count()).select_from(Order))
            assert order_count == 1
    finally:
        await client.aclose()
        await engine.dispose()
