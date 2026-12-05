# Problem 1 — High-Precision Bond Pricing Engine

Candidate Name: B Sudharshan
Institution & Roll Identifier: Vellore Institute of Technology, Chennai | 23BCE1515
GitHub Repository Link: https://github.com/Sudharshan348/YuBond
Target Commit Hash: PENDING

## 1. Problem Definition

Build a deterministic bond pricing engine that ingests market data, constructs discount
curves, generates contractual cash-flow schedules under real fixed-income conventions, and
returns prices, accrued interest, yield, and risk measures. The engine must also estimate
price elasticity of demand without overstating statistical precision. Production concerns
include immutable auditable snapshots, idempotency, stale-data rejection, explicit error
codes, bounded concurrency, and reproducible builds.

## 2. Solution Approach with usecase

A user submits a market snapshot, then prices one bond or a batch against that snapshot.
The snapshot is canonicalized and content-addressed before use. The curve service
bootstraps deposits and par swaps into discount factors. The pricing service builds the
contractual schedule, computes exact cash flows, discounts them, solves for yield, and
derives duration, convexity, and DV01. A separate elasticity endpoint fits a log-log demand
model with robust standard errors and refuses to report precision when sample or variation
guardrails fail.

Decision trade-offs: exact `Decimal` cash flows and integer day counts are retained for
auditability while discounting uses fixed-order float64 for throughput; SQLite WAL keeps the
single-node deployment simple, with repository interfaces preserving a Postgres migration
path; a single writer preserves idempotency and audit consistency.

## 3. User Interface Design

The interface is a versioned FastAPI service plus a thin CLI. Implemented endpoints are
`POST /v1/snapshots`, `GET /v1/snapshots/{id}`, `POST /v1/price`, `POST /v1/price:batch`,
`GET /v1/curves/{snapshot_id}`, and `POST /v1/elasticity`, with OpenAPI documentation at
`/docs`. Errors use RFC 7807 `application/problem+json` with a stable code and request ID.
The CLI exposes the same workflow for scripted and demonstration use.

## 4. System Architecture & Technical Approach

The flow is CLI/API → schema validation → immutable snapshot → curve service → pricing
engine → elasticity → audit/metrics. Dates use integer day arithmetic; cash flows use
`Decimal`; pricing uses fixed-order float64 and half-even currency rounding. Curves use
sequential deposit/swap bootstrap and log-linear interpolation on log discount factors.
Yields use Newton iteration with an analytic derivative and Brent bracketing fallback.
Conventions are extensible registries with discriminated schemas and schema versions.
SQLite stores metadata, audit records, and idempotency keys; snapshots are JSON files.

## 5. Invariants, Concurrency & Edge Conditions

Core invariants: clean plus accrued equals dirty; accrued lies in its contractual period;
cash flows reconcile to principal plus coupons; prices decrease monotonically with yield;
duration lies between zero and maturity; convexity is positive; no NaN/Inf or negative-time
cash flows; identical inputs produce identical canonical hashes; writes are idempotent;
stale snapshots are never silently priced. Adversarial coverage targets February 29, month
ends, holiday settlements, stubs, zero/negative yields, malformed JSON, duplicate or
out-of-order curve pillars, huge schedules, concurrent duplicate keys, and corrupt
snapshots/databases.

## 6. Empirical Benchmarks & Performance Metrics

The benchmark harness will report CPU, cores, RAM, container limits, dataset size, commit
SHA, image digest, warm/cold cache, p50/p95/p99 latency, bonds per second, cash flows per
second, bootstrap time, peak memory, solver iterations, and cache hit rate. It will compare
a naive per-bond loop with an optimized batch path and document the measured speedup and
the 10× bottleneck analysis. Targets: 10k-bond batch p99 under two seconds on two vCPUs,
at least 10× over the naive baseline, golden parity within 1e-8, and a sub-three-minute
clean-clone `make run`. Results will be published only after measurement.

## 7. Trade-Off Analysis & Scalability Limits

`Decimal` protects contractual amounts but is too slow for inner-loop discounting, so it is
confined to exact cash-flow construction. SQLite avoids operational dependencies and gives
strong single-writer consistency, but its write lock limits multi-process scaling; the
repository boundary allows Postgres later. In-process LRU caching avoids Redis in the
critical path but is per-worker. At 10× load, expected bottlenecks are JSON parsing, Python
object/GIL overhead, per-request bootstrap, and SQLite writes. Planned remediation:
batch validation, precomputed schedules, vectorized discounting, curve reuse, and batched
transactions.

## 8. AI Assistance Audit Log

AI assistance: opencode with DeepSeek-V4.1-Flash, used for scaffolding, implementation,
tests, and review. QuantLib 1.44 was the independent oracle; pytest, Hypothesis, ruff, and
mypy provided deterministic verification.

A real AI-generated defect was caught by the 640-case schedule parity suite: non-EOM
schedules anchored on the 31st lost the anchor after a month-end clamp, so 31 January →
30 April → 30 July instead of 31 July. The cause was advancing from the previous clamped
date; the fix computes every date from the original anchor by tenor multiples, then adjusts
once. Explicit forward/backward regression tests and the full fixture suite pass. A second
real defect—treating an irregular ACT/ACT ICMA period as a full coupon—was fixed with
schedule-based quasi-coupon reference dates and is documented in `docs/AI_AUDIT.md`.
