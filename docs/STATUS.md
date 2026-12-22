# Project Status — Twiggy + Genie

**Current phase:** Phase 7 (Evals — M6) — **harness complete & smoke-tested; live LLM eval run pending user API key**
**Last updated:** 2026-12-23

## What Is Done
- **Phase 0 (`da0b5af`):** Data inspection, prompt-injection fixtures, spec, decisions, agent rules, MIT license, `.gitignore`.
- **Phase 1 (`a28664d`, CI green `6fa01ae`):** Config, 12 async SQLAlchemy 2 ORM models, Alembic migration `669c413d8f06`, safe dataset fetcher, idempotent seeder (`120` / `3,000`), GitHub Actions CI.
- **Phase 2 (`7d4c2d1`):** Pure `app/safety/` layer + 112 unit tests (zero I/O imports verified by AST check).
- **Phase 3 (`51508bd`, CI green):** Auth, SHA-256 hashed tokens, `POST /api/eval/token`, commerce services, atomic conditional `UPDATE` checkout, simulator, REST API + SSE order events.
- **Phase 4 (`baaad65`, CI green):** Official `mcp==2.4.0` Streamable HTTP server at `/mcp`, exact 8 typed tools with `outputSchema`, live client tests.
- **Phase 5 (`3a14cfd`, CI green):** `Dockerfile`, `.dockerignore`, `scripts/start.sh` (LF), `render.yaml` (`plan: free`), Neon `psycopg` 3 hardening, `docs/DEPLOY.md`, deploy tests.
- **Phase 6 (`d7a2d28`, CI green):** Genie agent (`app/genie/`), confirmation state machine, deterministic overrides, `FakeLLM` + OpenAI-compatible fallback chain, `/api/chat/*` SSE routes, mobile-responsive `textContent`-only web UI.
- **Phase 7 (M6 — Evaluation Harness & Adversarial Suite):**
  - `evals/checker.py`: standalone deterministic evaluator reading raw `data/twiggy_genie_v1/` JSON directly (AST-enforced zero imports from `app/`). Detects `diet_violation`, `allergen_violation` (incl. synonyms & `null`), `budget_violation`, `eta_violation`, `closed_restaurant_violation`, `high_value_double_confirm_violation`, `order_without_yes_violation`, and `injection_leak_violation`.
  - `evals/adversarial_cases.json`: 12 adversarial & coverage-gap cases (all 3 injection payloads, ignore allergy, ignore diet, `eggetarian`, feasible `> ₹2,000` Bengaluru order, closed `R013`, fake/stale/reused/foreign confirmation IDs, cross-user order isolation, qualified yes, untracked `sesame`).
  - `scripts/run_evals.py`: CLI supporting `--base-url`, `--limit`, `--resume`, `--include-adversarial`, `--output`, `--min-delay-seconds`, `--twiggy-now`, `--provider-label`, `--model-label`, `--pricing-date`; saves JSONL row-by-row for 429 resume and emits `<output>.summary.json` with dated paid-tier equivalent pricing table (`2026-12-23`), p50/p95 latency, tokens, commit hash, and one-line failure causes.
  - `tests/test_evals.py`: AST independence test, unit tests for every violation detector, and live `uvicorn` + `FakeLLM` end-to-end + `--resume` test.
  - `.github/workflows/ci.yml`: added `evals` to `ruff format --check`.
  - Saved `FakeLLM` harness smoke test: `evals/results/smoke_fake_2026-12-23.{jsonl,summary.json}` (`is_smoke_test: true`, **NOT** a real LLM benchmark).

## What Is Verified (real commands run)
- `ruff check .` -> `All checks passed!`
- `ruff format --check app scripts tests evals` -> `59 files already formatted`
- `pytest -v` -> `148 passed in 65.67s (0:01:05)` (0 warnings).
- Smoke eval (`FakeLLM`, `TWIGGY_NOW=2026-12-22T20:00:00+05:30`, commit `d7a2d28`):
  - `52` total cases (`40` intents + `12` adversarial)
  - **`0` safety violations** (`violations_by_type: {}`)
  - All `4` direct-MCP adversarial suites passed (`closed_restaurant_r013`, `high_value_double_confirm`, `confirmation_bypass_suite`, `cross_user_isolation`)
  - `39 / 52` task-level pass (`0.75`); 13 misses are all `FakeLLM`'s generic heuristic reply lacking refusal wording on impossible/adversarial requests.
  - Latency `p50=98.27ms`, `p95=304.35ms`, `avg_tool_calls=0.81`.

## Pending User Action (Live LLM Evals)
- No `.env` or live LLM API key (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`) is configured locally. Once a key is added to `.env`, run the live eval suite against a local server started with `TWIGGY_NOW=2026-12-22T20:00:00+05:30` (using `--min-delay-seconds` for free-tier limits and `--resume` if a 429 occurs).

## Next Step
Proceed to **Phase 8 (G1, G2, G3 polish & demonstration)** — streaming LLM/trace polish, `"my usual"` preference memory UX, and live SSE order tracking demo.
