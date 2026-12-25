"""FastAPI application entrypoint serving REST API, /mcp, and (Phase 6) Genie web UI."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.auth import router as auth_router
from app.api.commerce import router as commerce_router
from app.api.genie import router as genie_router
from app.api.groups import router as groups_router
from app.api.jankari import router as jankari_router
from app.api.voice import router as voice_router
from app.commerce.errors import CommerceError
from app.config import Settings, get_settings
from app.genie.agent import GenieAgent
from app.mcp_server.server import create_mcp_server

WEB_DIR = Path(__file__).resolve().parent / "web"
logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: Settings | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    genie_agent: GenieAgent | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    mcp_server, mcp_app = create_mcp_server(settings=cfg, session_factory=session_factory)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if cfg.is_production and cfg.twiggy_now:
            logger.warning(
                "TWIGGY_NOW is set in production (%s). Unset it so real IST hours apply.",
                cfg.twiggy_now,
            )
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(
        title="Twiggy + Genie API",
        version="0.1.0",
        description="Twiggy food delivery Commerce API, MCP server, and Genie agent.",
        lifespan=lifespan,
    )
    app.state.mcp_server = mcp_server
    app.state.settings = cfg
    if genie_agent is not None:
        app.state.genie_agent = genie_agent

    @app.exception_handler(CommerceError)
    async def commerce_error_handler(_request: Request, exc: CommerceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message},
                "detail": exc.to_detail(),
            },
        )

    # Register all REST routes and web assets BEFORE mounting the MCP ASGI app at "/".
    app.include_router(auth_router)
    app.include_router(commerce_router)
    app.include_router(genie_router)
    app.include_router(groups_router)
    app.include_router(jankari_router)
    app.include_router(voice_router)

    @app.get("/", include_in_schema=False)
    async def web_index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/group/{share_token}", include_in_schema=False)
    async def web_group_guest(share_token: str) -> FileResponse:
        return FileResponse(WEB_DIR / "group.html")

    if not cfg.is_production:

        @app.get("/dev/chef", include_in_schema=False)
        async def dev_chef_preview() -> FileResponse:
            return FileResponse(WEB_DIR / "dev_chef.html")

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    app.mount("/", mcp_app)
    return app


app = create_app()
