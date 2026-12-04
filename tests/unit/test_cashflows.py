from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.cashflows import CashFlowError, validate_cashflows
from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
)
from app.domain.instruments import AmortizingBond, FixedRateBulletBond, ZeroCouponBond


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


def test_fixed_rate_bullet_cashflows() -> None:
    bond = _fixed_bond()
    flows = bond.cashflows()
    assert [flow.payment_date.isoformat() for flow in flows] == [
        "2024-07-15",
        "2025-01-15",
        "2025-07-15",
        "2026-01-15",
    ]
    expected_coupons = [
        3.519444444444453,
        3.5777777777777686,
        3.519444444444453,
        3.5777777777777686,
    ]
    for flow, expected in zip(flows, expected_coupons, strict=True):
        assert float(flow.coupon_amount) == pytest.approx(expected, abs=1e-12)
    assert sum((flow.principal_amount for flow in flows), Decimal(0)) == Decimal(100)
    assert flows[-1].principal_amount == Decimal(100)
    assert all(flow.principal_amount == 0 for flow in flows[:-1])
    assert flows[-1].total_amount == flows[-1].coupon_amount + Decimal(100)


def test_zero_coupon_cashflows() -> None:
    bond = ZeroCouponBond(
        name="zero",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2025, 1, 15),
        notional=Decimal(100),
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.US,
    )
    flows = bond.cashflows()
    assert len(flows) == 1
    assert flows[0].coupon_amount == 0
    assert flows[0].principal_amount == Decimal(100)
    assert float(flows[0].year_fraction) == pytest.approx(366.0 / 365.0, abs=1e-15)


def test_amortizing_cashflows() -> None:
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
    flows = bond.cashflows()
    assert [flow.principal_amount for flow in flows] == [Decimal(50), Decimal(50)]
    assert float(flows[0].coupon_amount) == pytest.approx(100 * 0.08 * 182 / 360, abs=1e-12)
    assert float(flows[1].coupon_amount) == pytest.approx(50 * 0.08 * 184 / 360, abs=1e-12)
    assert sum((flow.principal_amount for flow in flows), Decimal(0)) == Decimal(100)


def test_amortizing_principal_count_mismatch() -> None:
    bond = AmortizingBond(
        name="amort",
        effective_date=date(2024, 1, 17),
        maturity_date=date(2025, 1, 17),
        notional=Decimal(100),
        coupon_rate=Decimal("0.08"),
        principal_payments=(Decimal(50), Decimal(25), Decimal(25)),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.ACT_360,
        calendar=CalendarName.UK,
    )
    with pytest.raises(CashFlowError):
        bond.cashflows()


def test_amortizing_principal_sum_validation() -> None:
    with pytest.raises(ValueError):
        AmortizingBond(
            name="amort",
            effective_date=date(2024, 1, 17),
            maturity_date=date(2025, 1, 17),
            notional=Decimal(100),
            coupon_rate=Decimal("0.08"),
            principal_payments=(Decimal(40), Decimal(40)),
            frequency=Frequency.SEMIANNUAL,
            day_count=DayCountConvention.ACT_360,
            calendar=CalendarName.UK,
        )


def test_settlement_date() -> None:
    bond = _fixed_bond()
    assert bond.settlement_date(date(2024, 1, 12)) == date(2024, 1, 17)
    assert bond.settlement_date(date(2024, 1, 12)) == date(2024, 1, 17)
    zero = ZeroCouponBond(
        name="zero",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2025, 1, 15),
        notional=Decimal(100),
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.US,
    )
    assert zero.settlement_date(date(2024, 1, 12)) == date(2024, 1, 17)


def test_validate_rejects_invalid_cashflows() -> None:
    flow = _fixed_bond().cashflows()[0]
    with pytest.raises(CashFlowError):
        validate_cashflows([])
    with pytest.raises(CashFlowError):
        validate_cashflows([flow, flow])


def test_fixed_bond_with_missing_business_day_metadata() -> None:
    bond = FixedRateBulletBond(
        name="fixed",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.THIRTY_E_360,
        calendar=CalendarName.US,
        business_day_convention=BusinessDayConvention.PRECEDING,
    )
    assert bond.schedule().business_day_convention is BusinessDayConvention.PRECEDING
