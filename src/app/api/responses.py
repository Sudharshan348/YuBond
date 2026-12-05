from __future__ import annotations

from typing import Any

from fastapi import Response

from app.infra.canonical import canonical_json


def canonical_response(payload: Any, status_code: int = 200) -> Response:
    return Response(
        content=canonical_json(payload),
        status_code=status_code,
        media_type="application/json",
    )


def stored_response(body: str, status_code: int) -> Response:
    return Response(
        content=body,
        status_code=status_code,
        media_type="application/json",
    )
