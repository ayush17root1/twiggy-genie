# Architecture — Twiggy + Genie

This document describes the **actual implemented architecture** of Twiggy + Genie (`app/`, `scripts/`, `evals/`, `tests/`).

---

## 1. High-Level System Overview

One Python FastAPI service hosts the REST API, the static vanilla JS web UI, and the authenticated remote MCP server (`/mcp`). Every path — REST, MCP, Genie agent, Jankari, and Group Orders — shares the same `app/commerce/` and `app/safety/` layer so safety rules are never duplicated.

```mermaid
flowchart LR
    U["Web Browser (index.html + app.js)"] -->|"REST + SSE + Web Audio"| API["FastAPI App (app/main.py)"]
    G["Guest Browser (/group/{token})"] -->|"REST (no login needed)"| API
    EXT["MCP Client (Inspector / Cursor / Claude)"] -->|"Streamable HTTP + Bearer"| MCP["/mcp (mcp 2.4.0)"]

    API --> AUTH["app/auth (Argon2 + HMAC Cookie + SHA-256 Tokens)"]
    API --> GENIE["app/genie (Agent Loop + State Machine)"]
    API --> SVC["app/commerce (Catalog, Cart, Orders, Groups, Jankari)"]
    API --> VOICE["app/api/voice.py (STT + Streaming TTS)"]

    GENIE -->|"Async MCP Client over loopback"| MCP
    GENIE -->|"OpenAI-compatible API"| LLM["Gemini (gemini-flash-lite-latest) / Groq / OpenRouter / FakeLLM"]
    MCP --> SVC
    SVC --> SAFE["app/safety (Pure Zero-I/O Rules)"]
    SVC --> DB["SQLite (local) / Neon Postgres (psycopg 3)"]
    VOICE -->|"x-goog-api-key"| GEMINI_MEDIA["Gemini STT + 3-model TTS fallback"]
    SVC -->|"No API key"| METEO["Open-Meteo Geocoding + Forecast"]
```

*Production deployment:* **Vercel** FastAPI Fluid Compute pinned to `sin1` (Singapore), co-located with **Neon Postgres** in `ap-southeast-1`.

---

## 2. Folder Structure

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI factory, lifespan hook (MCP session manager), router registration, static mount, dev-only `/dev/chef` route |
| `app/config.py` | `pydantic-settings` config, URL normalization (`psycopg` 3 / `aiosqlite`), whitespace stripping on secrets/models |
| `app/api/` | Thin REST/SSE routers: `auth.py`, `commerce.py`, `genie.py`, `groups.py`, `jankari.py`, `voice.py`, `schemas.py` |
| `app/auth/` | Password hashing (`argon2-cffi`), HMAC-SHA256 session cookies, SHA-256 hashed bearer tokens, `SlidingWindowRateLimiter` |
| `app/commerce/` | Core domain logic: `catalog.py`, `cart.py`, `orders.py`, `groups.py`, `jankari.py`, `eta.py`, `hours.py`, `clock.py`, `simulator.py`, `errors.py` |
| `app/safety/` | **Pure, zero-I/O guardrails** (AST-tested): `diet.py`, `allergens.py`, `constraints.py`, `parser.py`, `sanitize.py`, `confirmation.py` |
| `app/genie/` | Ordering agent (`agent.py`), MCP loopback client (`mcp_client.py`), LLM provider chain (`providers.py`), history trimmer (`history.py`), taste memory (`memory.py`), ephemeral token store (`token_store.py`) |
| `app/mcp_server/` | Official `mcp==2.4.0` Streamable HTTP server (`server.py`) and Pydantic input/output schemas (`schemas.py`) for exact 8 tools |
| `app/db/` | SQLAlchemy 2 async ORM (`models.py`, `base.py`, `session.py`) and Alembic migrations (`migrations/`) |
| `app/web/` | Plain HTML/CSS/JS UI (`index.html`, `app.js`, `styles.css`, `chef.js`, `chef.css`, `voice.js`, `jankari.js`, `jankari.css`, `group.html`, `group.js`, `dev_chef.html`, `photos/`) |
| `scripts/` | `fetch_data.py` (safe zip extractor), `seed.py` (idempotent 120/3,000 loader), `run_evals.py`, `start.sh` |
| `evals/` | Independent `checker.py` (zero `app/` imports), `adversarial_cases.json`, `hinglish_cases.json`, saved `results/` |
| `tests/` | 13 pytest suites covering safety, commerce, MCP, Genie, voice, Jankari, group orders, ratings, deploy, seed, evals, and UI invariants |
| `docs/` | Supporting notes: `SPEC.md`, `DATA_NOTES.md`, `DECISIONS.md`, `AUDIT.md`, `DEPLOY.md`, `DEPLOY_VERCEL.md`, `STATUS.md` |

