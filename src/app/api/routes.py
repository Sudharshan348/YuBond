from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.api.context import current_request_id
from app.api.converters import (
    batch_results_dict,
    elasticity_response,
    instrument,
    observation,
    price_response,
    snapshot_content,
    snapshot_response,
)
from app.api.dependencies import get_container, idempotency_key, require_api_key
from app.api.responses import canonical_response, stored_response
from app.api.schemas import (
    BatchPriceRequest,
    BatchPriceResponse,
    CurveResponse,
    ElasticityRequest,
    ElasticityResponse,
    PriceRequest,
    PriceResponse,
    SnapshotRequest,
    SnapshotResponse,
)
from app.container import Container
from app.domain.enums import Compounding
from app.errors import AppError, ErrorCode
from app.infra.canonical import canonical_json, sha256_hex
from app.services.elasticity import ElasticityRequest as InternalElasticityRequest
from app.services.elasticity import estimate

router = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key)])
ContainerDependency = Annotated[Container, Depends(get_container)]
IdempotencyKey = Annotated[str | None, Depends(idempotency_key)]


def _request_id() -> str:
    return current_request_id() or "unknown"


def _request_hash(payload: object) -> str:
    return sha256_hex(canonical_json(payload))


@router.post("/snapshots", response_model=SnapshotResponse, status_code=201)
def create_snapshot(
    payload: SnapshotRequest,
    container: ContainerDependency,
) -> Response:
    content = snapshot_content(payload)
    snapshot, created = container.snapshots.create(
        content,
        allow_stale=payload.allow_stale,
        request_id=current_request_id(),
    )
    response = snapshot_response(snapshot, created=created)
    return canonical_response(
        response.model_dump(mode="json"),
        status_code=201 if created else 200,
    )


@router.get("/snapshots/{snapshot_id}", response_model=SnapshotResponse)
def get_snapshot(snapshot_id: str, container: ContainerDependency) -> Response:
    snapshot = container.snapshots.get(snapshot_id)
    response = snapshot_response(snapshot, created=False)
    return canonical_response(response.model_dump(mode="json"))


@router.post("/price", response_model=PriceResponse)
def price(
    payload: PriceRequest,
    container: ContainerDependency,
    key: IdempotencyKey,
) -> Response:
    request_hash = _request_hash(payload.model_dump(mode="json"))

    def operation() -> tuple[int, dict[str, object]]:
        snapshot = container.snapshots.get_for_pricing(
            payload.snapshot_id,
            allow_stale=payload.allow_stale,
        )
        bond = instrument(payload.instrument)
        result = container.pricing.price(
            snapshot,
            bond,
            payload.trade_date,
            spread=payload.spread,
            allow_stale=payload.allow_stale,
        )
        response = price_response(
            snapshot,
            result,
            request_id=_request_id(),
            engine_version=container.settings.engine_version,
            schema_version=container.settings.schema_version,
        )
        container.audit.log(
            "price.completed",
            request_id=current_request_id(),
            entity_id=snapshot.snapshot_id,
            engine_version=container.settings.engine_version,
            detail="single",
        )
        return 200, response.model_dump(mode="json")

    status, body, replayed = container.idempotency.execute(
        key, "/v1/price", request_hash, operation
    )
    response = stored_response(body, status)
    if replayed:
        response.headers["Idempotency-Replayed"] = "true"
    return response


@router.post("/price:batch", response_model=BatchPriceResponse)
def price_batch(
    payload: BatchPriceRequest,
    container: ContainerDependency,
    key: IdempotencyKey,
) -> Response:
    if len(payload.instruments) > container.settings.max_batch_size:
        raise AppError(
            ErrorCode.BATCH_TOO_LARGE,
            422,
            "Batch is too large",
            f"The maximum batch size is {container.settings.max_batch_size}.",
            errors=[
                {
                    "reason": "batch_too_large",
                    "size": len(payload.instruments),
                    "maximum": container.settings.max_batch_size,
                }
            ],
        )
    request_hash = _request_hash(payload.model_dump(mode="json"))

    def operation() -> tuple[int, dict[str, object]]:
        snapshot = container.snapshots.get_for_pricing(
            payload.snapshot_id,
            allow_stale=payload.allow_stale,
        )
        bonds = [instrument(item) for item in payload.instruments]
        batch = container.pricing.price_batch(
            snapshot,
            bonds,
            payload.trade_date,
            spread=payload.spread,
            allow_stale=payload.allow_stale,
        )
        response_payload = {
            "snapshot_id": snapshot.snapshot_id,
            "request_id": _request_id(),
            "engine_version": container.settings.engine_version,
            "schema_version": container.settings.schema_version,
            "stale": batch.stale,
            "results": batch_results_dict(batch),
        }
        container.audit.log(
            "price.batch_completed",
            request_id=current_request_id(),
            entity_id=snapshot.snapshot_id,
            engine_version=container.settings.engine_version,
            detail=f"size={len(bonds)}",
        )
        return 200, response_payload

    status, body, replayed = container.idempotency.execute(
        key, "/v1/price:batch", request_hash, operation
    )
    response = stored_response(body, status)
    if replayed:
        response.headers["Idempotency-Replayed"] = "true"
    return response


@router.get("/curves/{snapshot_id}", response_model=CurveResponse)
def get_curve(
    snapshot_id: str,
    container: ContainerDependency,
    allow_stale: bool = Query(default=False),
) -> Response:
    snapshot = container.snapshots.get_for_pricing(
        snapshot_id,
        allow_stale=allow_stale,
    )
    curve = container.curves.get(snapshot)
    response = CurveResponse(
        snapshot_id=snapshot.snapshot_id,
        as_of=curve.as_of,
        calendar=str(snapshot.payload["calendar"]),
        interpolation=curve.interpolation.value,
        engine_version=container.settings.engine_version,
        pillar_dates=list(curve.pillar_dates),
        discount_factors=list(curve.discount_factors),
        zero_rates=[curve.zero_rate(value, Compounding.CONTINUOUS) for value in curve.pillar_dates],
    )
    return canonical_response(response.model_dump(mode="json"))


@router.post("/elasticity", response_model=ElasticityResponse)
def elasticity(
    payload: ElasticityRequest,
    container: ContainerDependency,
    key: IdempotencyKey,
) -> Response:
    request_hash = _request_hash(payload.model_dump(mode="json"))
    internal_request = InternalElasticityRequest(
        observations=tuple(observation(item) for item in payload.observations),
        confidence_level=payload.confidence_level,
        holdout_fraction=payload.holdout_fraction,
        marginal_cost=payload.marginal_cost,
        revenue_price_min=payload.revenue_price_min,
        revenue_price_max=payload.revenue_price_max,
    )

    def operation() -> tuple[int, dict[str, object]]:
        result = estimate(internal_request)
        response = elasticity_response(
            result,
            request_id=_request_id(),
            engine_version=container.settings.engine_version,
            schema_version=container.settings.schema_version,
        )
        container.audit.log(
            "elasticity.estimated",
            request_id=current_request_id(),
            engine_version=container.settings.engine_version,
            detail=f"n={result.n}",
        )
        return 200, response.model_dump(mode="json")

    status, body, replayed = container.idempotency.execute(
        key, "/v1/elasticity", request_hash, operation
    )
    response = stored_response(body, status)
    if replayed:
        response.headers["Idempotency-Replayed"] = "true"
    return response
