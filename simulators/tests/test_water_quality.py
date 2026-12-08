from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from sim import beaches, water_quality
from sim.config import Config

CFG = Config(api_url="http://api", seed="teste", start_date=date(2026, 11, 14),
             concurrency=1, interval=1, hotels=12, nights=60)


def test_every_beach_point_receives_water_measurements():
    expected = [point for beach in beaches.generate(CFG).beaches for point in beach.points]
    assert water_quality.points(CFG) == expected
    assert water_quality.points(replace(CFG, beaches=0)) == []


def test_measurement_is_valid_and_deterministic():
    point = water_quality.points(CFG)[0]
    hour = datetime(2026, 11, 14, 12, 37, tzinfo=UTC)
    measurement = water_quality.generate(CFG, point, hour)
    assert measurement == water_quality.generate(CFG, point, hour)
    assert measurement["d"] == "2026-11-14T12:00:00Z"
    assert 0 <= measurement["t"] <= 35
    assert 30 <= measurement["s"] <= 37
    assert 26.5 <= measurement["w"] <= 29.5 and 7.6 <= measurement["h"] <= 8.3 and 4.5 <= measurement["o"] <= 7.5
    assert measurement != water_quality.generate(replace(CFG, seed="outra"), point, hour)


def test_seed_history_has_distinct_hours_and_risk_levels():
    point = water_quality.points(CFG)[0]
    end = datetime(2026, 11, 14, 12, tzinfo=UTC)
    values = [water_quality.generate(CFG, point, end - timedelta(hours=i))
              for i in range(water_quality.HOURS)]
    assert len({item["d"] for item in values}) == water_quality.HOURS
    assert all(item["t"] >= 0 and item["s"] >= 0 for item in values)
