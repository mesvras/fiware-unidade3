import asyncio
import logging
import time

import httpx

log = logging.getLogger("sim")

RETRIES = 5
BACKOFF = 0.5


class RequestFailed(Exception):
    pass


class ClientCredentials(httpx.Auth):
    def __init__(self, token_url: str, client_id: str, secret: str, transport: httpx.AsyncBaseTransport | None = None,
                 pause: float = 5.0):
        self._url = token_url
        self._client = (client_id, secret)
        self._transport = transport
        self._pause = pause
        self._lock = asyncio.Lock()
        self._token = ""
        self._expires = 0.0
        self._issued = -pause
        self._failed = -pause

    async def _fresh(self, stale: str = "") -> str:
        async with self._lock:
            now = time.monotonic()
            if self._token and now < self._expires and (self._token != stale or now - self._issued < self._pause):
                return self._token
            if now - self._failed < self._pause:
                raise RequestFailed("token do Keycloak indisponível")
            try:
                async with httpx.AsyncClient(timeout=30, transport=self._transport) as http:
                    response = await http.post(self._url, data={"grant_type": "client_credentials"}, auth=self._client)
                if response.status_code != 200:
                    raise RequestFailed(f"token do Keycloak: {response.status_code}")
                body = response.json()
                token, lifetime = body["access_token"], float(body["expires_in"])
            except (httpx.HTTPError, KeyError, TypeError, ValueError, RequestFailed) as e:
                self._failed = time.monotonic()
                raise e if isinstance(e, RequestFailed) else RequestFailed(f"token do Keycloak: {type(e).__name__}") from e
            self._token, self._issued = token, time.monotonic()
            self._expires = self._issued + lifetime - 30
            return token

    async def async_auth_flow(self, request: httpx.Request):
        token = await self._fresh()
        request.headers["Authorization"] = f"Bearer {token}"
        response = yield request
        if response.status_code == 401:
            renewed = await self._fresh(stale=token)
            if renewed != token:
                request.headers["Authorization"] = f"Bearer {renewed}"
                yield request


class ApiClient:
    def __init__(self, base_url: str, concurrency: int = 8, transport: httpx.AsyncBaseTransport | None = None,
                 backoff: float = BACKOFF, auth: httpx.Auth | None = None):
        self._http = httpx.AsyncClient(base_url=base_url, timeout=30, transport=transport, auth=auth)
        self._limit = asyncio.Semaphore(concurrency)
        self._backoff = backoff
        self.failures = 0

    async def __aenter__(self) -> "ApiClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self._http.aclose()

    async def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        async with self._limit:
            for attempt in range(RETRIES):
                try:
                    response = await self._http.request(method, path, **kwargs)
                    if response.status_code != 503:
                        return response
                    reason = "503"
                except httpx.TransportError as e:
                    reason = type(e).__name__
                if attempt < RETRIES - 1:
                    await asyncio.sleep(self._backoff * 2 ** attempt)
            raise RequestFailed(f"{method} {path}: {reason} após {RETRIES} tentativas")

    async def get(self, path: str, **params) -> list | dict:
        response = await self.request("GET", path, params=params)
        if response.status_code != 200:
            raise RequestFailed(f"GET {path}: {response.status_code} {response.text}")
        return response.json()

    async def upsert(self, post_path: str, item_path: str, body: dict, frozen: tuple[str, ...] = ("id",)) -> bool:
        try:
            response = await self.request("POST", post_path, json=body)
            if response.status_code == 409:
                patch = {k: v for k, v in body.items() if k not in frozen}
                response = await self.request("PATCH", item_path, json=patch)
        except RequestFailed as e:
            return self._fail(str(e))
        if response.status_code not in (200, 201):
            return self._fail(f"{response.request.method} {response.request.url.path}: {response.status_code} {response.text}")
        return True

    async def create_or_verify(self, post_path: str, item_path: str, body: dict) -> bool:
        try:
            response = await self.request("POST", post_path, json=body)
            if response.status_code == 201:
                return True
            if response.status_code == 409:
                existing = await self.request("GET", item_path)
                if existing.status_code == 200 and all(existing.json().get(k) == v for k, v in body.items()):
                    return True
                return self._fail(f"GET {item_path}: laudo existente difere dos dados gerados")
        except RequestFailed as e:
            return self._fail(str(e))
        return self._fail(f"POST {post_path}: {response.status_code} {response.text}")

    async def patch(self, path: str, body: dict) -> bool:
        try:
            response = await self.request("PATCH", path, json=body)
        except RequestFailed as e:
            return self._fail(str(e))
        if response.status_code != 200:
            return self._fail(f"PATCH {path}: {response.status_code} {response.text}")
        return True

    def _fail(self, message: str) -> bool:
        self.failures += 1
        log.error(message)
        return False
