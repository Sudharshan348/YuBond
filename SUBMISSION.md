# Problem 1 — High-Precision Bond Pricing Engine

Candidate Name: B Sudharshan
Institution & Roll Identifier: Vellore Institute of Technology, Chennai | 23BCE1515
GitHub Repository Link: https://github.com/Sudharshan348/YuBond
Target Commit Hash: 81f021806708fc7dc28176f9c79d91df24b39423

## 1. Problem Definition

Build a deterministic, high-throughput bond engine handling real term-sheet conventions:
schedules, exact cash flows, discount curves, settlement, credit spreads, yield/risk, and
price elasticity. Production requirements include immutable auditable inputs, idempotency,
stale-data rejection, stable errors, bounded concurrency, and reproducible builds.

## 2. Solution Approach with usecase

A user submits a deposit/swap snapshot, then prices a bond or batch. The snapshot is
validated, canonicalized, content-addressed, and stored with audit metadata. The curve
service bootstraps and caches discount factors; the engine builds schedules, generates
per-100 cash flows, discounts to settlement, derives clean/dirty/accrued, solves YTM, and
computes duration, convexity, and DV01. Elasticity is a separate endpoint. Trade-offs:
exact `Decimal` cash flows, float64 DCF; SQLite consistency now, repository interfaces for
Postgres later; one writer for audit/idempotency correctness.

## 3. User Interface Design

Versioned FastAPI plus CLI: `POST/GET /v1/snapshots`, `POST /v1/price`, `POST /v1/price:batch`,
`GET /v1/curves/{id}`, `POST /v1/elasticity`, and OpenAPI `/docs`. Errors are RFC 7807
problem+json with stable codes, request IDs, and engine/schema versions. `Idempotency-Key`
makes writes replay-safe; stale snapshots require `allow_stale=true`. `/healthz`, `/readyz`,
`/metrics`, and an optional API key complete the surface.

## 4. System Architecture & Technical Approach

Flow: CLI/API → validation → immutable snapshot → LRU curve service → schedule/cash flows →
DCF → YTM/risk → elasticity → audit/metrics. Dates use integer arithmetic; cash flows use
`Decimal`; DCF uses fixed-order float64. Curves bootstrap deposits and par swaps sequentially
with log-linear log-DF interpolation. Dirty price = `Σ CF_i × DF_i/DF_settle ×
exp(−spread × t_i)`; clean = dirty − accrued. YTM uses Newton with analytic derivative and
Brent fallback; risk gives Macaulay/modified duration, convexity, and DV01. Elasticity uses
log-log OLS, HC1 standard errors, t intervals, holdout MAPE, guardrails, bounded revenue
optimization, and optional marginal-cost profit optimization.

## 5. Invariants, Concurrency & Edge Conditions

Invariants: clean + accrued = dirty; accrued in its contractual period; cash flows reconcile
to principal + coupons; prices decrease monotonically with yield; duration in (0, maturity];
convexity positive; no NaN/Inf or negative-time cash flows; identical inputs produce
identical canonical hashes; writes are idempotent; stale data is never silently priced.
Coverage includes 29 February, EOM, holiday settlements, stubs, zero/negative yields,
duplicate/out-of-order/missing pillars, malformed JSON, huge schedules, concurrent duplicate
keys, corrupt snapshots, closed databases, and batch limits. Bounded concurrency returns
429; SQLite WAL and a single writer protect idempotency/audit consistency.

## 6. Empirical Benchmarks & Performance Metrics

Environment: AMD Ryzen 5 7530U, WSL2, 2 logical vCPUs, 7.8 GB RAM, Python 3.12.14, commit
`c74b28f`; local Docker unavailable, CI builds/smoke-tests the digest-pinned image. 10k
instruments / 257,500 cash flows: API batch p50 1.36 s, p95 1.44 s, **p99 1.44 s**; service
p99 1.17 s; 9,175 bonds/s; 236k cash flows/s; 223 MB peak. 100k: 10.8 s service batch;
9,240 bonds/s; 238k cash flows/s. YTM 4.56 Newton iterations average, zero fallbacks; curve
cache hit rate 83% (10k replay). Naive per-request HTTP 2.31 ms/bond → **22.7x** batch
speedup; bootstrap-per-bond service loop 0.877 ms/bond → 8.05x. Tests: 1,581 pass, 1,450
QuantLib 1.44 cases, 90.97% coverage, `make run` ~28 s. 10k p99 <2 s, parity ≤1e-8, and
deterministic hashes are met; the 10x baseline is met end-to-end, while the inner-loop
service baseline is reported honestly at 8.05x.

## 7. Trade-Off Analysis & Scalability Limits

`Decimal` protects contractual amounts but is too slow for inner loops; it is confined to
cash-flow construction, with a per-100 float fast path for batch pricing. SQLite gives
transactional idempotency/audit with no operational dependency, but its write lock limits
multi-process scaling; repository boundaries allow Postgres later. In-process LRU avoids
Redis but is per-worker. At 10x, measured bottlenecks are API validation/response
serialization (~269 ms), per-bond Python/GIL cash-flow/solver work, and single-writer audit.
Remediation: vectorized NumPy batch math, worker processes, compact responses, Postgres.
Scope is frozen; callables, floaters, inflation-linked, FX, tax, ex-dividend, and live feeds
are excluded.

## 8. AI Assistance Audit Log

Tools: opencode with DeepSeek-V4.1-Flash for scaffolding, implementation, tests, and review;
QuantLib 1.44 as an independent fixture oracle; pytest, Hypothesis, ruff, mypy. A real defect
caught by the 640-case schedule suite: non-EOM schedules anchored on the 31st lost the anchor
after month-end clamping, producing 30 July instead of 31 July. The AI-generated code advanced
from the previous clamped date; the fix generates every date from the original anchor by tenor
multiples, then adjusts once. Forward/backward regression tests pass. Other real fixes—ICMA
EOM reference advances, per-100 YTM normalization for non-100 notionals, a solver tolerance
causing 34% Brent fallbacks, and Typer/Click/CLI registration—are documented in
`docs/AI_AUDIT.md`.
