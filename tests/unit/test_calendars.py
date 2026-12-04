from __future__ import annotations

from datetime import date

import pytest

from app.domain.calendars import get_calendar
from app.domain.enums import CalendarName
from app.domain.registry import RegistryError


def test_us_2024_holiday_set() -> None:
    calendar = get_calendar(CalendarName.US)
    expected = {
        date(2024, 1, 1),
        date(2024, 1, 15),
        date(2024, 2, 19),
        date(2024, 3, 29),
        date(2024, 5, 27),
        date(2024, 6, 19),
        date(2024, 7, 4),
        date(2024, 9, 2),
        date(2024, 10, 14),
        date(2024, 11, 11),
        date(2024, 11, 28),
        date(2024, 12, 25),
    }
    assert set(calendar.holiday_list(date(2024, 1, 1), date(2024, 12, 31))) == expected


def test_us_observed_new_year_crosses_year_boundary() -> None:
    calendar = get_calendar(CalendarName.US)
    assert not calendar.is_business_day(date(2021, 12, 31))
    assert calendar.is_business_day(date(2022, 1, 3))


def test_us_special_closure_and_good_friday() -> None:
    calendar = get_calendar(CalendarName.US)
    assert not calendar.is_business_day(date(2025, 1, 9))
    assert not calendar.is_business_day(date(2026, 4, 3))


def test_juneteenth_starts_in_2022() -> None:
    calendar = get_calendar(CalendarName.US)
    assert calendar.is_business_day(date(2021, 6, 18))
    assert not calendar.is_business_day(date(2022, 6, 20))


def test_uk_2024_holiday_set() -> None:
    calendar = get_calendar(CalendarName.UK)
    expected = {
        date(2024, 1, 1),
        date(2024, 3, 29),
        date(2024, 4, 1),
        date(2024, 5, 6),
        date(2024, 5, 27),
        date(2024, 8, 26),
        date(2024, 12, 25),
        date(2024, 12, 26),
    }
    assert set(calendar.holiday_list(date(2024, 1, 1), date(2024, 12, 31))) == expected


def test_uk_special_holidays_and_substitutes() -> None:
    calendar = get_calendar(CalendarName.UK)
    assert not calendar.is_business_day(date(2022, 1, 3))
    assert not calendar.is_business_day(date(2022, 6, 2))
    assert not calendar.is_business_day(date(2022, 6, 3))
    assert not calendar.is_business_day(date(2022, 9, 19))
    assert not calendar.is_business_day(date(2021, 12, 27))
    assert not calendar.is_business_day(date(2021, 12, 28))


def test_holiday_list_bounds_and_weekends() -> None:
    calendar = get_calendar(CalendarName.US)
    assert calendar.holiday_list(date(2024, 1, 10), date(2024, 1, 1)) == ()
    assert calendar.holiday_list(date(2024, 7, 4), date(2024, 7, 4)) == (date(2024, 7, 4),)
    assert not calendar.is_business_day(date(2024, 7, 6))


def test_unknown_calendar() -> None:
    with pytest.raises(RegistryError):
        get_calendar("MARS")
