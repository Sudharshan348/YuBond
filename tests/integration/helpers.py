from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.infra.clock import FixedClock
from app.main import create_app

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "data" / "sample"
DEFAULT_NOW = datetime(2024, 1, 16, 12, tzinfo=UTC)


def market_payload() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads((SAMPLE_DIR / "market_data.json").read_text(encoding="utf-8")),
    )


def instruments_payload() -> list[dict[str, Any]]:
    payload = json.loads((SAMPLE_DIR / "instruments.json").read_text(encoding="utf-8"))
    return list(payload["instruments"])


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "data_dir": tmp_path / "runtime",
        "snapshot_dir": tmp_path / "snapshots",
        "database_path": tmp_path / "yubond.sqlite3",
        "snapshot_max_age_seconds": 7 * 86_400,
        "future_timestamp_tolerance_seconds": 300,
    }
    values.update(overrides)
    return Settings(**values)


@contextmanager
def client_for(
    tmp_path: Path,
    *,
    clock: FixedClock | None = None,
    **settings_overrides: Any,
) -> Iterator[tuple[TestClient, FastAPI]]:
    settings = make_settings(tmp_path, **settings_overrides)
    app = create_app(settings, clock or FixedClock(DEFAULT_NOW))
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, app


def create_snapshot(client: TestClient) -> str:
    response = client.post("/v1/snapshots", json=market_payload())
    assert response.status_code == 201, response.text
    return str(response.json()["snapshot_id"])


def price_request(snapshot_id: str, instrument: dict[str, Any]) -> dict[str, Any]:
    return {
        "snapshot_id": snapshot_id,
        "trade_date": "2024-01-16",
        "instrument": instrument,
    }
