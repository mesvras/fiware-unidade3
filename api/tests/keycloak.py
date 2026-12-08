import os
import time

import httpx

API_URL = os.environ.get("API_URL", "http://api:8000")
TOKEN_URL = f"{os.environ.get('KEYCLOAK_URL', 'http://keycloak:8080')}/realms/natal/protocol/openid-connect/token"
CLIENT = ("natal-simulators", os.environ.get("KEYCLOAK_SIMULATORS_SECRET", "natal-simulators-dev"))


class ClientCredentials(httpx.Auth):
    def __init__(self, client: tuple[str, str] = CLIENT):
        self.client = client
        self.token = ""
        self.expires = 0.0

    def auth_flow(self, request):
        if time.monotonic() > self.expires:
            r = httpx.post(TOKEN_URL, data={"grant_type": "client_credentials"}, auth=self.client, timeout=20)
            r.raise_for_status()
            body = r.json()
            self.token = body["access_token"]
            self.expires = time.monotonic() + body["expires_in"] - 30
        request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


AUTH = ClientCredentials()


def api_client() -> httpx.Client:
    return httpx.Client(base_url=API_URL, timeout=20, auth=AUTH)


def openapi() -> dict:
    from app.main import app
    return app.openapi()
