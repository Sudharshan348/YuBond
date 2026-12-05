from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, cast

from app.infra.resilience import retry_call

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id TEXT PRIMARY KEY,
    as_of TEXT NOT NULL,
    created_at TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    stale_accepted INTEGER NOT NULL,
    path TEXT NOT NULL,
    payload_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT,
    event TEXT NOT NULL,
    entity_id TEXT,
    payload_hash TEXT,
    engine_version TEXT,
    created_at TEXT NOT NULL,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    endpoint TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON audit_events(created_at);
CREATE INDEX IF NOT EXISTS idx_snapshots_as_of ON snapshots(as_of);
"""


class SQLiteDatabase:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._connection: sqlite3.Connection | None = None

    def initialize(self) -> None:
        with self._lock:
            if self._connection is not None:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(
                self.path,
                check_same_thread=False,
                timeout=5.0,
            )
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")
            connection.execute("PRAGMA busy_timeout=5000")
            connection.execute("PRAGMA foreign_keys=ON")
            connection.executescript(_SCHEMA)
            connection.commit()
            self._connection = connection

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._connection is None

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("database is not initialized")
        return self._connection

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> sqlite3.Cursor:
        def operation() -> sqlite3.Cursor:
            with self._lock:
                connection = self._require_connection()
                cursor = connection.execute(sql, parameters)
                connection.commit()
                return cursor

        return retry_call(
            operation,
            attempts=3,
            retry_on=(sqlite3.OperationalError,),
        )

    def executemany(
        self,
        sql: str,
        rows: Iterable[Sequence[Any]],
    ) -> None:
        def operation() -> None:
            with self._lock:
                connection = self._require_connection()
                connection.executemany(sql, rows)
                connection.commit()

        retry_call(operation, attempts=3, retry_on=(sqlite3.OperationalError,))

    def query_one(
        self,
        sql: str,
        parameters: Sequence[Any] = (),
    ) -> sqlite3.Row | None:
        with self._lock:
            connection = self._require_connection()
            return cast(sqlite3.Row | None, connection.execute(sql, parameters).fetchone())

    def query_all(
        self,
        sql: str,
        parameters: Sequence[Any] = (),
    ) -> list[sqlite3.Row]:
        with self._lock:
            connection = self._require_connection()
            return list(connection.execute(sql, parameters).fetchall())

    def health(self) -> bool:
        try:
            row = self.query_one("SELECT 1 AS ok")
            return bool(row and row["ok"] == 1)
        except (sqlite3.Error, RuntimeError):
            return False

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None
