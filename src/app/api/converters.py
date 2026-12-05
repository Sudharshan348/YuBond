from __future__ import annotations

from typing import Any

from app.api.schemas import (
    AmortizingSchema,
    BatchItemResponse,
    ElasticityObservationSchema,
    ElasticityResponse,
    ErrorInfo,
    FixedRateBulletSchema,
    InstrumentSchema,
    PriceResponse,
    PriceResultSchema,
    SnapshotRequest,
    SnapshotResponse,
    ZeroCouponSchema,
)
from app.domain.instruments import (
    AmortizingBond,
    Bond,
    FixedRateBulletBond,
    ZeroCouponBond,
)
from app.errors import AppError, ErrorCode
from app.marketdata.bootstrap import Deposit, Swap
from app.pricing.engine import PriceResult
from app.services.elasticity import ElasticityResult, Observation
from app.services.pricing import BatchPricingResult, PriceItemResult
from app.services.snapshots import SnapshotContent, StoredSnapshot


def snapshot_content(request: SnapshotRequest) -> SnapshotContent:
    return SnapshotContent(
        schema_version=request.schema_version,
        as_of=request.as_of,
        calendar=request.calendar,
        interpolation=request.interpolation,
        deposits=tuple(
            Deposit(tenor=item.tenor, rate=item.rate, day_count=item.day_count)
            for item in request.deposits
        ),
        swaps=tuple(
            Swap(
                tenor=item.tenor,
                rate=item.rate,
                frequency=item.frequency,
                day_count=item.day_count,
            )
            for item in request.swaps
        ),
    )


def instrument(schema: InstrumentSchema) -> Bond:
    try:
        if isinstance(schema, FixedRateBulletSchema):
            return FixedRateBulletBond(
                name=schema.name,
                effective_date=schema.effective_date,
                maturity_date=schema.maturity_date,
                notional=schema.notional,
                coupon_rate=schema.coupon_rate,
                frequency=schema.frequency,
                day_count=schema.day_count,
                calendar=schema.calendar,
                business_day_convention=schema.business_day_convention,
                termination_business_day_convention=schema.termination_business_day_convention,
                end_of_month=schema.end_of_month,
                schedule_direction=schema.schedule_direction,
                settlement_days=schema.settlement_days,
            )
        if isinstance(schema, ZeroCouponSchema):
            return ZeroCouponBond(
                name=schema.name,
                effective_date=schema.effective_date,
                maturity_date=schema.maturity_date,
                notional=schema.notional,
                day_count=schema.day_count,
                calendar=schema.calendar,
                business_day_convention=schema.business_day_convention,
                termination_business_day_convention=schema.termination_business_day_convention,
                settlement_days=schema.settlement_days,
                frequency=schema.frequency,
            )
        if isinstance(schema, AmortizingSchema):
            return AmortizingBond(
                name=schema.name,
                effective_date=schema.effective_date,
                maturity_date=schema.maturity_date,
                notional=schema.notional,
                coupon_rate=schema.coupon_rate,
                principal_payments=tuple(schema.principal_payments),
                frequency=schema.frequency,
                day_count=schema.day_count,
                calendar=schema.calendar,
                business_day_convention=schema.business_day_convention,
                termination_business_day_convention=schema.termination_business_day_convention,
                end_of_month=schema.end_of_month,
                schedule_direction=schema.schedule_direction,
                settlement_days=schema.settlement_days,
            )
    except ValueError as exc:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            422,
            "Invalid instrument",
            str(exc),
        ) from exc
    raise AppError(
        ErrorCode.INVALID_REQUEST,
        422,
        "Invalid instrument",
        "Unsupported instrument type.",
    )


