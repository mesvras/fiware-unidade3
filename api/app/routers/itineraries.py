import asyncio
import logging
import time
from collections import deque
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .. import itinerary
from ..analysis_runtime import AnalysisLimitExceeded
from ..auth import ROLES, MACHINE, Principal
from ..config import settings
from ..convert import now as now_text
from ..deps import current_principal, get_orion, get_quantumleap
from ..errors import ApiError
from ..orion import Orion
from ..quantumleap import QuantumLeap

router = APIRouter(prefix="/v1/itineraries", tags=["Roteiros"])
ALLOWED = frozenset(ROLES) - {MACHINE}
MAX_MESSAGES = 10
log = logging.getLogger("app.itineraries")


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class ChatBody(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=MAX_MESSAGES)


class UserQuota:
    def __init__(self, per_hour: int, clock=time.monotonic):
        self.per_hour = per_hour
        self.clock = clock
        self.used: dict[str, deque] = {}
        self.lock = Lock()

    def take(self, subject: str) -> None:
        with self.lock:
            now = self.clock()
            for key in [k for k, v in self.used.items() if not v or now - v[-1] >= 3600]:
                del self.used[key]
            history = self.used.setdefault(subject, deque())
            while history and now - history[0] >= 3600:
                history.popleft()
            if len(history) >= self.per_hour:
                wait = max(1, int(3600 - (now - history[0])) + 1)
                raise AnalysisLimitExceeded("user_quota", "cota de mensagens atingida; tente mais tarde", wait)
            history.append(now)

    def refund(self, subject: str) -> None:
        with self.lock:
            history = self.used.get(subject)
            if history:
                history.pop()


@router.post("/chat", summary="Responde ao turista com roteiros e sugestões baseados nos dados da plataforma")
async def chat(body: ChatBody, request: Request, orion: Orion = Depends(get_orion),
               quantumleap: QuantumLeap = Depends(get_quantumleap),
               principal: Principal = Depends(current_principal)):
    if body.messages[-1].role != "user":
        raise ApiError(400, "a última mensagem deve ser do turista")
    if not settings.analysis_llm_url:
        raise ApiError(503, "assistente não configurado")
    runtime = request.app.state.itinerary_runtime
    quota = request.app.state.itinerary_quota
    messages = [m.model_dump() for m in body.messages]
    started = time.monotonic()
    outcome = "internal_error"
    try:
        quota.take(principal.subject)
        async with runtime.slot():
            plan = await itinerary.understand(settings, messages, itinerary.local_now(), before_attempt=runtime.provider_attempt)
            outcome = "context_error"
            data = await itinerary.context(orion, quantumleap, plan)
            outcome = "internal_error"
            result = await itinerary.answer(settings, messages, data, settings.itinerary_llm_max_tokens,
                                            before_attempt=runtime.provider_attempt)
            outcome = "success"
    except AnalysisLimitExceeded as exc:
        outcome = exc.outcome
        if outcome != "user_quota":
            quota.refund(principal.subject)
        raise
    except ApiError as exc:
        if outcome != "context_error":
            outcome = "provider_unavailable" if exc.status == 503 else "invalid_response"
        log.warning("mensagem não respondida (%s): %s", outcome, exc)
        raise
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    finally:
        await runtime.observe(outcome, time.monotonic() - started)
    return {**result, "understood": data["request"], "generatedAt": now_text()}
