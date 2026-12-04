from __future__ import annotations

from datetime import date

import pytest

from app.domain.business_day import (
    adjust,
    advance_business_days,
    settlement_date,
)
from app.domain.calendars import get_calendar
from app.domain.enums import BusinessDayConvention, CalendarName

CALENDAR = get_calendar(CalendarName.US)


def test_following() -> None:
    assert adjust(date(2024, 1, 13), BusinessDayConvention.FOLLOWING, CALENDAR) == date(2024, 1, 16)
    assert adjust(date(2024, 1, 15), BusinessDayConvention.FOLLOWING, CALENDAR) == date(2024, 1, 16)


def test_modified_following_keeps_month() -> None:
    assert adjust(date(2024, 8, 31), BusinessDayConvention.MODIFIED_FOLLOWING, CALENDAR) == date(
        2024, 8, 30
    )
    assert adjust(date(2024, 1, 13), BusinessDayConvention.MODIFIED_FOLLOWING, CALENDAR) == date(
        2024, 1, 16
    )


def test_preceding_and_none() -> None:
    assert adjust(date(2024, 1, 15), BusinessDayConvention.PRECEDING, CALENDAR) == date(2024, 1, 12)
    assert adjust(date(2024, 1, 15), BusinessDayConvention.NONE, CALENDAR) == date(2024, 1, 15)


def test_advance_business_days() -> None:
    assert advance_business_days(date(2024, 1, 12), 2, CALENDAR) == date(2024, 1, 17)
    assert advance_business_days(date(2024, 1, 17), -2, CALENDAR) == date(2024, 1, 12)
    assert advance_business_days(date(2024, 1, 13), 0, CALENDAR) == date(2024, 1, 16)


def test_settlement_cycles() -> None:
    trade = date(2024, 1, 12)
    assert settlement_date(trade, 0, CALENDAR) == date(2024, 1, 12)
    assert settlement_date(trade, 1, CALENDAR) == date(2024, 1, 16)
    assert settlement_date(trade, 2, CALENDAR) == date(2024, 1, 17)
    with pytest.raises(ValueError):
        settlement_date(trade, 3, CALENDAR)
