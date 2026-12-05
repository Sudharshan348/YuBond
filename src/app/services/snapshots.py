from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.config import Settings
from app.domain.enums import CalendarName, DayCountConvention, Frequency, InterpolationMethod
from app.errors import AppError, ErrorCode
from app.infra.canonical import (
    CanonicalizationError,
    canonical_decimal,
    canonical_json,
    sha256_hex,
    utc_iso,
)
from app.infra.clock import Clock
from app.infra.file_store import SnapshotFileError, SnapshotFileStore
from app.infra.repositories import AuditService, SnapshotRecord, SnapshotRepository
from app.marketdata.bootstrap import CurveSpec, Deposit, Swap

_ID_PATTERN = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class SnapshotContent:
    schema_version: str
    as_of: datetime
    calendar: CalendarName
    interpolation: InterpolationMethod
    deposits: tuple[Deposit, ...]
    swaps: tuple[Swap, ...]

    def __post_init__(self) -> None:
        if self.schema_version != "1":
            raise ValueError("unsupported snapshot schema version")
        if self.as_of.tzinfo is None:
            raise ValueError("as_of must be timezone-aware")

    def _deposit_payload(self, deposit: Deposit) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "rate": canonical_decimal(deposit.rate),
            "day_count": deposit.day_count.value,
        }
        if deposit.tenor is not None:
            payload["tenor"] = deposit.tenor
        if deposit.maturity_date is not None:
            payload["maturity_date"] = deposit.maturity_date.isoformat()
        return payload

    def _swap_payload(self, swap: Swap) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "rate": canonical_decimal(swap.rate),
            "frequency": swap.frequency.value,
            "day_count": swap.day_count.value,
        }
        if swap.tenor is not None:
            payload["tenor"] = swap.tenor
        if swap.maturity_date is not None:
            payload["maturity_date"] = swap.maturity_date.isoformat()
        return payload

    def payload(self) -> dict[str, Any]:
        deposits = sorted(
            self.deposits,
            key=lambda value: (
                value.tenor or "",
                value.maturity_date.isoformat() if value.maturity_date else "",
            ),
        )
        swaps = sorted(
            self.swaps,
            key=lambda value: (
                value.tenor or "",
                value.maturity_date.isoformat() if value.maturity_date else "",
            ),
        )
        return {
            "schema_version": self.schema_version,
            "as_of": utc_iso(self.as_of),
            "calendar": self.calendar.value,
            "interpolation": self.interpolation.value,
            "deposits": [self._deposit_payload(value) for value in deposits],
            "swaps": [self._swap_payload(value) for value in swaps],
        }

    def curve_spec(self) -> CurveSpec:
        return CurveSpec(
            as_of=self.as_of.astimezone(UTC).date(),
            calendar=self.calendar,
            deposits=self.deposits,
            swaps=self.swaps,
            interpolation=self.interpolation,
        )

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> SnapshotContent:
        deposits: list[Deposit] = []
        for item in payload["deposits"]:
            deposits.append(
                Deposit(
                    tenor=item.get("tenor"),
                    rate=Decimal(item["rate"]),
                    day_count=DayCountConvention(item["day_count"]),
                    maturity_date=(
                        date.fromisoformat(item["maturity_date"])
                        if item.get("maturity_date")
                        else None
                    ),
                )
            )
        swaps: list[Swap] = []
        for item in payload["swaps"]:
            swaps.append(
                Swap(
                    tenor=item.get("tenor"),
                    rate=Decimal(item["rate"]),
                    frequency=Frequency(item["frequency"]),
                    day_count=DayCountConvention(item["day_count"]),
                    maturity_date=(
                        date.fromisoformat(item["maturity_date"])
                        if item.get("maturity_date")
                        else None
                    ),
                )
            )
        return cls(
            schema_version=str(payload["schema_version"]),
            as_of=datetime.fromisoformat(str(payload["as_of"]).replace("Z", "+00:00")),
            calendar=CalendarName(str(payload["calendar"])),
            interpolation=InterpolationMethod(str(payload["interpolation"])),
            deposits=tuple(deposits),
            swaps=tuple(swaps),
        )


@dataclass(frozen=True, slots=True)
class StoredSnapshot:
    snapshot_id: str
    payload: dict[str, Any]
    as_of: datetime
    created_at: datetime
    schema_version: str
    engine_version: str
    stale: bool
    stale_accepted: bool


