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
