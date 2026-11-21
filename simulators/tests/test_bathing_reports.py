import asyncio
import re
from dataclasses import replace
from datetime import date

import httpx
import pytest

from sim import bathing_reports, beaches
from sim.client import ApiClient
from sim.config import Config

CFG = Config(api_url="http://api", seed="teste", start_date=date(2026, 11, 14), concurrency=1, interval=1, hotels=12, nights=60)
UTC_TEXT = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


@pytest.fixture(scope="module")
def reports():
    return bathing_reports.generate(CFG)


def test_reports_cover_only_some_beaches(reports):
    plan = beaches.generate(CFG)
    assert len(reports) == 3 < len(plan.beaches)
    assert {r["refBeach"] for r in reports} == {b.id for b in plan.beaches[::2]}
    assert all(r["refPointOfInterest"] in {p["id"] for b in plan.beaches if b.id == r["refBeach"] for p in b.points}
               for r in reports)


def test_generation_is_reproducible_and_independent_of_volume(reports):
    assert reports == bathing_reports.generate(CFG)
    assert reports != bathing_reports.generate(replace(CFG, seed="outra"))
    assert reports == bathing_reports.generate(replace(CFG, beaches=8))[:len(reports)]
    assert len(bathing_reports.generate(replace(CFG, beaches=1))) == 0


def test_reports_follow_model_rules(reports):
    assert len({r["id"] for r in reports}) == len(reports)
    for r in reports:
        assert r["id"].startswith(r["refBeach"] + ":sim-laudo-")
        assert r["result"] in {"proper", "improper"}
        assert all(UTC_TEXT.fullmatch(r[k]) for k in ("collectionDate", "validFrom", "validUntil"))
        assert r["collectionDate"] <= r["validFrom"] < r["validUntil"]
        assert r["issuingAuthority"] and r["reportNumber"]
        assert r["escherichiaColi"] >= 0 and r["enterococci"] >= 0


def test_seed_accepts_identical_conflict_and_check_reads_reports():
    generated = bathing_reports.generate(replace(CFG, beaches=2, reports=1))
    report = generated[0]
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(409 if request.method == "POST" else 200, json={**report, "dataOwner": "dev-owner"})

    async def scenario():
        async with ApiClient("http://api", transport=httpx.MockTransport(handler)) as client:
            cfg = replace(CFG, beaches=2, reports=1)
            await bathing_reports.seed(client, cfg)
            assert await bathing_reports.check(client, cfg)
            assert client.failures == 0

    asyncio.run(scenario())
    assert calls == [("POST", bathing_reports.ROUTE), ("GET", f"{bathing_reports.ROUTE}/{report['id']}"),
                     ("GET", f"{bathing_reports.ROUTE}/{report['id']}")]
