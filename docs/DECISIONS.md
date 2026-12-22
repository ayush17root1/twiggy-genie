# Decisions Log

Plain-language explanations of the key engineering decisions in Twiggy + Genie.

## Phase 0 — Dataset & Defaults

1. **Explicit `[]` allergens vs `null`/missing:**
   In `twiggy_genie_v1`, 875 of 3,000 dishes (29.2%) store `allergens: []` (including `Idli Sambar`, `Mysore Masala Dosa`, `Jeera Rice`, and `Mutton Biryani`), while 0 rows are `null` or missing the key. Treating `[]` as "no allergens declared" avoids blocking legitimate meals; treating `null`/missing/non-list as unsafe keeps our guardrail fail-closed. We always include a caveat that dataset-based filtering is not a medical guarantee.

2. **Schema bounds match actual data (`spice_level: 0..5`, `price_band: 1..3`):**
   The dataset README mentions `spice_level` 1–5 and `price_band` 1–4, but actual values are `0..5` (430 dishes have `0`) and `1..3` (no `4`). Following the actual data prevents validation errors and ensures non-spicy dishes are searchable.

3. **Delivery fee defaults to `₹0` (configurable via `DELIVERY_FEE`):**
   The dataset has no delivery fee or tax field. Intent #1 asks for a spicy veg dish under `₹300` (matches at `₹272`–`₹286`), and Intent #13 asks for a dessert under `₹150` (matches at `₹100`–`₹148`). Setting `DELIVERY_FEE = 0` matches raw dataset prices cleanly while keeping fees an explicit, configurable integer in `app/config.py`.

4. **Local eval clock (`TWIGGY_NOW=2026-12-22T20:00:00+05:30`):**
   108 restaurants run `10:00-23:00` IST and 12 run `18:00-02:00` IST. Using 20:00 IST for local tests/evals puts all 111 `is_open: true` restaurants inside opening hours while leaving the 9 `is_open: false` restaurants closed. Midnight-crossing behaviour is tested separately at `01:00` and `04:00` IST. `TWIGGY_NOW` is never set in production.

5. **Async SQLAlchemy + `psycopg` 3 / `aiosqlite`:**
   Because Genie acts as an MCP client calling our own `/mcp` endpoint inside the same FastAPI process, synchronous database calls could stall the event loop. Using async SQLAlchemy end to end avoids deadlocks locally (SQLite via `aiosqlite`) and in production (Neon Postgres via `psycopg` 3 async).

6. **Raw dataset excluded from git:**
   The dataset README does not grant redistribution permission, so `data/` is gitignored and downloaded safely via `scripts/fetch_data.py` with path-traversal protection.
