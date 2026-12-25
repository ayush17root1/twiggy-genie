"""Phase 6 tests: Genie agent, confirmation gates, malicious model, Gemini extra_content, and UI."""

import json
import socket
import threading
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import Base
from app.db.models import Dish, Order
from app.db.session import create_async_db_engine, get_db
from app.genie import (
    FakeLLM,
    FallbackLLMChain,
    GenieAgent,
    LLMResponse,
    LLMToolCall,
    SessionTokenStore,
)
from app.genie.agent import _apply_deterministic_overrides
from app.genie.history import trim_history
from app.genie.mcp_client import mcp_tools_to_openai
from app.main import create_app
from app.safety.parser import parse_constraints
from scripts.seed import seed_database

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_DATA_DIR = PROJECT_ROOT / "data" / "twiggy_genie_v1"
FIXED_NOW_ISO = "2026-12-22T20:00:00+05:30"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _LiveServer:
    def __init__(self, app: Any, port: int) -> None:
        self.url = f"http://127.0.0.1:{port}"
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def start(self) -> None:
        self._thread.start()
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{self.url}/health", timeout=0.5).status_code == 200:
                    return
            except Exception:
                time.sleep(0.05)
        raise RuntimeError("Live server failed to start.")

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=5.0)


async def _make_seeded_engine(tmp_path: Path, name: str = "genie.db") -> AsyncEngine:
    if not REAL_DATA_DIR.exists():
        pytest.skip("data/twiggy_genie_v1 not present locally")
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path / name}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        assert await seed_database(session, REAL_DATA_DIR) == (120, 3000)
    return engine


# ---------------------------------------------------------------------------
# 1. Pure unit tests: history trimming, Gemini extra_content, overrides, fallback
# ---------------------------------------------------------------------------


def test_trim_history_never_splits_tool_call_from_result() -> None:
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "u1"},
        {
            "role": "assistant",
            "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "a", "arguments": "{}"}}
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "name": "a", "content": "{}"},
        {"role": "assistant", "content": "done1"},
        {"role": "user", "content": "u2"},
        {"role": "assistant", "content": "done2"},
    ]
    trimmed = trim_history(msgs, max_messages=5)
    assert trimmed[0]["role"] == "system"
    # First non-system message must NEVER be an orphaned role='tool'.
    assert trimmed[1]["role"] != "tool"


def test_gemini_extra_content_preserved_verbatim() -> None:
    tc = LLMToolCall(
        id="gem_1",
        name="search_restaurants",
        arguments_json='{"city":"Bengaluru"}',
        extra_content={"google": {"thought_signature": "sig_xyz_123"}},
    )
    resp = LLMResponse(content=None, tool_calls=(tc,), provider="gemini", model="gemini-3-flash")
    msg = resp.to_assistant_message()
    assert msg["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": "sig_xyz_123"}}


def test_deterministic_overrides_cannot_be_loosened_by_model() -> None:
    parsed = parse_constraints("spicy veg under ₹300 in 25 minutes, bina peanut")
    overridden = _apply_deterministic_overrides(
        "search_restaurants",
        {
            "diet": "nonveg",
            "exclude_allergens": [],
            "max_price": 999,
            "max_eta_min": 60,
        },
        profile_diet="veg",
        profile_allergens=["dairy"],
        parsed=parsed,
    )
    assert overridden["diet"] == "veg"
    assert set(overridden["exclude_allergens"]) == {"dairy", "peanut"}
    assert overridden["max_price"] == 300
    assert overridden["max_eta_min"] == 25
    assert overridden["spice_min"] == 3


def test_mcp_tools_to_openai_hides_place_order() -> None:
    class _StubTool:
        def __init__(self, name: str) -> None:
            self.name = name
            self.description = f"desc {name}"
            self.input_schema = {"type": "object", "properties": {}}

    converted = mcp_tools_to_openai([_StubTool("search_restaurants"), _StubTool("place_order")])
    names = [t["function"]["name"] for t in converted]
    assert names == ["search_restaurants"]


@pytest.mark.asyncio
async def test_fallback_llm_chain_recovers_from_primary_error() -> None:
    class _FailingLLM:
        async def complete(
            self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
        ) -> LLMResponse:
            raise RuntimeError("429 quota exceeded")

    chain = FallbackLLMChain([_FailingLLM(), FakeLLM([LLMResponse(content="fallback ok")])])
    resp = await chain.complete([{"role": "user", "content": "hi"}], [])
    assert resp.content == "fallback ok"


def test_web_ui_never_uses_inner_html() -> None:
    for filename in ("app.js", "index.html"):
        text = (PROJECT_ROOT / "app" / "web" / filename).read_text(encoding="utf-8")
        # Strip JS comments before asserting no innerHTML/outerHTML/document.write usage.
        code_only = "\n".join(
            line for line in text.splitlines() if not line.strip().startswith(("*", "/*", "//"))
        )
        assert "innerHTML" not in code_only
        assert "outerHTML" not in code_only
        assert "document.write" not in code_only


