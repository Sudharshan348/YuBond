from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.domain.cashflows import fraction_template
from app.domain.day_count import get_day_count, icma_schedule_year_fraction
from app.domain.enums import DayCountConvention, Frequency
from app.domain.instruments import (
    AmortizingBond,
    Bond,
    FixedRateBulletBond,
    ZeroCouponBond,
)
from app.domain.schedule import Schedule
from app.pricing.yield_solver import PreparedCashflows, YieldConvention


@dataclass(frozen=True, slots=True)
class PricingInput:
    schedule: Schedule
    prepared: PreparedCashflows
    accrued_per_100: float
    frequency: Frequency


def _partial_fraction(
    day_count: DayCountConvention,
    schedule: Schedule,
    start: date,
    settlement: date,
    end: date,
    frequency: Frequency,
) -> float:
    if day_count is DayCountConvention.ACT_ACT_ICMA:
        return float(icma_schedule_year_fraction(schedule, start, settlement))
    return float(
        get_day_count(day_count).year_fraction(
            start,
            settlement,
            ref_start=start,
            ref_end=end,
            frequency=frequency,
        )
    )


def _prepared(
    dates: list[date],
    amounts: list[float],
    settlement: date,
    day_count: DayCountConvention,
) -> PreparedCashflows:
    if day_count is DayCountConvention.ACT_365F:
        times = tuple((value - settlement).days / 365.0 for value in dates)
    else:
        counter = get_day_count(day_count)
        times = tuple(float(counter.year_fraction(settlement, value)) for value in dates)
    return PreparedCashflows(
        dates=tuple(dates),
        amounts=tuple(amounts),
        times=times,
    )


def prepare_for_pricing(
    instrument: Bond,
    settlement: date,
    yield_convention: YieldConvention,
) -> PricingInput:
    schedule = instrument.schedule()
    frequency = Frequency.ANNUAL if isinstance(instrument, ZeroCouponBond) else instrument.frequency
    if isinstance(instrument, ZeroCouponBond):
        zero_dates = [schedule.maturity_date] if schedule.maturity_date > settlement else []
        zero_amounts = [100.0] if zero_dates else []
        return PricingInput(
            schedule=schedule,
            prepared=_prepared(zero_dates, zero_amounts, settlement, yield_convention.day_count),
            accrued_per_100=0.0,
            frequency=frequency,
        )

    rate = float(instrument.coupon_rate)
    template = fraction_template(
        schedule,
        instrument.day_count,
        instrument.frequency,
    )
    if isinstance(instrument, FixedRateBulletBond):
        principal_ratios = [0.0] * (len(template) - 1) + [1.0]
        opening_ratio = 1.0
        dates: list[date] = []
        amounts: list[float] = []
        accrued = 0.0
        for (start, end, year_fraction), principal_ratio in zip(
            template, principal_ratios, strict=True
        ):
            coupon = opening_ratio * rate * 100.0 * float(year_fraction)
            principal = principal_ratio * 100.0
            if end > settlement:
                dates.append(end)
                amounts.append(coupon + principal)
            if start <= settlement < end:
                accrued = (
                    opening_ratio
                    * rate
                    * 100.0
                    * _partial_fraction(
                        instrument.day_count,
                        schedule,
                        start,
                        settlement,
                        end,
                        instrument.frequency,
                    )
                )
            opening_ratio -= principal_ratio
        return PricingInput(
            schedule=schedule,
            prepared=_prepared(dates, amounts, settlement, yield_convention.day_count),
            accrued_per_100=accrued,
            frequency=frequency,
        )

    if isinstance(instrument, AmortizingBond):
        notional = float(instrument.notional)
        opening = notional
        amort_dates: list[date] = []
        amort_amounts: list[float] = []
        accrued = 0.0
        for (start, end, year_fraction), principal_amount in zip(
            template, instrument.principal_payments, strict=True
        ):
            opening_ratio = opening / notional
            coupon = opening_ratio * rate * 100.0 * float(year_fraction)
            principal = float(principal_amount) / notional * 100.0
            if end > settlement:
                amort_dates.append(end)
                amort_amounts.append(coupon + principal)
            if start <= settlement < end:
                accrued = (
                    opening_ratio
                    * rate
                    * 100.0
                    * _partial_fraction(
                        instrument.day_count,
                        schedule,
                        start,
                        settlement,
                        end,
                        instrument.frequency,
                    )
                )
            opening -= float(principal_amount)
        return PricingInput(
            schedule=schedule,
            prepared=_prepared(amort_dates, amort_amounts, settlement, yield_convention.day_count),
            accrued_per_100=accrued,
            frequency=frequency,
        )
    raise TypeError(f"unsupported instrument: {type(instrument)!r}")
