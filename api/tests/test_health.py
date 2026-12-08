import os

import httpx

from tests.keycloak import api_client

API_URL = os.environ.get("API_URL", "http://api:8000")


def test_health_is_public_and_terse():
    r = httpx.get(f"{API_URL}/health", timeout=10)
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_openapi_is_closed_with_authentication():
    assert httpx.get(f"{API_URL}/openapi.json", timeout=10).status_code == 404


def test_api_requires_keycloak_token():
    assert httpx.get(f"{API_URL}/v1/hotels", timeout=10).status_code == 401
    with api_client() as api:
        assert api.get("/v1/hotels").status_code == 200
