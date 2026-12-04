from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    engine_version: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    engine_version: str
    detail: str | None = None


class VersionResponse(BaseModel):
    engine_version: str
    schema_version: str
    app_name: str
