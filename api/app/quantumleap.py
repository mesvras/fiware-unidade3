"""Consulta do histórico de medições publicado no QuantumLeap."""

import httpx

from .config import Settings
from .errors import ApiError


class QuantumLeap:
    def __init__(self, settings: Settings):
        headers = {"Fiware-Service": settings.tenant} if settings.tenant else {}
        self.client = httpx.AsyncClient(base_url=settings.quantumleap_url, headers=headers, timeout=settings.timeout)

    async def _series(self, type_: str, source_id: str, fields: tuple[str, ...]) -> list[dict]:
        entity_id = f"urn:ngsi-ld:{type_}:{source_id}"
        try:
            response = await self.client.get(f"/v2/entities/{entity_id}", params={"limit": 10000})
        except httpx.HTTPError as exc:
            raise ApiError(503, "QuantumLeap indisponível") from exc
        if response.status_code == 404:
            return []
        if response.status_code != 200:
            raise ApiError(502, f"QuantumLeap respondeu {response.status_code}")
        payload = response.json()
        columns = {item["attrName"]: item["values"] for item in payload.get("attributes", [])}
        return [dict(zip(fields, values)) for values in zip(*(columns.get(field, []) for field in fields))]

    async def rain(self, station_id: str) -> list[dict]:
        return await self._series("WeatherObserved", station_id,
                                  ("dateObserved", "precipitation", "precipitationIntervalMinutes"))

    async def water(self, point_id: str) -> list[dict]:
        return await self._series("WaterQualityObserved", point_id,
                                  ("dateObserved", "turbidity", "salinity"))

    async def close(self) -> None:
        await self.client.aclose()
