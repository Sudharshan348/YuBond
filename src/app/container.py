from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings
from app.infra.clock import Clock, SystemClock
from app.infra.db import SQLiteDatabase
from app.infra.file_store import SnapshotFileStore
from app.infra.repositories import (
    AuditService,
    SQLiteAuditRepository,
    SQLiteIdempotencyRepository,
    SQLiteSnapshotRepository,
)
from app.services.curves import CurveService
from app.services.idempotency import IdempotencyService
from app.services.pricing import PricingService
from app.services.snapshots import SnapshotService


@dataclass(slots=True)
class Container:
    settings: Settings
    clock: Clock
    database: SQLiteDatabase
    snapshots: SnapshotService
    curves: CurveService
    pricing: PricingService
    idempotency: IdempotencyService
    audit: AuditService
    snapshot_repository: SQLiteSnapshotRepository
    audit_repository: SQLiteAuditRepository

    @classmethod
    def build(cls, settings: Settings, clock: Clock | None = None) -> Container:
        resolved_clock = clock or SystemClock()
        database = SQLiteDatabase(settings.database_path)
        snapshot_repository = SQLiteSnapshotRepository(database)
        audit_repository = SQLiteAuditRepository(database)
        idempotency_repository = SQLiteIdempotencyRepository(database)
        audit = AuditService(audit_repository, resolved_clock)
        files = SnapshotFileStore(settings.snapshot_dir)
        snapshots = SnapshotService(
            settings=settings,
            clock=resolved_clock,
            repository=snapshot_repository,
            files=files,
            audit=audit,
        )
        curves = CurveService(settings)
        pricing = PricingService(settings=settings, curves=curves)
        idempotency = IdempotencyService(idempotency_repository, resolved_clock)
        return cls(
            settings=settings,
            clock=resolved_clock,
            database=database,
            snapshots=snapshots,
            curves=curves,
            pricing=pricing,
            idempotency=idempotency,
            audit=audit,
            snapshot_repository=snapshot_repository,
            audit_repository=audit_repository,
        )

    def initialize(self) -> None:
        self.settings.prepare_directories()
        self.database.initialize()

    def close(self) -> None:
        self.curves.clear()
        self.database.close()
