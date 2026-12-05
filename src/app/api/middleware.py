from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from app.api.context import set_request_id
from app.infra import metrics

REQUEST_ID_HEADER = "X-Request-ID"


def install_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER)
        request_id = incoming[:128] if incoming else uuid.uuid4().hex
        set_request_id(request_id)
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            metrics.HTTP_REQUESTS.labels(
                method=request.method,
                path=request.url.path,
                status=str(status),
            ).inc()
            metrics.HTTP_LATENCY.labels(
                method=request.method,
                path=request.url.path,
            ).observe(time.perf_counter() - started)
            set_request_id(None)
