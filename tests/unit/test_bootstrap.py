from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.business_day import adjust
from app.domain.calendars import get_calendar
from app.domain.date_utils import add_months
from app.domain.day_count import get_day_count
from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
    ScheduleDirection,
)
from app.domain.schedule import generate_schedule
from app.marketdata.bootstrap import (
    BootstrapError,
    CurveSpec,
    Deposit,
    Swap,
    bootstrap_curve,
    tenor_to_days,
    tenor_to_months,
)

AS_OF = date(2024, 1, 16)


def _deposits() -> tuple[Deposit, ...]:
    return (
        Deposit("1M", Decimal("0.053"), DayCountConvention.ACT_360),
        Deposit("3M", Decimal("0.052"), DayCountConvention.ACT_360),
        Deposit("6M", Decimal("0.0505"), DayCountConvention.ACT_360),
    )


def _swaps() -> tuple[Swap, ...]:
    return (
        Swap("1Y", Decimal("0.048"), Frequency.ANNUAL, DayCountConvention.THIRTY_360_US),
        Swap("2Y", Decimal("0.045"), Frequency.ANNUAL, DayCountConvention.THIRTY_360_US),
        Swap("5Y", Decimal("0.0425"), Frequency.ANNUAL, DayCountConvention.THIRTY_360_US),
    )


def _spec() -> CurveSpec:
    return CurveSpec(
        as_of=AS_OF,
        calendar=CalendarName.US,
        deposits=_deposits(),
        swaps=_swaps(),
    )


def test_deposit_discount_factor() -> None:
    curve = bootstrap_curve(_spec())
    calendar = get_calendar(CalendarName.US)
    maturity = adjust(add_months(AS_OF, 1), BusinessDayConvention.FOLLOWING, calendar)
    year_fraction = get_day_count(DayCountConvention.ACT_360).year_fraction(
        AS_OF, maturity, ref_start=AS_OF, ref_end=maturity, frequency=Frequency.ANNUAL
    )
    expected = 1.0 / (1.0 + 0.053 * float(year_fraction))
    assert curve.discount(maturity) == pytest.approx(expected, abs=1e-15)


def test_par_swaps_reprice_after_bootstrap() -> None:
    curve = bootstrap_curve(_spec())
    calendar = get_calendar(CalendarName.US)
    for swap in _swaps():
        maturity = adjust(
            add_months(AS_OF, tenor_to_months(swap.tenor or "")),
            BusinessDayConvention.FOLLOWING,
            calendar,
        )
        schedule = generate_schedule(
            AS_OF,
            maturity,
            swap.frequency,
            calendar,
            BusinessDayConvention.FOLLOWING,
            direction=ScheduleDirection.BACKWARD,
        )
        fixed_pv = 0.0
        for start, end in zip(schedule.dates, schedule.dates[1:], strict=False):
            year_fraction = get_day_count(swap.day_count).year_fraction(
                start,
                end,
                ref_start=start,
                ref_end=end,
                frequency=swap.frequency,
            )
            fixed_pv += float(swap.rate) * float(year_fraction) * curve.discount(end)
        floating_pv = 1.0 - curve.discount(maturity)
        assert fixed_pv == pytest.approx(floating_pv, abs=1e-12)


def test_out_of_order_inputs_produce_same_curve() -> None:
    spec = _spec()
    shuffled = CurveSpec(
        as_of=spec.as_of,
        calendar=spec.calendar,
        deposits=tuple(reversed(spec.deposits)),
        swaps=tuple(reversed(spec.swaps)),
    )
    base = bootstrap_curve(spec)
    other = bootstrap_curve(shuffled)
    assert base.pillar_dates == other.pillar_dates
    assert base.discount_factors == other.discount_factors


def test_duplicate_and_invalid_pillars() -> None:
    spec = _spec()
    duplicate = CurveSpec(
        as_of=spec.as_of,
        calendar=spec.calendar,
        deposits=(Deposit("3M", Decimal("0.05")), Deposit("3M", Decimal("0.06"))),
        swaps=(),
    )
    with pytest.raises(BootstrapError):
        bootstrap_curve(duplicate)
    with pytest.raises(BootstrapError):
        bootstrap_curve(CurveSpec(spec.as_of, spec.calendar, deposits=(), swaps=()))
    with pytest.raises(BootstrapError):
        bootstrap_curve(
            CurveSpec(
                spec.as_of,
                spec.calendar,
                deposits=(Deposit("3Q", Decimal("0.05")),),
                swaps=(),
            )
        )
    with pytest.raises(BootstrapError):
        bootstrap_curve(
            CurveSpec(
                spec.as_of,
                spec.calendar,
                deposits=(),
                swaps=(Swap("90D", Decimal("0.05")),),
            )
        )


def test_negative_rate_curve() -> None:
    curve = bootstrap_curve(
        CurveSpec(
            as_of=AS_OF,
            calendar=CalendarName.US,
            deposits=(Deposit("1Y", Decimal("-0.01"), DayCountConvention.ACT_360),),
            swaps=(),
        )
    )
    assert curve.discount(curve.pillar_dates[-1]) > 1.0


def test_tenor_helpers() -> None:
    assert tenor_to_days("2W") == 14
    assert tenor_to_days("1Y") == 365
    assert tenor_to_months("2Y") == 24
    assert tenor_to_months("6M") == 6
    with pytest.raises(BootstrapError):
        tenor_to_months("10D")
    with pytest.raises(BootstrapError):
        tenor_to_days("bad")
