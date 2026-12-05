from __future__ import annotations

import math
import random
from pathlib import Path

from tests.integration.helpers import client_for


def _observations(count: int = 50) -> list[dict[str, float | str]]:
    generator = random.Random(19)
    observations: list[dict[str, float | str]] = []
    for index in range(count):
        price = 70.0 * math.exp(index * math.log(2.0) / (count - 1))
        quantity = math.exp(10.0 - 1.4 * math.log(price) + generator.gauss(0.0, 0.03))
        observations.append(
            {
                "id": f"row-{index}",
                "price": price,
                "quantity": quantity,
            }
        )
    return observations


def test_elasticity_endpoint_and_idempotency(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        payload = {
            "observations": _observations(),
            "confidence_level": 0.95,
            "holdout_fraction": 0.2,
            "marginal_cost": 12.0,
        }
        first = client.post(
            "/v1/elasticity",
            json=payload,
            headers={"Idempotency-Key": "elastic-one"},
        )
        assert first.status_code == 200
        body = first.json()
        assert body["n"] == 50
        assert 1.2 < body["elasticity"] < 1.6
        assert body["elasticity_standard_error"] > 0
        assert body["confidence_interval_low"] < body["elasticity"]
        assert body["confidence_interval_high"] > body["elasticity"]
        assert body["revenue_at_boundary"] is True
        assert body["holdout_mape"] is not None
        assert body["profit_maximizing_price"] is not None

        second = client.post(
            "/v1/elasticity",
            json=payload,
            headers={"Idempotency-Key": "elastic-one"},
        )
        assert second.headers["Idempotency-Replayed"] == "true"
        assert second.json() == body


def test_elasticity_insufficient_data_problem(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        response = client.post(
            "/v1/elasticity",
            json={"observations": _observations(count=5)},
        )
        assert response.status_code == 422
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == "ELASTICITY_INSUFFICIENT_DATA"
        assert response.json()["errors"]


def test_elasticity_validation_problem(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        response = client.post(
            "/v1/elasticity",
            json={"observations": [], "confidence_level": 2.0},
        )
        assert response.status_code == 422
        assert response.json()["code"] == "VALIDATION_ERROR"
