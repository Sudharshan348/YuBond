from __future__ import annotations

from fastapi import APIRouter, Request, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.context import current_request_id
from app.api.schemas import HealthResponse, ReadinessResponse, VersionResponse
from app.container import Container

router = APIRouter(tags=["system"])


def _container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


@router.get("/healthz", response_model=HealthResponse)
def healthz(request: Request) -> HealthResponse:
    container = _container(request)
    return HealthResponse(
        engine_version=container.settings.engine_version,
        request_id=current_request_id(),
    )


@router.get("/readyz", response_model=ReadinessResponse)
def readyz(request: Request, response: Response) -> ReadinessResponse:
    container = _container(request)
    database_ready = container.database.health()
    storage_ready = container.settings.ensure_storage_writable()
    ready = database_ready and storage_ready
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    detail = None
    if not ready:
        reasons = []
        if not database_ready:
            reasons.append("database unavailable")
        if not storage_ready:
            reasons.append("data directory not writable")
        detail = "; ".join(reasons)
    return ReadinessResponse(
        status="ready" if ready else "not_ready",
        engine_version=container.settings.engine_version,
        request_id=current_request_id(),
        detail=detail,
    )


@router.get("/version", response_model=VersionResponse)
def version(request: Request) -> VersionResponse:
    container = _container(request)
    return VersionResponse(
        engine_version=container.settings.engine_version,
        schema_version=container.settings.schema_version,
        app_name=container.settings.app_name,
        request_id=current_request_id(),
    )


@router.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