---

## 3. Data Flow Diagrams

### 3.1 Safe Ordering Flow (Genie + MCP + Confirmation Gate)

```mermaid
sequenceDiagram
    actor User
    participant UI as "Web UI (app.js + chef.js)"
    participant API as "POST /api/chat/sessions/{id}/stream"
    participant Agent as "GenieAgent"
    participant LLM as "Gemini / Provider Chain"
    participant MCP as "/mcp Server"
    participant DB as "SQLite / Neon Postgres"

    User->>UI: "spicy veg under 300 bina peanut"
    UI->>API: SSE request (voice_lang, interrupted)
    API->>Agent: run_turn_events()
    Agent->>Agent: parse_constraints() (deterministic Hinglish/English)
    Agent->>LLM: messages + 7 visible tools (place_order hidden)
    LLM-->>Agent: tool_call search_restaurants / add_to_cart / preview_order
    Agent->>Agent: _apply_deterministic_overrides() (strict diet/allergens)
    Agent->>MCP: call_tool() with internal user Bearer token
    MCP->>DB: check_diet + check_allergens + IST open hours
    MCP-->>Agent: safe results + confirmation_id (5-min TTL)
    Agent-->>UI: SSE events (tool_call, dishes, cart, preview, token, done)
    UI->>User: Shows Cart + Preview + reads speech_text aloud
    User->>UI: "yes" (not interrupted)
    UI->>API: "yes" (interrupted: false)
    Agent->>Agent: Check state=AWAITING_CONFIRM & is_explicit_affirmative()
    Agent->>MCP: place_order(confirmation_id)
    MCP->>DB: Atomic UPDATE WHERE used_at IS NULL AND expires_at > now
    MCP-->>Agent: order_id (PLACED)
    Agent-->>UI: SSE order event -> live tracking card
```

### 3.2 Group Ordering & Split Bill Flow

```mermaid
sequenceDiagram
    actor Host
    actor Friend
    participant API as "FastAPI /api/groups & /api/group"
    participant Svc as "app/commerce/groups.py"
    participant DB as "DB (group_orders, group_items)"

    Host->>API: POST /api/groups (title, city)
    API->>Svc: Create group + random token (store SHA-256 hash only)
    Svc-->>Host: Share link /group/{token}
    Host-->>Friend: Shares link
    Friend->>API: GET /api/group/{token} (no login needed)
    Friend->>API: GET /api/group/{token}/restaurants (own diet/allergens)
    Friend->>API: POST /api/group/{token}/items (name, diet, allergens, dish_id)
    Svc->>DB: Validate dish against FRIEND's diet & allergens + open hours
    Svc-->>Friend: Updated items + live per-person bill split
    Host->>API: POST /api/groups/{id}/import-to-cart
    Svc->>DB: Copies items into host's cart + returns host_safety_warnings
    Host->>API: Normal preview_order -> explicit "yes" -> place_order
```

### 3.3 Genie Se Jankari Flow (Zero AI / Zero Voice Required)

```mermaid
sequenceDiagram
    actor User
    participant UI as "jankari.js (Intro + Chips + 3 Cards)"
    participant API as "/api/jankari/*"
    participant Svc as "app/commerce/jankari.py"
    participant Meteo as "Open-Meteo API (no key)"
    participant DB as "DB (restaurants, dishes, profiles)"

    User->>UI: Opens Genie Se Jankari tab
    UI->>API: GET /api/jankari/meta
    API-->>UI: current_slot (IST), greeting, 4 slots, missing_dataset_fields
    UI->>User: Full-screen blue Chef Genie greeting ("Tap to continue")
    User->>UI: Picks slot chip / calorie limit / city / Spin!
    par Calorie Card
        UI->>API: GET /api/jankari/calories?calorie_limit=500
        API->>Svc: Load open safe dishes (profile + cart session constraints) + sanitize_text + NUTRITION_ESTIMATES
        Svc-->>UI: Top 3 unique dishes (labeled estimated)
    and Weather Card
        UI->>API: GET /api/jankari/weather?city=Delhi (or lat/lng)
        API->>Meteo: Geocoding + current temp & weather_code
        Meteo-->>API: Live °C & WMO code (or error -> fallback)
        API->>Svc: Map Hot / Rainy / Cold / Default -> real safe dishes + why
        Svc-->>UI: Weather pill + dishes
    and Spin the Wheel Card
        UI->>API: GET /api/jankari/wheel?veg_only=true&exclude_ids=...
        API->>Svc: Shuffle 6-8 unique open safe dishes
        Svc-->>UI: Animated SVG wheel -> Add to cart / Spin again
    end
```

