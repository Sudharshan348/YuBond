from __future__ import annotations

import pytest

from app.errors import AppError, ErrorCode
from app.services.pricing import ConcurrencyGate


def test_gate_returns_busy_when_saturated() -> None:
    gate = ConcurrencyGate(limit=1, timeout=0.01)
    with gate.slot(), pytest.raises(AppError) as exc, gate.slot():
        pass
    assert exc.value.code is ErrorCode.SERVER_BUSY
    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"] == "1"
