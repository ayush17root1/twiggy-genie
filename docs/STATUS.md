# Project Status — Twiggy + Genie

**Current phase:** Phase 6 (Genie agent + basic web UI) — **complete, awaiting user review before Phase 7**
**Last updated:** 2026-12-23

## What Is Done
- **Phase 0 (`da0b5af`):** Data inspection, prompt-injection fixtures, spec, decisions, agent rules, MIT license, `.gitignore`.
- **Phase 1 (`a28664d`, CI green `6fa01ae`):** Config, 12 async SQLAlchemy 2 ORM models, Alembic migration `669c413d8f06`, safe dataset fetcher, idempotent seeder (`120` / `3,000`), GitHub Actions CI.
- **Phase 2 (`7d4c2d1`):** Pure `app/safety/` layer + 112 unit tests (zero I/O imports verified by AST check).
- **Phase 3 (`51508bd`, CI green):** Auth, SHA-256 hashed tokens, `POST /api/eval/token`, commerce services, atomic conditional `UPDATE` checkout, simulator, REST API + SSE order events.
- **Phase 4 (`baaad65`, CI green):** Official `mcp==2.4.0` Streamable HTTP server at `/mcp`, exact 8 typed tools with `outputSchema`, live client tests.
- **Phase 5 (`3a14cfd`, CI green):** `Dockerfile`, `.dockerignore`, `scripts/start.sh` (LF), `render.yaml` (`plan: free`), Neon `psycopg` 3 hardening (`prepare_threshold=None`, `pool_recycle=300`, `DIRECT_DATABASE_URL` migrations), `docs/DEPLOY.md`, deploy tests.
- **Phase 6 (M4, M5 — Genie agent + basic web UI):**
  - `app/genie/token_store.py`: in-memory short-lived per-session MCP bearer token cache (never sent to browser/model).
  - `app/genie/providers.py`: `OpenAICompatibleProvider` (Gemini/Groq/OpenRouter/custom, backoff on 429, preserves Gemini 3+ `extra_content`/`thought_signature`), `FallbackLLMChain`, deterministic offline `FakeLLM`.
  - `app/genie/history.py`: `trim_history` (never separates assistant `tool_calls` from `tool` results), compact tool result serialization.
  - `app/genie/memory.py`: `compute_order_favorites` from past orders (re-validated via MCP on use).
  - `app/genie/mcp_client.py`: async Streamable HTTP MCP client over Twiggy's own `/mcp`; hides `place_order` from model tools list.
  - `app/genie/agent.py`: `BROWSING -> AWAITING_CONFIRM -> (AWAITING_HIGH_VALUE) -> PLACED` state machine in code, deterministic `parse_constraints` override over model tool arguments, hard block if model invokes `place_order`, budget/ETA preference breach blocks confirmation, loop cap (`GENIE_MAX_TOOL_CALLS`), untracked allergen warning, SSE event streaming.
  - `app/api/genie.py`: `/api/chat/sessions`, `/messages`, `/stream` (SSE), `/confirm`, `/cancel` (user-scoped, foreign IDs return 404).
  - `app/web/{index.html,styles.css,app.js}`: mobile-responsive plain HTML/CSS/JS UI using strictly `textContent` (zero `innerHTML`/`outerHTML`/`document.write`), login/signup, profile editor, MCP tokens, streaming chat + collapsible tool trace, live cart, preview Confirm/Cancel card, live SSE order tracking.
  - `app/db/session.py`: enabled SQLite `PRAGMA journal_mode=WAL` and `PRAGMA busy_timeout=30000` so loopback MCP calls never deadlock on SQLite.
  - `tests/test_genie.py`: unit + live MCP integration tests (history trimming, Gemini `extra_content`, overrides, `place_order` hidden, fallback chain, static XSS scan, malicious model test, budget breach, `"yes but make it two"`, `"haan kar do"`, `> ₹2,000` double confirm, SSE stream, untracked sesame warning, loop cap, cross-user isolation).

## What Is Verified (real commands run)
- `ruff check .` -> `All checks passed!`
- `ruff format --check app scripts tests` -> `55 files already formatted`
- Full `pytest -v` -> `145 passed in 79.05s (0:01:19)` (0 warnings)
- After wrapping one long string in `app/genie/providers.py`: `ruff check .` (`All checks passed!`), `ruff format --check app scripts tests` (`55 files already formatted`), `pytest -v tests/test_genie.py` (`7 passed in 7.02s`).

## Bugs Caught & Fixed During Testing
- Loopback MCP deadlock on SQLite: `agent.py` held an uncommitted write/read transaction across `await mcp_client.call_tool(...)` calls inside a multi-tool turn. Fixed by enabling SQLite WAL mode + `busy_timeout=30000` in `app/db/session.py` and committing right after `_build_history` and each tool `_append_message` in `app/genie/agent.py`.

## Caveats for Phase 7 (Evals)
- Real LLM evaluations require an API key (`GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`) configured locally in `.env` (or `--provider fake` smoke run); free-tier daily limits may require throttling + JSONL resume.
- Remember to run local evals against a server started with `TWIGGY_NOW=2026-12-22T20:00:00+05:30` (never in production).
- Live provider streaming (`stream=True` with Gemini `extra_content` delta assembly) is not yet enabled; `OpenAICompatibleProvider` uses non-streaming `chat.completions.create` and Genie streams the final reply in SSE chunks.

## Next Step
Proceed to **Phase 7: Evals (M6)** (`evals/checker.py` reading raw dataset WITHOUT importing `app/safety/`, `scripts/run_evals.py` with JSONL save & resume, 40 intents + 10+ adversarial cases).
