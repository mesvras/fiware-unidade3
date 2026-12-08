import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

from . import errors, web
from .auth import GOVERNMENT, MACHINE, ROLES, Verifier, authenticate, restricted, writer
from .analysis_runtime import AnalysisRuntime
from .config import settings
from .orion import Orion, OrionUnavailable
from .quantumleap import QuantumLeap
from .routers import analysis, availability, itineraries, bathing_reports, bathing_status, beaches, events, government, hotels, stations, venues

class StripQuery(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) >= 3 and isinstance(record.args[2], str):
            record.args = (*record.args[:2], record.args[2].split("?", 1)[0], *record.args[3:])
        return True


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("uvicorn.access").addFilter(StripQuery())
log = logging.getLogger("app")

ROUTES = (
    (hotels.router, [writer("hotelaria", MACHINE)]),
    (availability.router, []),
    (venues.restaurants, [writer("bares-restaurantes", MACHINE)]),
    (venues.bars, [writer("bares-restaurantes", MACHINE)]),
    (events.router, [writer("produtor-cultural", MACHINE)]),
    (beaches.router, [writer("gestor-governo", MACHINE)]),
    (bathing_reports.router, [writer("gestor-governo", MACHINE)]),
    (bathing_status.router, []),
    (stations.sampling_points, [writer("gestor-governo", MACHINE)]),
    (stations.weather_stations, [writer("gestor-governo", MACHINE)]),
    (government.router, [restricted(*GOVERNMENT)]),
    (analysis.router, [restricted(*GOVERNMENT)]),
    (itineraries.router, [restricted(*itineraries.ALLOWED)]),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    problems = settings.problems()
    if problems:
        raise RuntimeError("configuração de autenticação insegura ou incompleta: " + "; ".join(problems))
    if not settings.auth_enabled:
        log.warning("AUTENTICAÇÃO DESLIGADA (AUTH_ENABLED=false): use só em desenvolvimento")
    app.state.orion = Orion(settings)
    app.state.quantumleap = QuantumLeap(settings)
    app.state.verifier = Verifier(settings)
    yield
    await app.state.verifier.close()
    await app.state.orion.close()
    await app.state.quantumleap.close()


docs = {} if not settings.auth_enabled else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="API da plataforma de turismo e cultura de Natal", version="0.1.0", lifespan=lifespan, **docs)
app.state.analysis_runtime = AnalysisRuntime(settings.analysis_requests_per_minute, settings.analysis_max_inflight,
                                             settings.analysis_provider_calls_per_minute)
app.state.itinerary_runtime = AnalysisRuntime(settings.itinerary_requests_per_minute, settings.itinerary_max_inflight,
                                              settings.itinerary_provider_calls_per_minute)
app.state.itinerary_quota = itineraries.UserQuota(settings.itinerary_user_messages_per_hour)
errors.register(app)
web.mount(app)
for router, checks in ROUTES:
    app.include_router(router, dependencies=[Depends(authenticate), Depends(restricted(*ROLES)), *map(Depends, checks)])


@app.get("/health")
async def health():
    try:
        version = await app.state.orion.version()
    except OrionUnavailable as e:
        detail = {} if settings.auth_enabled else {"orion": str(e)}
        return JSONResponse(status_code=503, content={"status": "unavailable", **detail})
    return {"status": "ok", **({} if settings.auth_enabled else {"orion": version})}
