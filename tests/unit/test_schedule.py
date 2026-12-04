from __future__ import annotations

from datetime import date

import pytest

from app.domain.calendars import get_calendar
from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    Frequency,
    ScheduleDirection,
)
from app.domain.schedule import ScheduleError, generate_schedule


def _dates(
    effective: str,
    maturity: str,
    frequency: Frequency,
    direction: ScheduleDirection = ScheduleDirection.BACKWARD,
    *,
    calendar: CalendarName = CalendarName.US,
    convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING,
    eom: bool = False,
) -> list[str]:
    schedule = generate_schedule(
        date.fromisoformat(effective),
        date.fromisoformat(maturity),
        frequency,
        get_calendar(calendar),
        convention,
        end_of_month=eom,
        direction=direction,
    )
    return [value.isoformat() for value in schedule.dates]


def test_regular_semiannual_schedule() -> None:
    assert _dates("2024-01-15", "2026-01-15", Frequency.SEMIANNUAL) == [
        "2024-01-16",
        "2024-07-15",
        "2025-01-15",
        "2025-07-15",
        "2026-01-15",
    ]


def test_non_eom_month_end_anchor_forward() -> None:
    assert _dates(
        "2024-01-31",
        "2025-01-31",
        Frequency.QUARTERLY,
        ScheduleDirection.FORWARD,
    ) == [
        "2024-01-31",
        "2024-04-30",
        "2024-07-31",
        "2024-10-31",
        "2025-01-31",
    ]


def test_non_eom_month_end_anchor_backward() -> None:
    assert _dates(
        "2024-01-15",
        "2024-12-31",
        Frequency.QUARTERLY,
        convention=BusinessDayConvention.NONE,
    ) == ["2024-01-15", "2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"]


def test_eom_leap_year_schedule() -> None:
    assert _dates(
        "2024-02-29",
        "2029-02-28",
        Frequency.ANNUAL,
        eom=True,
    ) == [
        "2024-02-29",
        "2025-02-28",
        "2026-03-02",
        "2027-03-01",
        "2028-02-29",
        "2029-02-28",
    ]


def test_front_and_back_stubs() -> None:
    assert _dates("2024-01-10", "2026-01-15", Frequency.SEMIANNUAL) == [
        "2024-01-10",
        "2024-01-16",
        "2024-07-15",
        "2025-01-15",
        "2025-07-15",
        "2026-01-15",
    ]
    assert _dates(
        "2024-01-15",
        "2026-04-15",
        Frequency.SEMIANNUAL,
        ScheduleDirection.FORWARD,
    ) == [
        "2024-01-16",
        "2024-07-15",
        "2025-01-15",
        "2025-07-15",
        "2026-01-15",
        "2026-04-15",
    ]


def test_schedule_metadata_and_periods() -> None:
    schedule = generate_schedule(
        date(2024, 1, 15),
        date(2026, 1, 15),
        Frequency.SEMIANNUAL,
        get_calendar(CalendarName.UK),
        BusinessDayConvention.MODIFIED_FOLLOWING,
        end_of_month=True,
    )
    assert schedule.calendar.name == "UK"
    assert schedule.frequency is Frequency.SEMIANNUAL
    assert schedule.business_day_convention is BusinessDayConvention.MODIFIED_FOLLOWING
    assert schedule.end_of_month is True
    assert len(schedule.periods()) == len(schedule.dates) - 1


def test_invalid_schedule_dates() -> None:
    with pytest.raises(ScheduleError):
        generate_schedule(
            date(2024, 1, 15),
            date(2024, 1, 15),
            Frequency.ANNUAL,
            get_calendar(CalendarName.US),
        )


def test_unadjusted_dates_for_none_convention() -> None:
    schedule = generate_schedule(
        date(2024, 1, 15),
        date(2025, 1, 15),
        Frequency.SEMIANNUAL,
        get_calendar(CalendarName.US),
        BusinessDayConvention.NONE,
    )
    assert schedule.unadjusted_dates == schedule.dates
