# Benchmarks

All figures below come from the committed benchmark harness at
`benchmarks/benchmark.py`. They are measured results, not targets.

## Environment

| Parameter | Value |
|---|---|
| Machine | AMD Ryzen 5 7530U, WSL2 Linux 6.6 |
| CPU allocation | `taskset -c 0,1` (2 logical vCPUs); host reports 12 |
| RAM | 7,789,776 kB total; no cgroup memory limit in local WSL |
| Python | 3.12.14 |
| NumPy | 2.2.1 |
| Commit measured | `c74b28fb4d73c6844fbadc285eb997a5ab112fab` |
| Container image | Local benchmark was uncontainerized; Docker build + health/readiness smoke is green in CI. Base image is digest-pinned `python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`. |

The local environment has no Docker daemon, so the benchmark is not run under a local
container limit. The CI run below builds the runtime image and performs the Docker smoke
test.

CI reference: https://github.com/Sudharshan348/YuBond/actions/runs/47548836951

## Datasets

| Mode | Bonds | Cash flows | Request bytes |
|---|---:|---:|---:|
| 10k service | 10,000 | 257,500 | n/a |
| 10k API batch | 10,000 | 257,500 | 3,461,518 |
| 100k service | 100,000 | 2,575,000 | n/a |

Instruments vary maturity (1-8 years), coupon (3.0-7.9%), frequency (annual, semi,
quarterly, monthly), day count (all five), US/UK calendar, EOM, and notional. The same
instrument set is replayed for warm runs.

## 10k results (2 vCPU)

| Metric | Service batch | HTTP API batch |
|---|---:|---:|
| Cold (includes curve bootstrap) | 1.094 s | 1.414 s |
| p50 | 1.090 s | 1.359 s |
| p95 | 1.157 s | 1.440 s |
| p99 | **1.166 s** | **1.440 s** |
| Bonds/sec (warm) | 9,175 | 7,242 |
| Cash flows/sec (warm) | 236,265 | 186,485 |
| Peak RSS | 223 MB | 223 MB |
| Curve bootstrap (direct) | 1.27 ms | included |
| JSON parse (API only) | n/a | 31.7 ms |

**Target check:** 10k API p99 = 1.44 s on two vCPUs, below the 2 s target.

## 100k results (service layer)

| Metric | Value |
|---|---:|
| Cold total | 10.97 s |
| Warm total | 10.82 s |
| p50 / p95 / p99 (single run) | 10.82 s / 10.82 s / 10.82 s |
| Bonds/sec | 9,240 |
| Cash flows/sec | 237,933 |
| Peak RSS | 221 MB |
| Curve cache | 1 hit / 1 miss (one cold + one warm batch) |
| Solver iterations | 4.56 average, 0 Brent fallbacks |

## Naive baselines and speedup

Two baselines are reported so the comparison is explicit:

1. **Naive HTTP per-bond loop**: one `POST /v1/price` request per bond. At 100 requests,
   p50 2.31 ms and p99 4.40 ms per request. The optimized 10k batch is **22.7x faster per
   bond**.
2. **Naive service loop with per-bond bootstrap**: rebuild the curve and reprice each bond.
   At 100 bonds, 0.877 ms/bond. The optimized batch is **8.05x faster per bond** at 10k;
   at 100k it is 8.38x. The remaining gap is per-bond schedule/cash-flow construction and
   the YTM solve, not the curve bootstrap. The 22.7x HTTP result is the end-to-end
   per-request baseline; the 8x service result is reported honestly as the inner-loop floor.

The optimized path reuses one bootstrapped curve, caches schedules and day-count fraction
templates, prepares per-100 cash flows once, and computes discount and analytic derivative
in the same YTM pass. The 10k service latency improved from ~9 ms/bond during the first
profile to ~0.109 ms/bond.

## Solver and cache diagnostics

- Yield solver: 4.56 Newton iterations per bond on average; **0 Brent fallbacks** after
  fixing the tolerance/precompute issue.
- Curve cache: 5 hits / 1 miss for the 10k warm-run workload (83%); 1/1 for the 100k
  one-cold/one-warm workload (50%).
- The cache key is the immutable snapshot id, with interpolation included in the
  snapshot content hash.

## 10x bottleneck analysis

| Stage | 10k observation | At 10x (100k) and remediation |
|---|---|---|
| JSON/Pydantic/response | 32 ms parse + ~269 ms API overhead; response serialization is the remainder | Stream or use a more compact batch representation; pre-size result lists; consider orjson |
| Per-bond schedule/cash flows | ~0.05 ms/bond in the fast path; caches hit for repeated terms | Precompute schedule/fraction templates for the whole request; group by term sheet |
| YTM solver | ~0.04 ms/bond; 4.56 iterations | Vectorize Newton across bonds with NumPy; use a safe closed bracket |
| Curve/bootstrap | ~1.3 ms once per snapshot; cached | Already amortized; keep immutable snapshot cache |
| Single writer / audit | One batched audit insert in batch; per-request inserts in HTTP loop | Batch audit writes; Postgres for multi-writer scale; keep idempotency in a transaction |
| GIL/object overhead | Single process; 2 vCPU | Multiple uvicorn workers / process pool; Rust/C++ kernel for larger scale |

The 100k service run is ~10.8 s (9,240 bonds/s), so a 10x higher request rate cannot be met
by the current single-process Python path under the same latency SLO without parallelism or
vectorization. That is the main scaling limit; the repository boundary and immutable
snapshots make a worker pool or a Postgres-backed deployment the next step.

## Reproduce

```bash
# 2-vCPU local run
taskset -c 0,1 uv run python benchmarks/benchmark.py \
  --n 10000 --api-n 10000 --naive-n 100 --runs 5 --single-n 100 \
  --output /tmp/bench10k.json

# 100k service run
taskset -c 0,1 uv run python benchmarks/benchmark.py \
  --n 100000 --api-n 1000 --naive-n 50 --runs 1 --single-n 20 \
  --output /tmp/bench100k.json
```

The harness reports the environment, commit SHA, image digest environment variable, dataset
sizes, cold/warm timings, p50/p95/p99, bonds/sec, cash-flow counts, bootstrap time, peak RSS,
solver iterations, fallback count, and cache counters.
