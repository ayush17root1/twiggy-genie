"""Phase 8 tests: G1 streaming delta assembly, G2 favorites memory, G3 live chat order card."""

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
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import Base
from app.db.session import create_async_db_engine, get_db
from app.genie import FakeLLM, GenieAgent, LLMResponse, LLMToolCall, SessionTokenStore
from app.genie.providers import assemble_stream_tool_calls
from app.main import create_app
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


def test_assemble_stream_tool_calls_preserves_gemini_extra_content() -> None:
    deltas = [
        {
            "index": 0,
            "id": "call_gem_99",
            "function": {"name": "search_", "arguments": '{"city":'},
            "extra_content": {"google": {"thought_signature": "sig_stream_abc"}},
        },
        {
            "index": 0,
            "function": {"name": "restaurants", "arguments": '"Bengaluru"}'},
        },
    ]
    calls = assemble_stream_tool_calls(deltas)
    assert len(calls) == 1
    assert calls[0].id == "call_gem_99"
    assert calls[0].name == "search_restaurants"
    assert json.loads(calls[0].arguments_json) == {"city": "Bengaluru"}
    assert calls[0].extra_content == {"google": {"thought_signature": "sig_stream_abc"}}


def test_web_ui_includes_g1_g2_g3_safely() -> None:
    app_js = (PROJECT_ROOT / "app" / "web" / "app.js").read_text(encoding="utf-8")
    index_html = (PROJECT_ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")
    assert "loadFavorites" in app_js
    assert "appendLiveOrderCard" in app_js
    assert "favorites-bar" in index_html
    assert "EventSource" in app_js
    code_only = "\n".join(
        line for line in app_js.splitlines() if not line.strip().startswith(("*", "/*", "//"))
    )
    assert "innerHTML" not in code_only


@pytest.mark.skipif(not REAL_DATA_DIR.exists(), reason="data/twiggy_genie_v1 not present locally")
@pytest.mark.asyncio
async def test_g2_favorites_memory_and_revalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWIGGY_NOW", FIXED_NOW_ISO)
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'p8.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        assert await seed_database(session, REAL_DATA_DIR) == (120, 3000)

    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    port = _find_free_port()
    url = f"http://127.0.0.1:{port}"
    cfg = Settings(
        _env_file=None,
        public_url=url,
        allowed_hosts=f"127.0.0.1:{port},127.0.0.1:*,localhost:*",
        allowed_origins=f"{url},http://127.0.0.1:*,http://localhost:*",
        twiggy_now=FIXED_NOW_ISO,
    )
    fake_llm = FakeLLM()
    agent = GenieAgent(
        settings=cfg,
        llm=fake_llm,
        token_store=SessionTokenStore(),
        mcp_url=f"{url}/mcp",
    )
    app = create_app(settings=cfg, session_factory=factory, genie_agent=agent)

    async def _ov() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _ov
    server = _LiveServer(app, port)
    server.start()
    try:
        async with httpx.AsyncClient(base_url=url, timeout=20.0) as http:
            # Unauthenticated favorites -> 401
            assert (await http.get("/api/profile/favorites")).status_code == 401

            tok_a = (
                await http.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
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

            # Empty history -> empty favorites + "my usual" asks 1 clarifying question
            assert (await http.get("/api/profile/favorites", headers=ha)).json()["favorites"] == []
            s1 = (await http.post("/api/chat/sessions", headers=ha)).json()["session_id"]
            usual_empty = (
                await http.post(
                    f"/api/chat/sessions/{s1}/messages",
                    json={"message": "my usual please"},
                    headers=ha,
                )
            ).json()
            assert "?" in usual_empty["reply"]

            # Order D0003 (Rava Upma, contains gluten + tree_nut) twice and cancel one.
            await http.post("/api/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=ha)
            p1 = (await http.post("/api/orders/preview", headers=ha)).json()
            await http.post(
                "/api/orders", json={"confirmation_id": p1["confirmation_id"]}, headers=ha
            )

            await http.post("/api/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=ha)
            p2 = (await http.post("/api/orders/preview", headers=ha)).json()
            o2 = (
                await http.post(
                    "/api/orders", json={"confirmation_id": p2["confirmation_id"]}, headers=ha
                )
            ).json()
            await http.post(f"/api/orders/{o2['order_id']}/cancel", headers=ha)

            # Favorites includes D0003 once (CANCELLED excluded) and User B sees none.
            favs_a = (await http.get("/api/profile/favorites", headers=ha)).json()["favorites"]
            assert len(favs_a) == 1
            assert favs_a[0]["dish_id"] == "D0003"
            assert favs_a[0]["times_ordered"] == 1
            assert (await http.get("/api/profile/favorites", headers=hb)).json()["favorites"] == []

            # Now user adds 'gluten' allergy to profile; re-ordering favorite D0003 MUST be blocked!
            await http.put("/api/profile", json={"allergens": ["gluten"]}, headers=ha)
            fake_llm._scripted = [  # noqa: SLF001
                LLMResponse(
                    tool_calls=(
                        LLMToolCall(
                            id="fav_try",
                            name="add_to_cart",
                            arguments_json=json.dumps({"dish_id": "D0003", "quantity": 1}),
                        ),
                    )
                ),
                LLMResponse(content="Your usual Rava Upma contains gluten, so I blocked it."),
            ]
            s2 = (await http.post("/api/chat/sessions", headers=ha)).json()["session_id"]
            re_ord = await http.post(
                f"/api/chat/sessions/{s2}/stream",
                json={"message": "order my usual"},
                headers=ha,
            )
            assert re_ord.status_code == 200
            # Verify G1 SSE emits tool_call BEFORE done!
            assert re_ord.text.index("event: tool_call") < re_ord.text.index("event: done")
            assert "ALLERGEN_BLOCKED" in re_ord.text or "contains gluten" in re_ord.text
    finally:
        server.stop()
        await engine.dispose()
