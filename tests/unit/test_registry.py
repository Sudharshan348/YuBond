from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.day_count import DAY_COUNTS, DayCount, year_fraction
from app.domain.enums import DayCountConvention, Frequency
from app.domain.registry import Registry, RegistryError


def test_registry_operations() -> None:
    registry: Registry[int] = Registry("number")
    registry.register("one", 1)
    assert registry.get("one") == 1
    assert "one" in registry
    assert list(registry.keys()) == ["one"]
    with pytest.raises(RegistryError):
        registry.register("one", 2)
    with pytest.raises(RegistryError):
        registry.get("two")


class TestYearFraction(DayCount):
    convention = DayCountConvention.ACT_365F

    def year_fraction(
        self,
        start: date,
        end: date,
        *,
        ref_start: date | None = None,
        ref_end: date | None = None,
        frequency: Frequency | None = None,
    ) -> Decimal:
        _ = (start, end, ref_start, ref_end, frequency)
        return Decimal("0.25")


def test_plugin_day_count_extension() -> None:
    DAY_COUNTS.register("TEST/QUARTER", TestYearFraction())
    assert year_fraction("TEST/QUARTER", date(2024, 1, 1), date(2024, 4, 1)) == Decimal("0.25")
