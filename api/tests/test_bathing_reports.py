import asyncio
import dataclasses
import os
import uuid

import httpx
import pytest

from app.config import settings
from app.convert import urn
from app.orion import Orion

API_URL = os.environ.get("API_URL", "http://api:8000")
S = uuid.uuid4().hex[:8]
STATION = {"id": f"teste-estacao-laudo-{S}", "name": "Estação teste", "location": [-35.2, -5.78]}
BEACH = {"id": f"teste-praia-laudo-{S}", "name": "Praia teste", "location": [-35.199, -5.779], "refWeatherStation": STATION["id"]}
POINT = {"id": f"teste-coleta-laudo-{S}", "name": "Coleta teste", "location": [-35.1992, -5.7792], "refBeach": BEACH["id"]}
REPORT = {"id": f"{BEACH['id']}:laudo-01", "refBeach": BEACH["id"], "refPointOfInterest": POINT["id"],
          "result": "improper", "collectionDate": "2026-11-19T09:00:00Z", "validFrom": "2026-11-20T00:00:00Z",
          "validUntil": "2026-11-27T00:00:00Z", "issuingAuthority": "Órgão de teste", "reportNumber": "T-01"}


@pytest.fixture(scope="module")
def api():
    with httpx.Client(base_url=API_URL, timeout=20) as client:
        yield client


@pytest.fixture(scope="module")
def place(api):
    assert api.post("/v1/weather-stations", json=STATION).status_code == 201
    assert api.post("/v1/beaches", json=BEACH).status_code == 201
    assert api.post("/v1/sampling-points", json=POINT).status_code == 201
    yield
    assert api.delete(f"/v1/sampling-points/{POINT['id']}").status_code == 204
    assert api.delete(f"/v1/beaches/{BEACH['id']}").status_code == 204
    assert api.delete(f"/v1/weather-stations/{STATION['id']}").status_code == 204


@pytest.fixture(scope="module")
def report(api, place):
    created = api.post("/v1/bathing-reports", json={**REPORT, "dataOwner": "forged"})
    assert created.status_code == 201, created.text
    yield created
    async def delete_reports():
        orion = Orion(dataclasses.replace(settings, tenant=os.environ.get("API_TENANT", "")))
        try:
            await orion.delete(urn("BathingReport", REPORT["id"]))
        finally:
            await orion.close()

    asyncio.run(delete_reports())


def errors(response: httpx.Response) -> str:
    return " | ".join(response.json()["errors"])


def test_report_is_created_and_consulted(api, report):
    created = report
    assert created.headers["location"] == f"/v1/bathing-reports/{REPORT['id']}"
    assert created.json()["dataOwner"] == "dev-owner"
    assert created.json()["result"] == "improper"
    got = api.get(f"/v1/bathing-reports/{REPORT['id']}")
    assert got.status_code == 200
    assert got.json()["refBeach"] == BEACH["id"]
    assert got.json()["refPointOfInterest"] == POINT["id"]
    normalized = api.get(f"/v1/bathing-reports/{REPORT['id']}", params={"format": "normalized"})
    assert normalized.json()["type"] == "BathingReport"
    assert normalized.json()["refBeach"]["object"] == urn("Beach", BEACH["id"])


def test_list_filter_and_missing_item(api, report):
    found = api.get("/v1/bathing-reports", params={"beach": BEACH["id"]})
    assert found.status_code == 200
    assert [r["id"] for r in found.json()] == [REPORT["id"]]
    assert api.get("/v1/bathing-reports", params={"beach": "outra-praia"}).json() == []
    assert api.get("/v1/bathing-reports/nao-existe").status_code == 404


@pytest.mark.parametrize("change,reason", [
    ({"id": "sem-praia"}, "id"),
    ({"id": "outra-praia:laudo-02"}, "refBeach"),
    ({"refPointOfInterest": STATION["id"]}, "ponto de coleta"),
    ({"validUntil": "2026-11-19T00:00:00Z"}, "validFrom"),
    ({"result": "alert"}, "result"),
])
def test_invalid_report_is_rejected(api, place, change, reason):
    body = {**REPORT, "id": f"{BEACH['id']}:invalido-{S}", **change}
    response = api.post("/v1/bathing-reports", json=body)
    assert response.status_code == 400
    assert reason in errors(response)


def test_duplicate_report_conflicts(api, report):
    assert api.post("/v1/bathing-reports", json=REPORT).status_code == 409
