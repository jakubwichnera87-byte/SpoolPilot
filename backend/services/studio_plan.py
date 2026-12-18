"""Read sliced metadata only. Never send or edit G-code or infer grams from duration."""
from __future__ import annotations

import asyncio
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import zipfile

from ..threemf import parse_3mf_file
from ..bambu_cloud import material_conflict
from ..db import get_db


def title_key(name):
    name = str(name or "").strip().replace("\\","/").rsplit("/",1)[-1].casefold()
    return re.sub(r"(?:\.gcode|\.3mf|\.tmp)+$", "", name).strip()


def plate_number(state):
    match = re.search(r"plate_(\d+)\.gcode$", str(state.get("gcode_file") or ""), re.I)
    return int(match.group(1)) if match else state.get("plate_idx")


def inspect_slice(path: Path, requested=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>512*1024*1024:
        return None
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            items = archive.infolist()
            if len(items)>4096 or sum(i.file_size for i in items)>768*1024*1024:
                return None
            plates = [int(m[1]) for item in items if (m:=re.fullmatch(r"Metadata/plate_(\d+)\.gcode",item.filename)) and item.file_size]
            if not plates or len(set(plates))!=len(plates) or (len(plates)>1 and requested not in plates):
                return None
            number = requested if requested in plates else plates[0]
        parsed = parse_3mf_file(path,number)
        feeds = [f for f in parsed.slots if f.used_g>0]
        if len(feeds)!=1 or not 0<parsed.total_grams<=10000 or abs(parsed.total_grams-feeds[0].used_g)>.05:
            return None
        return dict(nozzle=parsed.nozzle_mm, grams=parsed.total_grams, layers=parsed.total_layers, plate=number,
                    material=feeds[0].filament_type or "",name=title_key(parsed.title or path.name))
    with path.open("rb") as f:
        head=f.read(256*1024)
        size=f.seek(0,2)
        f.seek(max(len(head),size-256*1024))
        text=(head+b"\n"+f.read(256*1024)).decode("utf-8","ignore")
    def field(key):
        m=re.search(r"^;\s*"+key+r"\s*[:=]\s*([^\r\n]+)",text,re.I|re.M)
        return m[1].strip() if m else ""
    def weights(key):
        raw=field(key)
        if not raw:
            return []
        numbers=[float(v) for v in re.split(r"[,;\s]+",raw) if v]
        if any(not math.isfinite(v) or v<0 for v in numbers):
            raise ValueError("Invalid weight")
        return numbers
    used=weights(r"filament used \[g\]")
    total=weights(r"total filament weight \[g\]") or used
    if len([v for v in used if v>0])>1 or not 0<sum(total)<=10000 or (used and abs(sum(used)-sum(total))>.05):
        return None
    materials=re.split(r"[,;]",field("filament_type"))
    index=next((i for i,n in enumerate(used) if n),0)
    if not used and len(materials)>1:
        return None
    return dict(nozzle=field("nozzle_diameter"),name=title_key(path.name), grams=round(sum(total),2),plate=None,
                material=materials[index].strip(' "') if index<len(materials) else "",
                layers=int(field("total layer number") or 0) or None)


def cache_roots():
    if sys.platform!="win32":
        return []
    temp=Path(tempfile.gettempdir())
    roots=[p for p in temp.iterdir() if p.name.lower().startswith(("bamboo_model","bambustudio","bambu_studio"))]
    for base in ("APPDATA","LOCALAPPDATA"):
        if os.getenv(base):
            roots += [Path(os.environ[base])/"BambuStudio"/"cache"]
    return roots


def cached_slices(name, plate, now):
    # No recursive disk search, no copying to the server or touching unrelated files.
    if len(name)<6:
        return []
    hits=[]
    for root in cache_roots()[:32]:
        if not root.is_dir() or root.is_symlink() or getattr(root,"is_junction",lambda:False)():
            continue
        for i,path in enumerate(root.iterdir()):
            if i>=500:
                break
            if path.suffix.lower() not in (".gcode",".3mf") or title_key(path.name)!=name:
                continue
            try:
                modified=path.stat().st_mtime
                if not 0<=now-modified<=6*3600:
                    continue
                candidate=inspect_slice(path,plate)
                if candidate:
                    hits.append(dict(candidate,name=name,received=modified))
                if len(hits)>1:
                    return hits
            except (OSError,ValueError,zipfile.BadZipFile):
                continue
    return hits


def matches(plan,session,pair,sid,material):
    if not plan or not session or not sid or session.assign_log or session.skipped_objects or session.mid_print_swaps:
        return False
    if len(set(v for v in session.ams_mapping if v not in (-1, 255))) > 1:
        return False
    if (plan.get("job")!=session.print_db_id or plan.get("printer")!=session.printer_id
            or plan.get("spool")!=sid or list(pair or ())!=plan.get("feed")
            or session.slot_snapshot.get(pair)!=sid or set(session.active_trays_seen)!={pair}
            or not session.accepts_material(pair,material)
            or material_conflict(plan.get("material"),material)
            or plan.get("source") not in ("manual","studio")):
        return False
    return type(plan.get("grams")) in (float,int) and 0<plan["grams"]<=10000


async def attach(hub, session, offer, spool_id, source, confirmed):
    if hub._active_session is not session or not session or session.finalized or session.parsed_3mf:
        return False
    state=hub.state
    active=state.get("active_slot") or {}
    pair=(active.get("ams_id"),active.get("slot_id"))
    if (None in pair or state.get("printer_id")!=session.printer_id or state["gcode_state"] not in ("RUNNING","PAUSE")
            or (offer.get("layers") and state.get("total_layers") and offer["layers"]!=state["total_layers"])
            or (offer.get("plate") and plate_number(state) and offer["plate"]!=plate_number(state))):
        return False
    if not confirmed:
        if (session.studio_plan or len(offer.get("name",""))<6 or offer["name"]!=title_key(session.subtask_name)
                or not state.get("total_layers") or offer.get("layers")!=state["total_layers"]):
            return False
    plan=dict(job=session.print_db_id,printer=session.printer_id,feed=list(pair),spool=spool_id,
              grams=round(offer["grams"],2),material=offer.get("material") or "",source=source,confirmed=confirmed)
    conn=await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        row=await (await conn.execute("""SELECT s.material FROM slot_assignments a JOIN spools s ON s.id=a.spool_id
                     WHERE a.printer_id=? AND ams_id=? AND slot_id=? AND s.id=? AND s.archived=0""",
                     (session.printer_id,*pair,spool_id))).fetchone()
        if (not row or hub._active_session is not session or session.finalized or session.parsed_3mf
                or not matches(plan,session,pair,spool_id,row["material"]) or (session.studio_plan and not confirmed)):
            return False
        plan["material"]=row["material"]
        cur=await conn.execute("""UPDATE prints SET studio_plan_json=? WHERE id=? AND printer_id=?
                                AND status='printing' AND grams_deducted=0""",
                               (json.dumps(plan),session.print_db_id,session.printer_id))
        if cur.rowcount!=1:
            return False
        await conn.commit()
        session.studio_plan=plan
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return True


async def discover(hub,session):
    if not session or session.finalized or session.studio_plan or session.parsed_3mf or hub._active_session is not session:
        return
    now=time.time()
    name=title_key(session.subtask_name)
    offers=[o for o in getattr(hub,"studio_offers",[]) if o["name"]==name and 0<=now-o["received"]<=6*3600]
    if sys.platform=="win32":
        offers.extend(await asyncio.to_thread(cached_slices,name,plate_number(hub.state),now))
    from . import repeat_plate
    nozzle = repeat_plate.fitted(hub.state)
    if nozzle:
        offers = [o for o in offers if str(o.get("nozzle")).replace(",", ".") == str(nozzle)]
    if not offers and session.ams_type == "ams_lite":
        await repeat_plate.discover(hub, session)
    if len(offers)!=1:
        return
    a=hub.state.get("active_slot") or {}
    pair=(a.get("ams_id"),a.get("slot_id"))
    if not await attach(hub,session,offers[0],session.slot_snapshot.get(pair),"studio",False):
        await repeat_plate.discover(hub, session)