### 3.4 Full-Duplex Voice Mode & Immediate Barge-In

```mermaid
sequenceDiagram
    actor User
    participant Mic as "Mic (AEC + NS + AGC)"
    participant VAD as "Web Audio RMS VAD (voice.js)"
    participant STT as "POST /api/voice/transcribe"
    participant Chat as "POST /api/chat/sessions/{id}/stream"
    participant TTS as "POST /api/voice/speak"
    participant Spk as "Web Audio PCM Queue"

    User->>Mic: Taps "Talk" (starts hands-free call)
    Mic->>VAD: Continuous Float32 time-domain RMS
    User->>Mic: Speaks ("ek paneer tikka") + 650ms pause
    VAD->>STT: 24 kbps Opus clip (12s abort timeout)
    STT-->>VAD: Transcribed text (rejects pure fillers like "hmm")
    VAD->>Chat: message + voice_lang + interrupted=false
    Chat-->>Spk: Done -> reply (screen) + speech_text (Devanagari+Latin)
    Spk->>TTS: Stream verbatim text to Gemini TTS fallback chain
    TTS-->>Spk: Raw pcm_s16le 24 kHz chunks (gapless AudioContext playback)
    User->>Mic: Starts speaking mid-reply (>=300ms speech energy)
    VAD->>Spk: triggerBargeIn(): STOP all AudioBufferSourceNodes immediately
    VAD->>TTS: Abort TTS fetch stream
    VAD->>Chat: Abort in-flight SSE stream + bump activeTurnGen
    VAD->>STT: Capture full interrupting sentence (interrupted=true)
    Note over Chat: interrupted=true can NEVER confirm an order
```

---

## 4. Database Schema (14 Tables)

Defined in `app/db/models.py` (all money stored as integer INR; all timestamps UTC-aware):

| Table | Key Columns | Purpose |
| --- | --- | --- |
| `users` | `id` (PK), `email` (unique, nullable for eval), `password_hash`, `is_eval` | Accounts (web & isolated eval users) |
| `profiles` | `user_id` (PK/FK), `diet`, `allergens` (JSON), `default_budget`, `city`, `address`, `lat`, `lng` | Safety preferences & delivery coordinates |
| `api_tokens` | `id` (PK), `user_id` (FK), `name`, `token_hash` (SHA-256), `is_ephemeral`, `expires_at`, `revoked_at` | Per-user MCP/eval Bearer tokens |
| `restaurants` | `id` (PK), `name`, `city`, `cuisine`, `description` (never sent to models), `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` | Seeded 120 kitchens |
| `dishes` | `id` (PK), `restaurant_id` (FK), `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens` (JSON, nullable), `price`, `prep_minutes`, `rating` | Seeded 3,000 dishes (`null` allergens fail closed) |
| `carts` | `id` (PK), `user_id` (FK), `restaurant_id` (FK), `version`, `session_diet`, `session_allergens`, `session_budget`, `session_max_eta_min` | One single-restaurant cart per user |
| `cart_items` | `id` (PK), `cart_id` (FK), `dish_id` (FK), `quantity`, `unit_price` | Items currently in cart |
| `confirmations` | `id` (PK), `user_id` (FK), `cart_id` (FK), `cart_version`, `total`, `high_value`, `expires_at`, `used_at` | Single-use 5-min checkout approval tokens |
| `orders` | `id` (PK), `user_id` (FK), `restaurant_id` (FK), `confirmation_id` (FK), `status`, `subtotal`, `delivery_fee`, `total`, `eta_minutes`, `user_rating`, `user_note`, `rated_at` | Placed orders + Taste Memory ratings |
| `order_items` | `id` (PK), `order_id` (FK), `dish_id`, `dish_name`, `veg_type`, `jain_friendly`, `allergens`, `unit_price`, `quantity` | Immutable price & allergen snapshot |
| `chat_sessions` | `id` (PK), `user_id` (FK), `state`, `pending_confirmation_id`, `pending_high_value` | Genie conversation state machine |
| `messages` | `id` (PK), `session_id` (FK), `seq`, `role`, `content`, `tool_calls` (JSON), `tool_call_id`, `name`, `trace` (JSON) | Ordered chat + tool history |
| `group_orders` | `id` (PK), `host_user_id` (FK), `token_hash` (SHA-256), `title`, `city`, `restaurant_id` (FK), `status`, `expires_at` | Shared-link group sessions |
| `group_items` | `id` (PK), `group_id` (FK), `participant_name`, `participant_diet`, `participant_allergens` (JSON), `dish_id` (FK), `dish_name`, `unit_price`, `quantity` | Friend items validated per participant |

