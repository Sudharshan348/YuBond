from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.errors import AppError, ErrorCode
from app.infra.clock import FixedClock
from app.infra.db import SQLiteDatabase
from app.infra.repositories import SQLiteIdempotencyRepository
from app.services.idempotency import IdempotencyService


def _service(tmp_path: Path) -> IdempotencyService:
    database = SQLiteDatabase(tmp_path / "idempotency.sqlite3")
    database.initialize()
    return IdempotencyService(
        SQLiteIdempotencyRepository(database),
        FixedClock(datetime(2024, 1, 16, tzinfo=UTC)),
    )


def test_replay_and_conflict(tmp_path: Path) -> None:
    service = _service(tmp_path)
    calls = 0

    def operation() -> tuple[int, dict[str, object]]:
        nonlocal calls
        calls += 1
        return 200, {"value": calls}

    first = service.execute("key", "/v1/price", "hash-a", operation)
    second = service.execute("key", "/v1/price", "hash-a", operation)
    assert first == (200, '{"value":1}', False)
    assert second == (200, '{"value":1}', True)
    assert calls == 1
    with pytest.raises(AppError) as exc:
        service.execute("key", "/v1/price", "hash-b", operation)
    assert exc.value.code is ErrorCode.IDEMPOTENCY_CONFLICT


def test_no_key_always_executes(tmp_path: Path) -> None:
    service = _service(tmp_path)
    calls = 0

    def operation() -> tuple[int, dict[str, object]]:
        nonlocal calls
        calls += 1
        return 200, {"value": calls}

    assert service.execute(None, "/v1/price", "hash", operation)[2] is False
    assert service.execute(None, "/v1/price", "hash", operation)[2] is False
    assert calls == 2


def test_concurrent_duplicate_keys_execute_once(tmp_path: Path) -> None:
    service = _service(tmp_path)
    counter = 0
    lock = threading.Lock()

    def operation() -> tuple[int, dict[str, object]]:
        nonlocal counter
        with lock:
            counter += 1
        time.sleep(0.05)
        return 200, {"counter": counter}

    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [
            executor.submit(service.execute, "same", "/v1/price", "hash", operation)
            for _ in range(8)
        ]
        results = [future.result() for future in futures]
    assert counter == 1
    assert all(result[1] == results[0][1] for result in results)
    assert sum(1 for result in results if not result[2]) == 1
