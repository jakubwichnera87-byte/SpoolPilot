"""Read-only, bounded G-code header fallback for a matched running Bambu Cloud task."""
from __future__ import annotations

import asyncio
from http.client import HTTPSConnection
import math
import re
import time
from urllib.parse import urlsplit

import httpx

from .. import bambu_cloud
from ..threemf import FilamentSlotEstimate, Parsed3MF
from .live_plan import task_ids
from .repeat_plate import fitted
from .studio_plan import plate_number

HEADER_LIMIT = 256 * 1024


def identify(state, session, tasks):
    serial = str(state.get("serial_number") or "").strip().upper()
    ids = task_ids(state, session)
    matches = [t for t in tasks if isinstance(t, dict) and str(t.get("id")) in ids
               and str(t.get("deviceId") or "").strip().upper() == serial]
    if not serial or len(matches) != 1 or str(matches[0].get("status")) != "1":
        return None
    task = matches[0]
    # Do not try to repair an inconsistent per-slot receipt with a different slice.
    if task.get("amsDetailMapping") and (not isinstance(task["amsDetailMapping"],list) or not all(isinstance(r, dict) and
            r.get("weight") in (None, "", 0, "0", "0.0") for r in task["amsDetailMapping"])):
        return None
    model = str(task.get("modelId") or "")
    profile = str(task.get("profileId") or "")
    index = str(task.get("plateIndex") or "")
    if (not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", model) or model in ("0", "-1")
            or not re.fullmatch(r"[1-9][0-9]{0,19}", profile) or not re.fullmatch(r"[1-9][0-9]{0,3}",index)):
        return None
    return serial, str(task["id"]), model, profile, int(index)


def current(state, session, key):
    if not key or state.get("lan_only") or session.finalized or session.ams_type != "ams_lite":
        return False
    serial, task, _, _, plate = key
    actual = plate_number(state) or session.plate_idx
    return (serial == str(state.get("serial_number") or "").strip().upper()
            and state.get("printer_id") == session.printer_id and task in task_ids(state, session)
            and (not actual or actual == plate) and state.get("gcode_state") in ("RUNNING","PAUSE","PREPARE"))


def header_url(response, key):
    _, _, model, profile, plate = key
    if str(response.get("profile_id")) != profile or str(response.get("model_id")) != model:
        return None
    plates = (response.get("context") or {}).get("plates") or []
    found = [p for p in plates if isinstance(p,dict) and str(p.get("index")) == str(plate)]
    if len(found) != 1:
        return None
    link = (found[0].get("gcode") or {}).get("url")
    if not isinstance(link, str) or not link.isascii() or len(link)>8192 or re.search(r"[\x00-\x20\\#]", link):
        return None
    url = urlsplit(link)
    if url.scheme != "https" or not url.path.startswith("/"):
        return None
    s3 = r"s3(?:\.dualstack)?\.[a-z0-9-]+\.amazonaws\.com"
    if (url.netloc in ("model-file.bambulab.com", "model-file.bambulab.cn")
            or re.fullmatch(r"or-cloud-model-prod\."+s3, url.netloc)
            or (re.fullmatch(s3,url.netloc) and url.path.startswith("/or-cloud-model-prod/"))):
        return url
    return None


def read_header(url):
    # No account headers, no redirects and no signed URLs in logs or history.
    conn = HTTPSConnection(url.netloc, timeout=8)
    try:
        conn.request("GET", url.path + ("?" + url.query if url.query else ""),
                     headers={"Range": f"bytes=0-{HEADER_LIMIT-1}", "Accept-Encoding":"identity"})
        with conn.getresponse() as response:
            if response.status not in (200, 206):
                return ""
            data = response.read(HEADER_LIMIT)
            if len(data) == HEADER_LIMIT:
                data = data.rsplit(b"\n",1)[0]
            return data.decode("utf8","ignore")
    finally:
        conn.close()


def parse_header(text, plate, layers, nozzle, expected):
    def field(name):
        m = re.search(r"^;\s*" + re.escape(name) + r"\s*[:=]\s*([^\r\n]+)", text, re.I | re.M)
        return m[1].strip() if m else ""
    if not layers or field("total layer number") != str(layers):
        return None
    try:
        diameter = float(field("nozzle_diameter").replace(",", ".") or 0)
        if not math.isfinite(diameter) or (nozzle and diameter != nozzle):
            return None
        values = [float(v) for v in re.split(r"[,;\s]+", field("filament used [g]"))]
        if len(values)>64 or not all(math.isfinite(g) and g>=0 for g in values):
            return None
        total = round(sum(values), 2)
        if not 0 < total <= 10000 or (expected and abs(total-expected)>.05):
            return None
        materials = re.split("[;,]",field("filament_type"))
        slots = [FilamentSlotEstimate(i+1, g, filament_type=materials[i].strip(' "') if i<len(materials) else "")
                 for i,g in enumerate(values) if g>0]
        return Parsed3MF(plate_index=plate, total_layers=layers, total_grams=total, slots=slots,
                         nozzle_mm=diameter or None)
    except (ValueError, OverflowError):
        return None


async def recover(hub, session):
    key = session.profile_key
    def eligible():
        return (session is hub._active_session and current(hub.state, session, key)
                and key == session.profile_key and not session.parsed_3mf and not session.profile_plate
                and not (session.cloud_plan and session.cloud_plan.trays))
    if (not eligible() or not session.total_layers or not session.ftps_failures
            or time.monotonic() < session.profile_retry_at or bambu_cloud.is_cloud_rate_limited()[0]):
        return
    session.profile_retry_at = time.monotonic()+300
    try:
        prefs = await hub._get_prefs()
        token = prefs.get("bambu_cloud_token")
        if not token or str(prefs.get("cloud_sync_enabled","true")).lower()!="true" or not eligible():
            return
        _, _, model, profile, plate = key
        host = bambu_cloud._api_base(prefs.get("bambu_cloud_region"))
        async with httpx.AsyncClient(timeout=8,follow_redirects=False) as client:
            response = await client.get(f"{host}/v1/iot-service/api/user/profile/{profile}",
                params={"model_id":model}, headers=bambu_cloud._headers(token))
        if response.status_code == 429:
            bambu_cloud.record_cloud_http_status(429, response.headers.get("Retry-After"))
        if response.status_code != 200 or not eligible():
            return
        url = header_url(response.json(),key)
        if not url:
            return
        text = await asyncio.to_thread(read_header,url)
        if not eligible():
            return
        parsed = parse_header(text, plate, session.total_layers, fitted(hub.state),
                              getattr(session.cloud_plan,"total",0))
        if parsed:
            session.profile_plate = parsed
            await hub.broadcast("refresh")
    except Exception:
        # Optional cloud lookup. Never leak a signed URL in exception text.
        return
