"""v8.3.5 regressions from the full logic/security audit.

Security
1. Updater: a caller-supplied download URL on GitHub's asset CDN (serves EVERY repo) must be rejected; the CDN is
   only valid as a redirect target of this repo's release URL. SHA-256 digest is verified. PAUSE blocks install.
2. CORS: arbitrary websites must not be able to read API responses (no wildcard Access-Control-Allow-Origin).
3. Pairing token is only shown to the PC itself; the mobile bundle hides the Bambu cloud token from unpaired clients.

Inventory logic
4. A print that ended while SpoolPilot was offline is finalized (grams deducted), not just marked completed.
5. A repeated subtask_id must not re-attach a new print to an old, already-deducted record.
6. Unassigned-slot fallback only considers spools that are actually on this printer.
7. An explicit 0 g core weight is respected when weighing.
8. Bambu pseudo-tools (T255 / T1000) do not swallow extrusion when computing partial grams.
9. Non-finite MQTT numbers are ignored instead of raising.
10. Mobile sync reports rejected ops instead of silently dropping them.
11. Moonraker progress falls back to virtual_sdcard when M73 progress is 0.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from _mock_printers import Mock  # noqa: E402

REPO_EXE = "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v8.3.5/SpoolPilot_Setup_v8.3.5.exe"
CDN_ANY = "https://objects.githubusercontent.com/github-production-release-asset-2e65be/999/attacker?sig=1"
CDN_NEW = "https://release-assets.githubusercontent.com/github-production-release-asset/1/x?sig=1"


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("HOME", str(tmp_path))

    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", data_dir / "bambuspool.db")
    for attr, sub in (
        ("THUMBNAILS_DIR", "thumbnails"),
        ("PHOTOS_DIR", "photos"),
        ("ARCHIVES_DIR", "archives"),
        ("DOWNLOADS_DIR", "downloads"),
        ("LIBRARY_DIR", "library"),
        ("TEMP_DIR", "temp"),
        ("LOGS_DIR", "logs"),
        ("BACKUPS_INTERNAL_DIR", "backups"),
    ):
        monkeypatch.setattr(db_mod, attr, data_dir / sub)
    asyncio.run(db_mod.init_db())
    return data_dir, db_mod, main_mod


async def _exec(db_mod, sql: str, params: tuple = ()) -> int:
    conn = await db_mod.get_db()
    try:
        cur = await conn.execute(sql, params)
        await conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        await conn.close()


async def _one(db_mod, sql: str, params: tuple = ()):
    conn = await db_mod.get_db()
    try:
        return await (await conn.execute(sql, params)).fetchone()
    finally:
        await conn.close()


# ---------------------------------------------------------------------------------------------------------------
# 1. Updater
# ---------------------------------------------------------------------------------------------------------------


def test_updater_rejects_cdn_as_starting_url_but_follows_it_as_redirect(env, tmp_path):
    from backend import updater

    assert updater.is_allowed_initial_download_url(REPO_EXE) is True
    assert updater.is_allowed_initial_download_url(CDN_ANY) is False
    assert updater.is_allowed_download_url(CDN_ANY) is True  # still fine as a redirect target
    assert updater.is_allowed_download_url(CDN_NEW) is True  # GitHub's newer asset host

    res = asyncio.run(updater.install_windows_update("8.3.4", printer_gcode_state="IDLE", force_download_url=CDN_ANY, dry_run=True))
    assert res["ok"] is False and res.get("blocked") is True
    res_sd = asyncio.run(updater.download_streamdeck_update("8.3.4", force_download_url=CDN_ANY))
    assert res_sd["ok"] is False and res_sd.get("blocked") is True

    payload = b"MZ-real-installer"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "github.com":
            return httpx.Response(302, headers={"location": CDN_NEW})
        return httpx.Response(200, content=payload, headers={"content-length": str(len(payload))})

    async def run():
        dest = tmp_path / "dl" / "SpoolPilot_Setup_v8.3.5.exe"
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            ok_path = await updater._stream_verified_download(
                REPO_EXE, dest, "8.3.4", http_client=client, expected_sha256="sha256:" + hashlib.sha256(payload).hexdigest()
            )
            assert ok_path.read_bytes() == payload
            dest.unlink()
            with pytest.raises(RuntimeError, match="SHA-256"):
                await updater._stream_verified_download(REPO_EXE, dest, "8.3.4", http_client=client, expected_sha256="sha256:" + "0" * 64)
            assert not dest.exists()

    asyncio.run(run())


def test_updater_release_assets_carry_digest_and_pause_allows_install(env, monkeypatch):
    from backend import updater

    raw = {
        "tag_name": "v8.3.5",
        "assets": [
            {"name": "SpoolPilot_Setup_v8.3.5.exe", "browser_download_url": REPO_EXE, "size": 10, "digest": "sha256:" + "a" * 64},
            {"name": "SpoolPilot_Setup_evil.exe", "browser_download_url": CDN_ANY, "size": 10},
        ],
    }
    out = updater._extract_release_assets(raw, "8.3.4")
    assert out["assets"]["windows_exe"]["url"] == REPO_EXE
    assert out["assets"]["windows_exe"]["sha256"] == "a" * 64

    async def fake_stream(url, dest_path, cur_ver, http_client=None, expected_sha256=None):
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(b"MZ_FAKE_INNO_INSTALLER")
        return dest_path

    monkeypatch.setattr(updater, "_stream_verified_download", fake_stream)
    res = asyncio.run(updater.install_windows_update("8.3.4", printer_gcode_state="PAUSE", force_download_url=REPO_EXE, dry_run=True))
    assert res["ok"] is True and res.get("printing_active") is not True


# ---------------------------------------------------------------------------------------------------------------
# 2-3. CORS + pairing secrets
# ---------------------------------------------------------------------------------------------------------------


def test_cors_rejects_foreign_websites_but_allows_local_ui(env):
    _, _, main_mod = env
    with TestClient(main_mod.app) as client:
        evil = client.get("/api/spools", headers={"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in {k.lower() for k in evil.headers.keys()}
        pre = client.options(
            "/api/updater/install-windows",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
        )
        assert pre.headers.get("access-control-allow-origin") in (None, "")
        for ok_origin in ("http://localhost:8090", "http://192.168.1.20:8090", "https://appassets.androidplatform.net"):
            r = client.get("/api/spools", headers={"Origin": ok_origin})
            assert r.headers.get("access-control-allow-origin") == ok_origin
        null_r = client.get("/api/spools", headers={"Origin": "null"})
        assert null_r.headers.get("access-control-allow-origin") in (None, "")


def test_pairing_token_only_on_pc_and_bundle_hides_cloud_token_from_unpaired_lan(env):
    _, db_mod, main_mod = env

    async def scenario():
        await _exec(db_mod, "INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_token', 'SECRET-CLOUD-TOKEN')")
        local = httpx.AsyncClient(transport=httpx.ASGITransport(app=main_mod.app, client=("127.0.0.1", 5000)), base_url="http://pc")
        lan = httpx.AsyncClient(transport=httpx.ASGITransport(app=main_mod.app, client=("192.168.1.77", 5000)), base_url="http://pc")
        async with local, lan:
            info = await local.get("/api/mobile/pair-info")
            assert info.status_code == 200
            token = (await _one(db_mod, "SELECT value FROM settings WHERE key = 'mobile_pair_token'"))["value"]
            assert token

            assert (await lan.get("/api/mobile/pair-info")).status_code == 403
            assert (await lan.post("/api/mobile/pair-rotate")).status_code == 403
            dl = (await lan.get("/api/downloads/info")).json()
            assert token not in dl["pair_url"]
            page = await lan.get("/pair")
            assert token not in page.text

            b_lan = (await lan.get("/api/mobile/bundle")).json()
            assert b_lan["cloud"]["token"] == "" and b_lan.get("secrets_redacted") is True
            b_paired = (await lan.get("/api/mobile/bundle", headers={"Authorization": f"Bearer {token}"})).json()
            assert b_paired["cloud"]["token"] == "SECRET-CLOUD-TOKEN"
            b_wrong = (await lan.get("/api/mobile/bundle", headers={"Authorization": "Bearer nope"})).json()
            assert b_wrong["cloud"]["token"] == ""
            b_local = (await local.get("/api/mobile/bundle")).json()
            assert b_local["cloud"]["token"] == "SECRET-CLOUD-TOKEN"

            assert (await lan.get(f"/api/mobile/pair-claim?t={token}")).status_code == 200
            assert (await lan.get("/api/mobile/pair-claim?t=bad")).status_code == 403

    asyncio.run(scenario())


# ---------------------------------------------------------------------------------------------------------------
# 4-5. Late finalization & subtask reuse
# ---------------------------------------------------------------------------------------------------------------


async def _moonraker_printer_with_spool(db_mod) -> tuple[int, int]:
    sid = await _exec(
        db_mod,
        "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used) VALUES ('Prusament', 'PLA', 'Orange', 'FA6831FF', 1000.0, 0.0)",
    )
    pid = await _exec(
        db_mod,
        "INSERT INTO printers (name, serial_number, ip_address, access_code, model, driver_type, mounted_spool_id, is_active) "
        "VALUES ('Voron', 'MR_835', '127.0.0.1', '', 'Voron 2.4', 'moonraker', ?, 1)",
        (sid,),
    )
    await _exec(db_mod, "INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_finish_photo', 'false')")
    await _exec(db_mod, "INSERT OR REPLACE INTO settings (key, value) VALUES ('backup_after_print', 'false')")
    return sid, pid


def test_print_finished_while_offline_is_finalized_with_grams(env):
    _, db_mod, _ = env
    from backend.printer_hub import PrinterHub

    async def scenario():
        sid, pid = await _moonraker_printer_with_spool(db_mod)
        pr_id = await _exec(
            db_mod,
            "INSERT INTO prints (printer_id, title, status, source, grams_deducted, started_at) "
            "VALUES (?, 'Voron Cube', 'printing', 'moonraker', 0, datetime('now', '-2 hours'))",
            (pid,),
        )
        hub = PrinterHub()
        hub.state.update(
            printer_id=pid, driver_type="moonraker", mounted_spool_id=sid, subtask_name="Voron Cube",
            gcode_file="Voron Cube.gcode", progress_pct=100, filament_used_mm=5000.0, gcode_state="FINISH",
        )
        hub._initial_state_seen = False
        await hub._on_gcode_state_update("OFFLINE", "FINISH")

        row = await _one(db_mod, "SELECT status, grams_deducted, filament_grams FROM prints WHERE id = ?", (pr_id,))
        assert row["status"] == "completed" and int(row["grams_deducted"]) == 1
        assert 16.0 <= float(row["filament_grams"]) <= 17.5
        used = float((await _one(db_mod, "SELECT weight_used FROM spools WHERE id = ?", (sid,)))["weight_used"])
        assert 16.0 <= used <= 17.5

    asyncio.run(scenario())


def test_repeated_subtask_id_does_not_reuse_deducted_record(env):
    _, db_mod, _ = env
    from backend.printer_hub import PrinterHub

    async def scenario():
        sid, pid = await _moonraker_printer_with_spool(db_mod)
        old_id = await _exec(
            db_mod,
            "INSERT INTO prints (printer_id, title, status, source, subtask_id, grams_deducted, filament_grams, started_at, completed_at) "
            "VALUES (?, 'Benchy', 'completed', 'lan', '123456789', 1, 12.0, datetime('now', '-1 day'), datetime('now', '-1 day'))",
            (pid,),
        )
        hub = PrinterHub()
        hub.state.update(printer_id=pid, driver_type="moonraker", mounted_spool_id=sid, subtask_name="Benchy", subtask_id="123456789")
        hub._initial_state_seen = True
        await hub._start_print_session(attaching_mid_print=False)
        assert hub._active_session is not None
        assert hub._active_session.print_db_id != old_id
        old = await _one(db_mod, "SELECT status, grams_deducted FROM prints WHERE id = ?", (old_id,))
        assert old["status"] == "completed" and int(old["grams_deducted"]) == 1

    asyncio.run(scenario())


# ---------------------------------------------------------------------------------------------------------------
# 6. Spool fallback limited to this printer
# ---------------------------------------------------------------------------------------------------------------


def test_unassigned_slot_fallback_ignores_shelf_spools(env):
    _, db_mod, _ = env
    from backend.bambu_cloud import material_family, resolve_spool_for_slot

    assert material_family("PLA Matte") == "PLA" and material_family("PLA+") == "PLA"
    assert material_family("PET-G") == "PETG" and material_family("PLA-CF") == "PLA-CF"

    async def scenario():
        shelf = await _exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight) VALUES ('X', 'PLA', 'Red', 'FF0000FF', 1000)")
        pid = await _exec(
            db_mod,
            "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES ('A1', 'S835', '1.2.3.4', 'c', 'A1 mini', 1)",
        )
        conn = await db_mod.get_db()
        try:
            assert await resolve_spool_for_slot(conn, pid, 0, 2, "PLA", "FF0000FF") is None
            loaded = await _exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight) VALUES ('Y', 'PLA Matte', 'Red', 'FE0101FF', 1000)")
            await _exec(db_mod, "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)", (pid, loaded))
            got = await resolve_spool_for_slot(conn, pid, 0, 2, "PLA", "FF0000FF")
            assert got is not None and int(got["id"]) == loaded and int(got["id"]) != shelf
        finally:
            await conn.close()

    asyncio.run(scenario())


# ---------------------------------------------------------------------------------------------------------------
# 7. Zero core weight
# ---------------------------------------------------------------------------------------------------------------


def test_weigh_respects_zero_core_weight(env):
    _, db_mod, main_mod = env
    sid = asyncio.run(
        _exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight, core_weight, weight_used) VALUES ('R', 'PLA', 'W', 'FFFFFFFF', 1000, 0, 0)")
    )
    with TestClient(main_mod.app) as client:
        r = client.post(f"/api/spools/{sid}/weigh", json={"gross_weight_g": 640.0})
        assert r.status_code == 200, r.text
        assert abs(float(r.json()["remaining_g"]) - 640.0) < 0.5


# ---------------------------------------------------------------------------------------------------------------
# 8. Partial grams ignore Bambu pseudo-tools
# ---------------------------------------------------------------------------------------------------------------


def test_partial_grams_ignore_t255_pseudo_tool(tmp_path):
    from backend.threemf import FilamentSlotEstimate, Parsed3MF, compute_partial_slot_grams

    gcode = "\n".join(
        [
            "M83",
            "; layer num/total_layer_num: 1/2",
            "T0",
            "G1 X1 E10",
            "T255",
            "G1 X2 E10",
            "T1000",
            "G1 X3 E10",
            "; layer num/total_layer_num: 2/2",
            "G1 X4 E30",
        ]
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode)
    path = tmp_path / "job.gcode.3mf"
    path.write_bytes(buf.getvalue())
    parsed = Parsed3MF(plate_index=1, total_layers=2, slots=[FilamentSlotEstimate(slot_id=1, used_g=60.0)])
    res = compute_partial_slot_grams(path, parsed, stopped_layer=1, progress_pct=50.0)
    # Layer 1 extruded 30 of 60 mm on tool 0 (T255/T1000 must not steal it) -> 30 g of 60 g.
    assert abs(res[1] - 30.0) < 0.01


# ---------------------------------------------------------------------------------------------------------------
# 9-11. Parsing robustness, mobile sync, Moonraker progress
# ---------------------------------------------------------------------------------------------------------------


def test_int_parser_ignores_non_finite_values():
    from backend.printer_hub import _int_or_none

    assert _int_or_none("1e400") is None
    assert _int_or_none(float("inf")) is None
    assert _int_or_none("nan") is None
    assert _int_or_none("42.7") == 42


def test_mobile_sync_reports_rejected_ops(env):
    _, _, main_mod = env
    with TestClient(main_mod.app) as client:
        res = client.post(
            "/api/mobile/sync-ops",
            json={"ops": [{"op_id": "op-835-missing", "kind": "weigh", "spool_id": 987654, "measured_gross_g": 900.0}]},
        ).json()
        assert res["ok"] is True
        assert "op-835-missing" in res["rejected_op_ids"]
        assert res["failed_op_ids"] == []


def test_moonraker_progress_falls_back_when_m73_progress_is_zero():
    from backend.drivers import create_printer_driver

    m = Mock("moonraker")
    try:
        m.state["status"] = {
            "print_stats": {"state": "printing", "filename": "cube.gcode", "print_duration": 600.0, "filament_used": 1000.0},
            "display_status": {"progress": 0.0},
            "virtual_sdcard": {"progress": 0.5},
            "extruder": {"temperature": 210.0, "target": 210.0},
            "heater_bed": {"temperature": 60.0, "target": 60.0},
        }
        drv = create_printer_driver("moonraker", f"127.0.0.1:{m.port}", timeout_sec=2.0)
        tel = asyncio.run(drv.get_status())
        assert tel.state == "RUNNING"
        assert tel.progress_pct == 50
        assert tel.remaining_minutes >= 9
    finally:
        m.close()


def test_print_with_no_assigned_spool_stays_deductable_from_history(env):
    """All used AMS slots unassigned -> nothing deducted, so the record must keep grams_deducted = 0 (History shows
    the manual deduct buttons) instead of looking finished while no spool moved."""
    _, db_mod, _ = env
    from backend.printer_hub import ActivePrintSession, PrinterHub
    from backend.threemf import FilamentSlotEstimate, Parsed3MF

    async def scenario():
        pid = await _exec(
            db_mod,
            "INSERT INTO printers (name, serial_number, ip_address, access_code, model, driver_type, ams_type, is_active) "
            "VALUES ('A1M', 'A1_835', '127.0.0.1', 'x', 'A1 Mini', 'bambu', 'ams_lite', 1)",
        )
        await _exec(db_mod, "INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_finish_photo', 'false')")
        await _exec(db_mod, "INSERT OR REPLACE INTO settings (key, value) VALUES ('backup_after_print', 'false')")
        shelf = await _exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight) VALUES ('X', 'PLA', 'Red', 'FF0000FF', 1000)")
        pr_id = await _exec(
            db_mod,
            "INSERT INTO prints (printer_id, title, status, source, grams_deducted, started_at) VALUES (?, 'Red Cube', 'printing', 'lan', 0, datetime('now'))",
            (pid,),
        )
        hub = PrinterHub()
        hub.state.update(printer_id=pid, driver_type="bambu", ams_type="ams_lite")
        sess = ActivePrintSession(print_db_id=pr_id, subtask_name="Red Cube", driver_type="bambu", max_progress=100)
        sess.parsed_3mf = Parsed3MF(title="Red Cube", total_grams=12.0, slots=[FilamentSlotEstimate(slot_id=1, used_g=12.0, filament_type="PLA", color_hex="#FF0000")])
        sess.active_trays_seen = [(0, 0)]
        hub._active_session = sess
        await hub._finalize_print_session("completed")

        row = await _one(db_mod, "SELECT status, grams_deducted FROM prints WHERE id = ?", (pr_id,))
        assert row["status"] == "completed" and int(row["grams_deducted"]) == 0
        used = float((await _one(db_mod, "SELECT weight_used FROM spools WHERE id = ?", (shelf,)))["weight_used"] or 0.0)
        assert used == 0.0, "A shelf spool must not be deducted for an unassigned AMS slot"

    asyncio.run(scenario())


def test_lan_pairing_can_be_enabled_for_headless_installs(env, monkeypatch):
    _, _, main_mod = env
    monkeypatch.setenv("SPOOLPILOT_ALLOW_LAN_PAIRING", "1")

    async def scenario():
        lan = httpx.AsyncClient(transport=httpx.ASGITransport(app=main_mod.app, client=("192.168.1.77", 5000)), base_url="http://pc")
        async with lan:
            assert (await lan.get("/api/mobile/pair-info")).status_code == 200

    asyncio.run(scenario())
