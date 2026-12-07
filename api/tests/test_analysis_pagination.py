import asyncio

import httpx
import pytest

from app import analysis
from app.config import Settings
from app.errors import ApiError
from app.quantumleap import QuantumLeap


def run(coro):
    return asyncio.run(coro)


class PagedHistory:
    def __init__(self, rows):
        self.rows = rows
        self.requests = []

    async def water(self, point_id, *, limit=10000, offset=0):
        self.requests.append((point_id, limit, offset))
        return self.rows[offset:offset + limit]


def test_analysis_reads_beyond_old_10000_row_limit():
    old = {"dateObserved": "2026-01-01T12:00:00Z", "turbidity": 1, "salinity": 30}
    wanted = {"dateObserved": "2026-11-02T12:00:00Z", "turbidity": 8, "salinity": 25}
    history = PagedHistory([old] * 10_000 + [wanted])
    rows = run(analysis.fetch_interval(history, "WaterQualityObserved", "p1",
                                       analysis.instant("2026-11-01T00:00:00Z"),
                                       analysis.instant("2026-11-03T00:00:00Z"), 10))
    assert [row["turbidity"] for row in rows] == [8]
    assert history.requests[0] == ("p1", 500, 0)
    assert history.requests[-1] == ("p1", 500, 10_001)


def test_scan_limit_rejects_incomplete_history(monkeypatch):
    monkeypatch.setattr(analysis, "MAX_SCANNED_PER_SOURCE", 500)
    old = {"dateObserved": "2026-01-01T12:00:00Z", "turbidity": 1, "salinity": 30}
    history = PagedHistory([old] * 501)
    with pytest.raises(ApiError) as exc:
        run(analysis.fetch_interval(history, "WaterQualityObserved", "p1",
                                    analysis.instant("2026-11-01T00:00:00Z"),
                                    analysis.instant("2026-11-03T00:00:00Z"), 10))
    assert exc.value.status == 422


def test_pagination_continues_when_server_clamps_page_size():
    class ClampedHistory(PagedHistory):
        async def water(self, point_id, *, limit=10000, offset=0):
            return await super().water(point_id, limit=min(limit, 2), offset=offset)

    rows = [{"dateObserved": f"2026-11-0{i}T12:00:00Z", "turbidity": i, "salinity": 30}
            for i in range(1, 6)]
    history = ClampedHistory(rows)
    selected = run(analysis.fetch_interval(history, "WaterQualityObserved", "p1",
                                           analysis.instant("2026-11-01T00:00:00Z"),
                                           analysis.instant("2026-11-06T00:00:00Z"), 10))
    assert len(selected) == 5
    assert [request[2] for request in history.requests] == [0, 2, 4, 5]


def test_duplicate_timestamp_with_conflicting_values_is_rejected():
    first = {"dateObserved": "2026-11-02T12:00:00Z", "turbidity": 8, "salinity": 25}
    second = {**first, "turbidity": 9}
    history = PagedHistory([first, second])
    with pytest.raises(ApiError) as exc:
        run(analysis.fetch_interval(history, "WaterQualityObserved", "p1",
                                    analysis.instant("2026-11-01T00:00:00Z"),
                                    analysis.instant("2026-11-03T00:00:00Z"), 10))
    assert exc.value.status == 502


def test_quantumleap_offsets_and_column_alignment():
    calls = []

    def respond(request):
        calls.append(dict(request.url.params))
        if request.url.params["offset"] == "0":
            values = [1, 2]
        else:
            values = [3]
        return httpx.Response(200, json={"attributes": [
            {"attrName": "dateObserved", "values": ["2026-11-01T00:00:00Z"] * len(values)},
            {"attrName": "turbidity", "values": values},
            {"attrName": "salinity", "values": [30] * len(values)},
        ]})

    ql = QuantumLeap(Settings(auth_enabled=False))
    run(ql.close())
    ql.client = httpx.AsyncClient(base_url="http://quantumleap:8668", transport=httpx.MockTransport(respond))
    try:
        assert [r["turbidity"] for r in run(ql.water("p1", limit=2, offset=0))] == [1, 2]
        assert [r["turbidity"] for r in run(ql.water("p1", limit=2, offset=2))] == [3]
        assert calls == [{"limit": "2", "offset": "0"}, {"limit": "2", "offset": "2"}]
    finally:
        run(ql.close())


def test_quantumleap_rejects_misaligned_columns():
    def respond(_):
        return httpx.Response(200, json={"attributes": [
            {"attrName": "dateObserved", "values": ["2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z"]},
            {"attrName": "turbidity", "values": [1]},
            {"attrName": "salinity", "values": [30, 31]},
        ]})

    ql = QuantumLeap(Settings(auth_enabled=False))
    run(ql.close())
    ql.client = httpx.AsyncClient(base_url="http://quantumleap:8668", transport=httpx.MockTransport(respond))
    try:
        with pytest.raises(ApiError) as exc:
            run(ql.water("p1", limit=2))
        assert exc.value.status == 502
    finally:
        run(ql.close())


def test_quantumleap_rejects_misaligned_time_indexes():
    def respond(_):
        return httpx.Response(200, json={"attributes": [
            {"attrName": "dateObserved", "index": ["t1"], "values": ["2026-11-01T00:00:00Z"]},
            {"attrName": "turbidity", "index": ["t2"], "values": [1]},
            {"attrName": "salinity", "index": ["t1"], "values": [30]},
        ]})

    ql = QuantumLeap(Settings(auth_enabled=False))
    run(ql.close())
    ql.client = httpx.AsyncClient(base_url="http://quantumleap:8668", transport=httpx.MockTransport(respond))
    try:
        with pytest.raises(ApiError) as exc:
            run(ql.water("p1", limit=2))
        assert exc.value.status == 502
    finally:
        run(ql.close())
