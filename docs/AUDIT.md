# Final Requirement & Verification Matrix (Audit)

Every brief requirement from [docs/SPEC.md §1](SPEC.md) mapped to its implementation file(s) and verifying test(s).

## Required Contract

| Requirement | Implementation | Verification | Status |
| --- | --- | --- | --- |
| `POST /api/eval/token` exact contract (4 diets, fresh user, city centroid, `{"token": "..."}`) | `app/api/auth.py`, `app/auth/service.py` | `tests/test_commerce_api.py::test_eval_token_contract_and_rate_limit` | ✅ Verified locally |
| Exact 8 MCP tool names & typed input/output schemas | `app/mcp_server/server.py`, `app/mcp_server/schemas.py` | `tests/test_mcp_server.py::test_mcp_auth_transport_security_schemas_and_full_flow` | ✅ Verified locally |
| `/mcp` Streamable HTTP with per-user bearer auth (`401` on invalid/missing/revoked/expired) | `app/mcp_server/server.py`, `app/main.py` | `tests/test_mcp_server.py::test_mcp_auth_transport_security_schemas_and_full_flow` | ✅ Verified locally |
| Public GitHub repo (`ayush17root1/twiggy-genie`) with clean progress commits | git history (`da0b5af`..HEAD) | Full git history scan (no secrets, no `data/`, no `.env`) | ✅ Verified |

## Mandatory (M1–M6)

| ID | Requirement | Implementation | Verification | Status |
| --- | --- | --- | --- | --- |
| M1 | Auth (signup/login/logout), profile (address, diet, allergens, budget), per-user cart/order ownership | `app/auth/*`, `app/api/auth.py`, `app/db/models.py` | `tests/test_commerce_api.py::test_web_auth_profile_and_token_revocation`, `test_order_confirmation_lifecycle_high_value_and_isolation` | ✅ Verified |
| M2 | Search filters, ETA formula, IST opening hours (midnight crossing), menus, single-restaurant cart, lifecycle simulator, closed restaurants blocked | `app/commerce/{clock,eta,hours,simulator,catalog,cart,orders}.py` | `tests/test_commerce_api.py` (all 6 suites), `tests/test_seed.py` | ✅ Verified |
| M3 | Remote MCP server (`mcp==2.4.0`), `ToolAnnotations`, coded `ToolError`s, `place_order` requires valid unexpired single-use confirmation ID | `app/mcp_server/{server,schemas}.py`, `app/commerce/orders.py` | `tests/test_mcp_server.py`, `tests/test_commerce_api.py::test_concurrent_double_place_order_creates_exactly_one_order` | ✅ Verified locally (MCP Inspector check pending after deploy) |
| M4 | Genie agent over `/mcp`, multi-turn, one clarifying question when ambiguous, preview card + explicit `"yes"` gate (`place_order` hidden from model) | `app/genie/{agent,mcp_client,providers,history,token_store}.py`, `app/api/genie.py` | `tests/test_genie.py` (7 suites) | ✅ Verified with `FakeLLM` |
| M5 | Code-level guardrails: allergens, diet, `> ₹2,000` double confirm, prompt-injection stripping, deterministic parser overrides, `textContent`-only UI | `app/safety/*`, `app/commerce/catalog.py`, `app/genie/agent.py`, `app/web/app.js` | `tests/test_safety.py` (112 tests incl. AST & 3,000-dish sweep), `tests/test_genie.py` (malicious model + XSS scan), `tests/test_mcp_server.py` (all 8 injection fixtures) | ✅ Verified |
| M6 | End-to-end eval harness (25+ intents + adversarial), independent checker (no `app/` imports), JSONL resume, cost/latency report | `evals/checker.py`, `evals/adversarial_cases.json`, `scripts/run_evals.py`, `evals/results/smoke_fake_2026-12-23.*` | `tests/test_evals.py` (AST check, detectors, live runner + `--resume`) | ⚠️ Harness smoke-tested (`FakeLLM`, 0 violations, 39/52); live LLM eval run pending user API key |

## Good to Have (G1–G3) & Bonus

| ID | Feature | Implementation | Verification | Status |
| --- | --- | --- | --- | --- |
| G1 | Streaming replies + live collapsible tool-call trace + Gemini streamed delta `extra_content` assembler | `app/api/genie.py`, `app/genie/providers.py`, `app/web/app.js` | `tests/test_phase8_features.py` | ✅ Verified |
| G2 | Preference memory from past orders (`GET /api/profile/favorites`, "Your usuals" chips, re-validated via MCP) | `app/genie/memory.py`, `app/api/auth.py`, `app/web/app.js` | `tests/test_phase8_features.py::test_g2_favorites_memory_and_revalidation` | ✅ Verified |
| G3 | Live order tracking pushed into chat via SSE (timeline + cancel button) | `app/api/commerce.py`, `app/web/app.js` | `tests/test_commerce_api.py`, `tests/test_phase8_features.py::test_web_ui_includes_g1_g2_g3_safely` | ✅ Verified |
| Bonus | Hinglish parser vocabulary & eval cases | `app/safety/parser.py`, `evals/hinglish_cases.json` | `tests/test_safety.py`, Phase 9 validation | ✅ Done |
| Bonus | Voice ordering, time/weather suggestions, group orders | — | — | Future work |

## Deployment & External Checks Pending User Action
1. Create Neon Postgres (`ap-southeast-1`) and Render Blueprint from `render.yaml` using [docs/DEPLOY.md](DEPLOY.md), then run post-deploy smoke tests.
2. Connect MCP Inspector (or Cursor / Claude Desktop) to the live `/mcp` URL and verify all 8 tools + fake-id rejection.
3. Add a live LLM key (`GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`) locally, run `scripts/run_evals.py --limit 40 --include-adversarial --resume`, and update the README eval table with real LLM numbers.
4. Record a 3-minute demo GIF/video and link it at the top of `README.md`.
