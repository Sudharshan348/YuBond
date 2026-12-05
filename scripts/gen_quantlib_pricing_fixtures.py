from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import QuantLib as ql

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "tests" / "golden" / "fixtures"

FREQUENCIES: dict[str, tuple[ql.Frequency, ql.Period]] = {
    "annual": (ql.Annual, ql.Period(ql.Annual)),
    "semi_annual": (ql.Semiannual, ql.Period(ql.Semiannual)),
    "quarterly": (ql.Quarterly, ql.Period(ql.Quarterly)),
    "monthly": (ql.Monthly, ql.Period(ql.Monthly)),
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

AS_OF = date(2024, 1, 16)
CURVE_DATES = [
    date(2024, 1, 16),
    date(2024, 2, 16),
    date(2024, 4, 16),
    date(2024, 7, 16),
    date(2024, 10, 16),
    date(2025, 1, 16),
    date(2025, 4, 16),
    date(2025, 7, 16),
    date(2025, 10, 16),
    date(2026, 1, 16),
    date(2026, 7, 16),
    date(2027, 1, 18),
    date(2029, 1, 16),
    date(2034, 1, 17),
]
CURVE_DISCOUNTS = [math.exp(-0.045 * (value - AS_OF).days / 365.0) for value in CURVE_DATES]

DATE_SETS = [
    ("regular", date(2024, 1, 15), date(2026, 1, 15), False),
    ("eom", date(2024, 1, 31), date(2025, 12, 31), True),
    ("stub", date(2024, 3, 15), date(2025, 6, 15), False),
]
TRADE_DATES = [date(2024, 1, 16), date(2024, 7, 15), date(2024, 10, 15)]
SPREAD = 0.01


def _ql_date(value: date) -> ql.Date:
    return ql.Date(value.day, value.month, value.year)


def _calendar(name: str) -> ql.Calendar:
    return CALENDARS[name]


def _schedule(
    effective: date,
    maturity: date,
    frequency: str,
    calendar_name: str,
    end_of_month: bool,
) -> ql.Schedule:
    calendar = _calendar(calendar_name)
    return ql.Schedule(
        _ql_date(effective),
        _ql_date(maturity),
        FREQUENCIES[frequency][1],
        calendar,
        ql.Following,
        ql.Following,
        ql.DateGeneration.Backward,
        end_of_month,
    )


def _day_count(name: str, schedule: ql.Schedule) -> Any:
    if name == "ACT/ACT ICMA":
        return ql.ActualActual(ql.ActualActual.ISMA, schedule)
    return DAY_COUNTS[name]


def _settlement(trade: date, calendar_name: str) -> date:
    value = _calendar(calendar_name).advance(_ql_date(trade), 2, ql.Days, ql.Following)
    return date(value.year(), value.month(), value.dayOfMonth())


def _quote_curve() -> ql.DiscountCurve:
    return ql.DiscountCurve(
        [_ql_date(value) for value in CURVE_DATES],
        CURVE_DISCOUNTS,
        ql.Actual365Fixed(),
    )


def _curve_payload() -> dict[str, object]:
    return {
        "as_of": AS_OF.isoformat(),
        "pillar_dates": [value.isoformat() for value in CURVE_DATES],
        "discount_factors": CURVE_DISCOUNTS,
        "interpolation": "log_linear",
    }


def _expected(
    bond: ql.Bond,
    curve: ql.DiscountCurve,
    settlement: date,
    frequency: ql.Frequency,
) -> dict[str, Any]:
    settle = _ql_date(settlement)
    clean = ql.BondFunctions.cleanPrice(bond, curve, settle)
    dirty = ql.BondFunctions.dirtyPrice(bond, curve, settle)
    accrued = ql.BondFunctions.accruedAmount(bond, settle)
    ytm = ql.BondFunctions.bondYield(
        bond,
        ql.BondPrice(clean, ql.BondPrice.Clean),
        ql.Actual365Fixed(),
        ql.Compounded,
        frequency,
        settle,
    )
    macaulay = ql.BondFunctions.duration(
        bond,
        ytm,
        ql.Actual365Fixed(),
        ql.Compounded,
        frequency,
        ql.Duration.Macaulay,
        settle,
    )
    modified = ql.BondFunctions.duration(
        bond,
        ytm,
        ql.Actual365Fixed(),
        ql.Compounded,
        frequency,
        ql.Duration.Modified,
        settle,
    )
    convexity = ql.BondFunctions.convexity(
        bond,
        ytm,
        ql.Actual365Fixed(),
        ql.Compounded,
        frequency,
        settle,
    )
    bps = ql.BondFunctions.basisPointValue(
        bond,
        ytm,
        ql.Actual365Fixed(),
        ql.Compounded,
        frequency,
        settle,
    )
    return {
        "clean_price": clean,
        "dirty_price": dirty,
        "accrued_interest": accrued,
        "ytm": ytm,
        "macaulay_duration": macaulay,
        "modified_duration": modified,
        "convexity": convexity,
        "basis_point_value": bps,
    }


def _fixed_cases() -> list[dict[str, object]]:
    curve = _quote_curve()
    cases: list[dict[str, object]] = []
    for calendar_name in CALENDARS:
        for frequency_name, (frequency, _) in FREQUENCIES.items():
            for day_count_name in [*DAY_COUNTS, "ACT/ACT ICMA"]:
                for label, effective, maturity, _default_eom in DATE_SETS:
                    for end_of_month in (False, True):
                        if label == "eom" and not end_of_month:
                            continue
                        schedule = _schedule(
                            effective,
                            maturity,
                            frequency_name,
                            calendar_name,
                            end_of_month,
                        )
                        day_count = _day_count(day_count_name, schedule)
                        bond = ql.FixedRateBond(
                            0,
                            100.0,
                            schedule,
                            [0.07],
                            day_count,
                        )
                        for trade in TRADE_DATES:
                            settlement = _settlement(trade, calendar_name)
                            expected = _expected(bond, curve, settlement, frequency)
                            spread_clean = ql.BondFunctions.cleanPrice(
                                bond,
                                curve,
                                SPREAD,
                                ql.Continuous,
                                frequency,
                                _ql_date(settlement),
                            )
                            cases.append(
                                {
                                    "id": (
                                        f"fixed-{calendar_name}-{frequency_name}-"
                                        f"{day_count_name.replace('/', '_')}-{label}-"
                                        f"eom{int(end_of_month)}-{trade.isoformat()}"
                                    ),
                                    "instrument": {
                                        "type": "fixed_rate_bullet",
                                        "effective_date": effective.isoformat(),
                                        "maturity_date": maturity.isoformat(),
                                        "notional": "100",
                                        "coupon_rate": "0.07",
                                        "frequency": frequency_name,
                                        "day_count": day_count_name,
                                        "calendar": calendar_name,
                                        "business_day_convention": "Following",
                                        "end_of_month": end_of_month,
                                        "schedule_direction": "backward",
                                        "settlement_days": 2,
                                    },
                                    "trade_date": trade.isoformat(),
                                    "settlement_date": settlement.isoformat(),
                                    "expected": expected,
                                    "spread": SPREAD,
                                    "expected_spread_clean": spread_clean,
                                }
                            )
    return cases


def _zero_cases() -> list[dict[str, object]]:
    curve = _quote_curve()
    cases: list[dict[str, object]] = []
    date_sets = [
        ("zero-regular", date(2024, 1, 15), date(2025, 1, 15)),
        ("zero-eom", date(2024, 1, 31), date(2025, 1, 31)),
    ]
    for calendar_name in CALENDARS:
        for day_count_name in [*DAY_COUNTS, "ACT/ACT ICMA"]:
            for label, effective, maturity in date_sets:
                schedule = _schedule(
                    effective,
                    maturity,
                    "annual",
                    calendar_name,
                    label.endswith("eom"),
                )
                day_count = _day_count(day_count_name, schedule)
                bond = ql.FixedRateBond(0, 100.0, schedule, [0.0], day_count)
                for trade in (TRADE_DATES[0], TRADE_DATES[1]):
                    settlement = _settlement(trade, calendar_name)
                    expected = _expected(bond, curve, settlement, ql.Annual)
                    cases.append(
                        {
                            "id": (
                                f"{label}-{calendar_name}-"
                                f"{day_count_name.replace('/', '_')}-"
                                f"{trade.isoformat()}"
                            ),
                            "instrument": {
                                "type": "zero_coupon",
                                "effective_date": effective.isoformat(),
                                "maturity_date": maturity.isoformat(),
                                "notional": "100",
                                "day_count": day_count_name,
                                "calendar": calendar_name,
                                "business_day_convention": "Following",
                                "settlement_days": 2,
                                "frequency": "annual",
                            },
                            "trade_date": trade.isoformat(),
                            "settlement_date": settlement.isoformat(),
                            "expected": expected,
                        }
                    )
    return cases


def main() -> None:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    fixed = _fixed_cases()
    zero = _zero_cases()
    payload = {
        "generator": f"QuantLib {ql.__version__}",
        "curve": _curve_payload(),
        "fixed_rate_cases": fixed,
        "zero_coupon_cases": zero,
        "spread": SPREAD,
    }
    (FIXTURE_DIR / "pricing.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        f"wrote {len(fixed)} fixed-rate and {len(zero)} zero-coupon pricing cases "
        f"to {FIXTURE_DIR / 'pricing.json'}"
    )


if __name__ == "__main__":
    main()
