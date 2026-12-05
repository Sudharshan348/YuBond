from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import install_error_handlers
from app.api.health import router as system_router
from app.api.middleware import install_middleware
from app.api.routes import router as v1_router
from app.config import Settings, get_settings
from app.container import Container
from app.infra.clock import Clock


def create_app(settings: Settings | None = None, clock: Clock | None = None) -> FastAPI:
    resolved = settings or get_settings()
    container = Container.build(resolved, clock)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        container.initialize()
        try:
            yield
        finally:
            container.close()

    application = FastAPI(
        title="YuBond Pricing Engine",
        version=resolved.engine_version,
        description="Deterministic bond pricing, risk, and elasticity service.",
        lifespan=lifespan,
    )
    application.state.settings = resolved
    application.state.container = container

    install_middleware(application)
    install_error_handlers(application)
    application.include_router(system_router)
    application.include_router(v1_router)

    @application.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {
            "service": "YuBond",
            "version": resolved.engine_version,
            "docs": "/docs",
        }

    return application


app = create_app()
