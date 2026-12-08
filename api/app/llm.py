"""Cliente compatível com OpenAI que devolve a resposta do modelo como JSON."""

import asyncio
import json
import logging
import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from .errors import ApiError

log = logging.getLogger("app.llm")
MAX_RETRY_DELAY = 2.0


def retry_delay(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if not raw:
        return 0.25
    try:
        delay = float(raw)
    except ValueError:
        try:
            date = parsedate_to_datetime(raw)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            delay = (date - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return 0.25
    if not math.isfinite(delay):
        return 0.25
    delay = max(0.0, delay)
    return delay if delay <= MAX_RETRY_DELAY else None


async def chat_json(cfg, system: str, user: dict, max_tokens: int, *, label: str, unavailable: str,
                    transport=None, before_attempt=None, temperature: float = 0) -> object:
    payload = {
        "model": cfg.analysis_llm_model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
        ],
    }
    try:
        async with asyncio.timeout(cfg.analysis_llm_timeout):
            async with httpx.AsyncClient(timeout=cfg.analysis_llm_timeout, follow_redirects=False,
                                         transport=transport) as client:
                for attempt in range(2):
                    if before_attempt is not None:
                        await before_attempt()
                    response = await client.post(cfg.analysis_llm_url, json=payload,
                                                 headers={"Authorization": f"Bearer {cfg.analysis_llm_key}"})
                    if response.status_code not in (429, 503) or attempt:
                        break
                    delay = retry_delay(response)
                    if delay is None:
                        break
                    await asyncio.sleep(delay)
            response.raise_for_status()
    except (httpx.HTTPError, TimeoutError) as e:
        log.warning("provedor de %s falhou: %s", label, type(e).__name__)
        raise ApiError(503, unavailable) from e
    try:
        choice = response.json()["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("resposta excedeu limite de tokens")
        return json.loads(choice["message"]["content"])
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        log.warning("provedor de %s retornou formato inválido: %s", label, type(e).__name__)
        raise ApiError(502, "provedor retornou formato inválido") from e
