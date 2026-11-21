import re
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from .. import query, service
from ..auth import Principal
from ..convert import to_ngsi, urn, value
from ..deps import current_principal, get_orion
from ..errors import ApiError
from ..openapi import body_schema
from ..orion import Orion

router = APIRouter(prefix="/v1/bathing-reports", tags=["Laudos de balneabilidade"])

REPORT = "BathingReport"
SHORT_ID = re.compile(r"^[A-Za-z0-9._-]+:[A-Za-z0-9._-]+$")
Format = Literal["simple", "normalized"]
ID_FIELD = {"id": {"type": "string", "pattern": SHORT_ID.pattern, "description": "<praia>:<laudo>"}}


async def check_point(orion: Orion, entity: dict) -> None:
    ref = entity.get("refPointOfInterest")
    if ref is None:
        return
    point = await orion.get(ref["object"])
    beach = entity.get("refBeach", {}).get("object")
    if (point is None or point.get("type") != "PointOfInterest"
            or "bathingSamplingPoint" not in (value(point, "category") or [])
            or point.get("refBeach", {}).get("object") != beach):
        raise ApiError(400, "refPointOfInterest: ponto de coleta não pertence à praia do laudo")


@router.post("", status_code=201, openapi_extra=body_schema(REPORT, extra=ID_FIELD, with_id=False))
async def create_report(request: Request, response: Response, orion: Orion = Depends(get_orion),
                        principal: Principal = Depends(current_principal)):
    body = await service.json_body(request)
    report_id = body.get("id")
    if not isinstance(report_id, str) or not SHORT_ID.fullmatch(report_id):
        raise ApiError(400, "id: use <praia>:<laudo>, com letras, números, ponto, hífen ou sublinhado")
    beach_id = report_id.split(":", 1)[0]
    expected = urn("Beach", beach_id)
    if body.get("refBeach") not in (beach_id, expected):
        raise ApiError(400, "refBeach: deve corresponder à praia do id")
    await check_point(orion, to_ngsi(REPORT, body))
    entity = await service.create(orion, REPORT, body, principal.owner)
    response.headers["Location"] = f"/v1/bathing-reports/{report_id}"
    return service.present(entity, "simple")


@router.get("")
async def list_reports(beach: str | None = None, limit: int = Query(20, ge=1, le=1000),
                       offset: int = Query(0, ge=0), format: Format = "simple", orion: Orion = Depends(get_orion)):
    terms = [query.eq("refBeach", urn("Beach", beach))] if beach else []
    found = await orion.query(query.params(REPORT, terms, limit, offset))
    return [service.present(entity, format) for entity in found]


@router.get("/{report_id}")
async def get_report(report_id: str, format: Format = "simple", orion: Orion = Depends(get_orion)):
    return service.present(await service.read(orion, REPORT, report_id, "laudo"), format)
