from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from app.domain.calendars import get_calendar
from app.domain.day_count import year_fraction
from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
    ScheduleDirection,
)
from app.domain.instruments import FixedRateBulletBond
from app.domain.schedule import generate_schedule

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _load(name: str) -> list[dict[str, Any]]:
    payload = json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))
    return cast(list[dict[str, Any]], payload["cases"])


def _schedule_dates(case: dict[str, Any]) -> list[str]:
    spec = case["input"]
    schedule = generate_schedule(
        date.fromisoformat(spec["effective_date"]),
        date.fromisoformat(spec["maturity_date"]),
        Frequency(spec["frequency"]),
        get_calendar(CalendarName(spec["calendar"])),
        BusinessDayConvention(spec["business_day_convention"]),
        end_of_month=bool(spec["end_of_month"]),
        direction=ScheduleDirection(spec["direction"]),
    )
    return [value.isoformat() for value in schedule.dates]


SCHEDULE_CASES = _load("schedules.json")
DAY_COUNT_CASES = _load("day_counts.json")
CASHFLOW_CASES = _load("cashflows.json")


def test_reference_fixture_coverage() -> None:
    assert len(SCHEDULE_CASES) >= 200
    assert len(DAY_COUNT_CASES) >= 40
    assert len(CASHFLOW_CASES) >= 100


@pytest.mark.golden
@pytest.mark.parametrize("case", SCHEDULE_CASES, ids=[case["id"] for case in SCHEDULE_CASES])
def test_schedule_parity(case: dict[str, Any]) -> None:
    assert _schedule_dates(case) == case["expected_dates"]


@pytest.mark.golden
@pytest.mark.parametrize("case", DAY_COUNT_CASES, ids=[case["id"] for case in DAY_COUNT_CASES])
def test_day_count_parity(case: dict[str, Any]) -> None:
    actual = year_fraction(
        case["convention"],
        date.fromisoformat(case["start"]),
        date.fromisoformat(case["end"]),
        ref_start=date.fromisoformat(case["ref_start"]),
        ref_end=date.fromisoformat(case["ref_end"]),
        frequency=Frequency(case["frequency"]),
    )
    assert float(actual) == pytest.approx(case["expected"], abs=1e-15)


@pytest.mark.golden
@pytest.mark.parametrize("case", CASHFLOW_CASES, ids=[case["id"] for case in CASHFLOW_CASES])
def test_cashflow_parity(case: dict[str, Any]) -> None:
    spec = case["input"]
    bond = FixedRateBulletBond(
        name="golden",
        effective_date=date.fromisoformat(spec["effective_date"]),
        maturity_date=date.fromisoformat(spec["maturity_date"]),
        notional=Decimal(spec["notional"]),
        coupon_rate=Decimal(spec["coupon_rate"]),
        frequency=Frequency(spec["frequency"]),
        day_count=DayCountConvention(spec["day_count"]),
        calendar=CalendarName(spec["calendar"]),
        business_day_convention=BusinessDayConvention(spec["business_day_convention"]),
        end_of_month=bool(spec["end_of_month"]),
        schedule_direction=ScheduleDirection(spec["direction"]),
    )
    assert [value.isoformat() for value in bond.schedule().dates] == case["expected_schedule"]
    flows = bond.cashflows()
    assert len(flows) == len(case["expected_coupons"])
    for flow, expected in zip(flows, case["expected_coupons"], strict=True):
        assert flow.payment_date.isoformat() == expected["payment_date"]
        assert flow.accrual_start.isoformat() == expected["accrual_start"]
        assert flow.accrual_end.isoformat() == expected["accrual_end"]
        assert float(flow.year_fraction) == pytest.approx(expected["year_fraction"], abs=1e-14)
        assert float(flow.coupon_amount) == pytest.approx(expected["amount"], abs=1e-8)
    assert float(flows[-1].principal_amount) == pytest.approx(
        case["expected_redemption"]["amount"], abs=1e-8
    )
    assert flows[-1].payment_date.isoformat() == case["expected_redemption"]["payment_date"]
