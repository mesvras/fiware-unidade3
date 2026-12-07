"""Consulta do histórico de medições publicado no QuantumLeap."""

import httpx

from .config import Settings
from .errors import ApiError


class QuantumLeap:
    def __init__(self, settings: Settings):
        headers = {"Fiware-Service": settings.tenant} if settings.tenant else {}
        self.client = httpx.AsyncClient(base_url=settings.quantumleap_url, headers=headers, timeout=settings.timeout)

    async def _series(self, type_: str, source_id: str, fields: tuple[str, ...],
                      *, limit: int = 10000, offset: int = 0) -> list[dict]:
        entity_id = f"urn:ngsi-ld:{type_}:{source_id}"
        try:
            response = await self.client.get(f"/v2/entities/{entity_id}", params={"limit": limit, "offset": offset})
        except httpx.HTTPError as exc:
            raise ApiError(503, "QuantumLeap indisponível") from exc
        if response.status_code == 404:
            return []
        if response.status_code != 200:
            raise ApiError(502, f"QuantumLeap respondeu {response.status_code}")
        try:
            payload = response.json()
            attributes = payload["attributes"]
            columns = {item["attrName"]: item for item in attributes}
            if not attributes:
                return []
            if len(columns) != len(attributes):
                raise ValueError("atributos duplicados")
            values = [columns[field]["values"] for field in fields]
            if any(not isinstance(column, list) for column in values):
                raise ValueError("valores não são listas")
            lengths = {len(column) for column in values}
            if len(lengths) != 1 or next(iter(lengths)) > limit:
                raise ValueError("colunas com comprimentos divergentes")
            indexes = [columns[field].get("index") for field in fields]
            if any(index is not None for index in indexes):
                if any(not isinstance(index, list) or len(index) != len(values[0]) or index != indexes[0]
                       for index in indexes):
                    raise ValueError("índices temporais divergentes")
            return [dict(zip(fields, row)) for row in zip(*values)]
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError(502, "QuantumLeap retornou série inconsistente") from exc

    async def rain(self, station_id: str, *, limit: int = 10000, offset: int = 0) -> list[dict]:
        return await self._series("WeatherObserved", station_id,
                                  ("dateObserved", "precipitation", "precipitationIntervalMinutes"), limit=limit, offset=offset)

    async def water(self, point_id: str, *, limit: int = 10000, offset: int = 0) -> list[dict]:
        return await self._series("WaterQualityObserved", point_id,
                                  ("dateObserved", "turbidity", "salinity"), limit=limit, offset=offset)

    async def close(self) -> None:
        await self.client.aclose()