class SnapshotService:
    def __init__(
        self,
        *,
        settings: Settings,
        clock: Clock,
        repository: SnapshotRepository,
        files: SnapshotFileStore,
        audit: AuditService,
    ) -> None:
        self._settings = settings
        self._clock = clock
        self._repository = repository
        self._files = files
        self._audit = audit

    def _stale(self, as_of: datetime) -> bool:
        return self._clock.now() - as_of > timedelta(
            seconds=self._settings.snapshot_max_age_seconds
        )

    def _record(self, record: SnapshotRecord, payload: dict[str, Any]) -> StoredSnapshot:
        return StoredSnapshot(
            snapshot_id=record.snapshot_id,
            payload=payload,
            as_of=record.as_of,
            created_at=record.created_at,
            schema_version=record.schema_version,
            engine_version=record.engine_version,
            stale=self._stale(record.as_of),
            stale_accepted=record.stale_accepted,
        )

    def _load_payload(self, snapshot_id: str) -> tuple[str, dict[str, Any]]:
        try:
            text = self._files.read(snapshot_id)
        except FileNotFoundError as exc:
            raise AppError(
                ErrorCode.SNAPSHOT_CORRUPT,
                500,
                "Snapshot storage error",
                "The snapshot payload is missing.",
            ) from exc
        except SnapshotFileError as exc:
            raise AppError(
                ErrorCode.SNAPSHOT_CORRUPT,
                500,
                "Snapshot storage error",
                str(exc),
            ) from exc
        if sha256_hex(text) != snapshot_id:
            raise AppError(
                ErrorCode.SNAPSHOT_CORRUPT,
                500,
                "Snapshot storage error",
                "The snapshot content hash does not match its identifier.",
            )
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AppError(
                ErrorCode.SNAPSHOT_CORRUPT,
                500,
                "Snapshot storage error",
                "The snapshot payload is not valid JSON.",
            ) from exc
        if not isinstance(payload, dict):
            raise AppError(
                ErrorCode.SNAPSHOT_CORRUPT,
                500,
                "Snapshot storage error",
                "The snapshot payload has an invalid shape.",
            )
        return text, payload

    def create(
        self,
        content: SnapshotContent,
        *,
        allow_stale: bool,
        request_id: str | None,
    ) -> tuple[StoredSnapshot, bool]:
        try:
            canonical = canonical_json(content.payload())
        except CanonicalizationError as exc:
            raise AppError(
                ErrorCode.INVALID_REQUEST,
                422,
                "Invalid snapshot",
                str(exc),
            ) from exc
        snapshot_id = sha256_hex(canonical)
        as_of = content.as_of.astimezone(UTC)
        now = self._clock.now()
        if as_of > now + timedelta(seconds=self._settings.future_timestamp_tolerance_seconds):
            raise AppError(
                ErrorCode.FUTURE_TIMESTAMP,
                422,
                "Future snapshot rejected",
                "The snapshot timestamp is in the future.",
            )
        if (
            now - as_of > timedelta(seconds=self._settings.snapshot_max_age_seconds)
            and not allow_stale
        ):
            raise AppError(
                ErrorCode.SNAPSHOT_STALE,
                422,
                "Stale snapshot rejected",
                "The snapshot is stale; pass allow_stale=true to accept it.",
            )

        existing = self._repository.get(snapshot_id)
        if existing is not None:
            self._load_payload(snapshot_id)
            return self._record(existing, json.loads(canonical)), False

        try:
            path = self._files.write(snapshot_id, canonical)
        except SnapshotFileError as exc:
            raise AppError(
                ErrorCode.SNAPSHOT_CORRUPT,
                500,
                "Snapshot storage error",
                str(exc),
            ) from exc
        record = SnapshotRecord(
            snapshot_id=snapshot_id,
            as_of=as_of,
            created_at=now,
            schema_version=content.schema_version,
            engine_version=self._settings.engine_version,
            stale_accepted=allow_stale and self._stale(as_of),
            path=str(path),
            payload_hash=snapshot_id,
        )
        inserted = self._repository.save(record)
        self._audit.log(
            "snapshot.created",
            request_id=request_id,
            entity_id=snapshot_id,
            payload_hash=snapshot_id,
            engine_version=self._settings.engine_version,
            detail=f"created={inserted}",
        )
        return self._record(record, json.loads(canonical)), True

    def get(self, snapshot_id: str) -> StoredSnapshot:
        if not _ID_PATTERN.fullmatch(snapshot_id):
            raise AppError(
                ErrorCode.SNAPSHOT_NOT_FOUND,
                404,
                "Snapshot not found",
                "The requested snapshot does not exist.",
            )
        record = self._repository.get(snapshot_id)
        if record is None:
            raise AppError(
                ErrorCode.SNAPSHOT_NOT_FOUND,
                404,
                "Snapshot not found",
                "The requested snapshot does not exist.",
            )
        _, payload = self._load_payload(snapshot_id)
        return self._record(record, payload)

    def get_for_pricing(
        self,
        snapshot_id: str,
        *,
        allow_stale: bool,
    ) -> StoredSnapshot:
        snapshot = self.get(snapshot_id)
        if snapshot.stale and not allow_stale:
            raise AppError(
                ErrorCode.SNAPSHOT_STALE,
                409,
                "Stale snapshot rejected",
                "The snapshot is stale; pass allow_stale=true to price it.",
            )
        return snapshot

    def latest(self) -> StoredSnapshot | None:
        record = self._repository.latest()
        if record is None:
            return None
        _, payload = self._load_payload(record.snapshot_id)
        return self._record(record, payload)


def copy_with_stale(snapshot: StoredSnapshot, stale: bool) -> StoredSnapshot:
    return replace(snapshot, stale=stale)
