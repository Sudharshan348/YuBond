from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, timedelta
from functools import lru_cache

from app.domain.date_utils import (
    days_in_month,
    easter_sunday,
    last_weekday,
    nth_weekday,
    observed_date,
)
from app.domain.enums import CalendarName
from app.domain.registry import Registry

_US_SPECIAL_CLOSURES: frozenset[date] = frozenset(
    {
        date(1994, 4, 27),
        date(2001, 9, 11),
        date(2001, 9, 12),
        date(2001, 9, 13),
        date(2001, 9, 14),
        date(2004, 6, 11),
        date(2007, 1, 2),
        date(2012, 10, 29),
        date(2012, 10, 30),
        date(2018, 12, 5),
        date(2025, 1, 9),
    }
)

_UK_SPECIAL_CLOSURES: frozenset[date] = frozenset(
    {
        date(2002, 6, 3),
        date(2002, 6, 4),
        date(2011, 4, 29),
        date(2012, 6, 4),
        date(2012, 6, 5),
        date(2022, 6, 2),
        date(2022, 6, 3),
        date(2022, 9, 19),
        date(2023, 5, 8),
    }
)


def _us_fixed_holidays(year: int) -> set[date]:
    holidays = {
        observed_date(date(year, 1, 1)),
        observed_date(date(year, 6, 19)),
        observed_date(date(year, 7, 4)),
        observed_date(date(year, 11, 11)),
        observed_date(date(year, 12, 25)),
        nth_weekday(year, 1, 0, 3),
        nth_weekday(year, 2, 0, 3),
        last_weekday(year, 5, 0),
        nth_weekday(year, 9, 0, 1),
        nth_weekday(year, 10, 0, 2),
        nth_weekday(year, 11, 3, 4),
        easter_sunday(year) - timedelta(days=2),
    }
    if year < 2022:
        holidays.discard(observed_date(date(year, 6, 19)))
    return holidays


@lru_cache(maxsize=512)
def _us_holidays(year: int) -> frozenset[date]:
    candidates: set[date] = set()
    for candidate_year in (year - 1, year, year + 1):
        candidates.update(_us_fixed_holidays(candidate_year))
    candidates.update(d for d in _US_SPECIAL_CLOSURES if d.year == year)
    return frozenset(d for d in candidates if d.year == year)


def _uk_christmas_holidays(year: int) -> set[date]:
    christmas = date(year, 12, 25)
    boxing = date(year, 12, 26)
    holidays = {christmas, boxing}
    if christmas.weekday() in (5, 6):
        holidays.add(date(year, 12, 27))
    if boxing.weekday() in (5, 6):
        holidays.add(date(year, 12, 28))
    return holidays


def _uk_spring_bank_holiday(year: int) -> set[date]:
    if year == 2002:
        return {date(2002, 6, 3), date(2002, 6, 4)}
    if year == 2012:
        return {date(2012, 6, 4), date(2012, 6, 5)}
    if year == 2022:
        return {date(2022, 6, 2), date(2022, 6, 3)}
    return {last_weekday(year, 5, 0)}


def _uk_early_may_holiday(year: int) -> date:
    if year == 1995:
        return date(1995, 5, 8)
    if year == 2020:
        return date(2020, 5, 8)
    return nth_weekday(year, 5, 0, 1)


def _uk_new_year(year: int) -> date:
    value = date(year, 1, 1)
    if value.weekday() == 5:
        return value + timedelta(days=2)
    if value.weekday() == 6:
        return value + timedelta(days=1)
    return value


@lru_cache(maxsize=512)
def _uk_holidays(year: int) -> frozenset[date]:
    new_year = _uk_new_year(year)
    holidays: set[date] = {
        new_year,
        easter_sunday(year) - timedelta(days=2),
        easter_sunday(year) + timedelta(days=1),
        _uk_early_may_holiday(year),
        last_weekday(year, 8, 0),
    }
    holidays.update(_uk_spring_bank_holiday(year))
    holidays.update(_uk_christmas_holidays(year))
    holidays.update(d for d in _UK_SPECIAL_CLOSURES if d.year == year)
    return frozenset(d for d in holidays if d.year == year)


class Calendar(ABC):
    name: str

    @abstractmethod
    def _year_holidays(self, year: int) -> frozenset[date]:
        raise NotImplementedError

    def is_business_day(self, value: date) -> bool:
        return value.weekday() < 5 and value not in self._year_holidays(value.year)

    def holiday_list(self, start: date, end: date) -> tuple[date, ...]:
        if end < start:
            return ()
        holidays: set[date] = set()
        for year in range(start.year, end.year + 1):
            holidays.update(d for d in self._year_holidays(year) if start <= d <= end)
        return tuple(sorted(holidays))

    def end_of_month(self, value: date) -> date:
        candidate = date(value.year, value.month, days_in_month(value.year, value.month))
        while not self.is_business_day(candidate):
            candidate -= timedelta(days=1)
        return candidate

    def is_end_of_month(self, value: date) -> bool:
        return value == self.end_of_month(value)


class USCalendar(Calendar):
    name = CalendarName.US.value

    def _year_holidays(self, year: int) -> frozenset[date]:
        return _us_holidays(year)


class UKCalendar(Calendar):
    name = CalendarName.UK.value

    def _year_holidays(self, year: int) -> frozenset[date]:
        return _uk_holidays(year)


CALENDARS: Registry[Calendar] = Registry("calendar")
CALENDARS.register(CalendarName.US.value, USCalendar())
CALENDARS.register(CalendarName.UK.value, UKCalendar())


def get_calendar(name: str | CalendarName) -> Calendar:
    return CALENDARS.get(str(name))
