from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
    InterpolationMethod,
    ScheduleDirection,
)
from app.domain.instruments import AmortizingBond, FixedRateBulletBond, ZeroCouponBond
from app.marketdata.curve import DiscountCurve
from app.pricing.engine import price_bond

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "pricing.json"
PAYLOAD = cast(dict[str, Any], json.loads(FIXTURE_PATH.read_text(encoding="utf-8")))
CURVE_PAYLOAD = PAYLOAD["curve"]
CURVE = DiscountCurve(
    as_of=date.fromisoformat(CURVE_PAYLOAD["as_of"]),
    pillar_dates=tuple(date.fromisoformat(value) for value in CURVE_PAYLOAD["pillar_dates"]),
    discount_factors=tuple(float(value) for value in CURVE_PAYLOAD["discount_factors"]),
    interpolation=InterpolationMethod(CURVE_PAYLOAD["interpolation"]),
)
FIXED_CASES = cast(list[dict[str, Any]], PAYLOAD["fixed_rate_cases"])
ZERO_CASES = cast(list[dict[str, Any]], PAYLOAD["zero_coupon_cases"])
SPREAD = float(PAYLOAD["spread"])


def _instrument(payload: dict[str, Any]) -> FixedRateBulletBond | ZeroCouponBond | AmortizingBond:
    common = {
        "name": payload["type"],
        "effective_date": date.fromisoformat(payload["effective_date"]),
        "maturity_date": date.fromisoformat(payload["maturity_date"]),
        "notional": Decimal(payload["notional"]),
        "calendar": CalendarName(payload["calendar"]),
        "business_day_convention": BusinessDayConvention(payload["business_day_convention"]),
        "settlement_days": int(payload["settlement_days"]),
    }
    if payload["type"] == "fixed_rate_bullet":
        return FixedRateBulletBond(
            **common,
            coupon_rate=Decimal(payload["coupon_rate"]),
            frequency=Frequency(payload["frequency"]),
            day_count=DayCountConvention(payload["day_count"]),
            end_of_month=bool(payload["end_of_month"]),
            schedule_direction=ScheduleDirection(payload["schedule_direction"]),
        )
    if payload["type"] == "zero_coupon":
        return ZeroCouponBond(
            **common,
            day_count=DayCountConvention(payload["day_count"]),
            frequency=Frequency(payload["frequency"]),
        )
    raise AssertionError(f"unexpected instrument type: {payload['type']}")


def test_pricing_fixture_coverage() -> None:
    assert len(FIXED_CASES) + len(ZERO_CASES) >= 200


@pytest.mark.golden
@pytest.mark.parametrize("case", FIXED_CASES, ids=[case["id"] for case in FIXED_CASES])
def test_fixed_rate_pricing_parity(case: dict[str, Any]) -> None:
    instrument = _instrument(case["instrument"])
    result = price_bond(
        instrument,
        CURVE,
        date.fromisoformat(case["trade_date"]),
    )
    expected = case["expected"]
    assert result.settlement_date.isoformat() == case["settlement_date"]
    assert result.clean_price == pytest.approx(expected["clean_price"], abs=1e-8)
    assert result.dirty_price == pytest.approx(expected["dirty_price"], abs=1e-8)
    assert result.accrued_interest == pytest.approx(expected["accrued_interest"], abs=1e-8)
    assert result.ytm == pytest.approx(expected["ytm"], abs=1e-10)
    assert result.macaulay_duration == pytest.approx(expected["macaulay_duration"], abs=1e-8)
    assert result.modified_duration == pytest.approx(expected["modified_duration"], abs=1e-8)
    assert result.convexity == pytest.approx(expected["convexity"], abs=1e-8)
    assert result.dv01 == pytest.approx(abs(expected["basis_point_value"]), abs=1e-5)

    spread_result = price_bond(
        instrument,
        CURVE,
        date.fromisoformat(case["trade_date"]),
        spread=SPREAD,
    )
    assert spread_result.clean_price == pytest.approx(case["expected_spread_clean"], abs=1e-8)


@pytest.mark.golden
@pytest.mark.parametrize("case", ZERO_CASES, ids=[case["id"] for case in ZERO_CASES])
def test_zero_coupon_pricing_parity(case: dict[str, Any]) -> None:
    instrument = _instrument(case["instrument"])
    result = price_bond(
        instrument,
        CURVE,
        date.fromisoformat(case["trade_date"]),
    )
    expected = case["expected"]
    assert result.settlement_date.isoformat() == case["settlement_date"]
    assert result.clean_price == pytest.approx(expected["clean_price"], abs=1e-8)
    assert result.dirty_price == pytest.approx(expected["dirty_price"], abs=1e-8)
    assert result.accrued_interest == pytest.approx(0.0, abs=1e-12)
    assert result.ytm == pytest.approx(expected["ytm"], abs=1e-10)
    assert result.macaulay_duration == pytest.approx(expected["macaulay_duration"], abs=1e-8)
    assert result.modified_duration == pytest.approx(expected["modified_duration"], abs=1e-8)
    assert result.convexity == pytest.approx(expected["convexity"], abs=1e-8)
    assert result.dv01 == pytest.approx(abs(expected["basis_point_value"]), abs=1e-5)
