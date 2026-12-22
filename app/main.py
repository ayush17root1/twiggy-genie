"""FastAPI application entrypoint for Twiggy + Genie."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.commerce import router as commerce_router
from app.commerce.errors import CommerceError


def create_app() -> FastAPI:
    app = FastAPI(
        title="Twiggy + Genie API",
        version="0.1.0",
        description="Twiggy food delivery Commerce API, MCP server, and Genie agent.",
    )

    @app.exception_handler(CommerceError)
    async def commerce_error_handler(_request: Request, exc: CommerceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message},
                "detail": exc.to_detail(),
            },
        )

    app.include_router(auth_router)
    app.include_router(commerce_router)
    return app


app = create_app()
