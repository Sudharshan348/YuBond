from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.domain.enums import (
    CalendarName,
    DayCountConvention,
    Frequency,
    ScheduleDirection,
)
from app.domain.instruments import FixedRateBulletBond


def test_large_schedule_is_bounded_and_complete() -> None:
    bond = FixedRateBulletBond(
        name="large",
        effective_date=date(2024, 1, 1),
        maturity_date=date(2074, 1, 1),
        notional=Decimal(1_000_000),
        coupon_rate=Decimal("0.05"),
        frequency=Frequency.MONTHLY,
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.US,
        end_of_month=True,
    )
    schedule = bond.schedule()
    cashflows = bond.cashflows()
    assert len(schedule.dates) == 601
    assert len(cashflows) == 600
    assert cashflows[-1].payment_date == schedule.maturity_date
    assert sum((flow.principal_amount for flow in cashflows), Decimal(0)) == bond.notional


def test_february_29_issue_and_maturity() -> None:
    bond = FixedRateBulletBond(
        name="leap",
        effective_date=date(2024, 2, 29),
        maturity_date=date(2028, 2, 29),
        notional=Decimal(100),
        coupon_rate=Decimal("0.06"),
        frequency=Frequency.ANNUAL,
        day_count=DayCountConvention.ACT_365F,
        calendar=CalendarName.UK,
        end_of_month=True,
        schedule_direction=ScheduleDirection.BACKWARD,
    )
    cashflows = bond.cashflows()
    assert len(cashflows) == 4
    assert cashflows[-1].payment_date == date(2028, 2, 29)


def test_holiday_settlement_cycles() -> None:
    bond = FixedRateBulletBond(
        name="settle",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2025, 1, 15),
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=Frequency.ANNUAL,
        day_count=DayCountConvention.ACT_360,
        calendar=CalendarName.US,
        settlement_days=2,
    )
    assert bond.settlement_date(date(2024, 1, 12)) == date(2024, 1, 17)
    assert bond.settlement_date(date(2024, 1, 11)) == date(2024, 1, 16)
    assert bond.settlement_date(date(2024, 1, 10)) == date(2024, 1, 12)


def test_zero_coupon_with_month_end_maturity() -> None:
    bond = FixedRateBulletBond(
        name="eom",
        effective_date=date(2024, 1, 31),
        maturity_date=date(2025, 1, 31),
        notional=Decimal(100),
        coupon_rate=Decimal("0"),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.THIRTY_360_US,
        calendar=CalendarName.US,
        end_of_month=True,
    )
    assert bond.cashflows()[-1].payment_date == date(2025, 1, 31)
