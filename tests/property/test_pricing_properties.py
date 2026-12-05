from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.domain.date_utils import add_months
from app.domain.enums import (
    CalendarName,
    DayCountConvention,
    Frequency,
    InterpolationMethod,
)
from app.domain.instruments import FixedRateBulletBond
from app.marketdata.curve import DiscountCurve
from app.pricing.engine import accrued_amount, price_bond
from app.pricing.yield_solver import YieldConvention, price_from_yield

AS_OF = date(2024, 1, 16)
CURVE = DiscountCurve(
    as_of=AS_OF,
    pillar_dates=(AS_OF, add_months(AS_OF, 12), add_months(AS_OF, 60), add_months(AS_OF, 120)),
    discount_factors=tuple(
        math.exp(-0.05 * (value - AS_OF).days / 365.0)
        for value in (AS_OF, add_months(AS_OF, 12), add_months(AS_OF, 60), add_months(AS_OF, 120))
    ),
    interpolation=InterpolationMethod.LOG_LINEAR,
)


@settings(
    max_examples=35,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    months=st.integers(min_value=12, max_value=60),
    frequency=st.sampled_from(list(Frequency)),
    day_count=st.sampled_from(list(DayCountConvention)),
    calendar=st.sampled_from(list(CalendarName)),
    end_of_month=st.booleans(),
    settlement_days=st.integers(min_value=0, max_value=2),
)
def test_pricing_invariants(
    months: int,
    frequency: Frequency,
    day_count: DayCountConvention,
    calendar: CalendarName,
    end_of_month: bool,
    settlement_days: int,
) -> None:
    effective = date(2024, 1, 15)
    bond = FixedRateBulletBond(
        name="property",
        effective_date=effective,
        maturity_date=add_months(effective, months),
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=frequency,
        day_count=day_count,
        calendar=calendar,
        end_of_month=end_of_month,
        settlement_days=settlement_days,
    )
    result = price_bond(bond, CURVE, AS_OF)
    assert math.isfinite(result.clean_price)
    assert math.isfinite(result.dirty_price)
    assert math.isfinite(result.accrued_interest)
    assert math.isfinite(result.ytm)
    assert result.accrued_interest >= 0
    assert result.dirty_price > 0
    assert result.clean_price == result.dirty_price - result.accrued_interest
    assert result.macaulay_duration > 0
    assert result.macaulay_duration <= (
        (bond.schedule().maturity_date - result.settlement_date).days / 365.0 + 1e-9
    )
    assert result.modified_duration > 0
    assert result.convexity > 0
    assert result.dv01 > 0
    wider = price_bond(bond, CURVE, AS_OF, spread=0.01)
    assert wider.clean_price < result.clean_price
    assert accrued_amount(bond, result.settlement_date) >= 0


def test_price_is_monotone_in_yield() -> None:
    bond = FixedRateBulletBond(
        name="monotone",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.US,
    )
    settlement = bond.settlement_date(AS_OF)
    accrued = accrued_amount(bond, settlement) / float(bond.notional) * 100.0
    cashflows = [(cf.payment_date, float(cf.total_amount)) for cf in bond.cashflows()]
    convention = YieldConvention(frequency=Frequency.SEMIANNUAL)
    prices = [
        price_from_yield(
            cashflows,
            settlement,
            yield_rate,
            convention,
            Frequency.SEMIANNUAL,
            accrued,
        )[0]
        for yield_rate in (0.0, 0.02, 0.04, 0.06, 0.08, 0.10)
    ]
    assert prices == sorted(prices, reverse=True)
