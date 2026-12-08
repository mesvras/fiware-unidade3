import asyncio
import json

import httpx

from sim.client import RETRIES, ApiClient, ClientCredentials


def run_with(handler, action):
    async def go():
        async with ApiClient("http://api", transport=httpx.MockTransport(handler), backoff=0) as client:
            return await action(client), client.failures
    return asyncio.run(go())


def test_upsert_creates_with_post():
    calls = []

    def handler(request):
        calls.append(request.method)
        return httpx.Response(201, json={})

    ok, failures = run_with(handler, lambda c: c.upsert("/v1/hotels", "/v1/hotels/h", {"id": "h", "name": "H"}))
    assert ok and failures == 0
    assert calls == ["POST"]


def test_upsert_patches_without_frozen_fields_on_conflict():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path, json.loads(request.content)))
        return httpx.Response(409 if request.method == "POST" else 200, json={})

    body = {"roomType": "std", "stayDate": "2026-12-01", "availableUnits": 3}
    ok, _ = run_with(handler, lambda c: c.upsert("/v1/hotels/h/availability", "/v1/hotels/h/availability/std/2026-12-01",
                                                 body, frozen=("roomType", "stayDate")))
    assert ok
    assert calls[1] == ("PATCH", "/v1/hotels/h/availability/std/2026-12-01", {"availableUnits": 3})


def test_retries_on_503_and_network_error():
    replies = iter([httpx.ConnectError("sem rede"), httpx.Response(503), httpx.Response(201, json={})])

    def handler(request):
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    ok, failures = run_with(handler, lambda c: c.upsert("/v1/hotels", "/v1/hotels/h", {"id": "h"}))
    assert ok and failures == 0


def test_gives_up_after_retries_and_counts_failure():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503)

    ok, failures = run_with(handler, lambda c: c.upsert("/v1/hotels", "/v1/hotels/h", {"id": "h"}))
    assert not ok and failures == 1
    assert len(calls) == RETRIES


def test_client_error_counts_failure_without_retry():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, json={"errors": ["inválido"]})

    ok, failures = run_with(handler, lambda c: c.patch("/v1/hotels/h", {"name": ""}))
    assert not ok and failures == 1
    assert len(calls) == 1


def keycloak(tokens: list[str], status: int = 200):
    issued = []

    def handler(request):
        issued.append(request.headers["Authorization"])
        return httpx.Response(status, json={"access_token": tokens[len(issued) - 1], "expires_in": 300})
    return httpx.MockTransport(handler), issued


def with_auth(api_handler, token_transport, pause=0.0):
    async def go():
        auth = ClientCredentials("http://keycloak/token", "natal-simulators", "segredo", transport=token_transport, pause=pause)
        async with ApiClient("http://api", transport=httpx.MockTransport(api_handler), backoff=0, auth=auth) as client:
            results = [await client.upsert("/v1/hotels", "/v1/hotels/h", {"id": "h"}) for _ in range(2)]
            return results, client.failures
    return asyncio.run(go())


def test_token_is_cached_and_sent_as_bearer():
    seen = []
    transport, issued = keycloak(["t1"])

    def handler(request):
        seen.append(request.headers["Authorization"])
        return httpx.Response(201, json={})

    results, failures = with_auth(handler, transport)
    assert results == [True, True] and failures == 0
    assert seen == ["Bearer t1", "Bearer t1"]
    assert len(issued) == 1 and issued[0].startswith("Basic ")


def test_rejected_token_is_renewed_once():
    seen = []
    transport, issued = keycloak(["t1", "t2"])

    def handler(request):
        seen.append(request.headers["Authorization"])
        return httpx.Response(401 if request.headers["Authorization"] == "Bearer t1" else 201, json={})

    results, failures = with_auth(handler, transport)
    assert results == [True, True] and failures == 0
    assert seen == ["Bearer t1", "Bearer t2", "Bearer t2"]
    assert len(issued) == 2


def test_token_failure_counts_as_request_failure():
    transport, _ = keycloak(["x", "x"], status=401)
    results, failures = with_auth(lambda request: httpx.Response(201, json={}), transport)
    assert results == [False, False] and failures == 2


def test_persistent_rejection_does_not_flood_keycloak():
    transport, issued = keycloak(["t1", "t2", "t3"])
    results, failures = with_auth(lambda request: httpx.Response(401, json={}), transport, pause=60)
    assert results == [False, False] and failures == 2
    assert len(issued) == 1


def test_unreachable_keycloak_fails_fast_without_retries():
    attempts = []

    def handler(request):
        attempts.append(1)
        raise httpx.ConnectError("sem rede")

    results, failures = with_auth(lambda request: httpx.Response(201, json={}), httpx.MockTransport(handler), pause=60)
    assert results == [False, False] and failures == 2
    assert len(attempts) == 1

