# YuBond: High-Precision Bond Pricing Engine

Deterministic bond pricing, risk analytics, auditable market snapshots, and price-elasticity
estimation for **Problem 1** of the Yubi engineering challenge.

YuBond turns market curve data into exact contractual cash flows and prices, solving yields,
duration, convexity, DV01, and credit-spread scenarios against immutable snapshots. A
versioned FastAPI service, CLI client, SQLite audit/idempotency store, and reference-tested
pricing engine make the result reproducible rather than a one-off calculator.

## Quickstart

Prerequisites: Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
make run
```

`make run` syncs the pinned runtime environment and runs the sample end-to-end demo:
schedule generation, cash flows, curve bootstrap, clean/dirty/accrued prices, YTM and risk.
It completes in roughly 30 seconds on a clean checkout.

Start the API:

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
uv run python -m app.cli snapshot-get <SNAPSHOT_ID>
uv run python -m app.cli curve <SNAPSHOT_ID> --allow-stale
uv run python -m app.cli price <SNAPSHOT_ID> 2024-01-16 \
  --instrument-file /tmp/instrument.json --allow-stale
uv run python -m app.cli batch-price <SNAPSHOT_ID> 2024-01-16 \
  --instruments-file data/sample/instruments.json --allow-stale
uv run python -m app.cli elasticity --file /tmp/observations.json
```

Sample data is dated 2024, so `--allow-stale` is expected for the demo. Normal use should
submit a current `as_of` timestamp.

Tests and checks:

```bash
make test     # full pytest + QuantLib parity
make lint     # ruff check + format check
make type     # mypy
make bench    # 10k/100k benchmark harness
make docker-build
make docker-run
```

## What is implemented

### Fixed-income domain

- Fixed-rate bullet, zero-coupon, and amortizing bonds.
- Day counts: ACT/360, ACT/365F, ACT/ACT ICMA, 30/360 US, 30E/360.
- US and UK calendars; Following/Modified Following/Preceding/None.
- Annual, semi-annual, quarterly, monthly schedules; backward/forward generation; EOM and
  stubs; T+0/T+1/T+2 settlement.
- Deposit + par-swap bootstrap; log-linear interpolation on log discount factors.
- DCF at settlement; accrued/clean/dirty; YTM with Newton and Brent fallback; Macaulay and
  modified duration; convexity; DV01; continuous credit spreads.
- Price elasticity: log-log OLS with controls, HC1 robust standard errors, t-based confidence
  intervals, guardrails, holdout MAPE, bounded revenue-maximization, and optional
  marginal-cost profit-maximization.

### Production surface

- `POST/GET /v1/snapshots`, `POST /v1/price`, `POST /v1/price:batch`,
  `GET /v1/curves/{id}`, `POST /v1/elasticity`.
- Content-addressed immutable snapshots saved as canonical JSON; SHA-256 id; replayable.
- SQLite WAL for snapshot metadata, audit events, and idempotency records.
- `Idempotency-Key` replay/conflict handling; explicit stale/future timestamp policy.
- RFC 7807 problem+json with stable code, request id, engine version, schema version.
- Optional `YUBI_API_KEY`; bounded concurrency with 429; retries with jitter; circuit-breaker
  primitive; graceful shutdown; `/healthz`, `/readyz`, `/metrics`, `/docs`.
- LRU curve cache keyed by immutable snapshot id.
- CLI client and tests for the real HTTP path.

## Architecture

```text
CLI / client
    -> FastAPI /v1
    -> validation + request id + metrics
    -> content-addressed snapshot (JSON + SQLite metadata/audit)
    -> curve service (bootstrap + LRU)
    -> pricing engine (schedule -> cash flows -> DCF -> YTM -> risk)
    -> elasticity (log-log OLS / HC1)
    -> audit/metrics/storage
```

```text
src/app/
  api/          HTTP boundary, schemas, errors, middleware, routes
  domain/       calendars, day counts, schedules, instruments, exact cash flows
  marketdata/   deposits/swaps, bootstrap, interpolation, discount curve
  pricing/      fast cash-flow prep, DCF, YTM solver, risk, elasticity helpers
  services/     snapshots, curves, pricing, idempotency, elasticity orchestration
  infra/        SQLite, snapshot file store, canonical JSON, resilience, metrics, clock
tests/
  unit/ property/ golden/ invariants/ adversarial/ integration/ determinism/ load/
benchmarks/     reproducible benchmark harness
data/sample/    deterministic sample inputs
docs/           API, conventions, benchmarks, presentation guide, AI audit
```

