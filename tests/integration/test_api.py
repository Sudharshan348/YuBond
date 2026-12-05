from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

from app.infra.clock import FixedClock
from tests.integration.helpers import (
    client_for,
    create_snapshot,
    instruments_payload,
    market_payload,
    price_request,
)


def test_snapshot_lifecycle_and_content_addressing(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, app):
        payload = market_payload()
        first = client.post("/v1/snapshots", json=payload)
        assert first.status_code == 201
        first_json = first.json()
        snapshot_id = first_json["snapshot_id"]
        assert len(snapshot_id) == 64
        assert first_json["created"] is True
        assert first_json["stale"] is False

        duplicate = client.post("/v1/snapshots", json=payload)
        assert duplicate.status_code == 200
        assert duplicate.json()["snapshot_id"] == snapshot_id
        assert duplicate.json()["created"] is False

        reordered = copy.deepcopy(payload)
        reordered["deposits"] = list(reversed(reordered["deposits"]))
        reordered["swaps"] = list(reversed(reordered["swaps"]))
        reordered_response = client.post("/v1/snapshots", json=reordered)
        assert reordered_response.status_code == 200
        assert reordered_response.json()["snapshot_id"] == snapshot_id

        detail = client.get(f"/v1/snapshots/{snapshot_id}")
        assert detail.status_code == 200
        assert detail.json()["market_data"] == first_json["market_data"]
        assert (tmp_path / "snapshots" / f"{snapshot_id}.json").exists()

        events = app.state.container.audit_repository.list_recent()
        assert any(event.event == "snapshot.created" for event in events)


def test_price_batch_curve_and_audit(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, app):
        snapshot_id = create_snapshot(client)
        instruments = instruments_payload()
        single = client.post(
            "/v1/price",
            json=price_request(snapshot_id, instruments[0]),
            headers={"Idempotency-Key": "price-one"},
        )
        assert single.status_code == 200
        result = single.json()["result"]
        assert result["clean_price"] > 0
        assert 0.0 < result["ytm"] < 0.2
        assert result["settlement_date"] == "2024-01-18"

        batch = client.post(
            "/v1/price:batch",
            json={
                "snapshot_id": snapshot_id,
                "trade_date": "2024-01-16",
                "instruments": instruments[:2],
            },
        )
        assert batch.status_code == 200
        assert len(batch.json()["results"]) == 2
        assert all(item["status"] == "ok" for item in batch.json()["results"])

        curve = client.get(f"/v1/curves/{snapshot_id}")
        assert curve.status_code == 200
        assert len(curve.json()["pillar_dates"]) == len(curve.json()["discount_factors"])
        assert len(curve.json()["zero_rates"]) == len(curve.json()["pillar_dates"])

        events = app.state.container.audit_repository.list_recent()
        assert any(event.event == "price.completed" for event in events)
        assert any(event.event == "price.batch_completed" for event in events)
        journal = app.state.container.database.query_one("PRAGMA journal_mode")
        assert journal is not None
        assert str(journal[0]).lower() == "wal"


def test_future_and_stale_snapshots(tmp_path: Path) -> None:
    future_payload = market_payload()
    future_payload["as_of"] = "2024-01-16T13:00:00Z"
    with client_for(tmp_path / "future") as (client, _):
        response = client.post("/v1/snapshots", json=future_payload)
        assert response.status_code == 422
        assert response.json()["code"] == "FUTURE_TIMESTAMP"

    stale_clock = FixedClock(datetime(2024, 1, 25, 12, tzinfo=UTC))
    with client_for(
        tmp_path / "stale",
        clock=stale_clock,
        snapshot_max_age_seconds=86_400,
    ) as (client, _):
        stale_payload = market_payload()
        rejected = client.post("/v1/snapshots", json=stale_payload)
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "SNAPSHOT_STALE"
        stale_payload["allow_stale"] = True
        accepted = client.post("/v1/snapshots", json=stale_payload)
        assert accepted.status_code == 201
        snapshot_id = accepted.json()["snapshot_id"]
        assert accepted.json()["stale"] is True
        assert accepted.json()["stale_accepted"] is True

        instrument = instruments_payload()[0]
        rejected_price = client.post(
            "/v1/price",
            json=price_request(snapshot_id, instrument),
        )
        assert rejected_price.status_code == 409
        assert rejected_price.json()["code"] == "SNAPSHOT_STALE"
        accepted_price = client.post(
            "/v1/price",
            json={**price_request(snapshot_id, instrument), "allow_stale": True},
        )
        assert accepted_price.status_code == 200
        assert accepted_price.json()["stale"] is True
        rejected_curve = client.get(f"/v1/curves/{snapshot_id}")
        assert rejected_curve.status_code == 409
        accepted_curve = client.get(f"/v1/curves/{snapshot_id}?allow_stale=true")
        assert accepted_curve.status_code == 200


