from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from scipy.optimize import brentq

from app.domain.day_count import get_day_count
from app.domain.enums import Compounding, DayCountConvention, Frequency


class YieldError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class YieldConvention:
    compounding: Compounding = Compounding.COMPOUNDED
    frequency: Frequency | None = None
    day_count: DayCountConvention = DayCountConvention.ACT_365F


@dataclass(frozen=True, slots=True)
class RiskMetrics:
    dirty_price: float
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float


def _discount_factor(
    y: float, frequency: Frequency, time: float, compounding: Compounding
) -> float:
    if compounding is Compounding.CONTINUOUS:
        return math.exp(-y * time)
    base = 1.0 + y / frequency.per_year
    if base <= 0:
        raise YieldError("yield produces a non-positive discount base")
    return float(base ** (-frequency.per_year * time))


def _derivative(y: float, frequency: Frequency, time: float, compounding: Compounding) -> float:
    if compounding is Compounding.CONTINUOUS:
        return -time * math.exp(-y * time)
    base = 1.0 + y / frequency.per_year
    if base <= 0:
        raise YieldError("yield produces a non-positive discount base")
    return float(-time * base ** (-frequency.per_year * time - 1.0))


def price_from_yield(
    cashflows: Sequence[tuple[date, float]],
    settlement: date,
    yield_rate: float,
    yield_convention: YieldConvention,
    frequency: Frequency,
    accrued: float,
) -> tuple[float, float]:
    day_count = get_day_count(yield_convention.day_count)
    dirty = 0.0
    for payment_date, amount in cashflows:
        if payment_date <= settlement:
            continue
        time = float(day_count.year_fraction(settlement, payment_date))
        dirty += amount * _discount_factor(
            yield_rate,
            frequency,
            time,
            yield_convention.compounding,
        )
    return dirty - accrued, dirty


def solve_yield(
    clean_price: float,
    accrued: float,
    cashflows: Sequence[tuple[date, float]],
    settlement: date,
    yield_convention: YieldConvention,
    frequency: Frequency,
) -> float:
    target_dirty = clean_price + accrued
    if not math.isfinite(target_dirty) or target_dirty <= 0:
        raise YieldError("clean price plus accrued must be positive and finite")
    day_count = get_day_count(yield_convention.day_count)

    def dirty_at(y: float) -> float:
        total = 0.0
        for payment_date, amount in cashflows:
            if payment_date <= settlement:
                continue
            time = float(day_count.year_fraction(settlement, payment_date))
            total += amount * _discount_factor(y, frequency, time, yield_convention.compounding)
        return total

    guess = 0.05
    y = guess
    for _ in range(80):
        total = 0.0
        derivative = 0.0
        for payment_date, amount in cashflows:
            if payment_date <= settlement:
                continue
            time = float(day_count.year_fraction(settlement, payment_date))
            total += amount * _discount_factor(y, frequency, time, yield_convention.compounding)
            derivative += amount * _derivative(y, frequency, time, yield_convention.compounding)
        difference = total - target_dirty
        if abs(difference) <= 1e-13:
            return float(y)
        if derivative == 0 or not math.isfinite(derivative):
            break
        step = difference / derivative
        candidate = y - step
        if yield_convention.compounding is Compounding.COMPOUNDED:
            minimum = -frequency.per_year + 1e-9
        else:
            minimum = -50.0
        if not math.isfinite(candidate) or candidate <= minimum:
            break
        y = candidate

    max_time = 0.0
    for payment_date, _ in cashflows:
        if payment_date > settlement:
            max_time = max(
                max_time,
                float(day_count.year_fraction(settlement, payment_date)),
            )
    if max_time <= 0:
        raise YieldError("no cash flows remain after settlement")
    # Keep the low bracket inside a numerically safe discount range.
    safe_log_price = 300.0
    if yield_convention.compounding is Compounding.CONTINUOUS:
        low = -safe_log_price / max_time
        high = 10.0
    else:
        base_floor = max(
            math.exp(-safe_log_price / (frequency.per_year * max_time)),
            1e-12,
        )
        low = frequency.per_year * (base_floor - 1.0)
        high = 10.0
    f_low = dirty_at(low) - target_dirty
    f_high = dirty_at(high) - target_dirty
    if f_low * f_high > 0:
        raise YieldError("could not bracket the yield")
    try:
        root = brentq(
            lambda value: dirty_at(value) - target_dirty,
            low,
            high,
            xtol=1e-14,
            rtol=1e-14,
            maxiter=200,
        )
    except ValueError as exc:
        raise YieldError("yield solver failed") from exc
    return float(root)


def risk_metrics(
    cashflows: Sequence[tuple[date, float]],
    settlement: date,
    yield_rate: float,
    yield_convention: YieldConvention,
    frequency: Frequency,
) -> RiskMetrics:
    day_count = get_day_count(yield_convention.day_count)
    dirty = 0.0
    weighted = 0.0
    convexity_weighted = 0.0
    per_year = float(frequency.per_year)
    for payment_date, amount in cashflows:
        if payment_date <= settlement:
            continue
        time = float(day_count.year_fraction(settlement, payment_date))
        pv = amount * _discount_factor(yield_rate, frequency, time, yield_convention.compounding)
        dirty += pv
        if yield_convention.compounding is Compounding.CONTINUOUS:
            weighted += time * pv
            convexity_weighted += time * time * pv
        else:
            weighted += time * pv
            convexity_weighted += time * (time + 1.0 / per_year) * pv
    if dirty <= 0:
        raise YieldError("dirty price must be positive")
    macaulay = weighted / dirty
    if yield_convention.compounding is Compounding.CONTINUOUS:
        modified = macaulay
        convexity = convexity_weighted / dirty
    else:
        base = 1.0 + yield_rate / per_year
        modified = macaulay / base
        convexity = convexity_weighted / (dirty * base * base)
    dv01 = modified * dirty * 1e-4
    return RiskMetrics(
        dirty_price=dirty,
        macaulay_duration=macaulay,
        modified_duration=modified,
        convexity=convexity,
        dv01=dv01,
    )
