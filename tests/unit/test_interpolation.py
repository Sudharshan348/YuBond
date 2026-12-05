from __future__ import annotations

import math

import pytest

from app.domain.enums import InterpolationMethod
from app.domain.registry import RegistryError
from app.marketdata.interpolation import (
    INTERPOLATORS,
    InterpolationError,
    exp_interpolate,
    interpolate,
    log_linear,
)


def test_log_linear_basic() -> None:
    xs = (0.0, 1.0, 2.0)
    ys = (0.0, 2.0, 0.0)
    assert log_linear(0.0, xs, ys) == 0.0
    assert log_linear(0.5, xs, ys) == 1.0
    assert log_linear(1.0, xs, ys) == 2.0
    assert log_linear(1.5, xs, ys) == 1.0
    assert log_linear(2.0, xs, ys) == 0.0


def test_log_linear_validation() -> None:
    with pytest.raises(InterpolationError):
        log_linear(-0.1, (0.0, 1.0), (0.0, 1.0))
    with pytest.raises(InterpolationError):
        log_linear(0.5, (0.0,), (0.0,))
    with pytest.raises(InterpolationError):
        log_linear(0.5, (0.0, 1.0), (0.0,))


def test_interpolation_registry_and_exp() -> None:
    assert interpolate(InterpolationMethod.LOG_LINEAR, 0.5, (0.0, 1.0), (0.0, 2.0)) == 1.0
    assert exp_interpolate(
        InterpolationMethod.LOG_LINEAR, 0.5, (0.0, 1.0), (0.0, math.log(2.0))
    ) == pytest.approx(math.sqrt(2.0))
    with pytest.raises(RegistryError):
        INTERPOLATORS.get("missing")
