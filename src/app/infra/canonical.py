from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any


class CanonicalizationError(ValueError):
    pass


def canonical_decimal(value: Decimal) -> str:
    if not value.is_finite():
        raise CanonicalizationError("decimal values must be finite")
    normalized = value.normalize()
    if normalized == 0:
        return "0"
    return format(normalized, "f")


def canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise CanonicalizationError(str(exc)) from exc


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise CanonicalizationError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def utc_now_iso(value: datetime) -> str:
    return utc_iso(value)


def is_finite_number(value: float) -> bool:
    return math.isfinite(value)
