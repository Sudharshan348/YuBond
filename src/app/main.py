from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as system_router
from app.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        resolved.prepare_directories()
        yield

    application = FastAPI(
        title="YuBond Pricing Engine",
        version=resolved.engine_version,
        description="Deterministic bond pricing, risk, and elasticity service.",
        lifespan=lifespan,
    )
    application.state.settings = resolved

    @application.middleware("http")
    async def request_id_header(request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        request_id = request.headers.get("X-Request-ID")
        if request_id:
            response.headers["X-Request-ID"] = request_id
        return response

    application.include_router(system_router)

    @application.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {
            "service": "YuBond",
            "version": resolved.engine_version,
            "docs": "/docs",
        }

    return application


app = create_app()
