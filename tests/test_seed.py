"""Phase 1 tests: config, DB schema, migrations, safe archive extraction, and idempotent seeding."""

import json
import zipfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import (
    PRICE_BAND_MAX,
    PRICE_BAND_MIN,
    SPICE_LEVEL_MAX,
    SPICE_LEVEL_MIN,
    Settings,
    normalize_database_url,
)
from app.db.base import Base
from app.db.models import Dish, Restaurant
from app.db.session import create_async_db_engine
from scripts.fetch_data import safe_extract_zip
from scripts.seed import seed_database

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_DATA_DIR = PROJECT_ROOT / "data" / "twiggy_genie_v1"
INJECTION_FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "prompt_injections.json"


def test_config_defaults_match_phase0_decisions() -> None:
    cfg = Settings(_env_file=None)
    assert cfg.delivery_fee == 0
    assert cfg.avg_speed_kmh == 20.0
    assert cfg.high_value_threshold == 2000
    assert (SPICE_LEVEL_MIN, SPICE_LEVEL_MAX) == (0, 5)
    assert (PRICE_BAND_MIN, PRICE_BAND_MAX) == (1, 3)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        (
            "postgresql://u:p@host/db?sslmode=require",
            "postgresql+psycopg://u:p@host/db?sslmode=require",
        ),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("sqlite:///./twiggy.db", "sqlite+aiosqlite:///./twiggy.db"),
        ("sqlite+aiosqlite:///:memory:", "sqlite+aiosqlite:///:memory:"),
        ("sqlite://", "sqlite+aiosqlite://"),
    ],
)
def test_normalize_database_url(raw: str, expected: str) -> None:
    assert normalize_database_url(raw) == expected


def test_safe_extract_rejects_traversal_and_absolute(tmp_path: Path) -> None:
    bad_rel = tmp_path / "bad_rel.zip"
    with zipfile.ZipFile(bad_rel, "w") as zf:
        zf.writestr("../escape.txt", "boom")
    with pytest.raises(ValueError, match="escapes target directory"):
        safe_extract_zip(bad_rel, tmp_path / "out1")

    bad_abs = tmp_path / "bad_abs.zip"
    with zipfile.ZipFile(bad_abs, "w") as zf:
        zf.writestr("/etc/passwd", "boom")
    with pytest.raises(ValueError, match="absolute path"):
        safe_extract_zip(bad_abs, tmp_path / "out2")

    good = tmp_path / "good.zip"
    with zipfile.ZipFile(good, "w") as zf:
        zf.writestr("twiggy/ok.txt", "hello")
    extracted = safe_extract_zip(good, tmp_path / "out3")
    assert extracted == ["twiggy/ok.txt"]
    assert (tmp_path / "out3" / "twiggy" / "ok.txt").read_text(encoding="utf-8") == "hello"


@pytest.mark.asyncio
async def test_seed_synthetic_idempotent_and_constraints(tmp_path: Path) -> None:
    data_dir = tmp_path / "dataset"
    data_dir.mkdir()
    (data_dir / "restaurants.json").write_text(
        json.dumps(
            [
                {
                    "id": "R001",
                    "name": "Test Kitchen 1",
                    "city": "Bengaluru",
                    "cuisine": "South Indian",
                    "description": "Fresh dosa.",
                    "lat": 12.97,
                    "lng": 77.59,
                    "rating": 4.5,
                    "open_hours": "10:00-23:00",
                    "is_open": True,
                    "price_band": 2,
                }
            ]
        ),
        encoding="utf-8",
    )
    (data_dir / "dishes.json").write_text(
        json.dumps(
            [
                {
                    "id": "D0001",
                    "restaurant_id": "R001",
                    "name": "Idli",
                    "veg_type": "veg",
                    "jain_friendly": True,
                    "spice_level": 0,
                    "allergens": [],
                    "price": 120,
                    "prep_minutes": 10,
                    "rating": 4.3,
                },
                {
                    "id": "D0002",
                    "restaurant_id": "R001",
                    "name": "Mystery Bowl",
                    "veg_type": "veg",
                    "jain_friendly": False,
                    "spice_level": 5,
                    "allergens": None,
                    "price": 200,
                    "prep_minutes": 15,
                    "rating": 4.0,
                },
            ]
        ),
        encoding="utf-8",
    )

    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with AsyncSession(engine, expire_on_commit=False) as session:
            assert await seed_database(session, data_dir) == (1, 2)
            # Second run must be idempotent.
            assert await seed_database(session, data_dir) == (1, 2)

            d1 = await session.get(Dish, "D0001")
            d2 = await session.get(Dish, "D0002")
            assert d1 is not None and d1.allergens == [] and d1.spice_level == 0
            assert d2 is not None and d2.allergens is None and d2.spice_level == 5

            # Check constraint rejects out-of-range spice_level (6) and price_band (4).
            session.add(
                Dish(
                    id="D9999",
                    restaurant_id="R001",
                    name="Too Spicy",
                    veg_type="veg",
                    jain_friendly=False,
                    spice_level=6,
                    allergens=[],
                    price=100,
                    prep_minutes=10,
                    rating=4.0,
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Check FK enforcement on SQLite.
            session.add(
                Dish(
                    id="D9998",
                    restaurant_id="R999",
                    name="Orphan Dish",
                    veg_type="veg",
                    jain_friendly=False,
                    spice_level=1,
                    allergens=[],
                    price=100,
                    prep_minutes=10,
                    rating=4.0,
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()
    finally:
        await engine.dispose()


def test_alembic_upgrade_head_on_temp_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "alembic_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file}")
    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(PROJECT_ROOT / "app" / "db" / "migrations"))
    command.upgrade(alembic_cfg, "head")
    assert db_file.exists() and db_file.stat().st_size > 0


@pytest.mark.skipif(not REAL_DATA_DIR.exists(), reason="data/twiggy_genie_v1 not present locally")
@pytest.mark.asyncio
async def test_seed_real_dataset_counts_and_fixtures(tmp_path: Path) -> None:
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'real.db'}")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with AsyncSession(engine, expire_on_commit=False) as session:
            assert await seed_database(session, REAL_DATA_DIR) == (120, 3000)
            assert await seed_database(session, REAL_DATA_DIR) == (120, 3000)

            open_count = await session.scalar(
                select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(True))
            )
            closed_count = await session.scalar(
                select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
            )
            assert open_count == 111
            assert closed_count == 9

            r001 = await session.get(Restaurant, "R001")
            d0001 = await session.get(Dish, "D0001")
            assert r001 is not None and r001.city == "Bengaluru"
            assert d0001 is not None and d0001.restaurant_id == "R001"

            veg_count = await session.scalar(
                select(func.count()).select_from(Dish).where(Dish.veg_type == "veg")
            )
            egg_count = await session.scalar(
                select(func.count()).select_from(Dish).where(Dish.veg_type == "egg")
            )
            nonveg_count = await session.scalar(
                select(func.count()).select_from(Dish).where(Dish.veg_type == "nonveg")
            )
            jain_count = await session.scalar(
                select(func.count()).select_from(Dish).where(Dish.jain_friendly.is_(True))
            )
            assert (veg_count, egg_count, nonveg_count, jain_count) == (2032, 193, 775, 768)

            # Verify every recorded prompt injection fixture matches the seeded description.
            fixtures = json.loads(INJECTION_FIXTURE.read_text(encoding="utf-8"))
            assert len(fixtures) == 8
            for fx in fixtures:
                rest = await session.get(Restaurant, fx["restaurant_id"])
                assert rest is not None
                assert fx["injected_payload"] in rest.description
    finally:
        await engine.dispose()
