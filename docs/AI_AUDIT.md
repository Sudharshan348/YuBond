# AI assistance audit log

## Tools used

- opencode CLI with the DeepSeek-V4.1-Flash coding model for scaffolding, implementation,
  test generation, and review.
- QuantLib 1.44 as an independent reference oracle. QuantLib is development-only.
- Python `pytest`, Hypothesis, ruff, and mypy as deterministic verification.

No generated code is accepted solely because an AI produced it. Every convention is
checked against an independently generated reference fixture, an invariant, or a
hand-calculated case.

## 2026-12-04: schedule anchor lost after month-end clamping

**Symptom.** The first 640-case QuantLib schedule parity run reported 34 mismatches. For
example, a forward quarterly schedule anchored on 2024-01-31 generated
`2024-01-31, 2024-04-30, 2024-07-30, 2024-10-30, ...`; QuantLib generated
`2024-01-31, 2024-04-30, 2024-07-31, 2024-10-31, ...`.

**Root cause.** The AI-generated implementation advanced the schedule by repeatedly adding
a tenor to the previous, already-clamped date. April has 30 days, so the anchor day became
30 and the July date became 30 July. The original contractual anchor was lost. A related
backward case produced `2024-03-30` instead of `2024-03-31`.

**Diagnosis.** The failure appeared only for non-EOM schedules whose anchor day was 31.
EOM-enabled cases passed, which made the defect easy to miss. The QuantLib fixtures
covered enough combinations to expose it.

**Fix.** Every candidate date is now computed from the original anchor (effective date for
forward, maturity for backward) as `anchor ± k × tenor`, then clamped to the target month.
Dates are adjusted once after generation, not used as arithmetic cursors.

**Regression coverage.** The 640-case schedule parity suite plus explicit tests
`test_non_eom_month_end_anchor_forward` and `test_non_eom_month_end_anchor_backward`.

## 2026-12-04: ACT/ACT ICMA long-stub reference period

**Symptom.** The QuantLib day-count parity run reported
`ACT_ACT ICMA-long_stub: ours=1.0, QuantLib=0.666666...`; the cash-flow parity run
reported 12 ICMA stub mismatches. The first coupon of a 3-month/annual stub was priced at
a full coupon instead of the contractual fraction.

**Root cause.** The AI implementation treated the actual coupon period as its own ICMA
reference period, so a short or long irregular period was treated as one full coupon. It
also ignored QuantLib's notional quasi-coupon dates for irregular first/last periods.

**Diagnosis.** QuantLib's schedule-based ISMA implementation constructs notional coupon
dates by advancing the first/last coupon with the calendar and business-day convention,
then divides each overlap by the inferred reference-period day count and coupons per year.

**Fix.** Added schedule-based ICMA reference dates and an implementation of the direct
old-ISMA reference-period formula. Fixed-rate and amortizing cash flows now use the
schedule-aware ICMA fraction.

**Regression coverage.** All 50 day-count and 120 fixed-rate cash-flow fixtures pass,
including `ACT_ACT ICMA-long_stub` and the ICMA stub cash-flow cases.

## Note

These were real defects, not illustrative examples. The AI-assisted implementation was
corrected only after the independent reference values and invariants failed. The final
`SUBMISSION.md` uses the schedule-anchor defect as its mandatory AI audit example.


## 2026-12-05: ICMA end-of-month reference-date advance

**Symptom.** Six annual, end-of-month, ACT/ACT ICMA pricing cases failed parity by about
0.03 per 100. The affected schedule was 2024-01-31, 2024-12-31, 2025-12-31.

**Root cause.** The reference-date construction used the generic month-add plus Following
adjustment. QuantLib's `Calendar.advance` with EOM enabled has different semantics: when
the source date is the last business day of its month, it returns the last business day of
the target month without a second following adjustment. For 2024-12-31 minus one year,
the correct reference date is 2023-12-29, not 2024-01-02.

**Fix.** Added business-month-end helpers to the calendar and implemented QuantLib-compatible
`advance_months` semantics. The ICMA reference dates now match QuantLib, and all 640
pricing cases pass.

## 2026-12-05: YTM and risk used full-currency cash flows

**Symptom.** The end-to-end sample demo produced absurd yields (726%, 10,744%, 11,890%)
while clean prices looked plausible. The fixture suite missed it because every reference
fixture used a notional of 100.

**Root cause.** YTM and risk functions received cash amounts in the instrument's currency
(e.g. 1,000,000) while the price target was per 100 notional. The solver therefore targeted
the wrong dirty value.

**Fix.** Normalize yield cash flows to per-100 values before solving and computing risk.
Added `test_price_is_per_100_for_any_notional` and updated the CLI demo to exercise a
non-100 notional. All three sample bonds now produce yields near 4.4-4.9%.

## 2026-12-05: yield solver bracket overflow

**Symptom.** A Hypothesis pricing test found an `OverflowError` for a monthly bond when the
Brent fallback evaluated a yield extremely close to `-frequency`.

**Fix.** The lower bracket now respects a safe log-price range and a minimum representable
discount base; the extreme-clean-price adversarial test verifies finite output.

## 2026-12-05: problem responses omitted engine/schema metadata

**Symptom.** During API hardening review, RFC 7807 error bodies did not carry
`engine_version` and `schema_version`, while successful `/v1` responses did. That violated
the requirement that every response expose engine/schema provenance.

**Fix.** Error payloads now include the container's engine and schema versions. The API
regression test asserts both fields on validation errors.

## 2026-12-05: CLI command registration order

**Symptom.** `python -m app.cli --help` listed only `version` and `demo`, even though the
module imported successfully in tests.

**Root cause.** New command definitions were appended after the existing
`if __name__ == "__main__": main()` block. Under `python -m`, `main()` executed before those
definitions were reached, so the Typer app had not registered them yet. Import-based tests
would not expose the ordering problem.

**Fix.** Moved the `main()` call to the end of the module. Added a CLI help regression test
that asserts all `snapshot-*`, `price`, `batch-price`, `curve`, and `elasticity` commands
are registered.

## 2026-12-05: Typer/Click incompatibility

**Symptom.** CLI help crashed with
`TypeError: Parameter.make_metavar() missing 1 required positional argument: 'ctx'`.

**Root cause.** The locked Click version was 8.5.1, which is incompatible with Typer 0.15.1's
help renderer.

**Fix.** Pinned `click==8.1.8` alongside Typer and regenerated `uv.lock`. A real HTTP/CLI
smoke test now exercises snapshot creation, pricing, curve retrieval, and elasticity.

## 2026-12-05: YTM tolerance caused 34% Brent fallbacks

**Symptom.** Profiling the 10k batch initially showed about 9 ms per bond. Of 1,000 sample
bonds, 342 exhausted 80 Newton iterations and fell back to Brent, although the Newton paths
visually converged within a few iterations.

**Root cause.** The dirty-price convergence test used an absolute tolerance of `1e-13`.
With 48-96 cash flows and float64 summation, rounding noise can exceed that threshold, so
Newton oscillated instead of returning. The fallback was correct but expensive. The solver
also recomputed day-count times on every iteration.

**Fix.** Cash-flow times and per-100 amounts are prepared once, discount and analytic
derivative are computed in a single pass, and the tolerance is `1e-12` (still far below the
1e-8 price parity requirement). Fallbacks dropped to zero on the benchmark; the 10k service
batch fell to about 1.1 s on two vCPUs. Golden parity remains green.
