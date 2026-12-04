from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "runtime",
        snapshot_dir=tmp_path / "runtime" / "snapshots",
        database_path=tmp_path / "runtime" / "yubond.sqlite3",
    )
    return TestClient(create_app(settings))


def test_health_ready_version_and_root(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        health = client.get("/healthz", headers={"X-Request-ID": "req-123"})
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.headers["X-Request-ID"] == "req-123"

        ready = client.get("/readyz")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"

        version = client.get("/version")
        assert version.status_code == 200
        assert version.json()["engine_version"] == "0.1.0"

        root = client.get("/")
        assert root.status_code == 200
        assert root.json()["service"] == "YuBond"

        docs = client.get("/docs")
        assert docs.status_code == 200
