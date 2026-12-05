from __future__ import annotations

import json
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from app.config import Settings
from app.domain.date_utils import add_months
from app.domain.enums import CalendarName, DayCountConvention, Frequency
from app.domain.instruments import FixedRateBulletBond
from app.services.curves import CurveService
from app.services.pricing import PricingService
from app.services.snapshots import SnapshotContent, StoredSnapshot


@pytest.mark.load
def test_10k_batch_service_load(tmp_path: Path) -> None:
    payload = json.loads(
        (Path(__file__).resolve().parents[2] / "data" / "sample" / "market_data.json").read_text(
            encoding="utf-8"
        )
    )
    content = SnapshotContent.from_payload(
        {
            "schema_version": payload["schema_version"],
            "as_of": payload["as_of"],
            "calendar": payload["calendar"],
            "interpolation": payload["interpolation"],
            "deposits": payload["deposits"],
            "swaps": payload["swaps"],
        }
    )
    snapshot = StoredSnapshot(
        snapshot_id="a" * 64,
        payload=content.payload(),
        as_of=datetime(2024, 1, 15, 12, tzinfo=UTC),
        created_at=datetime(2024, 1, 16, tzinfo=UTC),
        schema_version="1",
        engine_version="load-test",
        stale=False,
        stale_accepted=False,
    )
    bonds = [
        FixedRateBulletBond(
            name=f"load-{index}",
            effective_date=date(2024, 1, 15),
            maturity_date=add_months(date(2024, 1, 15), 12 * (1 + index % 5)),
            notional=Decimal(100),
            coupon_rate=Decimal("0.03") + Decimal(index % 50) / Decimal(1000),
            frequency=(Frequency.ANNUAL, Frequency.SEMIANNUAL, Frequency.QUARTERLY)[index % 3],
            day_count=(DayCountConvention.ACT_360, DayCountConvention.ACT_365F)[index % 2],
            calendar=CalendarName.US,
        )
        for index in range(10_000)
    ]
    settings = Settings(
        data_dir=tmp_path / "runtime",
        snapshot_dir=tmp_path / "snapshots",
        database_path=tmp_path / "load.sqlite3",
        max_concurrent_pricing=8,
    )
    curves = CurveService(settings)
    pricing = PricingService(settings=settings, curves=curves)
    started = time.perf_counter()
    result = pricing.price_batch(snapshot, bonds, date(2024, 1, 16))
    elapsed = time.perf_counter() - started
    assert len(result.results) == 10_000
    assert all(item.error is None for item in result.results)
    assert elapsed < 5.0
