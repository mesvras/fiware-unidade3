from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import analysis as historical
from ..analysis_llm import analyze
from ..auth import Principal
from ..config import settings
from ..deps import current_principal, get_orion, get_quantumleap
from ..errors import ApiError
from ..orion import Orion
from ..quantumleap import QuantumLeap

router = APIRouter(prefix="/v1/analysis", tags=["Análise histórica"])
ALLOWED = frozenset({"gestor-governo", "analista-governo"})


class RequestBody(BaseModel):
    pointId: str = Field(pattern=r"^[A-Za-z0-9._-]{1,100}$")
    start: str
    end: str
    question: Literal["trend", "anomaly", "compare"]


async def prepare(body: RequestBody, orion: Orion, quantumleap: QuantumLeap, principal: Principal) -> dict:
    if not principal.roles.intersection(ALLOWED):
        raise ApiError(403, "acesso negado")
    start, end = historical.instant(body.start), historical.instant(body.end)
    if end <= start or end - start > timedelta(days=90):
        raise ApiError(400, "intervalo deve ser positivo e de até 90 dias")
    return await historical.context(orion, quantumleap, body.pointId, start, end, settings.analysis_max_records)


@router.post("/context")
async def analysis_context(body: RequestBody, orion: Orion = Depends(get_orion), quantumleap: QuantumLeap = Depends(get_quantumleap),
                           principal: Principal = Depends(current_principal)):
    return await prepare(body, orion, quantumleap, principal)


@router.post("")
async def analysis_report(body: RequestBody, orion: Orion = Depends(get_orion), quantumleap: QuantumLeap = Depends(get_quantumleap),
                          principal: Principal = Depends(current_principal)):
    context = await prepare(body, orion, quantumleap, principal)
    result = await analyze(settings, context, body.question)
    from ..convert import now
    return {"pointId": body.pointId, "interval": context["interval"], "question": body.question,
            "generatedAt": now(), "source": context["source"], "contextSummary": context["summary"], **result}
