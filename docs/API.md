# API and CLI

## Service model

- All business endpoints are under `/v1`.
- Requests and responses use canonical JSON with `sort_keys=True` and compact separators.
- Every response carries `engine_version` and `schema_version`. Errors use
  `application/problem+json` and include a stable `code`, a `request_id`, and the
  `X-Request-ID` header.
- `YUBI_API_KEY` optionally enables `X-API-Key` authentication for `/v1`. Health, metrics,
  version, and OpenAPI docs remain public.
- `YUBI_DATA_DIR`, `YUBI_SNAPSHOT_DIR`, and `YUBI_DATABASE_PATH` configure runtime storage.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/snapshots` | Validate, content-address, store and audit a market snapshot |
| GET | `/v1/snapshots/{snapshot_id}` | Retrieve and replay a snapshot |
| POST | `/v1/price` | Price one bond against a snapshot |
| POST | `/v1/price:batch` | Price an ordered batch with per-item results |
| GET | `/v1/curves/{snapshot_id}` | Return the bootstrapped pillar curve and continuous zero rates |
| POST | `/v1/elasticity` | Estimate log-log demand elasticity and revenue/profit prices |
| GET | `/healthz` | Process liveness |
| GET | `/readyz` | SQLite and writable-storage readiness |
| GET | `/metrics` | Prometheus exposition |
| GET | `/docs` | OpenAPI documentation |

## Snapshots

```json
{
  "schema_version": "1",
  "as_of": "2024-01-16T12:00:00Z",
  "calendar": "US",
  "interpolation": "log_linear",
  "deposits": [{"tenor": "3M", "rate": "0.052", "day_count": "ACT/360"}],
  "swaps": [{"tenor": "2Y", "rate": "0.045", "frequency": "annual", "day_count": "30/360 US"}],
  "allow_stale": false
}
```

The snapshot id is the SHA-256 of the canonical content. Posting the same content again
returns `200` and the same id; a new snapshot returns `201`. `allow_stale` is a policy flag
and is not part of the content hash. Stale or future-dated snapshots are rejected unless
the request explicitly accepts staleness.

## Pricing

```json
{
  "schema_version": "1",
  "snapshot_id": "<64 hex characters>",
  "trade_date": "2024-01-16",
  "spread": 0.0,
  "allow_stale": false,
  "instrument": {
    "type": "fixed_rate_bullet",
    "name": "EXAMPLE",
    "effective_date": "2024-01-15",
    "maturity_date": "2026-01-15",
    "notional": "1000000",
    "coupon_rate": "0.07",
    "frequency": "semi_annual",
    "day_count": "ACT/360",
    "calendar": "US",
    "business_day_convention": "Following",
    "settlement_days": 2
  }
}
```

Supported instrument types are `fixed_rate_bullet`, `zero_coupon`, and `amortizing`.
The result contains clean price, dirty price, accrued interest, YTM, Macaulay and modified
duration, convexity, DV01, settlement date, and the spread used.

`POST /v1/price:batch` takes the same fields with an `instruments` array. The result is an
ordered array of `{status: "ok"|"error"}` items; a bad instrument does not abort unrelated
pricing. The batch size is capped by `YUBI_MAX_BATCH_SIZE` (default 10,000).

### Idempotency

`POST /v1/price`, `POST /v1/price:batch`, and `POST /v1/elasticity` accept
`Idempotency-Key`. The same key and canonical request returns the stored response with
`Idempotency-Replayed: true`. Reusing a key for a different request returns
`409 IDEMPOTENCY_CONFLICT`.

### Staleness

Snapshots older than `YUBI_SNAPSHOT_MAX_AGE_SECONDS` are stale. Pricing or curve retrieval
without `allow_stale=true` returns `409 SNAPSHOT_STALE`. If accepted, the response carries
`"stale": true`; stale data is never silently priced.

## Elasticity

```json
{
  "schema_version": "1",
  "observations": [
    {"id": "row-1", "price": 100.0, "quantity": 1200.0, "controls": {"income": 5.0}},
    {"id": "row-2", "price": 105.0, "quantity": 1100.0, "controls": {"income": 5.1}}
  ],
  "confidence_level": 0.95,
  "holdout_fraction": 0.2,
  "marginal_cost": 12.0
}
```

At least 30 observations, positive prices/quantities, consistent control keys, and
sufficient price variation are required. Insufficient data returns
`422 ELASTICITY_INSUFFICIENT_DATA` with explicit reasons; no synthetic precision is
returned.

## Errors

Stable codes currently include `VALIDATION_ERROR`, `SNAPSHOT_NOT_FOUND`,
`SNAPSHOT_CORRUPT`, `SNAPSHOT_STALE`, `FUTURE_TIMESTAMP`, `IDEMPOTENCY_CONFLICT`,
`BATCH_TOO_LARGE`, `SERVER_BUSY`, `UNAUTHORIZED`, `CURVE_ERROR`, `PRICING_ERROR`,
`ELASTICITY_INSUFFICIENT_DATA`, and `INTERNAL_ERROR`.

## CLI

With the API running:

```bash
uv run python -m app.cli snapshot-create --file data/sample/market_data.json --allow-stale
uv run python -m app.cli snapshot-get <SNAPSHOT_ID>
uv run python -m app.cli price <SNAPSHOT_ID> 2024-01-16 \
  --instrument-file /tmp/instrument.json --allow-stale
uv run python -m app.cli batch-price <SNAPSHOT_ID> 2024-01-16 \
  --instruments-file data/sample/instruments.json --allow-stale
uv run python -m app.cli curve <SNAPSHOT_ID> --allow-stale
uv run python -m app.cli elasticity --file /tmp/observations.json
```

`YUBI_API_URL` and `YUBI_API_KEY` configure the client; `--idempotency-key` is available
on mutating price/elasticity commands.
