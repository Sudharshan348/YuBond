# YuBond: project guide and presentation script

This document is written for someone who did not build the project. It explains the finance
concepts, the engineering design, what was tested, what the numbers mean, and how to demo
it. The final section is a slide-by-slide outline you can copy into PowerPoint.

## 1. One-sentence pitch

YuBond is a deterministic bond-pricing and risk service: it turns market curve data into
exact contractual cash flows, prices bonds and portfolios against an immutable snapshot,
solves yields and risk metrics, and estimates price elasticity, with auditability,
idempotency, staleness checks, and reproducible tests.

## 2. The problem in plain English

A bond is a loan packaged as a security. The buyer pays money today and receives:

- coupons (interest payments) on scheduled dates;
- the principal back at maturity.

To price it, you need to know:

1. **When** each cash flow happens. This sounds trivial until weekends, holidays, month
   ends, leap years, and coupon schedules with stubs are involved.
2. **How much** each cash flow is. Different day-count conventions produce different
   fractions of a year for the same dates.
3. **How to discount** each cash flow. A curve converts future money into today's money.
4. **What the market implies.** Yield to maturity (YTM) is the single rate that reproduces
   the observed clean price. Duration, convexity, and DV01 describe sensitivity to yield.
5. **How demand reacts to price.** The elasticity extension estimates how quantity changes
   with price.

The challenge asks for high throughput and exact conventions, not a textbook single-bond
calculator. Hidden edge cases are the main risk.

## 3. Bond vocabulary you must know for the defense

| Term | Meaning |
|---|---|
| Notional/face | Principal amount used to scale coupons |
| Coupon rate | Annual rate paid on principal, split by frequency |
| Maturity | Date principal is repaid |
| Schedule | Contractual coupon dates |
| Stub | Irregular first or last coupon period |
| EOM | End-of-month schedule rule |
| Business-day convention | Rule for moving a date off a weekend/holiday |
| Day count | Rule converting two dates into a year fraction |
| Discount factor (DF) | Present value today of 1 unit paid at a future date |
| Clean price | Quoted price excluding accrued interest |
| Accrued interest | Coupon earned by the seller since the last coupon date |
| Dirty price | Clean + accrued; the actual present value at settlement |
| YTM | Single yield that reprices the bond's cash flows |
| Macaulay duration | PV-weighted average time to cash flows |
| Modified duration | Percentage price change per unit yield change |
| Convexity | Curvature of price versus yield |
| DV01 | Price change for a 1 basis-point yield move |
| Curve bootstrap | Building discount factors from deposits and par swaps |
| Credit spread | Additional discounting above the risk-free curve |

Prices in the project are quoted **per 100 notional**, the usual convention.

## 4. What the system does, step by step

1. A user submits a market snapshot (deposits and swaps) and a bond trade.
2. Validation checks schema, timestamps, values, and supported enums.
3. The snapshot is canonicalized and stored as a content-addressed JSON file; its id is a
   SHA-256 of the content.
4. SQLite WAL stores snapshot metadata, audit events, and idempotency records.
5. The curve service checks its LRU cache, otherwise bootstraps the curve once.
6. The pricing engine builds/caches the schedule, computes year fractions and exact cash
   flows, discounts them to settlement, subtracts accrued to get clean price, solves YTM,
   and computes risk.
7. The response carries engine version, schema version, settlement date, stale flag, and a
   request id. Price/batch/elasticity writes can be idempotent.
8. Metrics expose request counts, latencies, curve cache hits/misses, pricing counts,
   solver iterations, fallbacks, and errors.

## 5. System architecture

```mermaid
flowchart LR
    C[CLI / HTTP client] --> F[FastAPI /v1]
    F --> V[Pydantic validation]
    V --> S[Content-addressed snapshot]
    S --> Q[SQLite WAL metadata/audit/idempotency]
    S --> K[Curve service + LRU]
    K --> B[Bootstrap deposits + par swaps]
    K --> P[Pricing engine]
    P --> D[Schedule + cash flows]
    D --> E[DCF at settlement]
    E --> Y[YTM Newton + Brent]
    Y --> R[Duration / convexity / DV01]
    P --> M[Metrics]
    P --> A[Audit]
    F --> EL[Elasticity OLS / HC1]
```

Key folders:

- `src/app/domain`: calendars, day counts, business days, schedules, instruments, cash flows.
- `src/app/marketdata`: bootstrap, interpolation, discount curve.
- `src/app/pricing`: fast cash-flow preparation, DCF engine, yield solver, risk, analytics.
- `src/app/services`: snapshots, curves, pricing, idempotency, elasticity.
- `src/app/infra`: SQLite, file store, canonical JSON, resilience, metrics, clock.
- `src/app/api`: schemas, routes, dependencies, error handling, middleware.
- `tests`: unit, property, golden, adversarial, integration, determinism, load.

