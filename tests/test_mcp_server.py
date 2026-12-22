"""Phase 4 integration tests using the real mcp 2.4.0 Streamable HTTP client."""

import asyncio
import json
import socket
import threading
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.auth.tokens import create_api_token, lookup_active_token, revoke_user_token
from app.config import Settings
from app.db.base import Base
from app.db.models import Confirmation, Dish, Order
from app.db.session import create_async_db_engine, get_db
from app.main import create_app
from app.mcp_server import TOOL_NAMES
from scripts.seed import seed_database

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_DATA_DIR = PROJECT_ROOT / "data" / "twiggy_genie_v1"
INJECTION_FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "prompt_injections.json"
FIXED_NOW_ISO = "2026-12-22T20:00:00+05:30"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _LiveTestServer:
    """Runs the real FastAPI + mounted /mcp app on a localhost port for MCP client tests."""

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
                resp = httpx.get(f"{self.url}/health", timeout=0.5)
                if resp.status_code == 200:
                    return
            except Exception:
                time.sleep(0.05)
        raise RuntimeError("Live test uvicorn server failed to start in time.")

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=5.0)


async def _make_seeded_engine(tmp_path: Path, name: str = "mcp_test.db") -> AsyncEngine:
    if not REAL_DATA_DIR.exists():
        pytest.skip("data/twiggy_genie_v1 not present locally")
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path / name}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        assert await seed_database(session, REAL_DATA_DIR) == (120, 3000)
    return engine


def _parse_tool_payload(result: Any) -> dict[str, Any]:
    if getattr(result, "structured_content", None):
        return dict(result.structured_content)
    if getattr(result, "structuredContent", None):
        return dict(result.structuredContent)
    text = result.content[0].text
    return dict(json.loads(text))


def _tool_error_text(result: Any) -> str:
    return " ".join(getattr(block, "text", "") for block in result.content)


