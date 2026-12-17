import json
from pathlib import Path
import subprocess
import sys
import zipfile

import httpx
import pytest

from backend import db
from backend.main import app
from backend.services import studio_plan
from scripts import spoolpilot_mcp as mcp


def test_read_only_stdio():
    cases = [{"id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}},
             {"method":"notifications/initialized"},{"id":2,"method":"tools/list"},
             {"id":3,"method":"tools/call","params":{"name":"printer_status","arguments":{"url":"not accepted"}}},
             {"id":4,"method":"tools/call","params":{"name":"stop_print"}}]
    result = subprocess.run([sys.executable, mcp.__file__],input="".join(
        json.dumps(dict(r,jsonrpc="2.0"))+"\n" for r in cases),text=True,capture_output=True,timeout=10,check=True)
    init,listing,extra,stop = map(json.loads,result.stdout.splitlines())
    assert init["result"]["capabilities"]=={"tools":{"listChanged":False}}
    assert {t["name"] for t in listing["result"]["tools"]}==set(mcp.TOOLS)
    assert extra["error"]["code"]==stop["error"]["code"]==-32602


@pytest.mark.asyncio
async def test_local_diagnostics(tmp_path,monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR",str(tmp_path))
    await db.init_db()
    from backend.routers.debug import hub
    monkeypatch.setitem(hub.state,"serial_number","PRIVATE")
    monkeypatch.setitem(hub.state,"subtask_name","PRIVATE")
    headers={"X-SpoolPilot-Local":"1"}
    for ip in ("127.0.0.1","192.168.10.11"):
        transport=httpx.ASGITransport(app=app,client=(ip,40001))
        async with httpx.AsyncClient(transport=transport,base_url="http://127.0.0.1") as api:
            path="/api/system/local-diagnostics"
            assert (await api.get(path)).status_code==403
            assert (await api.get(path,headers=dict(headers,Origin="https://example.org"))).status_code==403
            res=await api.get(path,headers=headers)
            assert res.status_code==(200 if ip=="127.0.0.1" else 403)
            if ip=="127.0.0.1":
                assert "PRIVATE" not in res.text
                assert {k:set(v) for k,v in res.json().items()}=={k:set(meta[1]) for k,meta in mcp.TOOLS.items()}
            offer=dict(name="Calibration.gcode",grams=195.87,layers=225)
            assert (await api.post("/api/studio/offer",json=offer,headers=headers)).status_code==(200 if ip=="127.0.0.1" else 403)


def test_plate_reader_and_windows_cache(tmp_path,monkeypatch):
    text=b"; total layer number: 225\n; filament_type = PLA\n; filament used [g] = 195.87\nG1 X1"
    path=tmp_path/"Assembly.gcode"
    path.write_bytes(text)
    result=studio_plan.inspect_slice(path)
    assert result["grams"]==195.87 and result["layers"]==225 and result["material"]=="PLA"
    monkeypatch.setattr(studio_plan,"cache_roots",lambda:[tmp_path])
    now=path.stat().st_mtime
    assert len(studio_plan.cached_slices("assembly",None,now))==1
    assert not studio_plan.cached_slices("assembly",None,now+7*3600)
    assert path.read_bytes()==text
    path.write_bytes(text.replace(b"195.87",b"10, 185.87"))
    assert studio_plan.inspect_slice(path) is None
    archive=tmp_path/"project.gcode.3mf"
    with zipfile.ZipFile(archive,"w") as z:
        z.writestr("Metadata/plate_1.gcode",text.replace(b"195.87",b"27"))
        z.writestr("Metadata/plate_2.gcode",text)
    assert studio_plan.inspect_slice(archive) is None
    assert studio_plan.inspect_slice(archive,2)["grams"]==195.87


@pytest.mark.asyncio
async def test_mixed_history_cannot_train_physical_empty(tmp_path,monkeypatch):
    from backend import core
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR",str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR",str(tmp_path))
    await db.init_db()
    c=await db.get_db()
    try:
        await c.execute("INSERT INTO spools(id,material,weight_used) VALUES(1,'PLA',970)")
        await c.execute("INSERT INTO prints(id,title,slot_breakdown_json) VALUES(1,'Test',?)",
                        (json.dumps([dict(spool_id=1,filament_type="PETG")]),))
        await c.execute("INSERT INTO spool_usage_logs(spool_id,print_id,grams_used) VALUES(1,1,970)")
        await c.commit()
        result=await core._finish_spool_impl(1)
        assert result["waste_calibration"]==dict(updated=False,reason="material_conflict")
        assert (await core._finish_spool_impl(1))["already_archived"]
        assert not int((await db.get_all_settings(c)).get("waste_calibration_samples") or 0)
    finally:
        await c.close()


@pytest.mark.asyncio
async def test_ftps_diagnostics_and_live_retry(tmp_path,monkeypatch):
    import asyncio
    import ftplib
    from backend import core
    from backend.services import lan_ftps
    from backend.printer_hub import ActivePrintSession, PrinterHub, download_print_3mf
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR",str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR",str(tmp_path))
    monkeypatch.setenv("SPOOLPILOT_FAST_FTPS_FETCH","1")
    await db.init_db()
    c=await db.get_db()
    reports=[]
    await download_print_3mf(dest_dir=tmp_path,report=reports.append)
    await download_print_3mf(ip_address="test",dest_dir=tmp_path,report=reports.append)
    assert reports==["missing_ip","missing_code"]
    hub=PrinterHub()
    monkeypatch.setattr(core,"hub",hub)
    session=ActivePrintSession(print_db_id=1,printer_id=1,subtask_name="Test file",gcode_file="plate_1.gcode",
        total_layers=225,slot_snapshot={(0,1):2},active_trays_seen=[(0,1)],ftps_attempted=True,ftps_running_retried=True)
    hub._active_session=session
    hub.state.update(printer_id=1,subtask_name="Test file",gcode_state="RUNNING",total_layers=225,current_layer=4,
                     progress_pct=23,active_slot={"ams_id":0,"slot_id":1})
    state="auth"
    calls=[]
    async def download(ip,code,path,out,**kw):
        calls.append(path)
        if state=="auth":
            raise ftplib.error_perm("530 denied")
        if state=="network":
            raise ConnectionRefusedError()
        if state=="missing":
            raise ftplib.error_perm("550 no file")
        with zipfile.ZipFile(out,"w") as archive:
            count=5 if state=="mismatch" else 225
            archive.writestr("Metadata/plate_1.gcode",f"; total layer number: {count}\n; filament used [g] = 195.87\nG1 X1")
        return out
    async def listing(*args,**kw):
        return [dict(name="Test file older.3mf",path="/cache/older.3mf"),dict(name="plate_1.3mf",path="/plate_1.3mf")]
    from unittest.mock import AsyncMock
    hint=AsyncMock(return_value={"plate":1,"grams":86})
    monkeypatch.setattr(lan_ftps,"ftps_slice_hint",hint)
    monkeypatch.setattr(lan_ftps,"ftps_download_file",download)
    monkeypatch.setattr(lan_ftps,"ftps_list_files",listing)
    try:
        await c.execute("INSERT INTO printers(id,name,model,ip_address,access_code,serial_number) VALUES(1,'Test','A1','test','mock','TEST')")
        await c.execute("INSERT INTO prints(id,printer_id,title,status) VALUES(1,1,'Test file','printing')")
        await c.commit()
        for state,expected in [("auth","auth"),("network","network"),("missing","missing_file"),("mismatch","mismatch")]:
            await hub._fetch_and_parse_active_3mf(session)
            assert session.ftps_status==expected and session.ftps_retry_at>0 and not session.parsed_3mf
        hint.assert_awaited_once_with("test","mock","A1",1)
        assert "/cache/older.3mf" not in calls and "/plate_1.3mf" not in calls
        state="ready"
        previous=len(calls)
        await hub._update_active_session_metrics()
        assert len(calls)==previous
        session.ftps_retry_at=1
        await hub._update_active_session_metrics()
        await hub._update_active_session_metrics()
        for _ in range(100):
            await asyncio.sleep(.025)
            if session.parsed_3mf and not session.ftps_in_flight:
                break
        assert session.ftps_status=="ready" and len(calls)==previous+1
        assert session.parsed_3mf.total_grams==195.87 and not session.ftps_retry_at
        assert tuple((await c.execute_fetchall("SELECT planned_grams,grams_deducted FROM prints"))[0])==(195.87,0)
        reel=dict(id=2,material="PLA",remaining_g=924,brand="Sim",rgba="008844FF",label_weight=1000)
        info=core._compute_active_print_filament(hub.state,[dict(ams_id=0,slot_id=1,title="A2",spool=reel)],
                   [reel],[],settings={"waste_multiplier_pct":"0","per_print_overhead_g":"0"})
        assert info["plan_source"]=="3mf" and info["plate_grams"]==195.87 and info["spool_after_g"]==728.1
    finally:
        await c.close()


