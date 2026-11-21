import asyncio
import logging
import random
from datetime import datetime, time, timedelta, timezone

from . import beaches
from .client import ApiClient
from .config import Config

log = logging.getLogger("sim.bathing_reports")
ROUTE = "/v1/bathing-reports"


def generate(cfg: Config) -> list[dict]:
    plan = beaches.generate(cfg)
    count = min(cfg.reports, len(plan.beaches) // 2)
    reports = []
    for beach in plan.beaches[::2][:count]:
        rng = random.Random(f"{cfg.seed}:report:{beach.id}")
        collection = datetime.combine(cfg.start_date - timedelta(days=1), time(9), timezone.utc)
        valid_from = datetime.combine(cfg.start_date, time(), timezone.utc)
        valid_until = valid_from + timedelta(days=7)
        result = rng.choice(("proper", "improper"))
        body = {
            "id": f"{beach.id}:sim-laudo-{cfg.start_date:%Y%m%d}",
            "refBeach": beach.id,
            "result": result,
            "collectionDate": collection.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "validFrom": valid_from.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "validUntil": valid_until.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "issuingAuthority": "Órgão Ambiental Simulado",
            "reportNumber": f"SIM-{cfg.start_date:%Y%m%d}-{beach.id}",
            "escherichiaColi": rng.randint(20, 180) if result == "proper" else rng.randint(200, 800),
            "enterococci": rng.randint(10, 80) if result == "proper" else rng.randint(90, 300),
        }
        if beach.points:
            body["refPointOfInterest"] = rng.choice(beach.points)["id"]
        reports.append(body)
    return reports


async def seed(client: ApiClient, cfg: Config) -> None:
    reports = generate(cfg)
    await asyncio.gather(*(client.create_or_verify(ROUTE, f"{ROUTE}/{item['id']}", item) for item in reports))
    log.info("laudos: %d de %d praias", len(reports), cfg.beaches)


async def check(client: ApiClient, cfg: Config) -> bool:
    reports = generate(cfg)
    responses = await asyncio.gather(*(client.request("GET", f"{ROUTE}/{item['id']}") for item in reports))
    mismatched = [item["id"] for item, response in zip(reports, responses)
                  if response.status_code != 200 or any(response.json().get(k) != v for k, v in item.items())]
    passed = not mismatched
    print(f"{'OK    ' if passed else 'FALHA '} laudos consultáveis: {len(reports) - len(mismatched)}/{len(reports)}"
          + (f", divergentes: {mismatched}" if mismatched else ""))
    return passed
