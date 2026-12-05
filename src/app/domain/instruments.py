from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache

from app.domain.business_day import settlement_date
from app.domain.calendars import get_calendar
from app.domain.cashflows import (
    CashFlow,
    amortizing_cashflows,
    fixed_rate_bullet_cashflows,
    zero_coupon_cashflows,
)
from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
    InstrumentType,
    ScheduleDirection,
)
from app.domain.schedule import Schedule, generate_schedule


@lru_cache(maxsize=16_384)
def _cached_schedule(
    effective_date: date,
    maturity_date: date,
    frequency: Frequency,
    calendar: CalendarName,
    business_day_convention: BusinessDayConvention,
    termination_business_day_convention: BusinessDayConvention | None,
    end_of_month: bool,
    direction: ScheduleDirection,
) -> Schedule:
    return generate_schedule(
        effective_date,
        maturity_date,
        frequency,
        get_calendar(calendar),
        business_day_convention,
        termination_business_day_convention=termination_business_day_convention,
        end_of_month=end_of_month,
        direction=direction,
    )


def _validate_common(
    effective_date: date,
    maturity_date: date,
    notional: Decimal,
    settlement_days: int,
) -> None:
    if effective_date >= maturity_date:
        raise ValueError("effective date must be before maturity date")
    if notional <= 0:
        raise ValueError("notional must be positive")
    if settlement_days not in (0, 1, 2):
        raise ValueError("settlement_days must be 0, 1, or 2")


@dataclass(frozen=True, slots=True)
class FixedRateBulletBond:
    name: str
    effective_date: date
    maturity_date: date
    notional: Decimal
    coupon_rate: Decimal
    frequency: Frequency
    day_count: DayCountConvention
    calendar: CalendarName
    business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING
    termination_business_day_convention: BusinessDayConvention | None = None
    end_of_month: bool = False
    schedule_direction: ScheduleDirection = ScheduleDirection.BACKWARD
    settlement_days: int = 2

    instrument_type = InstrumentType.FIXED_RATE_BULLET

    def __post_init__(self) -> None:
        _validate_common(
            self.effective_date, self.maturity_date, self.notional, self.settlement_days
        )
        if not self.coupon_rate.is_finite():
            raise ValueError("coupon rate must be finite")

    def schedule(self) -> Schedule:
        return _cached_schedule(
            self.effective_date,
            self.maturity_date,
            self.frequency,
            self.calendar,
            self.business_day_convention,
            self.termination_business_day_convention,
            self.end_of_month,
            self.schedule_direction,
        )

    def cashflows(self) -> tuple[CashFlow, ...]:
        return fixed_rate_bullet_cashflows(
            self.schedule(),
            self.notional,
            self.coupon_rate,
            self.day_count,
            self.frequency,
        )

    def settlement_date(self, trade_date: date) -> date:
        return settlement_date(trade_date, self.settlement_days, get_calendar(self.calendar))


@dataclass(frozen=True, slots=True)
class ZeroCouponBond:
    name: str
    effective_date: date
    maturity_date: date
    notional: Decimal
    day_count: DayCountConvention
    calendar: CalendarName
    business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING
    termination_business_day_convention: BusinessDayConvention | None = None
    settlement_days: int = 2
    frequency: Frequency = Frequency.SEMIANNUAL

    instrument_type = InstrumentType.ZERO_COUPON

    def __post_init__(self) -> None:
        _validate_common(
            self.effective_date, self.maturity_date, self.notional, self.settlement_days
        )

    def schedule(self) -> Schedule:
        maturity = self.maturity_date
        if self.termination_business_day_convention is not None:
            from app.domain.business_day import adjust

            maturity = adjust(
                self.maturity_date,
                self.termination_business_day_convention,
                get_calendar(self.calendar),
            )
        return Schedule(
            unadjusted_dates=(self.effective_date, maturity),
            dates=(self.effective_date, maturity),
            calendar=get_calendar(self.calendar),
            frequency=self.frequency,
            business_day_convention=self.business_day_convention,
            end_of_month=False,
        )

    def cashflows(self) -> tuple[CashFlow, ...]:
        return zero_coupon_cashflows(
            self.schedule().effective_date,
            self.schedule().maturity_date,
            self.notional,
            self.day_count,
            self.frequency,
        )

    def settlement_date(self, trade_date: date) -> date:
        return settlement_date(trade_date, self.settlement_days, get_calendar(self.calendar))


@dataclass(frozen=True, slots=True)
class AmortizingBond:
    name: str
    effective_date: date
    maturity_date: date
    notional: Decimal
    coupon_rate: Decimal
    principal_payments: tuple[Decimal, ...]
    frequency: Frequency
    day_count: DayCountConvention
    calendar: CalendarName
    business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING
    termination_business_day_convention: BusinessDayConvention | None = None
    end_of_month: bool = False
    schedule_direction: ScheduleDirection = ScheduleDirection.BACKWARD
    settlement_days: int = 2

    instrument_type = InstrumentType.AMORTIZING

    def __post_init__(self) -> None:
        _validate_common(
            self.effective_date, self.maturity_date, self.notional, self.settlement_days
        )
        if not self.coupon_rate.is_finite():
            raise ValueError("coupon rate must be finite")
        if any(payment < 0 for payment in self.principal_payments):
            raise ValueError("principal payments must be non-negative")
        if sum(self.principal_payments, Decimal(0)) != self.notional:
            raise ValueError("principal payments must sum to the notional")

    def schedule(self) -> Schedule:
        return _cached_schedule(
            self.effective_date,
            self.maturity_date,
            self.frequency,
            self.calendar,
            self.business_day_convention,
            self.termination_business_day_convention,
            self.end_of_month,
            self.schedule_direction,
        )

    def cashflows(self) -> tuple[CashFlow, ...]:
        return amortizing_cashflows(
            self.schedule(),
            self.notional,
            self.coupon_rate,
            self.day_count,
            self.frequency,
            self.principal_payments,
        )

    def settlement_date(self, trade_date: date) -> date:
        return settlement_date(trade_date, self.settlement_days, get_calendar(self.calendar))


Bond = FixedRateBulletBond | ZeroCouponBond | AmortizingBond
