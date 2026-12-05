from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.domain.enums import (
    BusinessDayConvention,
    CalendarName,
    DayCountConvention,
    Frequency,
    InterpolationMethod,
    ScheduleDirection,
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DepositSchema(StrictModel):
    tenor: str
    rate: Decimal = Field(allow_inf_nan=False)
    day_count: DayCountConvention = DayCountConvention.ACT_360


class SwapSchema(StrictModel):
    tenor: str
    rate: Decimal = Field(allow_inf_nan=False)
    frequency: Frequency = Frequency.ANNUAL
    day_count: DayCountConvention = DayCountConvention.THIRTY_360_US


class SnapshotRequest(StrictModel):
    schema_version: Literal["1"] = "1"
    as_of: AwareDatetime
    calendar: CalendarName
    interpolation: InterpolationMethod = InterpolationMethod.LOG_LINEAR
    deposits: list[DepositSchema] = Field(default_factory=list)
    swaps: list[SwapSchema] = Field(default_factory=list)
    allow_stale: bool = False


class SnapshotResponse(StrictModel):
    snapshot_id: str
    as_of: datetime
    created_at: datetime
    schema_version: str
    engine_version: str
    stale: bool
    stale_accepted: bool
    created: bool
    market_data: dict[str, Any]


class BondBase(StrictModel):
    name: str = "bond"
    effective_date: date
    maturity_date: date
    notional: Decimal
    calendar: CalendarName
    business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING
    termination_business_day_convention: BusinessDayConvention | None = None
    settlement_days: int = Field(default=2, ge=0, le=2)


class FixedRateBulletSchema(BondBase):
    type: Literal["fixed_rate_bullet"]
    coupon_rate: Decimal
    frequency: Frequency
    day_count: DayCountConvention
    end_of_month: bool = False
    schedule_direction: ScheduleDirection = ScheduleDirection.BACKWARD


class ZeroCouponSchema(BondBase):
    type: Literal["zero_coupon"]
    day_count: DayCountConvention
    frequency: Frequency = Frequency.ANNUAL


class AmortizingSchema(BondBase):
    type: Literal["amortizing"]
    coupon_rate: Decimal
    principal_payments: list[Decimal]
    frequency: Frequency
    day_count: DayCountConvention
    end_of_month: bool = False
    schedule_direction: ScheduleDirection = ScheduleDirection.BACKWARD


InstrumentSchema = Annotated[
    FixedRateBulletSchema | ZeroCouponSchema | AmortizingSchema,
    Field(discriminator="type"),
]


class PriceRequest(StrictModel):
    schema_version: Literal["1"] = "1"
    snapshot_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    trade_date: date
    instrument: InstrumentSchema
    spread: float = Field(default=0.0, allow_inf_nan=False)
    allow_stale: bool = False


class BatchPriceRequest(StrictModel):
    schema_version: Literal["1"] = "1"
    snapshot_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    trade_date: date
    instruments: list[InstrumentSchema] = Field(min_length=1)
    spread: float = Field(default=0.0, allow_inf_nan=False)
    allow_stale: bool = False


class PriceResultSchema(StrictModel):
    clean_price: float
    dirty_price: float
    accrued_interest: float
    ytm: float
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float
    settlement_date: date
    spread: float


class ErrorInfo(StrictModel):
    code: str
    detail: str
    errors: list[dict[str, Any]] = Field(default_factory=list)


class BatchItemResponse(StrictModel):
    name: str
    status: Literal["ok", "error"]
    result: PriceResultSchema | None = None
    error: ErrorInfo | None = None


class PriceResponse(StrictModel):
    snapshot_id: str
    request_id: str
    engine_version: str
    schema_version: str
    stale: bool
    result: PriceResultSchema


class BatchPriceResponse(StrictModel):
    snapshot_id: str
    request_id: str
    engine_version: str
    schema_version: str
    stale: bool
    results: list[BatchItemResponse]


class CurveResponse(StrictModel):
    snapshot_id: str
    as_of: date
    calendar: str
    interpolation: str
    engine_version: str
    pillar_dates: list[date]
    discount_factors: list[float]
    zero_rates: list[float]


class ElasticityObservationSchema(StrictModel):
    price: float = Field(gt=0.0, allow_inf_nan=False)
    quantity: float = Field(gt=0.0, allow_inf_nan=False)
    controls: dict[str, float] = Field(default_factory=dict)
    id: str | None = None


class ElasticityRequest(StrictModel):
    schema_version: Literal["1"] = "1"
    observations: list[ElasticityObservationSchema] = Field(min_length=1)
    confidence_level: float = Field(default=0.95, gt=0.5, lt=1.0)
    holdout_fraction: float = Field(default=0.2, ge=0.0, le=0.5)
    marginal_cost: float | None = Field(default=None, gt=0.0)
    revenue_price_min: float | None = Field(default=None, gt=0.0)
    revenue_price_max: float | None = Field(default=None, gt=0.0)


class ElasticityResponse(StrictModel):
    request_id: str
    engine_version: str
    schema_version: str
    n: int
    n_parameters: int
    degrees_of_freedom: int
    control_names: list[str]
    intercept: float
    price_coefficient: float
    control_coefficients: dict[str, float]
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
    revenue_price_bounds: list[float]
    profit_maximizing_price: float | None
    warnings: list[str]


class HealthResponse(StrictModel):
    status: Literal["ok"] = "ok"
    engine_version: str
    request_id: str | None = None


class ReadinessResponse(StrictModel):
    status: Literal["ready", "not_ready"]
    engine_version: str
    request_id: str | None = None
    detail: str | None = None


class VersionResponse(StrictModel):
    engine_version: str
    schema_version: str
    app_name: str
    request_id: str | None = None