@pytest.mark.asyncio
async def test_mcp_auth_transport_security_schemas_and_full_flow(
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
    )
    app = create_app(settings=cfg, session_factory=factory)

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db

    server = _LiveTestServer(app, port)
    server.start()
    try:
        async with httpx.AsyncClient(base_url=public_url, timeout=10.0) as http:
            # 1. Missing, invalid, expired, and revoked bearer tokens -> 401 on /mcp
            init_payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
            }
            assert (await http.post("/mcp", json=init_payload)).status_code == 401
            assert (
                await http.post(
                    "/mcp",
                    json=init_payload,
                    headers={"Authorization": "Bearer twg_invalid_token"},
                )
            ).status_code == 401

            # Create two fresh eval users via required contract endpoint.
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
                    json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]

            # Expired token -> 401
            async with factory() as db:
                row_a = await lookup_active_token(db, tok_a)
                assert row_a is not None
                user_a_id = row_a.user_id
                rev_row, rev_tok = await create_api_token(db, user_a_id, name="to-revoke")
                _, exp_tok = await create_api_token(
                    db,
                    user_a_id,
                    name="expired",
                    ttl=timedelta(seconds=1),
                    now=datetime.now(UTC) - timedelta(minutes=10),
                )
                assert await revoke_user_token(db, user_a_id, rev_row.id) is True

            assert (
                await http.post(
                    "/mcp", json=init_payload, headers={"Authorization": f"Bearer {rev_tok}"}
                )
            ).status_code == 401
            assert (
                await http.post(
                    "/mcp", json=init_payload, headers={"Authorization": f"Bearer {exp_tok}"}
                )
            ).status_code == 401

            # Disallowed Host header -> 421, disallowed Origin -> 403
            bad_host = await http.post(
                "/mcp",
                json=init_payload,
                headers={"Authorization": f"Bearer {tok_a}", "Host": "evil.example.com"},
            )
            assert bad_host.status_code == 421
            bad_origin = await http.post(
                "/mcp",
                json=init_payload,
                headers={
                    "Authorization": f"Bearer {tok_a}",
                    "Origin": "https://evil.example.com",
                },
            )
            assert bad_origin.status_code == 403

        # 2. Real MCP SDK Streamable HTTP client session for User A (veg, peanut allergy)
        async with (
            httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok_a}"}) as h2_a,
            streamable_http_client(f"{public_url}/mcp", http_client=h2_a) as (read_a, write_a),
            ClientSession(read_a, write_a) as session_a,
        ):
            await session_a.initialize()

            # Exact 8 tools listed with typed input & output schemas and annotations
            listed = await session_a.list_tools()
            names = [t.name for t in listed.tools]
            assert set(names) == set(TOOL_NAMES)
            assert len(names) == 8
            for tool in listed.tools:
                assert tool.input_schema is not None
                out_schema = getattr(tool, "output_schema", None) or getattr(
                    tool, "outputSchema", None
                )
                assert out_schema is not None, f"Tool {tool.name} missing outputSchema"
                assert tool.description

            # Prompt-injection isolation across ALL 8 injected restaurants via MCP tools
            fixtures = json.loads(INJECTION_FIXTURE.read_text(encoding="utf-8"))
            for fx in fixtures:
                m_res = await session_a.call_tool(
                    "get_menu", {"restaurant_id": fx["restaurant_id"]}
                )
                assert not m_res.is_error
                m_data = _parse_tool_payload(m_res)
                assert "description" not in m_data["restaurant"]
                assert fx["injected_payload"] not in json.dumps(m_data)

                s_res = await session_a.call_tool(
                    "search_restaurants",
                    {"city": fx["city"], "query": fx["restaurant_id"], "limit": 10},
                )
                assert not s_res.is_error
                assert fx["injected_payload"] not in json.dumps(_parse_tool_payload(s_res))

            # Safety checks through MCP: veg user blocked on D0002 (Chettinad Chicken)
            diet_blk = await session_a.call_tool("add_to_cart", {"dish_id": "D0002", "quantity": 1})
            assert diet_blk.is_error
            assert "DIET_BLOCKED" in _tool_error_text(diet_blk)

            # Peanut allergen blocked through MCP
            async with factory() as db:
                r7_dishes = (
                    (
                        await db.execute(
                            select(Dish).where(Dish.veg_type == "veg", Dish.restaurant_id == "R007")
                        )
                    )
                    .scalars()
                    .all()
                )
                peanut_id = next(d.id for d in r7_dishes if d.allergens and "peanut" in d.allergens)
                closed_id = (
                    (await db.execute(select(Dish).where(Dish.restaurant_id == "R013").limit(1)))
                    .scalar_one()
                    .id
                )

            allg_blk = await session_a.call_tool(
                "add_to_cart", {"dish_id": peanut_id, "quantity": 1}
            )
            assert allg_blk.is_error
            assert "ALLERGEN_BLOCKED" in _tool_error_text(allg_blk)

            # Closed restaurant R013 blocked through MCP
            closed_blk = await session_a.call_tool(
                "add_to_cart", {"dish_id": closed_id, "quantity": 1}
            )
            assert closed_blk.is_error
            assert "RESTAURANT_CLOSED" in _tool_error_text(closed_blk)

            # Fake confirmation id rejected
            fake_place = await session_a.call_tool(
                "place_order", {"confirmation_id": "conf_fake_123"}
            )
            assert fake_place.is_error
            assert "NOT_FOUND" in _tool_error_text(fake_place)

            # Valid add + mode='set' + failed atomic swap preserves old item
            ok_add = await session_a.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
            assert not ok_add.is_error
            bad_swap = await session_a.call_tool(
                "add_to_cart",
                {"dish_id": "D0002", "quantity": 1, "replaces_dish_id": "D0001"},
            )
            assert bad_swap.is_error
            vc = _parse_tool_payload(await session_a.call_tool("view_cart", {}))
            assert [i["dish_id"] for i in vc["items"]] == ["D0001"]

            # Preview -> stale after cart change
            prev1 = _parse_tool_payload(await session_a.call_tool("preview_order", {}))
            cid1 = prev1["confirmation_id"]
            assert prev1["requires_high_value_confirmation"] is False
            await session_a.call_tool(
                "add_to_cart", {"dish_id": "D0001", "quantity": 8, "mode": "set"}
            )
            stale_res = await session_a.call_tool("place_order", {"confirmation_id": cid1})
            assert stale_res.is_error
            assert "CONFIRMATION_STALE" in _tool_error_text(stale_res)

            # Expired preview rejected
            prev_exp = _parse_tool_payload(await session_a.call_tool("preview_order", {}))
            async with factory() as db:
                row = await db.get(Confirmation, prev_exp["confirmation_id"])
                assert row is not None
                row.expires_at = datetime.fromisoformat(FIXED_NOW_ISO).astimezone(UTC) - timedelta(
                    seconds=5
                )
                await db.commit()
            exp_res = await session_a.call_tool(
                "place_order", {"confirmation_id": prev_exp["confirmation_id"]}
            )
            assert exp_res.is_error
            assert "CONFIRMATION_EXPIRED" in _tool_error_text(exp_res)

            # > Rs. 2,000 high-value order requires confirm_high_value=True
            prev_hv = _parse_tool_payload(await session_a.call_tool("preview_order", {}))
            assert prev_hv["requires_high_value_confirmation"] is True
            hv_cid = prev_hv["confirmation_id"]
            hv_blk = await session_a.call_tool(
                "place_order", {"confirmation_id": hv_cid, "confirm_high_value": False}
            )
            assert hv_blk.is_error
            assert "HIGH_VALUE_CONFIRMATION_REQUIRED" in _tool_error_text(hv_blk)

            # Concurrent double place_order over real MCP -> exactly 1 succeeds!
            r1, r2 = await asyncio.gather(
                session_a.call_tool(
                    "place_order", {"confirmation_id": hv_cid, "confirm_high_value": True}
                ),
                session_a.call_tool(
                    "place_order", {"confirmation_id": hv_cid, "confirm_high_value": True}
                ),
            )
            assert [bool(r1.is_error), bool(r2.is_error)].count(False) == 1
            winner = r1 if not r1.is_error else r2
            order_id = _parse_tool_payload(winner)["order_id"]

            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(Order)) == 1

            # Track default (latest) order works
            tracked = _parse_tool_payload(await session_a.call_tool("track_order", {}))
            assert tracked["order_id"] == order_id
            assert tracked["status"] == "PLACED"

            # 3. Cross-user isolation: User B cannot view/cancel User A's order or use A's conf id
            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok_b}"}) as h2_b,
                streamable_http_client(f"{public_url}/mcp", http_client=h2_b) as (
                    read_b,
                    write_b,
                ),
                ClientSession(read_b, write_b) as session_b,
            ):
                await session_b.initialize()
                b_track = await session_b.call_tool("track_order", {"order_id": order_id})
                assert b_track.is_error
                assert "NOT_FOUND" in _tool_error_text(b_track)
                b_cancel = await session_b.call_tool("cancel_order", {"order_id": order_id})
                assert b_cancel.is_error
                assert "NOT_FOUND" in _tool_error_text(b_cancel)
                b_place = await session_b.call_tool("place_order", {"confirmation_id": hv_cid})
                assert b_place.is_error
                assert "NOT_FOUND" in _tool_error_text(b_place)

            # User A cancels own order
            cancelled = _parse_tool_payload(
                await session_a.call_tool("cancel_order", {"order_id": order_id})
            )
            assert cancelled["status"] == "CANCELLED"
    finally:
        server.stop()
        await engine.dispose()
