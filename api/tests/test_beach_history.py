"""A praia consulta séries por dateObserved sem transformar medições em laudos."""

import asyncio
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.convert import to_ngsi
from app.deps import get_orion, get_quantumleap
from app.errors import ApiError
from app.routers.beaches import history_for_beach, router

NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
BEACH = to_ngsi("Beach", {"id": "praia-teste", "name": "Praia Teste",
                         "refWeatherStation": "estacao-teste", "dataOwner": "teste"})
POINT = to_ngsi("PointOfInterest", {"id": "coleta-teste", "name": "Ponto 1",
                                 "category": ["bathingSamplingPoint"], "refBeach": "praia-teste"})


class OrionStub:
    async def get(self, entity_id):
        return BEACH if entity_id == BEACH["id"] else None

    async def query(self, params):
        assert params["type"] == "PointOfInterest"
        assert "praia-teste" in params["q"]
        return [POINT]


class QuantumLeapStub:
    async def water(self, point_id, *, limit=500, offset=0):
        assert point_id == "coleta-teste"
        # A ordem de ingestão é diferente da ordem da medição.
        rows = [{"dateObserved": "2026-12-08T11:00:00Z", "turbidity": 8.0, "salinity": 34.0},
                {"dateObserved": "2026-12-07T10:00:00Z", "turbidity": 99.0, "salinity": 30.0},
                {"dateObserved": "2026-12-08T10:00:00Z", "turbidity": 4.0, "salinity": 33.0}]
        return rows[offset:offset + limit]

    async def rain(self, station_id, *, limit=500, offset=0):
        assert station_id == "estacao-teste"
        rows = [{"dateObserved": "2026-12-08T10:00:00Z", "precipitation": 2.5,
                 "precipitationIntervalMinutes": 60}]
        return rows[offset:offset + limit]


def test_history_joins_beach_point_and_station_with_bounded_interval():
    result = asyncio.run(history_for_beach(OrionStub(), QuantumLeapStub(), "praia-teste", 24, NOW))
    assert result["source"] == "QuantumLeap"
    assert result["water"][0]["pointName"] == "Ponto 1"
    assert [row["turbidity"] for row in result["water"][0]["measurements"]] == [4.0, 8.0]
    assert result["rain"]["measurements"] == [{"time": "2026-12-08T10:00:00Z", "precipitation": 2.5}]
    assert "laudos oficiais" in result["caveat"]
    assert "status" not in result


def test_missing_beach_returns_not_found_before_looking_up_history():
    with pytest.raises(ApiError) as exc:
        asyncio.run(history_for_beach(OrionStub(), QuantumLeapStub(), "inexistente", 24, NOW))
    assert exc.value.status == 404


def test_route_accepts_numeric_period_and_rejects_excessive_history():
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_orion] = OrionStub
    app.dependency_overrides[get_quantumleap] = QuantumLeapStub
    with TestClient(app) as client:
        response = client.get("/v1/beaches/praia-teste/history?hours=24")
        assert response.status_code == 200, response.text
        assert response.json()["water"][0]["pointId"] == "coleta-teste"
        assert client.get("/v1/beaches/praia-teste/history?hours=97").status_code == 422
