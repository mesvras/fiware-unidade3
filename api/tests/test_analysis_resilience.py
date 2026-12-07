import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.analysis_llm import analyze, retry_delay
from app.analysis_runtime import AnalysisLimitExceeded, AnalysisRuntime
from app.auth import Principal, authenticate
from app.convert import to_ngsi
from app.deps import get_orion, get_quantumleap
from app.errors import ApiError
from app.main import app
from app.routers import analysis as analysis_router
from tests.test_analysis_unit import OrionStub, QuantumLeapStub


def run(coro):
    return asyncio.run(coro)


def test_rate_and_concurrency_limits_release_slots():
    clock = [100.0]
    runtime = AnalysisRuntime(2, 1, clock=lambda: clock[0])

    async def exercise():
        async with runtime.slot():
            with pytest.raises(AnalysisLimitExceeded) as busy:
                async with runtime.slot():
                    pass
            assert busy.value.status == 429
            assert busy.value.outcome == "busy"
            assert busy.value.headers == {"Retry-After": "1"}
        async with runtime.slot():
            pass
        with pytest.raises(AnalysisLimitExceeded) as limited:
            async with runtime.slot():
                pass
        assert limited.value.status == 429
        assert limited.value.outcome == "rate_limited"
        assert limited.value.headers == {"Retry-After": "60"}
        clock[0] += 60
        async with runtime.slot():
            pass

    run(exercise())
    snapshot = run(runtime.snapshot())
    assert snapshot["inflight"] == 0


def test_every_provider_attempt_consumes_its_own_budget():
    runtime = AnalysisRuntime(2, 1, provider_calls_per_minute=1)

    async def exercise():
        await runtime.provider_attempt()
        with pytest.raises(AnalysisLimitExceeded) as limited:
            await runtime.provider_attempt()
        assert limited.value.status == 429

    run(exercise())
    assert run(runtime.snapshot())["providerAttemptsTotal"] == 1


def test_retry_after_is_respected_with_a_bounded_delay():
    assert retry_delay(httpx.Response(503, headers={"Retry-After": "1"})) == 1
    assert retry_delay(httpx.Response(429, headers={"Retry-After": "10"})) is None
    assert retry_delay(httpx.Response(503)) == 0.25


def test_retry_cannot_exceed_provider_call_budget():
    runtime = AnalysisRuntime(2, 1, provider_calls_per_minute=1)
    cfg = SimpleNamespace(analysis_llm_url="https://llm.example/v1/chat/completions",
                          analysis_llm_key="secret", analysis_llm_model="test", analysis_llm_timeout=1)
    context = {"measurements": [{"id": "m1", "time": "2026-11-01T00:00:00Z"}], "caveats": []}
    calls = []

    def unavailable(request):
        calls.append(request)
        return httpx.Response(503)

    with pytest.raises(AnalysisLimitExceeded):
        run(analyze(cfg, context, "trend", httpx.MockTransport(unavailable), runtime.provider_attempt))
    assert len(calls) == 1
    assert run(runtime.snapshot())["providerAttemptsTotal"] == 1


def test_total_provider_deadline_includes_response_wait():
    cfg = SimpleNamespace(analysis_llm_url="https://llm.example/v1/chat/completions",
                          analysis_llm_key="secret", analysis_llm_model="test", analysis_llm_timeout=0.02)
    context = {"measurements": [{"id": "m1", "time": "2026-11-01T00:00:00Z"}], "caveats": []}

    async def slow(_):
        await asyncio.sleep(0.2)
        return httpx.Response(200)

    with pytest.raises(ApiError) as error:
        run(analyze(cfg, context, "trend", httpx.MockTransport(slow)))
    assert error.value.status == 503


def test_empty_context_is_safe_without_provider():
    cfg = SimpleNamespace(analysis_llm_url="")
    result = run(analyze(cfg, {"measurements": [], "caveats": ["Sem dados."]}, "trend"))
    assert result == {"summary": "Não há medições no período informado.",
                      "findings": [], "caveats": ["Sem dados."]}


def test_provider_retries_once_and_logs_no_secret(caplog):
    cfg = SimpleNamespace(analysis_llm_url="https://llm.example/v1/chat/completions",
                          analysis_llm_key="secret-key", analysis_llm_model="test", analysis_llm_timeout=1)
    calls = []

    def unavailable(request):
        calls.append(request)
        return httpx.Response(503, json={"error": "secret-error-body"})

    context = {"measurements": [{"id": "m1", "time": "2026-11-01T00:00:00Z", "turbidity": 1}],
               "caveats": []}
    with pytest.raises(ApiError) as error:
        run(analyze(cfg, context, "trend", httpx.MockTransport(unavailable)))
    assert error.value.status == 503
    assert len(calls) == 2
    assert "secret-key" not in caplog.text
    assert "secret-error-body" not in caplog.text


