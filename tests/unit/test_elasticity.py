from __future__ import annotations

import math
import random

import pytest

from app.errors import AppError, ErrorCode
from app.services.elasticity import (
    ElasticityRequest,
    Observation,
    estimate,
)


def _observations(
    count: int = 60,
    *,
    elasticity: float = 1.5,
    with_controls: bool = False,
    seed: int = 7,
) -> tuple[Observation, ...]:
    generator = random.Random(seed)
    observations: list[Observation] = []
    for index in range(count):
        price = 80.0 * math.exp(index * math.log(1.5) / max(1, count - 1))
        control = math.sin(index / 7.0) * 3.0
        noise = generator.gauss(0.0, 0.03)
        log_quantity = 10.0 - elasticity * math.log(price) + noise
        controls: dict[str, float] = {}
        if with_controls:
            log_quantity += 0.2 * control
            controls = {"demand_index": control}
        observations.append(
            Observation(
                price=price,
                quantity=math.exp(log_quantity),
                controls=controls,
                observation_id=f"obs-{index}",
            )
        )
    return tuple(observations)


def test_no_control_log_log_elasticity() -> None:
    result = estimate(
        ElasticityRequest(
            observations=_observations(),
            confidence_level=0.95,
            holdout_fraction=0.2,
            marginal_cost=10.0,
        )
    )
    assert result.n == 60
    assert result.n_parameters == 2
    assert result.elasticity == pytest.approx(1.5, abs=0.15)
    assert result.elasticity_standard_error > 0
    assert result.confidence_interval_low < result.elasticity < result.confidence_interval_high
    assert result.confidence_interval_low < 1.5 < result.confidence_interval_high
    assert result.r_squared > 0.95
    assert result.holdout_mape is not None
    assert result.holdout_mape < 0.1
    assert result.revenue_at_boundary is True
    assert result.revenue_price == pytest.approx(min(value.price for value in _observations()))
    assert result.profit_maximizing_price == pytest.approx(
        10.0 * result.elasticity / (result.elasticity - 1.0)
    )


def test_controlled_elasticity() -> None:
    result = estimate(
        ElasticityRequest(
            observations=_observations(with_controls=True, seed=11),
            confidence_level=0.9,
            holdout_fraction=0.25,
        )
    )
    assert result.control_names == ("demand_index",)
    assert dict(result.control_coefficients)["demand_index"] == pytest.approx(0.2, abs=0.03)
    assert result.elasticity == pytest.approx(1.5, abs=0.15)
    assert result.revenue_at_boundary is True


def test_insufficient_observations() -> None:
    with pytest.raises(AppError) as exc:
        estimate(ElasticityRequest(observations=_observations(count=10)))
    assert exc.value.code is ErrorCode.ELASTICITY_INSUFFICIENT_DATA
    assert exc.value.status_code == 422
    assert exc.value.errors


def test_no_price_variation() -> None:
    observations = tuple(
        Observation(price=100.0, quantity=float(100 - index), controls={}) for index in range(40)
    )
    with pytest.raises(AppError) as exc:
        estimate(ElasticityRequest(observations=observations))
    assert exc.value.code is ErrorCode.ELASTICITY_INSUFFICIENT_DATA


def test_inconsistent_controls() -> None:
    observations = list(_observations(with_controls=True))
    observations[0] = Observation(
        price=observations[0].price,
        quantity=observations[0].quantity,
        controls={"other": 1.0},
        observation_id=observations[0].observation_id,
    )
    with pytest.raises(AppError) as exc:
        estimate(ElasticityRequest(observations=tuple(observations)))
    assert exc.value.code is ErrorCode.ELASTICITY_INSUFFICIENT_DATA


def test_invalid_confidence_and_holdout() -> None:
    with pytest.raises(AppError):
        estimate(
            ElasticityRequest(
                observations=_observations(),
                confidence_level=1.5,
            )
        )
    with pytest.raises(AppError):
        estimate(
            ElasticityRequest(
                observations=_observations(),
                holdout_fraction=0.9,
            )
        )


def test_holdout_zero_returns_warning() -> None:
    result = estimate(
        ElasticityRequest(
            observations=_observations(),
            holdout_fraction=0.0,
        )
    )
    assert result.holdout_mape is None
    assert any("holdout" in warning.lower() for warning in result.warnings)


def test_profit_maximum_undefined_for_inelastic_demand() -> None:
    observations = _observations(elasticity=0.5, seed=3)
    result = estimate(
        ElasticityRequest(
            observations=observations,
            marginal_cost=5.0,
        )
    )
    assert result.elasticity < 1.0
    assert result.profit_maximizing_price is None
    assert any("profit" in warning.lower() for warning in result.warnings)
