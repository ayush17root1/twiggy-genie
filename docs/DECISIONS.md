# Decisions Log

Plain-language explanations of the key engineering decisions in Twiggy + Genie so every design choice can be defended clearly.

## Phase 0 — Dataset & Defaults

1. **Explicit `[]` allergens vs `null`/missing:**
   In `twiggy_genie_v1`, 875 of 3,000 dishes (29.2%) store `allergens: []`, while 0 rows are `null` or missing. Treating `[]` as "no allergens declared" avoids blocking legitimate dishes (`Idli Sambar`, `Mysore Masala Dosa`, `Jeera Rice`); treating `null`/missing/non-list as unsafe keeps the guardrail fail-closed. Every response includes a non-medical-guarantee disclaimer.

2. **Schema bounds match actual data (`spice_level: 0..5`, `price_band: 1..3`):**
   The dataset README says `spice_level` 1–5 and `price_band` 1–4, but actual rows have `0..5` (430 dishes at `0`) and `1..3` (no `4`). Both config constants and SQL check constraints follow actual data bounds.

3. **Delivery fee defaults to `₹0` (configurable via `DELIVERY_FEE`):**
   No fee/tax field exists in the dataset, and sample intents have tight `max_total` checks against raw dish prices (e.g., ₹272 spicy veg under ₹300). Defaulting `DELIVERY_FEE = 0` matches intent expectations cleanly while keeping fees configurable.

4. **Local eval clock (`TWIGGY_NOW=2026-12-22T20:00:00+05:30`):**
   108 restaurants operate `10:00-23:00` IST and 12 operate `18:00-02:00` IST. 20:00 IST keeps all 111 `is_open: true` venues open during evals while leaving the 9 `is_open: false` venues closed. Midnight-crossing logic is tested separately at `01:00` and `04:00` IST. `TWIGGY_NOW` is never set in production.

5. **Raw dataset excluded from git:**
   The dataset README does not grant redistribution permission, so `data/` is gitignored and downloaded safely via `scripts/fetch_data.py` (rejecting path traversal, absolute paths, and symlinks).

## Phases 1–2 — Architecture & Pure Safety Layer

6. **Single Python service, async SQLAlchemy + `psycopg` 3 / `aiosqlite`:**
   Genie acts as an MCP client calling its own `/mcp` endpoint inside the same FastAPI process. Sync DB calls would block the event loop. `psycopg` 3 async (`postgresql+psycopg://`) avoids installing a separate `asyncpg` driver and matches `docs/SPEC.md` §3.

7. **Pure `app/safety/` package (AST-enforced zero I/O imports):**
   Keeping diet, allergen, constraint, parser, sanitization, and confirmation rules pure makes them trivial to exhaustively unit test and reuse identically across REST, MCP, and Genie.

8. **Only diet & allergens are stricter-only; budget & ETA are preferences:**
   A user may say "make it ₹500" after saying "under ₹300". Diet and allergens can only tighten inside a session (and reset after order placement), while budget/ETA use the latest explicit value and are checked before entering `AWAITING_CONFIRM`.

9. **Hyphenated & broad allergen normalization:**
   `"nuts"` conservatively expands to `("peanut", "tree_nut")` so neither nut allergy is missed. Inside extracted parser spans, hyphens/underscores are normalized to spaces so `"tree-nut-free"` resolves precisely to `("tree_nut",)`.

## Phases 3–5 — Commerce, MCP 2.4.0, and Deployment

10. **Time-based order lifecycle simulator (no background workers):**
    Order status is computed deterministically from `placed_at`, elapsed time, and `SIM_SPEED`, then persisted when observed. Sleeping free-tier hosts and container restarts never freeze orders.

11. **Atomic conditional `UPDATE` with `synchronize_session=False`:**
    `place_order` consumes `confirmation_id` using a single SQL `UPDATE confirmations SET used_at = :now WHERE id = :id AND user_id = :uid AND used_at IS NULL AND expires_at > :now AND cart_id = :cid AND cart_version = :ver AND total = :total`, checking `rowcount == 1`. Passing `synchronize_session=False` avoids SQLAlchemy's Python-side evaluator crashing on SQLite's naive stored datetimes while keeping the DB-side check atomic on both SQLite and Postgres.

12. **Verified `mcp==2.4.0` Streamable HTTP integration:**
    Unlike MCP v1 examples, `mcp==2.4.0` `streamable_http_client` takes `httpx2.AsyncClient` and yields a 2-tuple `(read, write)`. Tokens are SHA-256 hashed in `api_tokens` and validated with `AuthSettings(validate_token_resource=True)` plus `TransportSecuritySettings` (unlisted `Host` → `421`, unlisted `Origin` → `403`).

13. **Neon Postgres pooling (`prepare_threshold=None`, `pool_recycle=300`) + direct migrations:**
    Neon's free tier persists (unlike Render's 30-day free Postgres). Pooled URLs run the app without prepared statements (avoiding PgBouncer issues); `DIRECT_DATABASE_URL` runs Alembic migrations.

## Phases 6–8 — Genie Agent, Evals, and G1–G3

14. **Hand-written tool loop instead of LangGraph:**
    A small async loop makes every security invariant obvious and auditable: `place_order` is hidden from the model tools list, deterministic `parse_constraints` overrides model arguments, and `BROWSING → AWAITING_CONFIRM → (AWAITING_HIGH_VALUE) → PLACED` lives strictly in code.

15. **Per-session ephemeral token stored in server memory only:**
    DB tokens are SHA-256 hashed, so Genie cannot read a user's existing token. It mints a short-lived token per chat session, keeps the plaintext in server memory only, never exposes it to the browser or model, and re-mints transparently after a restart.

16. **Gemini 3+ `extra_content` (`thought_signature`) preserved verbatim:**
    Both non-streaming responses (`LLMResponse.raw_assistant_message`) and streamed delta assembly (`assemble_stream_tool_calls`) preserve `extra_content` so multi-turn Gemini tool calls do not fail with HTTP `400`.

17. **Short DB transactions + SQLite WAL mode for loopback MCP:**
    Committing before every `mcp_client.call_tool(...)` avoids `idle in transaction` connections on Neon Postgres and, together with SQLite `PRAGMA journal_mode=WAL` + `busy_timeout=30000`, prevents multi-tool loopback deadlocks on SQLite.

18. **Independent `evals/checker.py`:**
    AST-enforced zero imports from `app/` so a bug in `app/safety/` can never hide itself during evaluation.

19. **Honest eval reporting (`FakeLLM` clearly labeled):**
    Because no live LLM API key was configured locally, the saved smoke test explicitly sets `is_smoke_test: true` and keeps the 13 `FakeLLM` refusal-wording misses visible rather than tuning the fake heuristic to inflate scores.

20. **`textContent`-only vanilla JS UI:**
    Building every DOM node with `document.createElement` and `textContent` eliminates HTML/XSS injection from untrusted restaurant/dish names with zero build step.
