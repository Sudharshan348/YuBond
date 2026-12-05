from __future__ import annotations

from enum import StrEnum


class DayCountConvention(StrEnum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ICMA = "ACT/ACT ICMA"
    THIRTY_360_US = "30/360 US"
    THIRTY_E_360 = "30E/360"


class BusinessDayConvention(StrEnum):
    FOLLOWING = "Following"
    MODIFIED_FOLLOWING = "Modified Following"
    PRECEDING = "Preceding"
    NONE = "None"


class CalendarName(StrEnum):
    US = "US"
    UK = "UK"


class Frequency(StrEnum):
    ANNUAL = "annual"
    SEMIANNUAL = "semi_annual"
    QUARTERLY = "quarterly"
    MONTHLY = "monthly"

    @property
    def months(self) -> int:
        return {
            Frequency.ANNUAL: 12,
            Frequency.SEMIANNUAL: 6,
            Frequency.QUARTERLY: 3,
            Frequency.MONTHLY: 1,
        }[self]

    @property
    def per_year(self) -> int:
        return 12 // self.months


class ScheduleDirection(StrEnum):
    BACKWARD = "backward"
    FORWARD = "forward"


class InstrumentType(StrEnum):
    FIXED_RATE_BULLET = "fixed_rate_bullet"
    ZERO_COUPON = "zero_coupon"
    AMORTIZING = "amortizing"


class Compounding(StrEnum):
    COMPOUNDED = "compounded"
    CONTINUOUS = "continuous"


class InterpolationMethod(StrEnum):
    LOG_LINEAR = "log_linear"
