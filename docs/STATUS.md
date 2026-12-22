# Project Status — Twiggy + Genie

**Current phase:** Phase 2 (Safety layer) — **complete, awaiting user review & approval**
**Last updated:** 2026-12-23

## What Is Done
- **Phase 0 (committed `da0b5af`):** Data inspection (`docs/DATA_NOTES.md`), prompt injection fixtures (`tests/fixtures/prompt_injections.json`), `docs/SPEC.md`, `docs/DECISIONS.md`, `AGENTS.md`, `LICENSE` (MIT), `.gitignore`.
- **Phase 1 (committed `a28664d`, CI green on `6fa01ae`):** Config, 12 async SQLAlchemy 2 ORM models, initial Alembic migration `669c413d8f06`, safe dataset fetcher, idempotent seeder (`120` restaurants / `3,000` dishes), `.env.example`, GitHub Actions CI.
- **Phase 2 (pure Python, zero DB/network/LLM imports verified by AST test):**
  - `app/safety/diet.py`: `jain`, `veg`, `eggetarian`, `nonveg` eligibility checks, `DIET_RANK` / `stricter_diet`, fail-closed handling for missing/invalid/contradictory labels or names.
  - `app/safety/allergens.py`: English + Indian/Hinglish synonym normalization (incl. conservative `"nuts"` -> `("peanut", "tree_nut")`), fail-closed blocking on `None`/non-list/malformed allergen data, explicit `[]` allowed, untracked allergen warning, non-medical-guarantee disclaimer.
  - `app/safety/constraints.py`: `compute_effective_constraints` (diet & allergens stricter-only; budget & max ETA preferences take latest explicit value per `docs/SPEC.md`), `evaluate_dish_safety`, `check_order_preferences`.
  - `app/safety/parser.py`: deterministic English + Hinglish constraint parser (`under ₹300`, `300 ke andar`, `bina peanut`, `moongphali nahi`, `shakahari`, `in 30 minutes`, `make it two`, `tree-nut-free`, `allergic to sesame`, spice intent) with negation safety (`non-veg` / `I'm not vegetarian` never set `veg`).
  - `app/safety/sanitize.py`: control/zero-width/bidi & markup stripping, length capping, explicit allowlists (`sanitize_restaurant_for_model` always omits `description`, `sanitize_dish_for_model` preserves `None` allergens).
  - `app/safety/confirmation.py`: opaque random IDs, 5-min UTC TTL, strict `> ₹2,000` high-value flag, ownership/used/expired/stale/price/high-value validation, strict whole-message `is_explicit_affirmative` (rejects `"yes but make it two"`).
  - `tests/test_safety.py`: 112 new unit tests including AST purity check, all 8 prompt injection fixtures, and a full 3,000-dish real-dataset invariant sweep.

## What Is Verified (real commands run)
- `git pull origin main` -> fast-forwarded to `6fa01ae` (CI green).
- `ruff check .` -> `All checks passed!`
- `ruff format --check app scripts tests` -> `20 files already formatted`
- `pytest -v` -> `123 passed in 11.08s` (0 warnings).
- Not yet run: atomic SQL `UPDATE` consumption (implemented and tested in Phase 3 with real DB), remote CI for the Phase 2 commit (runs after push).

## Decisions / Notes
- Per `docs/SPEC.md` section 7 (correction `d`) and `AGENTS.md`: diet and allergens are strictly monotonic (never loosen); budget and max ETA are user preferences where the latest explicit value wins (checked before confirmation).
- Fixed a parser edge case caught during testing: hyphenated `"tree-nut-free"` now normalizes hyphens to spaces before matching so it resolves cleanly to `("tree_nut",)` instead of broad `("peanut", "tree_nut")`.

## Open Problems
- None blocking Phase 3.

## Next Step
Wait for user approval of Phase 2, then start **Phase 3: Commerce API, auth, eval token, simulator** (`app/auth/`, `app/commerce/`, `app/api/`).