## Correctness and testing

- **1,581 tests**, **90.97% statement coverage**.
- **1,450 QuantLib 1.44 reference cases** committed as fixtures:
  - 640 schedule cases (calendars, frequencies, business-day rules, EOM, stubs, leap years),
  - 50 day-count cases (including 30/360 US February rules and ICMA long stubs),
  - 120 cash-flow cases,
  - 640 pricing cases (clean/dirty/accrued/YTM/duration/convexity/DV01/spread).
- Golden parity: 1e-8 prices and 1e-10 yields.
- Property/invariant tests: clean + accrued = dirty; price monotone in yield; duration
  bounds; positive convexity; finite outputs; deterministic repeats.
- Adversarial: leap day, EOM, holiday settlement, stubs, duplicate/out-of-order pillars,
  malformed JSON, huge schedules, corrupt snapshot, closed database, batch limits, concurrent
  duplicate idempotency.
- CI: ruff, mypy, full test suite with coverage gate, Docker build, container
  health/readiness smoke.

## Benchmarks

Measured on **2 vCPUs** (`taskset -c 0,1`) with 10,000 instruments and 257,500 cash flows:

- API batch: p50 1.36 s, p95 1.44 s, **p99 1.44 s** (target <2 s).
- Service batch: p99 1.17 s; 9,175 bonds/s; 236k cash flows/s.
- 100,000 instruments: 10.8 s service batch; 9,240 bonds/s; 238k cash flows/s; 221 MB peak.
- YTM solver: 4.56 Newton iterations average; 0 Brent fallbacks.
- Naive HTTP per-bond loop: 2.31 ms/request; batch is **22.7x** faster per bond.
- Naive service bootstrap-per-bond loop: 0.877 ms/bond; batch is **8.05x** faster. The
  remaining inner-loop cost is per-bond cash-flow/solver work; full 10x analysis is in
  [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md).

A local Docker daemon was unavailable; the Docker image is built and smoke-tested in CI.
The benchmark is uncontainerized and reports no local cgroup limits.

## Conventions and assumptions

- Prices are per 100 notional.
- Contractual dates and cash-flow amounts use integer/`Decimal` arithmetic; DCF and YTM use
  float64 in a fixed operation order. Half-even rounding belongs at currency presentation.
- YTM default: ACT/365F, compounding at coupon frequency (annual for zero-coupon).
- Credit spreads are continuous and applied from settlement.
- Curve extrapolation is rejected rather than silently invented.
- Stale snapshots require explicit `allow_stale=true`; future timestamps are rejected.
- Out of scope: callables, floaters, inflation-linked bonds, FX, tax, ex-dividend, live
  feeds, and auth beyond an optional API key. QuantLib is development-only and is not in the
  runtime image.

## Documentation

- [`docs/API.md`](docs/API.md): endpoints, errors, idempotency, staleness, CLI.
- [`docs/CONVENTIONS.md`](docs/CONVENTIONS.md): date/day-count/schedule/curve/pricing details.
- [`docs/ELASTICITY.md`](docs/ELASTICITY.md): OLS/HC1, guardrails, revenue/profit prices.
- [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md): environment, tables, speedups, 10x analysis.
- [`docs/PRESENTATION.md`](docs/PRESENTATION.md): plain-language study guide, slide outline,
  demo script, likely reviewer Q&A.
- [`docs/AI_AUDIT.md`](docs/AI_AUDIT.md): real AI-generated defects, diagnosis, fixes.
- [`SUBMISSION.md`](SUBMISSION.md): the required concise technical submission.

## Repository hygiene

- Dependencies are pinned by `pyproject.toml` + `uv.lock`; runtime containers use
  `uv sync --frozen --no-dev`.
- Docker base image is digest-pinned; container runs as a non-root user.
- The assignment PDF, local caches, generated snapshots/databases, benchmark outputs, and
  secrets are ignored and checked by CI.
