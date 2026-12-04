from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.schemas import HealthResponse, ReadinessResponse, VersionResponse
from app.config import Settings

router = APIRouter(tags=["system"])


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


@router.get("/healthz", response_model=HealthResponse)
def healthz(request: Request) -> HealthResponse:
    settings = _settings(request)
    return HealthResponse(engine_version=settings.engine_version)


@router.get("/readyz", response_model=ReadinessResponse)
def readyz(request: Request, response: Response) -> ReadinessResponse:
    settings = _settings(request)
    if settings.ensure_storage_writable():
        return ReadinessResponse(
            status="ready",
            engine_version=settings.engine_version,
        )
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="not_ready",
        engine_version=settings.engine_version,
        detail="data directory is not writable",
    )


@router.get("/version", response_model=VersionResponse)
def version(request: Request) -> VersionResponse:
    settings = _settings(request)
    return VersionResponse(
        engine_version=settings.engine_version,
        schema_version=settings.schema_version,
        app_name=settings.app_name,
    )
