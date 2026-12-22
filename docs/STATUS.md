# Project Status — Twiggy + Genie

**Current phase:** Phase 5 (Deploy preparation — Neon Postgres + Render free tier) — **complete, ready for user to deploy**
**Last updated:** 2026-12-23

## What Is Done
- **Phase 0 (`da0b5af`):** Data inspection, prompt-injection fixtures, spec, decisions, agent rules, MIT license, `.gitignore`.
- **Phase 1 (`a28664d`, CI green `6fa01ae`):** Config, 12 async SQLAlchemy 2 ORM models, Alembic migration `669c413d8f06`, safe dataset fetcher, idempotent seeder (`120` / `3,000`), GitHub Actions CI.
- **Phase 2 (`7d4c2d1`):** Pure `app/safety/` layer + 112 unit tests (zero I/O imports verified by AST check).
- **Phase 3 (`51508bd`, CI green):** Auth, SHA-256 hashed tokens, `POST /api/eval/token`, commerce services, atomic conditional `UPDATE` checkout, simulator, REST API + SSE order events.
- **Phase 4 (`baaad65`, CI green):** Official `mcp==2.4.0` Streamable HTTP server mounted at `/mcp` with `DbTokenVerifier`, `AuthSettings`, `TransportSecuritySettings`, exact 8 typed tools with `outputSchema`, and live MCP client tests.
- **Phase 5 (Deploy preparation — Neon Postgres `psycopg` 3 + Render free tier):**
  - `app/db/session.py`: configures `pool_recycle=300` and `prepare_threshold=None` for `postgresql+psycopg://` (confirmed against installed `psycopg 3.3.10` for Neon PgBouncer pooled connections).
  - `app/db/migrations/env.py`: prefers `DIRECT_DATABASE_URL` over `DATABASE_URL` so migrations run over Neon's direct URL while the app uses the pooled URL.
  - `app/main.py`: logs a warning on startup if `TWIGGY_NOW` is set in production.
  - `Dockerfile` & `.dockerignore`: Python 3.13-slim, non-root `appuser`, runtime `/health` `HEALTHCHECK`, excludes `data/`, `.env`, `tests/`, `docs/`.
  - `scripts/start.sh` (LF enforced by `.gitattributes`): runs `alembic upgrade head`, fetches dataset safely if missing, runs idempotent `scripts.seed`, launches `uvicorn --host 0.0.0.0 --port ${PORT:-8000} --workers 1`.
  - `render.yaml`: Render Blueprint (`plan: free`, `runtime: docker`, `region: singapore`, `healthCheckPath: /health`, no `TWIGGY_NOW`).
  - `docs/DEPLOY.md`: step-by-step Neon + Render checklist, env var table, cold-start note, curl smoke tests, and MCP Inspector check.
  - `tests/test_deploy.py`: 8 tests covering Neon URL normalization (`postgresql+psycopg://`), engine options, atomic `UPDATE confirmations` Postgres dialect compilation, offline Alembic PostgreSQL DDL generation (`TIMESTAMP WITH TIME ZONE`), `Dockerfile`/`start.sh`/`render.yaml` checks (incl. LF line endings and no `TWIGGY_NOW`), and Render `PUBLIC_URL` allowlist auto-inclusion.

## What Is Verified (real commands run)
- `ruff check .` -> `All checks passed!`
- `ruff format --check app scripts tests` -> `46 files already formatted`
- `pytest -v` -> `138 passed in 30.57s` (0 warnings).
- Confirmed `psycopg==3.3.10` `AsyncConnection.connect(..., prepare_threshold: int | None = 5)`.

## Not Yet Verified (requires external tools / user accounts)
- Docker image build/run locally (`docker` CLI is not installed on this machine; Dockerfile/start.sh validated statically and ready for Render build).
- Live Neon Postgres connection, migration, and Render deployment (waiting for user to create Neon + Render services and paste env vars).
- Remote GitHub Actions status for the Phase 5 commit (runs on push).

## Next Step
User deploys to Neon + Render using `docs/DEPLOY.md` and verifies `/health`, `/api/eval/token`, and `/mcp` (401 without token, 200 with token). Then proceed to **Phase 6: Genie agent + basic UI**.
