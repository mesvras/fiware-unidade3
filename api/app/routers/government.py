"""Leituras tabulares para o dashboard local do governo."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from .. import query
from ..areas import AREAS, AREA_KEYS, area_of, coordinates
from ..convert import value
from ..deps import get_orion, get_quantumleap
from ..errors import ApiError
from ..orion import Orion
from ..quantumleap import QuantumLeap
from .bathing_status import calculate

router = APIRouter(prefix="/internal/government", tags=["Painel do governo"])
LOCAL = ZoneInfo("America/Fortaleza")
Area = Annotated[str | None, Query(description="Chave da zona; omita ou use all para todas")]


def check_area(area: str | None) -> str | None:
    if area in (None, "all"):
        return None
    if area not in AREA_KEYS:
        raise ApiError(400, "area: zona desconhecida")
    return area


def in_area(entity: dict, area: str | None) -> bool:
    return area is None or area_of(entity) == area


def window(from_ms: int | None, to_ms: int | None) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    try:
        start = datetime.fromtimestamp(from_ms / 1000, timezone.utc) if from_ms is not None else now
        end = datetime.fromtimestamp(to_ms / 1000, timezone.utc) if to_ms is not None else now + timedelta(days=30)
    except (OverflowError, OSError, ValueError):
        raise ApiError(400, "fromMs/toMs: timestamp inválido")
    if end <= start:
        raise ApiError(400, "toMs deve ser posterior a fromMs")
    return start, end


async def all_entities(orion: Orion, kind: str, terms: list[str] | None = None) -> list[dict]:
    found = []
    for offset in range(0, 1_000_000, 1000):
        page = await orion.query(query.params(kind, terms or [], 1000, offset))
        found.extend(page)
        if len(page) < 1000:
            break
    return found


def hotel_rows(hotels: list[dict], rooms: list[dict], availabilities: list[dict], area: str | None,
               start: datetime, end: datetime) -> dict:
    selected = {hotel["id"]: hotel for hotel in hotels if in_area(hotel, area)}
    totals = {room["id"]: value(room, "totalUnits") for room in rooms
              if room.get("refHotel", {}).get("object") in selected}
    from_day, to_day = start.astimezone(LOCAL).date(), end.astimezone(LOCAL).date()
    grouped = defaultdict(lambda: [0, 0])
    for item in availabilities:
        hotel_id = item.get("refHotel", {}).get("object")
        room_id = item.get("refRoomType", {}).get("object")
        try:
            day = date.fromisoformat(value(item, "stayDate"))
        except (TypeError, ValueError):
            continue
        if hotel_id not in selected or room_id not in totals or not from_day <= day <= to_day:
            continue
        total, available = totals[room_id], value(item, "availableUnits")
        if not isinstance(total, int) or not isinstance(available, int) or not 0 <= available <= total:
            continue
        numbers = grouped[(hotel_id, day.isoformat())]
        numbers[0] += total
        numbers[1] += available

    by_hotel = []
    daily = defaultdict(lambda: [0, 0])
    for (hotel_id, day), (total, available) in sorted(grouped.items(), key=lambda pair: (pair[0][1], pair[0][0])):
        occupied = total - available
        daily[day][0] += total
        daily[day][1] += available
        by_hotel.append({"time": f"{day}T12:00:00-03:00", "stayDate": day,
                         "hotel": value(selected[hotel_id], "name"), "area": area_of(selected[hotel_id]),
                         "totalUnits": total, "availableUnits": available, "estimatedOccupiedUnits": occupied,
                         "estimatedOccupancyPct": round(100 * occupied / total, 1)})
    summary = [{"time": f"{day}T12:00:00-03:00", "stayDate": day, "totalUnits": total,
                "availableUnits": available, "estimatedOccupiedUnits": total - available,
                "estimatedOccupancyPct": round(100 * (total - available) / total, 1)}
               for day, (total, available) in sorted(daily.items())]
    return {"daily": summary, "byHotel": by_hotel}


def restaurant_rows(entities: list[dict], area: str | None) -> list[dict]:
    rows = []
    for entity in entities:
        if "restaurant" not in (value(entity, "category") or []) or not in_area(entity, area):
            continue
        capacity, occupancy = value(entity, "capacity"), value(entity, "occupancy")
        if not isinstance(capacity, int) or not isinstance(occupancy, int) or capacity <= 0:
            continue
        rows.append({"restaurant": value(entity, "name"), "area": area_of(entity),
                     "capacity": capacity, "occupancy": occupancy,
                     "occupancyPct": round(100 * occupancy / capacity, 1),
                     "availabilityLevel": value(entity, "availabilityLevel"),
                     "observedAt": entity.get("occupancy", {}).get("observedAt")})
    return sorted(rows, key=lambda row: row["restaurant"] or "")


def event_rows(entities: list[dict], area: str | None, start: datetime, end: datetime) -> list[dict]:
    rows = []
    for entity in entities:
        categories = value(entity, "category") or []
        statuses = value(entity, "eventStatus") or []
        if ("bathingRestriction" in categories or "cancelled" in statuses or not in_area(entity, area)):
            continue
        try:
            begins = datetime.fromisoformat(value(entity, "startDate").replace("Z", "+00:00"))
            finishes = datetime.fromisoformat(value(entity, "endDate").replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            continue
        if begins >= end or finishes <= start:
            continue
        rows.append({"event": value(entity, "name"), "startDate": begins.isoformat(),
                     "endDate": finishes.isoformat(), "area": area_of(entity),
                     "category": ", ".join(categories), "eventStatus": ", ".join(statuses)})
    return sorted(rows, key=lambda row: (row["startDate"], row["event"] or ""))


@router.get("/areas")
async def areas():
    return [{"key": "all", "name": "Todas"}, *({"key": a["key"], "name": a["name"]} for a in AREAS)]


@router.get("/hotels")
async def hotels(area: Area = None, fromMs: int | None = None, toMs: int | None = None,
                 orion: Orion = Depends(get_orion)):
    selected, (start, end) = check_area(area), window(fromMs, toMs)
    from_day, to_day = start.astimezone(LOCAL).date(), end.astimezone(LOCAL).date() + timedelta(days=1)
    hotel_list = await all_entities(orion, "Hotel")
    room_list = await all_entities(orion, "RoomType")
    availability = await all_entities(orion, "RoomAvailability",
                                      query.date_range("stayDate", from_day.isoformat(), to_day.isoformat()))
    return hotel_rows(hotel_list, room_list, availability, selected, start, end)


@router.get("/restaurants")
async def restaurants(area: Area = None, orion: Orion = Depends(get_orion)):
    return restaurant_rows(await all_entities(orion, "PointOfInterest", [query.eq("category", "restaurant")]),
                           check_area(area))


@router.get("/events")
async def events(area: Area = None, fromMs: int | None = None, toMs: int | None = None,
                 orion: Orion = Depends(get_orion)):
    selected, (start, end) = check_area(area), window(fromMs, toMs)
    return event_rows(await all_entities(orion, "Event"), selected, start, end)


@router.get("/bathing")
async def bathing(area: Area = None, orion: Orion = Depends(get_orion),
                  quantumleap: QuantumLeap = Depends(get_quantumleap)):
    selected = check_area(area)
    now = datetime.now(timezone.utc)
    rows = []
    for beach in await all_entities(orion, "Beach"):
        if not in_area(beach, selected):
            continue
        point = coordinates(beach)
        if point is None:
            continue
        source = {}
        status = await calculate(orion, quantumleap, beach, now, source)
        rows.append({"beach": value(beach, "name"), "area": area_of(beach),
                     "longitude": point[0], "latitude": point[1],
                     "status": value(status, "status"), "basis": value(status, "basis"),
                     "statusCode": {"proper": 0, "alert": 1, "improper": 2}.get(value(status, "status"), 3),
                     "lastObservation": source.get("observedAt"),
                     "estimatedRiskLevel": value(status, "estimatedRiskLevel")})
    return sorted(rows, key=lambda row: row["beach"] or "")
