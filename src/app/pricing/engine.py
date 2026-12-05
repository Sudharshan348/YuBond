from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import date

from app.domain.enums import Frequency
from app.domain.instruments import Bond, ZeroCouponBond
from app.marketdata.curve import DiscountCurve
from app.pricing.fast import prepare_for_pricing
from app.pricing.yield_solver import (
    RiskMetrics,
    YieldConvention,
    risk_metrics_prepared,
    solve_yield_prepared,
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


def accrued_amount(
    instrument: Bond,
    settlement: date,
    analytics: object | None = None,
) -> float:
    _ = analytics
    if isinstance(instrument, ZeroCouponBond):
        return 0.0
    prepared = prepare_for_pricing(instrument, settlement, YieldConvention())
    return prepared.accrued_per_100 * float(instrument.notional) / 100.0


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
    if float(instrument.notional) <= 0:
        raise PricingError("notional must be positive")

    frequency = _yield_frequency(instrument)
    convention = yield_convention or YieldConvention()
    if convention.frequency is None:
        convention = replace(convention, frequency=frequency)
    solve_frequency = convention.frequency or frequency
    pricing_input = prepare_for_pricing(instrument, settlement, convention)
    prepared = pricing_input.prepared
    if not prepared.dates:
        raise PricingError("no cash flows remain after settlement")

    df_settlement = curve.discount(settlement)
    dirty_price = 0.0
    for payment_date, amount in zip(prepared.dates, prepared.amounts, strict=False):
        discount = curve.discount(payment_date) / df_settlement
        if spread:
            discount *= math.exp(-spread * (payment_date - settlement).days / 365.0)
        dirty_price += amount * discount
    accrued_price = pricing_input.accrued_per_100
    clean_price = dirty_price - accrued_price
    if not all(math.isfinite(value) for value in (clean_price, dirty_price, accrued_price)):
        raise PricingError("pricing produced a non-finite result")

    ytm = solve_yield_prepared(
        clean_price,
        accrued_price,
        prepared,
        convention,
        solve_frequency,
    )
    risk = risk_metrics_prepared(
        prepared,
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