def test_active_slice_info_only_for_review():
    from backend.services.lan_ftps import slice_hint
    data=b'<config><plate><metadata key="index" value="2"/><filament type="PLA" used_g="195.87"/></plate></config>'
    assert slice_hint(data,2)["grams"]==195.87
    assert slice_hint(data,1) is None
    assert slice_hint(data.replace(b"</plate>",b'<filament used_g="7"/></plate>'),2) is None
    assert slice_hint(data.replace(b"195.87",b"nan"),2) is None


@pytest.mark.asyncio
async def test_real_ftps_late_cache_on_a1(tmp_path,monkeypatch):
    from tests.simulators.bambu_lan_emulator import BambuImplicitFtpsServer,generate_self_signed_cert
    from backend.services.lan_ftps import ftps_slice_hint, ftps_find_and_download_active_3mf
    from backend.threemf import parse_3mf_file
    sd=tmp_path/"sd"
    server=BambuImplicitFtpsServer(*generate_self_signed_cert(tmp_path),"test",sd,reject_prot_p=True)
    monkeypatch.setenv("SPOOLPILOT_FTPS_PORT",str(server.port))
    server.start()
    try:
        md=sd/"data"/"Metadata"
        md.mkdir(parents=True)
        (md/"slice_info.config").write_bytes(
            b'<config><plate><metadata key="index" value="2"/><filament type="PLA" used_g="195.87"/></plate></config>')
        reasons=[]
        args=dict(ip_address="127.0.0.1",access_code="test",subtask_name="Test plate",
                  gcode_file="/data/Metadata/plate_2.gcode",dest_dir=tmp_path/"desktop",model="A1 mini",
                  report=reasons.append)
        assert await ftps_find_and_download_active_3mf(**args) is None
        assert reasons==["missing_file"]
        hint=await ftps_slice_hint("127.0.0.1","test","A1 mini",2)
        assert hint["grams"]==195.87
        with zipfile.ZipFile(sd/"cache"/"Test plate.3mf","w") as archive:
            archive.writestr("Metadata/plate_1.gcode","; filament used [g] = 62")
            archive.writestr("Metadata/plate_2.gcode","; filament used [g] = 195.87")
        saved=await ftps_find_and_download_active_3mf(**args)
        assert parse_3mf_file(saved,2).total_grams==195.87
        assert server.prot_c_attempts and not server.uploaded_files
    finally:
        server.stop()
