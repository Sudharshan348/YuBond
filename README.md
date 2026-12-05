# YuBond: High-Precision Bond Pricing Engine

Deterministic, high-throughput bond pricing with exact convention handling, auditable
market snapshots, risk analytics, and price-elasticity estimation.

This repository implements **Problem 1** of the Yubi engineering challenge. The code is
built in gated phases; this README reflects the implemented surface and the remaining
roadmap.

## Current status

- **Phase 0 (foundation):** pinned Python 3.12 / `uv.lock`, FastAPI skeleton, Dockerfile,
  Makefile, CI, configuration, sample-data generator, repository hygiene checks.
- **Phase 1 (conventions):** US and UK calendars, business-day conventions, five day-count
  conventions, schedule generation with EOM and stubs, and cash flows for fixed-rate bullet,
  zero-coupon, and amortizing bonds.
- **Phase 2 (curves and pricing):** deposit/swap bootstrap, log-linear discount-factor
  interpolation, DCF pricing at settlement, accrued/clean/dirty, YTM with Newton plus
  Brent fallback, Macaulay/modified duration, convexity, DV01, and continuous credit
  spreads. QuantLib 1.44 reference fixtures cover 640 pricing combinations.
- **Phase 3 (service hardening):** content-addressed snapshots, SQLite WAL metadata/audit/
  idempotency, stale/future timestamp policy, RFC 7807 errors, request IDs, optional API
  key, bounded concurrency with 429, retries with jitter, circuit-breaker primitive,
  Prometheus metrics, health/readiness, graceful shutdown, LRU curve cache, and CLI client.
- **Phase 4 (elasticity):** log-log OLS with controls, HC1 robust standard errors, t-based
  confidence intervals, sample/variation/conditioning guardrails, deterministic holdout
  MAPE, bounded revenue-maximization, and optional profit-maximization with marginal cost.
- **Phase 5+ (next):** adversarial/load/determinism expansion, benchmark tuning, final
  documentation and submission freeze.

**Verification:** 1,576 tests pass, including 1,450 QuantLib 1.44 reference cases across
schedules, day counts, cash flows, clean/dirty/accrued, YTM, duration, convexity, DV01,
spreads, API behavior, storage, and elasticity invariants; 91.36% statement coverage.
`make run` bootstraps the sample curve, prices the sample bonds, and completes in under
40 seconds locally. Several real defects found during verification are documented in
`docs/AI_AUDIT.md`.

## Quickstart

Prerequisites: Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
make run
```

`make run` synchronizes the pinned runtime environment and runs an end-to-end convention,
curve, and pricing demo. The full service starts with:

```bash
make api
# http://127.0.0.1:8000/healthz
# http://127.0.0.1:8000/readyz
# http://127.0.0.1:8000/metrics
# http://127.0.0.1:8000/docs
```

The CLI talks to the running service:

```bash
uv run python -m app.cli snapshot-create --file data/sample/market_data.json --allow-stale
uv run python -m app.cli price <SNAPSHOT_ID> 2024-01-16 \
  --instrument-file /tmp/instrument.json --allow-stale
uv run python -m app.cli elasticity --file /tmp/observations.json
```

See [`docs/API.md`](docs/API.md) for request/response examples, idempotency, stale-data
policy, error codes, and optional API-key configuration.

Tests, lint, and type checks:

```bash
make test
make lint
make type
```

Docker:

```bash
make docker-build
make docker-run
```

## Repository layout

```text
src/app/
  api/          HTTP boundary, schemas, error handling
  domain/       calendars, day counts, business days, schedules, instruments, cash flows
  marketdata/   curve construction and interpolation
  pricing/      pricing, yield solving, risk analytics, elasticity math
  services/     snapshots, curves, pricing, idempotency, elasticity orchestration
  infra/        SQLite, file store, canonical JSON, resilience, metrics
tests/
  unit/ property/ golden/ invariants/ adversarial/ api/ determinism/ load/
benchmarks/     throughput and latency measurements
data/sample/    committed deterministic sample inputs
scripts/        fixture generation and developer utilities
docs/           conventions, benchmarks, defense notes, AI audit
```

## Conventions implemented in Phase 1

| Area | Supported |
|---|---|
| Instruments | fixed-rate bullet, zero-coupon, amortizing |
| Day counts | ACT/360, ACT/365F, ACT/ACT ICMA, 30/360 US, 30E/360 |
| Calendars | US, UK |
| Business-day rules | Following, Modified Following, Preceding, None |
| Frequencies | annual, semi-annual, quarterly, monthly |
| Schedule features | backward/forward generation, EOM, front/back stubs |
| Settlement | T+0 / T+1 / T+2 |
| Curve | deposits, par swaps, sequential bootstrap, log-linear log-DF interpolation |
| Pricing | DCF at settlement, accrued, clean/dirty, YTM, duration, convexity, DV01, spreads |

Exact date arithmetic and cash-flow amounts use integer day counts and `Decimal`. Discounting
uses float64 in a fixed operation order, with half-even rounding reserved for reported
currency amounts. Yields use ACT/365F with compounding at the coupon frequency (annual for
zero-coupon bonds); credit spreads are continuous and applied from settlement. Detailed
formulas and edge-case notes live in `docs/CONVENTIONS.md`.

## Data and determinism

- Market snapshots are canonicalized, content-addressed, replayable, and audited.
- The runtime database is SQLite in WAL mode; snapshots are immutable JSON files.
- Price and batch requests support idempotency keys; stale snapshots require explicit opt-in.
- Sample data under `data/sample/` is deterministic and committed.
- Generated runtime data, caches, databases, PDFs, and secrets are ignored and checked in CI.

## Development rules

- All dependencies are pinned in `uv.lock`; runtime containers use `uv sync --frozen --no-dev`.
- `make test` runs the complete local suite. `make run` is the one-command acceptance path.
- QuantLib is development-only and is never installed in the runtime image.
- Phase commits go through a branch and CI; `main` only receives green commits.

## Documentation

- [`docs/API.md`](docs/API.md): HTTP and CLI surface, errors, idempotency, staleness.
- [`docs/CONVENTIONS.md`](docs/CONVENTIONS.md): date, day-count, schedule, curve, pricing,
  yield and risk conventions.
- [`docs/ELASTICITY.md`](docs/ELASTICITY.md): OLS/HC1 formulation, guardrails and price
  optimization.
- [`docs/AI_AUDIT.md`](docs/AI_AUDIT.md): real AI-generated defects, diagnosis and fixes.

## Roadmap

1. Adversarial, determinism, concurrency and 100k load tests; benchmark report and tuning.
2. Clean-room verification, Docker acceptance run, final `SUBMISSION.md`, frozen SHA.
