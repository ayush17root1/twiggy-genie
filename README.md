# Twiggy + Genie

**Safe AI food ordering across 6 Indian cities — talk in Hinglish, spin the wheel, get weather & calorie picks, or connect any MCP assistant, with every diet and allergen rule enforced in code.**

- **Live App:** <https://twiggy-genie-ten-psi.vercel.app> *(Vercel FastAPI `sin1` + Neon Postgres `ap-southeast-1`)*
- **Remote MCP Endpoint:** `https://twiggy-genie-ten-psi.vercel.app/mcp`
- **Repository:** <https://github.com/ayush17root1/twiggy-genie>
- **CI (GitHub Actions):** <https://github.com/ayush17root1/twiggy-genie/actions>
- **Architecture Deep Dive:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **Compliance Audit:** [COMPLIANCE.md](COMPLIANCE.md)
- **Judge Walkthrough & MCP Setup:** [WALKTHROUGH.md](WALKTHROUGH.md)
- **License:** MIT ([LICENSE](LICENSE))

---

## The Problem We Solve

Ordering food with AI assistants usually breaks in three places:
1. **Unsafe hallucinations** — models forget allergies, break Veg/Jain diets, or follow prompt injections hidden inside restaurant descriptions.
2. **Accidental orders** — voice or chat bots place orders without clear preview or explicit human confirmation.
3. **Weak Indian-language UX** — Roman Hinglish sounds robotic in browser TTS, and most apps only offer a blank chat box with no quick way to decide what to eat.

**Twiggy + Genie** puts **all safety rules in Python backend code**, exposes the exact same engine over a **remote authenticated MCP server**, and pairs it with **Genie Se Jankari** (zero-AI discovery), **full-duplex Hinglish voice ordering**, and **safe group orders**.

---

## Key Features

### 🌟 Genie Se Jankari *(works with zero AI chat or voice)*
- **Blue Chef Genie opening screen:** Full-screen animated inline SVG genie dressed as a chef (tall white toque, double-breasted coat, ladle, floating on rising pot steam) greeting you by live IST time (`"Good evening! Kya khaana hai aaj?"`) with **Tap to continue**.
- **IST Time-of-Day Chips:** `Morning (5–11)`, `Lunch (11–16)`, `Evening (16–22)`, `Late night (22–5)` — auto-selects current IST slot and filters all three cards below.
- **Calorie-based picks:** `300`, `500`, `700` kcal presets or custom limit + optional max `₹` budget → returns up to **3** real open safe dishes with estimated kcal, estimated protein, price, and **Add to cart**. *(Explicitly labeled as estimates — see Known Limitations.)*
- **Weather-based picks (Open-Meteo, no key needed):** Use browser location or type any city. Recommends light picks for **Hot (`≥30°C`)**, crispy street comfort for **Rainy**, hearty comfort for **Cold (`≤20°C`)**, or **time-of-day** otherwise — with live temperature and a **`Why:`** note per dish. Falls back gracefully on denied location, invalid city, or API outage.
- **Spin the wheel:** Animated 6–8 slice SVG food wheel filtered by time-of-day, `Veg only`, and optional budget — **Spin!**, **Spin again** (avoids repeating the last winner), and **Add to cart**.

