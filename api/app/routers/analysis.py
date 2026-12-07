import asyncio
import time
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from .. import analysis as historical
from ..analysis_llm import analyze
from ..analysis_runtime import AnalysisLimitExceeded
from ..auth import Principal
from ..config import settings
from ..deps import current_principal, get_orion, get_quantumleap
from ..errors import ApiError
from ..orion import Orion
from ..quantumleap import QuantumLeap

router = APIRouter(prefix="/v1/analysis", tags=["Análise histórica"])
ALLOWED = frozenset({"gestor-governo", "analista-governo"})


def cadences() -> dict[str, int]:
    return {"WaterQualityObserved": settings.analysis_water_cadence_minutes,
            "WeatherObserved": settings.analysis_weather_cadence_minutes}


class RequestBody(BaseModel):
    pointId: str = Field(pattern=r"^[A-Za-z0-9._-]{1,100}$")
    start: str
    end: str
    question: Literal["trend", "anomaly", "compare"]


def dashboard_rows(report: dict) -> list[dict]:
    """Representa uma análise em uma única tabela do Grafana."""
    generated_at = report["generatedAt"]
    rows = [{"order": 0, "section": "Resumo", "text": report["summary"],
             "evidenceIds": "", "generatedAt": generated_at}]
    rows.extend({"order": index, "section": f"Achado {index}", "text": finding["text"],
                 "evidenceIds": ", ".join(finding["evidenceIds"]), "generatedAt": generated_at}
                for index, finding in enumerate(report["findings"], 1))
    rows.extend({"order": index, "section": "Ressalva", "text": caveat,
                 "evidenceIds": "", "generatedAt": generated_at}
                for index, caveat in enumerate(report["caveats"], len(rows)))
    return rows


def validate(body: RequestBody, principal: Principal):
    if not principal.roles.intersection(ALLOWED):
        raise ApiError(403, "acesso negado")
    start, end = historical.instant(body.start), historical.instant(body.end)
    if end <= start or end - start > timedelta(days=90):
        raise ApiError(400, "intervalo deve ser positivo e de até 90 dias")
    return start, end


async def prepare(body: RequestBody, orion: Orion, quantumleap: QuantumLeap, principal: Principal) -> dict:
    start, end = validate(body, principal)
    return await historical.context(orion, quantumleap, body.pointId, start, end,
                                    settings.analysis_max_records, cadences())


@router.post("/context")
async def analysis_context(body: RequestBody, orion: Orion = Depends(get_orion), quantumleap: QuantumLeap = Depends(get_quantumleap),
                           principal: Principal = Depends(current_principal)):
    return await prepare(body, orion, quantumleap, principal)


@router.post("")
async def analysis_report(body: RequestBody, request: Request, format: Literal["report", "table"] = Query("report"),
                          orion: Orion = Depends(get_orion), quantumleap: QuantumLeap = Depends(get_quantumleap),
                          principal: Principal = Depends(current_principal)):
    start, end = validate(body, principal)
    runtime = request.app.state.analysis_runtime
    started = time.monotonic()
    phase = "context"
    outcome = "internal_error"
    try:
        async with runtime.slot():
            context = await historical.context(orion, quantumleap, body.pointId, start, end,
                                               settings.analysis_max_records, cadences())
            if not context["measurements"]:
                result = await analyze(settings, context, body.question)
                outcome = "no_data"
            else:
                phase = "provider"
                result = await analyze(settings, context, body.question,
                                       before_attempt=runtime.provider_attempt)
                outcome = "success"
    except AnalysisLimitExceeded as exc:
        outcome = exc.outcome
        raise
    except ApiError as exc:
        outcome = "context_error" if phase == "context" else (
            "provider_unavailable" if exc.status == 503 else "invalid_response")
        raise
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    finally:
        await runtime.observe(outcome, time.monotonic() - started)
    from ..convert import now
    report = {"pointId": body.pointId, "interval": context["interval"], "question": body.question,
              "generatedAt": now(), "source": context["source"], "contextSummary": context["summary"], **result}
    return dashboard_rows(report) if format == "table" else report


@router.get("/metrics")
async def analysis_metrics(request: Request, principal: Principal = Depends(current_principal)):
    if not principal.roles.intersection(ALLOWED):
        raise ApiError(403, "acesso negado")
    return await request.app.state.analysis_runtime.snapshot()
