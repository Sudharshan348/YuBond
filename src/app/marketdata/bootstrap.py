from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from scipy.optimize import brentq

from app.domain.business_day import adjust
from app.domain.calendars import Calendar, get_calendar
from app.domain.date_utils import add_months
from app.domain.day_count import get_day_count
from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
    InterpolationMethod,
    ScheduleDirection,
)
from app.domain.schedule import generate_schedule
from app.marketdata.curve import DiscountCurve

_TENOR_PATTERN = re.compile(r"^(\d+)([DWMY])$")


class BootstrapError(ValueError):
    pass


def _parse_tenor(tenor: str) -> tuple[int, str]:
    match = _TENOR_PATTERN.match(tenor.upper())
    if not match:
        raise BootstrapError(f"invalid tenor: {tenor}")
    return int(match.group(1)), match.group(2)


def tenor_to_days(tenor: str) -> int:
    amount, unit = _parse_tenor(tenor)
    if unit == "D":
        return amount
    if unit == "W":
        return 7 * amount
    if unit == "M":
        return 30 * amount
    if unit == "Y":
        return 365 * amount
    raise BootstrapError(f"invalid tenor unit: {unit}")


def tenor_to_months(tenor: str) -> int:
    amount, unit = _parse_tenor(tenor)
    if unit == "M":
        return amount
    if unit == "Y":
        return 12 * amount
    raise BootstrapError(f"swap tenor must be in months or years: {tenor}")


def _tenor_maturity(as_of: date, tenor: str, calendar: Calendar) -> date:
    amount, unit = _parse_tenor(tenor)
    if unit == "M":
        maturity = add_months(as_of, amount)
    elif unit == "Y":
        maturity = add_months(as_of, 12 * amount)
    elif unit == "W":
        maturity = as_of + timedelta(days=7 * amount)
    else:
        maturity = as_of + timedelta(days=amount)
    return adjust(maturity, BusinessDayConvention.FOLLOWING, calendar)


@dataclass(frozen=True, slots=True)
class Deposit:
    tenor: str | None
    rate: Decimal
    day_count: DayCountConvention = DayCountConvention.ACT_360
    maturity_date: date | None = None


@dataclass(frozen=True, slots=True)
class Swap:
    tenor: str | None
    rate: Decimal
    frequency: Frequency = Frequency.ANNUAL
    day_count: DayCountConvention = DayCountConvention.THIRTY_360_US
    maturity_date: date | None = None


@dataclass(frozen=True, slots=True)
class CurveSpec:
    as_of: date
    calendar: CalendarName
    deposits: tuple[Deposit, ...]
    swaps: tuple[Swap, ...]
    interpolation: InterpolationMethod = InterpolationMethod.LOG_LINEAR


@dataclass(frozen=True, slots=True)
class _Pillar:
    maturity: date
    kind: str
    instrument: Deposit | Swap


def _instrument_maturity(
    as_of: date,
    tenor: str | None,
    explicit: date | None,
    calendar: Calendar,
    *,
    allow_days: bool,
) -> date:
    if explicit is not None:
        return explicit
    if tenor is None:
        raise BootstrapError("instrument needs a tenor or maturity date")
    _, unit = _parse_tenor(tenor)
    if not allow_days and unit in {"D", "W"}:
        raise BootstrapError(f"swap tenor must be in months or years: {tenor}")
    return _tenor_maturity(as_of, tenor, calendar)


def _curve_with_candidate(
    as_of: date,
    dates: list[date],
    discount_factors: list[float],
    interpolation: InterpolationMethod,
    candidate_date: date,
    candidate_df: float,
) -> DiscountCurve:
    return DiscountCurve(
        as_of=as_of,
        pillar_dates=(*dates, candidate_date),
        discount_factors=(*discount_factors, candidate_df),
        interpolation=interpolation,
    )


def _deposit_df(as_of: date, deposit: Deposit, maturity: date) -> float:
    year_fraction = get_day_count(deposit.day_count).year_fraction(
        as_of,
        maturity,
        ref_start=as_of,
        ref_end=maturity,
        frequency=Frequency.ANNUAL,
    )
    denominator = 1.0 + float(deposit.rate) * float(year_fraction)
    if denominator <= 0:
        raise BootstrapError("deposit produces a non-positive discount denominator")
    return 1.0 / denominator