## 6. Market data and curve construction

A deposit gives a short rate. From a simple rate `r` and year fraction `t`:

```text
DF = 1 / (1 + r t)
```

A par swap pays a fixed rate and receives a floating leg. On a single curve the floating
leg value is:

```text
floating leg = 1 - DF(maturity)
```

The fixed leg is the sum of fixed coupons multiplied by their discount factors. For each
swap pillar, the system solves for the maturity DF that makes fixed value equal floating
value. Pillars are processed in maturity order, so the curve grows sequentially.

Between pillars, the project uses **log-linear interpolation on log discount factors**:
linear in `ln(DF)` against ACT/365F time. This keeps DFs positive and matches QuantLib's
`DiscountCurve`. Pricing rejects extrapolation beyond the last pillar rather than silently
inventing rates.

QuantLib parity tests use an explicit curve of pillar dates and DFs, and bootstrap is
additionally checked by par-swap repricing invariants (fixed PV equals floating PV).

## 7. Date and cash-flow conventions

Implemented day counts:

- ACT/360
- ACT/365F
- ACT/ACT ICMA (schedule-based reference/quasi-coupon periods)
- 30/360 US (including the February month-end rules)
- 30E/360

Calendars: US government-bond calendar and UK settlement calendar. Business-day rules:
Following, Modified Following, Preceding, None. Frequencies: annual, semi-annual, quarterly,
monthly. Schedules support backward/forward generation, EOM, and front/back stubs.

The subtle bug worth mentioning in the defense: for non-EOM schedules anchored on the 31st,
the naive implementation added a tenor to an already-clamped date, turning 31 January into
30 April and then 30 July. The fix computes every date from the original anchor by tenor
multiples and adjusts once. This was caught by the 640-case QuantLib schedule suite.

Cash-flow amounts use `Decimal` and exact integer day counts. Pricing uses float64 in a
fixed order; reported currency amounts are where half-even rounding belongs.

## 8. Pricing, yield and risk

For a settlement date, cash flows after settlement are discounted:

```text
dirty price = sum(CF_i × DF(payment_i) / DF(settlement) × exp(-spread × t_i))
accrued = opening notional × coupon rate × accrued year fraction
clean = dirty - accrued
```

The fast path works per 100 notional, so notional cancels; the exact cash-flow objects remain
available in the domain layer. Credit spread is continuous and applied from settlement to
payment.

YTM solves:

```text
clean(y) = sum(CF_i / (1 + y/f)^(f t_i)) - accrued
```

using Newton's method with an analytic derivative and a safe Brent fallback. Default
compounding frequency is the coupon frequency (annual for zero-coupon), with ACT/365F time.
Risk uses the same yield cash flows:

- Macaulay duration = PV-weighted average time.
- Modified duration = Macaulay / (1 + y/f).
- Convexity = PV-weighted curvature.
- DV01 = modified duration × dirty price × 1bp.

## 9. Elasticity

The elasticity endpoint fits:

```text
log(quantity) = a + b log(price) + controls·gamma + error
elasticity = -b
```

It reports HC1 robust standard errors and a t-based confidence interval. Guardrails reject
too few observations, non-positive prices/quantities, inconsistent controls, collinearity,
and insufficient price variation. A deterministic hash-based split gives a holdout MAPE when
the holdout is large enough; otherwise the field is `null` with a warning.

For constant-elasticity demand, revenue is monotone in price, so the revenue-maximizing
price is at the boundary of the observed/supplied price range; the response says this
explicitly (`revenue_at_boundary=true`). If a marginal cost is supplied and elasticity > 1,
the optional profit-maximizing price is `MC × e/(e-1)`; otherwise it is null with a warning.

## 10. API, snapshots and reliability

Main endpoints:

- `POST /v1/snapshots`, `GET /v1/snapshots/{id}`
- `POST /v1/price`, `POST /v1/price:batch`
- `GET /v1/curves/{id}`
- `POST /v1/elasticity`
- `/healthz`, `/readyz`, `/metrics`, `/docs`

Reliability choices:

- Content-addressed immutable snapshots; replay is exact.
- SQLite WAL for metadata/audit/idempotency; JSON files for snapshot payloads.
- Idempotency-Key returns the first response and rejects a different body with a stable
  conflict code.
- Stale snapshots require `allow_stale=true`; future timestamps are rejected.
- RFC 7807 `application/problem+json` errors with stable codes, request id, engine/schema
  versions.
