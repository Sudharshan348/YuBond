from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import typer

from app.config import get_settings
from app.domain.cashflows import CashFlow
from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
    InterpolationMethod,
    ScheduleDirection,
)
from app.domain.instruments import AmortizingBond, FixedRateBulletBond, ZeroCouponBond
from app.marketdata.bootstrap import CurveSpec, Deposit, Swap, bootstrap_curve
from app.pricing.engine import PriceResult, price_bond

app = typer.Typer(help="YuBond command-line interface", no_args_is_help=True)


def _decimal(value: str | int | Decimal) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _build_instrument(
    payload: dict[str, Any],
) -> FixedRateBulletBond | ZeroCouponBond | AmortizingBond:
    name = str(payload["name"])
    effective_date = date.fromisoformat(str(payload["effective_date"]))
    maturity_date = date.fromisoformat(str(payload["maturity_date"]))
    notional = _decimal(payload["notional"])
    calendar = CalendarName(str(payload["calendar"]))
    business_day_convention = BusinessDayConvention(
        str(payload.get("business_day_convention", "Following"))
    )
    terminated = payload.get("termination_business_day_convention")
    termination_business_day_convention = (
        BusinessDayConvention(str(terminated)) if terminated else None
    )
    settlement_days = int(payload.get("settlement_days", 2))
    instrument_type = str(payload["type"])
    if instrument_type == "fixed_rate_bullet":
        return FixedRateBulletBond(
            name=name,
            effective_date=effective_date,
            maturity_date=maturity_date,
            notional=notional,
            coupon_rate=_decimal(payload["coupon_rate"]),
            frequency=Frequency(str(payload["frequency"])),
            day_count=DayCountConvention(str(payload["day_count"])),
            calendar=calendar,
            business_day_convention=business_day_convention,
            termination_business_day_convention=termination_business_day_convention,
            end_of_month=bool(payload.get("end_of_month", False)),
            schedule_direction=ScheduleDirection(
                str(payload.get("schedule_direction", "backward"))
            ),
            settlement_days=settlement_days,
        )
    if instrument_type == "zero_coupon":
        return ZeroCouponBond(
            name=name,
            effective_date=effective_date,
            maturity_date=maturity_date,
            notional=notional,
            day_count=DayCountConvention(str(payload["day_count"])),
            calendar=calendar,
            business_day_convention=business_day_convention,
            termination_business_day_convention=termination_business_day_convention,
            settlement_days=settlement_days,
            frequency=Frequency(str(payload.get("frequency", "semi_annual"))),
        )
    if instrument_type == "amortizing":
        return AmortizingBond(
            name=name,
            effective_date=effective_date,
            maturity_date=maturity_date,
            notional=notional,
            coupon_rate=_decimal(payload["coupon_rate"]),
            principal_payments=tuple(_decimal(value) for value in payload["principal_payments"]),
            frequency=Frequency(str(payload["frequency"])),
            day_count=DayCountConvention(str(payload["day_count"])),
            calendar=calendar,
            business_day_convention=business_day_convention,
            termination_business_day_convention=termination_business_day_convention,
            end_of_month=bool(payload.get("end_of_month", False)),
            schedule_direction=ScheduleDirection(
                str(payload.get("schedule_direction", "backward"))
            ),
            settlement_days=settlement_days,
        )
    raise typer.BadParameter(f"unsupported instrument type: {instrument_type}")


def _price_payload(result: PriceResult) -> dict[str, object]:
    return {
        "clean_price": result.clean_price,
        "dirty_price": result.dirty_price,
        "accrued_interest": result.accrued_interest,
        "ytm": result.ytm,
        "macaulay_duration": result.macaulay_duration,
        "modified_duration": result.modified_duration,
        "convexity": result.convexity,
        "dv01": result.dv01,
        "settlement_date": result.settlement_date.isoformat(),
        "spread": result.spread,
    }


def _cashflow_payload(cashflow: CashFlow) -> dict[str, str]:
    return {
        "payment_date": cashflow.payment_date.isoformat(),
        "accrual_start": cashflow.accrual_start.isoformat(),
        "accrual_end": cashflow.accrual_end.isoformat(),
        "year_fraction": str(cashflow.year_fraction),
        "coupon_amount": str(cashflow.coupon_amount),
        "principal_amount": str(cashflow.principal_amount),
        "total_amount": str(cashflow.total_amount),
    }


@app.command()
def version() -> None:
    settings = get_settings()
    typer.echo(
        json.dumps(
            {
                "app": settings.app_name,
                "engine_version": settings.engine_version,
                "schema_version": settings.schema_version,
            },
            sort_keys=True,
        )
    )


@app.command()
def demo(
    sample_dir: Path = typer.Option(
        Path("data/sample"),
        "--sample-dir",
        help="Directory containing instruments.json.",
    ),
) -> None:
    payload = json.loads((sample_dir / "instruments.json").read_text(encoding="utf-8"))
    market = json.loads((sample_dir / "market_data.json").read_text(encoding="utf-8"))
    as_of = date.fromisoformat(str(market["as_of"])[:10])
    curve = bootstrap_curve(
        CurveSpec(
            as_of=as_of,
            calendar=CalendarName(str(market["calendar"])),
            interpolation=InterpolationMethod(str(market.get("interpolation", "log_linear"))),
            deposits=tuple(
                Deposit(
                    tenor=str(item["tenor"]),
                    rate=_decimal(item["rate"]),
                    day_count=DayCountConvention(str(item["day_count"])),
                )
                for item in market["deposits"]
            ),
            swaps=tuple(
                Swap(
                    tenor=str(item["tenor"]),
                    rate=_decimal(item["rate"]),
                    frequency=Frequency(str(item["frequency"])),
                    day_count=DayCountConvention(str(item["day_count"])),
                )
                for item in market["swaps"]
            ),
        )
    )
    results: list[dict[str, object]] = []
    for raw in payload["instruments"]:
        instrument = _build_instrument(raw)
        cashflows = instrument.cashflows()
        results.append(
            {
                "name": instrument.name,
                "type": instrument.instrument_type.value,
                "schedule": [value.isoformat() for value in instrument.schedule().dates],
                "cashflows": [_cashflow_payload(cashflow) for cashflow in cashflows],
                "total_coupon": str(sum((cf.coupon_amount for cf in cashflows), Decimal(0))),
                "total_principal": str(sum((cf.principal_amount for cf in cashflows), Decimal(0))),
                "pricing": _price_payload(price_bond(instrument, curve, as_of)),
            }
        )
    typer.echo(
        json.dumps(
            {
                "engine_version": get_settings().engine_version,
                "instruments": results,
            },
            indent=2,
            sort_keys=True,
        )
    )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
