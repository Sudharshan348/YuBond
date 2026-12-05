from __future__ import annotations

import secrets
from typing import Annotated, cast

from fastapi import Header, Request

from app.api.context import current_request_id
from app.container import Container
from app.errors import AppError, ErrorCode


def get_container(request: Request) -> Container:
    return cast(Container, request.app.state.container)


def require_api_key(request: Request) -> None:
    container = get_container(request)
    configured = container.settings.api_key
    if configured is None:
        return
    provided = request.headers.get("X-API-Key")
    if provided is None or not secrets.compare_digest(provided, configured):
        raise AppError(
            ErrorCode.UNAUTHORIZED,
            401,
            "Unauthorized",
            "A valid X-API-Key header is required.",
        )


def idempotency_key(
    value: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> str | None:
    if value is None:
        return None
    if not value.strip():
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            422,
            "Invalid idempotency key",
            "Idempotency-Key must not be empty.",
        )
    if len(value) > 200:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            422,
            "Invalid idempotency key",
            "Idempotency-Key is too long.",
        )
    return value


def request_identifier() -> str:
    value = current_request_id()
    return value or "unknown"
