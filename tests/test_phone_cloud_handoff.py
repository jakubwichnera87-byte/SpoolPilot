"""One PC record is completed on the phone after shutdown. All accounts and responses are simulated."""
import json
import sqlite3
from pathlib import Path

import httpx
import pytest

from tests._cdp_browser import AndroidStaticServer, IsolatedSpoolPilotServer


def test_offline_phone_handoff_and_return(tmp_path):
    runtime = pytest.importorskip("playwright.sync_api")
    sample = json.loads((Path(__file__).parent / "fixtures/cloud_tasks_grams.json").read_text())["phone_handoff"]
    with IsolatedSpoolPilotServer(tmp_path) as server, AndroidStaticServer() as mobile, \
            httpx.Client(base_url=server.base_url, trust_env=False) as api, runtime.sync_playwright() as pw:
        api.patch("/api/settings", json={"language":"pl","waste_multiplier_pct":0,"per_print_overhead_g":0}).raise_for_status()
        with sqlite3.connect(server.db_path) as db:
            db.execute("INSERT INTO printers(id,name,model,serial_number,ams_type,is_active) "
                       "VALUES(5,'P','A1','MOBILE-SIM','ams_lite',1)")
            db.execute("INSERT INTO spools(id,material,rgba,weight_used) VALUES(10,'PLA','008844FF',76)")
            db.execute("INSERT INTO slot_assignments(printer_id,ams_id,slot_id,spool_id,manual_lock,updated_at) "
                       "VALUES (5,0,1,10,1,'2026-03-05 00:00:00')")
            db.execute("INSERT INTO prints(id,printer_id,title,status,source,subtask_id,reported_task_id,started_at,"
                       "active_feed_json,filament_grams,planned_grams,notes) VALUES(31,5,?,'printing','lan','777',"
                       "'888','2026-03-06 10:00:00',?,45,45,'retain')",
                       (sample["open"]["title"], json.dumps(dict(version=1,slots=[[0,1,10]],changes=[],
                                                               materials=[[0,1,"PLA"]],swaps=[]))))
        bundle = api.get("/api/mobile/bundle?full_export=true&lang=pl").raise_for_status().json()
        assert bundle["prints"][0]["running_feed"] == sample["open"]["running_feed"]
        bundle["cloud"] = dict(token="simulation",uid="test",authenticated=True,region="global")
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 375, "height": 800})
        page.set_default_timeout(12000)
        pc = "http://127.0.0.1:9809"
        pair = dict(connectionMode="auto",pcBaseUrl=pc,pairToken="local-test")
        for k,v in (("pairing",pair),("snapshot",bundle)):
            page.add_init_script(f'localStorage.spoolpilot_v10_{k} ??= JSON.stringify({json.dumps(v)})')
        online = False

        def respond(route):
            url = route.request.url
            if url.startswith(mobile.base_url + "/"):
                return route.continue_()
            headers = {"Access-Control-Allow-Origin":"*","Access-Control-Allow-Headers":"*",
                       "Access-Control-Allow-Methods":"GET, OPTIONS"}
            if route.request.method == "OPTIONS":
                return route.fulfill(status=204, headers=headers)
            if url.startswith("https://api.bambulab.com/v1/user-service/my/tasks"):
                return route.fulfill(json={"hits":[sample["task"],sample["task"]]}, headers=headers)
            if online and url.startswith(pc+"/api/"):
                return route.fulfill(json=api.get(url[len(pc):]).json(),headers=headers)
            route.abort()

        page.route("**/*",respond)
        page.goto(mobile.index_url)
        tid=page.get_by_test_id
        tid("screen-dashboard").wait_for()
        tid("mob-nav-settings").click()
        sync=page.get_by_role("button",name="Synchronizuj chmurę",exact=True)
        read = "JSON.parse(localStorage.spoolpilot_v10_snapshot)"
        check = "s=>s.spools[0].remaining_g===879 && s.prints.length===1 && s.prints[0].id===31 && s.prints[0].status==='completed' && s.prints[0].notes==='retain'"
        sync.click()
        page.wait_for_function(f"() => ({check})({read})")
        with page.expect_response("**/my/tasks?*"):
            sync.click()
        page.reload()
        tid("mob-nav-history").click()
        tid("history-print-row").wait_for()
        assert page.evaluate(f"({check})({read})")
        # Server stock has not been touched by phone-local bookkeeping.
        with sqlite3.connect(server.db_path) as db:
            assert db.execute("SELECT weight_used FROM spools WHERE id=10").fetchone()==(76,)
            db.execute("UPDATE prints SET status='completed',grams_deducted=1,cloud_task_id='888' WHERE id=31")
            db.execute("UPDATE spools SET weight_used=121 WHERE id=10")
        online=True
        with page.expect_response("**/mobile/bundle?*"):
            page.reload()
        tid("mob-nav-history").click()
        tid("history-print-row").wait_for()
        assert page.evaluate(f"({check})({read})")
        browser.close()