def snapshot_response(
    snapshot: StoredSnapshot,
    *,
    created: bool,
) -> SnapshotResponse:
    return SnapshotResponse(
        snapshot_id=snapshot.snapshot_id,
        as_of=snapshot.as_of,
        created_at=snapshot.created_at,
        schema_version=snapshot.schema_version,
        engine_version=snapshot.engine_version,
        stale=snapshot.stale,
        stale_accepted=snapshot.stale_accepted,
        created=created,
        market_data=snapshot.payload,
    )


def price_result_payload(result: PriceResult) -> PriceResultSchema:
    return PriceResultSchema.model_validate(price_result_dict(result))


def price_result_dict(result: PriceResult) -> dict[str, Any]:
    return {
        "clean_price": result.clean_price,
        "dirty_price": result.dirty_price,
        "accrued_interest": result.accrued_interest,
        "ytm": result.ytm,
        "macaulay_duration": result.macaulay_duration,
        "modified_duration": result.modified_duration,
        "convexity": result.convexity,
        "dv01": result.dv01,
        "settlement_date": result.settlement_date.isoformat(),
        "spread": result.spread,
    }


def price_response(
    snapshot: StoredSnapshot,
    result: PriceResult,
    *,
    request_id: str,
    engine_version: str,
    schema_version: str,
) -> PriceResponse:
    return PriceResponse(
        snapshot_id=snapshot.snapshot_id,
        request_id=request_id,
        engine_version=engine_version,
        schema_version=schema_version,
        stale=snapshot.stale,
        result=price_result_payload(result),
    )


def batch_item(item: PriceItemResult) -> BatchItemResponse:
    if item.error is not None:
        return BatchItemResponse(
            name=item.name,
            status="error",
            error=ErrorInfo(
                code=item.error.code.value,
                detail=item.error.detail,
                errors=item.error.errors,
            ),
        )
    assert item.result is not None
    return BatchItemResponse(
        name=item.name,
        status="ok",
        result=price_result_payload(item.result),
    )


def batch_results(result: BatchPricingResult) -> list[BatchItemResponse]:
    return [batch_item(item) for item in result.results]


def batch_results_dict(result: BatchPricingResult) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in result.results:
        if item.error is not None:
            items.append(
                {
                    "name": item.name,
                    "status": "error",
                    "error": {
                        "code": item.error.code.value,
                        "detail": item.error.detail,
                        "errors": item.error.errors,
                    },
                }
            )
        else:
            assert item.result is not None
            items.append(
                {
                    "name": item.name,
                    "status": "ok",
                    "result": price_result_dict(item.result),
                }
            )
    return items


def observation(schema: ElasticityObservationSchema) -> Observation:
    return Observation(
        price=schema.price,
        quantity=schema.quantity,
        controls=dict(schema.controls),
        observation_id=schema.id,
    )


def elasticity_response(
    result: ElasticityResult,
    *,
    request_id: str,
    engine_version: str,
    schema_version: str,
) -> ElasticityResponse:
    return ElasticityResponse(
        request_id=request_id,
        engine_version=engine_version,
        schema_version=schema_version,
        n=result.n,
        n_parameters=result.n_parameters,
        degrees_of_freedom=result.degrees_of_freedom,
        control_names=list(result.control_names),
        intercept=result.intercept,
        price_coefficient=result.price_coefficient,
        control_coefficients=dict(result.control_coefficients),
        elasticity=result.elasticity,
        elasticity_standard_error=result.elasticity_standard_error,
        t_critical=result.t_critical,
        confidence_level=result.confidence_level,
        confidence_interval_low=result.confidence_interval_low,
        confidence_interval_high=result.confidence_interval_high,
        r_squared=result.r_squared,
        adjusted_r_squared=result.adjusted_r_squared,
        holdout_mape=result.holdout_mape,
        revenue_price=result.revenue_price,
        revenue_expected=result.revenue_expected,
        revenue_at_boundary=result.revenue_at_boundary,
        revenue_price_bounds=list(result.revenue_price_bounds),
        profit_maximizing_price=result.profit_maximizing_price,
        warnings=list(result.warnings),
    )
