# Price elasticity

The endpoint estimates

```text
log(quantity_i) = a + b log(price_i) + controls_i · gamma + error_i
elasticity = -b
```

using ordinary least squares and heteroskedasticity-robust HC1 standard errors. For `n`
observations and `k` regressors (including the intercept):

```text
HC1 covariance = (X'X)^-1 X' diag(e_i^2 · n/(n-k)) X (X'X)^-1
```

The confidence interval uses the Student-t critical value at `n-k` degrees of freedom.
The response reports the coefficient, robust standard error, t critical value, confidence
level, interval, R², adjusted R², and degrees of freedom.

## Guardrails

The request is rejected with `ELASTICITY_INSUFFICIENT_DATA` when:

- fewer than 30 observations are provided;
- price or quantity is not positive and finite;
- control keys differ across observations;
- prices have no meaningful variation;
- the design matrix is rank-deficient or ill-conditioned;
- the dependent variable has no variation;
- confidence level is outside `(0.5, 1)` or holdout fraction outside `[0, 0.5]`.

If the holdout sample is too small or the training fit is not estimable, `holdout_mape` is
`null` and a warning is returned rather than an invented number.

## Holdout error

The split is deterministic: observations are ordered by the SHA-256 of their canonical
`id/price/quantity/controls` content, then the first fraction is held out. The model is fit
on the remainder and MAPE is reported on held-out observations.

## Revenue and profit prices

With constant-elasticity demand, revenue is monotone in price:

```text
revenue = price × quantity = A × price^(1-elasticity)
```

The service therefore evaluates a 201-point geometric price grid over the observed price
range (or supplied bounds), reports the grid maximum, and sets `revenue_at_boundary=true`
when the optimum is at a bound. This avoids pretending that a constant-elasticity model
identifies an interior revenue optimum.

If `marginal_cost` is supplied and estimated elasticity is greater than one, the optional
profit-maximizing price is:

```text
price* = marginal_cost × elasticity / (elasticity - 1)
```

For elasticity at or below one, no finite profit maximum exists under this model and the
field is `null` with a warning.

## Why HC1 and guardrails

Financial price/quantity data is routinely heteroskedastic. HC1 makes the interval more
honest without assuming homoskedastic errors. The guardrails and explicit nulls are
deliberate: a statistically unidentifiable elasticity should produce a structured error or
an explicit warning, not a precise-looking number.