- Optional API key (`YUBI_API_KEY`), not full auth.
- Bounded concurrency returns 429 with Retry-After; queue timeout is configurable.
- Retries with jitter around SQLite lock failures; a reusable circuit breaker is implemented
  and tested (live feeds are deliberately out of scope).
- `/readyz` checks SQLite and writable storage; graceful shutdown closes resources.
- Prometheus metrics at `/metrics`.
- LRU curve cache keyed by immutable snapshot id.

## 11. Testing and correctness evidence

- **1,581 automated tests**, 90.97% statement coverage.
- **1,450 QuantLib 1.44 reference cases**: 640 schedule, 50 day-count, 120 cash-flow, and
  640 pricing cases (clean/dirty/accrued/YTM/duration/convexity/DV01/spread).
- Price/yield parity tolerance: 1e-8 / 1e-10; schedule and day-count dates/values exact.
- Property tests: clean + accrued = dirty; monotonic price versus yield; duration bounds;
  positive convexity; finite outputs; deterministic repeats.
- Adversarial: leap day, EOM, holiday settlement, stubs, duplicate/out-of-order pillars,
  malformed JSON, huge schedules, corrupt snapshot, closed database, batch limits, concurrent
  idempotency.
- Determinism: canonical JSON snapshots and stable batch order.
- Load: 10k service batch under 5s in CI; benchmark harness covers 10k/100k and baselines.
- CI: ruff, mypy, full suite with coverage gate, Docker build, container health/readiness.

## 12. Benchmarks: what the numbers mean

Measured on 2 vCPUs (`taskset -c 0,1`), 10k bonds, 257,500 cash flows:

- API batch p50 1.36 s, p99 **1.44 s**; target was p99 < 2 s.
- Service batch p99 1.17 s; 9,175 bonds/s; 236k cash flows/s.
- 100k service batch 10.8 s; 9,240 bonds/s; 238k cash flows/s; 221 MB peak.
- YTM solver: 4.56 Newton iterations average, 0 Brent fallbacks.
- Curve cache: 83% hit rate (5 warm hits + 1 cold miss) in the 10k replay.
- Naive per-request HTTP loop: 2.31 ms p50 per bond; batch is **22.7x** faster per bond.
- Naive inner service loop with per-bond bootstrap: 0.877 ms/bond; batch is **8.05x** faster.
  The remaining cost is per-bond schedule/cash-flow/Solver work, not bootstrap; this is the
  honest inner-loop floor and the bottleneck to attack at 10x scale.

See `docs/BENCHMARKS.md` for the full environment, table, and bottleneck analysis.

## 13. Trade-offs and limitations

- `Decimal` gives exact contractual amounts but is slow in inner loops; it is used for
  cash-flow construction while DCF/YTM use float64 with fixed operation order.
- SQLite plus one writer gives simple, consistent idempotency/audit on one node; scaling
  writes needs Postgres or a queue.
- In-process LRU avoids Redis and network latency but is per-worker.
- The API returns per-100 prices; currency rounding is a presentation concern.
- Out of scope by design: callables, floaters, inflation-linked bonds, FX, tax, ex-dividend,
  live feeds, auth beyond optional API key. QuantLib is development-only.
- Elasticity is a constant-elasticity log-log model; it cannot identify an interior revenue
  optimum, and the response documents the boundary. Observational data is not causal.
- Local machine has no Docker daemon; Docker is built and smoke-tested in CI. The local
  benchmark is uncontainerized with a 2-vCPU affinity and no cgroup limit.

## 14. Demo script

```bash
# Local one-command demo: schedules, cash flows, curve, prices
make run

# Start the API
make api

# In another terminal (sample snapshot is old, so pass --allow-stale)
uv run python -m app.cli snapshot-create \
  --file data/sample/market_data.json --allow-stale

# Use the printed snapshot id
uv run python -m app.cli snapshot-get <SNAPSHOT_ID>
uv run python -m app.cli curve <SNAPSHOT_ID> --allow-stale
uv run python -m app.cli price <SNAPSHOT_ID> 2024-01-16 \
  --instrument-file /tmp/instrument.json --allow-stale
uv run python -m app.cli elasticity --file /tmp/observations.json
```

For `price`, extract one object from `data/sample/instruments.json` into
`/tmp/instrument.json`. For `elasticity`, pass a list or a request JSON with at least 30
observations.

What to show live:

1. `make run` output: schedule dates, cash-flow totals, three prices and yields.
2. `POST /v1/snapshots` twice: same content → same id, `created=false` second time.
3. Price twice with the same `Idempotency-Key`: `Idempotency-Replayed: true`.
4. Stale snapshot without `allow_stale` → 409 problem+json; with it → 200 + `stale=true`.
5. `GET /metrics` showing counters.
6. Batch API with 10k instruments (or read the benchmark table).

