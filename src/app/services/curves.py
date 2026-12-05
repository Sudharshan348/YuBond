from __future__ import annotations

import threading
import time
from collections import OrderedDict

from app.config import Settings
from app.errors import AppError, ErrorCode
from app.infra import metrics
from app.marketdata.curve import DiscountCurve
from app.services.snapshots import SnapshotContent, StoredSnapshot


class CurveService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, DiscountCurve] = OrderedDict()

    def get(self, snapshot: StoredSnapshot) -> DiscountCurve:
        with self._lock:
            cached = self._cache.get(snapshot.snapshot_id)
            if cached is not None:
                self._cache.move_to_end(snapshot.snapshot_id)
                metrics.CURVE_CACHE_HITS.inc()
                return cached
            metrics.CURVE_CACHE_MISSES.inc()
        started = time.perf_counter()
        try:
            content = SnapshotContent.from_payload(snapshot.payload)
            curve = package_curve(content)
        except (ValueError, TypeError) as exc:
            raise AppError(
                ErrorCode.CURVE_ERROR,
                422,
                "Curve construction failed",
                str(exc),
            ) from exc
        finally:
            metrics.CURVE_BOOTSTRAP_LATENCY.observe(time.perf_counter() - started)
        with self._lock:
            existing = self._cache.get(snapshot.snapshot_id)
            if existing is not None:
                self._cache.move_to_end(snapshot.snapshot_id)
                return existing
            self._cache[snapshot.snapshot_id] = curve
            while len(self._cache) > self._settings.curve_cache_size:
                self._cache.popitem(last=False)
        return curve

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


def package_curve(content: SnapshotContent) -> DiscountCurve:
    from app.marketdata.bootstrap import bootstrap_curve

    return bootstrap_curve(content.curve_spec())
