import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.convert import to_ngsi, urn, value
from app.routers.bathing_status import calculate, rainfall, risk, timestamp


NOW = datetime(2026, 11, 28, 12, 30, tzinfo=timezone.utc)
BEACH = to_ngsi("Beach", {"id": "status-teste", "refWeatherStation": "estacao-teste", "dataOwner": "owner"})
POINT = to_ngsi("PointOfInterest", {"id": "ponto-teste", "refBeach": "status-teste",
                                    "category": ["bathingSamplingPoint"]})
POINT2 = to_ngsi("PointOfInterest", {"id": "ponto-dois", "refBeach": "status-teste",
                                     "category": ["bathingSamplingPoint"]})


def observation(hours_ago: float, turbidity: float) -> dict:
    return {"dateObserved": timestamp(NOW - timedelta(hours=hours_ago)),
            "turbidity": turbidity, "salinity": 34}


def report(id_: str, start: int, result: str) -> dict:
    return to_ngsi("BathingReport", {"id": f"status-teste:{id_}", "refBeach": "status-teste", "result": result,
                                     "collectionDate": timestamp(NOW - timedelta(hours=start + 1)),
                                     "validFrom": timestamp(NOW - timedelta(hours=start)),
                                     "validUntil": timestamp(NOW + timedelta(hours=2))})


def rain_rows(amounts=None, hours=72) -> list[dict]:
    amounts = amounts or {}
    return [{"dateObserved": timestamp(NOW.replace(minute=0) - timedelta(hours=i)),
             "precipitation": amounts.get(i, 0), "precipitationIntervalMinutes": 60}
            for i in range(hours)]


class FakeOrion:
    def __init__(self, reports=()):
        self.reports = list(reports)

    async def query(self, params):
        return {"BathingReport": self.reports, "PointOfInterest": [POINT, POINT2]}[params["type"]]


class FakeQuantumLeap:
    def __init__(self, rows, observations):
        self.rows = rows
        self.observations = observations
        self.calls = []

    async def rain(self, station_id):
        self.calls.append(station_id)
        return self.rows

    async def water(self, point_id):
        self.calls.append(point_id)
        return self.observations.get(point_id, [])


def result(reports=(), observations=(), rows=None):
    water = observations if isinstance(observations, dict) else {"ponto-teste": list(observations)}
    ql = FakeQuantumLeap(rain_rows() if rows is None else rows, water)
    status = asyncio.run(calculate(FakeOrion(reports), ql, BEACH, NOW))
    return status, ql


def test_newest_active_report_wins_without_querying_rain():
    status, ql = result([report("older", 10, "proper"), report("newer", 2, "improper")])
    assert value(status, "basis") == "report"
    assert value(status, "status") == "improper"
    assert status["refBathingReport"]["object"] == urn("BathingReport", "status-teste:newer")
    assert ql.calls == []


def test_dashboard_source_date_tracks_winning_report_or_used_water_reading():
    source = {}
    winner = report("winner", 2, "proper")
    status = asyncio.run(calculate(FakeOrion([winner]), FakeQuantumLeap([], {}), BEACH, NOW, source))
    assert value(status, "basis") == "report"
    assert source["observedAt"] == value(winner, "collectionDate")
    assert "observedAt" not in status

    source = {}
    water = {"ponto-teste": [observation(5, 25)], "ponto-dois": [observation(1, 2)]}
    status = asyncio.run(calculate(FakeOrion(), FakeQuantumLeap(rain_rows(), water), BEACH, NOW, source))
    assert value(status, "basis") == "estimate"
    assert source["observedAt"] == observation(1, 2)["dateObserved"]
    assert "observedAt" not in status


@pytest.mark.parametrize("turbidity,amounts,expected", [
    (9.9, {}, ("low", "indeterminate")),
    (10, {}, ("moderate", "alert")),
    (25, {}, ("high", "alert")),
    (1, {1: 10}, ("moderate", "alert")),
    (1, {1: 30}, ("high", "alert")),
    (1, {i: 1 for i in range(30)}, ("moderate", "alert")),
    (1, {i: 1 for i in range(60)}, ("high", "alert")),
])
def test_estimate_thresholds(turbidity, amounts, expected):
    status, ql = result(observations=[observation(1, turbidity)], rows=rain_rows(amounts))
    assert (value(status, "estimatedRiskLevel"), value(status, "status")) == expected
    assert value(status, "basis") == "estimate"
    assert ql.calls == ["ponto-teste", "ponto-dois", "estacao-teste"]
    assert value(status, "rainfall24h") == sum(amounts.get(i, 0) for i in range(23)) + amounts.get(23, 0) / 2


def test_insufficient_water_or_rain_returns_none():
    for observations, rows in (([], rain_rows()), ([observation(7, 30)], rain_rows()),
                               ([observation(1, 30)], rain_rows(hours=10)),
                               ([observation(1, 30)], rain_rows({0: 40}, hours=24)[3:])):
        status, _ = result(observations=observations, rows=rows)
        assert value(status, "basis") == "none"
        assert value(status, "status") == "indeterminate"


def test_rain_history_deduplicates_and_ignores_ingestion_time():
    rows = rain_rows({1: 3})
    rows.append(dict(rows[1]))
    amount, coverage, latest = rainfall(rows, NOW, 24)
    assert amount == 3
    assert coverage >= 0.8
    assert latest == NOW.replace(minute=0)


def test_incomplete_72h_window_does_not_infer_zero():
    status, _ = result(observations=[observation(1, 1)], rows=rain_rows(hours=24))
    assert value(status, "basis") == "estimate"
    assert "rainfall72h" not in status


def test_estimate_uses_most_recent_measurement_across_points():
    status, _ = result(observations={"ponto-teste": [observation(5, 25)],
                                      "ponto-dois": [observation(1, 2)]})
    assert value(status, "estimatedRiskLevel") == "low"
    assert value(status, "validUntil") == timestamp(NOW + timedelta(hours=2))


def test_estimate_uses_latest_history_for_one_point():
    status, _ = result(observations=[observation(1, 1), observation(2, 25)])
    assert value(status, "estimatedRiskLevel") == "low"


def test_invalid_latest_reading_does_not_reuse_older_one():
    bad = {**observation(1, 1), "salinity": None}
    status, ql = result(observations=[observation(2, 25), bad])
    assert value(status, "basis") == "none"
    assert ql.calls == ["ponto-teste", "ponto-dois"]


def test_policy_thresholds():
    assert risk(9.9, 9.9, 19.9) == "low"
    assert risk(9.9, 9.9, 20) == "moderate"
    assert risk(9.9, 9.9, 50) == "high"
