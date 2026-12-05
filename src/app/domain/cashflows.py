from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache

from app.domain.day_count import get_day_count, icma_schedule_year_fraction
from app.domain.enums import DayCountConvention, Frequency
from app.domain.schedule import Schedule


class CashFlowError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class CashFlow:
    payment_date: date
    accrual_start: date
    accrual_end: date
    year_fraction: Decimal
    coupon_amount: Decimal
    principal_amount: Decimal
    notional: Decimal

    @property
    def total_amount(self) -> Decimal:
        return self.coupon_amount + self.principal_amount


def _coupon(
    notional: Decimal,
    coupon_rate: Decimal,
    day_count: DayCountConvention,
    start: date,
    end: date,
    frequency: Frequency,
    schedule: Schedule | None = None,
) -> tuple[Decimal, Decimal]:
    if day_count is DayCountConvention.ACT_ACT_ICMA and schedule is not None:
        year_fraction = icma_schedule_year_fraction(schedule, start, end)
    else:
        year_fraction = get_day_count(day_count).year_fraction(
            start,
            end,
            ref_start=start,
            ref_end=end,
            frequency=frequency,
        )
    return notional * coupon_rate * year_fraction, year_fraction


@lru_cache(maxsize=8192)
def _fraction_template(
    schedule: Schedule,
    day_count: DayCountConvention,
    frequency: Frequency,
) -> tuple[tuple[date, date, Decimal], ...]:
    return tuple(
        (
            start,
            end,
            _coupon(
                Decimal(1),
                Decimal(1),
                day_count,
                start,
                end,
                frequency,
                schedule,
            )[1],
        )
        for start, end in schedule.periods()
    )


def fraction_template(
    schedule: Schedule,
    day_count: DayCountConvention,
    frequency: Frequency,
) -> tuple[tuple[date, date, Decimal], ...]:
    return _fraction_template(schedule, day_count, frequency)


def fixed_rate_bullet_cashflows(
    schedule: Schedule,
    notional: Decimal,
    coupon_rate: Decimal,
    day_count: DayCountConvention,
    frequency: Frequency,
) -> tuple[CashFlow, ...]:
    if notional <= 0:
        raise CashFlowError("notional must be positive")
    cashflows: list[CashFlow] = []
    last_index = len(schedule.dates) - 1
    for index, (start, end, year_fraction) in enumerate(
        _fraction_template(schedule, day_count, frequency), start=1
    ):
        coupon_amount = notional * coupon_rate * year_fraction
        principal_amount = notional if index == last_index else Decimal(0)
        cashflows.append(
            CashFlow(
                payment_date=end,
                accrual_start=start,
                accrual_end=end,
                year_fraction=year_fraction,
                coupon_amount=coupon_amount,
                principal_amount=principal_amount,
                notional=notional,
            )
        )
    return validate_cashflows(cashflows)


def zero_coupon_cashflows(
    effective_date: date,
    maturity_date: date,
    notional: Decimal,
    day_count: DayCountConvention,
    frequency: Frequency,
) -> tuple[CashFlow, ...]:
    if notional <= 0:
        raise CashFlowError("notional must be positive")
    if effective_date >= maturity_date:
        raise CashFlowError("effective date must be before maturity date")
    year_fraction = get_day_count(day_count).year_fraction(
        effective_date,
        maturity_date,
        ref_start=effective_date,
        ref_end=maturity_date,
        frequency=frequency,
    )
    return validate_cashflows(
        [
            CashFlow(
                payment_date=maturity_date,
                accrual_start=effective_date,
                accrual_end=maturity_date,
                year_fraction=year_fraction,
                coupon_amount=Decimal(0),
                principal_amount=notional,
                notional=notional,
            )
        ]
    )


def amortizing_cashflows(
    schedule: Schedule,
    notional: Decimal,
    coupon_rate: Decimal,
    day_count: DayCountConvention,
    frequency: Frequency,
    principal_payments: tuple[Decimal, ...],
) -> tuple[CashFlow, ...]:
    if notional <= 0:
        raise CashFlowError("notional must be positive")
    periods = schedule.periods()
    if len(principal_payments) != len(periods):
        raise CashFlowError("one principal payment is required per coupon period")
    if any(payment < 0 for payment in principal_payments):
        raise CashFlowError("principal payments must be non-negative")
    if sum(principal_payments, Decimal(0)) != notional:
        raise CashFlowError("principal payments must sum to the notional")

    outstanding = notional
    cashflows: list[CashFlow] = []
    template = _fraction_template(schedule, day_count, frequency)
    for (start, end, year_fraction), principal_amount in zip(
        template, principal_payments, strict=True
    ):
        if principal_amount > outstanding:
            raise CashFlowError("principal payment exceeds outstanding notional")
        coupon_amount = outstanding * coupon_rate * year_fraction
        outstanding -= principal_amount
        cashflows.append(
            CashFlow(
                payment_date=end,
                accrual_start=start,
                accrual_end=end,
                year_fraction=year_fraction,
                coupon_amount=coupon_amount,
                principal_amount=principal_amount,
                notional=outstanding + principal_amount,
            )
        )
    if outstanding != 0:
        raise CashFlowError("principal payments did not amortize the full notional")
    return validate_cashflows(cashflows)


def validate_cashflows(cashflows: list[CashFlow] | tuple[CashFlow, ...]) -> tuple[CashFlow, ...]:
    if not cashflows:
        raise CashFlowError("at least one cash flow is required")
    for cashflow in cashflows:
        if cashflow.payment_date <= cashflow.accrual_start:
            raise CashFlowError("payment date must be after accrual start")
        if cashflow.accrual_end != cashflow.payment_date:
            raise CashFlowError("accrual end must equal payment date")
        if cashflow.year_fraction < 0:
            raise CashFlowError("year fraction must be non-negative")
        if cashflow.coupon_amount.is_nan() or cashflow.principal_amount.is_nan():
            raise CashFlowError("cash-flow amounts must not be NaN")
        if cashflow.principal_amount < 0:
            raise CashFlowError("principal amount must be non-negative")
        if cashflow.notional <= 0:
            raise CashFlowError("cash-flow notional must be positive")
    for previous, current in zip(cashflows, cashflows[1:], strict=False):
        if current.payment_date <= previous.payment_date:
            raise CashFlowError("cash flows must be strictly ordered by payment date")
    return tuple(cashflows)