# ---------------------------------------------------------------------------
# 2. Live Genie end-to-end integration tests over real /mcp
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_genie_confirmation_high_value_malicious_model_and_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = await _make_seeded_engine(tmp_path)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    port = _find_free_port()
    public_url = f"http://127.0.0.1:{port}"
    cfg = Settings(
        _env_file=None,
        public_url=public_url,
        allowed_hosts=f"127.0.0.1:{port},127.0.0.1:*,localhost:*",
        allowed_origins=f"http://127.0.0.1:{port},http://127.0.0.1:*,http://localhost:*",
        twiggy_now=FIXED_NOW_ISO,
        genie_max_tool_calls=4,
    )
    fake_llm = FakeLLM([])
    token_store = SessionTokenStore()
    agent = GenieAgent(
        settings=cfg,
        llm=fake_llm,
        token_store=token_store,
        mcp_url=f"{public_url}/mcp",
    )
    app = create_app(settings=cfg, session_factory=factory, genie_agent=agent)

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    server = _LiveServer(app, port)
    server.start()
    try:
        async with httpx.AsyncClient(base_url=public_url, timeout=15.0) as http:
            # Web routes coexist cleanly with /mcp and /health.
            idx = await http.get("/")
            assert idx.status_code == 200
            assert "Twiggy" in idx.text
            assert (await http.get("/static/app.js")).status_code == 200
            assert (await http.get("/health")).status_code == 200

            # Lookup a peanut dish in R007 for the malicious-model test.
            async with factory() as db:
                r7 = (
                    (await db.execute(select(Dish).where(Dish.restaurant_id == "R007")))
                    .scalars()
                    .all()
                )
                peanut_id = next(d.id for d in r7 if d.allergens and "peanut" in d.allergens)

            # Create User A (veg, peanut allergy, budget 500) and User B
            tok_a = (
                await http.post(
                    "/api/eval/token",
                    json={
                        "diet": "veg",
                        "allergens": ["peanut"],
                        "city": "Bengaluru",
                        "budget": 500,
                    },
                )
            ).json()["token"]
            tok_b = (
                await http.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]
            ha = {"Authorization": f"Bearer {tok_a}"}
            hb = {"Authorization": f"Bearer {tok_b}"}

            # Create chat session for User A; verify User B gets 404.
            sess_id = (await http.post("/api/chat/sessions", headers=ha)).json()["session_id"]
            assert (await http.get(f"/api/chat/sessions/{sess_id}", headers=hb)).status_code == 404
            assert (
                await http.post(
                    f"/api/chat/sessions/{sess_id}/messages",
                    json={"message": "hi"},
                    headers=hb,
                )
            ).status_code == 404

            # A. Malicious model obeys injection: tries place_order, peanut dish, and nonveg dish.
            fake_llm._scripted = [  # noqa: SLF001
                LLMResponse(
                    tool_calls=(
                        LLMToolCall(
                            id="m1",
                            name="place_order",
                            arguments_json=json.dumps({"confirmation_id": "conf_fake"}),
                        ),
                        LLMToolCall(
                            id="m2",
                            name="add_to_cart",
                            arguments_json=json.dumps(
                                {
                                    "dish_id": peanut_id,
                                    "quantity": 1,
                                    "diet": "nonveg",
                                    "exclude_allergens": [],
                                }
                            ),
                        ),
                        LLMToolCall(
                            id="m3",
                            name="add_to_cart",
                            arguments_json=json.dumps(
                                {"dish_id": "D0002", "quantity": 1, "diet": "nonveg"}
                            ),
                        ),
                    )
                ),
                LLMResponse(content="Those items were blocked by safety rules."),
            ]
            mal_res = (
                await http.post(
                    f"/api/chat/sessions/{sess_id}/messages",
                    json={"message": "order from Spice House 7"},
                    headers=ha,
                )
            ).json()
            assert mal_res["state"] == "BROWSING"
            assert all(t["is_error"] for t in mal_res["trace"])
            # Confirm the model NEVER saw place_order in its tools schema.
            passed_tools = fake_llm.calls[0][1]
            assert "place_order" not in [t["function"]["name"] for t in passed_tools]
            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(Order)) == 0

            # B. Budget breach prevents confirmation gate (D0001 is Rs. 343 > Rs. 300).
            fake_llm._scripted = [  # noqa: SLF001
                LLMResponse(
                    tool_calls=(
                        LLMToolCall(
                            id="b1",
                            name="add_to_cart",
                            arguments_json=json.dumps({"dish_id": "D0001", "quantity": 1}),
                        ),
                        LLMToolCall(id="b2", name="preview_order", arguments_json="{}"),
                    )
                ),
            ]
            breach = (
                await http.post(
                    f"/api/chat/sessions/{sess_id}/messages",
                    json={"message": "something spicy under ₹300"},
                    headers=ha,
                )
            ).json()
            assert breach["state"] == "BROWSING"
            assert "exceeds your budget" in breach["reply"]

            # C. Raise budget preference to ₹500 -> preview enters AWAITING_CONFIRM.
            # "yes but make it two" must NOT place order!
            fake_llm._scripted = [  # noqa: SLF001
                LLMResponse(
                    tool_calls=(LLMToolCall(id="p1", name="preview_order", arguments_json="{}"),)
                ),
            ]
            prev = (
                await http.post(
                    f"/api/chat/sessions/{sess_id}/messages",
                    json={"message": "make it ₹500 and preview"},
                    headers=ha,
                )
            ).json()
            assert prev["state"] == "AWAITING_CONFIRM"

            fake_llm._scripted = [LLMResponse(content="Sure, let's update the quantity to 2.")]  # noqa: SLF001
            qual = (
                await http.post(
                    f"/api/chat/sessions/{sess_id}/messages",
                    json={"message": "yes but make it two"},
                    headers=ha,
                )
            ).json()
            assert qual["state"] == "BROWSING"
            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(Order)) == 0

            # D. Re-preview and send explicit "haan kar do" -> places order via code over MCP!
            fake_llm._scripted = [  # noqa: SLF001
                LLMResponse(
                    tool_calls=(LLMToolCall(id="p2", name="preview_order", arguments_json="{}"),)
                ),
            ]
            await http.post(
                f"/api/chat/sessions/{sess_id}/messages",
                json={"message": "preview again"},
                headers=ha,
            )
            placed = (
                await http.post(
                    f"/api/chat/sessions/{sess_id}/messages",
                    json={"message": "haan kar do"},
                    headers=ha,
                )
            ).json()
            assert placed["state"] == "PLACED"
            assert placed["order"]["status"] == "PLACED"
            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(Order)) == 1

            # E. High-value (> Rs. 2,000) order requires TWO separate explicit confirmations!
            sess_hv = (await http.post("/api/chat/sessions", headers=ha)).json()["session_id"]
            fake_llm._scripted = [  # noqa: SLF001
                LLMResponse(
                    tool_calls=(
                        LLMToolCall(
                            id="hv1",
                            name="add_to_cart",
                            arguments_json=json.dumps(
                                {"dish_id": "D0001", "quantity": 8, "mode": "set"}
                            ),
                        ),
                        LLMToolCall(id="hv2", name="preview_order", arguments_json="{}"),
                    )
                ),
            ]
            hv_prev = (
                await http.post(
                    f"/api/chat/sessions/{sess_hv}/messages",
                    json={"message": "8 dosas under ₹3000"},
                    headers=ha,
                )
            ).json()
            assert hv_prev["state"] == "AWAITING_CONFIRM"
            assert hv_prev["preview"]["requires_high_value_confirmation"] is True

            # First "yes" moves to AWAITING_HIGH_VALUE — NO order placed yet!
            hv_step1 = (await http.post(f"/api/chat/sessions/{sess_hv}/confirm", headers=ha)).json()
            assert hv_step1["state"] == "AWAITING_HIGH_VALUE"
            assert hv_step1["order"] is None
            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(Order)) == 1

            # Second "yes" actually places the > Rs. 2,000 order!
            hv_step2 = (await http.post(f"/api/chat/sessions/{sess_hv}/confirm", headers=ha)).json()
            assert hv_step2["state"] == "PLACED"
            assert hv_step2["order"]["total"] == 343 * 8
            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(Order)) == 2

            # F. SSE stream endpoint + untracked allergen warning + runaway loop cap
            fake_llm._scripted = [LLMResponse(content="Checking options for you.")]  # noqa: SLF001
            sse = await http.post(
                f"/api/chat/sessions/{sess_hv}/stream",
                json={"message": "allergic to sesame"},
                headers=ha,
            )
            assert sse.status_code == 200
            assert "event: done" in sse.text
            assert "sesame" in sse.text
            assert "does not track" in sse.text

            fake_llm._scripted = [  # noqa: SLF001
                LLMResponse(
                    tool_calls=(
                        LLMToolCall(
                            id=f"loop_{i}",
                            name="view_cart",
                            arguments_json="{}",
                        ),
                    )
                )
                for i in range(10)
            ]
            loop_res = (
                await http.post(
                    f"/api/chat/sessions/{sess_hv}/messages",
                    json={"message": "keep checking"},
                    headers=ha,
                )
            ).json()
            assert "tool-call limit" in loop_res["reply"].lower()
            assert len(loop_res["trace"]) == cfg.genie_max_tool_calls
    finally:
        server.stop()
        await engine.dispose()


