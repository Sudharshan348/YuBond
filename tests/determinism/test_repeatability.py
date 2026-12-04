from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from typing import Any

from app.domain.enums import CalendarName, DayCountConvention, Frequency
from app.domain.instruments import FixedRateBulletBond


def _payload() -> dict[str, Any]:
    bond = FixedRateBulletBond(
        name="deterministic",
        effective_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        notional=Decimal(100),
        coupon_rate=Decimal("0.07"),
        frequency=Frequency.SEMIANNUAL,
        day_count=DayCountConvention.ACT_ACT_ICMA,
        calendar=CalendarName.US,
    )
    return {
        "schedule": [value.isoformat() for value in bond.schedule().dates],
        "cashflows": [
            {
                "payment_date": flow.payment_date.isoformat(),
                "accrual_start": flow.accrual_start.isoformat(),
                "accrual_end": flow.accrual_end.isoformat(),
                "year_fraction": str(flow.year_fraction),
                "coupon_amount": str(flow.coupon_amount),
                "principal_amount": str(flow.principal_amount),
            }
            for flow in bond.cashflows()
        ],
    }


def test_repeated_runs_produce_identical_canonical_hash() -> None:
    first = json.dumps(_payload(), sort_keys=True, separators=(",", ":")).encode()
    second = json.dumps(_payload(), sort_keys=True, separators=(",", ":")).encode()
    assert first == second
    assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()
