from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from sim import beaches, rain
from sim.config import Config

CFG = Config(api_url="http://api", seed="teste", start_date=date(2026, 11, 14),
             concurrency=1, interval=1, hotels=12, nights=60)


def test_all_beaches_have_a_station_with_rain():
    plan = beaches.generate(CFG)
    assert {beach.body["refWeatherStation"] for beach in plan.beaches} == {
        station["id"] for station in rain.stations(CFG)
    }
    assert rain.stations(replace(CFG, beaches=0)) == []


def test_hourly_measurement_has_time_and_station_metadata():
    station = rain.stations(CFG)[0]
    hour = datetime(2026, 11, 14, 12, 37, tzinfo=UTC)
    measurement = rain.generate(CFG, station, hour)
    assert measurement["d"] == "2026-11-14T12:00:00Z"
    assert measurement["i"] == 60
    assert isinstance(measurement["p"], float) and measurement["p"] >= 0
    assert 22 <= measurement["a"] <= 31 and 0.4 <= measurement["u"] <= 0.98


def test_air_temperature_follows_the_day():
    station = rain.stations(CFG)[0]
    day = [rain.generate(CFG, station, datetime(2026, 11, 14, h, tzinfo=UTC))["a"] for h in range(24)]
    assert day[17] > day[7]


def test_series_is_reproducible_and_has_dry_and_wet_hours():
    station = rain.stations(CFG)[0]
    end = datetime(2026, 11, 14, 12, tzinfo=UTC)
    hours = [end - timedelta(hours=offset) for offset in range(rain.HOURS - 1, -1, -1)]
    values = [rain.generate(CFG, station, hour)["p"] for hour in hours]
    assert values == [rain.generate(CFG, station, hour)["p"] for hour in hours]
    assert 0 in values and any(value > 0 for value in values)
    assert values != [rain.generate(replace(CFG, seed="outra"), station, hour)["p"]
                      for hour in hours]
    assert len({rain.generate(CFG, station, hour)["d"] for hour in hours}) == rain.HOURS
