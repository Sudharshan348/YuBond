from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

import QuantLib as ql

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "tests" / "golden" / "fixtures"

FREQUENCIES: dict[str, ql.Frequency] = {
    "annual": ql.Annual,
    "semi_annual": ql.Semiannual,
    "quarterly": ql.Quarterly,
    "monthly": ql.Monthly,
}

CONVENTIONS: dict[str, int] = {
    "Following": ql.Following,
    "Modified Following": ql.ModifiedFollowing,
    "Preceding": ql.Preceding,
    "None": ql.Unadjusted,
}

CALENDARS: dict[str, ql.Calendar] = {
    "US": ql.UnitedStates(ql.UnitedStates.GovernmentBond),
    "UK": ql.UnitedKingdom(ql.UnitedKingdom.Settlement),
}

DAY_COUNTS: dict[str, Any] = {
    "ACT/360": ql.Actual360(),
    "ACT/365F": ql.Actual365Fixed(),
    "30/360 US": ql.Thirty360(ql.Thirty360.USA),
    "30E/360": ql.Thirty360(ql.Thirty360.European),
}


@dataclass(frozen=True)
class ScheduleInput:
    effective_date: str
    maturity_date: str
    frequency: str
    calendar: str
    business_day_convention: str
    direction: str
    end_of_month: bool


def _ql_date(value: date) -> ql.Date:
    return ql.Date(value.day, value.month, value.year)


def _schedule(spec: ScheduleInput) -> ql.Schedule:
    rule = ql.DateGeneration.Backward if spec.direction == "backward" else ql.DateGeneration.Forward
    return ql.Schedule(
        _ql_date(date.fromisoformat(spec.effective_date)),
        _ql_date(date.fromisoformat(spec.maturity_date)),
        ql.Period(FREQUENCIES[spec.frequency]),
        CALENDARS[spec.calendar],
        CONVENTIONS[spec.business_day_convention],
        CONVENTIONS[spec.business_day_convention],
        rule,
        spec.end_of_month,
    )


def _schedule_cases() -> list[dict[str, object]]:
    date_sets = [
        ("regular_2024", "2024-01-15", "2024-12-31"),
        ("eom_leap", "2024-01-31", "2025-01-31"),
        ("feb_leap", "2024-02-29", "2025-02-28"),
        ("stub_back", "2024-03-15", "2025-06-15"),
        ("stub_front", "2024-01-10", "2025-03-15"),
    ]
    cases: list[dict[str, object]] = []
    for calendar_name in CALENDARS:
        for frequency in FREQUENCIES:
            for convention in CONVENTIONS:
                for direction in ("backward", "forward"):
                    for end_of_month in (False, True):
                        for label, effective, maturity in date_sets:
                            spec = ScheduleInput(
                                effective_date=effective,
                                maturity_date=maturity,
                                frequency=frequency,
                                calendar=calendar_name,
                                business_day_convention=convention,
                                direction=direction,
                                end_of_month=end_of_month,
                            )
                            schedule = _schedule(spec)
                            cases.append(
                                {
                                    "id": (
                                        f"{label}-{calendar_name}-{frequency}-"
                                        f"{convention.replace(' ', '_')}-{direction}-"
                                        f"eom{int(end_of_month)}"
                                    ),
                                    "input": asdict(spec),
                                    "expected_dates": [value.ISO() for value in schedule],
                                }
                            )
    return cases


def _day_count_cases() -> list[dict[str, object]]:
    date_sets = [
        ("annual", "2024-01-15", "2025-01-15", "2024-01-15", "2025-01-15", "annual"),
        ("semi", "2024-01-15", "2024-07-15", "2024-01-15", "2024-07-15", "semi_annual"),
        ("quarterly", "2024-01-15", "2024-04-15", "2024-01-15", "2024-04-15", "quarterly"),
        ("monthly", "2024-01-15", "2024-02-15", "2024-01-15", "2024-02-15", "monthly"),
        ("accrued", "2024-01-16", "2024-03-15", "2024-01-16", "2024-07-15", "semi_annual"),
        ("short_stub", "2024-01-16", "2024-07-15", "2024-01-16", "2024-07-15", "semi_annual"),
        ("leap", "2024-02-29", "2025-02-28", "2024-02-29", "2025-02-28", "annual"),
        ("feb_eom", "2024-01-31", "2024-02-29", "2024-01-31", "2024-02-29", "monthly"),
        ("thirty_first", "2024-01-31", "2024-07-31", "2024-01-31", "2024-07-31", "semi_annual"),
        ("long_stub", "2024-01-31", "2024-09-30", "2024-01-31", "2024-09-30", "semi_annual"),
    ]
    cases: list[dict[str, object]] = []
    for convention in [*DAY_COUNTS, "ACT/ACT ICMA"]:
        for label, start, end, ref_start, ref_end, frequency in date_sets:
            if convention == "ACT/ACT ICMA":
                dc = ql.ActualActual(ql.ActualActual.ISMA)
                expected = dc.yearFraction(
                    _ql_date(date.fromisoformat(start)),
                    _ql_date(date.fromisoformat(end)),
                    _ql_date(date.fromisoformat(ref_start)),
                    _ql_date(date.fromisoformat(ref_end)),
                )
            else:
                expected = DAY_COUNTS[convention].yearFraction(
                    _ql_date(date.fromisoformat(start)),
                    _ql_date(date.fromisoformat(end)),
                )
            cases.append(
                {
                    "id": f"{convention.replace('/', '_')}-{label}",
                    "convention": convention,
                    "start": start,
                    "end": end,
                    "ref_start": ref_start,
                    "ref_end": ref_end,
                    "frequency": frequency,
                    "expected": expected,
                }
            )
    return cases