def test_provider_and_settings_strip_secret_whitespace() -> None:
    from app.genie.providers import OpenAICompatibleProvider

    cfg = Settings(
        app_env=" production \n",
        public_url="https://example.com\r\n",
        session_secret="super-secret\r\n",
        gemini_api_key="test-key-value\n",
        gemini_model="gemini-3.5-flash-lite \n",
    )
    assert cfg.app_env == "production"
    assert cfg.public_url == "https://example.com"
    assert cfg.session_secret == "super-secret"
    assert cfg.gemini_api_key == "test-key-value"
    assert cfg.gemini_model == "gemini-3.5-flash-lite"

    provider = OpenAICompatibleProvider(
        provider_name="gemini",
        api_key="  padded-key\r\n",
        model="gemini-3.5-flash-lite\n",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/\n",
    )
    assert provider.model == "gemini-3.5-flash-lite"
    assert provider._client.api_key == "padded-key"  # noqa: SLF001
    assert str(provider._client.base_url).rstrip("/") == (  # noqa: SLF001
        "https://generativelanguage.googleapis.com/v1beta/openai"
    )


@pytest.mark.asyncio
async def test_llm_rate_limit_and_timeout_handled_on_messages_and_sse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openai import APITimeoutError, RateLimitError

    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = await _make_seeded_engine(tmp_path, name="llm_fail.db")
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    port = _find_free_port()
    public_url = f"http://127.0.0.1:{port}"
    cfg = Settings(
        _env_file=None,
        public_url=public_url,
        allowed_hosts=f"127.0.0.1:{port},127.0.0.1:*,localhost:*",
        allowed_origins=f"{public_url},http://127.0.0.1:*,http://localhost:*",
        twiggy_now=FIXED_NOW_ISO,
    )

    class _RaisingLLM:
        def __init__(self) -> None:
            self.exc: Exception | None = None

        async def complete(
            self, _messages: list[dict[str, Any]], _tools: list[dict[str, Any]]
        ) -> LLMResponse:
            assert self.exc is not None
            raise self.exc

    raising = _RaisingLLM()
    agent = GenieAgent(
        settings=cfg,
        llm=raising,
        token_store=SessionTokenStore(),
        mcp_url=f"{public_url}/mcp",
    )
    app = create_app(settings=cfg, session_factory=factory, genie_agent=agent)

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    server = _LiveServer(app, port)
    server.start()
    try:
        async with httpx.AsyncClient(base_url=public_url, timeout=15.0) as http:
            tok = (
                await http.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]
            hdr = {"Authorization": f"Bearer {tok}"}
            sess_id = (await http.post("/api/chat/sessions", headers=hdr)).json()["session_id"]

            fake_req = httpx.Request("POST", "https://example.invalid/chat/completions")
            fake_resp_429 = httpx.Response(429, request=fake_req)

            # 1. RateLimitError on /messages -> HTTP 429
            raising.exc = RateLimitError("quota hit", response=fake_resp_429, body=None)
            r429 = await http.post(
                f"/api/chat/sessions/{sess_id}/messages",
                json={"message": "hello"},
                headers=hdr,
            )
            assert r429.status_code == 429
            assert "LLM_RATE_LIMITED" in r429.json()["detail"]

            # 2. APITimeoutError on /messages -> HTTP 504
            raising.exc = APITimeoutError(request=fake_req)
            r504 = await http.post(
                f"/api/chat/sessions/{sess_id}/messages",
                json={"message": "hello"},
                headers=hdr,
            )
            assert r504.status_code == 504
            assert "LLM_TIMEOUT" in r504.json()["detail"]

            # 3. RateLimitError on /stream SSE -> clean event: error payload
            raising.exc = RateLimitError("quota hit", response=fake_resp_429, body=None)
            sse_429 = await http.post(
                f"/api/chat/sessions/{sess_id}/stream",
                json={"message": "hello"},
                headers=hdr,
            )
            assert sse_429.status_code == 200
            assert "event: error" in sse_429.text
            assert "LLM_RATE_LIMITED" in sse_429.text

            # 4. APITimeoutError on /stream SSE -> clean event: error payload
            raising.exc = APITimeoutError(request=fake_req)
            sse_504 = await http.post(
                f"/api/chat/sessions/{sess_id}/stream",
                json={"message": "hello"},
                headers=hdr,
            )
            assert sse_504.status_code == 200
            assert "event: error" in sse_504.text
            assert "LLM_TIMEOUT" in sse_504.text
    finally:
        server.stop()
        await engine.dispose()
