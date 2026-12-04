from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from decimal import Decimal

from app.domain.business_day import advance_months
from app.domain.date_utils import add_months, is_end_of_month
from app.domain.enums import DayCountConvention, Frequency
from app.domain.registry import Registry
from app.domain.schedule import Schedule


class DayCount(ABC):
    convention: DayCountConvention

    @abstractmethod
    def year_fraction(
        self,
        start: date,
        end: date,
        *,
        ref_start: date | None = None,
        ref_end: date | None = None,
        frequency: Frequency | None = None,
    ) -> Decimal:
        raise NotImplementedError


class Actual360(DayCount):
    convention = DayCountConvention.ACT_360

    def year_fraction(
        self,
        start: date,
        end: date,
        *,
        ref_start: date | None = None,
        ref_end: date | None = None,
        frequency: Frequency | None = None,
    ) -> Decimal:
        return Decimal((end - start).days) / Decimal(360)


class Actual365Fixed(DayCount):
    convention = DayCountConvention.ACT_365F

    def year_fraction(
        self,
        start: date,
        end: date,
        *,
        ref_start: date | None = None,
        ref_end: date | None = None,
        frequency: Frequency | None = None,
    ) -> Decimal:
        return Decimal((end - start).days) / Decimal(365)


def _thirty_360_us_days(start: date, end: date) -> int:
    start_day = start.day
    end_day = end.day
    start_feb_end = start.month == 2 and is_end_of_month(start)
    end_feb_end = end.month == 2 and is_end_of_month(end)

    if start_feb_end:
        start_day = 30
    if start_feb_end and end_feb_end:
        end_day = 30
    if start_day == 31:
        start_day = 30
    if end_day == 31 and start_day >= 30:
        end_day = 30

    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (end_day - start_day)


class Thirty360US(DayCount):
    convention = DayCountConvention.THIRTY_360_US

    def year_fraction(
        self,
        start: date,
        end: date,
        *,
        ref_start: date | None = None,
        ref_end: date | None = None,
        frequency: Frequency | None = None,
    ) -> Decimal:
        if end < start:
            return -self.year_fraction(start, end)
        return Decimal(_thirty_360_us_days(start, end)) / Decimal(360)


class ThirtyE360(DayCount):
    convention = DayCountConvention.THIRTY_E_360

    def year_fraction(
        self,
        start: date,
        end: date,
        *,
        ref_start: date | None = None,
        ref_end: date | None = None,
        frequency: Frequency | None = None,
    ) -> Decimal:
        if end < start:
            return -self.year_fraction(start, end)
        start_day = 30 if start.day == 31 else start.day
        end_day = 30 if end.day == 31 else end.day
        days = (
            360 * (end.year - start.year) + 30 * (end.month - start.month) + (end_day - start_day)
        )
        return Decimal(days) / Decimal(360)


class ActualActualICMA(DayCount):
    convention = DayCountConvention.ACT_ACT_ICMA

    def year_fraction(
        self,
        start: date,
        end: date,
        *,
        ref_start: date | None = None,
        ref_end: date | None = None,
        frequency: Frequency | None = None,
    ) -> Decimal:
        _ = frequency
        return _old_isma_year_fraction(
            start,
            end,
            ref_start or start,
            ref_end or end,
        )


def _old_isma_year_fraction(
    start: date,
    end: date,
    ref_start: date,
    ref_end: date,
) -> Decimal:
    if start == end:
        return Decimal(0)
    if end < start:
        return -_old_isma_year_fraction(end, start, ref_start, ref_end)
    if ref_end <= ref_start or ref_end <= start:
        raise ValueError("invalid ICMA reference period")
    months = _lround(12.0 * float((ref_end - ref_start).days) / 365.0)
    if months == 0:
        ref_start = start
        ref_end = add_months(start, 12)
        months = 12
    period = Decimal(months) / Decimal(12)
    if end <= ref_end:
        if start >= ref_start:
            return period * Decimal((end - start).days) / Decimal((ref_end - ref_start).days)
        previous_ref = add_months(ref_start, -months)
        if end > ref_start:
            return _old_isma_year_fraction(
                start, ref_start, previous_ref, ref_start
            ) + _old_isma_year_fraction(ref_start, end, ref_start, ref_end)
        return _old_isma_year_fraction(start, end, previous_ref, ref_start)
    if ref_start > start:
        raise ValueError("invalid ICMA dates: reference period starts after accrual")
    total = _old_isma_year_fraction(start, ref_end, ref_start, ref_end)
    index = 0
    while True:
        new_ref_start = add_months(ref_end, months * index)
        new_ref_end = add_months(ref_end, months * (index + 1))
        if end < new_ref_end:
            break
        total += period
        index += 1
        if index > 10_000:
            raise ValueError("ICMA reference period iteration exceeded limit")
    total += _old_isma_year_fraction(new_ref_start, end, new_ref_start, new_ref_end)
    return total


