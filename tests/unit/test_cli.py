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
