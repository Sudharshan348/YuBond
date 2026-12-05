from __future__ import annotations

from typing import Any

import httpx


class ApiClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        api_key: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._client = client or httpx.Client(base_url=base_url, timeout=30.0)
        self._api_key = api_key

    def _headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._api_key:
            headers["X-API-Key"] = self._api_key
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def create_snapshot(self, payload: dict[str, Any]) -> httpx.Response:
        return self._client.post("/v1/snapshots", json=payload, headers=self._headers())

    def get_snapshot(self, snapshot_id: str) -> httpx.Response:
        return self._client.get(f"/v1/snapshots/{snapshot_id}", headers=self._headers())

    def price(
        self,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> httpx.Response:
        return self._client.post(
            "/v1/price",
            json=payload,
            headers=self._headers(idempotency_key),
        )

    def batch_price(
        self,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> httpx.Response:
        return self._client.post(
            "/v1/price:batch",
            json=payload,
            headers=self._headers(idempotency_key),
        )

    def curve(self, snapshot_id: str, *, allow_stale: bool = False) -> httpx.Response:
        return self._client.get(
            f"/v1/curves/{snapshot_id}",
            params={"allow_stale": str(allow_stale).lower()},
            headers=self._headers(),
        )

    def elasticity(
        self,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> httpx.Response:
        return self._client.post(
            "/v1/elasticity",
            json=payload,
            headers=self._headers(idempotency_key),
        )

    def close(self) -> None:
        self._client.close()
