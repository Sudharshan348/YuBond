from __future__ import annotations

import httpx

from app.client import ApiClient


def test_client_paths_headers_and_params() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    client = httpx.Client(base_url="http://testserver", transport=transport)
    api = ApiClient(api_key="secret", client=client)
    try:
        api.create_snapshot({"schema_version": "1"})
        api.get_snapshot("a" * 64)
        api.price({"snapshot_id": "a" * 64}, idempotency_key="key")
        api.batch_price({"snapshot_id": "a" * 64}, idempotency_key="batch")
        api.curve("a" * 64, allow_stale=True)
        api.elasticity({"observations": []}, idempotency_key="elastic")
    finally:
        api.close()

    assert [request.url.path for request in requests] == [
        "/v1/snapshots",
        f"/v1/snapshots/{'a' * 64}",
        "/v1/price",
        "/v1/price:batch",
        f"/v1/curves/{'a' * 64}",
        "/v1/elasticity",
    ]
    assert requests[0].headers["X-API-Key"] == "secret"
    assert requests[2].headers["Idempotency-Key"] == "key"
    assert requests[4].url.params["allow_stale"] == "true"
