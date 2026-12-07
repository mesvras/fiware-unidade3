"""Bounded, numeric context from the QuantumLeap observation history."""

from datetime import datetime, timezone
from math import isfinite
from statistics import mean

from .convert import urn, value
from .errors import ApiError

METRICS = {
    "WaterQualityObserved": ("turbidity", "salinity"),
    "WeatherObserved": ("precipitation", "precipitationIntervalMinutes"),
}


def instant(raw: str) -> datetime:
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ApiError(400, "data inválida; use ISO 8601 com fuso horário")
    if dt.tzinfo is None:
        raise ApiError(400, "data deve incluir fuso horário")
    return dt.astimezone(timezone.utc)


def rows_from_series(series: list[dict], entity_type: str, source_id: str,
                     start: datetime, end: datetime) -> list[dict]:
    rows = []
    for item in series:
        try:
            at = instant(item["dateObserved"])
        except (KeyError, ApiError):
            continue
        if not start <= at < end:
            continue
        timestamp = at.isoformat().replace("+00:00", "Z")
        row = {"id": f"{entity_type}:{source_id}:{timestamp}", "time": timestamp, "type": entity_type}
        for name in METRICS[entity_type]:
            number = item.get(name)
            if isinstance(number, (int, float)) and not isinstance(number, bool) and isfinite(number):
                row[name] = number
        rows.append(row)
    return rows


def summarize(rows: list[dict]) -> dict:
    out = {}
    for entity_type, names in METRICS.items():
        subset = [r for r in rows if r["type"] == entity_type]
        metrics = {}
        for name in names:
            values = [float(r[name]) for r in subset if name in r]
            if values:
                metrics[name] = {"count": len(values), "min": min(values), "max": max(values), "mean": round(mean(values), 4)}
        out[entity_type] = {"count": len(subset), "metrics": metrics}
    return out


async def context(orion, quantumleap, point_slug: str, start: datetime, end: datetime, cap: int) -> dict:
    point = await orion.get(urn("PointOfInterest", point_slug))
    if not point or "bathingSamplingPoint" not in (value(point, "category") or []):
        raise ApiError(404, "ponto de coleta não encontrado")
    rows = rows_from_series(await quantumleap.water(point_slug), "WaterQualityObserved", point_slug, start, end)
    beach_ref = point.get("refBeach", {}).get("object")
    if beach_ref:
        beach = await orion.get(beach_ref)
        station_ref = (beach or {}).get("refWeatherStation", {}).get("object")
        if station_ref:
            station_slug = station_ref.removeprefix(urn("PointOfInterest", ""))
            rows += rows_from_series(await quantumleap.rain(station_slug), "WeatherObserved", station_slug, start, end)
    if len(rows) > cap:
        raise ApiError(422, "intervalo excede o limite de medições; reduza o período")
    rows.sort(key=lambda r: (r["time"], r["id"]))
    return {
        "pointId": point_slug,
        "interval": {"start": start.isoformat().replace("+00:00", "Z"), "end": end.isoformat().replace("+00:00", "Z")},
        "source": "QuantumLeap: séries históricas de WaterQualityObserved e WeatherObserved",
        "summary": summarize(rows),
        "measurements": rows,
        "caveats": ["Medições de sonda são estimativas, não laudos oficiais.",
                    "A ausência de registros não prova continuidade nem qualidade da água."],
    }
