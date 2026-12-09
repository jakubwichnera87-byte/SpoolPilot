"""v8.3.7 regressions: non-Bambu drivers must not open phantom print sessions or split one print in two."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _mock_printers import Mock  # noqa: E402

from backend.drivers import create_printer_driver  # noqa: E402


def _status(kind: str, state: dict) -> object:
    m = Mock(kind)
    try:
        m.state.update(state)
        drv = create_printer_driver(kind, f"127.0.0.1:{m.port}", timeout_sec=2.0)
        return asyncio.run(drv.get_status())
    finally:
        m.close()


def test_prusalink_busy_without_job_is_idle_not_a_print() -> None:
    st = {"printer": {"state": "BUSY", "temp_nozzle": 25, "temp_bed": 25}}
    assert _status("prusalink", {"status": st}).state == "IDLE"  # homing / calibration
    st_att = {"printer": {"state": "ATTENTION"}}
    assert _status("prusalink", {"status": st_att}).state == "IDLE"
    # with an active job BUSY keeps meaning "preparing the print"
    job = {"id": 7, "progress": 0, "state": "BUSY", "file": {"name": "benchy.bgcode"}}
    assert _status("prusalink", {"status": {"printer": {"state": "BUSY"}}, "job": job}).state == "PREPARE"


def test_octoprint_resuming_stays_in_the_same_print() -> None:
    printer = {"state": {"text": "Resuming", "flags": {"resuming": True, "operational": True}}, "temperature": {}}
    job = {"job": {"file": {"name": "part.gcode"}}, "progress": {"completion": 40.0}}
    assert _status("octoprint", {"printer": printer, "job": job}).state == "RUNNING"


def test_octoprint_starting_with_job_is_prepare_and_idle_stays_idle() -> None:
    printer = {"state": {"text": "Starting", "flags": {"operational": True}}, "temperature": {}}
    job = {"job": {"file": {"name": "part.gcode"}}, "progress": {"completion": 0.0}}
    assert _status("octoprint", {"printer": printer, "job": job}).state == "PREPARE"
    idle = {"state": {"text": "Operational", "flags": {"operational": True, "ready": True}}, "temperature": {}}
    assert _status("octoprint", {"printer": idle, "job": {}}).state == "IDLE"


def test_moonraker_startup_is_not_a_print() -> None:
    from backend.drivers.moonraker_driver import MOONRAKER_STATE_MAP

    assert MOONRAKER_STATE_MAP["startup"] == "IDLE"


# --- logic: print deletion ----------------------------------------------------------------------------------------

import sqlite3  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main as main_mod

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = tmp_path / "_no_bambuddy"
    with TestClient(main_mod.app) as client:
        yield client, main_mod


def _insert_print(status: str = "completed", subtask_id: str = "", cloud_task_id: str | None = None) -> int:
    from backend.db import get_db_path

    con = sqlite3.connect(str(get_db_path()))
    try:
        cur = con.execute(
            "INSERT INTO prints (title, status, subtask_id, cloud_task_id, filament_grams) VALUES (?, ?, ?, ?, 10)",
            ("Benchy", status, subtask_id, cloud_task_id),
        )
        con.commit()
        return int(cur.lastrowid)
    finally:
        con.close()


def _tombstones() -> set[str]:
    from backend.db import get_db_path

    con = sqlite3.connect(str(get_db_path()))
    try:
        return {r[0] for r in con.execute("SELECT cloud_task_id FROM deleted_cloud_tasks")}
    finally:
        con.close()


def test_deleting_lan_print_tombstones_its_subtask_id(isolated_client) -> None:
    client, _ = isolated_client
    pid = _insert_print(subtask_id="987654321")
    assert client.delete(f"/api/prints/{pid}").status_code == 200
    assert "987654321" in _tombstones()
    pid0 = _insert_print(subtask_id="0")
    client.delete(f"/api/prints/{pid0}")
    assert "0" not in _tombstones()


def test_deleting_the_running_print_is_refused(isolated_client) -> None:
    client, main_mod = isolated_client
    from backend.printer_hub import ActivePrintSession

    pid = _insert_print(status="printing", subtask_id="111")
    prev = main_mod.hub._active_session  # the hub is process-global: earlier tests may have left a session
    try:
        main_mod.hub._active_session = ActivePrintSession(print_db_id=pid)
        assert client.delete(f"/api/prints/{pid}").status_code == 409
        main_mod.hub._active_session = None
        assert client.delete(f"/api/prints/{pid}").status_code == 200
    finally:
        main_mod.hub._active_session = prev


def test_deleting_print_removes_only_its_own_files(isolated_client, tmp_path) -> None:
    client, _ = isolated_client
    from backend.db import get_data_dir

    pid = _insert_print()
    dd = get_data_dir()
    for sub in ("archives", "photos", "thumbnails"):
        (dd / sub).mkdir(parents=True, exist_ok=True)
    own = [dd / "archives" / f"print_{pid}.gcode.3mf", dd / "photos" / f"finish_{pid}_20261129_120000.jpg", dd / "thumbnails" / f"lan_{pid}.png"]
    other = [dd / "photos" / f"finish_{pid + 1}_20261129_120000.jpg", dd / "archives" / f"print_{pid}0.gcode.3mf"]
    for f in own + other:
        f.write_bytes(b"x")
    assert client.delete(f"/api/prints/{pid}").status_code == 200
    assert not any(f.exists() for f in own)
    assert all(f.exists() for f in other)


# --- logic: stale progress during PREPARE, HMS language, printer delete guard ------------------------------------


def test_prepare_ignores_previous_jobs_progress(isolated_client) -> None:
    client, main_mod = isolated_client
    from backend.printer_hub import ActivePrintSession

    hub = main_mod.hub
    prev_sess, prev_state = hub._active_session, dict(hub.state)
    sess = ActivePrintSession()
    try:
        hub._active_session = sess
        hub.state.update(gcode_state="PREPARE", progress_pct=100, current_layer=250, total_layers=250, subtask_name="", gcode_file="")
        client.portal.call(hub._update_active_session_metrics)
        assert sess.max_progress == 0 and sess.max_layer == 0 and not sess.notified_milestones
        hub.state.update(gcode_state="RUNNING", progress_pct=30, current_layer=40)
        client.portal.call(hub._update_active_session_metrics)
        assert sess.max_progress == 30 and sess.max_layer == 40 and sess.notified_milestones == {25}
    finally:
        hub._active_session = prev_sess
        hub.state.clear()
        hub.state.update(prev_state)


def test_hms_codes_are_left_to_bambu_handy(isolated_client) -> None:
    client, main_mod = isolated_client
    hub = main_mod.hub
    prev_hms = list(hub.state.get("hms_alerts") or [])
    prev_keys = set(getattr(hub, "_hms_notified_keys", set()))
    prev_restricted = getattr(hub, "_mqtt_write_restricted", False)
    prev_verify_seen = getattr(hub, "_mqtt_verify_failed_seen", False)
    try:
        client.portal.call(hub._handle_mqtt_payload, {"print": {"hms": [{"attr": 0x07002000, "code": 0x00020001}]}})
        alerts = hub.state.get("hms_alerts", [])
        assert len(alerts) == 1 and alerts[0]["hms_code"] == "HMS_0700_2000_0002_0001"
        # Auth-control noise HMS_0500_0500_0001_0007 is suppressed from hms_alerts
        client.portal.call(hub._handle_mqtt_payload, {"print": {"hms": [{"attr": 0x05000500, "code": 0x00010007}]}})
        assert hub.state.get("hms_alerts", []) == []
    finally:
        hub.state["hms_alerts"] = prev_hms
        if hasattr(hub, "_hms_notified_keys"):
            hub._hms_notified_keys = prev_keys
        client.portal.call(hub.clear_mqtt_write_blocked)


def test_active_printer_cannot_be_deleted_mid_print(isolated_client) -> None:
    client, main_mod = isolated_client
    for i, serial in enumerate(("01P00A000000001", "01P00A000000002")):
        r = client.post(
            "/api/printers",
            json={"name": f"P{i}", "brand": "Bambu Lab", "driver_type": "bambu", "model": "P1S", "ip_address": "192.0.2.10",
                  "access_code": "12345678", "serial_number": serial, "set_active": i == 0},
        )
        assert r.status_code == 200, r.text
    active_id = next(p["id"] for p in client.get("/api/printers").json()["items"] if p.get("is_active"))
    prev = main_mod.hub.state.get("gcode_state")
    main_mod.hub.state["gcode_state"] = "RUNNING"
    try:
        assert client.delete(f"/api/printers/{active_id}").status_code == 409
    finally:
        main_mod.hub.state["gcode_state"] = prev


# --- Downloads watcher must not re-open a file Bambu Studio saved and opened itself -----------------------------


def test_downloads_watcher_does_not_reopen_studio_saved_file(isolated_client, tmp_path, monkeypatch) -> None:
    client, main_mod = isolated_client
    import time as _time

    home = tmp_path / "wh"
    (home / "Downloads").mkdir(parents=True)
    monkeypatch.setattr(main_mod.Path, "home", classmethod(lambda cls: home))
    r = client.patch("/api/settings", json={"auto_open_caught_in_studio": True, "watch_windows_downloads": True})
    assert r.status_code == 200, r.text

    launched: list = []
    monkeypatch.setattr(main_mod, "launch_bambu_studio_smart_plate", lambda paths, *a, **k: launched.append(paths))
    monkeypatch.setattr(main_mod, "ingest_3d_file_or_zip", lambda p, **k: [{"file_path": str(p)}])

    async def fake_upsert(items):
        return [{"title": "x", "file_path": items[0]["file_path"], "dim_x_mm": 1, "dim_y_mm": 1, "dim_z_mm": 1, "estimated_grams": 1}]

    monkeypatch.setattr(main_mod, "_upsert_ingested_to_library", fake_upsert)
    monkeypatch.setattr(main_mod, "_win_downloads_primed", False)
    monkeypatch.setattr(main_mod, "_seen_win_downloads", set())
    client.portal.call(main_mod._poll_windows_downloads_watcher)  # prime (existing files are ignored)

    def drop(name: str) -> None:
        f = home / "Downloads" / name
        f.write_bytes(b"3mf")
        old = _time.time() - 10
        import os as _os

        _os.utime(f, (old, old))

    # Studio running + file written by Studio itself -> caught into the library, NOT opened again
    monkeypatch.setattr(main_mod, "_bambu_studio_is_running", lambda: True)
    monkeypatch.setattr(main_mod, "_downloaded_by_browser", lambda p: False)
    drop("makerworld_model.3mf")
    client.portal.call(main_mod._poll_windows_downloads_watcher)
    assert launched == []

    # Studio running + browser download -> still auto-opened (feature unchanged)
    monkeypatch.setattr(main_mod, "_downloaded_by_browser", lambda p: True)
    drop("browser_download.3mf")
    client.portal.call(main_mod._poll_windows_downloads_watcher)
    assert len(launched) == 1

    # Studio not running -> auto-opened as before
    monkeypatch.setattr(main_mod, "_bambu_studio_is_running", lambda: False)
    monkeypatch.setattr(main_mod, "_downloaded_by_browser", lambda p: False)
    drop("another.3mf")
    client.portal.call(main_mod._poll_windows_downloads_watcher)
    assert len(launched) == 2


def test_studio_helpers_are_safe_off_windows(tmp_path) -> None:
    from backend import main as main_mod

    if main_mod.os.name != "nt":
        assert main_mod._bambu_studio_is_running() is False
        assert main_mod._downloaded_by_browser(tmp_path / "x.3mf") is True
