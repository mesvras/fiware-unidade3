"""Estado de banho calculado na consulta, com prioridade para laudos vigentes."""

from datetime import datetime, timedelta, timezone
from math import isfinite
from typing import Literal

from fastapi import APIRouter, Depends, Query

from .. import query, service
from ..convert import to_ngsi, urn, value
from ..config import settings
from ..deps import get_orion, get_quantumleap
from ..orion import Orion
from ..quantumleap import QuantumLeap

router = APIRouter(prefix="/v1/bathing-status", tags=["Balneabilidade"])
Format = Literal["simple", "normalized"]


def instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def timestamp(when: datetime) -> str:
    return when.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def rainfall(rows: list[dict], now: datetime, hours: int) -> tuple[float, float, datetime | None]:
    """Soma intervalos observados, sem duplicar horas republicadas nem lacunas."""
    start = now - timedelta(hours=hours)
    intervals = {}
    for row in rows:
        try:
            end = instant(row["dateObserved"])
            minutes = float(row["precipitationIntervalMinutes"])
            amount = float(row["precipitation"])
        except (KeyError, TypeError, ValueError):
            continue
        if minutes <= 0 or amount < 0 or end > now or end <= start:
            continue
        intervals[end] = (end - timedelta(minutes=minutes), amount, minutes)
    covered_until = start
    total = 0.0
    covered = 0.0
    for end in sorted(intervals):
        begin, amount, minutes = intervals[end]
        overlap_start = max(start, begin, covered_until)
        overlap_end = min(end, now)
        if overlap_start < overlap_end:
            fraction = (overlap_end - overlap_start).total_seconds() / (minutes * 60)
            total += amount * fraction
            covered += (overlap_end - overlap_start).total_seconds()
            covered_until = overlap_end
    return round(total, 3), covered / (hours * 3600), max(intervals) if intervals else None


def risk(turbidity: float, rain24: float, rain72: float | None) -> str:
    if (turbidity >= settings.estimate_turbidity_high or rain24 >= settings.estimate_rain24_high
            or rain72 is not None and rain72 >= settings.estimate_rain72_high):
        return "high"
    if (turbidity >= settings.estimate_turbidity_moderate or rain24 >= settings.estimate_rain24_moderate
            or rain72 is not None and rain72 >= settings.estimate_rain72_moderate):
        return "moderate"
    return "low"


async def calculate(orion: Orion, quantumleap: QuantumLeap, beach: dict, now: datetime,
                    source: dict | None = None) -> dict:
    beach_urn = beach["id"]
    beach_id = beach_urn.removeprefix(urn("Beach", ""))
    base = {"id": beach_id, "refBeach": beach_urn, "dataOwner": value(beach, "dataOwner"),
            "computedAt": timestamp(now)}
    reports = await orion.query(query.params("BathingReport", [query.eq("refBeach", beach_urn)], 1000, 0))
    active = [r for r in reports if instant(value(r, "validFrom")) <= now < instant(value(r, "validUntil"))]
    if active:
        winner = max(active, key=lambda r: (instant(value(r, "validFrom")), r["id"]))
        if source is not None:
            source["observedAt"] = value(winner, "collectionDate")
        return to_ngsi("BathingStatus", {**base, "status": value(winner, "result"), "basis": "report",
                                          "validUntil": value(winner, "validUntil"), "refBathingReport": winner["id"]})

    none = {**base, "status": "indeterminate", "basis": "none"}
    station = beach.get("refWeatherStation", {}).get("object")
    if not station:
        return to_ngsi("BathingStatus", none)
    points = await orion.query(query.params("PointOfInterest", [query.eq("refBeach", beach_urn)], 1000, 0))
    readings = []
    for point in points:
        if "bathingSamplingPoint" not in (value(point, "category") or []):
            continue
        point_id = point["id"].removeprefix(urn("PointOfInterest", ""))
        for item in await quantumleap.water(point_id):
            try:
                measured = instant(item["dateObserved"])
            except (KeyError, TypeError, ValueError):
                continue
            if measured <= now:
                readings.append((measured, item))
    if not readings:
        return to_ngsi("BathingStatus", none)
    measured, latest = max(readings, key=lambda reading: reading[0])
    try:
        turbidity = float(latest["turbidity"])
        salinity = float(latest["salinity"])
    except (KeyError, TypeError, ValueError):
        return to_ngsi("BathingStatus", none)
    if (measured < now - timedelta(hours=6) or not isfinite(turbidity) or not isfinite(salinity)
            or turbidity < 0 or salinity < 0):
        return to_ngsi("BathingStatus", none)

    station_id = station.removeprefix(urn("PointOfInterest", ""))
    rows = await quantumleap.rain(station_id)
    rain24, coverage24, latest = rainfall(rows, now, 24)
    if coverage24 < settings.estimate_rain_coverage or latest is None or now - latest > timedelta(hours=2):
        return to_ngsi("BathingStatus", none)
    rain72, coverage72, _ = rainfall(rows, now, 72)
    usable72 = rain72 if coverage72 >= settings.estimate_rain_coverage else None
    level = risk(turbidity, rain24, usable72)
    valid_until = min(now + timedelta(hours=2), measured + timedelta(hours=6))
    result = {**base, "status": "alert" if level != "low" else "indeterminate", "basis": "estimate",
              "estimatedRiskLevel": level, "validUntil": timestamp(valid_until), "rainfall24h": rain24}
    if source is not None:
        source["observedAt"] = timestamp(measured)
    if usable72 is not None:
        result["rainfall72h"] = usable72
    return to_ngsi("BathingStatus", result)


@router.get("")
async def list_bathing_status(beach: str | None = None, limit: int = Query(20, ge=1, le=1000),
                              offset: int = Query(0, ge=0), format: Format = "simple",
                              orion: Orion = Depends(get_orion), quantumleap: QuantumLeap = Depends(get_quantumleap)):
    if beach:
        item = await orion.get(urn("Beach", beach))
        found = ([item] if item and item.get("type") == "Beach" else [])[offset:offset + limit]
    else:
        found = await orion.query(query.params("Beach", [], limit, offset))
    now = datetime.now(timezone.utc)
    return [service.present(await calculate(orion, quantumleap, item, now), format) for item in found]


@router.get("/{beach_id}")
async def get_bathing_status(beach_id: str, format: Format = "simple", orion: Orion = Depends(get_orion),
                             quantumleap: QuantumLeap = Depends(get_quantumleap)):
    beach = await service.read(orion, "Beach", beach_id, "praia")
    return service.present(await calculate(orion, quantumleap, beach, datetime.now(timezone.utc)), format)
