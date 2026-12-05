from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from scipy.optimize import brentq

from app.domain.day_count import get_day_count
from app.domain.enums import Compounding, DayCountConvention, Frequency
from app.infra import metrics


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


@dataclass(frozen=True, slots=True)
class PreparedCashflows:
    dates: tuple[date, ...]
    amounts: tuple[float, ...]
    times: tuple[float, ...]


def _discount_factor(
    y: float,
    per_year: int,
    time: float,
    compounding: Compounding,
) -> float:
    if compounding is Compounding.CONTINUOUS:
        return math.exp(-y * time)
    base = 1.0 + y / per_year
    if base <= 0:
        raise YieldError("yield produces a non-positive discount base")
    return float(base ** (-per_year * time))


def _derivative(
    y: float,
    per_year: int,
    time: float,
    compounding: Compounding,
) -> float:
    if compounding is Compounding.CONTINUOUS:
        return -time * math.exp(-y * time)
    base = 1.0 + y / per_year
    if base <= 0:
        raise YieldError("yield produces a non-positive discount base")
    return float(-time * base ** (-per_year * time - 1.0))


def prepare_cashflows(
    cashflows: Sequence[tuple[date, float]],
    settlement: date,
    day_count: DayCountConvention,
) -> PreparedCashflows:
    dates: list[date] = []
    amounts: list[float] = []
    times: list[float] = []
    counter = get_day_count(day_count)
    for payment_date, amount in cashflows:
        if payment_date <= settlement:
            continue
        dates.append(payment_date)
        amounts.append(float(amount))
        times.append(float(counter.year_fraction(settlement, payment_date)))
    return PreparedCashflows(
        dates=tuple(dates),
        amounts=tuple(amounts),
        times=tuple(times),
    )


def _dirty_at(
    y: float,
    amounts: Sequence[float],
    times: Sequence[float],
    per_year: int,
    compounding: Compounding,
) -> float:
    total = 0.0
    for amount, time in zip(amounts, times, strict=False):
        total += amount * _discount_factor(y, per_year, time, compounding)
    return total


def price_from_yield(
    cashflows: Sequence[tuple[date, float]],
    settlement: date,
    yield_rate: float,
    yield_convention: YieldConvention,
    frequency: Frequency,
    accrued: float,
) -> tuple[float, float]:
    per_year = frequency.per_year
    prepared = prepare_cashflows(cashflows, settlement, yield_convention.day_count)
    dirty = _dirty_at(
        yield_rate,
        prepared.amounts,
        prepared.times,
        per_year,
        yield_convention.compounding,
    )
    return dirty - accrued, dirty


def solve_yield_prepared(
    clean_price: float,
    accrued: float,
    prepared: PreparedCashflows,
    yield_convention: YieldConvention,
    frequency: Frequency,
) -> float:
    target_dirty = clean_price + accrued
    if not math.isfinite(target_dirty) or target_dirty <= 0:
        raise YieldError("clean price plus accrued must be positive and finite")
    if not prepared.dates:
        raise YieldError("no cash flows remain after settlement")
    per_year = frequency.per_year
    compounding = yield_convention.compounding

    def dirty_at(y: float) -> float:
        return _dirty_at(y, prepared.amounts, prepared.times, per_year, compounding)

    y = 0.05
    iterations = 0
    for _ in range(80):
        iterations += 1
        total = 0.0
        derivative = 0.0
        if compounding is Compounding.CONTINUOUS:
            for amount, time in zip(prepared.amounts, prepared.times, strict=False):
                discount = math.exp(-y * time)
                total += amount * discount
                derivative -= amount * time * discount
        else:
            base = 1.0 + y / per_year
            if base <= 0:
                break
            inverse_base = 1.0 / base
            for amount, time in zip(prepared.amounts, prepared.times, strict=False):
                discount = float(base ** (-per_year * time))
                total += amount * discount
                derivative -= amount * time * discount * inverse_base
        difference = total - target_dirty
        if abs(difference) <= 1e-12:
            metrics.YIELD_SOLVER_ITERATIONS.observe(iterations)
            return float(y)
        if derivative == 0 or not math.isfinite(derivative):
            break
        candidate = y - difference / derivative
        minimum = -per_year + 1e-9 if compounding is Compounding.COMPOUNDED else -50.0
        if not math.isfinite(candidate) or candidate <= minimum:
            break
        y = candidate

    max_time = max(prepared.times)
    safe_log_price = 300.0
    if compounding is Compounding.CONTINUOUS:
        low = -safe_log_price / max_time
        high = 10.0
    else:
        base_floor = max(
            math.exp(-safe_log_price / (per_year * max_time)),
            1e-12,
        )
        low = per_year * (base_floor - 1.0)
        high = 10.0
    f_low = dirty_at(low) - target_dirty
    f_high = dirty_at(high) - target_dirty
    if f_low * f_high > 0:
        raise YieldError("could not bracket the yield")
    metrics.YIELD_SOLVER_FALLBACKS.inc()
    metrics.YIELD_SOLVER_ITERATIONS.observe(iterations + 1)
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


def solve_yield(
    clean_price: float,
    accrued: float,
    cashflows: Sequence[tuple[date, float]],
    settlement: date,
    yield_convention: YieldConvention,
    frequency: Frequency,
) -> float:
    prepared = prepare_cashflows(cashflows, settlement, yield_convention.day_count)
    return solve_yield_prepared(
        clean_price,
        accrued,
        prepared,
        yield_convention,
        frequency,
    )


def risk_metrics_prepared(
    prepared: PreparedCashflows,
    yield_rate: float,
    yield_convention: YieldConvention,
    frequency: Frequency,
) -> RiskMetrics:
    per_year = frequency.per_year
    dirty = 0.0
    weighted = 0.0
    convexity_weighted = 0.0
    for amount, time in zip(prepared.amounts, prepared.times, strict=False):
        pv = amount * _discount_factor(yield_rate, per_year, time, yield_convention.compounding)
        dirty += pv
        weighted += time * pv
        if yield_convention.compounding is Compounding.CONTINUOUS:
            convexity_weighted += time * time * pv
        else:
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


def risk_metrics(
    cashflows: Sequence[tuple[date, float]],
    settlement: date,
    yield_rate: float,
    yield_convention: YieldConvention,
    frequency: Frequency,
) -> RiskMetrics:
    prepared = prepare_cashflows(cashflows, settlement, yield_convention.day_count)
    return risk_metrics_prepared(prepared, yield_rate, yield_convention, frequency)