def _cashflow_cases() -> list[dict[str, object]]:
    date_sets = [
        ("regular", "2024-01-15", "2025-01-15", False),
        ("eom_leap", "2024-01-31", "2025-01-31", True),
        ("stub", "2024-03-15", "2025-06-15", False),
    ]
    cases: list[dict[str, object]] = []
    for calendar_name in CALENDARS:
        for frequency_name in FREQUENCIES:
            for day_count_name in [*DAY_COUNTS, "ACT/ACT ICMA"]:
                for label, effective, maturity, end_of_month in date_sets:
                    spec = ScheduleInput(
                        effective_date=effective,
                        maturity_date=maturity,
                        frequency=frequency_name,
                        calendar=calendar_name,
                        business_day_convention="Following",
                        direction="backward",
                        end_of_month=end_of_month,
                    )
                    schedule = _schedule(spec)
                    if day_count_name == "ACT/ACT ICMA":
                        day_count = ql.ActualActual(ql.ActualActual.ISMA, schedule)
                    else:
                        day_count = DAY_COUNTS[day_count_name]
                    bond = ql.FixedRateBond(
                        2,
                        100.0,
                        schedule,
                        [0.07],
                        day_count,
                    )
                    coupons: list[dict[str, object]] = []
                    redemption: dict[str, object] | None = None
                    for cashflow in bond.cashflows():
                        coupon = ql.as_fixed_rate_coupon(cashflow)
                        if coupon:
                            coupons.append(
                                {
                                    "payment_date": cashflow.date().ISO(),
                                    "accrual_start": coupon.accrualStartDate().ISO(),
                                    "accrual_end": coupon.accrualEndDate().ISO(),
                                    "year_fraction": coupon.accrualPeriod(),
                                    "amount": cashflow.amount(),
                                }
                            )
                        else:
                            redemption = {
                                "payment_date": cashflow.date().ISO(),
                                "amount": cashflow.amount(),
                            }
                    if redemption is None:
                        raise RuntimeError("QuantLib did not produce a redemption flow")
                    cases.append(
                        {
                            "id": (
                                f"{label}-{calendar_name}-{frequency_name}-"
                                f"{day_count_name.replace('/', '_')}"
                            ),
                            "input": {
                                **asdict(spec),
                                "day_count": day_count_name,
                                "notional": "100",
                                "coupon_rate": "0.07",
                            },
                            "expected_schedule": [value.ISO() for value in schedule],
                            "expected_coupons": coupons,
                            "expected_redemption": redemption,
                        }
                    )
    return cases


def main() -> None:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    schedules = _schedule_cases()
    day_counts = _day_count_cases()
    cashflows = _cashflow_cases()
    (FIXTURE_DIR / "schedules.json").write_text(
        json.dumps(
            {
                "generator": f"QuantLib {ql.__version__}",
                "cases": schedules,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    (FIXTURE_DIR / "day_counts.json").write_text(
        json.dumps(
            {
                "generator": f"QuantLib {ql.__version__}",
                "cases": day_counts,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    (FIXTURE_DIR / "cashflows.json").write_text(
        json.dumps(
            {
                "generator": f"QuantLib {ql.__version__}",
                "cases": cashflows,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"wrote {len(schedules)} schedule cases, {len(day_counts)} day-count cases, "
        f"{len(cashflows)} cash-flow cases to {FIXTURE_DIR}"
    )


if __name__ == "__main__":
    main()
