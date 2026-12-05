from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS = Counter(
    "yubi_http_requests_total",
    "HTTP requests.",
    ("method", "path", "status"),
)
HTTP_LATENCY = Histogram(
    "yubi_http_request_duration_seconds",
    "HTTP request latency.",
    ("method", "path"),
)
PRICING_REQUESTS = Counter(
    "yubi_pricing_requests_total",
    "Pricing requests and outcomes.",
    ("outcome",),
)
PRICING_LATENCY = Histogram(
    "yubi_pricing_duration_seconds",
    "Pricing service latency.",
)
BATCH_SIZE = Histogram(
    "yubi_pricing_batch_size",
    "Batch pricing request size.",
    buckets=(1, 2, 5, 10, 50, 100, 500, 1000, 10000),
)
CURVE_CACHE_HITS = Counter(
    "yubi_curve_cache_hits_total",
    "Curve cache hits.",
)
CURVE_CACHE_MISSES = Counter(
    "yubi_curve_cache_misses_total",
    "Curve cache misses.",
)
ACTIVE_PRICING = Gauge(
    "yubi_active_pricing_requests",
    "Pricing requests currently holding a concurrency slot.",
)
ERRORS = Counter(
    "yubi_errors_total",
    "Application errors by stable code.",
    ("code",),
)

PRICING_BONDS = Counter(
    "yubi_pricing_bonds_total",
    "Bond prices computed.",
)
CURVE_BOOTSTRAP_LATENCY = Histogram(
    "yubi_curve_bootstrap_duration_seconds",
    "Cold curve bootstrap latency.",
)
YIELD_SOLVER_ITERATIONS = Histogram(
    "yubi_yield_solver_iterations",
    "Newton iterations used by the yield solver.",
    buckets=(1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30, 50, 80),
)
YIELD_SOLVER_FALLBACKS = Counter(
    "yubi_yield_solver_fallbacks_total",
    "Yield solves that fell back to Brent bracketing.",
)
