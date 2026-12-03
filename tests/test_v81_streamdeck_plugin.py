"""
SpoolPilot v8.1.0 — Automated Elgato Stream Deck Plugin (`com.spoolpilot.sdPlugin`) Verification Suite.

Covers:
1. Packaging & Elgato SDK v2 manifest/asset validation (`dist/SpoolPilot-StreamDeck-v8.1.0.streamDeckPlugin`).
2. SpoolPilot v8.1.0 FastAPI backend endpoints (`/api/streamdeck/status` & `POST /api/ai-guard/inspect`) on isolated mock DB.
3. End-to-end Node.js 20 Stream Deck SDK v2 runtime test against a Mock Stream Deck Host WebSocket + Mock SpoolPilot Server:
   - All 6 actions (`progress`, `temps`, `spool`, `led`, `pause`, `aiguard`)
   - Stream Deck+ Encoder `dialRotate` (cycling AMS Slot 1 -> 2 -> 3 -> 4 -> Active Spool), `dialDown` (Chamber LED), and `touchTap` (AI Guard check)
   - Accidental-press protection on `pause` (short press < threshold ignored; long hold triggers Pause/Resume with animated confirmation ring)
   - Dynamic 144x144 SVG generation (exact filament hex color tint, `<100g` low-spool alert badge, thermal colors, flashing red AI Spaghetti Alert)
   - ZERO commands ever sent to any real physical printer!
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
import websockets
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from integrations.streamdeck.build_plugin import OUTPUT_ARCHIVE, build_streamdeck_plugin, validate_manifest

PLUGIN_ROOT = REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin"


def _find_node_executable() -> str | None:
    on_path = shutil.which("node")
    if on_path:
        return on_path
    appdata = os.environ.get("APPDATA", "")
    localappdata = os.environ.get("LOCALAPPDATA", "")
    candidates: list[Path] = []
    if appdata:
        sd_node_dir = Path(appdata) / "Elgato" / "StreamDeck" / "NodeJS"
        if sd_node_dir.is_dir():
            candidates.extend(sorted(sd_node_dir.rglob("node.exe"), reverse=True))
    for fixed in (
        Path(r"C:\Program Files\nodejs\node.exe"),
        Path(localappdata) / "Programs" / "nodejs" / "node.exe" if localappdata else Path(),
    ):
        if fixed and fixed.is_file():
            candidates.append(fixed)
    return str(candidates[0]) if candidates else None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _decode_svg_data_uri(uri: str) -> str:
    prefix = "data:image/svg+xml;base64,"
    assert uri.startswith(prefix), f"Expected base64 SVG data URI, got: {uri[:60]}"
    return base64.b64decode(uri[len(prefix) :]).decode("utf-8")


def test_build_streamdeck_plugin_package_and_manifest(tmp_path: Path):
    out_pkg = tmp_path / "SpoolPilot-StreamDeck-v8.1.0.streamDeckPlugin"
    built = build_streamdeck_plugin(out_pkg)
    assert built.is_file() and built.stat().st_size > 12_000

    # Also ensure dist/ archive is built for release
    dist_built = build_streamdeck_plugin(OUTPUT_ARCHIVE)
    assert dist_built.is_file()

    manifest = validate_manifest()
    assert manifest["SDKVersion"] == 2
    assert manifest["UUID"] == "com.spoolpilot"
    assert len(manifest["Actions"]) == 6

    with zipfile.ZipFile(built, "r") as zf:
        entries = set(zf.namelist())
        assert "com.spoolpilot.sdPlugin/manifest.json" in entries
        assert "com.spoolpilot.sdPlugin/bin/plugin.js" in entries
        assert "com.spoolpilot.sdPlugin/bin/core.js" in entries
        assert "com.spoolpilot.sdPlugin/bin/svg_renderer.js" in entries
        assert "com.spoolpilot.sdPlugin/pi/pi.html" in entries
        assert "com.spoolpilot.sdPlugin/layouts/temps.json" in entries
        assert "com.spoolpilot.sdPlugin/imgs/actions/spool_key@2x.png" in entries


async def test_backend_streamdeck_status_and_ai_guard_inspect_endpoint():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_data:
        os.environ["SPOOLPILOT_DATA_DIR"] = tmp_data
        os.environ["BAMBUSPOOL_DATA_DIR"] = tmp_data

        import backend.db as db_mod
        import backend.main as main_mod

        main_mod.DEFAULT_BAMBUDDY_DATA_DIR = Path(tmp_data) / "_no_bambuddy"
        await db_mod.init_db()
        assert main_mod.app.version == "8.3.54"

        conn = await db_mod.get_db()
        try:
            await conn.execute("DELETE FROM printers")
            await conn.execute(
                """
                INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, port, mounted_spool_id, ams_type, ams_count, is_active)
                VALUES ('Voron 2.4 DeckTest', 'VORON-SD-01', '127.0.0.1', '', 'Voron 2.4 350', 'Voron Design', 'moonraker', 7125, 1, 'none', 0, 1)
                """
            )
            await conn.execute(
                """
                INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, cost_per_kg)
                VALUES ('Prusament', 'PETG', 'Galaxy', 'Orange', 'FF6A13FF', 1000.0, 200.0, 925.0, 29.0)
                """
            )
            await conn.commit()
        finally:
            await conn.close()

        main_mod.hub.state.update(
            {
                "name": "Voron 2.4 DeckTest",
                "model": "Voron 2.4 350",
                "driver_type": "moonraker",
                "lan_connected": True,
                "gcode_state": "RUNNING",
                "progress_pct": 67,
                "remaining_minutes": 24,
                "current_layer": 142,
                "total_layers": 210,
                "subtask_name": "StealthBurner_Body.gcode",
                "nozzle_temp": 245.0,
                "nozzle_target": 245.0,
                "bed_temp": 80.0,
                "bed_target": 80.0,
                "chamber_light": True,
                "mounted_spool_id": 1,
            }
        )

        # Mock snapshot directly on hub.active_driver for safe offline `/api/ai-guard/inspect` test
        img = Image.new("RGB", (320, 240), (28, 36, 48))
        ImageDraw.Draw(img).rectangle([80, 90, 240, 210], fill=(35, 175, 90))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88)
        demo_jpg = buf.getvalue()

        class _DummyDriver:
            driver_type = "moonraker"

            async def get_camera_snapshot(self) -> bytes:
                return demo_jpg

        main_mod.hub._driver = _DummyDriver()  # type: ignore[attr-defined]
        main_mod.hub.get_camera_snapshot = _DummyDriver().get_camera_snapshot  # type: ignore[method-assign]

        transport = httpx.ASGITransport(app=main_mod.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8765") as client:
            r_stat = await client.get("/api/streamdeck/status")
            assert r_stat.status_code == 200
            st = r_stat.json()
            assert st["ok"] is True
            assert st["version"] == "8.3.54"
            assert st["printer"]["progress_pct"] == 67
            assert st["printer"]["chamber_light"] is True
            assert st["active_spool"]["spool"]["material"] == "PETG"
            assert st["active_spool"]["spool"]["hex"] == "#FF6A13"
            assert st["active_spool"]["spool"]["remaining_g"] == 75.0
            assert st["active_spool"]["spool"]["low_spool"] is True
            assert len(st["ams_slots"]) == 4

            r_insp = await client.post("/api/ai-guard/inspect")
            assert r_insp.status_code == 200
            ai_res = r_insp.json()
            assert ai_res["ok"] is True
            assert ai_res["status"] in ("ok", "warning", "alert")
            assert "anomaly_score" in ai_res


async def test_node_streamdeck_sdk_v2_all_six_actions_and_encoders():
    node_exe = _find_node_executable()
    if not node_exe:
        pytest.skip("Node.js runtime not found on host")

    for js_rel in ("bin/svg_renderer.js", "bin/core.js", "bin/plugin.js", "pi/pi.js"):
        chk = subprocess.run([node_exe, "--check", str(PLUGIN_ROOT / js_rel)], capture_output=True, text=True)
        assert chk.returncode == 0, f"Syntax error in {js_rel}: {chk.stderr}"

    api_port = _free_port()
    sd_port = _free_port()
    mock_api_url = f"http://127.0.0.1:{api_port}"

    mock_state: dict[str, Any] = {
        "chamber_light": False,
        "gcode_state": "RUNNING",
        "progress_pct": 67,
        "remaining_minutes": 24,
        "current_layer": 142,
        "total_layers": 210,
        "nozzle_temp": 220.0,
        "nozzle_target": 220.0,
        "bed_temp": 65.0,
        "bed_target": 65.0,
        "ai_status": "ok",
        "ai_score": 5.0,
        "light_calls": [],
        "action_calls": [],
        "ai_inspect_calls": 0,
    }
    mock_ws_clients: list[WebSocket] = []

    mock_app = FastAPI()

    @mock_app.get("/api/streamdeck/status")
    async def _mock_sd_status():
        return {
            "ok": True,
            "version": "8.1.0",
            "dashboard_url": mock_api_url,
            "low_spool_threshold_g": 100.0,
            "printer": {
                "name": "Bambu Lab P1S Mock",
                "model": "P1S",
                "driver_type": "bambu",
                "online": True,
                "gcode_state": mock_state["gcode_state"],
                "progress_pct": mock_state["progress_pct"],
                "remaining_minutes": mock_state["remaining_minutes"],
                "current_layer": mock_state["current_layer"],
                "total_layers": mock_state["total_layers"],
                "job_name": "Gridfinity_Bin_4x4.3mf",
                "nozzle_temp": mock_state["nozzle_temp"],
                "nozzle_target": mock_state["nozzle_target"],
                "bed_temp": mock_state["bed_temp"],
                "bed_target": mock_state["bed_target"],
                "chamber_light": mock_state["chamber_light"],
                "filament_used_g": 31.4,
            },
            "active_spool": {
                "slot_key": "active",
                "title": "Mounted Spool",
                "spool": {
                    "id": 9,
                    "brand": "Polymaker",
                    "material": "ASA",
                    "subtype": "Polylite",
                    "color_name": "Crimson",
                    "hex": "#DC2626",
                    "remaining_g": 435.0,
                    "label_weight": 1000.0,
                    "pct_remaining": 44,
                    "low_spool": False,
                },
            },
            "ams_slots": [
                {
                    "index": 1,
                    "slot_key": "ams_1",
                    "title": "AMS A1",
                    "is_active": True,
                    "spool": {
                        "id": 1,
                        "brand": "Bambu Lab",
                        "material": "PLA",
                        "color_name": "Bambu Green",
                        "hex": "#00AE42",
                        "remaining_g": 640.0,
                        "label_weight": 1000.0,
                        "pct_remaining": 64,
                        "low_spool": False,
                    },
                },
                {
                    "index": 2,
                    "slot_key": "ams_2",
                    "title": "AMS A2",
                    "is_active": False,
                    "spool": {
                        "id": 2,
                        "brand": "Prusament",
                        "material": "PETG",
                        "color_name": "Prusa Orange",
                        "hex": "#FF6A13",
                        "remaining_g": 82.0,
                        "label_weight": 1000.0,
                        "pct_remaining": 8,
                        "low_spool": True,
                    },
                },
                {"index": 3, "slot_key": "ams_3", "title": "AMS A3", "is_active": False, "spool": None},
                {"index": 4, "slot_key": "ams_4", "title": "AMS A4", "is_active": False, "spool": None},
            ],
            "ai_guard": {
                "status": mock_state["ai_status"],
                "anomaly_score": mock_state["ai_score"],
                "spaghetti_score": mock_state["ai_score"],
                "blob_score": 1.0,
                "confidence": mock_state["ai_score"],
                "engine": "gemini_vision:gemini-3-flash-preview",
                "summary": "Clean print layers",
            },
        }

    @mock_app.post("/api/printer/light")
    async def _mock_light(payload: dict[str, Any]):
        on_val = bool(payload.get("on"))
        mock_state["chamber_light"] = on_val
        mock_state["light_calls"].append(on_val)
        return {"ok": True, "chamber_light": on_val}

    @mock_app.post("/api/printer/action")
    async def _mock_action(payload: dict[str, Any]):
        act = str(payload.get("action"))
        mock_state["action_calls"].append(act)
        mock_state["gcode_state"] = "PAUSE" if act == "pause" else "RUNNING"
        return {"ok": True}

    @mock_app.post("/api/ai-guard/inspect")
    async def _mock_ai_inspect():
        mock_state["ai_inspect_calls"] += 1
        return {
            "ok": True,
            "status": mock_state["ai_status"],
            "anomaly_score": mock_state["ai_score"],
            "spaghetti_score": mock_state["ai_score"],
            "blob_score": 1.0,
            "confidence": mock_state["ai_score"],
            "engine": "gemini_vision:gemini-3-flash-preview",
        }

    @mock_app.websocket("/ws")
    async def _mock_ws(ws: WebSocket):
        await ws.accept()
        mock_ws_clients.append(ws)
        try:
            await ws.send_text(json.dumps({"type": "state", "printer": {"gcode_state": mock_state["gcode_state"], "progress_pct": 67, "lan_connected": True}}))
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            if ws in mock_ws_clients:
                mock_ws_clients.remove(ws)

    cfg = uvicorn.Config(mock_app, host="127.0.0.1", port=api_port, log_level="error")
    api_server = uvicorn.Server(cfg)
    api_thread = threading.Thread(target=api_server.run, daemon=True)
    api_thread.start()
    for _ in range(30):
        try:
            if httpx.get(f"{mock_api_url}/api/streamdeck/status", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    # Mock Elgato Stream Deck Host WebSocket server
    received_from_plugin: list[dict[str, Any]] = []
    plugin_ws_conn: list[Any] = []
    connected_ev = asyncio.Event()

    async def _sd_host_handler(websocket: Any):
        plugin_ws_conn.append(websocket)
        async for raw in websocket:
            msg = json.loads(raw)
            received_from_plugin.append(msg)
            if msg.get("event") == "registerPlugin":
                connected_ev.set()
            elif msg.get("event") == "getGlobalSettings":
                await websocket.send(
                    json.dumps(
                        {
                            "event": "didReceiveGlobalSettings",
                            "payload": {"settings": {"serverUrl": mock_api_url}},
                        }
                    )
                )

    sd_server = await websockets.serve(_sd_host_handler, "127.0.0.1", sd_port)
    child_env = {**os.environ, "SPOOLPILOT_DISABLE_PORT_FALLBACK": "1"}
    proc = subprocess.Popen(
        [
            node_exe,
            str(PLUGIN_ROOT / "bin" / "plugin.js"),
            "-port",
            str(sd_port),
            "-pluginUUID",
            "com.spoolpilot",
            "-registerEvent",
            "registerPlugin",
            "-info",
            "{}",
        ],
        env=child_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    try:
        await asyncio.wait_for(connected_ev.wait(), timeout=6.0)
        ws = plugin_ws_conn[0]
        await asyncio.sleep(0.35)

        # Spawn all 6 Keypad actions + 3 Stream Deck+ Encoder actions!
        appear_events = [
            ("com.spoolpilot.progress", "ctx-prog-key", "Keypad", {}),
            ("com.spoolpilot.progress", "ctx-prog-enc", "Encoder", {}),
            ("com.spoolpilot.temps", "ctx-temp-key", "Keypad", {}),
            ("com.spoolpilot.temps", "ctx-temp-enc", "Encoder", {}),
            ("com.spoolpilot.spool", "ctx-spool-key", "Keypad", {"slotMode": "active"}),
            ("com.spoolpilot.spool", "ctx-spool-enc", "Encoder", {"slotMode": "ams_1"}),
            ("com.spoolpilot.led", "ctx-led-key", "Keypad", {}),
            ("com.spoolpilot.pause", "ctx-pause-key", "Keypad", {"holdDurationMs": 550}),
            ("com.spoolpilot.aiguard", "ctx-ai-key", "Keypad", {}),
        ]
        for act_uuid, ctx_id, ctrl, st_obj in appear_events:
            await ws.send(
                json.dumps(
                    {
                        "event": "willAppear",
                        "action": act_uuid,
                        "context": ctx_id,
                        "payload": {"controller": ctrl, "settings": st_obj},
                    }
                )
            )
        await asyncio.sleep(0.35)

        def _latest_event(ev_name: str, ctx: str | None = None) -> dict[str, Any] | None:
            for item in reversed(received_from_plugin):
                if item.get("event") == ev_name and (ctx is None or item.get("context") == ctx):
                    return item
            return None

        # 1. Verify Progress Keypad SVG & Encoder $B1 layout
        prog_img_msg = _latest_event("setImage", "ctx-prog-key")
        assert prog_img_msg is not None
        prog_svg = _decode_svg_data_uri(prog_img_msg["payload"]["image"])
        assert "67%" in prog_svg and "24m" in prog_svg and "L 142/210" in prog_svg

        prog_enc_msg = _latest_event("setFeedback", "ctx-prog-enc")
        assert prog_enc_msg is not None
        assert prog_enc_msg["payload"]["indicator"]["value"] == 67

        # Press Progress key -> opens Dashboard URL; tap Progress Touch Strip -> triggers AI Guard inspect!
        await ws.send(json.dumps({"event": "keyUp", "action": "com.spoolpilot.progress", "context": "ctx-prog-key", "payload": {}}))
        await ws.send(json.dumps({"event": "touchTap", "action": "com.spoolpilot.progress", "context": "ctx-prog-enc", "payload": {}}))
        await asyncio.sleep(0.25)
        open_msg = _latest_event("openUrl")
        assert open_msg is not None and mock_api_url in open_msg["payload"]["url"]
        assert mock_state["ai_inspect_calls"] >= 1

        # 2. Verify Temps Keypad SVG & Encoder dual-temp layout + Dial Press toggles Chamber LED
        temp_svg = _decode_svg_data_uri(_latest_event("setImage", "ctx-temp-key")["payload"]["image"])
        assert "220°" in temp_svg and "65°" in temp_svg
        temp_enc_svg = _decode_svg_data_uri(_latest_event("setFeedback", "ctx-temp-enc")["payload"]["canvas"])
        assert "NOZZLE" in temp_enc_svg and "BED" in temp_enc_svg

        await ws.send(json.dumps({"event": "dialDown", "action": "com.spoolpilot.temps", "context": "ctx-temp-enc", "payload": {}}))
        await asyncio.sleep(0.25)
        assert mock_state["light_calls"] == [True]
        assert "LED ON" in _decode_svg_data_uri(_latest_event("setImage", "ctx-led-key")["payload"]["image"])

        # 3. Verify LED Keypad 1-click toggle back to OFF
        await ws.send(json.dumps({"event": "keyUp", "action": "com.spoolpilot.led", "context": "ctx-led-key", "payload": {}}))
        await asyncio.sleep(0.25)
        assert mock_state["light_calls"] == [True, False]
        assert "LED OFF" in _decode_svg_data_uri(_latest_event("setImage", "ctx-led-key")["payload"]["image"])

        # 4. Verify Spool Keypad (#DC2626 ASA 435g) & Stream Deck+ Encoder Dial Rotation across AMS 1 -> 2 (<100g LOW!) -> 3 -> 4 -> Active
        spool_key_svg = _decode_svg_data_uri(_latest_event("setImage", "ctx-spool-key")["payload"]["image"])
        assert "#DC2626" in spool_key_svg and "ASA" in spool_key_svg and "435g" in spool_key_svg

        # Rotate Encoder clockwise 1 tick: ams_1 (#00AE42) -> ams_2 (#FF6A13, 82g LOW!)
        await ws.send(
            json.dumps(
                {
                    "event": "dialRotate",
                    "action": "com.spoolpilot.spool",
                    "context": "ctx-spool-enc",
                    "payload": {"ticks": 1, "pressed": False},
                }
            )
        )
        await asyncio.sleep(0.2)
        sp_fb_2 = _latest_event("setFeedback", "ctx-spool-enc")["payload"]
        assert "#FF6A13" in sp_fb_2["indicator"]["bar_bg_c"]
        assert "LOW 82g" in sp_fb_2["value"]
        sp_enc_icon_svg = _decode_svg_data_uri(sp_fb_2["icon"])
        assert "LOW" in sp_enc_icon_svg and "82g" in sp_enc_icon_svg

        # Rotate 3 more ticks: ams_2 -> ams_3 -> ams_4 -> active (#DC2626)
        await ws.send(
            json.dumps(
                {
                    "event": "dialRotate",
                    "action": "com.spoolpilot.spool",
                    "context": "ctx-spool-enc",
                    "payload": {"ticks": 3, "pressed": False},
                }
            )
        )
        await asyncio.sleep(0.2)
        sp_fb_act = _latest_event("setFeedback", "ctx-spool-enc")["payload"]
        assert "#DC2626" in sp_fb_act["indicator"]["bar_bg_c"]

        # 5. Verify Safe Pause / Resume Long-Press Protection
        # 5a) Short accidental tap (180ms < 550ms) MUST NOT send pause!
        await ws.send(json.dumps({"event": "keyDown", "action": "com.spoolpilot.pause", "context": "ctx-pause-key", "payload": {"settings": {"holdDurationMs": 550}}}))
        await asyncio.sleep(0.18)
        await ws.send(json.dumps({"event": "keyUp", "action": "com.spoolpilot.pause", "context": "ctx-pause-key", "payload": {"settings": {"holdDurationMs": 550}}}))
        await asyncio.sleep(0.2)
        assert mock_state["action_calls"] == [], f"Short press must NEVER pause! Got: {mock_state['action_calls']}"

        # 5b) Intentional long hold (720ms > 550ms) MUST animate hold ring and send 'pause'!
        await ws.send(json.dumps({"event": "keyDown", "action": "com.spoolpilot.pause", "context": "ctx-pause-key", "payload": {"settings": {"holdDurationMs": 550}}}))
        await asyncio.sleep(0.72)
        await ws.send(json.dumps({"event": "keyUp", "action": "com.spoolpilot.pause", "context": "ctx-pause-key", "payload": {"settings": {"holdDurationMs": 550}}}))
        await asyncio.sleep(0.2)
        assert mock_state["action_calls"] == ["pause"]

        # 6. Verify AI Spaghetti Guard 1-click check & live red flashing alert on Progress key!
        mock_state["ai_status"] = "alert"
        mock_state["ai_score"] = 91.0
        prev_ai_calls = mock_state["ai_inspect_calls"]
        await ws.send(json.dumps({"event": "keyUp", "action": "com.spoolpilot.aiguard", "context": "ctx-ai-key", "payload": {}}))
        await asyncio.sleep(0.3)
        assert mock_state["ai_inspect_calls"] == prev_ai_calls + 1

        ai_alert_svg = _decode_svg_data_uri(_latest_event("setImage", "ctx-ai-key")["payload"]["image"])
        assert "ALERT" in ai_alert_svg and "91%" in ai_alert_svg

        prog_alert_svg = _decode_svg_data_uri(_latest_event("setImage", "ctx-prog-key")["payload"]["image"])
        assert "AI ALERT" in prog_alert_svg and "SPAGHETTI" in prog_alert_svg
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        sd_server.close()
        await sd_server.wait_closed()
        api_server.should_exit = True
