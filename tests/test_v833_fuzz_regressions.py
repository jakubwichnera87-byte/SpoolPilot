"""v8.3.3 API-fuzz regression suite.

Locks the root-cause fixes found by fuzzing every OpenAPI route:
1. PATCH/PUT printer duplicate serial -> 409 (was raw IntegrityError 500).
2. PATCH printer with nonexistent mounted_spool_id -> 404 (was FK 500) and (255,0) slot sync.
3. One physical spool lives in exactly one slot/holder fleet-wide.
4. Archiving a spool releases its slots + mounted_spool_id.
5. normalize_rgba hex validation + #RGB shorthand.
6. /dry dried_at validation (garbage -> 422, future clamped to now).
7. /api/sdcard/files unreachable printer -> clean 503.
8. Printables / MakerWorld downloads never raise on network errors.
9. API errors are English (no Polish diacritics).
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import bambu_cloud, db as db_mod, main as main_mod, model_hub
from backend.bambu_ftp import SDCardUnreachableError

PL_CHARS = set("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ")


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
        yield client


def _add_printer(client, name: str, serial: str, active: bool = False) -> int:
    r = client.post(
        "/api/printers",
        json={
            "name": name,
            "brand": "Bambu Lab",
            "driver_type": "bambu",
            "model": "P1S",
            "ip_address": "192.0.2.10",
            "access_code": "12345678",
            "serial_number": serial,
            "set_active": active,
        },
    )
    assert r.status_code == 200, r.text
    for p in client.get("/api/dashboard").json()["printers_list"]:
        if p["name"] == name:
            return int(p["id"])
    raise AssertionError("printer not created")


def _spool(client, **kw) -> int:
    body = {"brand": "Test", "material": "PLA", "remaining_g": 800}
    body.update(kw)
    return int(client.post("/api/spools", json=body).json()["id"])


def _slots_for(spool_id: int) -> list[tuple[int, int, int]]:
    with sqlite3.connect(str(db_mod.get_db_path())) as conn:
        return [
            tuple(r)
            for r in conn.execute(
                "SELECT printer_id, ams_id, slot_id FROM slot_assignments WHERE spool_id = ? ORDER BY ams_id, slot_id",
                (spool_id,),
            ).fetchall()
        ]


def _mounted(printer_id: int):
    with sqlite3.connect(str(db_mod.get_db_path())) as conn:
        return conn.execute("SELECT mounted_spool_id FROM printers WHERE id = ?", (printer_id,)).fetchone()[0]


def test_printer_duplicate_serial_and_bad_mounted_spool(isolated_client):
    c = isolated_client
    p1 = _add_printer(c, "P-One", "01P00A000000001", active=True)
    p2 = _add_printer(c, "P-Two", "01P00A000000002")

    r = c.patch(f"/api/printers/{p2}", json={"serial_number": "01P00A000000001"})
    assert r.status_code == 409, r.text
    r = c.put("/api/printer", json={"serial_number": "01P00A000000002"})
    assert r.status_code == 409, r.text

    r = c.patch(f"/api/printers/{p1}", json={"mounted_spool_id": 987654})
    assert r.status_code == 404, r.text


def test_patch_printer_mount_syncs_external_slot_and_single_location(isolated_client):
    c = isolated_client
    p1 = _add_printer(c, "P-One", "01P00A000000011", active=True)
    sid = _spool(c)

    assert c.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 1, "spool_id": sid}).status_code == 200
    assert c.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 2, "spool_id": sid}).status_code == 200
    assert [s[1:] for s in _slots_for(sid)] == [(0, 2)]

    r = c.patch(f"/api/printers/{p1}", json={"mounted_spool_id": sid})
    assert r.status_code == 200, r.text
    assert _mounted(p1) == sid
    assert [s[1:] for s in _slots_for(sid)] == [(255, 0)]


def test_archiving_spool_releases_slots_and_mount(isolated_client):
    c = isolated_client
    p1 = _add_printer(c, "P-One", "01P00A000000021", active=True)
    sid = _spool(c)
    c.post("/api/slots/assign", json={"ams_id": 255, "slot_id": 0, "spool_id": sid})
    assert _mounted(p1) == sid

    r = c.patch(f"/api/spools/{sid}", json={"archived": True})
    assert r.status_code == 200, r.text
    assert _slots_for(sid) == []
    assert _mounted(p1) is None


def test_normalize_rgba_validates_hex():
    assert bambu_cloud.normalize_rgba("#F00") == "FF0000FF"
    assert bambu_cloud.normalize_rgba("#00FF00") == "00FF00FF"
    assert bambu_cloud.normalize_rgba("javascript:x") == "FFFFFFFF"


def test_dry_dried_at_validation(isolated_client):
    c = isolated_client
    sid = _spool(c)
    r = c.post(f"/api/spools/{sid}/dry", json={"dried_at": "not-a-date", "duration_hours": 4})
    assert r.status_code == 422, r.text

    future = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = c.post(f"/api/spools/{sid}/dry", json={"dried_at": future, "duration_hours": 4})
    assert r.status_code == 200, r.text
    with sqlite3.connect(str(db_mod.get_db_path())) as conn:
        stored = conn.execute("SELECT dried_at FROM spool_drying_logs WHERE spool_id = ?", (sid,)).fetchone()[0]
    stored_dt = datetime.strptime(stored, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    assert stored_dt <= datetime.now(timezone.utc) + timedelta(seconds=5)


def test_sdcard_unreachable_returns_503(isolated_client, monkeypatch):
    c = isolated_client
    _add_printer(c, "P-One", "01P00A000000031", active=True)

    async def _boom(*_a, **_kw):
        raise SDCardUnreachableError("down")

    monkeypatch.setattr(main_mod, "list_sdcard_files", _boom)
    r = c.get("/api/sdcard/files")
    assert r.status_code == 503
    assert not (set(r.json()["detail"]) & PL_CHARS)


def test_model_downloads_survive_network_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))

    async def _fail(*_a, **_kw):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.AsyncClient, "get", _fail)
    monkeypatch.setattr(httpx.AsyncClient, "post", _fail)

    res = asyncio.run(model_hub.download_and_open_printables_file(1, 2, "a.stl", open_studio=False))
    assert res["ok"] is False and res.get("error")
    res = asyncio.run(model_hub.download_and_open_makerworld_instance(1, "tok", open_studio=False))
    assert res["ok"] is False and res.get("error")


def test_api_errors_are_english(isolated_client):
    c = isolated_client
    r = c.post("/api/printer/light", json={"on": True})
    assert r.status_code == 503
    assert not (set(r.json()["detail"]) & PL_CHARS)
    r = c.get("/api/spools/999999")
    if r.status_code >= 400:
        assert not (set(str(r.json().get("detail"))) & PL_CHARS)
