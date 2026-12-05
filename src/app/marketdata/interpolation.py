from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from typing import Protocol

from app.domain.enums import InterpolationMethod
from app.domain.registry import Registry


class InterpolationError(ValueError):
    pass


class Interpolator(Protocol):
    def __call__(
        self,
        target: float,
        xs: Sequence[float],
        ys: Sequence[float],
    ) -> float: ...


def log_linear(
    target: float,
    xs: Sequence[float],
    ys: Sequence[float],
) -> float:
    if len(xs) != len(ys) or len(xs) < 2:
        raise InterpolationError("interpolation needs at least two matching points")
    if target < xs[0] or target > xs[-1]:
        raise InterpolationError("interpolation target is outside the curve")
    if target == xs[-1]:
        return ys[-1]
    index = bisect.bisect_right(xs, target) - 1
    if index < 0:
        index = 0
    if index >= len(xs) - 1:
        index = len(xs) - 2
    x0 = xs[index]
    x1 = xs[index + 1]
    y0 = ys[index]
    y1 = ys[index + 1]
    if target == x0:
        return y0
    weight = (target - x0) / (x1 - x0)
    return y0 + weight * (y1 - y0)


INTERPOLATORS: Registry[Interpolator] = Registry("interpolation")
INTERPOLATORS.register(InterpolationMethod.LOG_LINEAR.value, log_linear)


def interpolate(
    method: InterpolationMethod,
    target: float,
    xs: Sequence[float],
    ys: Sequence[float],
) -> float:
    return INTERPOLATORS.get(method.value)(target, xs, ys)


def exp_interpolate(
    method: InterpolationMethod,
    target: float,
    xs: Sequence[float],
    log_ys: Sequence[float],
) -> float:
    return math.exp(interpolate(method, target, xs, log_ys))
