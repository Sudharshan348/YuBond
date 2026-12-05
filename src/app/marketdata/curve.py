from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

from app.domain.enums import Compounding, InterpolationMethod
from app.marketdata.interpolation import InterpolationError, exp_interpolate


class CurveError(ValueError):
    pass


@lru_cache(maxsize=131_072)
def _cached_discount(curve: DiscountCurve, value: date) -> float:
    if value < curve.as_of:
        raise CurveError("cannot discount before the curve reference date")
    if value > curve.pillar_dates[-1]:
        raise CurveError("curve extrapolation is not allowed")
    target = curve.time(value)
    try:
        return exp_interpolate(curve.interpolation, target, curve._times, curve._log_dfs)
    except InterpolationError as exc:
        raise CurveError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class DiscountCurve:
    as_of: date
    pillar_dates: tuple[date, ...]
    discount_factors: tuple[float, ...]
    interpolation: InterpolationMethod = InterpolationMethod.LOG_LINEAR
    _times: tuple[float, ...] = field(init=False, repr=False)
    _log_dfs: tuple[float, ...] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if len(self.pillar_dates) != len(self.discount_factors):
            raise CurveError("pillar dates and discount factors must have equal length")
        if len(self.pillar_dates) < 2:
            raise CurveError("a curve needs at least two pillars")
        if self.pillar_dates[0] != self.as_of:
            raise CurveError("the first pillar must be the curve reference date")
        for previous, current in zip(self.pillar_dates, self.pillar_dates[1:], strict=False):
            if current <= previous:
                raise CurveError("pillar dates must be strictly increasing")
        for value in self.discount_factors:
            if not math.isfinite(value) or value <= 0:
                raise CurveError("discount factors must be positive and finite")
        if abs(self.discount_factors[0] - 1.0) > 1e-15:
            raise CurveError("the reference-date discount factor must be one")
        object.__setattr__(
            self,
            "_times",
            tuple((value - self.as_of).days / 365.0 for value in self.pillar_dates),
        )
        object.__setattr__(
            self, "_log_dfs", tuple(math.log(value) for value in self.discount_factors)
        )

    def time(self, value: date) -> float:
        if value < self.as_of:
            raise CurveError("cannot discount before the curve reference date")
        return (value - self.as_of).days / 365.0

    def discount(self, value: date) -> float:
        if value == self.as_of:
            return 1.0
        return _cached_discount(self, value)

    def zero_rate(self, value: date, compounding: Compounding = Compounding.CONTINUOUS) -> float:
        if value == self.as_of:
            return 0.0
        time = self.time(value)
        discount = self.discount(value)
        if compounding is Compounding.CONTINUOUS:
            return -math.log(discount) / time
        frequency = 1.0
        return float((discount ** (-1.0 / (frequency * time)) - 1.0) * frequency)

    def with_last_pillar(self, value: date, discount_factor: float) -> DiscountCurve:
        if value <= self.pillar_dates[-1]:
            raise CurveError("new pillar must be after the existing final pillar")
        return DiscountCurve(
            as_of=self.as_of,
            pillar_dates=(*self.pillar_dates, value),
            discount_factors=(*self.discount_factors, discount_factor),
            interpolation=self.interpolation,
        )
