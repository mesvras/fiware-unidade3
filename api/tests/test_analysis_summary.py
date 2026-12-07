from app.analysis import summarize


def water(day: int, hour: int, turbidity: float, salinity: float | None = 30):
    at = f"2026-11-{day:02d}T{hour:02d}:00:00Z"
    row = {"id": f"WaterQualityObserved:p1:{at}", "time": at,
           "type": "WaterQualityObserved", "turbidity": turbidity}
    if salinity is not None:
        row["salinity"] = salinity
    return row


def test_trend_uses_observation_times_and_available_values():
    rows = [water(3, 12, 12), water(1, 12, 4), water(2, 12, 8, None)]
    summary = summarize(rows)["WaterQualityObserved"]
    turbidity = summary["metrics"]["turbidity"]
    assert turbidity["trend"]["direction"] == "increasing"
    assert turbidity["trend"]["slopePerDay"] == 4.0
    assert turbidity["trend"]["firstEvidenceId"] == rows[1]["id"]
    assert turbidity["trend"]["lastEvidenceId"] == rows[0]["id"]
    assert summary["metrics"]["salinity"]["count"] == 2
    assert summary["metrics"]["salinity"]["trend"]["direction"] == "insufficient"
    assert summary["missingMetricCounts"] == {"salinity": 1}


def test_isolated_spike_is_not_reported_as_increasing_trend():
    rows = [water(1, 12, 2), water(2, 12, 2), water(3, 12, 25), water(4, 12, 2)]
    trend = summarize(rows)["WaterQualityObserved"]["metrics"]["turbidity"]["trend"]
    assert trend["direction"] == "mixed"
    symmetric = [water(1, 12, 2), water(2, 12, 25), water(3, 12, 2)]
    assert summarize(symmetric)["WaterQualityObserved"]["metrics"]["turbidity"]["trend"][
        "direction"] == "mixed"


def test_coverage_reports_only_large_internal_gaps_and_bounds_examples():
    rows = [water(1, hour, hour) for hour in (0, 1, 4, 7, 10, 13, 16, 19, 22)]
    coverage = summarize(rows)["WaterQualityObserved"]["coverage"]
    assert coverage["expectedCadenceMinutes"] == 60
    assert coverage["gapThresholdMinutes"] == 90
    assert coverage["gapCount"] == 7
    assert coverage["largestGapMinutes"] == 180
    assert len(coverage["gaps"]) == 5
    assert coverage["gapsTruncated"] is True
    assert coverage["firstObserved"] == rows[0]["time"]
    assert coverage["lastObserved"] == rows[-1]["time"]
    assert summarize(rows, {"WaterQualityObserved": 120, "WeatherObserved": 60})[
        "WaterQualityObserved"]["coverage"]["gapCount"] == 0


def test_no_measurements_does_not_infer_outage():
    summary = summarize([])
    for item in summary.values():
        assert item["count"] == 0
        assert item["metrics"] == {}
        assert item["missingMetricCounts"] == {}
        assert item["coverage"]["gapCount"] == 0
        assert item["coverage"]["firstObserved"] is None


def test_weather_summary_uses_its_own_cadence():
    rows = []
    for hour, amount in ((0, 1), (1, 3), (4, 5)):
        at = f"2026-11-01T{hour:02d}:00:00Z"
        rows.append({"id": f"WeatherObserved:s1:{at}", "time": at,
                     "type": "WeatherObserved", "precipitation": amount,
                     "precipitationIntervalMinutes": 60})
    weather = summarize(rows, {"WaterQualityObserved": 60, "WeatherObserved": 90})["WeatherObserved"]
    assert weather["metrics"]["precipitation"]["trend"]["direction"] == "increasing"
    assert "trend" not in weather["metrics"]["precipitationIntervalMinutes"]
    assert weather["coverage"]["expectedCadenceMinutes"] == 90
    assert weather["coverage"]["gapCount"] == 1
    assert weather["coverage"]["gaps"][0]["beforeEvidenceId"] == rows[1]["id"]