def _fixed_leg_pv(swap: Swap, schedule: tuple[date, ...], curve: DiscountCurve) -> float:
    total = 0.0
    for start, end in zip(schedule, schedule[1:], strict=False):
        year_fraction = get_day_count(swap.day_count).year_fraction(
            start,
            end,
            ref_start=start,
            ref_end=end,
            frequency=swap.frequency,
        )
        total += float(swap.rate) * float(year_fraction) * curve.discount(end)
    return total


def _solve_swap_df(
    as_of: date,
    swap: Swap,
    maturity: date,
    calendar: Calendar,
    known_dates: list[date],
    known_dfs: list[float],
    interpolation: InterpolationMethod,
) -> float:
    schedule = generate_schedule(
        as_of,
        maturity,
        swap.frequency,
        calendar,
        BusinessDayConvention.FOLLOWING,
        direction=ScheduleDirection.BACKWARD,
        end_of_month=False,
    )
    dates = schedule.dates

    def objective(candidate_df: float) -> float:
        curve = _curve_with_candidate(
            as_of,
            known_dates,
            known_dfs,
            interpolation,
            maturity,
            candidate_df,
        )
        return _fixed_leg_pv(swap, dates, curve) - (1.0 - candidate_df)

    low = 1e-12
    high = 3.0
    f_low = objective(low)
    f_high = objective(high)
    if f_low == 0:
        return low
    if f_high == 0:
        return high
    if f_low * f_high > 0:
        for expanded_high in (10.0, 100.0):
            f_expanded = objective(expanded_high)
            if f_low * f_expanded <= 0:
                high = expanded_high
                f_high = f_expanded
                break
        else:
            raise BootstrapError(f"could not bracket swap pillar {maturity}: {f_low}, {f_high}")
    root = brentq(objective, low, high, xtol=1e-14, rtol=1e-14, maxiter=200)
    if not math.isfinite(root) or root <= 0:
        raise BootstrapError(f"invalid swap discount factor for {maturity}")
    return float(root)


def bootstrap_curve(spec: CurveSpec) -> DiscountCurve:
    calendar = get_calendar(spec.calendar)
    if not spec.deposits and not spec.swaps:
        raise BootstrapError("at least one deposit or swap is required")

    pillars: list[_Pillar] = []
    for deposit in spec.deposits:
        if not deposit.rate.is_finite():
            raise BootstrapError("deposit rate must be finite")
        maturity = _instrument_maturity(
            spec.as_of,
            deposit.tenor,
            deposit.maturity_date,
            calendar,
            allow_days=True,
        )
        if maturity <= spec.as_of:
            raise BootstrapError("deposit maturity must be after the curve reference date")
        pillars.append(_Pillar(maturity, "deposit", deposit))
    for swap in spec.swaps:
        if not swap.rate.is_finite():
            raise BootstrapError("swap rate must be finite")
        maturity = _instrument_maturity(
            spec.as_of,
            swap.tenor,
            swap.maturity_date,
            calendar,
            allow_days=False,
        )
        if maturity <= spec.as_of:
            raise BootstrapError("swap maturity must be after the curve reference date")
        pillars.append(_Pillar(maturity, "swap", swap))

    pillars.sort(key=lambda pillar: pillar.maturity)
    seen: set[date] = set()
    for pillar in pillars:
        if pillar.maturity in seen:
            raise BootstrapError(f"duplicate curve pillar: {pillar.maturity}")
        seen.add(pillar.maturity)

    known_dates: list[date] = [spec.as_of]
    known_dfs: list[float] = [1.0]
    for pillar in pillars:
        if isinstance(pillar.instrument, Deposit):
            known_dfs.append(_deposit_df(spec.as_of, pillar.instrument, pillar.maturity))
        elif isinstance(pillar.instrument, Swap):
            known_dfs.append(
                _solve_swap_df(
                    spec.as_of,
                    pillar.instrument,
                    pillar.maturity,
                    calendar,
                    known_dates,
                    known_dfs,
                    spec.interpolation,
                )
            )
        else:
            raise BootstrapError("unsupported curve instrument")
        known_dates.append(pillar.maturity)

    return DiscountCurve(
        as_of=spec.as_of,
        pillar_dates=tuple(known_dates),
        discount_factors=tuple(known_dfs),
        interpolation=spec.interpolation,
    )
