"""Deep Bug-Hunt Regression Suite for SpoolPilot v8.3.2.

Verifies root-cause fixes across:
1. PUT /api/printer multi-vendor field persistence & non-Bambu model preservation.
2. PATCH /api/spools/{id} ean_barcode, nozzle_temp_min/max & diameter_mm updates.
3. External Slot (255, 0) <-> mounted_spool_id bidirectional sync & spool archive cleanup.
4. POST /api/mobile/sync-ops: null unmount, intra-batch create->weigh, and 4G/5G cloud_task_id quick-deduct fallback + deferral.
5. Bambu Cloud deleted_cloud_tasks tombstone (zero double-deduction after print delete) & 0g amsDetailMapping fallback.
6. Smart Plug Night Auto-Off hardware safety guard (0C / disconnected printer never cuts AC power) & custom off_nozzle_c.
7. Bambu FTPS Windows-illegal filename sanitization & CRLF stripping.
8. Auto-Updater WAL-consistent SQLite backup via sqlite3.backup().
9. Pricing 60-minute rounding rollover (2h 0m, never 1h 60m) & EN/PL /quote/sheet + /mini-hud zero-leak localization.
10. Multi-color .3mf Pre-Flight cumulative spool gram tracking across multiple slots.
11. PrinterHub bed-cooldown persistence while bed_target > 40C on FINISH & workshop preset block during PAUSE.
12. Print Queue launch failure keeps item queued instead of marking 'done'.
"""

from __future__ import annotations

import asyncio
import io
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import bambu_cloud, bambu_ftp, db as db_mod, main as main_mod, updater
from backend.printer_hub import PrinterHub


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
        yield client, data_dir


def _make_multicolor_3mf_bytes() -> bytes:
    buf = io.BytesIO()
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="1"/>
    <metadata key="prediction" value="7200"/>
    <filament id="1" type="PLA" color="#111111" used_g="400.0" used_m="130.0"/>
    <filament id="2" type="PLA" color="#FFFFFF" used_g="400.0" used_m="130.0"/>
  </plate>
</config>"""
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Metadata/slice_info.config", xml)
    return buf.getvalue()








def test_cloud_delete_tombstone_prevents_double_deduction_and_zero_detail_fallback(isolated_client, monkeypatch):
    client, _ = isolated_client
    sp = client.post(
        "/api/spools",
        json={"brand": "Bambu Lab", "material": "PLA", "color_hex": "#00AE42", "remaining_g": 1000.0},
    ).json()
    pr = client.post(
        "/api/printers",
        json={
            "name": "Bambu P1S",
            "brand": "Bambu Lab",
            "driver_type": "bambu",
            "ip_address": "192.168.1.60",
            "access_code": "87654321",
            "serial_number": "01P00C123456789",
            "mounted_spool_id": sp["id"],
            "set_active": True,
        },
    ).json()["printer"]

    async def _seed_cloud():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "fake-token")
            await db_mod.set_setting(conn, "bambu_cloud_uid", "12345")
            await db_mod.set_setting(conn, "cloud_baseline_task_id", "100")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed_cloud())

    async def _fake_fetch(token: str, region: str = "global", limit: int = 30, offset: int = 0) -> dict[str, Any]:
        return {
            "hits": [
                {
                    "id": 105,
                    "title": "Gearbox Housing",
                    "status": 2,
                    "deviceId": pr["serial_number"],
                    "weight": 120.0,
                    "costTime": 3600,
                    "startTime": "2026-11-28T12:00:00Z",
                    "endTime": "2026-11-28T13:00:00Z",
                    # amsDetailMapping has weight=0, must fall back to top-level weight=120.0!
                    "amsDetailMapping": [{"ams": 255, "slotId": 254, "filamentType": "PLA", "weight": 0}],
                }
            ]
        }

    monkeypatch.setattr(bambu_cloud, "fetch_cloud_tasks", _fake_fetch)

    asyncio.run(bambu_cloud.sync_cloud_tasks())
    sp_after_1 = next(s for s in client.get("/api/spools").json() if s["id"] == sp["id"])
    assert sp_after_1["remaining_g"] == 876.1  # 1000 - (120 * 1.02 + 1.5)

    prints = client.get("/api/prints").json()["items"]
    c_print = next(p for p in prints if str(p.get("cloud_task_id")) == "105")

    # Delete print without restoring grams -> next cloud sync MUST NOT resurrect & double-deduct!
    assert client.delete(f"/api/prints/{c_print['id']}").status_code == 200
    asyncio.run(bambu_cloud.sync_cloud_tasks())
    sp_after_2 = next(s for s in client.get("/api/spools").json() if s["id"] == sp["id"])
    assert sp_after_2["remaining_g"] == 876.1
    assert all(str(p.get("cloud_task_id")) != "105" for p in client.get("/api/prints").json()["items"])




def test_ftps_windows_filename_sanitization_and_wal_backup(isolated_client):
    client, data_dir = isolated_client
    # Colon/asterisk/CRLF in subtask_name
    cands = bambu_ftp.build_candidate_3mf_names("1:10 RC Car: Body\r\nDELE /x", None)
    assert all("\r" not in c and "\n" not in c for c in cands)
    safe = bambu_ftp._safe_local_filename("1:10 RC Car *FAST*? <v2>.gcode.3mf")
    for bad in (":", "*", "?", "<", ">", "|", '"', "/", "\\"):
        assert bad not in safe

    # Create a spool (written into SQLite WAL) and immediately create pre-update zip backup
    sp = client.post("/api/spools", json={"brand": "eSUN", "material": "ABS", "color_name": "Grey"}).json()
    zpath = updater.create_pre_update_zip_backup()
    extract_db = data_dir / "extracted_check.db"
    with zipfile.ZipFile(zpath, "r") as zf:
        extract_db.write_bytes(zf.read("bambuspool.db"))
    con = sqlite3.connect(str(extract_db))
    try:
        cnt = con.execute("SELECT COUNT(*) FROM spools WHERE id = ?", (sp["id"],)).fetchone()[0]
        assert cnt == 1
    finally:
        con.close()