def _lround(value: float) -> int:
    return int(value + 0.5)


def _is_regular_period(
    schedule: Schedule,
    first_index: int,
) -> bool:
    unadjusted = schedule.unadjusted_dates
    anchor = unadjusted[first_index]
    eom = schedule.end_of_month and is_end_of_month(anchor)
    return (
        add_months(anchor, schedule.frequency.months, end_of_month=eom)
        == unadjusted[first_index + 1]
    )


def icma_reference_dates(schedule: Schedule) -> tuple[date, ...]:
    dates = list(schedule.dates)
    if len(dates) < 2:
        return tuple(dates)
    months = schedule.frequency.months
    convention = schedule.business_day_convention
    if not _is_regular_period(schedule, 0):
        first_coupon = dates[1]
        notional_first = advance_months(
            first_coupon,
            -months,
            schedule.calendar,
            convention,
            schedule.end_of_month,
        )
        dates[0] = notional_first
        if notional_first > schedule.dates[0]:
            prior = advance_months(
                notional_first,
                -months,
                schedule.calendar,
                convention,
                schedule.end_of_month,
            )
            dates.insert(0, prior)
    if not _is_regular_period(schedule, len(schedule.unadjusted_dates) - 2):
        notional_last = advance_months(
            dates[-2],
            months,
            schedule.calendar,
            convention,
            schedule.end_of_month,
        )
        dates[-1] = notional_last
        if notional_last < schedule.dates[-1]:
            following = advance_months(
                notional_last,
                months,
                schedule.calendar,
                convention,
                schedule.end_of_month,
            )
            dates.append(following)
    return tuple(dates)


def icma_schedule_year_fraction(schedule: Schedule, start: date, end: date) -> Decimal:
    if end < start:
        return -icma_schedule_year_fraction(schedule, end, start)
    if start == end:
        return Decimal(0)
    reference_dates = icma_reference_dates(schedule)
    if start < reference_dates[0] or end > reference_dates[-1]:
        raise ValueError("accrual interval lies outside the ICMA reference schedule")
    fraction = Decimal(0)
    for ref_start, ref_end in zip(reference_dates, reference_dates[1:], strict=False):
        overlap_start = max(start, ref_start)
        overlap_end = min(end, ref_end)
        if overlap_end <= overlap_start:
            continue
        reference_days = (ref_end - ref_start).days
        if reference_days < 16:
            coupons_per_year = 1
            reference_days = (add_months(overlap_start, 12) - overlap_start).days
        else:
            months = _lround(12.0 * reference_days / 365.0)
            coupons_per_year = _lround(12.0 / float(months))
        fraction += Decimal((overlap_end - overlap_start).days) / (
            Decimal(reference_days) * Decimal(coupons_per_year)
        )
    return fraction


DAY_COUNTS: Registry[DayCount] = Registry("day count")
DAY_COUNTS.register(DayCountConvention.ACT_360.value, Actual360())
DAY_COUNTS.register(DayCountConvention.ACT_365F.value, Actual365Fixed())
DAY_COUNTS.register(DayCountConvention.ACT_ACT_ICMA.value, ActualActualICMA())
DAY_COUNTS.register(DayCountConvention.THIRTY_360_US.value, Thirty360US())
DAY_COUNTS.register(DayCountConvention.THIRTY_E_360.value, ThirtyE360())


def get_day_count(convention: str | DayCountConvention) -> DayCount:
    return DAY_COUNTS.get(str(convention))


def year_fraction(
    convention: str | DayCountConvention,
    start: date,
    end: date,
    *,
    ref_start: date | None = None,
    ref_end: date | None = None,
    frequency: Frequency | None = None,
) -> Decimal:
    return get_day_count(convention).year_fraction(
        start,
        end,
        ref_start=ref_start,
        ref_end=ref_end,
        frequency=frequency,
    )
