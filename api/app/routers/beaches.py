import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from .. import analysis, query, service
from ..convert import slug_of, urn, value
from ..auth import Principal
from ..deps import current_principal, get_orion, get_quantumleap
from ..errors import ApiError
from ..openapi import body_schema
from ..orion import Orion
from ..quantumleap import QuantumLeap

router = APIRouter(prefix="/v1/beaches", tags=["Praias"])

BEACH = "Beach"
SHORT_ID = re.compile(r"^[A-Za-z0-9._-]+$")
REFS = (("PointOfInterest", "refBeach"), ("Event", "refPointOfInterest"), ("BathingReport", "refBeach"), ("BathingStatus", "refBeach"))
Format = Literal["simple", "normalized"]
HISTORY_MAX_POINTS = 20
HISTORY_MAX_ROWS_PER_SOURCE = 2000


async def history_for_beach(orion: Orion, quantumleap: QuantumLeap, beach_id: str, hours: int,
                            now: datetime | None = None) -> dict:
    beach = await read(orion, beach_id)
    end = now or datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    beach_urn = beach["id"]
    points = await orion.query(query.params("PointOfInterest", [query.eq("refBeach", beach_urn),
                                                             query.eq("category", "bathingSamplingPoint")],
                                            HISTORY_MAX_POINTS + 1, 0))
    points = [point for point in points if "bathingSamplingPoint" in (value(point, "category") or [])]
    if len(points) > HISTORY_MAX_POINTS:
        raise ApiError(422, "praia excede o limite de pontos de coleta para consulta histórica")

    water = []
    for point in sorted(points, key=lambda item: item["id"]):
        point_id = slug_of("PointOfInterest", point["id"])
        if point_id is None:
            continue
        measurements = await analysis.fetch_interval(quantumleap, "WaterQualityObserved", point_id,
                                                     start, end, HISTORY_MAX_ROWS_PER_SOURCE)
        water.append({"pointId": point_id, "pointName": value(point, "name") or point_id,
                      "measurements": sorted(({"time": row["time"],
                                                **{key: row[key] for key in ("turbidity", "salinity") if key in row}}
                                               for row in measurements), key=lambda row: row["time"])})

    station_ref = beach.get("refWeatherStation", {}).get("object")
    station_id = slug_of("PointOfInterest", station_ref) if isinstance(station_ref, str) else None
    rain = []
    if station_id:
        measurements = await analysis.fetch_interval(quantumleap, "WeatherObserved", station_id,
                                                     start, end, HISTORY_MAX_ROWS_PER_SOURCE)
        rain = sorted(({"time": row["time"], "precipitation": row["precipitation"]}
                       for row in measurements if "precipitation" in row), key=lambda row: row["time"])
    return {"beachId": beach_id, "interval": {"start": start.isoformat(), "end": end.isoformat()},
            "source": "QuantumLeap", "water": water,
            "rain": {"stationId": station_id, "measurements": rain} if station_id else None,
            "caveat": "Medições de sensores não são laudos oficiais de balneabilidade."}


async def check_station(orion: Orion, body: dict) -> None:
    station = body.get("refWeatherStation")
    if not isinstance(station, str):
        return
    target = await orion.get(station if station.startswith("urn:") else urn("PointOfInterest", station))
    if target is None or "weatherStation" not in (value(target, "category") or []):
        raise ApiError(400, f"refWeatherStation: estação meteorológica {station} não encontrada")


async def read(orion: Orion, beach_id: str) -> dict:
    return await service.read(orion, BEACH, beach_id, "praia")


@router.post("", status_code=201, openapi_extra=body_schema(BEACH))
async def create_beach(request: Request, response: Response, orion: Orion = Depends(get_orion), principal: Principal = Depends(current_principal)):
    body = await service.json_body(request)
    if not isinstance(body.get("id"), str) or not SHORT_ID.match(body["id"]):
        raise ApiError(400, "id: use letras, números, ponto, hífen ou sublinhado")
    await check_station(orion, body)
    entity = await service.create(orion, BEACH, body, principal.owner)
    response.headers["Location"] = f"/v1/beaches/{body['id']}"
    return service.present(entity, "simple")


@router.get("")
async def list_beaches(beachType: str | None = None, facilities: str | None = None, accessType: str | None = None,
                       occupationRate: str | None = None, near: str | None = Query(None, description="longitude,latitude"),
                       maxDistance: int | None = Query(None, ge=1), limit: int = Query(20, ge=1, le=1000), offset: int = Query(0, ge=0),
                       format: Format = "simple", orion: Orion = Depends(get_orion)):
    terms = [query.eq(attr, v) for attr, v in (("beachType", beachType), ("facilities", facilities), ("accessType", accessType),
                                               ("occupationRate", occupationRate)) if v]
    found = await orion.query(query.params(BEACH, terms, limit, offset, near, maxDistance))
    return [service.present(e, format) for e in found]


@router.get("/{beach_id}")
async def get_beach(beach_id: str, format: Format = "simple", orion: Orion = Depends(get_orion)):
    return service.present(await read(orion, beach_id), format)


@router.get("/{beach_id}/history", summary="Séries históricas de água e chuva relacionadas à praia")
async def get_beach_history(beach_id: str, hours: int = Query(24, ge=24, le=96),
                            orion: Orion = Depends(get_orion), quantumleap: QuantumLeap = Depends(get_quantumleap)):
    return await history_for_beach(orion, quantumleap, beach_id, hours)


@router.patch("/{beach_id}", openapi_extra=body_schema(BEACH, partial=True, with_id=False))
async def update_beach(beach_id: str, request: Request, orion: Orion = Depends(get_orion), principal: Principal = Depends(current_principal)):
    current = await read(orion, beach_id)
    body = await service.json_body(request)
    await check_station(orion, body)
    return service.present(await service.update(orion, current, principal, body), "simple")


@router.delete("/{beach_id}", status_code=204)
async def delete_beach(beach_id: str, orion: Orion = Depends(get_orion), principal: Principal = Depends(current_principal)):
    current = await read(orion, beach_id)
    await service.ensure_unreferenced(orion, current, REFS, "praia")
    await service.remove(orion, principal, current)