def test_idempotency_replay_and_conflict(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        snapshot_id = create_snapshot(client)
        instruments = instruments_payload()
        request = price_request(snapshot_id, instruments[0])
        first = client.post(
            "/v1/price",
            json=request,
            headers={"Idempotency-Key": "same-key"},
        )
        second = client.post(
            "/v1/price",
            json=request,
            headers={"Idempotency-Key": "same-key"},
        )
        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json() == second.json()
        assert second.headers["Idempotency-Replayed"] == "true"

        conflict = client.post(
            "/v1/price",
            json=price_request(snapshot_id, instruments[1]),
            headers={"Idempotency-Key": "same-key"},
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"

        batch = client.post(
            "/v1/price:batch",
            json={
                "snapshot_id": snapshot_id,
                "trade_date": "2024-01-16",
                "instruments": instruments[:2],
            },
            headers={"Idempotency-Key": "batch-key"},
        )
        again = client.post(
            "/v1/price:batch",
            json={
                "snapshot_id": snapshot_id,
                "trade_date": "2024-01-16",
                "instruments": instruments[:2],
            },
            headers={"Idempotency-Key": "batch-key"},
        )
        assert batch.status_code == 200
        assert again.headers["Idempotency-Replayed"] == "true"
        assert batch.json() == again.json()


def test_authentication_is_optional_but_enforced_when_configured(tmp_path: Path) -> None:
    with client_for(tmp_path, api_key="secret-key") as (client, _):
        assert client.get("/healthz").status_code == 200
        assert client.get("/docs").status_code == 200
        unauthorized = client.post("/v1/snapshots", json=market_payload())
        assert unauthorized.status_code == 401
        assert unauthorized.json()["code"] == "UNAUTHORIZED"
        authorized = client.post(
            "/v1/snapshots",
            json=market_payload(),
            headers={"X-API-Key": "secret-key"},
        )
        assert authorized.status_code == 201


def test_problem_details_validation_and_missing_snapshot(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        response = client.post(
            "/v1/price",
            content=json.dumps({"snapshot_id": "abc"}),
            headers={"X-Request-ID": "request-123", "Content-Type": "application/json"},
        )
        assert response.status_code == 422
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers["X-Request-ID"] == "request-123"
        payload = response.json()
        assert payload["code"] == "VALIDATION_ERROR"
        assert payload["request_id"] == "request-123"
        assert payload["engine_version"] == "0.1.0"
        assert payload["schema_version"] == "1"

        missing = client.get(f"/v1/snapshots/{'f' * 64}")
        assert missing.status_code == 404
        assert missing.json()["code"] == "SNAPSHOT_NOT_FOUND"

        invalid_id = client.get("/v1/snapshots/not-a-valid-id")
        assert invalid_id.status_code == 404

        extra = client.post(
            "/v1/snapshots",
            json={**market_payload(), "unexpected": True},
        )
        assert extra.status_code == 422
        assert extra.json()["code"] == "VALIDATION_ERROR"


def test_corrupt_snapshot_fails_closed(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, app):
        snapshot_id = create_snapshot(client)
        record = app.state.container.snapshot_repository.get(snapshot_id)
        assert record is not None
        path = Path(record.path)
        path.write_text("{broken", encoding="utf-8")
        response = client.get(f"/v1/snapshots/{snapshot_id}")
        assert response.status_code == 500
        assert response.json()["code"] == "SNAPSHOT_CORRUPT"


def test_batch_limit_and_per_item_errors(tmp_path: Path) -> None:
    with client_for(tmp_path, max_batch_size=1) as (client, _):
        snapshot_id = create_snapshot(client)
        instruments = instruments_payload()
        too_large = client.post(
            "/v1/price:batch",
            json={
                "snapshot_id": snapshot_id,
                "trade_date": "2024-01-16",
                "instruments": instruments[:2],
            },
        )
        assert too_large.status_code == 422
        assert too_large.json()["code"] == "BATCH_TOO_LARGE"

    with client_for(tmp_path / "items", max_batch_size=10) as (client, _):
        snapshot_id = create_snapshot(client)
        bad = copy.deepcopy(instruments_payload()[0])
        bad["maturity_date"] = "2040-01-15"
        batch = client.post(
            "/v1/price:batch",
            json={
                "snapshot_id": snapshot_id,
                "trade_date": "2024-01-16",
                "instruments": [instruments_payload()[0], bad],
            },
        )
        assert batch.status_code == 200
        statuses = [item["status"] for item in batch.json()["results"]]
        assert statuses == ["ok", "error"]
        assert batch.json()["results"][1]["error"]["code"] == "PRICING_ERROR"


def test_metrics_and_graceful_shutdown(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, app):
        snapshot_id = create_snapshot(client)
        client.post(
            "/v1/price",
            json=price_request(snapshot_id, instruments_payload()[0]),
        )
        metrics_response = client.get("/metrics")
        assert metrics_response.status_code == 200
        assert "yubi_http_requests_total" in metrics_response.text
        assert "yubi_pricing_requests_total" in metrics_response.text
        assert not app.state.container.database.closed
    assert app.state.container.database.closed


def test_malformed_json_returns_problem(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        response = client.post(
            "/v1/price",
            content="{this is not json",
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 422
        assert response.headers["content-type"].startswith("application/problem+json")


def test_duplicate_curve_pillars_fail_pricing(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        payload = market_payload()
        payload["deposits"].append(copy.deepcopy(payload["deposits"][0]))
        created = client.post("/v1/snapshots", json=payload)
        assert created.status_code == 201
        snapshot_id = created.json()["snapshot_id"]
        response = client.post(
            "/v1/price",
            json=price_request(snapshot_id, instruments_payload()[0]),
        )
        assert response.status_code == 422
        assert response.json()["code"] == "CURVE_ERROR"


def test_batch_order_is_stable(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        snapshot_id = create_snapshot(client)
        instruments = instruments_payload()[:2]
        first = client.post(
            "/v1/price:batch",
            json={
                "snapshot_id": snapshot_id,
                "trade_date": "2024-01-16",
                "instruments": instruments,
            },
        )
        reverse = client.post(
            "/v1/price:batch",
            json={
                "snapshot_id": snapshot_id,
                "trade_date": "2024-01-16",
                "instruments": list(reversed(instruments)),
            },
        )
        assert first.status_code == reverse.status_code == 200
        first_by_name = {item["name"]: item for item in first.json()["results"]}
        reverse_by_name = {item["name"]: item for item in reverse.json()["results"]}
        assert first_by_name == reverse_by_name


def test_readiness_detects_closed_database(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, app):
        assert client.get("/readyz").status_code == 200
        app.state.container.database.close()
        not_ready = client.get("/readyz")
        assert not_ready.status_code == 503
        assert not_ready.json()["status"] == "not_ready"


def test_stale_metric_request_id_and_readiness(tmp_path: Path) -> None:
    with client_for(tmp_path) as (client, _):
        ready = client.get("/readyz")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"
        response = client.get("/healthz", headers={"X-Request-ID": "abc"})
        assert response.json()["request_id"] == "abc"
        assert response.headers["X-Request-ID"] == "abc"
