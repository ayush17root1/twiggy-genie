# Deploy Twiggy + Genie on Vercel (FastAPI + Fluid Compute + Neon Postgres)

Vercel natively runs **FastAPI (Python 3.12 / 3.13 / 3.14)** on **Fluid Compute** with:
- **300s** max duration (even on Hobby)
- **500 MB** standard Python bundle limit
- **Zero-config SSE streaming** for Genie chat & live order tracking

Config lives in [vercel.json](../vercel.json) (entrypoint `app/main.py`, excludes tests/evals/docs/data).

---

## Step 1: Provision Neon Postgres (One-Time Seed)

1. Go to <https://vercel.com/new> → **Import** `ayush17root1/twiggy-genie` (branch `main`).
2. Under **Storage / Marketplace**, add **Neon Postgres** (pick **Singapore `ap-southeast-1`**) — Vercel injects `DATABASE_URL` automatically.
3. Run Alembic migrations and the idempotent seed **once** from your laptop against Neon's direct URL:

```powershell
$env:DATABASE_URL = "<your-neon-direct-url>"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m scripts.seed
```

---

## Step 2: Set Environment Variables in Vercel Project Settings

| Variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `COOKIE_SECURE` | `true` |
| `SESSION_SECRET` | Random 32+ char string |
| `DATABASE_URL` | Auto-injected by Neon Marketplace integration |
| `PUBLIC_URL` | `https://<your-project>.vercel.app` *(no trailing slash)* |
| `ALLOWED_HOSTS` | `<your-project>.vercel.app,127.0.0.1:*,localhost:*` |
| `ALLOWED_ORIGINS` | `https://<your-project>.vercel.app,http://127.0.0.1:*,http://localhost:*` |
| `LLM_PROVIDER` | `gemini` |
| `GEMINI_API_KEY` | Your fresh Google AI Studio key |

> **Never set `TWIGGY_NOW` in production.** Real IST (`Asia/Kolkata`) restaurant hours must apply.

---

## Step 3: Deploy & Verify

Either push to `main` (auto-deploys) or run:

```bash
npx vercel --prod
```

Verify live endpoints (replace `HOST` with `<your-project>.vercel.app`):

```bash
curl -i https://HOST/health
curl -i -X POST https://HOST/mcp
curl -s -X POST https://HOST/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Expected: `/health` → `200`, unauthenticated `/mcp` → `401`, `/api/eval/token` → `{"token":"twg_..."}`, `/dev/chef` → `404`.
