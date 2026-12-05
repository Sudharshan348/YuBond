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
- **Phase 3+ (next):** content-addressed snapshots, hardened FastAPI surface, CLI client,
  elasticity, adversarial/load testing, and benchmarks.

**Verification:** 1,539 tests pass, including 1,450 QuantLib 1.44 reference cases across
schedules, day counts, cash flows, clean/dirty/accrued, YTM, duration, convexity, DV01,
and spreads; 88.97% statement coverage. `make run` bootstraps the sample curve, prices the
sample bonds, and completes in under 40 seconds locally. Several real defects found by the
fixtures and property tests are documented in `docs/AI_AUDIT.md`.

## Quickstart

Prerequisites: Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
make run
```

`make run` synchronizes the pinned runtime environment and runs an end-to-end convention
demo. The full service starts with:

```bash
make api
# http://127.0.0.1:8000/healthz
# http://127.0.0.1:8000/readyz
# http://127.0.0.1:8000/docs
```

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
  marketdata/   curve construction and interpolation (Phase 2)
  pricing/      pricing, yield solving, risk analytics (Phase 2)
  services/     application orchestration (Phase 3)
  infra/        storage, resilience, logging, metrics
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

- Market snapshots are canonicalized and content-addressed (Phase 3).
- The runtime database is SQLite in WAL mode; snapshots are immutable JSON files.
- Sample data under `data/sample/` is deterministic and committed.
- Generated runtime data, caches, databases, PDFs, and secrets are ignored and checked in CI.

## Development rules

- All dependencies are pinned in `uv.lock`; runtime containers use `uv sync --frozen --no-dev`.
- `make test` runs the complete local suite. `make run` is the one-command acceptance path.
- QuantLib is development-only and is never installed in the runtime image.
- Phase commits go through a branch and CI; `main` only receives green commits.

## Roadmap

1. Content-addressed snapshots, RFC 7807 API, CLI client, idempotency, stale-data policy,
   audit, bounded queues, retries/circuit breaker, and graceful shutdown.
2. Elasticity OLS with HC1 standard errors, confidence intervals, guardrails, holdout MAPE.
3. Adversarial, determinism, concurrency and load tests; benchmark report and tuning.
4. Final submission documentation and frozen target commit.