---

## 5. API Routes & External Services

### REST / SSE Endpoints

- **Health & Catalog (`app/api/commerce.py`):**
  - `GET /health`, `GET /api/cities`, `GET /api/restaurants`, `GET /api/restaurants/{restaurant_id}/menu`
  - `GET /api/cart`, `POST /api/cart/items`, `POST /api/cart/constraints`, `DELETE /api/cart`
  - `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{order_id}`, `POST /api/orders/{order_id}/cancel`, `POST /api/orders/{order_id}/rating`, `GET /api/orders/{order_id}/events` (SSE)
- **Auth & Profile (`app/api/auth.py`):**
  - `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/auth/logout`
  - `GET /api/profile`, `PUT /api/profile`, `GET /api/profile/favorites`
  - `GET /api/tokens`, `POST /api/tokens`, `DELETE /api/tokens/{token_id}`, `POST /api/eval/token`
- **Genie Agent (`app/api/genie.py`):**
  - `POST /api/chat/sessions`, `GET /api/chat/sessions`, `GET /api/chat/sessions/{session_id}`
  - `POST /api/chat/sessions/{session_id}/messages`, `POST /api/chat/sessions/{session_id}/stream` (SSE)
  - `POST /api/chat/sessions/{session_id}/confirm`, `POST /api/chat/sessions/{session_id}/cancel`
- **Group Orders (`app/api/groups.py`):**
  - Host: `POST /api/groups`, `GET /api/groups`, `POST /api/groups/{group_id}/import-to-cart`, `POST /api/groups/{group_id}/close`
  - Guest (by share token): `GET /api/group/{token}`, `GET /api/group/{token}/restaurants`, `POST /api/group/{token}/items`
- **Genie Se Jankari (`app/api/jankari.py`):**
  - `GET /api/jankari/meta`, `GET /api/jankari/calories`, `GET /api/jankari/weather`, `GET /api/jankari/wheel`
- **Voice (`app/api/voice.py`):**
  - `POST /api/voice/transcribe`, `POST /api/voice/speak` (streaming PCM)
- **Pages & MCP (`app/main.py`):**
  - `GET /`, `GET /group/{share_token}`, `GET /dev/chef` *(dev only — 404 in prod)*, `/static/*`, `/mcp` *(Streamable HTTP, 8 tools)*

### External Services & Failure Handling

| Service | Used For | What Happens on Failure |
| --- | --- | --- |
| **Gemini Chat API** (`gemini-flash-lite-latest`) | Genie agent & tool calls | Exponential backoff retry → fallback chain (Groq / OpenRouter if configured) → HTTP `429` (`LLM_RATE_LIMITED`) with UI countdown card, `504` (`LLM_TIMEOUT`), or `502` (`LLM_PROVIDER_ERROR`) on both `/messages` and SSE `event: error` |
| **Gemini STT** (`gemini-flash-lite-latest`) | `POST /api/voice/transcribe` | Keep-alive client, 12 s timeout + 1 automatic retry on `500/502/503/504`/timeout; neutral `[SILENCE]` prompt + regex filter prevents ghost orders; client aborts after 12 s and re-arms listening |
| **Gemini TTS** (`gemini-3.8-flash-lite-tts` → `gemini-3.8-flash-tts` → `gemini-3.1-flash-tts-preview`) | `POST /api/voice/speak` | 3-model fallback chain with 60 s per-model cooldown on `429`, first chunk read before headers so `429/502/503` return proper HTTP errors → UI falls back to browser `speechSynthesis` and labels it `Speaking (browser voice — <reason>)` |
| **Open-Meteo** (Geocoding + Forecast) | `GET /api/jankari/weather` | Invalid city, timeout, or API error returns `200` with `fallback_used: true`, clear notice, and real time-of-day suggestions |
| **Neon Postgres** | Production persistence | Engine recycles connections (`pool_recycle=300`) and disables prepared statements for pooled serverless safety; API returns `500` on hard outage |
| **Browser Geolocation** | Weather `"Use location"` | Denied / unsupported falls back immediately to time-of-day picks and prompts for manual city input |

