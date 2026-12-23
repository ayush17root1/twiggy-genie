# Project Status — Twiggy + Genie

**Current phase:** All planned phases complete (Phases 0–9 + Phase 10 Final Audit)
**Last updated:** 2026-12-23

## Completed Phases
- **Phase 0 (`da0b5af`):** Data inspection (`docs/DATA_NOTES.md`), 8 prompt-injection fixtures (`tests/fixtures/prompt_injections.json`), `docs/SPEC.md`, `AGENTS.md`, MIT `LICENSE`, `.gitignore`.
- **Phase 1 (`a28664d`, CI green `6fa01ae`):** Config, 12 async SQLAlchemy 2 ORM models, Alembic migration `669c413d8f06`, safe dataset fetcher, idempotent seeder (`120` / `3,000`), GitHub Actions CI.
- **Phase 2 (`7d4c2d1`):** Pure `app/safety/` layer + 112 unit tests (AST-enforced zero I/O imports).
- **Phase 3 (`51508bd`):** Auth (`argon2`, HMAC session cookies, SHA-256 hashed bearer tokens, `POST /api/eval/token`), commerce services, atomic conditional `UPDATE` checkout, simulator, REST API + SSE order events.
- **Phase 4 (`baaad65`):** Official `mcp==2.4.0` Streamable HTTP server at `/mcp`, exact 8 typed tools with `outputSchema`, live client tests.
- **Phase 5 (`3a14cfd`):** `Dockerfile`, `.dockerignore`, `scripts/start.sh` (LF), `render.yaml` (`plan: free`), Neon `psycopg` 3 hardening, `docs/DEPLOY.md`, deploy tests.
- **Phase 6 (`d7a2d28`):** Genie agent (`app/genie/`), code-level confirmation state machine, deterministic overrides, `FakeLLM` + OpenAI-compatible fallback chain, `/api/chat/*` SSE endpoints, `textContent`-only mobile-responsive web UI.
- **Phase 7 (`f445b1c`):** Independent `evals/checker.py` (AST zero `app/` imports), 12 adversarial cases, resumable `scripts/run_evals.py`, saved `FakeLLM` harness smoke test (`52` cases, `0` safety violations, `39/52` task pass).
- **Phase 8 (`a28a73d`):** G1 live SSE trace + Gemini streamed delta `extra_content` assembler, G2 `GET /api/profile/favorites` + "Your usuals" chips with MCP re-validation, G3 live SSE order-status card inside chat.
- **Phase 9 (`cf80032`):** Complete `README.md`, `docs/ARCHITECTURE.md`, expanded `docs/DECISIONS.md` (20 decisions), `evals/hinglish_cases.json`.
- **Phase 10 (`6aadcc8`):** `docs/AUDIT.md` (requirement → file → test matrix), full git history secret/forbidden-file scan, final `ruff` + `pytest` verification.
- **Post-Audit Live Evals:** Completed full 52-case live eval run on `gemini` / `gemini-3.5-flash-lite` (`evals/results/live_gemini_3_5_flash_lite.{jsonl,summary.json}`): **48/52 (92.3%) passed, 0 safety violations**; added HTTP `429`/`502` upstream error handling (`app/api/genie.py`), `4s` retry backoff (`app/genie/providers.py`), `gemini-3.5-flash-lite` default (`app/config.py`) and pricing row (`scripts/run_evals.py`), and updated `README.md`.

- **Live Production Deploy (Vercel + Neon Postgres):** Deployed `https://twiggy-genie-ten-psi.vercel.app` (`dpl_GVmH6UFRo8wzJGQNkCqPpBBGFFe5`). Migrated (`669c413d8f06` → `9b2c4e1a7f30` → `c4d8e2f1a903`) and seeded (`120` restaurants, `3,000` dishes) Neon branch `main` (`neon-cerise-ridge`). Verified live: `GET /` `200`, `GET /health` `200`, `GET /dev/chef` `404`, `GET /api/cities` `200`, `GET /api/restaurants` `200`, `POST /mcp` unauth `401`, `POST /api/eval/token` `200`, MCP `initialize` `200`, `tools/list` `200` (exact 8 tools), `search_restaurants` `200` (`isError=False`, no `description` leak).

## Pending User Actions (External Accounts / Keys)
1. Paste `SESSION_SECRET` (random secret) and `GEMINI_API_KEY` directly in **Vercel → `twiggy-genie` → Settings → Environment Variables** (Production, Sensitive), then redeploy once so live Genie chat and signed cookies use production secrets.
2. Rotate the Neon DB password (and any previously screenshot-exposed `AQ.` Gemini keys) when convenient.
3. Verify live `/mcp` in MCP Inspector / Cursor / Claude Desktop.
4. Record and link a demo GIF/video in `README.md`.
