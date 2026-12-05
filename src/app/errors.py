from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_REQUEST = "INVALID_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    SNAPSHOT_NOT_FOUND = "SNAPSHOT_NOT_FOUND"
    SNAPSHOT_CORRUPT = "SNAPSHOT_CORRUPT"
    SNAPSHOT_STALE = "SNAPSHOT_STALE"
    FUTURE_TIMESTAMP = "FUTURE_TIMESTAMP"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    BATCH_TOO_LARGE = "BATCH_TOO_LARGE"
    SERVER_BUSY = "SERVER_BUSY"
    UNAUTHORIZED = "UNAUTHORIZED"
    CURVE_ERROR = "CURVE_ERROR"
    PRICING_ERROR = "PRICING_ERROR"
    YIELD_ERROR = "YIELD_ERROR"
    ELASTICITY_INSUFFICIENT_DATA = "ELASTICITY_INSUFFICIENT_DATA"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    DATABASE_UNAVAILABLE = "DATABASE_UNAVAILABLE"


class AppError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        status_code: int,
        title: str,
        detail: str,
        *,
        errors: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.errors = errors or []
        self.headers = headers or {}
