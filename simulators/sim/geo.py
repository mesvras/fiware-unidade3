import math
import random
import json
from dataclasses import dataclass
from pathlib import Path

METERS_PER_DEGREE = 111_320


@dataclass(frozen=True)
class Zone:
    key: str
    name: str
    center: tuple[float, float]
    radius: int
    coastal: bool
    postal_prefix: str
    streets: tuple[str, ...]


ZONES = tuple(Zone(item["key"], item["name"], tuple(item["center"]), item["radius"],
                   item["coastal"], item["postal_prefix"], tuple(item["streets"]))
              for item in json.loads((Path(__file__).resolve().parents[2] / "pkg/areas.json").read_text()))


def point(rng: random.Random, zone: Zone) -> list[float]:
    return around(rng, zone.center, zone.radius)


def around(rng: random.Random, center: tuple[float, float] | list[float], radius: float) -> list[float]:
    lon, lat = center
    distance = radius * math.sqrt(rng.random())
    angle = rng.uniform(0, 2 * math.pi)
    dlat = distance * math.sin(angle) / METERS_PER_DEGREE
    dlon = distance * math.cos(angle) / (METERS_PER_DEGREE * math.cos(math.radians(lat)))
    return [round(lon + dlon, 6), round(lat + dlat, 6)]


def address(rng: random.Random, zone: Zone) -> dict:
    return {
        "streetAddress": f"{rng.choice(zone.streets)}, {rng.randint(10, 1999)}, {zone.name}",
        "postalCode": f"{zone.postal_prefix}-{rng.randint(0, 999):03d}",
        "addressLocality": "Natal",
        "addressRegion": "RN",
        "addressCountry": "BR",
    }


def distance_m(a: list[float], b: tuple[float, float] | list[float]) -> float:
    dlat = (a[1] - b[1]) * METERS_PER_DEGREE
    dlon = (a[0] - b[0]) * METERS_PER_DEGREE * math.cos(math.radians(b[1]))
    return math.hypot(dlat, dlon)
