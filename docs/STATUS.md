# Project Status — Twiggy + Genie

**Current phase:** Phase 4 (MCP server at `/mcp`) — **complete, awaiting user review & MCP Inspector check**
**Last updated:** 2026-12-23

## What Is Done
- **Phase 0 (`da0b5af`):** Data inspection, prompt-injection fixtures, spec, decisions, agent rules, MIT license, `.gitignore`.
- **Phase 1 (`a28664d`, CI green `6fa01ae`):** Config, 12 async SQLAlchemy 2 ORM models, Alembic migration `669c413d8f06`, safe dataset fetcher, idempotent seeder (`120` / `3,000`), GitHub Actions CI.
- **Phase 2 (`7d4c2d1`):** Pure `app/safety/` layer + 112 unit tests (zero I/O imports verified by AST check).
- **Phase 3 (`51508bd`, CI green):** Auth (`argon2`, HMAC session cookies, SHA-256 hashed bearer tokens, `POST /api/eval/token`), commerce services (IST hours, ETA, simulator, catalog, versioned cart, atomic conditional `UPDATE` checkout), REST routers + SSE order events.
- **Phase 4 (M3 — official `mcp==2.4.0` Streamable HTTP server mounted at `/mcp`):**
  - Inspected installed `mcp==2.4.0` signatures directly before coding (confirmed `streamable_http_client` accepts `httpx2.AsyncClient` and yields a 2-tuple `(read, write)`).
  - `app/mcp_server/schemas.py`: typed Pydantic v2 output models for all 8 tools (generating full MCP `outputSchema`).
  - `app/mcp_server/server.py`: `DbTokenVerifier` (SHA-256 hash lookup, naive-to-UTC normalization, `expires_at` & `resource` audience validation), `AuthSettings(validate_token_resource=True)`, `TransportSecuritySettings(allowed_hosts, allowed_origins)` auto-including `PUBLIC_URL`, and the exact 8 tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) with `ToolAnnotations`, explicit approval instructions on `preview_order`/`place_order`, and coded `ToolError`s.
  - `app/main.py`: registers all REST routes first, mounts Streamable HTTP MCP app at `/`, runs `mcp_server.session_manager.run()` inside FastAPI `lifespan`, accepts optional `settings`/`session_factory` for isolated tests.
  - `tests/test_mcp_server.py`: live `uvicorn` + real `mcp` 2.4.0 `streamable_http_client` test covering 401 (missing/invalid/revoked/expired), 421 (bad Host), 403 (bad Origin), exact 8 tools with input/output schemas, all 8 prompt-injection fixtures stripped, `DIET_BLOCKED`/`ALLERGEN_BLOCKED`/`RESTAURANT_CLOSED`, atomic swap preservation, fake/stale/expired/high-value confirmations, concurrent double `place_order`, and cross-user `NOT_FOUND`.

## What Is Verified (real commands run)
- `ruff check .` -> `All checks passed!`
- `ruff format --check app scripts tests` -> `45 files already formatted`
- `pytest -v` -> `130 passed in 71.27s (0:01:11)` (0 warnings).
- API fix caught during testing: `mcp==2.4.0` `streamable_http_client` yields `(read, write)` (2 values, not 3).

## Not Yet Run / Not Yet Verified
- Interactive check in MCP Inspector (`npx @modelcontextprotocol/inspector`) / Cursor / Claude Desktop (do after Phase 5 deploy or locally).
- Remote GitHub Actions status for the Phase 4 commit (runs on push).
- Phase 5: Early deployment (Neon Postgres + Render web service) and live `/mcp` verification.

## Next Step
Wait for user review of Phase 4 and GitHub Actions check, then proceed to **Phase 5: Deploy early** (give user the Neon/Render/env checklist first).
