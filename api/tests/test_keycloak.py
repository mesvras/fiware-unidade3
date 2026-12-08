import base64
import hashlib
import html
import json
import os
import re
import secrets
import uuid
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import pytest

KEYCLOAK = os.environ.get("KEYCLOAK_URL", "http://keycloak:8080")
PUBLIC = os.environ.get("KEYCLOAK_PUBLIC_URL", "http://localhost:8180")
REALM = f"{KEYCLOAK}/realms/natal"
ISSUER = f"{PUBLIC}/realms/natal"
TOKEN_URL = f"{REALM}/protocol/openid-connect/token"
REDIRECT = "http://localhost:3000/callback"
SECRETS = {"natal-simulators": os.environ.get("KEYCLOAK_SIMULATORS_SECRET", "natal-simulators-dev"),
           "natal-grafana": os.environ.get("KEYCLOAK_GRAFANA_SECRET", "natal-grafana-dev")}


def claims(access_token: str) -> dict:
    payload = access_token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def internal(url: str) -> str:
    return html.unescape(url).replace(PUBLIC, KEYCLOAK, 1)


def form_action(page: str, form_id: str) -> str:
    match = re.search(rf'<form[^>]*id="{form_id}"[^>]*action="([^"]+)"', page) or \
            re.search(rf'<form[^>]*action="([^"]+)"[^>]*id="{form_id}"', page)
    assert match, f"formulário {form_id} não encontrado"
    return internal(match.group(1))


class Browser:
    def __init__(self):
        self.client = httpx.Client(timeout=20, follow_redirects=False)
        self.verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).rstrip(b"=").decode()
        self.query = urlencode({"client_id": "natal-web", "response_type": "code", "scope": "openid",
                                "redirect_uri": REDIRECT, "code_challenge": challenge, "code_challenge_method": "S256"})

    def page(self, endpoint: str) -> str:
        r = self.client.get(f"{REALM}/protocol/openid-connect/{endpoint}?{self.query}")
        assert r.status_code == 200
        return r.text

    def submit(self, action: str, data: dict) -> httpx.Response:
        return self.client.post(action, data=data)

    def token(self, response: httpx.Response) -> dict:
        assert response.status_code == 302, response.text[:300]
        location = response.headers["Location"]
        assert location.startswith(REDIRECT)
        code = parse_qs(urlparse(location).query)["code"][0]
        r = httpx.post(TOKEN_URL, data={"grant_type": "authorization_code", "client_id": "natal-web", "code": code,
                                        "redirect_uri": REDIRECT, "code_verifier": self.verifier}, timeout=20)
        assert r.status_code == 200, r.text
        return claims(r.json()["access_token"])

    def login(self, username: str, password: str) -> httpx.Response:
        return self.submit(form_action(self.page("auth"), "kc-form-login"), {"username": username, "password": password})


def client_token(client_id: str, secret: str) -> httpx.Response:
    return httpx.post(TOKEN_URL, data={"grant_type": "client_credentials"}, auth=(client_id, secret), timeout=20)


def roles(token: dict) -> set[str]:
    return set(token.get("realm_access", {}).get("roles", []))


class AdminAuth(httpx.Auth):
    def auth_flow(self, request):
        r = httpx.post(f"{KEYCLOAK}/realms/master/protocol/openid-connect/token", timeout=20,
                       data={"grant_type": "password", "client_id": "admin-cli",
                             "username": os.environ.get("KEYCLOAK_ADMIN_USER", "admin"),
                             "password": os.environ.get("KEYCLOAK_ADMIN_PASSWORD", "admin")})
        r.raise_for_status()
        request.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield request


@pytest.fixture
def admin():
    with httpx.Client(base_url=f"{KEYCLOAK}/admin/realms/natal", timeout=20, auth=AdminAuth()) as client:
        yield client


@pytest.mark.parametrize("client_id,role,owner", [("natal-simulators", "fonte-dados", "dev-owner"),
                                                  ("natal-grafana", "analista-governo", None)])
def test_machine_clients_get_api_tokens(client_id, role, owner):
    r = client_token(client_id, SECRETS[client_id])
    assert r.status_code == 200
    token = claims(r.json()["access_token"])
    assert token["iss"] == ISSUER
    assert "natal-api" in ([token["aud"]] if isinstance(token["aud"], str) else token["aud"])
    assert role in roles(token)
    assert token.get("owner_id") == owner


@pytest.mark.parametrize("client_id", SECRETS)
def test_machine_client_with_wrong_secret_is_refused(client_id):
    assert client_token(client_id, "segredo-errado").status_code == 401


def test_demo_user_logs_in_with_pkce():
    browser = Browser()
    token = browser.token(browser.login("demo", "demo"))
    assert token["iss"] == ISSUER
    assert "natal-api" in ([token["aud"]] if isinstance(token["aud"], str) else token["aud"])
    assert {"gestor-governo", "analista-governo", "turista"} <= roles(token)
    assert token["owner_id"] == "dev-owner"


def test_demo_user_logs_in_with_email():
    browser = Browser()
    assert browser.login("demo@natal.local", "demo").status_code == 302


def test_wrong_password_is_refused():
    response = Browser().login("demo", "senha-errada")
    assert response.status_code == 200
    assert "kc-form-login" in response.text


def test_public_client_requires_pkce():
    query = urlencode({"client_id": "natal-web", "response_type": "code", "scope": "openid", "redirect_uri": REDIRECT})
    r = httpx.get(f"{REALM}/protocol/openid-connect/auth?{query}", timeout=20, follow_redirects=False)
    assert r.status_code == 302
    assert "error=invalid_request" in r.headers["Location"]


def test_registration_gives_tourist_role_and_brute_force_locks(admin):
    username = f"teste-{uuid.uuid4().hex[:8]}"
    password = "senha-de-teste-1"
    browser = Browser()
    try:
        action = form_action(browser.page("registrations"), "kc-register-form")
        response = browser.submit(action, {"username": username, "email": f"{username}@natal.local",
                                           "password": password, "password-confirm": password})
        token = browser.token(response)
        assert "turista" in roles(token)
        assert roles(token).isdisjoint({"hotelaria", "bares-restaurantes", "produtor-cultural", "gestor-governo",
                                         "analista-governo", "fonte-dados"})
        assert "owner_id" not in token
        for _ in range(5):
            assert Browser().login(username, "senha-errada").status_code == 200
        assert Browser().login(username, password).status_code == 200
        user = admin.get("/users", params={"username": username, "exact": "true"}).json()[0]
        assert admin.get(f"/attack-detection/brute-force/users/{user['id']}").json()["disabled"] is True
        realm = admin.get("").json()
        assert realm["permanentLockout"] is False
        assert realm["waitIncrementSeconds"] == 60
    finally:
        found = admin.get("/users", params={"username": username, "exact": "true"}).json()
        for user in found:
            admin.delete(f"/users/{user['id']}")
