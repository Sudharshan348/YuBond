from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.domain.business_day import adjust
from app.domain.calendars import Calendar
from app.domain.date_utils import add_months, is_end_of_month
from app.domain.enums import BusinessDayConvention, Frequency, ScheduleDirection


class ScheduleError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Schedule:
    unadjusted_dates: tuple[date, ...]
    dates: tuple[date, ...]
    calendar: Calendar
    frequency: Frequency
    business_day_convention: BusinessDayConvention
    end_of_month: bool

    @property
    def effective_date(self) -> date:
        return self.dates[0]

    @property
    def maturity_date(self) -> date:
        return self.dates[-1]

    def periods(self) -> tuple[tuple[date, date], ...]:
        return tuple(zip(self.dates, self.dates[1:], strict=False))


def _unadjusted_forward(
    effective_date: date,
    maturity_date: date,
    frequency: Frequency,
    end_of_month: bool,
) -> list[date]:
    eom_active = end_of_month and is_end_of_month(effective_date)
    dates = [effective_date]
    step = 1
    while True:
        following = add_months(
            effective_date,
            frequency.months * step,
            end_of_month=eom_active,
        )
        if following >= maturity_date:
            if following == maturity_date:
                dates.append(following)
            break
        dates.append(following)
        step += 1
    if dates[-1] != maturity_date:
        dates.append(maturity_date)
    return dates


def _unadjusted_backward(
    effective_date: date,
    maturity_date: date,
    frequency: Frequency,
    end_of_month: bool,
) -> list[date]:
    eom_active = end_of_month and is_end_of_month(maturity_date)
    reversed_dates = [maturity_date]
    step = 1
    while True:
        previous = add_months(
            maturity_date,
            -frequency.months * step,
            end_of_month=eom_active,
        )
        if previous <= effective_date:
            if previous == effective_date:
                reversed_dates.append(previous)
            break
        reversed_dates.append(previous)
        step += 1
    dates = list(reversed(reversed_dates))
    if dates[0] != effective_date:
        dates.insert(0, effective_date)
    return dates


def generate_schedule(
    effective_date: date,
    maturity_date: date,
    frequency: Frequency,
    calendar: Calendar,
    business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING,
    *,
    termination_business_day_convention: BusinessDayConvention | None = None,
    end_of_month: bool = False,
    direction: ScheduleDirection = ScheduleDirection.BACKWARD,
) -> Schedule:
    if effective_date >= maturity_date:
        raise ScheduleError("effective date must be before maturity date")
    if frequency.months <= 0:
        raise ScheduleError("frequency must be positive")

    if direction is ScheduleDirection.BACKWARD:
        unadjusted = _unadjusted_backward(effective_date, maturity_date, frequency, end_of_month)
    elif direction is ScheduleDirection.FORWARD:
        unadjusted = _unadjusted_forward(effective_date, maturity_date, frequency, end_of_month)
    else:
        raise ScheduleError(f"unsupported schedule direction: {direction}")

    termination_convention = termination_business_day_convention or business_day_convention
    adjusted: list[date] = []
    for index, value in enumerate(unadjusted):
        convention = (
            termination_convention if index == len(unadjusted) - 1 else business_day_convention
        )
        candidate = adjust(value, convention, calendar)
        if adjusted and candidate == adjusted[-1]:
            continue
        adjusted.append(candidate)

    if len(adjusted) < 2:
        raise ScheduleError("schedule must contain at least two dates")
    for first, second in zip(adjusted, adjusted[1:], strict=False):
        if second <= first:
            raise ScheduleError("adjusted schedule dates must be strictly increasing")
    if adjusted[0] != adjust(effective_date, business_day_convention, calendar):
        raise ScheduleError("schedule does not begin at the adjusted effective date")
    if adjusted[-1] != adjust(maturity_date, termination_convention, calendar):
        raise ScheduleError("schedule does not end at the adjusted maturity date")

    return Schedule(
        unadjusted_dates=tuple(unadjusted),
        dates=tuple(adjusted),
        calendar=calendar,
        frequency=frequency,
        business_day_convention=business_day_convention,
        end_of_month=end_of_month,
    )
