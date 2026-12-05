from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from app.cli import app


def test_version_command() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["engine_version"] == "0.1.0"


def test_demo_command() -> None:
    sample_dir = Path(__file__).resolve().parents[2] / "data" / "sample"
    result = CliRunner().invoke(app, ["demo", "--sample-dir", str(sample_dir)])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["engine_version"] == "0.1.0"
    assert len(payload["instruments"]) == 3
    assert payload["instruments"][0]["total_principal"] == "1000000"
    for instrument in payload["instruments"]:
        assert "pricing" in instrument
        assert 0.0 < instrument["pricing"]["ytm"] < 0.1


def test_help_lists_v1_commands() -> None:
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in (
        "snapshot-create",
        "snapshot-get",
        "price",
        "batch-price",
        "curve",
        "elasticity",
    ):
        assert command in result.stdout


class _FakeResponse:
    status_code = 200
    text = "{}"

    def json(self) -> dict[str, object]:
        return {"ok": True}


class _FakeClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def create_snapshot(self, payload: object) -> _FakeResponse:
        self.calls.append("create_snapshot")
        return _FakeResponse()

    def get_snapshot(self, snapshot_id: str) -> _FakeResponse:
        self.calls.append("get_snapshot")
        return _FakeResponse()

    def price(self, payload: object, *, idempotency_key: str | None = None) -> _FakeResponse:
        self.calls.append("price")
        return _FakeResponse()

    def batch_price(self, payload: object, *, idempotency_key: str | None = None) -> _FakeResponse:
        self.calls.append("batch_price")
        return _FakeResponse()

    def curve(self, snapshot_id: str, *, allow_stale: bool = False) -> _FakeResponse:
        self.calls.append("curve")
        return _FakeResponse()

    def elasticity(self, payload: object, *, idempotency_key: str | None = None) -> _FakeResponse:
        self.calls.append("elasticity")
        return _FakeResponse()

    def close(self) -> None:
        self.calls.append("close")


def test_api_commands_with_fake_client(tmp_path: Path, monkeypatch: object) -> None:
    import app.cli as cli_module

    fake = _FakeClient()
    monkeypatch.setattr(cli_module, "_api_client", lambda *args: fake)  # type: ignore[attr-defined]
    market = tmp_path / "market.json"
    market.write_text("{}", encoding="utf-8")
    instrument = tmp_path / "instrument.json"
    instrument.write_text('{"type":"zero_coupon"}', encoding="utf-8")
    instruments = tmp_path / "instruments.json"
    instruments.write_text('{"instruments":[]}', encoding="utf-8")
    observations = tmp_path / "observations.json"
    observations.write_text("[]", encoding="utf-8")

    runner = CliRunner()
    commands = [
        ["snapshot-create", "--file", str(market)],
        ["snapshot-get", "abc"],
        [
            "price",
            "abc",
            "2024-01-16",
            "--instrument-file",
            str(instrument),
        ],
        [
            "batch-price",
            "abc",
            "2024-01-16",
            "--instruments-file",
            str(instruments),
        ],
        ["curve", "abc"],
        ["elasticity", "--file", str(observations)],
    ]
    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code == 0, result.stdout
    assert [call for call in fake.calls if call != "close"] == [
        "create_snapshot",
        "get_snapshot",
        "price",
        "batch_price",
        "curve",
        "elasticity",
    ]
