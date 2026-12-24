"""Idempotent async seeder for reference nutrition items (Genie Se Jaankari)."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import NutritionItem
from app.db.session import create_async_db_engine

DEFAULT_NUTRITION_FILE = (
    Path(__file__).resolve().parent.parent / "app" / "db" / "nutrition_data.json"
)


async def seed_nutrition(
    session: AsyncSession,
    data_path: Path = DEFAULT_NUTRITION_FILE,
) -> int:
    """Upsert all reference nutrition rows idempotently. Returns total DB row count."""
    rows = json.loads(data_path.read_text(encoding="utf-8"))
    for row in rows:
        await session.merge(
            NutritionItem(
                slug=row["slug"],
                display_name=row["display_name"],
                serving_unit=row.get("serving_unit", "serving"),
                serving_grams=row.get("serving_grams"),
                calories_kcal=row.get("calories_kcal"),
                protein_g=row.get("protein_g"),
                carbs_g=row.get("carbs_g"),
                sugar_g=row.get("sugar_g"),
                fat_g=row.get("fat_g"),
                source=row.get("source", "unavailable"),
                is_menu_base=bool(row.get("is_menu_base", False)),
                aliases=list(row.get("aliases") or []),
            )
        )
    await session.commit()
    count = await session.scalar(select(func.count()).select_from(NutritionItem))
    return int(count or 0)


async def _run(database_url: str, data_path: Path) -> None:
    engine = create_async_db_engine(database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            total = await seed_nutrition(session, data_path)
        print(f"Nutrition seeded cleanly: {total} items")
    finally:
        await engine.dispose()


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Seed Genie Se Jaankari nutrition table.")
    parser.add_argument("--database-url", default=settings.async_database_url)
    parser.add_argument("--data-file", type=Path, default=DEFAULT_NUTRITION_FILE)
    args = parser.parse_args()
    if sys.platform == "win32":
        import selectors

        asyncio.run(
            _run(args.database_url, args.data_file),
            loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
        )
    else:
        asyncio.run(_run(args.database_url, args.data_file))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
