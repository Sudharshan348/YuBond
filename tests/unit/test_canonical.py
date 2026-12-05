from __future__ import annotations

import math
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.infra.canonical import (
    CanonicalizationError,
    canonical_decimal,
    canonical_json,
    sha256_hex,
    utc_iso,
)


def test_canonical_json_is_stable_and_sorted() -> None:
    left = {"b": 1, "a": [2, 3]}
    right = {"a": [2, 3], "b": 1}
    assert canonical_json(left) == canonical_json(right) == '{"a":[2,3],"b":1}'


def test_canonical_decimal_normalizes() -> None:
    assert canonical_decimal(Decimal("0.0530")) == "0.053"
    assert canonical_decimal(Decimal("1.00")) == "1"
    assert canonical_decimal(Decimal("-0.00")) == "0"
    with pytest.raises(CanonicalizationError):
        canonical_decimal(Decimal("NaN"))


def test_canonical_json_rejects_nan() -> None:
    with pytest.raises(CanonicalizationError):
        canonical_json({"value": math.nan})


def test_sha_and_utc_iso() -> None:
    assert len(sha256_hex("abc")) == 64
    assert utc_iso(datetime(2024, 1, 15, 12, tzinfo=UTC)) == "2024-01-15T12:00:00Z"
    with pytest.raises(CanonicalizationError):
        utc_iso(datetime(2024, 1, 15, 12))
