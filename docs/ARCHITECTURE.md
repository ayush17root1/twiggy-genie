# Architecture — Twiggy + Genie

## System Overview

Twiggy + Genie is a single-process Python 3.13 FastAPI service exposing three interfaces over one shared domain layer:

1. **REST API (`/api/*`)** — auth, profile, token management, `POST /api/eval/token`, browse, cart, orders, SSE order tracking, and Genie chat endpoints.
2. **Remote MCP Server (`/mcp`)** — official `mcp==2.4.0` Streamable HTTP server (`stateless_http=True`, `json_response=True`) authenticated per user with SHA-256 hashed bearer tokens (`DbTokenVerifier`).
3. **Genie Web App (`/`, `/static/*`)** — mobile-responsive plain HTML/CSS/vanilla JS client rendered strictly with `textContent` (zero `innerHTML`).

```mermaid
flowchart TD
    subgraph Clients
        Web["Web UI (app/web)"]
        MCPClient["Cursor / Claude Desktop / MCP Inspector"]
    end

    subgraph FastAPI["Single FastAPI Process (app/main.py)"]
        Auth["app/api/auth.py + app/auth/"]
        CommAPI["app/api/commerce.py"]
        GenieAPI["app/api/genie.py"]
        MCP["app/mcp_server/server.py (/mcp)"]
        Genie["app/genie/agent.py"]
        Commerce["app/commerce/ (catalog, cart, orders, hours, eta, simulator)"]
        Safety["app/safety/ (pure, zero I/O)"]
    end

    DB[(SQLite WAL local / Neon Postgres psycopg 3)]
    LLM["Gemini / Groq / OpenRouter / FakeLLM"]

    Web -->|Cookie / Bearer + SSE| Auth
    Web --> CommAPI
    Web --> GenieAPI
    MCPClient -->|Bearer + Streamable HTTP| MCP
    GenieAPI --> Genie
    Genie -->|Loopback Async MCP Client| MCP
    Genie --> LLM
    Auth --> DB
    CommAPI --> Commerce
    MCP --> Commerce
    Commerce --> Safety
    Commerce --> DB
```

## Genie Confirmation State Machine (Enforced in Code)

`place_order` is stripped from the OpenAI tools list exposed to the LLM and hard-blocked if a model tries to call it anyway.

```mermaid
stateDiagram-v2
    [*] --> BROWSING
    BROWSING --> AWAITING_CONFIRM: preview_order (within budget & ETA)
    BROWSING --> BROWSING: preview_order (budget/ETA breach)
    AWAITING_CONFIRM --> PLACED: explicit "yes" & total <= 2000 (code calls place_order)
    AWAITING_CONFIRM --> AWAITING_HIGH_VALUE: explicit "yes" & total > 2000
    AWAITING_CONFIRM --> BROWSING: Cancel or non-affirmative ("yes but make it two")
    AWAITING_HIGH_VALUE --> PLACED: 2nd explicit "yes" (code calls place_order confirm_high_value=true)
    AWAITING_HIGH_VALUE --> BROWSING: Cancel or non-affirmative
    PLACED --> [*]
```

## Layering & Security Boundaries

- **`app/safety/` is pure:** AST-tested zero imports from SQLAlchemy, FastAPI, httpx, OpenAI, or MCP.
- **No duplicated safety logic:** REST routes, MCP tools, and Genie all call `app/commerce/`, which calls `app/safety/`.
- **Async end to end:** Because Genie calls `/mcp` over loopback inside the same FastAPI process, async DB sessions (`aiosqlite` / `psycopg` 3 async) and an async MCP client prevent event-loop stalls. Short transactions (committing before loopback calls) plus SQLite WAL mode prevent lock deadlocks.
- **Untrusted data isolation:** `restaurants.description` is stored in the DB for auditing/tests only and never returned by any API response, MCP tool, or LLM prompt.
- **Independent evals:** `evals/checker.py` reads raw `data/twiggy_genie_v1/` files directly and is AST-tested to never import anything from `app/`.
