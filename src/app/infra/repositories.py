from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.infra.clock import Clock
from app.infra.db import SQLiteDatabase


@dataclass(frozen=True, slots=True)
class SnapshotRecord:
    snapshot_id: str
    as_of: datetime
    created_at: datetime
    schema_version: str
    engine_version: str
    stale_accepted: bool
    path: str
    payload_hash: str


@dataclass(frozen=True, slots=True)
class AuditEvent:
    request_id: str | None
    event: str
    entity_id: str | None
    payload_hash: str | None
    engine_version: str | None
    created_at: datetime
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class IdempotencyRecord:
    key: str
    endpoint: str
    request_hash: str
    status_code: int
    response_json: str
    created_at: datetime


class SnapshotRepository(Protocol):
    def save(self, record: SnapshotRecord) -> bool: ...

    def get(self, snapshot_id: str) -> SnapshotRecord | None: ...

    def latest(self) -> SnapshotRecord | None: ...


class AuditRepository(Protocol):
    def log(self, event: AuditEvent) -> None: ...

    def list_recent(self, limit: int = 100) -> list[AuditEvent]: ...


class IdempotencyRepository(Protocol):
    def get(self, key: str) -> IdempotencyRecord | None: ...

    def save(self, record: IdempotencyRecord) -> None: ...


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class SQLiteSnapshotRepository:
    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database

    def save(self, record: SnapshotRecord) -> bool:
        cursor = self._database.execute(
            """
            INSERT OR IGNORE INTO snapshots
                (id, as_of, created_at, schema_version, engine_version,
                 stale_accepted, path, payload_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.snapshot_id,
                record.as_of.isoformat(),
                record.created_at.isoformat(),
                record.schema_version,
                record.engine_version,
                int(record.stale_accepted),
                record.path,
                record.payload_hash,
            ),
        )
        return cursor.rowcount > 0

    def get(self, snapshot_id: str) -> SnapshotRecord | None:
        row = self._database.query_one(
            "SELECT * FROM snapshots WHERE id = ?",
            (snapshot_id,),
        )
        if row is None:
            return None
        return SnapshotRecord(
            snapshot_id=row["id"],
            as_of=_dt(row["as_of"]),
            created_at=_dt(row["created_at"]),
            schema_version=row["schema_version"],
            engine_version=row["engine_version"],
            stale_accepted=bool(row["stale_accepted"]),
            path=row["path"],
            payload_hash=row["payload_hash"],
        )

    def latest(self) -> SnapshotRecord | None:
        row = self._database.query_one(
            "SELECT * FROM snapshots ORDER BY as_of DESC, created_at DESC LIMIT 1"
        )
        if row is None:
            return None
        return SnapshotRecord(
            snapshot_id=row["id"],
            as_of=_dt(row["as_of"]),
            created_at=_dt(row["created_at"]),
            schema_version=row["schema_version"],
            engine_version=row["engine_version"],
            stale_accepted=bool(row["stale_accepted"]),
            path=row["path"],
            payload_hash=row["payload_hash"],
        )


class SQLiteAuditRepository:
    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database

    def log(self, event: AuditEvent) -> None:
        self._database.execute(
            """
            INSERT INTO audit_events
                (request_id, event, entity_id, payload_hash, engine_version,
                 created_at, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.request_id,
                event.event,
                event.entity_id,
                event.payload_hash,
                event.engine_version,
                event.created_at.isoformat(),
                event.detail,
            ),
        )

    def list_recent(self, limit: int = 100) -> list[AuditEvent]:
        rows = self._database.query_all(
            "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [
            AuditEvent(
                request_id=row["request_id"],
                event=row["event"],
                entity_id=row["entity_id"],
                payload_hash=row["payload_hash"],
                engine_version=row["engine_version"],
                created_at=_dt(row["created_at"]),
                detail=row["detail"],
            )
            for row in rows
        ]


class SQLiteIdempotencyRepository:
    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database

    def get(self, key: str) -> IdempotencyRecord | None:
        row = self._database.query_one(
            "SELECT * FROM idempotency_keys WHERE key = ?",
            (key,),
        )
        if row is None:
            return None
        return IdempotencyRecord(
            key=row["key"],
            endpoint=row["endpoint"],
            request_hash=row["request_hash"],
            status_code=int(row["status_code"]),
            response_json=row["response_json"],
            created_at=_dt(row["created_at"]),
        )

    def save(self, record: IdempotencyRecord) -> None:
        self._database.execute(
            """
            INSERT INTO idempotency_keys
                (key, endpoint, request_hash, status_code, response_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                record.key,
                record.endpoint,
                record.request_hash,
                record.status_code,
                record.response_json,
                record.created_at.isoformat(),
            ),
        )


class AuditService:
    def __init__(self, repository: AuditRepository, clock: Clock) -> None:
        self._repository = repository
        self._clock = clock

    def log(
        self,
        event: str,
        *,
        request_id: str | None = None,
        entity_id: str | None = None,
        payload_hash: str | None = None,
        engine_version: str | None = None,
        detail: str | None = None,
    ) -> None:
        self._repository.log(
            AuditEvent(
                request_id=request_id,
                event=event,
                entity_id=entity_id,
                payload_hash=payload_hash,
                engine_version=engine_version,
                created_at=self._clock.now(),
                detail=detail,
            )
        )
