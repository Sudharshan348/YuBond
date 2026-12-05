from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import stats

from app.errors import AppError, ErrorCode

MIN_OBSERVATIONS = 30
MIN_HOLDOUT_OBSERVATIONS = 5
MAX_CONDITION_NUMBER = 1e12
PRICE_LOG_VARIANCE_FLOOR = 1e-10


@dataclass(frozen=True, slots=True)
class Observation:
    price: float
    quantity: float
    controls: dict[str, float]
    observation_id: str | None = None


@dataclass(frozen=True, slots=True)
class ElasticityRequest:
    observations: tuple[Observation, ...]
    confidence_level: float = 0.95
    holdout_fraction: float = 0.2
    revenue_price_min: float | None = None
    revenue_price_max: float | None = None
    marginal_cost: float | None = None


@dataclass(frozen=True, slots=True)
class ElasticityResult:
    n: int
    n_parameters: int
    degrees_of_freedom: int
    control_names: tuple[str, ...]
    intercept: float
    price_coefficient: float
    control_coefficients: tuple[tuple[str, float], ...]
    elasticity: float
    elasticity_standard_error: float
    t_critical: float
    confidence_level: float
    confidence_interval_low: float
    confidence_interval_high: float
    r_squared: float
    adjusted_r_squared: float
    holdout_mape: float | None
    revenue_price: float
    revenue_expected: float | None
    revenue_at_boundary: bool
    revenue_price_bounds: tuple[float, float]
    profit_maximizing_price: float | None
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Fit:
    beta: np.ndarray[Any, np.dtype[np.float64]]
    standard_errors: np.ndarray[Any, np.dtype[np.float64]]
    residuals: np.ndarray[Any, np.dtype[np.float64]]
    r_squared: float
    adjusted_r_squared: float
    degrees_of_freedom: int


def _fail(*reasons: str) -> AppError:
    return AppError(
        ErrorCode.ELASTICITY_INSUFFICIENT_DATA,
        422,
        "Elasticity data is insufficient",
        "The regression guardrails were not met.",
        errors=[{"reason": reason} for reason in reasons],
    )


def _design(
    observations: tuple[Observation, ...],
    control_names: tuple[str, ...],
) -> tuple[np.ndarray[Any, np.dtype[np.float64]], np.ndarray[Any, np.dtype[np.float64]]]:
    x_values: list[list[float]] = []
    y_values: list[float] = []
    for observation in observations:
        row = [1.0, math.log(observation.price)]
        row.extend(observation.controls[name] for name in control_names)
        x_values.append(row)
        y_values.append(math.log(observation.quantity))
    return (
        np.asarray(x_values, dtype=np.float64),
        np.asarray(y_values, dtype=np.float64),
    )


def _fit(
    x_matrix: np.ndarray[Any, np.dtype[np.float64]],
    y_values: np.ndarray[Any, np.dtype[np.float64]],
) -> _Fit:
    n, k = x_matrix.shape
    degrees_of_freedom = n - k
    if degrees_of_freedom < 1:
        raise _fail("not enough observations after estimating parameters")
    xtx = x_matrix.T @ x_matrix
    condition = float(np.linalg.cond(xtx))
    if not math.isfinite(condition) or condition > MAX_CONDITION_NUMBER:
        raise _fail("design matrix is ill-conditioned or collinear")
    xtx_inverse = np.linalg.inv(xtx)
    beta = xtx_inverse @ x_matrix.T @ y_values
    residuals = y_values - x_matrix @ beta
    centered = y_values - y_values.mean()
    total_sum_squares = float(centered @ centered)
    if total_sum_squares <= 0:
        raise _fail("dependent variable has no variation")
    residual_sum_squares = float(residuals @ residuals)
    r_squared = 1.0 - residual_sum_squares / total_sum_squares
    adjusted = 1.0 - (1.0 - r_squared) * (n - 1) / degrees_of_freedom
    squared_residuals = residuals * residuals
    meat = x_matrix.T @ (
        x_matrix * (squared_residuals * (float(n) / float(degrees_of_freedom)))[:, None]
    )
    covariance = xtx_inverse @ meat @ xtx_inverse
    variances = np.diag(covariance)
    if np.any(variances < -1e-15):
        raise _fail("robust covariance is invalid")
    standard_errors = np.sqrt(np.maximum(variances, 0.0))
    return _Fit(
        beta=beta,
        standard_errors=standard_errors,
        residuals=residuals,
        r_squared=float(r_squared),
        adjusted_r_squared=float(adjusted),
        degrees_of_freedom=degrees_of_freedom,
    )