## 15. Slide-by-slide PPT outline (12 slides)

1. **Title** — YuBond: deterministic bond pricing and elasticity; Problem 1; name/college/roll.
2. **Why this problem is hard** — schedules, calendars, conventions, curves, yield, risk,
   elasticity; correctness and throughput.
3. **What the system does** — snapshot → curve → price/risk → elasticity; one diagram.
4. **Bond math in one slide** — clean/dirty/accrued, DCF formula, YTM, duration/convexity/DV01.
5. **Curves and conventions** — deposits/swaps, bootstrap, log-linear DF, day counts/calendars.
6. **Architecture** — FastAPI, services, SQLite WAL, JSON snapshots, LRU curve cache, metrics.
7. **API and reliability** — endpoints, idempotency, stale policy, RFC7807, limits, API key.
8. **Elasticity** — log-log OLS, HC1 CI, holdout, guardrails, boundary revenue max/profit max.
9. **Testing** — 1,581 tests, 1,450 QuantLib cases, 90.97% coverage, invariants/adversarial.
10. **Benchmarks** — 10k p99 1.44s on 2 vCPU; 22.7x vs HTTP loop; 100k throughput; bottlenecks.
11. **Trade-offs & AI audit** — Decimal vs float, SQLite vs Postgres, single writer, scope
    boundaries; real bugs found/fixed (schedule anchor, ICMA, CLI, solver tolerance).
12. **Demo & conclusion** — live command sequence; what is frozen; next scale steps.

## 16. Likely reviewer questions and answers

**Why is the clean price not exactly 100 at a 7% coupon?** Because the coupon schedule has
stubs and day-count/calendar adjustments, and the curve may not be flat at 7%; price is the
PV of actual contractual dates and amounts.

**What is the difference between clean and dirty?** Dirty is the PV at settlement; clean
subtracts accrued interest earned since the last coupon. Clean + accrued = dirty.

**How do you know it is correct?** Independent QuantLib 1.44 fixtures, 1,450 cases,
schedule/day-count exact comparisons, and price/yield parity at 1e-8/1e-10.

**Why not use QuantLib at runtime?** It is a heavy C++ dependency, slower to install and
harder to audit for our API; we use it only to generate pinned reference fixtures. Runtime
is our own deterministic Python engine.

**Why Newton plus Brent?** Newton with an analytic derivative is fast for normal bonds;
Brent is a safe fallback near tricky/negative yields or if Newton fails the bracket. A
prepared-time tolerance avoids needless fallbacks.

**How do you handle stale data?** Snapshots older than the configured age require
`allow_stale=true`; otherwise API returns 409. Responses carry `stale=true`, so stale data is
never silently priced.

**What is idempotency?** Repeated POST with the same key/body returns the stored response;
a different body under the same key returns 409. Concurrent duplicates are serialized.

**Why SQLite?** It gives transactional idempotency/audit and zero operational dependency for
a single-node demo. Repository protocols make Postgres a later swap.

**What happens at 10x?** 100k service pricing is ~10.8s on 2 vCPUs. The next bottlenecks are
API validation/serialization, per-bond Python/GIL work, and single-writer audit. Remediation:
vectorized batch math, worker processes, Postgres, compact response paths.

**Why is revenue max at a boundary?** With constant-elasticity demand, revenue is monotone in
price. The model cannot identify an interior optimum. We report the bounded grid maximum and
flag the boundary instead of fabricating a precise interior price.

**What was the real AI bug?** The non-EOM 31st schedule anchor lost its day after month-end
clamping; QuantLib fixtures caught it. A second real bug: ICMA reference-date EOM advances
and per-100 YTM normalization; a performance bug: a too-tight solver tolerance caused 34%
Brent fallbacks. All are documented with diagnosis, fix, and regression tests.

**What is out of scope?** Callables, floaters, inflation-linked, FX, tax, ex-dividend, live
feeds, and auth beyond an optional API key. Scope was frozen to make the core correct.

## 17. Glossary

- **Basis point (bp):** 0.01% (0.0001).
- **Bootstrap:** sequentially solve curve pillars.
- **DF:** discount factor.
- **EOM:** end-of-month schedule convention.
- **HC1:** heteroskedasticity-consistent covariance estimator.
- **ICMA:** International Capital Market Association ACT/ACT convention.
- **LRU:** least-recently-used cache.
- **MAPE:** mean absolute percentage error.
- **RFC 7807:** standard problem-detail error format.
- **Stub:** irregular coupon period at the start or end of a schedule.
- **WAL:** SQLite write-ahead logging mode.
