from __future__ import annotations

from dataclasses import dataclass

from app.domain.cashflows import (
    CashFlow,
    amortizing_cashflows,
    fixed_rate_bullet_cashflows,
    zero_coupon_cashflows,
)
from app.domain.instruments import (
    AmortizingBond,
    Bond,
    FixedRateBulletBond,
    ZeroCouponBond,
)
from app.domain.schedule import Schedule


@dataclass(frozen=True, slots=True)
class BondAnalytics:
    schedule: Schedule
    cashflows: tuple[CashFlow, ...]


def bond_analytics(instrument: Bond) -> BondAnalytics:
    schedule = instrument.schedule()
    if isinstance(instrument, FixedRateBulletBond):
        cashflows = fixed_rate_bullet_cashflows(
            schedule,
            instrument.notional,
            instrument.coupon_rate,
            instrument.day_count,
            instrument.frequency,
        )
    elif isinstance(instrument, AmortizingBond):
        cashflows = amortizing_cashflows(
            schedule,
            instrument.notional,
            instrument.coupon_rate,
            instrument.day_count,
            instrument.frequency,
            instrument.principal_payments,
        )
    elif isinstance(instrument, ZeroCouponBond):
        cashflows = zero_coupon_cashflows(
            schedule.effective_date,
            schedule.maturity_date,
            instrument.notional,
            instrument.day_count,
            instrument.frequency,
        )
    else:
        raise TypeError(f"unsupported instrument: {type(instrument)!r}")
    return BondAnalytics(schedule=schedule, cashflows=cashflows)
