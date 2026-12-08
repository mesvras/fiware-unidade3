"""Process-local admission control and aggregate metrics for LLM analysis."""

import math
import time
from collections import Counter, deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from threading import Lock

from .errors import ApiError


class AnalysisLimitExceeded(ApiError):
    def __init__(self, outcome: str, message: str, retry_after: int):
        super().__init__(429, message, headers={"Retry-After": str(retry_after)})
        self.outcome = outcome


class AnalysisRuntime:
    def __init__(self, requests_per_minute: int, max_inflight: int,
                 provider_calls_per_minute: int | None = None,
                 clock: Callable[[], float] | None = None):
        self.requests_per_minute = requests_per_minute
        self.provider_calls_per_minute = (requests_per_minute if provider_calls_per_minute is None
                                          else provider_calls_per_minute)
        self.max_inflight = max_inflight
        self.started = deque()
        self.provider_started = deque()
        self.provider_attempts = 0
        self.inflight = 0
        self.outcomes: Counter[str] = Counter()
        self.duration_seconds = 0.0
        self.lock = Lock()
        self.clock = clock or time.monotonic

    def _reserve(self, history: deque, limit: int, message: str):
        now = self.clock()
        while history and now - history[0] >= 60:
            history.popleft()
        if len(history) >= limit:
            wait = max(1, math.ceil(60 - (now - history[0])))
            raise AnalysisLimitExceeded("rate_limited", message, wait)
        history.append(now)

    @asynccontextmanager
    async def slot(self):
        with self.lock:
            if self.inflight >= self.max_inflight:
                raise AnalysisLimitExceeded("busy", "análise ocupada; tente novamente", 1)
            self._reserve(self.started, self.requests_per_minute,
                          "limite de análises atingido; tente novamente")
            self.inflight += 1
        try:
            yield
        finally:
            with self.lock:
                self.inflight -= 1

    async def provider_attempt(self):
        with self.lock:
            self._reserve(self.provider_started, self.provider_calls_per_minute,
                          "limite de chamadas ao provedor atingido; tente novamente")
            self.provider_attempts += 1

    async def observe(self, outcome: str, duration_seconds: float = 0.0):
        with self.lock:
            self.outcomes[outcome] += 1
            self.duration_seconds += duration_seconds

    async def snapshot(self) -> dict:
        with self.lock:
            return {"requestsPerMinute": self.requests_per_minute,
                    "providerCallsPerMinute": self.provider_calls_per_minute,
                    "providerAttemptsTotal": self.provider_attempts,
                    "maxInflight": self.max_inflight,
                    "inflight": self.inflight,
                    "outcomes": {name: self.outcomes[name] for name in (
                        "success", "no_data", "provider_unavailable", "invalid_response",
                        "context_error", "internal_error", "rate_limited", "busy", "cancelled", "user_quota")},
                    "durationSecondsTotal": round(self.duration_seconds, 3)}
