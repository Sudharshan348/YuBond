from __future__ import annotations

import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from app.config import Settings
from app.domain.instruments import Bond
from app.errors import AppError, ErrorCode
from app.infra import metrics
from app.marketdata.curve import CurveError, DiscountCurve
from app.pricing.engine import PriceResult, PricingError, price_bond
from app.pricing.yield_solver import YieldError
from app.services.curves import CurveService
from app.services.snapshots import StoredSnapshot


class ConcurrencyGate:
    def __init__(self, limit: int, timeout: float) -> None:
        self._semaphore = threading.BoundedSemaphore(limit)
        self._timeout = timeout

    @contextmanager
    def slot(self) -> Iterator[None]:
        acquired = self._semaphore.acquire(timeout=self._timeout)
        if not acquired:
            raise AppError(
                ErrorCode.SERVER_BUSY,
                429,
                "Server busy",
                "The pricing queue is full; retry shortly.",
                headers={"Retry-After": "1"},
            )
        metrics.ACTIVE_PRICING.inc()
        try:
            yield
        finally:
            metrics.ACTIVE_PRICING.dec()
            self._semaphore.release()


@dataclass(frozen=True, slots=True)
class PriceItemResult:
    name: str
    result: PriceResult | None
    error: AppError | None


@dataclass(frozen=True, slots=True)
class BatchPricingResult:
    stale: bool
    results: tuple[PriceItemResult, ...]


class PricingService:
    def __init__(
        self,
        *,
        settings: Settings,
        curves: CurveService,
    ) -> None:
        self._settings = settings
        self._curves = curves
        self._gate = ConcurrencyGate(
            settings.max_concurrent_pricing,
            settings.pricing_queue_timeout_seconds,
        )

    def _check_stale(self, snapshot: StoredSnapshot, allow_stale: bool) -> None:
        if snapshot.stale and not allow_stale:
            raise AppError(
                ErrorCode.SNAPSHOT_STALE,
                409,
                "Stale snapshot rejected",
                "The snapshot is stale; pass allow_stale=true to price it.",
            )

    def _price(
        self,
        snapshot: StoredSnapshot,
        curve: DiscountCurve,
        instrument: Bond,
        trade_date: date,
        spread: float,
        *,
        collect_metrics: bool = True,
    ) -> PriceResult:
        started = time.perf_counter()
        _ = snapshot
        try:
            result = price_bond(
                instrument,
                curve,
                trade_date,
                spread=spread,
            )
        except (PricingError, YieldError, CurveError, ValueError) as exc:
            if collect_metrics:
                metrics.PRICING_REQUESTS.labels(outcome="error").inc()
            raise AppError(
                ErrorCode.PRICING_ERROR,
                422,
                "Pricing failed",
                str(exc),
            ) from exc
        finally:
            if collect_metrics:
                metrics.PRICING_LATENCY.observe(time.perf_counter() - started)
        if collect_metrics:
            metrics.PRICING_REQUESTS.labels(outcome="success").inc()
            metrics.PRICING_BONDS.inc()
        return result

    def price(
        self,
        snapshot: StoredSnapshot,
        instrument: Bond,
        trade_date: date,
        *,
        spread: float = 0.0,
        allow_stale: bool = False,
    ) -> PriceResult:
        self._check_stale(snapshot, allow_stale)
        with self._gate.slot():
            curve = self._curves.get(snapshot)
            return self._price(snapshot, curve, instrument, trade_date, spread)

    def price_batch(
        self,
        snapshot: StoredSnapshot,
        instruments: Sequence[Bond],
        trade_date: date,
        *,
        spread: float = 0.0,
        allow_stale: bool = False,
    ) -> BatchPricingResult:
        self._check_stale(snapshot, allow_stale)
        instruments = list(instruments)
        metrics.BATCH_SIZE.observe(len(instruments))
        with self._gate.slot():
            curve = self._curves.get(snapshot)
            results: list[PriceItemResult] = []
            for instrument in instruments:
                try:
                    result = self._price(snapshot, curve, instrument, trade_date, spread)
                    results.append(
                        PriceItemResult(
                            name=instrument.name,
                            result=result,
                            error=None,
                        )
                    )
                except AppError as exc:
                    results.append(
                        PriceItemResult(
                            name=instrument.name,
                            result=None,
                            error=exc,
                        )
                    )
        return BatchPricingResult(stale=snapshot.stale, results=tuple(results))
