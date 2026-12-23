"""Idempotent async database seeder for restaurants and dishes."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Dish, Restaurant
from app.db.session import create_async_db_engine


async def seed_database(
    session: AsyncSession,
    data_dir: Path,
) -> tuple[int, int]:
    """Upsert all restaurants and dishes preserving exact dataset IDs.

    Returns (restaurant_count, dish_count) present in the database after seeding.
    """
    restaurants_path = data_dir / "restaurants.json"
    dishes_path = data_dir / "dishes.json"
    if not restaurants_path.exists() or not dishes_path.exists():
        raise FileNotFoundError(
            f"Dataset files not found in {data_dir}. Run scripts/fetch_data.py first."
        )

    restaurants_data = json.loads(restaurants_path.read_text(encoding="utf-8"))
    dishes_data = json.loads(dishes_path.read_text(encoding="utf-8"))

    for row in restaurants_data:
        await session.merge(
            Restaurant(
                id=row["id"],
                name=row["name"],
                city=row["city"],
                cuisine=row["cuisine"],
                description=row.get("description", ""),
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                rating=float(row["rating"]),
                open_hours=row["open_hours"],
                is_open=bool(row["is_open"]),
                price_band=int(row["price_band"]),
            )
        )
    await session.flush()

    for row in dishes_data:
        raw_allergens = row.get("allergens") if "allergens" in row else None
        if raw_allergens is not None and not isinstance(raw_allergens, list):
            raise ValueError(f"Dish {row['id']} has invalid allergens type: {type(raw_allergens)}")
        await session.merge(
            Dish(
                id=row["id"],
                restaurant_id=row["restaurant_id"],
                name=row["name"],
                veg_type=row["veg_type"],
                jain_friendly=bool(row["jain_friendly"]),
                spice_level=int(row["spice_level"]),
                allergens=list(raw_allergens) if raw_allergens is not None else None,
                price=int(row["price"]),
                prep_minutes=int(row["prep_minutes"]),
                rating=float(row["rating"]),
            )
        )

    await session.commit()

    r_count = await session.scalar(select(func.count()).select_from(Restaurant))
    d_count = await session.scalar(select(func.count()).select_from(Dish))
    return int(r_count or 0), int(d_count or 0)


async def _run(database_url: str, data_dir: Path) -> None:
    engine = create_async_db_engine(database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            r_count, d_count = await seed_database(session, data_dir)
        print(f"Seeded cleanly: {r_count} restaurants, {d_count} dishes")
    finally:
        await engine.dispose()


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Seed Twiggy restaurants and dishes.")
    parser.add_argument("--database-url", default=settings.async_database_url)
    parser.add_argument("--data-dir", type=Path, default=settings.data_dir)
    args = parser.parse_args()
    if sys.platform == "win32":
        import selectors

        asyncio.run(
            _run(args.database_url, args.data_dir),
            loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
        )
    else:
        asyncio.run(_run(args.database_url, args.data_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
