from __future__ import annotations

import json
from pathlib import Path

SAMPLE_DIR = Path(__file__).resolve().parents[1] / "data" / "sample"


def write_json(name: str, payload: dict[str, object]) -> None:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    path = SAMPLE_DIR / name
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    write_json(
        "market_data.json",
        {
            "schema_version": "1",
            "as_of": "2024-01-15T12:00:00Z",
            "calendar": "US",
            "interpolation": "log_linear",
            "deposits": [
                {"tenor": "1M", "rate": "0.0530", "day_count": "ACT/360"},
                {"tenor": "3M", "rate": "0.0520", "day_count": "ACT/360"},
                {"tenor": "6M", "rate": "0.0505", "day_count": "ACT/360"},
            ],
            "swaps": [
                {"tenor": "1Y", "rate": "0.0480", "frequency": "annual", "day_count": "30/360 US"},
                {"tenor": "2Y", "rate": "0.0450", "frequency": "annual", "day_count": "30/360 US"},
                {"tenor": "5Y", "rate": "0.0425", "frequency": "annual", "day_count": "30/360 US"},
                {"tenor": "10Y", "rate": "0.0440", "frequency": "annual", "day_count": "30/360 US"},
            ],
        },
    )
    write_json(
        "instruments.json",
        {
            "schema_version": "1",
            "instruments": [
                {
                    "type": "fixed_rate_bullet",
                    "name": "DEMO-7%-2026",
                    "effective_date": "2024-01-15",
                    "maturity_date": "2026-01-15",
                    "notional": "1000000",
                    "coupon_rate": "0.07",
                    "frequency": "semi_annual",
                    "day_count": "ACT/360",
                    "calendar": "US",
                    "business_day_convention": "Following",
                    "end_of_month": False,
                    "schedule_direction": "backward",
                    "settlement_days": 2,
                },
                {
                    "type": "zero_coupon",
                    "name": "DEMO-ZERO-2025",
                    "effective_date": "2024-01-15",
                    "maturity_date": "2025-01-15",
                    "notional": "1000000",
                    "day_count": "ACT/365F",
                    "calendar": "US",
                    "business_day_convention": "Following",
                    "settlement_days": 2,
                },
                {
                    "type": "amortizing",
                    "name": "DEMO-AMORT-2025",
                    "effective_date": "2024-01-15",
                    "maturity_date": "2025-01-15",
                    "notional": "1000000",
                    "coupon_rate": "0.08",
                    "principal_payments": ["500000", "500000"],
                    "frequency": "semi_annual",
                    "day_count": "30/360 US",
                    "calendar": "UK",
                    "business_day_convention": "Modified Following",
                    "end_of_month": False,
                    "schedule_direction": "backward",
                    "settlement_days": 2,
                },
            ],
        },
    )
    print(f"wrote sample data to {SAMPLE_DIR}")


if __name__ == "__main__":
    main()