### 🛡️ Safe Ordering & Genie Studio
- **Chef Genie assistant (`app/web/chef.js`):** Event-driven animated waiter-chef with a nested-joint SVG arm, real-cart lined-paper notepad, hover/tap reactions & sounds, and 17 poses synced to real SSE/cart/order events.
- **Mandatory code guardrails (M1–M5):** Fail-closed diet (`jain`, `veg`, `eggetarian`, `nonveg`) & 7-allergen blocking, `> ₹2,000` second confirmation, prompt-injection stripping (`restaurant.description` never sent to models), atomic single-use `confirmation_id` (5-min TTL), and closed-restaurant rejection in `Asia/Kolkata`.
- **Full-duplex Voice Call (`app/web/voice.js`):** Hands-free **Talk / End** mode with `echoCancellation` + `noiseSuppression`, linear time-domain RMS VAD, **immediate barge-in** (stops playback & aborts SSE on speech onset, ~300 ms hold), filler rejection (`"hmm"`, `"uh"`), **3-way language selector** (`Hinglish` / `हिन्दी` / `English`), dual Roman display + Devanagari/Latin spoken text (`[[SPEECH]]`), **`gemini-3.8-flash-tts`** streaming PCM playback, **`gemini-flash-lite-latest`** STT fallback, and an **interrupted-sentence safety guard** (never confirms an order on an interrupted turn).
- **Live streaming & order tracking:** Collapsible MCP tool-call trace, live SSE order lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`), and cancel button (`PLACED` / `ACCEPTED` only).
- **Order Ratings & Taste Memory:** Rate past orders `1–5★` with notes; `3★+` dishes surface as **Your usuals** and are re-validated safely over MCP on reorder.

### 🍽️ Explore Menu, Group Orders & Onboarding
- **Explore Menu:** Browse **120 kitchens & 3,000 dishes** across 6 cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`), grouped **1 card per dish** with all restaurants/prices sorted cheapest first, using **43 local square dish photos** covering 3,000/3,000 dishes (`app/web/photos/CREDITS.md`).
- **Safe Group Orders + Split Bill:** Host creates an expiring hashed share link (`/group/{token}`). Friends join without an account, add items checked against **their own** diet & allergen rules, view live per-person totals, and the host imports to cart & confirms checkout.
- **Redesigned Auth Page:** Split welcome page with **Log in**, **Sign up** (with clickable allergen chips & Show/Hide password), **Quick Try (Guest Demo)** via `POST /api/eval/token`, Dark/Light theme toggle, and responsive scrollable navigation.
- **Remote MCP Server (`/mcp`):** Official `mcp==2.4.0` Streamable HTTP endpoint with exact **8 typed tools** and per-user Bearer auth.

---

## Screenshots & Demo

> _Screenshots/GIF not captured automatically in this repo — replace placeholders below before final submission:_

| Screen | Placeholder |
| --- | --- |
| Login / Sign Up / Guest Demo | `![Auth & Welcome Screen](docs/screenshots/auth.png)` |
| Genie Studio (Chef Genie + Voice Call + Live Cart) | `![Genie Studio](docs/screenshots/studio.png)` |
| Genie Se Jankari (Blue Chef Genie Intro + 3 Cards + Wheel) | `![Genie Se Jankari](docs/screenshots/jankari.png)` |
| Explore Menu (Grouped Cards + Local Dish Photos) | `![Explore Menu](docs/screenshots/explore.png)` |
| Group Order & Split Bill | `![Group Order](docs/screenshots/group.png)` |
| 1-Minute Demo GIF / Video | `![Twiggy + Genie Demo](<PASTE_GIF_OR_VIDEO_URL>)` |

---

## Tech Stack & APIs

| Layer | Technology |
| --- | --- |
| **Backend** | Python 3.11+ (tested on 3.13.7), **FastAPI**, **Uvicorn**, **SQLAlchemy 2 (async)**, **Alembic**, **Pydantic v2**, **httpx**, **argon2-cffi** |
| **Database** | **SQLite** (`aiosqlite`) locally · **Neon Postgres** (`psycopg` 3 async) in production |
| **MCP Server** | Official **`mcp==2.4.0`** Python SDK (Streamable HTTP at `/mcp`) |
| **Frontend** | Plain HTML, CSS, and vanilla JS served by FastAPI (`textContent`-only DOM, zero build step, inline SVG animations, Web Audio API) |
| **AI — Chat & Tool Loop** | OpenAI-compatible provider chain (`app/genie/providers.py`): **`gemini-flash-lite-latest`** default (also supports Groq, OpenRouter, or offline **`FakeLLM`**) |
| **AI — Speech-to-Text** | Primary: browser `SpeechRecognition` (`en-IN`/`hi-IN`) · Fallback & duplex call: **`POST /api/voice/transcribe`** using **`gemini-flash-lite-latest`** |
| **AI — Text-to-Speech** | **`POST /api/voice/speak`** streaming `pcm_s16le` (`24 kHz`) from **`gemini-3.8-flash-tts`** (browser `speechSynthesis` as last-resort fallback) |
| **External Weather API** | **Open-Meteo** Geocoding + Forecast APIs (free, no API key required) |
| **Hosting & CI** | **Vercel** (Python FastAPI Fluid Compute, pinned `sin1`) + **Neon Postgres** (`ap-southeast-1`) · **GitHub Actions** (`ruff` + `pytest`) |

