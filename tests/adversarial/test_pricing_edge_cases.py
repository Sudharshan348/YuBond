from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

import pytest

from app.domain.enums import (
    CalendarName,
    DayCountConvention,
    Frequency,
    InterpolationMethod,
)
from app.domain.instruments import FixedRateBulletBond, ZeroCouponBond
from app.marketdata.bootstrap import CurveSpec, Deposit, bootstrap_curve
from app.marketdata.curve import CurveError, DiscountCurve
from app.pricing.engine import price_bond
from app.pricing.yield_solver import YieldConvention, solve_yield

AS_OF = date(2024, 1, 16)


def _bond(maturity: date = date(2025, 1, 16)) -> FixedRateBulletBond:
    return FixedRateBulletBond(
        name="edge",
        effective_date=date(2024, 1, 16),
        maturity_date=maturity,
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.US,
    )


def test_negative_rate_curve_prices_finitely() -> None:
    curve = bootstrap_curve(
        CurveSpec(
            as_of=AS_OF,
            calendar=CalendarName.US,
            deposits=(
                Deposit("6M", Decimal("-0.01"), DayCountConvention.ACT_360),
                Deposit("1Y", Decimal("-0.015"), DayCountConvention.ACT_360),
            ),
            swaps=(),
        )
    )
    result = price_bond(_bond(), curve, AS_OF)
    assert math.isfinite(result.clean_price)
    assert math.isfinite(result.ytm)
    assert result.clean_price > 100
    assert result.ytm < 0


def test_zero_coupon_negative_yield_curve() -> None:
    curve = bootstrap_curve(
        CurveSpec(
            as_of=AS_OF,
            calendar=CalendarName.US,
            deposits=(Deposit("1Y", Decimal("-0.02"), DayCountConvention.ACT_360),),
            swaps=(),
        )
    )
    bond = ZeroCouponBond(
        name="zero",
        effective_date=AS_OF,
        maturity_date=date(2025, 1, 16),
        notional=Decimal(100),
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.US,
        settlement_days=0,
    )
    result = price_bond(bond, curve, AS_OF)
    assert result.clean_price > 100
    assert result.ytm < 0


def test_curve_requires_at_least_two_pillars() -> None:
    with pytest.raises(CurveError):
        DiscountCurve(AS_OF, (AS_OF,), (1.0,))


def test_curve_duplicate_pillars() -> None:
    with pytest.raises(CurveError):
        DiscountCurve(
            AS_OF,
            (AS_OF, AS_OF, date(2025, 1, 16)),
            (1.0, 0.99, 0.95),
        )


def test_long_dated_bond_and_curve() -> None:
    curve = DiscountCurve(
        as_of=AS_OF,
        pillar_dates=(AS_OF, date(2034, 1, 16), date(2054, 1, 16)),
        discount_factors=(1.0, math.exp(-0.45), math.exp(-0.9)),
        interpolation=InterpolationMethod.LOG_LINEAR,
    )
    bond = FixedRateBulletBond(
        name="long",
        effective_date=AS_OF,
        maturity_date=date(2054, 1, 16),
        notional=Decimal(100),
        coupon_rate=Decimal("0.05"),
        frequency=Frequency.ANNUAL,
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.US,
    )
    result = price_bond(bond, curve, AS_OF)
    assert math.isfinite(result.clean_price)
    assert math.isfinite(result.ytm)
    assert result.macaulay_duration > 0


def test_extreme_clean_price_does_not_overflow_solver() -> None:
    bond = _bond()
    settlement = bond.settlement_date(AS_OF)
    cashflows = [(cf.payment_date, float(cf.total_amount)) for cf in bond.cashflows()]
    high_price = 500.0
    solved = solve_yield(
        high_price,
        0.0,
        cashflows,
        settlement,
        YieldConvention(frequency=Frequency.SEMIANNUAL),
        Frequency.SEMIANNUAL,
    )
    assert math.isfinite(solved)


def test_settlement_on_coupon_date_excludes_paid_coupon() -> None:
    curve = DiscountCurve(
        as_of=date(2024, 1, 16),
        pillar_dates=(date(2024, 1, 16), date(2024, 7, 15), date(2025, 1, 16)),
        discount_factors=(1.0, 0.98, 0.96),
    )
    bond = FixedRateBulletBond(
        name="coupon",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2025, 1, 15),
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.ACT_360,
        calendar=CalendarName.US,
        settlement_days=0,
    )
    result = price_bond(bond, curve, date(2024, 7, 15))
    assert result.settlement_date == date(2024, 7, 15)
    assert result.accrued_interest == 0.0
    assert result.clean_price == result.dirty_price
