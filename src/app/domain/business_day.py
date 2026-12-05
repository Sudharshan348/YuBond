from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

from app.domain.calendars import Calendar
from app.domain.date_utils import add_months, days_in_month, is_end_of_month
from app.domain.enums import BusinessDayConvention
from app.domain.registry import Registry

BusinessDayRule = Callable[[date, Calendar], date]


def _following(value: date, calendar: Calendar) -> date:
    adjusted = value
    while not calendar.is_business_day(adjusted):
        adjusted += timedelta(days=1)
    return adjusted


def _preceding(value: date, calendar: Calendar) -> date:
    adjusted = value
    while not calendar.is_business_day(adjusted):
        adjusted -= timedelta(days=1)
    return adjusted


def _modified_following(value: date, calendar: Calendar) -> date:
    adjusted = _following(value, calendar)
    if adjusted.month != value.month:
        return _preceding(value, calendar)
    return adjusted


def _none(value: date, _: Calendar) -> date:
    return value


BUSINESS_DAY_RULES: Registry[BusinessDayRule] = Registry("business-day rule")
BUSINESS_DAY_RULES.register(BusinessDayConvention.FOLLOWING.value, _following)
BUSINESS_DAY_RULES.register(BusinessDayConvention.MODIFIED_FOLLOWING.value, _modified_following)
BUSINESS_DAY_RULES.register(BusinessDayConvention.PRECEDING.value, _preceding)
BUSINESS_DAY_RULES.register(BusinessDayConvention.NONE.value, _none)


def adjust(
    value: date,
    convention: BusinessDayConvention,
    calendar: Calendar,
) -> date:
    return BUSINESS_DAY_RULES.get(convention.value)(value, calendar)


def advance_business_days(
    value: date,
    days: int,
    calendar: Calendar,
    convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING,
) -> date:
    if days == 0:
        return adjust(value, convention, calendar)
    adjusted = value
    direction = 1 if days > 0 else -1
    remaining = abs(days)
    while remaining:
        adjusted += timedelta(days=direction)
        if calendar.is_business_day(adjusted):
            remaining -= 1
    return adjusted


def settlement_date(
    trade_date: date,
    settlement_lag: int,
    calendar: Calendar,
) -> date:
    if settlement_lag not in (0, 1, 2):
        raise ValueError("settlement_lag must be 0, 1, or 2")
    return advance_business_days(trade_date, settlement_lag, calendar)


def advance_months(
    value: date,
    months: int,
    calendar: Calendar,
    convention: BusinessDayConvention,
    end_of_month: bool,
) -> date:
    target = add_months(value, months)
    if end_of_month:
        if convention is BusinessDayConvention.NONE:
            if is_end_of_month(value):
                return date(
                    target.year,
                    target.month,
                    days_in_month(target.year, target.month),
                )
        elif calendar.is_end_of_month(value):
            return calendar.end_of_month(target)
    return adjust(target, convention, calendar)