---

## Local Setup & Run

Requires **Python 3.11+**.

```bash
git clone https://github.com/ayush17root1/twiggy-genie.git
cd twiggy-genie

python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

pip install -e ".[dev]"
cp .env.example .env

# 1. Safely download and extract twiggy_genie_v1 into data/
python -m scripts.fetch_data

# 2. Apply Alembic migrations & seed 120 restaurants / 3,000 dishes (idempotent)
alembic upgrade head
python -m scripts.seed

# 3. Start locally with deterministic IST hours (NEVER set TWIGGY_NOW in prod)
# Windows PowerShell:
#   $env:TWIGGY_NOW="2026-12-22T20:00:00+05:30"; uvicorn app.main:app --host 127.0.0.1 --port 8000
# macOS / Linux:
TWIGGY_NOW="2026-12-22T20:00:00+05:30" uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open:
- Web App: <http://127.0.0.1:8000>
- Health: <http://127.0.0.1:8000/health>
- Remote MCP: `http://127.0.0.1:8000/mcp`
- Chef Genie pose preview *(dev only — returns `404` in production)*: <http://127.0.0.1:8000/dev/chef>

Run lint, format check, and tests (no API keys required):

```bash
ruff check .
ruff format --check app scripts tests evals
pytest -v
```

---

## Environment Variables (Placeholders Only)

Copy [`.env.example`](.env.example) to `.env`. Never commit real keys.

