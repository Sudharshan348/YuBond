from __future__ import annotations

from datetime import date
from decimal import Decimal

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.domain.business_day import adjust
from app.domain.calendars import get_calendar
from app.domain.date_utils import add_months
from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
    ScheduleDirection,
)
from app.domain.instruments import FixedRateBulletBond
from app.domain.schedule import generate_schedule

DATES = st.dates(min_value=date(2020, 1, 1), max_value=date(2028, 12, 31))
FREQUENCIES = st.sampled_from(list(Frequency))
CALENDARS = st.sampled_from(list(CalendarName))
CONVENTIONS = st.sampled_from(list(BusinessDayConvention))
DIRECTIONS = st.sampled_from(list(ScheduleDirection))
DAY_COUNTS = st.sampled_from(list(DayCountConvention))


@settings(
    max_examples=35,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    effective=DATES,
    years=st.integers(min_value=1, max_value=6),
    frequency=FREQUENCIES,
    calendar_name=CALENDARS,
    convention=CONVENTIONS,
    direction=DIRECTIONS,
    end_of_month=st.booleans(),
)
def test_schedule_invariants(
    effective: date,
    years: int,
    frequency: Frequency,
    calendar_name: CalendarName,
    convention: BusinessDayConvention,
    direction: ScheduleDirection,
    end_of_month: bool,
) -> None:
    maturity = add_months(effective, years * 12)
    calendar = get_calendar(calendar_name)
    schedule = generate_schedule(
        effective,
        maturity,
        frequency,
        calendar,
        convention,
        end_of_month=end_of_month,
        direction=direction,
    )
    assert len(schedule.dates) >= 2
    assert len(schedule.unadjusted_dates) == len(schedule.dates)
    assert schedule.dates == tuple(sorted(set(schedule.dates)))
    if convention is not BusinessDayConvention.NONE:
        assert all(calendar.is_business_day(value) for value in schedule.dates)
    assert schedule.dates[0] == adjust(effective, convention, calendar)
    assert schedule.dates[-1] == adjust(maturity, convention, calendar)
    again = generate_schedule(
        effective,
        maturity,
        frequency,
        calendar,
        convention,
        end_of_month=end_of_month,
        direction=direction,
    )
    assert schedule == again


@settings(
    max_examples=30,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    effective=DATES,
    months=st.integers(min_value=12, max_value=72),
    frequency=FREQUENCIES,
    day_count=DAY_COUNTS,
    end_of_month=st.booleans(),
)
def test_cashflow_invariants(
    effective: date,
    months: int,
    frequency: Frequency,
    day_count: DayCountConvention,
    end_of_month: bool,
) -> None:
    maturity = add_months(effective, months)
    bond = FixedRateBulletBond(
        name="property",
        effective_date=effective,
        maturity_date=maturity,
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=frequency,
        day_count=day_count,
        calendar=CalendarName.US,
        end_of_month=end_of_month,
    )
    cashflows = bond.cashflows()
    assert sum((flow.principal_amount for flow in cashflows), Decimal(0)) == Decimal(100)
    assert cashflows[-1].principal_amount == Decimal(100)
    assert all(flow.principal_amount == 0 for flow in cashflows[:-1])
    assert all(flow.coupon_amount >= 0 for flow in cashflows)
    assert all(flow.year_fraction > 0 for flow in cashflows)
    assert all(
        flow.total_amount == flow.coupon_amount + flow.principal_amount for flow in cashflows
    )
    assert bond.cashflows() == cashflows
