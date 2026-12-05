from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.context import current_request_id
from app.errors import AppError, ErrorCode
from app.infra import metrics

logger = logging.getLogger("yubond.api")


def problem_payload(
    *,
    code: str,
    title: str,
    status: int,
    detail: str,
    instance: str,
    errors: list[dict[str, Any]] | None = None,
    engine_version: str | None = None,
    schema_version: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
        "code": code,
        "request_id": current_request_id(),
    }
    if engine_version is not None:
        payload["engine_version"] = engine_version
    if schema_version is not None:
        payload["schema_version"] = schema_version
    if errors:
        payload["errors"] = errors
    return payload


def problem_response(
    *,
    code: str,
    title: str,
    status: int,
    detail: str,
    instance: str,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
    engine_version: str | None = None,
    schema_version: str | None = None,
) -> JSONResponse:
    return JSONResponse(
        content=problem_payload(
            code=code,
            title=title,
            status=status,
            detail=detail,
            instance=instance,
            errors=errors,
            engine_version=engine_version,
            schema_version=schema_version,
        ),
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        metrics.ERRORS.labels(code=exc.code.value).inc()
        settings = request.app.state.container.settings
        return problem_response(
            code=exc.code.value,
            title=exc.title,
            status=exc.status_code,
            detail=exc.detail,
            instance=request.url.path,
            errors=exc.errors,
            headers=exc.headers,
            engine_version=settings.engine_version,
            schema_version=settings.schema_version,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        metrics.ERRORS.labels(code=ErrorCode.VALIDATION_ERROR.value).inc()
        settings = request.app.state.container.settings
        errors = [
            {
                "location": list(error.get("loc", ())),
                "message": error.get("msg", "invalid value"),
                "type": error.get("type", "validation_error"),
            }
            for error in exc.errors()
        ]
        return problem_response(
            code=ErrorCode.VALIDATION_ERROR.value,
            title="Request validation failed",
            status=422,
            detail="The request body or parameters are invalid.",
            instance=request.url.path,
            errors=errors,
            engine_version=settings.engine_version,
            schema_version=settings.schema_version,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.INVALID_REQUEST
        metrics.ERRORS.labels(code=code.value).inc()
        settings = request.app.state.container.settings
        return problem_response(
            code=code.value,
            title="HTTP error",
            status=exc.status_code,
            detail=str(exc.detail),
            instance=request.url.path,
            engine_version=settings.engine_version,
            schema_version=settings.schema_version,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled request error: %s", exc)
        metrics.ERRORS.labels(code=ErrorCode.INTERNAL_ERROR.value).inc()
        settings = request.app.state.container.settings
        return problem_response(
            code=ErrorCode.INTERNAL_ERROR.value,
            title="Internal server error",
            status=500,
            detail="An unexpected error occurred.",
            instance=request.url.path,
            engine_version=settings.engine_version,
            schema_version=settings.schema_version,
        )