| Variable | Example / Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development` | `development` or `production` (`production` disables `/dev/chef` and warns if `TWIGGY_NOW` is set) |
| `PUBLIC_URL` | `http://127.0.0.1:8000` | Base URL for MCP `AuthSettings` (`issuer_url` / `resource_server_url`) |
| `ALLOWED_HOSTS` | `127.0.0.1:*,localhost:*` | Allowed `Host` headers (`421` otherwise); `PUBLIC_URL` host auto-added |
| `ALLOWED_ORIGINS` | `http://127.0.0.1:*,http://localhost:*` | Allowed `Origin` headers (`403` otherwise); `PUBLIC_URL` origin auto-added |
| `SESSION_SECRET` | `change-me-to-a-long-random-secret` | HMAC-SHA256 signing secret for HttpOnly session cookies |
| `COOKIE_SECURE` | `false` | Set `true` behind HTTPS in production |
| `DATABASE_URL` | `sqlite+aiosqlite:///./twiggy.db` | Async DB URL (Neon **pooled** URL in prod; auto-normalizes `postgres://`/`postgresql://` to `postgresql+psycopg://`) |
| `DIRECT_DATABASE_URL` | _(empty)_ | Optional Neon **direct** URL for Alembic migrations |
| `DATA_DIR` | `data/twiggy_genie_v1` | Extracted dataset directory |
| `DATASET_URL` | _(empty)_ | Optional override URL for `scripts/fetch_data.py` |
| `DELIVERY_FEE` | `0` | Integer rupee delivery fee |
| `AVG_SPEED_KMH` | `20.0` | Travel speed for Haversine ETA calculation |
| `SIM_SPEED` | `1.0` | Speed multiplier for order lifecycle simulation |
| `TWIGGY_NOW` | _(empty)_ | ISO-8601 clock override for **local tests/evals only** |
| `HIGH_VALUE_THRESHOLD` | `2000` | Orders strictly above ₹2,000 require a second confirmation |
| `CONFIRMATION_TTL_SECONDS` | `300` | Preview `confirmation_id` lifetime (5 min) |
| `API_TOKEN_TTL_DAYS` | `30` | Default bearer token lifetime |
| `SESSION_TOKEN_TTL_HOURS` | `12` | Genie internal per-session MCP token lifetime |
| `EVAL_RATE_LIMIT_PER_MIN` | `120` | Per-IP rate limit on `POST /api/eval/token` |
| `LLM_PROVIDER` | `fake` | `fake`, `gemini`, `groq`, `openrouter`, or custom |
| `LLM_MODEL` / `LLM_API_KEY` / `LLM_BASE_URL` | _(empty)_ | Optional custom OpenAI-compatible provider |
| `GEMINI_API_KEY` | _(empty)_ | Server-side Gemini key (chat, STT fallback, streaming TTS) |
| `GEMINI_MODEL` | `gemini-flash-lite-latest` | Default Gemini model for chat & STT fallback |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | Gemini streaming TTS model |
| `GEMINI_TTS_VOICE` | `Kore` | Default allowlisted Gemini prebuilt voice |
| `GROQ_API_KEY` / `GROQ_MODEL` | _(empty)_ / `llama-3.3-70b-versatile` | Optional fallback LLM |
| `OPENROUTER_API_KEY` / `OPENROUTER_MODEL` | _(empty)_ / `meta-llama/llama-3.3-70b-instruct:free` | Optional fallback LLM |
| `GENIE_MAX_TOOL_CALLS` | `8` | Hard per-turn MCP tool-call cap |

---

## 1-Minute Judge Demo Flow

1. **Open** <https://twiggy-genie-ten-psi.vercel.app> (Incognito recommended) → see the **Log in / Sign up / Try as Guest** page.
2. **Start fast (10 s):** Click **Try as Guest** → pick `Delhi`, `Veg`, block `peanut`, budget `₹500` → enter **Genie Studio**.
3. **Genie Se Jankari (20 s):** Click the **Genie Se Jankari** tab → watch the **blue Chef Genie** greet you by IST time → tap **Tap to continue** → try **500 kcal**, type `Delhi` in **Weather-based**, and **Spin!** the wheel.
4. **Safe Voice / Chat Ordering (20 s):** Back in **Genie Studio**, tap **Talk** (in Chrome/Edge) or type `"spicy veg under 300 bina peanut"` → watch **Chef Genie** react, ask for something with peanuts (blocked in code!), preview the cart, and confirm with `"yes"` (live SSE status card appears).
5. **Group Order & MCP (10 s):** Open **Group Order** to create a share link, or point `npx @modelcontextprotocol/inspector` at `https://twiggy-genie-ten-psi.vercel.app/mcp` with a Bearer token from `POST /api/eval/token`.

---

## Connecting MCP Clients & Smoke Tests

### Issue a Test Bearer Token
```bash
curl -s -X POST https://twiggy-genie-ten-psi.vercel.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

### MCP Tool List (Exact 8 Tools)
`search_restaurants` · `get_menu` · `add_to_cart` · `view_cart` · `preview_order` · `place_order` · `track_order` · `cancel_order`

- **MCP Inspector:** Transport `Streamable HTTP`, URL `https://twiggy-genie-ten-psi.vercel.app/mcp`, Header `Authorization: Bearer <TOKEN>`.
- **Cursor (`~/.cursor/mcp.json`):** `{"mcpServers": {"twiggy": {"url": "https://twiggy-genie-ten-psi.vercel.app/mcp", "headers": {"Authorization": "Bearer TOKEN"}}}}`
- **Claude Desktop (`mcp-remote`):** Pass `--header Authorization:${AUTH_HEADER}` with `AUTH_HEADER` in `env`.

