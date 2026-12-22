# Project Status — Twiggy + Genie

**Current phase:** Phase 1 (Repo, config, models, migrations, seed) — **complete, awaiting user review & approval**
**Last updated:** 2026-12-22

## What Is Done
- **Phase 0 (committed `da0b5af`):** Data inspection (`docs/DATA_NOTES.md`), prompt injection fixtures (`tests/fixtures/prompt_injections.json`), `docs/SPEC.md`, `docs/DECISIONS.md`, `AGENTS.md`, `LICENSE` (MIT), `.gitignore`.
- **Phase 1:**
  - `.venv` created with Python `3.13.7`; exact versions pinned in `pyproject.toml` (`fastapi==0.168.4`, `uvicorn==0.58.0`, `sqlalchemy==2.1.10`, `aiosqlite==0.22.1`, `psycopg==3.3.10`, `alembic==1.20.1`, `pydantic==2.14.4`, `pydantic-settings==2.16.4`, `argon2-cffi==25.1.0`, `mcp==2.4.0`, `openai==3.74.1`, `httpx==0.29.0`, `pytest==9.2.0`, `pytest-asyncio==1.5.0`, `ruff==0.17.8`).
  - `app/config.py`: `pydantic-settings` config, async URL normalization (`postgres://`/`postgresql://` -> `postgresql+psycopg://`, `sqlite:///` -> `sqlite+aiosqlite:///`), Phase 0 bounds (`SPICE_LEVEL` `0..5`, `PRICE_BAND` `1..3`, `DELIVERY_FEE=0`, `AVG_SPEED_KMH=20.0`, `HIGH_VALUE_THRESHOLD=2000`).
  - `app/db/`: declarative base with naming convention (`base.py`), 12 async SQLAlchemy 2 ORM models with integer money & check constraints (`models.py`), async engine/session factory with SQLite `PRAGMA foreign_keys=ON` (`session.py`).
  - `alembic.ini` & `app/db/migrations/`: async Alembic environment + initial migration `669c413d8f06_initial_schema.py`.
  - `scripts/fetch_data.py`: safe download & zip extraction rejecting path-traversal, absolute paths, and symlinks.
  - `scripts/seed.py`: idempotent async seeder preserving exact IDs (`R001`–`R120`, `D0001`–`D3000`).
  - `.env.example` (names only), `.github/workflows/ci.yml` (`ruff check`, `ruff format --check`, `pytest` with no API keys), placeholder `README.md`.
  - `tests/test_seed.py`: 11 tests covering config, URL normalization, safe zip extraction, synthetic & real DB seeding idempotency, SQLite FK/check constraints, Alembic migration upgrade, and prompt injection fixture match.

## What Is Verified (real commands run)
- `alembic upgrade head` -> `Running upgrade -> 669c413d8f06, initial schema`
- `python -m scripts.seed` (run twice) -> `Seeded cleanly: 120 restaurants, 3000 dishes` both times.
- `ruff check .` -> `All checks passed!`
- `ruff format --check .` -> `18 files already formatted`
- `pytest -v` -> `11 passed in 11.42s` (0 warnings).
- Not yet run: GitHub Actions CI remotely (no remote connected yet), Postgres/Neon migration (Phase 5).

## Decisions Applied
- `allergens == []` allowed (875 valid dishes); `allergens is None`/missing fails closed (nullable DB column).
- `spice_level` `0..5` and `price_band` `1..3` enforced via SQL check constraints and config constants.
- `DELIVERY_FEE = 0` (configurable int in `app/config.py`).
- `TWIGGY_NOW=2026-12-22T20:00:00+05:30` for local tests/evals only (never set in production).
- `LICENSE`: MIT.

## Open Problems / Pending User Action
- Connect the new empty public GitHub repo remote and push `main` so GitHub Actions CI runs remotely.

## Next Step
Wait for user approval of Phase 1, then start **Phase 2: Safety layer** (`app/safety/` pure functions + exhaustive unit tests for diet, allergens, synonym normalization, untrackable allergens, sanitization, constraint parser with Hindi/Hinglish & negations, confirmation rules, >Rs.2,000 threshold).