def _holdout_key(observation: Observation) -> str:
    payload = {
        "id": observation.observation_id,
        "price": observation.price,
        "quantity": observation.quantity,
        "controls": observation.controls,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _holdout_mape(
    observations: tuple[Observation, ...],
    control_names: tuple[str, ...],
    holdout_fraction: float,
) -> tuple[float | None, str | None]:
    if holdout_fraction <= 0:
        return None, "holdout_fraction is zero; no holdout MAPE was computed"
    holdout_count = int(round(len(observations) * holdout_fraction))
    if holdout_count < MIN_HOLDOUT_OBSERVATIONS:
        return None, "holdout sample is too small for a MAPE estimate"
    ordered = sorted(observations, key=_holdout_key)
    holdout = tuple(ordered[:holdout_count])
    training = tuple(ordered[holdout_count:])
    if len(training) < len(control_names) + 4:
        return None, "training sample is too small for a holdout fit"
    try:
        train_x, train_y = _design(training, control_names)
        fit = _fit(train_x, train_y)
        holdout_x, _ = _design(holdout, control_names)
        log_predictions = holdout_x @ fit.beta
        if not np.all(np.isfinite(log_predictions)):
            return None, "holdout predictions were not finite"
        predictions = np.exp(log_predictions)
        actual = np.asarray([value.quantity for value in holdout], dtype=np.float64)
        denominator = np.maximum(np.abs(actual), 1e-12)
        mape = float(np.mean(np.abs(actual - predictions) / denominator))
        if not math.isfinite(mape):
            return None, "holdout MAPE was not finite"
        return mape, None
    except AppError:
        return None, "holdout model was not estimable"


def estimate(request: ElasticityRequest) -> ElasticityResult:
    observations = request.observations
    reasons: list[str] = []
    if len(observations) < MIN_OBSERVATIONS:
        reasons.append(
            f"at least {MIN_OBSERVATIONS} observations are required; got {len(observations)}"
        )
    if not 0.5 < request.confidence_level < 1.0:
        reasons.append("confidence_level must lie between 0.5 and 1")
    if not 0.0 <= request.holdout_fraction <= 0.5:
        reasons.append("holdout_fraction must lie between 0 and 0.5")
    if request.marginal_cost is not None and request.marginal_cost <= 0:
        reasons.append("marginal_cost must be positive")

    control_sets = {tuple(sorted(observation.controls)) for observation in observations}
    if len(control_sets) > 1:
        reasons.append("all observations must have the same control keys")
    control_names = next(iter(control_sets), ())

    prices: list[float] = []
    quantities: list[float] = []
    for observation in observations:
        if not math.isfinite(observation.price) or observation.price <= 0:
            reasons.append("prices must be positive and finite")
        if not math.isfinite(observation.quantity) or observation.quantity <= 0:
            reasons.append("quantities must be positive and finite")
        if any(not math.isfinite(value) for value in observation.controls.values()):
            reasons.append("controls must be finite")
        prices.append(observation.price)
        quantities.append(observation.quantity)

    if reasons:
        raise _fail(*sorted(set(reasons)))

    log_prices = np.log(np.asarray(prices, dtype=np.float64))
    if len(set(prices)) < 2 or float(np.var(log_prices)) <= PRICE_LOG_VARIANCE_FLOOR:
        raise _fail("price variation is too small for an elasticity estimate")

    x_matrix, y_values = _design(observations, control_names)
    fit = _fit(x_matrix, y_values)

    t_critical = float(stats.t.ppf((1.0 + request.confidence_level) / 2.0, fit.degrees_of_freedom))
    price_beta = float(fit.beta[1])
    price_se = float(fit.standard_errors[1])
    elasticity = -price_beta
    ci_low = elasticity - t_critical * price_se
    ci_high = elasticity + t_critical * price_se

    warnings: list[str] = []
    holdout_mape, holdout_warning = _holdout_mape(
        observations, control_names, request.holdout_fraction
    )
    if holdout_warning:
        warnings.append(holdout_warning)

    observed_min = min(prices)
    observed_max = max(prices)
    lower_bound = request.revenue_price_min or observed_min
    upper_bound = request.revenue_price_max or observed_max
    if lower_bound <= 0 or upper_bound <= 0 or lower_bound >= upper_bound:
        raise _fail("revenue price bounds must be positive and increasing")
    if lower_bound < observed_min or upper_bound > observed_max:
        warnings.append("revenue bounds extend beyond the observed price range")

    control_means = x_matrix[:, 2:].mean(axis=0) if control_names else np.zeros(0, dtype=np.float64)
    grid = np.geomspace(lower_bound, upper_bound, 201)
    log_quantities = (
        float(fit.beta[0]) + price_beta * np.log(grid) + float(control_means @ fit.beta[2:])
    )
    log_revenue = np.log(grid) + log_quantities
    if not np.all(np.isfinite(log_revenue)):
        raise _fail("revenue predictions were not finite")
    best_index = int(np.argmax(log_revenue))
    revenue_price = float(grid[best_index])
    revenue_at_boundary = best_index in (0, len(grid) - 1)
    max_log_revenue = float(log_revenue[best_index])
    revenue_expected = math.exp(max_log_revenue) if max_log_revenue < 700.0 else None
    if revenue_at_boundary:
        warnings.append("constant-elasticity demand places the revenue optimum at a price bound")

    profit_maximizing_price: float | None = None
    if request.marginal_cost is not None:
        if elasticity > 1.0:
            profit_maximizing_price = request.marginal_cost * elasticity / (elasticity - 1.0)
            if not (lower_bound <= profit_maximizing_price <= upper_bound):
                warnings.append("profit-maximizing price lies outside the revenue price bounds")
        else:
            warnings.append("profit-maximizing price is undefined when elasticity is at most one")

    return ElasticityResult(
        n=len(observations),
        n_parameters=fit.beta.shape[0],
        degrees_of_freedom=fit.degrees_of_freedom,
        control_names=control_names,
        intercept=float(fit.beta[0]),
        price_coefficient=price_beta,
        control_coefficients=tuple(
            (name, float(value)) for name, value in zip(control_names, fit.beta[2:], strict=True)
        ),
        elasticity=elasticity,
        elasticity_standard_error=price_se,
        t_critical=t_critical,
        confidence_level=request.confidence_level,
        confidence_interval_low=ci_low,
        confidence_interval_high=ci_high,
        r_squared=fit.r_squared,
        adjusted_r_squared=fit.adjusted_r_squared,
        holdout_mape=holdout_mape,
        revenue_price=revenue_price,
        revenue_expected=revenue_expected,
        revenue_at_boundary=revenue_at_boundary,
        revenue_price_bounds=(lower_bound, upper_bound),
        profit_maximizing_price=profit_maximizing_price,
        warnings=tuple(warnings),
    )
