"""Medições horárias de água dos pontos de coleta, via MQTT."""

import asyncio
import json
import logging
import random
import time
from datetime import UTC, datetime, timedelta

import httpx
import paho.mqtt.client as mqtt

from . import beaches
from .client import ApiClient
from .config import Config

log = logging.getLogger("sim.water_quality")
API_KEY = "sim-water"
HOURS = 8


def points(cfg: Config) -> list[dict]:
    return [point for beach in beaches.generate(cfg).beaches for point in beach.points]


def observed_hour(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def generate(cfg: Config, point: dict, hour: datetime) -> dict:
    hour = observed_hour(hour)
    rng = random.Random(f"{cfg.seed}:water:{point['id']}:{hour:%Y%m%d%H}")
    turbidity = rng.choices((rng.randint(2, 9), rng.randint(10, 24), rng.randint(25, 35)),
                            weights=(7, 2, 1))[0]
    salinity = rng.randint(30, 37)
    murky = min(1.0, turbidity / 35)
    return {"d": hour.strftime("%Y-%m-%dT%H:%M:%SZ"), "t": turbidity, "s": salinity,
            "w": round(rng.uniform(26.5, 29.5), 1),
            "h": round(rng.uniform(7.9, 8.3) - 0.3 * murky, 2),
            "o": round(rng.uniform(6.0, 7.5) - 1.5 * murky, 1)}


async def provision(cfg: Config, selected: list[dict]) -> None:
    if not cfg.tenant:
        raise ValueError("API_TENANT deve ser definido para provisionar medições no IoT Agent")
    headers = {"fiware-service": cfg.tenant, "fiware-servicepath": "/"}
    async with httpx.AsyncClient(base_url=cfg.iot_agent_url, headers=headers, timeout=30) as http:
        group = {"services": [{"apikey": API_KEY, "cbroker": "http://orion:1026",
                               "entity_type": "WaterQualityObserved", "resource": "/iot/json"}]}
        response = await http.post("/iot/services", json=group)
        if response.status_code not in (201, 409):
            raise RuntimeError(f"IoT Agent: grupo água: {response.status_code} {response.text}")
        for point in selected:
            device = {"devices": [{"device_id": point["id"], "apikey": API_KEY,
                                    "entity_name": f"urn:ngsi-ld:WaterQualityObserved:{point['id']}",
                                    "entity_type": "WaterQualityObserved", "transport": "MQTT",
                                    "attributes": [
                                        {"object_id": "d", "name": "dateObserved", "type": "DateTime"},
                                        {"object_id": "t", "name": "turbidity", "type": "Number"},
                                        {"object_id": "s", "name": "salinity", "type": "Number"},
                                        {"object_id": "w", "name": "temperature", "type": "Number"},
                                        {"object_id": "h", "name": "pH", "type": "Number"},
                                        {"object_id": "o", "name": "O2", "type": "Number"},
                                    ], "static_attributes": [
                                        {"name": "location", "type": "GeoProperty",
                                         "value": {"type": "Point", "coordinates": point["location"]}},
                                        {"name": "refPointOfInterest", "type": "Relationship",
                                         "value": f"urn:ngsi-ld:PointOfInterest:{point['id']}"},
                                        {"name": "dataOwner", "type": "Property", "value": "simulador-sondas"},
                                        {"name": "source", "type": "Property", "value": "simulador-sondas"},
                                    ]}]}
            response = await http.post("/iot/devices", json=device)
            if response.status_code == 409:
                current = device["devices"][0]
                response = await http.put(f"/iot/devices/{point['id']}",
                                          json={"attributes": current["attributes"],
                                                "static_attributes": current["static_attributes"]})
            if response.status_code not in (200, 201, 204):
                raise RuntimeError(f"IoT Agent: {point['id']}: {response.status_code} {response.text}")


def publish(cfg: Config, messages: list[tuple[str, dict]]) -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if cfg.mqtt_username:
        client.username_pw_set(cfg.mqtt_username, cfg.mqtt_password)
    client.connect(cfg.mqtt_host, cfg.mqtt_port, keepalive=60)
    client.loop_start()
    try:
        for point_id, body in messages:
            result = client.publish(f"/{API_KEY}/{point_id}/attrs", json.dumps(body, separators=(",", ":")), qos=1)
            result.wait_for_publish(timeout=30)
            if not result.is_published():
                raise RuntimeError(f"MQTT: publicação não confirmada para {point_id}")
            time.sleep(0.1)
    finally:
        client.disconnect()
        client.loop_stop()


async def seed(client: ApiClient, cfg: Config) -> None:
    selected = points(cfg)
    await provision(cfg, selected)
    end = observed_hour(datetime.now(UTC))
    messages = [(point["id"], generate(cfg, point, end - timedelta(hours=offset)))
                for offset in range(HOURS - 1, -1, -1) for point in selected]
    await asyncio.to_thread(publish, cfg, messages)
    log.info("água: %d medições para %d pontos", len(messages), len(selected))


async def check(client: ApiClient, cfg: Config) -> bool:
    selected = points(cfg)
    if not cfg.tenant:
        raise ValueError("API_TENANT deve ser definido para consultar o IoT Agent")
    headers = {"fiware-service": cfg.tenant, "fiware-servicepath": "/"}
    async with httpx.AsyncClient(base_url=cfg.iot_agent_url, headers=headers, timeout=30) as http:
        responses = await asyncio.gather(*(http.get(f"/iot/devices/{point['id']}") for point in selected))
    passed = all(response.status_code == 200 for response in responses)
    print(f"{'OK    ' if passed else 'FALHA '} pontos provisionados para água: "
          f"{sum(response.status_code == 200 for response in responses)}/{len(selected)}")
    return passed


class Runner:
    name = "water"

    def __init__(self, client: ApiClient, cfg: Config):
        self.client = client
        self.cfg = cfg
        self.selected = points(cfg)
        self.last_hour: datetime | None = None

    async def load(self) -> None:
        await provision(self.cfg, self.selected)

    async def tick(self) -> None:
        hour = observed_hour(datetime.now(UTC))
        if hour == self.last_hour:
            return
        await asyncio.to_thread(publish, self.cfg,
                                [(point["id"], generate(self.cfg, point, hour)) for point in self.selected])
        self.last_hour = hour
