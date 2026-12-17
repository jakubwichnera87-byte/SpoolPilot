"""TLS loopback A1, with synthetic account data only."""
import ftplib
import zipfile
from unittest.mock import AsyncMock

import pytest

from backend import bambu_cloud, db
from backend.printer_hub import ActivePrintSession, PrinterHub
from backend.services import lan_ftps
from tests.simulators.bambu_lan_emulator import BambuImplicitFtpsServer, generate_self_signed_cert


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["refresh", "unknown", "wrong", "lan", "changed", "denied", "missing"])
async def test_bound_device_refresh_only_after_login_error(tmp_path, monkeypatch, case):
    for env in ("SPOOLPILOT_DATA_DIR","BAMBUSPOOL_DATA_DIR"):
        monkeypatch.setenv(env,str(tmp_path))
    monkeypatch.setenv("SPOOLPILOT_FAST_FTPS_FETCH","1")
    await db.init_db()
    conn = await db.get_db()
    server = BambuImplicitFtpsServer(*generate_self_signed_cert(tmp_path),"87654321",tmp_path/"sd",reject_prot_p=True)
    monkeypatch.setenv("SPOOLPILOT_FTPS_PORT",str(server.port))
    server.start()
    try:
        with zipfile.ZipFile(tmp_path/"sd"/"cache"/"Example.3mf","w") as archive:
            archive.writestr("Metadata/plate_1.gcode","; total layer number: 225\n; filament used [g] = 195.87\nG1 X1")
        initial = "87654321" if case=="denied" else "" if case=="missing" else "00000000"
        await conn.execute("INSERT INTO printers(id,name,model,ip_address,access_code,serial_number,is_active,lan_only) "
                           "VALUES(1,'Test','A1 Mini','127.0.0.1',?,'TEST',1,?)",(initial,int(case=="lan")))
        await conn.execute("INSERT INTO prints(id,printer_id,title,status) VALUES(1,1,'Example','printing')")
        await db.set_setting(conn,"bambu_cloud_token","simulation")
        await conn.commit()
        hub=PrinterHub()
        hub.state.update(printer_id=1,serial_number="TEST",lan_only=case=="lan",gcode_state="RUNNING")
        sess=ActivePrintSession(print_db_id=1,printer_id=1,subtask_id="123",subtask_name="Example",
                                gcode_file="plate_1.gcode",total_layers=225)
        hub._active_session=sess
        async def list_devices(*args):
            if case=="changed":
                await conn.execute("UPDATE printers SET access_code='saved-by-user' WHERE id=1")
                await conn.commit()
            return [{"dev_id":"OTHER","dev_access_code":"87654321"}] + ([] if case=="unknown" else
                    [{"dev_id":"TEST","dev_access_code":"11111111" if case=="wrong" else "87654321"}])
        mock=AsyncMock(side_effect=list_devices)
        monkeypatch.setattr(bambu_cloud,"get_bound_devices",mock)
        if case=="denied":
            def no_data(*args,**kwargs):
                raise ftplib.error_perm("530 Access refused")
            monkeypatch.setattr(lan_ftps.ImplicitBambuFTPS,"retrbinary",no_data)
        await hub._fetch_and_parse_active_3mf(sess)
        saved=(await conn.execute_fetchall("SELECT access_code FROM printers WHERE id=1"))[0][0]
        if case in ("refresh","missing"):
            assert sess.ftps_status=="ready" and saved=="87654321"
            assert sess.parsed_3mf.total_grams==195.87
            assert tuple((await conn.execute_fetchall("SELECT planned_grams,grams_deducted FROM prints"))[0])==(195.87,0)
        else:
            assert sess.ftps_status==("denied" if case=="denied" else "auth")
            assert saved==("saved-by-user" if case=="changed" else initial)
            assert sess.parsed_3mf is None
        assert mock.await_count==(0 if case in ("lan","denied") else 1)
        assert not server.uploaded_files
    finally:
        server.stop()
        await conn.close()


@pytest.mark.asyncio
async def test_partial_cloud_page_does_not_erase_current_job():
    hub=PrinterHub()
    hub.state.update(printer_id=7,serial_number="TEST",task_id="123",subtask_id="10")
    sess=ActivePrintSession(print_db_id=5,printer_id=7,subtask_id="10",task_id="123")
    hub._active_session=sess
    task=dict(id=123,deviceId="TEST",weight=60,status=1)
    await hub.accept_cloud_tasks([task])
    await hub.accept_cloud_tasks([dict(task,id=456)])
    assert sess.cloud_plan.total==60
    await hub.accept_cloud_tasks([dict(task,status=3)])
    assert sess.cloud_plan is None
