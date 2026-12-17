"""Simulated A1 mini / AMS Lite job announcements, no live cloud or printer."""
import hashlib
import io
from datetime import datetime, timedelta, timezone
import zipfile
from unittest.mock import AsyncMock

import pytest

from backend import db
from backend.printer_hub import ActivePrintSession, PrinterHub
from backend.services import job_file


def archive(grams=195.87):
    raw=io.BytesIO()
    with zipfile.ZipFile(raw,"w") as z:
        for n,weight in enumerate([7,grams],1):
            z.writestr(f"Metadata/plate_{n}.gcode",f"; total layer number: 225\n; filament used [g] = {weight}\n; filament_type = PLA\nG1 X1")
    return raw.getvalue()


def echo(blob, seconds=0):
    signed=(datetime.now(timezone.utc)-timedelta(seconds=seconds)).strftime("%Y%m%dT%H%M%SZ")
    url=("https://or-cloud-upload-prod.s3-accelerate.amazonaws.com/users/1/Test_2.3mf"
         f"?X-Amz-Date={signed}&X-Amz-Expires=3600&X-Amz-Signature="+"b"*64)
    return dict(command="project_file",subtask_name="Example",md5=hashlib.md5(blob,usedforsecurity=False).hexdigest().upper(),
                url=url,plate_idx=2,ams_mapping=[1])


def setup():
    hub=PrinterHub()
    hub.state.update(printer_id=1,serial_number="TEST",lan_only=False,gcode_state="RUNNING")
    sess=ActivePrintSession(print_db_id=1,printer_id=1,subtask_id="123",subtask_name="Example",
                            gcode_file="plate_2.gcode",total_layers=225)
    return hub,sess


def test_signed_scope():
    hub,sess=setup()
    data=echo(archive())
    cmd=job_file.announcement(hub.state,data)
    assert cmd.can_attach(hub.state,sess)
    assert "X-Amz" not in repr(cmd)
    assert job_file.announcement(hub.state,echo(b"",3700)) is None
    for swap in ["127.0.0.1","or-cloud-upload-prod.s3-accelerate.amazonaws.com.other.invalid",
                 "or-cloud-upload-prod.s3-accelerate.amazonaws.com@other.invalid","localhost:443"]:
        assert job_file.announcement(hub.state,dict(data,url=data["url"].replace(cmd.host,swap))) is None
    for mismatch in [dict(subtask_id=456),dict(subtask_name="Example 2"),dict(plate_idx=1)]:
        assert not job_file.announcement(hub.state,dict(data,**mismatch)).can_attach(hub.state,sess)
    assert not cmd.can_attach(dict(hub.state,serial_number="other"),sess)
    sess.max_layer=120
    assert not cmd.can_attach(hub.state,sess)
    assert job_file.announcement(hub.state,dict(data,subtask_id="123")).can_attach(hub.state,sess)
    assert not job_file.announcement(dict(hub.state,lan_only=True),data)
    assert not job_file.announcement(hub.state,dict(data,md5="0"*32))
    from dataclasses import replace
    assert not replace(cmd,received=cmd.received-360).can_attach(hub.state,sess)