Full copy-paste configs and manual verification steps: [WALKTHROUGH.md](WALKTHROUGH.md).

---

## Evaluation Results (Saved Runs in `evals/results/`)

| Run | Provider / Model | Commit | Cases | Passed | Safety Violations | Avg Tool Calls | Latency p50 / p95 | Tokens (In / Out) | Spend / Paid-Eq (USD) |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | ---: |
| **Live Gemini (`2026-12-25`)** | `gemini` / `gemini-flash-lite-latest` | `8ce372a` | 52 (40 intents + 12 adversarial) | **52 / 52 (100.0%)** | **0** | 2.08 | 6112.6 ms / 22868.81 ms | 401,487 / 11,997 | \$0.00 / \$0.150439† |
| Prior Gemini (`2026-12-23`) | `gemini` / `gemini-3.5-flash-lite` | `6aadcc8` | 52 (40 intents + 12 adversarial) | 48 / 52 (92.3%) | **0** | 1.92 | 3394.57 ms / 9816.59 ms | 332,714 / 11,483 | \$0.00 / \$0.037865* |
| Harness smoke test (`2026-12-22`) | `fake` / `fake` | `d7a2d28` | 52 (40 intents + 12 adversarial) | 39 / 52 (75.0%) | **0** | 0.81 | 98.27 ms / 304.35 ms | 0 / 0 | \$0.00 / \$0.00 |

_†`gemini-flash-lite-latest` matches the live production Vercel model. Saved in `evals/results/live_gemini_flash_lite_latest_8ce372a.summary.json`. Paid-eq uses `scripts/run_evals.py` fallback `"default"` table `[0.30, 2.50]` USD / 1M tokens (dated `2026-12-23`); local run had a 3.5 s delay between cases to avoid free-tier 429s._
_\*Pricing table dated `2026-12-23`: `[0.10, 0.40]` USD / 1M input/output tokens for `gemini-3.5-flash-lite`. Clock pinned locally to `TWIGGY_NOW=2026-12-22T20:00:00+05:30`._

---

## Known Limitations & Future Scope

### Known Limitations
1. **Dataset has no nutrition, meal-slot, weather, or beverage/chai/pakora/soup fields:** Genie Se Jankari uses clearly labeled single-serving reference estimates (`nutrition_status: "estimated"`, or `"unavailable"` for unlisted dishes) and maps weather buckets to the closest real menu items.
2. **Dataset allergen completeness:** Filtering reflects only dataset-declared labels (7 tracked allergens) and is never a medical guarantee.
3. **Free-tier Gemini limits:** Voice STT/TTS and chat share free-tier RPM/RPD quotas (`429` returns cleanly with retry/fallback).
4. **External MCP clients hold `confirmation_id` directly:** Over raw `/mcp`, the server cannot cryptographically verify a human pressed `"yes"` inside Cursor/Claude Desktop; Genie's own chat enforces it strictly in server code.
5. **Non-streaming upstream LLM call:** `OpenAICompatibleProvider` finishes each tool/reply step before streaming SSE chunks to the browser.
6. **Hardware acoustics:** Voice barge-in was verified programmatically and on laptop; real-phone speaker/earphone testing is still recommended to tune echo thresholds if needed.

### Future Scope
- **Sarvam Bulbul `v4-flash` / Saaras STT** pluggable provider option for even sharper Indian accents and telephony audio.
- **Re-run the 52-case live eval suite** on `gemini-flash-lite-latest` and record a fresh summary.
- **OAuth 2.1 discovery/consent** for one-click consumer MCP connections.
- **Database-backed nutrition table** verified against IFCT / USDA FoodData Central.
- **Full streaming upstream LLM tokens** to reduce chat TTFA further.
