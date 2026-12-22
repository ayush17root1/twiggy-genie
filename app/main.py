"""FastAPI application entrypoint serving REST API, /mcp, and (Phase 6) Genie web UI."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.auth import router as auth_router
from app.api.commerce import router as commerce_router
from app.commerce.errors import CommerceError
from app.config import Settings, get_settings
from app.mcp_server.server import create_mcp_server

logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: Settings | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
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

    @app.exception_handler(CommerceError)
    async def commerce_error_handler(_request: Request, exc: CommerceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message},
                "detail": exc.to_detail(),
            },
        )

    # Register all REST routes BEFORE mounting the MCP ASGI app at "/".
    app.include_router(auth_router)
    app.include_router(commerce_router)
    app.mount("/", mcp_app)
    return app


app = create_app()