---

## 6. Key Design Decisions

1. **Safety rules live strictly in `app/safety/` (zero I/O, AST-enforced):** Neither the LLM prompt nor the browser is trusted to block allergens, enforce diets, check opening hours, or calculate totals.
2. **Genie talks to `/mcp` just like external clients:** Proves MCP parity — there is no hidden backdoor bypassing confirmation or diet checks. `place_order` is hidden from the LLM's tool list entirely.
3. **Dual `reply` + `[[SPEECH]]` output (no regex transliteration):** The model writes Roman Hinglish for the screen and Devanagari Hindi + Latin English for Gemini TTS, which gives natural Hinglish pronunciation without garbled letter replacement.
4. **Verbatim text-only TTS requests:** During testing, `gemini-3.8-flash-tts` read inline style instructions aloud, so `gemini_stream_tts()` sends strictly the spoken text (trying `gemini-3.8-flash-lite-tts` → `gemini-3.8-flash-tts` → `gemini-3.1-flash-tts-preview` with a 60 s cooldown on `429`).
5. **Linear time-domain RMS VAD + client-side barge-in:** Earlier `getByteFrequencyData()` dB-scaled FFT inflated room noise floors and missed speech; linear `Float32Array` RMS triggers reliably and stops playback within ~300 ms — before transcription finishes.
6. **Vercel `sin1` + `gemini-flash-lite-latest`:** Moving Vercel from default `iad1` (US East) to `sin1` (Singapore, co-located with Neon `ap-southeast-1`) cut `/api/chat/sessions` from 2.15 s → 166 ms and total chat reply time from 9.36 s → 2.76 s.
7. **Zero-migration Jankari estimates:** Because `twiggy_genie_v1` lacks nutrition, meal-slot, weather, and beverage columns, `app/commerce/jankari.py` uses an explicit, transparently labeled reference dict (`nutrition_status: "estimated"` or `"unavailable"`) with zero invented DB columns.
8. **Vanilla JS (`textContent`-only) & no build step:** Eliminates bundler complexity and protects against XSS from untrusted dataset text.

---

## 7. Security

- **API keys stay server-side only:** `GEMINI_API_KEY`, `SESSION_SECRET`, and `DATABASE_URL` are never exposed to `app/web/`. Gemini REST calls pass `x-goog-api-key` in headers (never in URL query strings) and `app/config.py` strips trailing whitespace/newlines from secrets.
- **Auth & token storage:** Passwords hashed with **Argon2** (`argon2-cffi`); session cookies signed with **HMAC-SHA256** (`HttpOnly`, `COOKIE_SECURE=true` in prod); Bearer tokens and group share tokens stored **strictly as SHA-256 hashes**.
- **Per-user isolation:** Carts, orders, confirmations, chat sessions, and group management check `user_id` ownership and return `NOT_FOUND` on foreign IDs.
- **Atomic single-use checkout:** `place_order` executes a conditional `UPDATE confirmations ... WHERE id = :id AND user_id = :uid AND used_at IS NULL AND expires_at > :now` (`synchronize_session=False`) and verifies `rowcount == 1`.
- **Rate limiting:** `SlidingWindowRateLimiter` protects `POST /api/eval/token` (`120/min` per IP), `POST /api/voice/transcribe` (`20/min` per user), and `POST /api/voice/speak` (`40/min` per user).
- **Prompt injection & XSS defense:** `restaurant.description` is **never** returned by catalog/MCP/agent code; `app/safety/sanitize.py` strips control characters and markup; UI uses `textContent` only (enforced by automated tests scanning `app/web/`).
- **Voice safety:** `interrupted: true` utterances can **never** confirm an order in `AWAITING_CONFIRM` or `AWAITING_HIGH_VALUE`. Audio payloads are MIME-allowlisted, base64-validated, and capped at `2 MiB` (`413`).
- **Git history hygiene check (2026-12-25):** Scanned **all 56 commits** (`git rev-list --all`). Verified **0 tracked** `.env`, `*.db`, `data/`, or `mcp_config.json` files and **0 real API keys or DB passwords** in history. Only 2 files (`tests/test_deploy.py` at `3a14cfd`, `tests/test_seed.py` at `a28664d`) contain dummy `user:pass` / `u:p` placeholder `postgres://` test strings.
