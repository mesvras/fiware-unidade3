import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Query

from .. import service
from ..errors import not_found

router = APIRouter(prefix="/v1/bathing-status", tags=["Balneabilidade"])

Format = Literal["simple", "normalized"]
MOCK_STATUS = json.loads((Path(__file__).resolve().parents[3] / "pkg/examples/BathingStatus.praia-modelo-do-farol.jsonld").read_text())


@router.get("")
async def list_bathing_status(beach: str | None = None, limit: int = Query(20, ge=1, le=1000),
                              offset: int = Query(0, ge=0), format: Format = "simple"):
    found = [MOCK_STATUS] if beach is None or beach == "praia-modelo-do-farol" else []
    return [service.present(entity, format) for entity in found[offset:offset + limit]]


@router.get("/{beach_id}")
async def get_bathing_status(beach_id: str, format: Format = "simple"):
    if MOCK_STATUS["id"] != f"urn:ngsi-ld:BathingStatus:{beach_id}":
        raise not_found("estado de banho")
    return service.present(MOCK_STATUS, format)
