"""Manual print mobile receipts and dependent changes before the first reconnect."""
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

DATA = json.loads((Path(__file__).parent / "fixtures/manual_print.json").read_text())


def test_manual_offline_reconnect_then_star_and_remove(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        api.patch("/api/settings", json=DATA["settings"]).raise_for_status()
        stock = {"kind": "spool_create", "op_id": "roll", "client_temp_id": -77, "spool_data": DATA["spool"]}
        print_op = {"kind": "print_manual", "op_id": "manual-1", "ts": "2026-03-04T20:01:02Z",
                    "print_data": {**DATA["draft"], "spool_id": -77}}
        fav = {"kind": "print_fav", "op_id": "fav1", "print_op_id": "manual-1", "is_favorite": True}
        delete = {"kind": "print_del", "op_id": "delete1", "print_op_id": "manual-1"}

        def sync(*ops):
            return api.post("/api/mobile/sync-ops", json={"ops": list(ops)}).raise_for_status().json()

        assert sync(fav, print_op)["unapplied_op_ids"] == ["fav1", "manual-1"]
        ack = sync(stock, print_op, fav)
        assert ack["applied"] == 3, ack
        assert sync(stock, print_op, fav)["skipped_duplicates"] == 3
        sid = ack["id_map"]["-77"]
        jobs = api.get("/api/prints").json()["items"]
        assert len(jobs) == 1
        job = jobs[0]
        assert job["is_favorite"] and job["completed_at"] == "2026-03-04 20:01:02"
        assert job["status"] == "failed" and job["notes"] == DATA["draft"]["notes"]
        assert job["slot_breakdown"][0]["spool_id"] == sid
        for key in ["energy_kwh", "energy_cost_pln", "duration_seconds", "cost_pln"]:
            assert job[key] == DATA["expected"][key]
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT grams_used FROM spool_usage_logs").fetchall() == [(34.59,)]
        assert sync(delete)["applied"] == 1
        assert sync(print_op, delete)["skipped_duplicates"] == 2
        assert not api.get("/api/prints").json()["items"]
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT weight_used FROM spools WHERE id=?", (sid,)).fetchone()[0] == DATA["expected"]["weight_used"]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_backfill_before_last_weigh_and_different_printer(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        sid = api.post("/api/spools", json=DATA["spool"]).json()["id"]
        when = DATA["historical"]
        with sqlite3.connect(path) as db:
            db.execute("UPDATE spools SET last_weighed_at=?, weight_used=300 WHERE id=?", (when["last_weighed_at"], sid))
            for n in [8, 12]:
                db.execute("INSERT INTO printers(id,name,model,serial_number,is_active,avg_watts) VALUES (?,?,?,?,?,?)",
                           (n, f"Workshop {n}", "A1", f"PR{n}", int(n == 8), 200))
        draft = {**DATA["draft"], "spool_id": sid, "completed_at": when["completed_at"], "printer_id": 8}
        op = dict(kind="print_manual", op_id="archive", print_data=draft, printer_serial="PR12")
        for serial, key in [("gone", "unapplied_op_ids"), ("PR12", "applied"), ("PR12", "skipped_duplicates")]:
            ack = api.post("/api/mobile/sync-ops", json={"ops": [{**op, "printer_serial": serial}]}).json()
            assert ack[key] == (["archive"] if serial == "gone" else 1)
        job, = api.get("/api/prints").json()["items"]
        assert job["printer_id"] == when["printer_id"] and job["started_at"] == "2025-03-29 22:00:00"
        assert not job["grams_deducted"] and job["energy_kwh"] == 0.25
        api.delete(f"/api/prints/{job['id']}?restore_grams=true").raise_for_status()
        newer = {**draft, "completed_at": "2025-04-04T20:01:02Z"}
        added = api.post("/api/prints/manual", json={**newer, "deduct_spool": False}).raise_for_status().json()
        assert not added["print"]["grams_deducted"] and added["print"]["printer_id"] == 8
        assert api.post("/api/prints/manual", json={**newer, "printer_id": 999}).status_code == 404
        assert api.post("/api/prints/manual", json={**newer, "completed_at": "broken"}).status_code == 422
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT weight_used FROM spools WHERE id=?", (sid,)).fetchone()[0] == 300
            assert db.execute("SELECT COUNT(*) FROM spool_usage_logs").fetchone()[0] == 0
        assert api.post("/api/prints/manual", json=newer).json()["print"]["grams_deducted"]
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT weight_used FROM spools WHERE id=?", (sid,)).fetchone()[0] == 334.59


def test_note_merge_retry_and_match_on_printer_history(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        sid = api.post("/api/spools", json=DATA["spool"]).json()["id"]
        create = dict(kind="print_manual", op_id="job", print_data={**DATA["draft"], "spool_id": sid})
        append = dict(kind="print_note", op_id="phone", print_op_id="job", notes=DATA["later_note"])
        def sync(*ops):
            return api.post("/api/mobile/sync-ops", json={"ops": list(ops)}).raise_for_status().json()
        assert sync(append)["unapplied_op_ids"] == ["phone"]
        assert sync(create)["applied"] == 1
        job, = api.get("/api/prints").json()["items"]
        route = f"/api/prints/{job['id']}/notes"
        desktop = {"op_id": "desktop", "note": "Na komputerze"}
        api.post(route, json=desktop).raise_for_status()
        assert sync(append)["applied"] == 1
        assert sync(append)["skipped_duplicates"] == 1
        assert api.post(route, json=desktop).json()["deduplicated"]
        assert api.post(route, json={"op_id": "blank", "note": "  "}).status_code == 422
        assert api.post(route, json={"op_id": "wrong", "title": "Another", "note": "xx"}).status_code == 404
        missing = dict(kind="print_note", op_id="missing", cloud_task_id="other", print_id=job["id"], notes="x")
        assert sync(missing)["unapplied_op_ids"] == ["missing"]
        restored, = api.get("/api/backup/export-json").json()["prints"]
        assert restored["notes"] == "\n".join([DATA["draft"]["notes"], "Na komputerze", DATA["later_note"]])
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT grams_used FROM spool_usage_logs").fetchall() == [(DATA["draft"]["filament_grams"],)]


def test_manual_retry_when_ack_is_lost_after_commit(tmp_path, monkeypatch):
    from backend.core import hub
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        sid = api.post("/api/spools", json=DATA["spool"]).json()["id"]
        payload = {"ops": [{"kind": "print_manual", "op_id": "lost-manual",
                            "print_data": {**DATA["draft"], "spool_id": sid}}]}
        previous = hub.broadcast

        async def offline(*args, **kwargs):
            raise OSError("Connection lost after commit")

        monkeypatch.setattr(hub, "broadcast", offline)
        try:
            api.post("/api/mobile/sync-ops", json=payload)
        except OSError:
            pass
        monkeypatch.setattr(hub, "broadcast", previous)
        assert api.post("/api/mobile/sync-ops", json=payload).json()["skipped_duplicates"] == 1
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM prints").fetchone()[0] == 1
            assert db.execute("SELECT COUNT(*) FROM spool_usage_logs").fetchone()[0] == 1


def test_paired_fallback_uses_same_receipt_as_offline_retry(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        sid = api.post("/api/spools", json={**DATA["spool"], "cost_per_kg": 0}).json()["id"]
        draft = {**DATA["draft"], "spool_id": sid, "op_id": "manual-retry"}
        first = api.post("/api/prints/manual", json=draft).raise_for_status().json()
        retry = api.post("/api/prints/manual", json=draft).raise_for_status().json()
        assert retry["deduplicated"] and first["id"] == retry["id"]
        assert first["print"]["cost_pln"] == 0
        op = {"kind": "print_manual", "op_id": draft["op_id"], "print_data": draft}
        assert api.post("/api/mobile/sync-ops", json={"ops": [op]}).json()["skipped_duplicates"] == 1
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM spool_usage_logs").fetchone()[0] == 1


def test_offline_queue_and_lan_fallback_race_for_one_receipt(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api, ThreadPoolExecutor(max_workers=3) as pool:
        sid = api.post("/api/spools", json=DATA["spool"]).json()["id"]
        for i in range(5):
            draft = {**DATA["draft"], "spool_id": sid, "op_id": f"manual-{i}"}
            ops = [{"kind": "print_manual", "op_id": draft["op_id"], "print_data": draft}]
            online = pool.submit(api.post, "/api/prints/manual", json=draft)
            sync = pool.submit(api.post, "/api/mobile/sync-ops", json={"ops": ops})
            retry = pool.submit(api.post, "/api/prints/manual", json=draft)
            responses = [req.result().raise_for_status().json() for req in (online, retry)]
            assert responses[0]["id"] == responses[1]["id"]
            ack = sync.result().raise_for_status().json()
            assert sum(int(not row.get("deduplicated")) for row in responses) + ack["applied"] == 1
            assert ack["skipped_duplicates"] + ack["applied"] == 1
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM prints").fetchone()[0] == 5
            assert db.execute("SELECT COUNT(*) FROM spool_usage_logs").fetchone()[0] == 5


def test_record_on_phone_and_reconnect_once(tmp_path):
    import httpx
    import pytest
    from urllib.parse import parse_qs, urlsplit
    from tests._cdp_browser import AndroidStaticServer, IsolatedSpoolPilotServer

    pw = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path) as server, AndroidStaticServer() as mobile, \
            httpx.Client(base_url=server.base_url, trust_env=False) as api, pw.sync_playwright() as runtime:
        key = parse_qs(urlsplit(api.get("/api/mobile/pair-info").json()["pair_url"]).query)["t"][0]
        pairing = {"pcBaseUrl": server.base_url, "pairToken": key, "connectionMode": "auto"}
        stock = DATA["spool"]
        snapshot = {"settings": DATA["settings"], "spools": [stock], "prints": []}
        api.post("/api/backup/import", json=snapshot).raise_for_status()
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 690})
        page.set_default_timeout(9000)
        page.add_init_script('localStorage.spoolpilot_v10_snapshot ??= JSON.stringify(' + json.dumps(snapshot) + ')')
        page.goto(mobile.index_url)
        page.context.set_offline(True)
        tid = page.get_by_test_id
        tid("mob-nav-history").click()
        tid("btn-add-manual-print").click()
        dialog = page.get_by_role("dialog")
        tid("manual-title").fill("Shelf bracket")
        tid("manual-spool").select_option("13")
        tid("manual-grams").fill("34.59")
        tid("manual-duration").fill("75")
        tid("manual-outcome").select_option("failed")
        tid("manual-notes").fill("Check first layer")
        assert "114,92 g" in tid("manual-balance").inner_text()
        tid("save-manual-print").click()
        dialog.wait_for(state="detached")
        tid("print-favorite").click()
        before = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_snapshot)")
        assert before["prints"][0]["is_favorite"]
        assert before["spools"][0]["weight_used"] == 635.08
        assert page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops).length") == 2
        tid("btn-expand-print").click()
        tid("append-note").click()
        tid("print-note-input").fill(DATA["later_note"])
        tid("print-note-save").click()
        pw.expect(tid("print-notes")).to_contain_text("Sprawdź PEI")
        tid("history-range").click()
        tid("notes-only").check()
        tid("input-history-search").fill("sprawdź")
        assert tid("history-print-row").count() == 1
        assert page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops).length") == 3
        page.context.set_offline(False)
        page.evaluate("pair => localStorage.setItem('spoolpilot_v10_pairing', JSON.stringify(pair))", pairing)
        page.reload()
        page.wait_for_function("() => JSON.parse(localStorage.spoolpilot_v10_snapshot).prints[0]?.id > 0")
        assert page.evaluate("localStorage.spoolpilot_v10_pending_ops") == "[]"
        stored = api.get("/api/backup/export-json").json()
        assert len(stored["prints"]) == 1
        assert stored["prints"][0]["is_favorite"]
        assert stored["prints"][0]["notes"] == "Check first layer\n" + DATA["later_note"]
        assert stored["spools"][0]["weight_used"] == 635.08
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()
