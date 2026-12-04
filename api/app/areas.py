"""Zonas geográficas compartilhadas com os simuladores."""

import json
import math
from pathlib import Path

AREAS = json.loads((Path(__file__).resolve().parents[2] / "pkg/areas.json").read_text())
AREA_KEYS = {area["key"] for area in AREAS}
METERS_PER_DEGREE = 111_320


def coordinates(entity: dict) -> list[float] | None:
    value = entity.get("location", {}).get("value", {})
    point = value.get("coordinates") if isinstance(value, dict) else None
    if not isinstance(point, list) or len(point) < 2:
        return None
    return point


def area_of(entity: dict) -> str | None:
    point = coordinates(entity)
    if point is None:
        return None
    matches = []
    for area in AREAS:
        lon, lat = area["center"]
        north = (point[1] - lat) * METERS_PER_DEGREE
        east = (point[0] - lon) * METERS_PER_DEGREE * math.cos(math.radians(lat))
        distance = math.hypot(north, east)
        if distance <= area["radius"]:
            matches.append((distance, area["key"]))
    return min(matches)[1] if matches else None
