"""Cross-feature checks with an isolated PC database and real HTTP handlers."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db


@pytest.fixture
def inventory(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as client:
        yield client, path


def post(api, url, **data):
    res = api.post(url, json=data)
    assert res.status_code == 200, res.text
    return res.json()


def spool(api, used=0):
    return post(api, "/api/spools", brand="Bambu Lab", material="PLA", subtype="Basic",
                color_name="Black", rgba="000000FF", label_weight=1000, core_weight=231.5,
                cost_per_kg=72.5, weight_used=used)["id"]


def test_weigh_tare_zero_and_undo_after_weigh(inventory):
    api, db = inventory
    sid = spool(api, 100)
    uri = f"/api/spools/{sid}"
    for data in ({"gross_weight_g": -1}, {"core_weight_g": -1, "gross_weight_g": 10},
                 {"remaining_filament_g": "NaN"}, {"remaining_filament_g": "Infinity"}):
        assert api.post(uri + "/weigh", json=data).status_code == 422
    assert api.post(uri + "/weigh", json={}).status_code == 400
    calibrated = post(api, uri + "/calibrate-tare", new_full_gross_g=1000, reset_used_to_zero=False)
    assert calibrated["remaining_g"] == 900 and calibrated["core_weight"] == 0
    assert post(api, uri + "/weigh", gross_weight_g=600)["remaining_g"] == 600
    weighed = post(api, uri + "/weigh", gross_weight_g=889.6, core_weight_g=237.5)
    assert weighed["remaining_g"] == 652.1
    snap = post(api, uri + "/finish")["undo_snapshot"]
    assert api.get("/api/spools").json() == []
    assert post(api, uri + "/undo-finish", **snap)["spool"]["remaining_g"] == 652.1
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT core_weight,weight_used,archived FROM spools").fetchall() == [(237.5,347.9,0)]
        assert not con.execute("SELECT * FROM spool_usage_logs").fetchall()


def test_cancel_restart_complete_and_delete_dryer(inventory):
    api, db = inventory
    uri = f"/api/spools/{spool(api)}"
    for hours in (0, 0.1, 80):
        assert api.post(uri + "/dryer/start", json={"duration_hours": hours}).status_code == 422
    post(api, uri + "/dryer/start", temp_c=48, duration_hours=2.5)
    post(api, uri + "/dryer/stop", complete=False)
    assert api.get(uri + "/drying-logs").json() == []
    post(api, uri + "/dryer/start", temp_c=55, duration_hours=4)
    for _ in range(2):
        post(api, uri + "/dryer/stop", complete=True, notes="test")
    logs = api.get(uri + "/drying-logs").json()
    assert len(logs) == 1 and logs[0]["temp_c"] == 55 and logs[0]["notes"] == "test"
    assert api.delete(f"/api/drying-logs/{logs[0]['id']}").status_code == 200
    post(api, uri + "/snooze-drying", days=2)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT last_dried_at,drying_until,drying_snoozed_until IS NOT NULL FROM spools").fetchone() == (None,None,1)


def test_partial_mixed_shopping_receipts(inventory):
    api, db = inventory
    sid = spool(api)
    item = post(api, "/api/shopping-list", material="PLA", source_spool_id=sid, refill_qty=2,
                spool_qty=2, color_hex="#FEC600", label_weight=750)
    uri = f"/api/shopping-list/{item['id']}/to-stock"
    for count, refill, expected in [(1,True,(1,0,3)),(2,False,(0,2,1)),(2,True,(1,0,0))]:
        batch = post(api, uri, count=count, prefer_refill=refill)
        assert tuple(batch[k] for k in ("refill_added","with_spool_added","remaining_qty")) == expected
    assert api.post(uri, json={}).status_code == 404
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT is_refill, label_weight, core_weight, cost_per_kg, rgba FROM spools WHERE id!=? ORDER BY id", (sid,)).fetchall() == [
            (r,750,231.5,72.5,"FEC600FF") for r in (1,0,0,1)]


def test_maintenance_hours_scoped_to_printer(inventory):
    api, db = inventory
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO printers(name,model,serial_number,is_active) VALUES ('Second','A1','QA2',0)")
    task = post(api, "/api/maintenance", printer_id=1, name="Test", interval_hours=25)["id"]
    for h, status in [(10,"ok"),(20,"soon"),(25,"due")]:
        assert api.patch("/api/printer/hours-offset", json={"print_hours_offset":h,"printer_id":1}).status_code == 200
        details = api.get("/api/maintenance?printer_id=1").json()
        assert next(row for row in details["items"] if row["id"] == task)["status"] == status
    assert post(api, f"/api/maintenance/{task}/perform", notes="Done")["hours_at_maintenance"] == 25
    assert api.get("/api/maintenance?printer_id=2").json()["total_hours"] == 0
    details = api.get("/api/maintenance?printer_id=1").json()
    assert next(row for row in details["items"] if row["id"] == task)["hours_remaining"] == 25
    assert details["logs"][0]["notes"] == "Done"
    assert api.get("/api/maintenance?printer_id=5000").status_code == 404


@pytest.mark.parametrize("mode, grams", [("keep",20),("max",32),("sum",52)])
def test_merge_keeps_history_links_and_external_holder(inventory, mode, grams):
    api, db = inventory
    keep, old = spool(api, 20), spool(api, 32)
    post(api, f"/api/spools/{old}/dry", duration_hours=3, temp_c=53)
    with sqlite3.connect(db) as con:
        con.execute("UPDATE printers SET mounted_spool_id=?", (old,))
        con.execute("INSERT INTO prints(title,slot_breakdown_json) VALUES ('Two',?)",
                    (json.dumps([{"spool_id":old,"grams":32},{"history_spool_id":old,"grams":4}]),))
    moved = post(api, "/api/spools/merge", keep_spool_id=keep, merge_spool_id=old, weight_mode=mode)
    assert moved["weight_used"] == grams and moved["moved_drying_logs"] == 1
    with sqlite3.connect(db) as con:
        rows = json.loads(con.execute("SELECT slot_breakdown_json FROM prints").fetchone()[0])
        assert rows == [{"spool_id":keep,"grams":32},{"history_spool_id":keep,"grams":4}]
        assert con.execute("SELECT mounted_spool_id FROM printers").fetchone()[0] == keep
        assert con.execute("SELECT last_dried_hours,last_dried_temp FROM spools").fetchone() == (3,53)
        assert not con.execute("PRAGMA foreign_key_check").fetchall()


def test_merge_prefers_kept_ams_and_does_not_drop_running_timer(inventory):
    api, db = inventory
    keep, old = spool(api), spool(api)
    for sid, ams in [(keep, 0), (old, 255)]:
        post(api, "/api/slots/assign", spool_id=sid, ams_id=ams, slot_id=0)
        post(api, f"/api/spools/{sid}/dryer/start", duration_hours=2, temp_c=48)
    data = dict(keep_spool_id=keep, merge_spool_id=old)
    assert api.post("/api/spools/merge", json=data).status_code == 409
    assert len(api.get("/api/spools").json()) == 2
    post(api, f"/api/spools/{keep}/dryer/stop", complete=False)
    post(api, "/api/spools/merge", **data)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT mounted_spool_id FROM printers").fetchone()[0] is None
        assert con.execute("SELECT ams_id,spool_id FROM slot_assignments").fetchall() == [(0,keep)]
        assert con.execute("SELECT drying_target_temp,drying_until IS NOT NULL FROM spools").fetchone() == (48,1)


def test_dryer_duration_and_stale_stop_do_not_apply_to_new_session(inventory):
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    api, db = inventory
    sid = spool(api)
    uri = f"/api/spools/{sid}"
    now = datetime.now(timezone.utc).replace(microsecond=0)
    cases = json.loads((Path(__file__).parent / "fixtures/dryer_sessions.json").read_text())
    for i, sample in enumerate(cases):
        start = (now - timedelta(minutes=sample["elapsed"])).isoformat()
        post(api, uri + "/dryer/start", started_at=start, duration_hours=sample["target"]/60, temp_c=48)
        if sample["remaining"]:
            post(api, uri + "/dryer/stop", complete=True, completed_at=now.isoformat())
        logs = api.get(uri + "/drying-logs").json()
        assert len(logs) == i+1
        assert round(max(logs, key=lambda x:x["id"])["duration_hours"]*60) == sample["logged"]
    post(api, uri + "/dryer/start", started_at=now.isoformat(), duration_hours=3, temp_c=55)
    post(api, uri + "/dryer/start", started_at=now.isoformat(), duration_hours=6, temp_c=55)
    old = (now - timedelta(hours=4)).isoformat()
    ops = [{"op_id":f"old-{i}","kind":kind,"spool_id":sid,"ts":old,**data}
           for i,(kind,data) in enumerate([("dryer_start",{"duration_hours":2,"started_at":old}),
                                           ("dryer_stop",{"complete":True}),("dryer_stop",{"complete":False})])]
    post(api, "/api/mobile/sync-ops", ops=ops)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM spool_drying_logs").fetchone()[0] == len(cases)
        assert con.execute("SELECT ROUND((julianday(drying_until)-julianday(drying_started_at))*24,1) FROM spools").fetchone()[0] == 6


def test_centigram_weigh_parity_and_reopen(inventory):
    from pathlib import Path
    api, db = inventory
    cases = json.loads((Path(__file__).parent / "fixtures/precision_accounting_v2.json").read_text())
    for case in cases["weigh_cases"]:
        sid = spool(api, 347.88)
        uri = f"/api/spools/{sid}/weigh"
        for _ in range(2):
            r = post(api, uri, gross_weight_g=case["gross"], core_weight_g=case["core"])
            assert r["weight_used"] == case["used"] and r["label_weight"] == case["after_label"]
            assert "waste_calibration" in r
        with sqlite3.connect(db) as con:
            assert con.execute("SELECT grams_used_since_last_weigh, weight_used FROM spools WHERE id=?", (sid,)).fetchone() == (0,case["used"])


def test_mounted_external_and_ams_sync_without_printer(inventory):
    api, db = inventory
    sid = spool(api)
    assert api.post("/api/printer/mount-spool", json={"spool_id":sid+100}).status_code == 404
    post(api, "/api/printer/mount-spool", spool_id=sid)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT ams_id,slot_id,spool_id FROM slot_assignments").fetchall() == [(255,0,sid)]
        assert con.execute("SELECT mounted_spool_id FROM printers").fetchone()[0] == sid
    post(api, "/api/ams/sync-now", unlock_slots=False, request_pushall=False)
    assert post(api, "/api/spools/cleanup-orphans")["removed_slot_assignments"] == 0
    post(api, "/api/slots/unassign", ams_id=255, slot_id=0)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM slot_assignments").fetchone()[0] == 0
        assert con.execute("SELECT mounted_spool_id FROM printers").fetchone()[0] is None
    assert not post(api, "/api/spools/calibration-apply")["applied"]
    assert api.get("/api/spools/calibration-preview").is_success


def test_catalog_custom_materials_and_dryer_clock(inventory):
    api, db = inventory
    data = {"manufacturer":"Lab", "material":"PLA Silk", "color_name":"Niebieski"}
    assert api.post("/api/catalogs/colors",json={**data, "hex_color":"#GGAABB"}).status_code == 422
    for hex_code in ["#AABBCC", "#020304"]:
        r = post(api,"/api/catalogs/colors",**data,hex_color=hex_code)
        assert r["color"]["hex_color"].lstrip("#").upper() == hex_code[1:]
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM color_catalog WHERE manufacturer='Lab'").fetchone()[0] == 1
    sid = spool(api)
    uri = f"/api/spools/{sid}/dryer"
    post(api,uri+"/start",duration_hours=.5,temp_c=47)
    sessions = api.get("/api/dryers/active").json()["active_dryers"]
    assert len(sessions) == 1 and sessions[0]["spool_id"] == sid
    assert 1790 < sessions[0]["drying_remaining_sec"] <= 1800
    post(api,uri+"/stop",complete=False)
    assert not api.get("/api/dryers/active").json()["active_dryers"]


def test_notifications_and_layer_clock(inventory, monkeypatch):
    from types import SimpleNamespace
    from backend.routers.dashboard import hub
    from backend.gcode_analysis import GcodeAnalysis
    api, _ = inventory
    uri = "/api/notifications"
    api.delete(uri)
    for _ in range(2):
        post(api, uri+"/test")
    assert api.get(uri).json()["unread"] == 2
    post(api,uri+"/read-all")
    box = api.get(uri).json()
    assert box["unread"] == 0 and len(box["items"]) == 2
    assert api.delete(uri).is_success and not api.get(uri).json()["items"]
    assert api.get("/api/printer/mqtt-capabilities").json()["ok"]
    uri = "/api/printer/layer-eta"
    ga = GcodeAnalysis(total_layers=20, layer_remaining_min={1:40, 11:20, 20:0})
    session = SimpleNamespace(gcode=ga,finalized=False)
    monkeypatch.setattr(hub,"_active_session",session)
    monkeypatch.setitem(hub.state,"gcode_state","PAUSE")
    monkeypatch.setitem(hub.state,"current_layer",1)
    monkeypatch.setitem(hub.state,"remaining_minutes",60)
    assert api.get(uri+"?layer=1").json()["reached"]
    assert api.get(uri+"?layer=21").status_code == 400
    assert api.get(uri+"?layer=6").json()["minutes"] == 15
    session.finalized=True
    assert not api.get(uri).json()["available"]


def test_bambuddy_import_twice_preserves_tare_and_history(inventory, tmp_path, monkeypatch):
    from backend.importer import import_from_bambuddy
    from backend.routers import prints
    api, db = inventory
    src = tmp_path / "bambuddy.db"
    with sqlite3.connect(src) as con:
        con.executescript("""
            CREATE TABLE spool(id INTEGER PRIMARY KEY,brand TEXT,weight_used REAL,core_weight REAL,cost_per_kg REAL);
            INSERT INTO spool VALUES (407,'Bambu',347.88,0,50);
            CREATE TABLE spool_usage_history(id INTEGER PRIMARY KEY,spool_id INTEGER,weight_used REAL,print_name TEXT);
            INSERT INTO spool_usage_history VALUES (127,407,20.89,'Wspornik');
        """)
    original = src.read_bytes()
    monkeypatch.setattr(prints, "import_from_bambuddy", lambda: import_from_bambuddy(tmp_path))
    for count in (1,0):
        report = post(api,"/api/import/bambuddy")
        assert report["ok"] and (report["spools"],report["usage_logs"]) == (count,count)
    assert src.read_bytes() == original
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT brand,weight_used,core_weight FROM spools").fetchall() == [("Bambu Lab",347.88,0)]
        assert con.execute("SELECT grams_used, cost_pln FROM spool_usage_logs").fetchall() == [(20.89,1.04)]


def test_patch_print_and_service_interval(inventory):
    api, db = inventory
    sid = spool(api)
    post(api,"/api/prints/manual",spool_id=sid,title="Demo",filament_grams=23.45,deduct_spool=True)
    with sqlite3.connect(db) as con:
        pid = con.execute("SELECT id FROM prints").fetchone()[0]
    change = {"is_favorite":True,"notes":"Czerwona","title":"Wydruk 1"}
    result = api.patch(f"/api/prints/{pid}",json=change).json()
    assert all(result[key]==value for key,value in change.items())
    assert api.post(f"/api/prints/{pid+999}/resync-cloud").status_code == 404
    assert not api.post(f"/api/prints/{pid}/resync-cloud").json()["ok"]
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT weight_used FROM spools").fetchone()[0] == 23.45
    task = post(api,"/api/maintenance",printer_id=1,name="Pasek",interval_hours=25)["id"]
    result = api.patch(f"/api/maintenance/{task}",json={"interval_hours":55,"enabled":False}).json()
    assert result["interval_hours"] == 55
