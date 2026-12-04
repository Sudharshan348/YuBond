from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.day_count import year_fraction
from app.domain.enums import DayCountConvention, Frequency
from app.domain.registry import RegistryError


def test_actual_360_and_365f() -> None:
    start = date(2024, 1, 1)
    end = date(2024, 7, 1)
    assert year_fraction(DayCountConvention.ACT_360, start, end) == Decimal(182) / Decimal(360)
    assert year_fraction(DayCountConvention.ACT_365F, start, end) == Decimal(182) / Decimal(365)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2024, 2, 29), date(2024, 3, 31), Decimal("0.08333333333333333333333333333")),
        (date(2024, 2, 28), date(2024, 3, 31), Decimal("0.09166666666666666666666666667")),
        (date(2023, 2, 28), date(2023, 3, 31), Decimal("0.08333333333333333333333333333")),
        (date(2024, 2, 29), date(2025, 2, 28), Decimal("1")),
        (date(2024, 1, 31), date(2024, 2, 29), Decimal("0.08055555555555555555555555556")),
    ],
)
def test_thirty_360_us_february_rules(start: date, end: date, expected: Decimal) -> None:
    assert float(year_fraction(DayCountConvention.THIRTY_360_US, start, end)) == pytest.approx(
        float(expected), abs=1e-15
    )


def test_thirty_e_360() -> None:
    assert year_fraction(
        DayCountConvention.THIRTY_E_360, date(2024, 2, 29), date(2025, 2, 28)
    ) == Decimal(359) / Decimal(360)
    assert year_fraction(
        DayCountConvention.THIRTY_E_360, date(2024, 1, 31), date(2024, 3, 31)
    ) == Decimal(60) / Decimal(360)


def test_icma_regular_and_accrued() -> None:
    regular = year_fraction(
        DayCountConvention.ACT_ACT_ICMA,
        date(2024, 1, 16),
        date(2024, 7, 15),
        ref_start=date(2024, 1, 16),
        ref_end=date(2024, 7, 15),
        frequency=Frequency.SEMIANNUAL,
    )
    assert regular == Decimal("0.5")
    accrued = year_fraction(
        DayCountConvention.ACT_ACT_ICMA,
        date(2024, 1, 16),
        date(2024, 3, 15),
        ref_start=date(2024, 1, 16),
        ref_end=date(2024, 7, 15),
        frequency=Frequency.SEMIANNUAL,
    )
    assert float(accrued) == pytest.approx(59.0 / 362.0, abs=1e-15)


def test_icma_long_reference_period() -> None:
    value = year_fraction(
        DayCountConvention.ACT_ACT_ICMA,
        date(2024, 1, 31),
        date(2024, 9, 30),
        ref_start=date(2024, 1, 31),
        ref_end=date(2024, 9, 30),
        frequency=Frequency.SEMIANNUAL,
    )
    assert float(value) == pytest.approx(2.0 / 3.0, abs=1e-15)


def test_unknown_day_count() -> None:
    with pytest.raises(RegistryError):
        year_fraction("MADE/UP", date(2024, 1, 1), date(2024, 7, 1))
