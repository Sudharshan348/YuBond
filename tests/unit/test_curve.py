from __future__ import annotations

import math
from datetime import date

import pytest

from app.domain.enums import Compounding, InterpolationMethod
from app.marketdata.curve import CurveError, DiscountCurve

AS_OF = date(2024, 1, 16)


def _curve() -> DiscountCurve:
    return DiscountCurve(
        as_of=AS_OF,
        pillar_dates=(AS_OF, date(2024, 7, 16), date(2025, 1, 16)),
        discount_factors=(1.0, 0.975, 0.95),
        interpolation=InterpolationMethod.LOG_LINEAR,
    )


def test_discount_at_pillars_and_log_linear_midpoint() -> None:
    curve = _curve()
    assert curve.discount(AS_OF) == 1.0
    assert curve.discount(date(2024, 7, 16)) == 0.975
    assert curve.discount(date(2025, 1, 16)) == 0.95
    target = date(2024, 4, 16)
    t = (target - AS_OF).days / 365.0
    t1 = (date(2024, 7, 16) - AS_OF).days / 365.0
    expected = math.exp(math.log(1.0) + (math.log(0.975) - math.log(1.0)) * t / t1)
    assert curve.discount(target) == pytest.approx(expected, abs=1e-15)


def test_zero_rate_and_time() -> None:
    curve = _curve()
    assert curve.time(AS_OF) == 0.0
    target = date(2024, 7, 16)
    rate = curve.zero_rate(target, Compounding.CONTINUOUS)
    assert rate == pytest.approx(-math.log(0.975) / curve.time(target), abs=1e-15)


def test_curve_bounds() -> None:
    curve = _curve()
    with pytest.raises(CurveError):
        curve.discount(date(2024, 1, 15))
    with pytest.raises(CurveError):
        curve.discount(date(2025, 1, 17))
    with pytest.raises(CurveError):
        curve.time(date(2024, 1, 15))


def test_curve_validation() -> None:
    with pytest.raises(CurveError):
        DiscountCurve(AS_OF, (date(2024, 1, 17),), (1.0,))
    with pytest.raises(CurveError):
        DiscountCurve(AS_OF, (date(2024, 1, 17), date(2024, 7, 16)), (1.0, 0.9))
    with pytest.raises(CurveError):
        DiscountCurve(AS_OF, (AS_OF, AS_OF), (1.0, 0.9))
    with pytest.raises(CurveError):
        DiscountCurve(AS_OF, (AS_OF, date(2024, 7, 16)), (1.0, 0.0))
    with pytest.raises(CurveError):
        DiscountCurve(AS_OF, (AS_OF, date(2024, 7, 16)), (0.99, 0.9))
    with pytest.raises(CurveError):
        DiscountCurve(AS_OF, (AS_OF, date(2024, 7, 16)), (1.0,))


def test_with_last_pillar() -> None:
    curve = _curve()
    extended = curve.with_last_pillar(date(2026, 1, 16), 0.92)
    assert extended.discount(date(2026, 1, 16)) == 0.92
    with pytest.raises(CurveError):
        curve.with_last_pillar(date(2024, 7, 16), 0.9)
