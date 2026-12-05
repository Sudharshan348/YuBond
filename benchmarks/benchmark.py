from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import subprocess
import tempfile
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
from fastapi.testclient import TestClient
from prometheus_client import Histogram

from app.api.converters import instrument
from app.api.schemas import FixedRateBulletSchema
from app.config import Settings
from app.domain.date_utils import add_months
from app.domain.enums import CalendarName, DayCountConvention, Frequency
from app.infra import metrics
from app.infra.clock import FixedClock
from app.main import create_app
from app.marketdata.bootstrap import bootstrap_curve
from app.pricing.engine import price_bond
from app.services.curves import CurveService
from app.services.pricing import PricingService
from app.services.snapshots import SnapshotContent, StoredSnapshot

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_MARKET = ROOT / "data" / "sample" / "market_data.json"
TRADE_DATE = date(2024, 1, 16)
FREQUENCIES = [
    Frequency.ANNUAL,
    Frequency.SEMIANNUAL,
    Frequency.QUARTERLY,
    Frequency.MONTHLY,
]
DAY_COUNTS = [
    DayCountConvention.ACT_360,
    DayCountConvention.ACT_365F,
    DayCountConvention.ACT_ACT_ICMA,
    DayCountConvention.THIRTY_360_US,
    DayCountConvention.THIRTY_E_360,
]


def _metric_counter(name: str) -> float:
    metric = getattr(metrics, name)
    try:
        return float(metric._value.get())
    except AttributeError:
        return 0.0


