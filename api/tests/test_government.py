from datetime import datetime, timezone

import pytest

from app.areas import AREAS, area_of
from app.convert import to_ngsi
from app.errors import ApiError
from app.routers.government import check_area, event_rows, hotel_rows, restaurant_rows, window

START = datetime(2026, 12, 10, tzinfo=timezone.utc)
END = datetime(2026, 12, 12, tzinfo=timezone.utc)


def test_area_catalog_assigns_points_and_rejects_unknown_zone():
    for area in AREAS:
        entity = to_ngsi("Hotel", {"id": area["key"], "location": area["center"]})
        assert area_of(entity) == area["key"]
    assert area_of(to_ngsi("Hotel", {"id": "outside", "location": [-34.0, -4.0]})) is None
    assert check_area("all") is None
    with pytest.raises(ApiError):
        check_area("unknown")


def test_hotel_aggregation_uses_only_reported_room_types_and_nights():
    hotel = to_ngsi("Hotel", {"id": "h", "name": "Hotel A", "location": AREAS[0]["center"]})
    room1 = to_ngsi("RoomType", {"id": "h:standard", "refHotel": "h", "totalUnits": 10})
    room2 = to_ngsi("RoomType", {"id": "h:family", "refHotel": "h", "totalUnits": 4})
    available = to_ngsi("RoomAvailability", {"id": "h:standard:20261210", "refHotel": "h",
                                                "refRoomType": "h:standard", "stayDate": "2026-12-10", "availableUnits": 3})
    outside = to_ngsi("RoomAvailability", {"id": "h:standard:20261213", "refHotel": "h",
                                              "refRoomType": "h:standard", "stayDate": "2026-12-13", "availableUnits": 1})
    data = hotel_rows([hotel], [room1, room2], [available, outside], "orla-sul", START, END)
    assert len(data["byHotel"]) == 1
    assert data["byHotel"][0]["totalUnits"] == 10
    assert data["byHotel"][0]["estimatedOccupiedUnits"] == 7
    assert data["daily"][0]["estimatedOccupancyPct"] == 70.0
    assert hotel_rows([hotel], [room1], [available], "orla-norte", START, END) == {"daily": [], "byHotel": []}


def test_restaurants_show_only_current_valid_occupancy():
    restaurant = to_ngsi("PointOfInterest", {"id": "r", "name": "R", "category": ["restaurant"],
                                                    "location": AREAS[0]["center"], "capacity": 20,
                                                    "occupancy": 5, "availabilityLevel": "available"})
    bar = to_ngsi("PointOfInterest", {"id": "b", "name": "B", "category": ["bar"],
                                             "location": AREAS[0]["center"], "capacity": 20, "occupancy": 5})
    rows = restaurant_rows([restaurant, bar], "orla-sul")
    assert len(rows) == 1
    assert rows[0]["occupancyPct"] == 25.0
    assert rows[0]["availabilityLevel"] == "available"


def test_event_agenda_uses_overlap_and_excludes_cancelled_and_restrictions():
    def event(id_, status="scheduled", category="concert", start="2026-12-09T23:00:00Z",
              end="2026-12-10T02:00:00Z"):
        return to_ngsi("Event", {"id": id_, "name": id_, "location": AREAS[0]["center"],
                                 "startDate": start, "endDate": end, "category": [category],
                                 "eventStatus": [status]})
    rows = event_rows([event("overlap"), event("cancelled", status="cancelled"),
                       event("restriction", category="bathingRestriction"),
                       event("outside", start="2026-12-12T01:00:00Z", end="2026-12-12T03:00:00Z")],
                      "orla-sul", START, END)
    assert [row["event"] for row in rows] == ["overlap"]


def test_invalid_period_is_rejected():
    with pytest.raises(ApiError):
        window(2000, 1000)
