"""Medições horárias de chuva enviadas ao IoT Agent por MQTT."""

import asyncio
import json
import logging
import math
import random
import time
from datetime import UTC, datetime, timedelta

import httpx
import paho.mqtt.client as mqtt

from . import beaches
from .client import ApiClient
from .config import Config

log = logging.getLogger("sim.rain")
API_KEY = "sim-rain"
HOURS = 96


def stations(cfg: Config) -> list[dict]:
    plan = beaches.generate(cfg)
    used = {beach.body["refWeatherStation"] for beach in plan.beaches}
    return [station for station in plan.stations if station["id"] in used]


def entity_id(station: dict) -> str:
    return f"urn:ngsi-ld:WeatherObserved:{station['id']}"


def observed_hour(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def generate(cfg: Config, station: dict, hour: datetime) -> dict:
    """Uma observação do intervalo (hour - 1h, hour], com hora UTC explícita."""
    hour = observed_hour(hour)
    rng = random.Random(f"{cfg.seed}:rain:{station['id']}:{hour:%Y%m%d%H}")
    # Episódios de chuva duram algumas horas; estações têm séries independentes.
    episode = random.Random(f"{cfg.seed}:rain:{station['id']}:{hour:%Y%m%d}:{hour.hour // 6}")
    wet = episode.random() < 0.30
    amount = round(rng.uniform(0.2, 9.0), 1) if wet and rng.random() < 0.75 else 0.0
    air = random.Random(f"{cfg.seed}:air:{station['id']}:{hour:%Y%m%d%H}")
    cycle = math.cos(2 * math.pi * ((hour.hour - 3) % 24 - 14) / 24)
    temperature = 27 + 3 * cycle - (1.5 if wet else 0) + air.uniform(-0.5, 0.5)
    humidity = 0.75 - 0.1 * cycle + (0.12 if wet else 0) + air.uniform(-0.03, 0.03)
    timestamp = hour.strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"p": amount, "d": timestamp, "i": 60, "a": round(temperature, 1),
            "u": round(min(0.98, max(0.4, humidity)), 2)}


async def provision(cfg: Config, selected: list[dict]) -> None:
    if not cfg.tenant:
        raise ValueError("API_TENANT deve ser definido para provisionar medições no IoT Agent")
    headers = {"fiware-service": cfg.tenant, "fiware-servicepath": "/"}
    async with httpx.AsyncClient(base_url=cfg.iot_agent_url, headers=headers, timeout=30) as http:
        group = {"services": [{"apikey": API_KEY, "cbroker": "http://orion:1026",
                               "entity_type": "WeatherObserved", "resource": "/iot/json"}]}
        response = await http.post("/iot/services", json=group)
        if response.status_code not in (201, 409):
            raise RuntimeError(f"IoT Agent: grupo: {response.status_code} {response.text}")
        for station in selected:
            device = {"devices": [{"device_id": station["id"], "apikey": API_KEY,
                                    "entity_name": entity_id(station), "entity_type": "WeatherObserved",
                                    "transport": "MQTT", "attributes": [
                                        {"object_id": "p", "name": "precipitation", "type": "Number"},
                                        {"object_id": "d", "name": "dateObserved", "type": "DateTime"},
                                        {"object_id": "i", "name": "precipitationIntervalMinutes", "type": "Number"},
                                        {"object_id": "a", "name": "temperature", "type": "Number"},
                                        {"object_id": "u", "name": "relativeHumidity", "type": "Number"},
                                    ], "static_attributes": [
                                        {"name": "location", "type": "GeoProperty",
                                         "value": {"type": "Point", "coordinates": station["location"]}},
                                        {"name": "refPointOfInterest", "type": "Relationship",
                                         "value": f"urn:ngsi-ld:PointOfInterest:{station['id']}"},
                                        {"name": "dataOwner", "type": "Property", "value": "simulador-chuva"},
                                        {"name": "source", "type": "Property", "value": "simulador-chuva"},
                                    ]}]}
            response = await http.post("/iot/devices", json=device)
            if response.status_code == 409:
                current = device["devices"][0]
                response = await http.put(f"/iot/devices/{station['id']}",
                                          json={"attributes": current["attributes"],
                                                "static_attributes": current["static_attributes"]})
            if response.status_code not in (200, 201, 204):
                raise RuntimeError(f"IoT Agent: {station['id']}: {response.status_code} {response.text}")


def publish(cfg: Config, messages: list[tuple[str, dict]]) -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if cfg.mqtt_username:
        client.username_pw_set(cfg.mqtt_username, cfg.mqtt_password)
    client.connect(cfg.mqtt_host, cfg.mqtt_port, keepalive=60)
    client.loop_start()
    try:
        for station_id, body in messages:
            topic = f"/{API_KEY}/{station_id}/attrs"
            result = client.publish(topic, json.dumps(body, separators=(",", ":")), qos=1)
            result.wait_for_publish(timeout=30)
            if not result.is_published():
                raise RuntimeError(f"MQTT: publicação não confirmada para {station_id}")
            time.sleep(0.1)
    finally:
        client.disconnect()
        client.loop_stop()


async def seed(client: ApiClient, cfg: Config) -> None:
    selected = stations(cfg)
    await provision(cfg, selected)
    end = observed_hour(datetime.now(UTC))
    messages = [(station["id"], generate(cfg, station, end - timedelta(hours=offset)))
                for offset in range(HOURS - 1, -1, -1) for station in selected]
    await asyncio.to_thread(publish, cfg, messages)
    log.info("chuva: %d medições horárias para %d estações", len(messages), len(selected))


async def check(client: ApiClient, cfg: Config) -> bool:
    selected = stations(cfg)
    if not cfg.tenant:
        raise ValueError("API_TENANT deve ser definido para consultar o IoT Agent")
    headers = {"fiware-service": cfg.tenant, "fiware-servicepath": "/"}
    async with httpx.AsyncClient(base_url=cfg.iot_agent_url, headers=headers, timeout=30) as http:
        responses = await asyncio.gather(*(http.get(f"/iot/devices/{station['id']}") for station in selected))
    passed = all(response.status_code == 200 for response in responses)
    print(f"{'OK    ' if passed else 'FALHA '} estações provisionadas para chuva: "
          f"{sum(response.status_code == 200 for response in responses)}/{len(selected)}")
    return passed


class Runner:
    name = "rain"

    def __init__(self, client: ApiClient, cfg: Config):
        self.client = client
        self.cfg = cfg
        self.selected = stations(cfg)
        self.last_hour: datetime | None = None

    async def load(self) -> None:
        await provision(self.cfg, self.selected)

    async def tick(self) -> None:
        hour = observed_hour(datetime.now(UTC))
        if hour == self.last_hour:
            return
        await asyncio.to_thread(publish, self.cfg,
                                [(station["id"], generate(self.cfg, station, hour)) for station in self.selected])
        self.last_hour = hour