def test_malformed_evidence_is_a_provider_error():
    cfg = SimpleNamespace(analysis_llm_url="https://llm.example/v1/chat/completions",
                          analysis_llm_key="secret", analysis_llm_model="test", analysis_llm_timeout=1)
    context = {"measurements": [{"id": "m1", "time": "2026-11-01T00:00:00Z"}], "caveats": []}

    def malformed(_):
        return httpx.Response(200, json={"choices": [{"message": {"content": (
            '{"summary":"x","findings":[{"text":"x","evidenceIds":[{"id":"m1"}]}],"caveats":[]}'
        )}}]})

    with pytest.raises(ApiError) as error:
        run(analyze(cfg, context, "trend", httpx.MockTransport(malformed)))
    assert error.value.status == 502


def test_truncated_model_response_is_reported_as_invalid():
    cfg = SimpleNamespace(analysis_llm_url="https://llm.example/v1/chat/completions",
                          analysis_llm_key="secret", analysis_llm_model="test", analysis_llm_timeout=1)
    context = {"measurements": [{"id": "m1", "time": "2026-11-01T00:00:00Z"}], "caveats": []}

    def truncated(_):
        return httpx.Response(200, json={"choices": [{"finish_reason": "length",
                                                      "message": {"content": '{"summary":"incompleta"'}}]})

    with pytest.raises(ApiError) as error:
        run(analyze(cfg, context, "trend", httpx.MockTransport(truncated)))
    assert error.value.status == 502


def test_provider_outage_does_not_block_context_and_metrics(monkeypatch):
    prior = app.state.analysis_runtime
    clock = [100.0]
    app.state.analysis_runtime = AnalysisRuntime(1, 1, clock=lambda: clock[0])
    principal = Principal("analyst", "analyst", frozenset({"analista-governo"}))

    async def fake_auth(request: Request):
        request.state.principal = principal
        return principal

    async def unavailable(_, context, __, **kwargs):
        if not context["measurements"]:
            return {"summary": "Não há medições no período informado.", "findings": [],
                    "caveats": context["caveats"]}
        raise ApiError(503, "análise temporariamente indisponível")

    monkeypatch.setattr(analysis_router, "analyze", unavailable)
    app.dependency_overrides[authenticate] = fake_auth
    class CountingOrion(OrionStub):
        calls = 0

        async def get(self, entity_id):
            self.calls += 1
            return await super().get(entity_id)

    counting_orion = CountingOrion()
    app.dependency_overrides[get_orion] = lambda: counting_orion
    app.dependency_overrides[get_quantumleap] = QuantumLeapStub
    body = {"pointId": "p1", "start": "2026-11-01T00:00:00Z",
            "end": "2026-11-03T00:00:00Z", "question": "trend"}
    try:
        client = TestClient(app)
        assert client.post("/v1/analysis", json=body).status_code == 503
        calls_after_first = counting_orion.calls
        assert client.post("/v1/analysis", json=body).status_code == 429
        assert counting_orion.calls == calls_after_first
        assert client.post("/v1/analysis/context", json=body).status_code == 200
        clock[0] += 60
        app.dependency_overrides[get_quantumleap] = lambda: QuantumLeapStub([], [])
        assert client.post("/v1/analysis", json=body).json()["findings"] == []
        app.dependency_overrides[get_quantumleap] = QuantumLeapStub

        class StatusOrion:
            async def query(self, params):
                if params["type"] == "Beach":
                    return [to_ngsi("Beach", {"id": "b1", "dataOwner": "owner"})]
                return []

        app.dependency_overrides[get_orion] = StatusOrion
        assert client.get("/v1/bathing-status").status_code == 200
        metrics = client.get("/v1/analysis/metrics")
        assert metrics.status_code == 200
        assert metrics.json()["outcomes"]["provider_unavailable"] == 1
        assert metrics.json()["outcomes"]["rate_limited"] == 1
        assert metrics.json()["outcomes"]["no_data"] == 1
        assert metrics.json()["inflight"] == 0
        assert "analyst" not in metrics.text
        principal = Principal("visitor", "visitor", frozenset({"turista"}))
        assert client.get("/v1/analysis/metrics").status_code == 403
    finally:
        app.dependency_overrides.clear()
        app.state.analysis_runtime = prior


def test_historical_failure_is_counted(monkeypatch):
    prior = app.state.analysis_runtime
    app.state.analysis_runtime = AnalysisRuntime(2, 1)
    principal = Principal("analyst", "analyst", frozenset({"analista-governo"}))

    async def fake_auth(request: Request):
        request.state.principal = principal
        return principal

    async def unavailable_context(*_):
        raise ApiError(503, "histórico indisponível")

    monkeypatch.setattr(analysis_router.historical, "context", unavailable_context)
    app.dependency_overrides[authenticate] = fake_auth
    app.dependency_overrides[get_orion] = OrionStub
    app.dependency_overrides[get_quantumleap] = QuantumLeapStub
    try:
        client = TestClient(app)
        response = client.post("/v1/analysis", json={"pointId": "p1", "start": "2026-11-01T00:00:00Z",
                                                    "end": "2026-11-03T00:00:00Z", "question": "trend"})
        assert response.status_code == 503
        metrics = client.get("/v1/analysis/metrics").json()
        assert metrics["outcomes"]["context_error"] == 1
        assert metrics["inflight"] == 0
        assert metrics["durationSecondsTotal"] >= 0
    finally:
        app.dependency_overrides.clear()
        app.state.analysis_runtime = prior
