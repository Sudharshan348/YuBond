from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.enums import (
    CalendarName,
    DayCountConvention,
    Frequency,
    InterpolationMethod,
)
from app.domain.instruments import AmortizingBond, FixedRateBulletBond, ZeroCouponBond
from app.marketdata.curve import CurveError, DiscountCurve
from app.pricing.engine import PricingError, accrued_amount, price_bond
from app.pricing.yield_solver import (
    YieldConvention,
    YieldError,
    price_from_yield,
    solve_yield,
)

AS_OF = date(2024, 1, 15)
CURVE = DiscountCurve(
    as_of=AS_OF,
    pillar_dates=(AS_OF, date(2024, 7, 15), date(2025, 1, 15), date(2026, 1, 15)),
    discount_factors=(1.0, 0.975, 0.95, 0.925),
    interpolation=InterpolationMethod.LOG_LINEAR,
)


def _fixed_bond() -> FixedRateBulletBond:
    return FixedRateBulletBond(
        name="fixed",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.ACT_360,
        calendar=CalendarName.US,
    )


def test_fixed_rate_price_matches_reference_values() -> None:
    result = price_bond(_fixed_bond(), CURVE, date(2024, 1, 15))
    assert result.settlement_date == date(2024, 1, 17)
    assert result.clean_price == pytest.approx(105.94937298128511, abs=1e-10)
    assert result.dirty_price == pytest.approx(105.96881742572954, abs=1e-10)
    assert result.accrued_interest == pytest.approx(0.019444444444438602, abs=1e-12)
    assert result.ytm == pytest.approx(0.039692763638384025, abs=1e-12)
    assert result.macaulay_duration == pytest.approx(1.9000115877380694, abs=1e-10)
    assert result.modified_duration == pytest.approx(1.8630370432347343, abs=1e-10)
    assert result.convexity == pytest.approx(4.484925549268326, abs=1e-10)
    assert result.dv01 == pytest.approx(0.01974238322919128, abs=1e-12)
    assert result.clean_price + result.accrued_interest == pytest.approx(
        result.dirty_price, abs=1e-12
    )


def test_price_is_per_100_for_any_notional() -> None:
    small = _fixed_bond()
    large = FixedRateBulletBond(
        name="large",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        notional=Decimal(1_000_000),
        coupon_rate=Decimal("0.07"),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.ACT_360,
        calendar=CalendarName.US,
    )
    small_result = price_bond(small, CURVE, date(2024, 1, 15))
    large_result = price_bond(large, CURVE, date(2024, 1, 15))
    assert large_result.clean_price == pytest.approx(small_result.clean_price, abs=1e-12)
    assert large_result.dirty_price == pytest.approx(small_result.dirty_price, abs=1e-12)
    assert large_result.accrued_interest == pytest.approx(small_result.accrued_interest, abs=1e-12)
    assert large_result.ytm == pytest.approx(small_result.ytm, abs=1e-12)


def test_price_drops_when_spread_widens() -> None:
    base = price_bond(_fixed_bond(), CURVE, date(2024, 1, 15))
    wider = price_bond(_fixed_bond(), CURVE, date(2024, 1, 15), spread=0.01)
    assert wider.clean_price < base.clean_price
    assert wider.dirty_price < base.dirty_price
    assert wider.spread == 0.01


def test_zero_coupon_pricing() -> None:
    bond = ZeroCouponBond(
        name="zero",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2025, 1, 15),
        notional=Decimal(100),
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.US,
        settlement_days=0,
    )
    result = price_bond(bond, CURVE, date(2024, 1, 15))
    assert result.accrued_interest == 0.0
    expected_clean = (
        100.0 * CURVE.discount(date(2025, 1, 15)) / CURVE.discount(result.settlement_date)
    )
    assert result.clean_price == pytest.approx(expected_clean, abs=1e-12)
    assert result.dirty_price == result.clean_price
    assert result.macaulay_duration > 0
    assert result.convexity > 0
    assert result.dv01 > 0


def test_amortizing_pricing_and_accrual() -> None:
    bond = AmortizingBond(
        name="amort",
        effective_date=date(2024, 1, 17),
        maturity_date=date(2025, 1, 17),
        notional=Decimal(100),
        coupon_rate=Decimal("0.08"),
        principal_payments=(Decimal(50), Decimal(50)),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.ACT_360,
        calendar=CalendarName.UK,
    )
    result = price_bond(bond, CURVE, date(2024, 1, 17))
    assert result.clean_price > 0
    assert result.accrued_interest > 0
    assert result.dirty_price > result.clean_price
    assert result.clean_price + result.accrued_interest == pytest.approx(
        result.dirty_price, abs=1e-12
    )
    assert [cf.notional for cf in bond.cashflows()] == [Decimal(100), Decimal(50)]
    assert accrued_amount(bond, date(2024, 4, 17)) > 0


def test_coupon_date_accrual_is_zero() -> None:
    assert accrued_amount(_fixed_bond(), date(2024, 7, 15)) == 0.0


def test_price_rejects_invalid_settlement() -> None:
    curve_after = DiscountCurve(
        as_of=date(2024, 1, 20),
        pillar_dates=(date(2024, 1, 20), date(2026, 1, 15)),
        discount_factors=(1.0, 0.9),
    )
    with pytest.raises(PricingError):
        price_bond(_fixed_bond(), curve_after, date(2024, 1, 15))
    with pytest.raises(PricingError):
        price_bond(_fixed_bond(), CURVE, date(2026, 1, 15))


def test_curve_must_cover_all_cashflows() -> None:
    short_curve = DiscountCurve(
        as_of=AS_OF,
        pillar_dates=(AS_OF, date(2024, 7, 15)),
        discount_factors=(1.0, 0.975),
    )
    with pytest.raises(CurveError):
        price_bond(_fixed_bond(), short_curve, date(2024, 1, 15))


def test_yield_round_trip_and_monotonicity() -> None:
    bond = _fixed_bond()
    settlement = bond.settlement_date(date(2024, 1, 15))
    accrued = accrued_amount(bond, settlement) / float(bond.notional) * 100.0
    cashflows = [(cf.payment_date, float(cf.total_amount)) for cf in bond.cashflows()]
    convention = YieldConvention(frequency=Frequency.SEMIANNUAL)
    yields = [-0.01, 0.0, 0.03, 0.07, 0.12]
    prices = [
        price_from_yield(
            cashflows,
            settlement,
            yield_rate,
            convention,
            Frequency.SEMIANNUAL,
            accrued,
        )[0]
        for yield_rate in yields
    ]
    assert prices == sorted(prices, reverse=True)
    for target_yield, clean in zip(yields, prices, strict=True):
        solved = solve_yield(
            clean,
            accrued,
            cashflows,
            settlement,
            convention,
            Frequency.SEMIANNUAL,
        )
        assert solved == pytest.approx(target_yield, abs=1e-10)


def test_yield_solver_rejects_invalid_price() -> None:
    bond = _fixed_bond()
    settlement = bond.settlement_date(date(2024, 1, 15))
    cashflows = [(cf.payment_date, float(cf.total_amount)) for cf in bond.cashflows()]
    with pytest.raises(YieldError):
        solve_yield(
            -1000.0,
            0.0,
            cashflows,
            settlement,
            YieldConvention(frequency=Frequency.SEMIANNUAL),
            Frequency.SEMIANNUAL,
        )
