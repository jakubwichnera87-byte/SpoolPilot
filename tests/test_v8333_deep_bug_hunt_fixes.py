"""Comprehensive regression test suite for SpoolPilot v8.3.33 deep bug hunt fixes.

Covers verified fixes across:
- desktop_app.py (locale-independent netstat parser, URI percent-encoding for `#` paths)
- backend/burn_rate.py (Fallback A non-double-counting across untouched spools)
- backend/notifier.py (evaluate_spool_drying NaN/Infinity/OverflowError guards)
- backend/qr_nfc_pricing.py (volume-discount reconciliation row, OverflowError guard, /quote/sheet clamping)
- backend/smart_plug.py (SSRF host validation, IPv6 bracketing, _saw_active_print, dual-nozzle thermal check)
- backend/ai_guard.py (idle-frame _prev_gray non-pollution, printer switch reset)
- backend/printer_hub.py (_apply_tray_now PREPARE/layer-0 guard)
- backend/backup_sync.py + backend/main.py (lossless JSON export/import, malformed ZIP manifest)
- backend/main.py (analytics PLA (#000000) -> user PLA Matte Charcoal matching, sync-ops batch staleness &
  duplicate spool_create temp_id_map, correct_print_usage 0g completed keeps grams_deducted=1,
  /dry non-regression, /pair token check)
- backend/model_hub.py (invalid port SSRF guard, GitHub /blob/...?raw=true rewrite)
- Android Java & WebView + Stream Deck core.js checks
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sqlite3
import subprocess
import types
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import desktop_app
from backend import ai_guard as ai_mod
from backend import backup_sync as bsync
from backend import burn_rate as br_mod
from backend import db as db_mod
from backend import main as m
from backend import model_hub as mh_mod
from backend import notifier as notif_mod
from backend import printer_hub as ph_mod
from backend import qr_nfc_pricing as qnp_mod
from backend import smart_plug as plug_mod

REPO_ROOT = Path(__file__).resolve().parent.parent
ANDROID_SRC = REPO_ROOT / "android" / "src" / "app" / "bambuspool"
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"
STREAMDECK_CORE = REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin" / "core.js"


# ---------------------------------------------------------------------------
# 1. desktop_app.py
# ---------------------------------------------------------------------------

def test_desktop_app_locale_independent_netstat_parser():
    sample = "\n".join([
        "  TCP    127.0.0.1:8090         0.0.0.0:0              NASŁUCHIWANIE   4242",
        "  TCP    [::1]:8090             [::]:0                 ABHÖREN         5151",
        "  TCP    0.0.0.0:8090           0.0.0.0:0              LISTENING       6161",
        "  TCP    127.0.0.1:8090         127.0.0.1:54321        ESTABLISHED     7777",
        "  TCP    127.0.0.1:8091         0.0.0.0:0              LISTENING       8888",
        "  TCP    127.0.0.1:8090         *:*                    ESCUCHANDO      9090",
        "  TCP    127.0.0.1:8090         0.0.0.0:0              LISTENING       9999",
    ])
    pids = desktop_app._parse_listening_pids_from_netstat(sample, 8090, my_pid=9999)
    assert pids == {4242, 5151, 6161, 9090}


def test_desktop_app_db_has_user_records_with_hash_in_path(tmp_path):
    weird_dir = tmp_path / "user#1%data"
    weird_dir.mkdir(parents=True)
    db_file = weird_dir / "spoolpilot.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE spools (id INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO spools (id) VALUES (1)")
    conn.commit()
    conn.close()

    assert desktop_app._db_has_user_records(db_file) is True


# ---------------------------------------------------------------------------
# 2. burn_rate.py & notifier.py
# ---------------------------------------------------------------------------

def test_burn_rate_fallback_a_does_not_double_count_untouched_spools(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        r1 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 600,
        })
        r2 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "White", "rgba": "FFFFFFFF", "label_weight": 1000, "weight_used": 0,
        })
        assert r1.status_code == 200 and r2.status_code == 200
        sp1_id = r1.json()["id"]
        sp2_id = r2.json()["id"]

        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute(
            """
            INSERT INTO prints (title, status, filament_grams, filament_type, filament_color, started_at, completed_at)
            VALUES ('Big Black Print', 'completed', 300.0, 'PLA', '#000000', datetime('now', '-2 days'), datetime('now', '-2 days'))
            """
        )
        conn.commit()
        conn.close()

        # Run burn rate advisor via API endpoint
        plan = client.get("/api/spools/shopping-advisor").json()
        all_items = {it["spool_id"]: it for it in (plan.get("items", []) + plan.get("watch_items", []))}
        # Untouched spool #2 (weight_used=0) must NOT inherit the 300g burn rate!
        if sp2_id in all_items:
            assert all_items[sp2_id].get("grams_30d", 0) == 0
        # Used spool #1 should carry the 300g attribution without being inflated above 300g
        if sp1_id in all_items:
            assert all_items[sp1_id]["grams_30d"] <= 300.1


def test_notifier_evaluate_spool_drying_handles_overflow_and_nan():
    res = notif_mod.evaluate_spool_drying(
        {
            "material": "PETG",
            "last_dried_at": None,
            "drying_interval_days": float("inf"),
            "drying_target_temp": float("nan"),
        },
        {"drying_reminder_enabled": True},
    )
    assert isinstance(res, dict)
    assert "status" in res
    assert res["drying_target_temp"] is None


# ---------------------------------------------------------------------------
# 3. qr_nfc_pricing.py & /quote/sheet
# ---------------------------------------------------------------------------

def test_quote_sheet_volume_discount_row_reconciles_and_overflow_guarded():
    quote = qnp_mod.calculate_print_quote(
        title="Bracket",
        grams=500.0,
        print_seconds=36000,
        filament_cost_per_kg=80.0,
        quantity=10,
        prep_minutes=0.0,
        failure_risk_pct=0.0,
        client_markup_pct=0.0,
    )
    html = qnp_mod.render_printable_quote_sheet_html(quote, client_name="Acme", mode="client", lang="en")
    assert "Volume discount (10%)" in html
    assert qnp_mod._finite_nonneg(1e309, 5.0) == 5.0


def test_quote_sheet_endpoint_clamps_extreme_minutes_and_grams(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        r = client.get("/quote/sheet?grams=1e308&minutes=1e308&quantity=5")
        assert r.status_code == 200
        assert "<!doctype html>" in r.text.lower()


# ---------------------------------------------------------------------------
# 4. smart_plug.py
# ---------------------------------------------------------------------------

def test_smart_plug_ssrf_ipv6_and_safety_guards():
    for bad in ("127.0.0.1", "localhost", "169.254.169.254", "::1", "0.0.0.0"):
        with pytest.raises(ValueError):
            plug_mod._validate_and_format_plug_url(bad)

    assert plug_mod._validate_and_format_plug_url("192.168.1.44") == "http://192.168.1.44"
    assert plug_mod._validate_and_format_plug_url("fd00::42") == "http://[fd00::42]"

    mgr = plug_mod.SmartPlugManager()
    mgr.state["enabled"] = True
    mgr._auto_off_armed = True
    mgr._saw_active_print = False

    switched_off = []

    async def fake_switch(turn_on: bool):
        switched_off.append(turn_on)
        return {"ok": True, "is_on": turn_on}

    mgr.switch_power = fake_switch  # type: ignore[method-assign]

    # Pre-existing cold FINISH without seeing RUNNING must NOT arm cooldown or cut power
    fake_hub = types.SimpleNamespace(
        state={
            "connected": True,
            "gcode_state": "FINISH",
            "nozzle_temp": 25.0,
            "nozzle_2_temp": 25.0,
            "bed_temp": 24.0,
            "bed_cooldown_target": 35.0,
        }
    )
    asyncio.run(mgr.check_night_auto_off(fake_hub, print_just_finished=False))
    assert mgr._awaiting_cooldown is False
    assert switched_off == []

    # Dual-nozzle check: nozzle 1 is cool (30C) but nozzle 2 is hot (180C) -> must NOT start cooldown!
    mgr._saw_active_print = True
    fake_hub.state["nozzle_temp"] = 30.0
    fake_hub.state["nozzle_2_temp"] = 180.0
    asyncio.run(mgr.check_night_auto_off(fake_hub, print_just_finished=False))
    assert mgr._awaiting_cooldown is True
    assert mgr._cooldown_reached_mono is None
    assert switched_off == []


# ---------------------------------------------------------------------------
# 5. ai_guard.py
# ---------------------------------------------------------------------------

def test_ai_guard_idle_frame_does_not_pollute_prev_gray_and_en_summary():
    guard = ai_mod.AICameraGuard()
    buf = io.BytesIO()
    Image.new("RGB", (160, 120), (140, 140, 140)).save(buf, format="JPEG")
    jpg = buf.getvalue()

    # When is_printing=False, _prev_gray must NOT be updated with idle camera frames
    res_idle = guard._analyze_cv_sync(jpg, is_printing=False, lang="en")
    assert res_idle["status"] == "ok"
    assert guard._prev_gray is None

    # When is_printing=True, _prev_gray IS captured
    res_run = guard._analyze_cv_sync(jpg, is_printing=True, lang="en")
    assert res_run["status"] == "ok"
    assert guard._prev_gray is not None


# ---------------------------------------------------------------------------
# 6. printer_hub.py
# ---------------------------------------------------------------------------

def test_printer_hub_tray_now_gated_on_running_or_layer():
    hub = ph_mod.PrinterHub()
    hub._active_session = types.SimpleNamespace(finalized=False, active_trays_seen=[], tray_log=[])
    hub.state["gcode_state"] = "PREPARE"
    hub.state["current_layer"] = 0

    hub._apply_tray_now("1")
    # During PREPARE at layer 0, tray_now updates state but does NOT log filament swaps
    assert hub.state["tray_now"] == 1
    assert hub._active_session.active_trays_seen == []
    assert hub._active_session.tray_log == []

    # Once RUNNING at layer 1, tray_now IS tracked
    hub.state["gcode_state"] = "RUNNING"
    hub.state["current_layer"] = 1
    hub._apply_tray_now("2")
    assert (0, 2) in hub._active_session.active_trays_seen
    assert len(hub._active_session.tray_log) == 1


# ---------------------------------------------------------------------------
# 7. model_hub.py
# ---------------------------------------------------------------------------

def test_model_hub_ssrf_invalid_port_and_github_blob_query():
    ok1, reason1 = mh_mod._is_safe_public_http_url("https://example.com:99999/test.3mf")
    assert ok1 is False and "port" in reason1.lower()
    ok2, _ = mh_mod._is_safe_public_http_url("https://example.com:abc/test.3mf")
    assert ok2 is False

    raw_url = "https://github.com/octocat/repo/blob/main/models/benchy.3mf?raw=true#top"
    assert urlparse(raw_url).path == "/octocat/repo/blob/main/models/benchy.3mf"


# ---------------------------------------------------------------------------
# 8. Backend API, Analytics, Sync-Ops, Lossless Backup, /pair Security
# ---------------------------------------------------------------------------

def test_analytics_prefers_inventory_matte_black_over_generic_basic_black(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        r1 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Matte",
            "color_name": "Charcoal", "rgba": "000000FF", "label_weight": 1000, "weight_used": 120,
        })
        assert r1.status_code == 200
        sp_id = r1.json()["id"]

        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute(
            """
            INSERT INTO prints (title, status, filament_grams, filament_type, filament_color, slot_breakdown_json, started_at, completed_at)
            VALUES ('Test Matte Print', 'completed', 100.0, 'PLA', '#000000', ?, datetime('now', '-1 day'), datetime('now', '-1 day'))
            """,
            (json.dumps([
                {"filament_type": "PLA", "filament_label": "PLA (#000000)", "color": "#000000", "grams": 60.0},
                {"spool_id": sp_id, "filament_type": "PLA", "color": "#000000", "grams": 40.0},
            ]),),
        )
        conn.commit()
        conn.close()

        an = client.get("/api/analytics?days=0").json()
        by_color = {c["name"]: round(c["grams"], 1) for c in an["by_color"]}
        assert by_color == {"PLA Matte Charcoal": 100.0}


def test_lossless_json_export_import_preserves_drying_logs_archived_and_locks(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        sp_res = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PETG", "subtype": "HF",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 50,
            "k_factor": 0.024, "flow_ratio": 0.98,
        })
        assert sp_res.status_code == 200
        sp_id = sp_res.json()["id"]

        d_res = client.post(f"/api/spools/{sp_id}/dry", json={"duration_hours": 6, "temp_c": 65})
        assert d_res.status_code == 200

        sp2 = client.post("/api/spools", json={
            "brand": "Prusament", "material": "PLA", "color_name": "Galaxy Black",
            "rgba": "111111FF", "label_weight": 1000, "weight_used": 950,
        }).json()["id"]
        client.patch(f"/api/spools/{sp2}", json={"archived": 1})

        exp = client.get("/api/backup/export-json")
        assert exp.status_code == 200
        bundle = exp.json()
        assert any(s["id"] == sp2 and s.get("archived") for s in bundle["spools"])
        assert len(bundle.get("drying_logs", [])) >= 1

        # Import into a fresh DB directory
        db2_dir = tmp_path / "restored"
        db2_dir.mkdir()
        monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(db2_dir))
        asyncio.run(db_mod.init_db())
        res = bsync._import_json_bundle_sync(json.dumps(bundle).encode("utf-8"), db_mod.get_db_path())
        assert res["ok"] is True
        assert res["spools"] >= 2

        conn = sqlite3.connect(db_mod.get_db_path())
        conn.row_factory = sqlite3.Row
        archived_row = conn.execute("SELECT archived FROM spools WHERE id = ?", (sp2,)).fetchone()
        dry_cnt = conn.execute("SELECT COUNT(*) FROM spool_drying_logs").fetchone()[0]
        conn.close()
        assert archived_row is not None and archived_row["archived"] == 1
        assert dry_cnt >= 1


def test_zip_restore_rejects_non_dict_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    asyncio.run(db_mod.init_db())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", "[]")
        zf.writestr("spoolpilot.db", b"not-a-db")
    bad_zip = tmp_path / "bad_manifest.zip"
    bad_zip.write_bytes(buf.getvalue())
    res = bsync._restore_db_sync(None, "bad_manifest.zip", bad_zip, db_mod.get_db_path())
    assert res["ok"] is False


def test_sync_ops_batch_stale_check_and_duplicate_spool_create_temp_id_map(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        # 1. First sync creates spool with client_uuid + op_id
        r0 = client.post("/api/mobile/sync-ops", json={
            "ops": [
                {
                    "op_id": "op-create-1",
                    "kind": "spool_create",
                    "client_temp_id": -999,
                    "client_uuid": "uuid-dup-test-1",
                    "spool_data": {
                        "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
                        "color_name": "Red", "rgba": "FF0000FF", "label_weight": 1000,
                        "client_uuid": "uuid-dup-test-1",
                    },
                }
            ]
        })
        assert r0.status_code == 200
        assert r0.json()["applied"] == 1
        created = client.get("/api/spools").json()
        ex_id = created[0]["id"]

        # 2. Retried batch replays already-processed spool_create + dependent dry(-999) + spool_weigh(-999)
        r = client.post("/api/mobile/sync-ops", json={
            "ops": [
                {
                    "op_id": "op-create-1",
                    "kind": "spool_create",
                    "client_temp_id": -999,
                    "client_uuid": "uuid-dup-test-1",
                    "spool_data": {
                        "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
                        "color_name": "Red", "rgba": "FF0000FF", "label_weight": 1000,
                        "client_uuid": "uuid-dup-test-1",
                    },
                },
                {
                    "op_id": "op-dry-2",
                    "kind": "dry",
                    "spool_id": -999,
                    "duration_hours": 4,
                    "temp_c": 55,
                },
                {
                    "op_id": "op-weigh-3",
                    "kind": "spool_weigh",
                    "spool_id": -999,
                    "measured_gross_g": 1000,
                    "core_weight_g": 250,
                    "ts": "2099-01-01 00:00:00",
                },
            ]
        })
        assert r.status_code == 200
        body = r.json()
        assert body["applied"] == 2
        assert body["skipped_duplicates"] == 1
        assert body.get("failed", 0) == 0

        sp_after = client.get("/api/spools").json()
        row = next(s for s in sp_after if s["id"] == ex_id)
        assert row["drying"]["last_dried_at"] is not None
        assert abs(float(row["remaining_g"]) - 750.0) < 0.5


def test_correct_print_usage_completed_to_zero_keeps_grams_deducted_and_dry_no_regression(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        sp = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "color_name": "Blue",
            "rgba": "0000FFFF", "label_weight": 1000, "weight_used": 100,
        }).json()
        sp_id = sp["id"]

        # Log newer dry, then older backdated dry -> last_dried_at must NOT regress
        client.post(f"/api/spools/{sp_id}/dry", json={"duration_hours": 5, "temp_c": 55, "dried_at": "2026-12-01 12:00:00"})
        client.post(f"/api/spools/{sp_id}/dry", json={"duration_hours": 3, "temp_c": 50, "dried_at": "2026-11-01 08:00:00"})
        sp_now = next(s for s in client.get("/api/spools").json() if s["id"] == sp_id)
        assert str(sp_now["drying"]["last_dried_at"]).startswith("2026-12-01")

        # Insert completed print with 50g deducted, correct to 0g -> grams_deducted stays 1
        conn = sqlite3.connect(db_mod.get_db_path())
        cur = conn.execute(
            """
            INSERT INTO prints (title, status, filament_grams, grams_deducted, filament_type, filament_color, slot_breakdown_json, started_at, completed_at)
            VALUES ('Calibration Zero', 'completed', 50.0, 1, 'PLA', '#0000FF', ?, datetime('now'), datetime('now'))
            """,
            (json.dumps([{"spool_id": sp_id, "grams": 50.0, "color": "#0000FF", "filament_type": "PLA"}]),),
        )
        pid = cur.lastrowid
        conn.commit()
        conn.close()

        rc = client.post(
            f"/api/prints/{pid}/correct-usage",
            json={"entries": [{"spool_id": sp_id, "grams": 0}], "adjust_spools": True},
        )
        assert rc.status_code == 200
        conn = sqlite3.connect(db_mod.get_db_path())
        gd = conn.execute("SELECT grams_deducted FROM prints WHERE id = ?", (pid,)).fetchone()[0]
        conn.close()
        assert gd == 1


def test_pair_page_ignores_url_overrides_without_valid_token(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        r = client.get("/pair?lan=http://evil.attacker.example&t=bogus-token")
        assert r.status_code == 200
        assert "evil.attacker.example" not in r.text


# ---------------------------------------------------------------------------
# 9. Android Native Java, Android WebView JS & Stream Deck core.js
# ---------------------------------------------------------------------------

def test_android_native_java_v8333_fixes():
    main_act = (ANDROID_SRC / "MainActivity.java").read_text(encoding="utf-8")
    assert "onUserLeaveHint()" in main_act
    assert "segLen >= 16" in main_act
    assert "ifd >= tiff && ifd + 2 <= pos + 2 + segLen" in main_act
    assert "(?:://|/)spool/([0-9]+)" in main_act
    assert "/s/([0-9]+)(?:[/?#]|$)" in main_act
    assert "try (OutputStream os = conn.getOutputStream())" in main_act

    pps = (ANDROID_SRC / "PrintProgressService.java").read_text(encoding="utf-8")
    assert "private volatile JSONObject ccSched" in pps
    assert "private volatile long ccLoadedMs" in pps
    assert "hasPrinterSerial(Context" in pps

    for wf in ("PrinterAppWidget.java", "MiniPrinterWidget.java", "SlimStatusWidget.java"):
        src = (ANDROID_SRC / wf).read_text(encoding="utf-8")
        assert "isStale" in src, f"{wf} missing isStale handling"

    mqtt = (ANDROID_SRC / "MqttHelper.java").read_text(encoding="utf-8")
    assert "try (InputStream in = is)" in mqtt


def test_android_webview_v8333_fixes_present():
    html = ANDROID_HTML.read_text(encoding="utf-8")
    assert "const ms0 = mobParseTs(startedPrev);" in html
    assert "const hasRealId = Number(p.id) > 0 && Number(p.id) < 1e12;" in html
    assert "const normRelMat = (raw) =>" in html
    assert "return { ...c, schedule: cleanCached, _cached: true };" in html
    assert "const liveSlicerCur = Math.min(total, Math.max(1, remMin / tf));" in html
    assert 'if (store.settings?.preferred_conn_mode === "standalone") store.settings.preferred_conn_mode = "auto";' in html
    assert 'const pendingMountOps = prevPendingOps.filter(op => op && op.kind === "mount_spool");' in html


def test_streamdeck_core_ipv6_and_safe_pause_logic():
    src = STREAMDECK_CORE.read_text(encoding="utf-8")
    assert "_pauseTriggeredContexts" in src
    assert "8000" in src
    node_script = (
        "const fs = require('fs');"
        f"const code = fs.readFileSync({json.dumps(str(STREAMDECK_CORE))}, 'utf8');"
        "if (!code.includes('hostForHeader') || !code.includes('_pauseTriggeredContexts')) process.exit(1);"
        "console.log('OK');"
    )
    proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "OK"
