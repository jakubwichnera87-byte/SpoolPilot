"""Read-only slicer metadata and deliberate assignment to an open print."""
from typing import Literal
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..core import _is_local_request, _request_has_pair_auth, hub
from ..services.studio_plan import attach, discover, title_key

router=APIRouter()


class SliceOffer(BaseModel):
    name: str = Field(default="",max_length=300)
    grams: float = Field(gt=0,le=10000,allow_inf_nan=False)
    layers: int | None = Field(default=None,ge=1,le=100000)
    plate: int | None = Field(default=None,ge=1,le=1024)
    material: str = Field(default="",max_length=80)


class ConfirmPlan(SliceOffer):
    source: Literal["manual","studio"]
    job: int
    printer: int
    spool: int


@router.post("/api/studio/offer")
async def receive_slice(offer: SliceOffer, request: Request):
    local=_is_local_request(request) and request.url.hostname in ("127.0.0.1","localhost","::1")
    paired=not _is_local_request(request) and request.headers.get("authorization","").lower().startswith("bearer ") and await _request_has_pair_auth(request)
    if request.headers.get("origin") or request.headers.get("x-spoolpilot-local")!="1" or not (local or paired):
        raise HTTPException(403,"Local Studio client only")
    now=time.time()
    recent=[o for o in getattr(hub,"studio_offers",[]) if 0<=now-o["received"]<=6*3600]
    recent.append(dict(offer.model_dump(),name=title_key(offer.name),received=now))
    hub.studio_offers=recent[-12:]
    hub._spawn_bg_task(discover(hub,hub._active_session),name="studio-match")
    await hub.broadcast("refresh")
    return {"ok":True}


@router.post("/api/studio/confirm")
async def confirm_plan(plan: ConfirmPlan, request: Request):
    if request.headers.get("origin") and request.headers["origin"]!=str(request.base_url).rstrip("/") and not request.headers.get("authorization"):
        raise HTTPException(403,"Origin mismatch")
    session=hub._active_session
    if (not session or session.print_db_id!=plan.job or session.printer_id!=plan.printer
            or not await attach(hub,session,plan.model_dump(),plan.spool,plan.source,True)):
        raise HTTPException(409,"Verify the active print, plate, spool and material")
    return {"ok":True}


class RetryPlate(BaseModel):
    printer: int
    job: int


@router.post("/api/studio/read-again")
async def retry_plate(target: RetryPlate, request: Request):
    origin = request.headers.get("origin")
    if (origin and origin != str(request.base_url).rstrip("/") and not request.headers.get("authorization")):
        raise HTTPException(403, "Origin mismatch")
    if not await _request_has_pair_auth(request):
        raise HTTPException(403, "Pairing required")
    session = hub._active_session
    if (not session or session.finalized or session.print_db_id != target.job
            or session.printer_id != target.printer or hub.state.get("printer_id") != target.printer
            or session.driver_type != "bambu" or session.parsed_3mf):
        raise HTTPException(409, "Print changed")
    now = time.monotonic()
    if session.ftps_in_flight or (session.ftps_manual_at and now-session.ftps_manual_at < 30):
        raise HTTPException(429, "Reading in progress or too soon")
    session.ftps_manual_at = now
    session.ftps_checked_code = False
    session.ftps_retry_at = 0.0
    session.ftps_status = "reading"
    hub._spawn_bg_task(hub._fetch_and_parse_active_3mf(session), name="retry-plate-read")
    if not session.cloud_plan:
        hub._spawn_bg_task(hub._initial_cloud_plan(session), name="retry-cloud-plan")
    return {"ok": True}
