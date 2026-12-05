from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TypeVar

from app.errors import AppError, ErrorCode
from app.infra.canonical import canonical_json
from app.infra.clock import Clock
from app.infra.repositories import IdempotencyRecord, IdempotencyRepository

T = TypeVar("T")


class KeyedLocks:
    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    def get(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())


class IdempotencyService:
    def __init__(self, repository: IdempotencyRepository, clock: Clock) -> None:
        self._repository = repository
        self._clock = clock
        self._locks = KeyedLocks()

    def execute(
        self,
        key: str | None,
        endpoint: str,
        request_hash: str,
        operation: Callable[[], tuple[int, dict[str, object]]],
    ) -> tuple[int, str, bool]:
        if key is None:
            status, payload = operation()
            return status, canonical_json(payload), False
        lock = self._locks.get(key)
        with lock:
            existing = self._repository.get(key)
            if existing is not None:
                if existing.endpoint != endpoint or existing.request_hash != request_hash:
                    raise AppError(
                        ErrorCode.IDEMPOTENCY_CONFLICT,
                        409,
                        "Idempotency key conflict",
                        "This Idempotency-Key was already used for a different request.",
                    )
                return existing.status_code, existing.response_json, True
            status, payload = operation()
            response_json = canonical_json(payload)
            self._repository.save(
                IdempotencyRecord(
                    key=key,
                    endpoint=endpoint,
                    request_hash=request_hash,
                    status_code=status,
                    response_json=response_json,
                    created_at=self._clock.now(),
                )
            )
            return status, response_json, False
