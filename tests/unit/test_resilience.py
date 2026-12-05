from __future__ import annotations

import random

import pytest

from app.infra.resilience import (
    CircuitBreaker,
    CircuitOpenError,
    RetryExhaustedError,
    retry_call,
)


def test_retry_with_jitter_and_fake_sleep() -> None:
    attempts = 0
    sleeps: list[float] = []

    def operation() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("temporary")
        return "ok"

    result = retry_call(
        operation,
        attempts=5,
        base_delay=0.01,
        jitter=0.0,
        retry_on=(RuntimeError,),
        sleep=sleeps.append,
        rng=random.Random(1),
    )
    assert result == "ok"
    assert attempts == 3
    assert sleeps == [0.01, 0.02]


def test_retry_exhausted() -> None:
    with pytest.raises(RetryExhaustedError):
        retry_call(
            lambda: (_ for _ in ()).throw(RuntimeError("always")),
            attempts=2,
            jitter=0.0,
            retry_on=(RuntimeError,),
            sleep=lambda _: None,
        )


def test_circuit_breaker_transitions() -> None:
    now = [0.0]
    breaker = CircuitBreaker(
        failure_threshold=2,
        recovery_timeout=5.0,
        clock=lambda: now[0],
    )

    def fail() -> None:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        breaker.call(fail)
    assert breaker.state.value == "closed"
    with pytest.raises(RuntimeError):
        breaker.call(fail)
    assert breaker.state.value == "open"
    with pytest.raises(CircuitOpenError):
        breaker.call(lambda: "ok")

    now[0] = 5.0
    assert breaker.state.value == "half_open"
    assert breaker.call(lambda: "ok") == "ok"
    assert breaker.state.value == "closed"