def _histogram(name: str) -> tuple[float, float]:
    histogram: Histogram = getattr(metrics, name)
    count = 0.0
    total = 0.0
    for metric in histogram.collect():
        for sample in metric.samples:
            if sample.name.endswith("_count"):
                count += float(sample.value)
            elif sample.name.endswith("_sum"):
                total += float(sample.value)
    return count, total


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {"p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
    array = np.asarray(values, dtype=np.float64)
    return {
        "p50": float(np.percentile(array, 50)),
        "p95": float(np.percentile(array, 95)),
        "p99": float(np.percentile(array, 99)),
        "max": float(np.max(array)),
    }


def _read_first(*paths: str) -> str | None:
    for path in paths:
        try:
            value = Path(path).read_text(encoding="utf-8").strip()
            if value:
                return value
        except OSError:
            continue
    return None


def _memory_total() -> str | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                return line.split(":", 1)[1].strip()
    except OSError:
        return None
    return None


def _environment() -> dict[str, Any]:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        commit = None
    affinity = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
    cgroup_cpu = _read_first("/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
    cgroup_memory = _read_first(
        "/sys/fs/cgroup/memory.max",
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",
    )
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "affinity_cores": affinity,
        "memory_total": _memory_total(),
        "cgroup_cpu": cgroup_cpu,
        "cgroup_memory": cgroup_memory,
        "commit_sha": commit,
        "image_digest": os.environ.get("YUBOND_IMAGE_DIGEST", "not-containerized"),
        "numpy": np.__version__,
    }


def _market_content() -> SnapshotContent:
    payload = json.loads(SAMPLE_MARKET.read_text(encoding="utf-8"))
    return SnapshotContent.from_payload(
        {
            "schema_version": payload["schema_version"],
            "as_of": payload["as_of"],
            "calendar": payload["calendar"],
            "interpolation": payload["interpolation"],
            "deposits": payload["deposits"],
            "swaps": payload["swaps"],
        }
    )


def _instrument_payload(index: int) -> dict[str, Any]:
    maturity_years = 1 + index % 8
    maturity = add_months(date(2024, 1, 15), 12 * maturity_years)
    coupon = Decimal("0.03") + Decimal(index % 50) / Decimal(1000)
    return {
        "type": "fixed_rate_bullet",
        "name": f"BENCH-{index}",
        "effective_date": "2024-01-15",
        "maturity_date": maturity.isoformat(),
        "notional": str(100 + (index % 7)),
        "coupon_rate": str(coupon),
        "frequency": FREQUENCIES[index % len(FREQUENCIES)].value,
        "day_count": DAY_COUNTS[index % len(DAY_COUNTS)].value,
        "calendar": (CalendarName.US if index % 2 == 0 else CalendarName.UK).value,
        "business_day_convention": "Following",
        "end_of_month": bool(index % 2),
        "schedule_direction": "backward",
        "settlement_days": 2,
    }


def _domain_bonds(count: int) -> list[Any]:
    bonds = []
    for index in range(count):
        schema = FixedRateBulletSchema.model_validate(_instrument_payload(index))
        bonds.append(instrument(schema))
    return bonds


def _stored_snapshot(content: SnapshotContent) -> StoredSnapshot:
    payload = content.payload()
    return StoredSnapshot(
        snapshot_id="0" * 64,
        payload=payload,
        as_of=datetime(2024, 1, 15, 12, tzinfo=UTC),
        created_at=datetime(2024, 1, 16, tzinfo=UTC),
        schema_version="1",
        engine_version="benchmark",
        stale=False,
        stale_accepted=False,
    )


def _cashflow_total(bonds: list[Any]) -> int:
    return sum(len(bond.cashflows()) for bond in bonds)


def _service_benchmark(
    bonds: list[Any],
    snapshot: StoredSnapshot,
    runs: int,
) -> dict[str, Any]:
    settings = Settings(
        data_dir=Path(tempfile.mkdtemp(prefix="yubond-bench-")),
        snapshot_dir=Path(tempfile.mkdtemp(prefix="yubond-bench-snap-")),
        database_path=Path(tempfile.mkdtemp(prefix="yubond-bench-db-")) / "bench.sqlite3",
        max_concurrent_pricing=8,
    )
    curves = CurveService(settings)
    pricing = PricingService(settings=settings, curves=curves)
    curves.clear()
    cold_started = time.perf_counter()
    pricing.price_batch(snapshot, bonds, TRADE_DATE)
    cold_elapsed = time.perf_counter() - cold_started

    latencies: list[float] = []
    for _ in range(runs):
        started = time.perf_counter()
        result = pricing.price_batch(snapshot, bonds, TRADE_DATE)
        latencies.append(time.perf_counter() - started)
        if any(item.error is not None for item in result.results):
            raise RuntimeError("benchmark encountered a pricing error")
    total = sum(latencies)
    percentiles = _percentiles(latencies)
    return {
        "n": len(bonds),
        "cold_seconds": cold_elapsed,
        "warm_seconds": latencies,
        "percentiles_seconds": percentiles,
        "bonds_per_second": len(bonds) * len(latencies) / total,
        "bootstrap_seconds": _histogram("CURVE_BOOTSTRAP_LATENCY")[1],
        "cache_hits": _metric_counter("CURVE_CACHE_HITS"),
        "cache_misses": _metric_counter("CURVE_CACHE_MISSES"),
        "solver_iterations": _histogram("YIELD_SOLVER_ITERATIONS"),
        "solver_fallbacks": _metric_counter("YIELD_SOLVER_FALLBACKS"),
    }


def _naive_benchmark(
    bonds: list[Any],
    content: SnapshotContent,
    count: int,
) -> dict[str, Any]:
    selected = bonds[:count]
    spec = content.curve_spec()
    started = time.perf_counter()
    for bond in selected:
        curve = bootstrap_curve(spec)
        price_bond(bond, curve, TRADE_DATE)
    elapsed = time.perf_counter() - started
    return {
        "n": len(selected),
        "seconds": elapsed,
        "bonds_per_second": len(selected) / elapsed,
        "milliseconds_per_bond": elapsed * 1000.0 / len(selected),
        "bootstrap_per_bond": True,
    }


def _api_benchmark(
    bonds_payload: list[dict[str, Any]],
    runs: int,
    single_n: int = 50,
) -> dict[str, Any]:
    temp = Path(tempfile.mkdtemp(prefix="yubond-api-bench-"))
    settings = Settings(
        data_dir=temp / "runtime",
        snapshot_dir=temp / "snapshots",
        database_path=temp / "db.sqlite3",
        snapshot_max_age_seconds=365 * 86_400,
    )
    app = create_app(settings, FixedClock(datetime(2024, 1, 16, 12, tzinfo=UTC)))
    body_instruments = bonds_payload
    body_bytes = json.dumps(
        {
            "snapshot_id": "0" * 64,
            "trade_date": TRADE_DATE.isoformat(),
            "instruments": body_instruments,
        }
    ).encode()
    parse_started = time.perf_counter()
    json.loads(body_bytes)
    parse_seconds = time.perf_counter() - parse_started
    with TestClient(app, raise_server_exceptions=False) as client:
        snapshot_response = client.post(
            "/v1/snapshots",
            json=json.loads(SAMPLE_MARKET.read_text(encoding="utf-8")),
        )
        if snapshot_response.status_code != 201:
            raise RuntimeError(snapshot_response.text)
        snapshot_id = snapshot_response.json()["snapshot_id"]
        request = {
            "snapshot_id": snapshot_id,
            "trade_date": TRADE_DATE.isoformat(),
            "instruments": body_instruments,
        }
        app.state.container.curves.clear()
        started = time.perf_counter()
        cold_response = client.post("/v1/price:batch", json=request)
        cold_elapsed = time.perf_counter() - started
        if cold_response.status_code != 200:
            raise RuntimeError(cold_response.text)
        latencies: list[float] = []
        for _ in range(runs):
            started = time.perf_counter()
            response = client.post("/v1/price:batch", json=request)
            latencies.append(time.perf_counter() - started)
            if response.status_code != 200:
                raise RuntimeError(response.text)
        single_latencies: list[float] = []
        single_count = min(single_n, len(body_instruments))
        for index in range(single_count):
            single_request = {
                "snapshot_id": snapshot_id,
                "trade_date": TRADE_DATE.isoformat(),
                "instrument": body_instruments[index],
            }
            started = time.perf_counter()
            response = client.post("/v1/price", json=single_request)
            single_latencies.append(time.perf_counter() - started)
            if response.status_code != 200:
                raise RuntimeError(response.text)
    return {
        "n": len(body_instruments),
        "request_bytes": len(body_bytes),
        "json_parse_seconds": parse_seconds,
        "cold_seconds": cold_elapsed,
        "warm_seconds": latencies,
        "percentiles_seconds": _percentiles(latencies),
        "bonds_per_second": len(body_instruments) * len(latencies) / sum(latencies),
        "solver_iterations": _histogram("YIELD_SOLVER_ITERATIONS"),
        "solver_fallbacks": _metric_counter("YIELD_SOLVER_FALLBACKS"),
        "naive_http": {
            "n": single_count,
            "percentiles_seconds": _percentiles(single_latencies),
            "milliseconds_per_request": (
                sum(single_latencies) * 1000.0 / len(single_latencies) if single_latencies else 0.0
            ),
            "requests_per_second": (
                len(single_latencies) / sum(single_latencies) if single_latencies else 0.0
            ),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="YuBond benchmark")
    parser.add_argument("--n", type=int, default=10_000)
    parser.add_argument("--api-n", type=int, default=10_000)
    parser.add_argument("--naive-n", type=int, default=200)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--single-n", type=int, default=50)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "benchmarks" / "results" / "benchmark.json"
    )
    args = parser.parse_args()
    content = _market_content()
    snapshot = _stored_snapshot(content)
    bonds = _domain_bonds(args.n)
    cashflows = _cashflow_total(bonds)
    started = time.perf_counter()
    curve = bootstrap_curve(content.curve_spec())
    bootstrap_seconds = time.perf_counter() - started
    cold_started = time.perf_counter()
    for bond in bonds[: min(args.n, 100)]:
        price_bond(bond, curve, TRADE_DATE)
    first_pricing_seconds = time.perf_counter() - cold_started
    service = _service_benchmark(bonds, snapshot, args.runs)
    naive = _naive_benchmark(bonds, content, min(args.naive_n, args.n))
    api = _api_benchmark(
        [_instrument_payload(index) for index in range(min(args.api_n, args.n))],
        args.runs,
        args.single_n,
    )
    optimized_per_bond = service["percentiles_seconds"]["p50"] / args.n
    naive_speedup = (
        naive["milliseconds_per_bond"] / (optimized_per_bond * 1000.0)
        if optimized_per_bond > 0
        else None
    )
    http_speedup = (
        api["naive_http"]["milliseconds_per_request"] / (optimized_per_bond * 1000.0)
        if optimized_per_bond > 0 and api["naive_http"]["n"] > 0
        else None
    )
    result = {
        "environment": _environment(),
        "dataset": {
            "n": args.n,
            "api_n": min(args.api_n, args.n),
            "naive_n": min(args.naive_n, args.n),
            "cashflows": cashflows,
            "first_100_bonds_pricing_seconds": first_pricing_seconds,
            "bootstrap_seconds": bootstrap_seconds,
            "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0,
        },
        "service": service,
        "api": api,
        "naive": naive,
        "speedup": {
            "optimized_per_bond_ms": optimized_per_bond * 1000.0,
            "naive_per_bond_ms": naive["milliseconds_per_bond"],
            "naive_service_vs_batch": naive_speedup,
            "naive_http_per_request_ms": api["naive_http"]["milliseconds_per_request"],
            "naive_http_vs_batch": http_speedup,
        },
        "notes": {
            "metric_counter_api": "Counters are read from the process registry.",
            "cold_vs_warm": (
                "Cold API/service runs include one curve bootstrap; "
                "warm runs reuse the curve cache."
            ),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
