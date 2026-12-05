from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import date

from app.domain.day_count import get_day_count, icma_schedule_year_fraction
from app.domain.enums import DayCountConvention, Frequency
from app.domain.instruments import (
    AmortizingBond,
    Bond,
    FixedRateBulletBond,
    ZeroCouponBond,
)
from app.marketdata.curve import DiscountCurve
from app.pricing.yield_solver import (
    RiskMetrics,
    YieldConvention,
    risk_metrics,
    solve_yield,
)


class PricingError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class PriceResult:
    clean_price: float
    dirty_price: float
    accrued_interest: float
    ytm: float
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float
    settlement_date: date
    spread: float = 0.0


def accrued_amount(instrument: Bond, settlement: date) -> float:
    if isinstance(instrument, ZeroCouponBond):
        return 0.0
    schedule = instrument.schedule()
    if settlement <= schedule.dates[0] or settlement >= schedule.maturity_date:
        return 0.0
    cashflows = instrument.cashflows()
    for cashflow, (start, end) in zip(cashflows, schedule.periods(), strict=True):
        if settlement == end:
            return 0.0
        if start <= settlement < end:
            if isinstance(instrument, FixedRateBulletBond | AmortizingBond):
                if instrument.day_count is DayCountConvention.ACT_ACT_ICMA:
                    year_fraction = icma_schedule_year_fraction(schedule, start, settlement)
                else:
                    year_fraction = get_day_count(instrument.day_count).year_fraction(
                        start,
                        settlement,
                        ref_start=start,
                        ref_end=end,
                        frequency=instrument.frequency,
                    )
                return float(cashflow.notional * instrument.coupon_rate * year_fraction)
            return 0.0
    return 0.0


def _yield_frequency(instrument: Bond) -> Frequency:
    if isinstance(instrument, ZeroCouponBond):
        return Frequency.ANNUAL
    return instrument.frequency


def price_bond(
    instrument: Bond,
    curve: DiscountCurve,
    trade_date: date,
    *,
    spread: float = 0.0,
    yield_convention: YieldConvention | None = None,
) -> PriceResult:
    if not math.isfinite(spread):
        raise PricingError("spread must be finite")
    settlement = instrument.settlement_date(trade_date)
    if settlement < curve.as_of:
        raise PricingError("settlement cannot precede the curve reference date")
    schedule = instrument.schedule()
    if settlement >= schedule.maturity_date:
        raise PricingError("settlement must be before maturity")
    if settlement > curve.pillar_dates[-1]:
        raise PricingError("curve does not extend to the settlement date")

    cashflows = instrument.cashflows()
    notional = float(instrument.notional)
    if notional <= 0:
        raise PricingError("notional must be positive")
    df_settlement = curve.discount(settlement)
    dirty_amount = 0.0
    yield_cashflows: list[tuple[date, float]] = []
    for cashflow in cashflows:
        if cashflow.payment_date <= settlement:
            continue
        discount = curve.discount(cashflow.payment_date) / df_settlement
        if spread:
            discount *= math.exp(-spread * (cashflow.payment_date - settlement).days / 365.0)
        amount = float(cashflow.total_amount)
        dirty_amount += amount * discount
        yield_cashflows.append((cashflow.payment_date, amount / notional * 100.0))
    if not yield_cashflows:
        raise PricingError("no cash flows remain after settlement")

    dirty_price = dirty_amount / notional * 100.0
    accrued_currency = accrued_amount(instrument, settlement)
    accrued_price = accrued_currency / notional * 100.0
    clean_price = dirty_price - accrued_price
    if not all(math.isfinite(value) for value in (clean_price, dirty_price, accrued_price)):
        raise PricingError("pricing produced a non-finite result")

    frequency = _yield_frequency(instrument)
    convention = yield_convention or YieldConvention()
    if convention.frequency is None:
        convention = replace(convention, frequency=frequency)
    solve_frequency = convention.frequency or frequency
    ytm = solve_yield(
        clean_price,
        accrued_price,
        yield_cashflows,
        settlement,
        convention,
        solve_frequency,
    )
    risk = risk_metrics(
        yield_cashflows,
        settlement,
        ytm,
        convention,
        solve_frequency,
    )
    return PriceResult(
        clean_price=clean_price,
        dirty_price=dirty_price,
        accrued_interest=accrued_price,
        ytm=ytm,
        macaulay_duration=risk.macaulay_duration,
        modified_duration=risk.modified_duration,
        convexity=risk.convexity,
        dv01=risk.dv01,
        settlement_date=settlement,
        spread=spread,
    )


def risk_from_result(result: PriceResult) -> RiskMetrics:
    return RiskMetrics(
        dirty_price=result.dirty_price,
        macaulay_duration=result.macaulay_duration,
        modified_duration=result.modified_duration,
        convexity=result.convexity,
        dv01=result.dv01,
    )
