# Project Status — Twiggy + Genie

**Current phase:** Phase 3 (Commerce API, auth, eval token, simulator) — **complete, awaiting user review & approval**
**Last updated:** 2026-12-23

## What Is Done
- **Phase 0 (`da0b5af`):** Data inspection, injection fixtures, spec, decisions, agent rules, MIT license, `.gitignore`.
- **Phase 1 (`a28664d`, CI green `6fa01ae`):** Config, 12 async SQLAlchemy 2 ORM models, Alembic migration `669c413d8f06`, safe dataset fetcher, idempotent seeder (`120` / `3,000`), GitHub Actions CI.
- **Phase 2 (`7d4c2d1`):** Pure `app/safety/` layer + 112 unit tests (zero I/O imports verified by AST check).
- **Phase 3 (M1, M2, eval-token contract, atomic checkout, simulator):**
  - `app/auth/`: Argon2id password hashing (`passwords.py`), opaque `twg_...` bearer tokens stored as SHA-256 hashes with expiry/revocation (`tokens.py`), HMAC-SHA256 signed HttpOnly session cookies (`sessions.py`), signup/login/profile/city-centroid/eval-user provisioning (`service.py`), bearer/cookie FastAPI deps + eval rate limiter (`deps.py`).
  - `app/commerce/`: coded `CommerceError` (`errors.py`), IST/UTC clock with `TWIGGY_NOW` override (`clock.py`), haversine distance + ETA (`eta.py`), `Asia/Kolkata` opening hours incl. midnight crossing (`hours.py`), time-based lifecycle simulator with `SIM_SPEED` (`simulator.py`), safety-filtered & sanitized catalog/menus (`catalog.py`), single-restaurant versioned cart with atomic `replaces_dish_id` swaps & server-side session constraints (`cart.py`), preview + atomic conditional `UPDATE` checkout (`rowcount == 1`), live tracking, cancellation in `PLACED`/`ACCEPTED` (`orders.py`).
  - `app/api/` & `app/main.py`: Pydantic v2 schemas (`schemas.py`), auth/profile/token/`POST /api/eval/token` router (`auth.py`), health/cities/restaurants/menu/cart/orders/SSE events router (`commerce.py`), FastAPI app with `CommerceError` handler (`main.py`).
  - `tests/test_commerce_api.py`: 6 comprehensive test suites covering clock/ETA/hours/simulator, eval-token contract for all 4 diets + validation + 401, web auth/profile/token revocation/expiry, all 8 prompt-injection fixtures stripped from search & menu + cart safety/closed restaurant/atomic swap/tightening, full order lifecycle/stale/price-change/expired/high-value/cross-user/SSE/cancel, and concurrent double `place_order` race test.

## What Is Verified (real commands run)
- `ruff check .` -> `All checks passed!`
- `ruff format --check app scripts tests` -> `41 files already formatted`
- `pytest -v` -> `129 passed in 38.15s` (0 warnings).
- Bug caught & fixed during testing: SQLAlchemy `UPDATE confirmations` used default `synchronize_session="evaluate"`, which raised `TypeError: can't compare offset-naive and offset-aware datetimes` against SQLite's naive stored datetimes. Fixed with `.execution_options(synchronize_session=False)` in `app/commerce/orders.py` and `app/auth/tokens.py`.

## Not Yet Built / Not Yet Verified
- Phase 4: Official `mcp>=2.4,<3` server mounted at `/mcp` with `DbTokenVerifier` and the exact 8 typed MCP tools (and MCP Inspector check).
- Remote GitHub Actions status for the Phase 3 commit (runs on push).
- Postgres/Neon concurrency behavior (verified in Phase 5 after deploy).

## Next Step
Wait for user approval of Phase 3, then start **Phase 4: MCP server** (verify `mcp==2.4.0` installed package APIs first, wrap `app/commerce/` in the exact 8 typed tools, mount at `/mcp` with `DbTokenVerifier` + `TransportSecuritySettings`, and run real MCP client integration tests).