@pytest.mark.asyncio
@pytest.mark.parametrize("case",["late","early","login","corrupt","redirect","too_large","disabled","lan","removed","local"])
async def test_job_echo_to_recoverable_plan(tmp_path,monkeypatch,case):
    from backend.services import lan_ftps
    for key in ("SPOOLPILOT_DATA_DIR","BAMBUSPOOL_DATA_DIR"):
        monkeypatch.setenv(key,str(tmp_path))
    monkeypatch.setenv("SPOOLPILOT_FAST_FTPS_FETCH","1")
    await db.init_db()
    hub,sess=setup()
    blob=archive()
    cmd=echo(blob)
    seen=[]
    if case=="local":
        cmd["url"]="ftp://printer/cache/Job%20A2.gcode.3mf"
        hub.state["lan_only"]=True

    class MockHTTPS:
        def __init__(self,host,timeout):
            assert host=="or-cloud-upload-prod.s3-accelerate.amazonaws.com"
        def request(self,method,path):
            assert method=="GET" and path.startswith("/users/1/")
            seen.append(True)
        def getresponse(self):
            if case=="removed":
                hub._active_session=None
            r=io.BytesIO(archive(12) if case=="corrupt" else blob)
            r.status=302 if case=="redirect" else 200
            r.length=job_file.LIMIT+1 if case=="too_large" else len(blob)
            return r
        def close(self):
            pass
    monkeypatch.setattr(job_file,"HTTPSConnection",MockHTTPS)
    conn=await db.get_db()
    try:
        await conn.execute("INSERT INTO printers(id,name,model,ip_address,access_code,serial_number,is_active,lan_only) "
                           "VALUES(1,'Test','A1 Mini','127.0.0.1','00000000','TEST',1,?)",(int(case in ("lan","local")),))
        await conn.execute("INSERT INTO prints(id,printer_id,title,status) VALUES(1,1,'Example','printing')")
        if case=="disabled":
            await db.set_setting(conn,"cloud_sync_enabled","false")
        await conn.commit()
        async def read(ip,code,path,dest,**kw):
            if case=="local":
                assert path.endswith("/Job A2.gcode.3mf")
                dest.write_bytes(blob if path=="/Job A2.gcode.3mf" else archive(20))
            else:
                import ftplib
                raise ftplib.error_perm("530 Login incorrect")
        monkeypatch.setattr(lan_ftps,"ftps_download_file",read)
        monkeypatch.setattr(lan_ftps,"ftps_list_files",AsyncMock(return_value=[]))
        if case!="early":
            hub._active_session=sess
            sess.ftps_attempted=True
        await hub._handle_mqtt_payload({"print":cmd})
        if case=="early":
            hub._active_session=sess
            hub._attach_project(sess)
        assert sess.ams_mapping==[1] and sess.mapping_from_command
        assert "X-Amz" not in str(hub.state) and "X-Amz" not in repr(sess)
        await hub._fetch_and_parse_active_3mf(sess)
        ok=case in ("late","early","login","local")
        assert bool(seen)==(case not in ("lan","disabled","local"))
        row=(await conn.execute_fetchall("SELECT planned_grams,grams_deducted FROM prints"))[0]
        assert not row[1]
        if ok:
            assert sess.ftps_status==("ready" if case=="local" else "cloud_3mf")
            assert sess.parsed_3mf.total_grams==195.87 and row[0]==195.87
            assert sess.path_3mf.is_file() and sess.resume_file_json
        else:
            assert sess.parsed_3mf is None and not row[0]
            assert not list((tmp_path/"temp").glob("*.3mf"))
        assert "X-Amz" not in str([dict(r) for r in await conn.execute_fetchall("SELECT * FROM prints")])
        if ok:
            sess.parsed_3mf=None
            sess.path_3mf=None
            sess.project_hint=None
            await hub._fetch_and_parse_active_3mf(sess)
            assert sess.ftps_status=="cached" and sess.parsed_3mf.total_grams==195.87
            assert len(seen)<=1
    finally:
        await conn.close()


def test_lite_preview_keeps_plate_mass_but_does_not_claim_a_wrong_reel(tmp_path, monkeypatch):
    from backend import core
    from backend.threemf import parse_3mf_file
    path=tmp_path/"plate.gcode.3mf"
    with zipfile.ZipFile(path,"w") as z:
        z.writestr("Metadata/plate_2.gcode","; total layer number: 225\n; filament used [g] = 0, 35\n; filament_type = PLA;PETG")
    hub,sess=setup()
    sess.ams_mapping=[-1,1]
    sess.parsed_3mf=parse_3mf_file(path,2)
    hub.state.update(current_layer=4,progress_pct=23,active_slot=dict(ams_id=0,slot_id=1))
    monkeypatch.setattr(core.hub,"_active_session",sess)
    for polymer, conflict in (("PLA",True),("PETG",False)):
        spool=dict(id=2,material=polymer,rgba="000000FF",remaining_g=500)
        info=core._compute_active_print_filament(hub.state,[dict(ams_id=0,slot_id=1,spool=spool)],[spool])
        assert info["plate_grams"]==35
        assert info["material_mismatch"] is conflict
        assert info["has_usage_estimate"] is not conflict
        if conflict:
            assert info["spool_live_g"]==info["spool_after_g"]==500
