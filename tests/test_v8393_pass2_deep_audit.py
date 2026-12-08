"""Regression tests for SpoolPilot v8.3.93 Pass-2 deep audit (40 fixes across drivers, model_hub, mesh_engine, recommendation_engine, lan_discovery, preflight_and_spoolman, ams_swap, updater, notifier, slicer_bridge, camera_stream, desktop_app, MqttHelper, gcode_studio.js, Stream Deck PI/SVG)."""

from __future__ import annotations

import asyncio
import io
import subprocess
import zipfile
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_lan_discovery_blocks_ssrf_and_invalid_custom_targets():
    from backend import lan_discovery

    probed: list[tuple[str, int]] = []

    async def _fake_probe(_client, ip, port):
        probed.append((ip, port))
        return None

    async def _fake_tls(ip, port=8883):
        probed.append((ip, port))
        return None

    orig_m, orig_p, orig_o, orig_t = (
        lan_discovery._probe_moonraker,
        lan_discovery._probe_prusalink,
        lan_discovery._probe_octoprint,
        lan_discovery._probe_bambu_tls,
    )
    lan_discovery._probe_moonraker = _fake_probe
    lan_discovery._probe_prusalink = _fake_probe
    lan_discovery._probe_octoprint = _fake_probe
    lan_discovery._probe_bambu_tls = _fake_tls
    try:
        res = asyncio.run(
            lan_discovery.discover_lan_printers(
                timeout_sec=1.0,
                custom_targets=[
                    {"ip": "169.254.169.254", "ports": [80]},
                    {"ip": "8.8.8.8", "ports": [80]},
                    {"ip": "evil.com/path#", "ports": [80]},
                    {"ip": "127.0.0.1", "ports": [-1, 99999, 7125]},
                ],
            )
        )
        assert res["ok"] is True
        assert all(ip == "127.0.0.1" and port == 7125 for ip, port in probed)
        assert ("127.0.0.1", 7125) in probed
    finally:
        lan_discovery._probe_moonraker = orig_m
        lan_discovery._probe_prusalink = orig_p
        lan_discovery._probe_octoprint = orig_o
        lan_discovery._probe_bambu_tls = orig_t


def test_spoolman_ssrf_and_preflight_multiplate_fallback(tmp_path: Path):
    from backend import preflight_and_spoolman as pfs
    from backend.threemf import Parsed3MF

    for bad_url in (
        "http://169.254.169.254/latest/meta-data/?x=/api/v1/spool",
        "http://metadata.google.internal/api/v1/spool",
        "http://127.0.0.1:8090/api/settings?x=/api/v1/spool",
        "http://127.0.0.1:7912/api/v1/spool#frag",
        "http://0.0.0.0:7912",
    ):
        with pytest.raises(ValueError):
            asyncio.run(pfs.fetch_spoolman_live_spools(bad_url))

    # Multi-plate G-code fallback must read requested plate 2 instead of plate 1
    zpath = tmp_path / "multi.3mf"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", "; filament_type = PLA\n; total filament weight [g] : 10.0\n")
        zf.writestr("Metadata/plate_2.gcode", "; filament_type = PETG\n; total filament weight [g] : 88.5\n")

    parsed = Parsed3MF(plate_index=2, slots=[])
    enhanced = pfs._parse_gcode_multifilament_fallback(zpath, parsed, wanted_plate=2)
    assert enhanced.slots
    assert enhanced.slots[0].filament_type == "PETG"
    assert abs(enhanced.total_grams - 88.5) < 0.2


def test_ams_swap_multiplate_zero_margin_corrupt_zip_and_paht_density():
    from backend import ams_swap

    # 1. PAHT density is 1.18 (not shadowed by PA = 1.14)
    assert ams_swap._density_for_material("PAHT-CF") == 1.18
    assert ams_swap._density_for_material("PA-CF") == 1.14

    # 2. Multi-plate slice_info.config selects plate 2 grams and honors safety_margin_g=0.0
    buf = io.BytesIO()
    slice_xml = """<config>
      <plate>
        <metadata key="index" value="1"/>
        <filament id="1" type="PLA" color="#FFFFFF" used_g="15.0"/>
      </plate>
      <plate>
        <metadata key="index" value="2"/>
        <filament id="1" type="PETG" color="#FF0000" used_g="100.0"/>
      </plate>
    </config>"""
    gcode = "\n".join([
        "T0",
        "M83",
        "; CHANGE_LAYER",
        "G1 X10 E50.0",
        "; CHANGE_LAYER",
        "G1 X20 E50.0",
        "; CHANGE_LAYER",
        "G1 X30 E50.0",
    ])
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Metadata/slice_info.config", slice_xml)
        zf.writestr("Metadata/plate_1.gcode", gcode)
        zf.writestr("Metadata/plate_2.gcode", gcode)

    res = ams_swap.analyze_3mf_for_spool_finisher(
        buf.getvalue(),
        "multi.gcode.3mf",
        remaining_g=50.0,
        safety_margin_g=0.0,
        source_tool_idx=0,
        plate_index=2,
    )
    assert res["ok"] is True
    assert abs(res["total_source_g"] - 100.0) < 0.2
    assert res["safety_margin_g"] == 0.0
    assert abs(res["target_cutover_g"] - 50.0) < 0.2

    # 3. Non-finite remaining_g / safety_margin_g does not produce inf/nan
    res_inf = ams_swap.analyze_3mf_for_spool_finisher(
        buf.getvalue(), "multi.gcode.3mf", remaining_g=float("inf"), safety_margin_g=float("nan"), plate_index=2
    )
    assert res_inf["ok"] is True
    assert res_inf["safety_margin_g"] == 6.0


def test_updater_rejects_truncated_download_and_redirect_exhaustion(tmp_path: Path):
    from backend import updater

    # Truncated download (Content-Length: 1000, body only 10 bytes)
    def _trunc_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-length": "1000"}, content=b"shortbytes")

    async def _run_trunc():
        async with httpx.AsyncClient(transport=httpx.MockTransport(_trunc_handler)) as cli:
            await updater._stream_verified_download(
                f"https://github.com/{updater.GITHUB_REPO}/releases/download/v8.3.93/SpoolPilot_Setup_v8.3.93.exe",
                tmp_path / "setup.exe",
                "8.3.93",
                http_client=cli,
            )

    with pytest.raises(RuntimeError, match="Incomplete"):
        asyncio.run(_run_trunc())
    assert not (tmp_path / "setup.exe").exists()

    # Redirect loop exhaustion must NOT promote a pre-existing stale .part file
    stale_part = tmp_path / "setup2.exe.part"
    stale_part.write_bytes(b"STALE_EVIL_PAYLOAD")

    def _redir_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": str(req.url)})

    async def _run_redir():
        async with httpx.AsyncClient(transport=httpx.MockTransport(_redir_handler)) as cli:
            await updater._stream_verified_download(
                f"https://github.com/{updater.GITHUB_REPO}/releases/download/v8.3.93/SpoolPilot_Setup_v8.3.93.exe",
                tmp_path / "setup2.exe",
                "8.3.93",
                http_client=cli,
            )

    with pytest.raises(RuntimeError, match="Too many redirects"):
        asyncio.run(_run_redir())
    assert not (tmp_path / "setup2.exe").exists()


def test_notifier_ssrf_trailing_dot_and_slicer_unc_rejection():
    from backend import notifier, slicer_bridge

    assert notifier._is_safe_external_push_url("http://metadata.google.internal./") is False
    assert notifier._is_safe_external_push_url("http://sub.localhost./topic") is False
    assert notifier._is_safe_external_push_url("http://127.1:8090/test") is False

    r_unc = slicer_bridge.open_in_slicer([r"\\attacker\share\model.3mf"])
    assert r_unc["ok"] is False
    r_bad = slicer_bridge.open_in_slicer([r"C:\bad*path?.stl"])
    assert r_bad["ok"] is False


def test_drivers_redirect_strips_api_key_bambu_printer_guard_and_octoprint_offline():
    from backend.drivers.bambu_driver import BambuPrinterDriver
    from backend.drivers.base import normalize_host_and_base_url
    from backend.drivers.octoprint_driver import OctoPrintDriver

    # 1. Empty hostname URL returns empty base_url
    h, _, base = normalize_host_and_base_url("http://", 0, 7125)
    assert h == "" and base == ""

    # 2. Cross-host redirect in _fetch_http_snapshot must strip X-Api-Key
    seen_headers: list[dict[str, str]] = []

    from PIL import Image

    jpeg_buf = io.BytesIO()
    Image.new("RGB", (4, 4), (255, 0, 0)).save(jpeg_buf, format="JPEG")
    valid_jpeg = jpeg_buf.getvalue()

    def _cam_handler(req: httpx.Request) -> httpx.Response:
        seen_headers.append({k.lower(): v for k, v in req.headers.items()})
        if req.url.host == "192.168.1.50":
            return httpx.Response(302, headers={"location": "http://192.168.1.99/snap.jpg"})
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=valid_jpeg)

    drv_octo = OctoPrintDriver(ip_address="192.168.1.50", port=5000, api_key="SECRET_KEY_123")
    orig_client = httpx.AsyncClient
    httpx.AsyncClient = lambda *a, **kw: orig_client(transport=httpx.MockTransport(_cam_handler), **kw)  # type: ignore[assignment]
    try:
        jpg = asyncio.run(drv_octo._fetch_http_snapshot(["http://192.168.1.50/webcam"], headers={"X-Api-Key": "SECRET_KEY_123"}))
        assert jpg is not None and jpg.startswith(b"\xff\xd8")
        assert len(seen_headers) == 2
        assert seen_headers[0].get("x-api-key") == "SECRET_KEY_123"
        assert "x-api-key" not in seen_headers[1]
    finally:
        httpx.AsyncClient = orig_client  # type: ignore[assignment]

    # 3. OctoPrint "Offline after error" -> OFFLINE, online=False
    def _octo_offline(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/api/printer"):
            return httpx.Response(
                200,
                json={"state": {"text": "Offline after error", "flags": {"closedOrError": True, "error": False, "printing": False}}},
            )
        return httpx.Response(200, json={"state": "Offline after error", "progress": {}})

    httpx.AsyncClient = lambda *a, **kw: orig_client(transport=httpx.MockTransport(_octo_offline), **kw)  # type: ignore[assignment]
    try:
        tel = asyncio.run(drv_octo.get_status())
        assert tel.state == "OFFLINE"
        assert tel.online is False
    finally:
        httpx.AsyncClient = orig_client  # type: ignore[assignment]

    # 4. BambuPrinterDriver refuses pause/stop/get_slots when hub is on another printer & returns OFFLINE when offline
    class _FakeHub:
        def __init__(self, state):
            self.state = state
            self.actions: list[str] = []

        async def _bambu_print_action(self, act: str):
            self.actions.append(act)
            return True, act

    hub_a = _FakeHub({"ip_address": "192.168.1.10", "serial_number": "030AAAA11111", "printer_online": False, "gcode_state": "RUNNING", "ams_trays": {"0:0": {"id": 0}}})
    drv_b = BambuPrinterDriver(ip_address="192.168.1.20", serial_number="039BBBB22222", hub=hub_a)
    ok_stop, _ = asyncio.run(drv_b.stop())
    assert ok_stop is False
    assert hub_a.actions == []
    assert asyncio.run(drv_b.get_slots()) == []

    drv_a = BambuPrinterDriver(ip_address="192.168.1.10", serial_number="030AAAA11111", hub=hub_a)
    tel_a = asyncio.run(drv_a.get_status())
    assert tel_a.online is False
    assert tel_a.state == "OFFLINE"


def test_model_hub_mesh_engine_and_recommendation_engine_fixes(tmp_path: Path):
    from backend import mesh_engine, model_hub, recommendation_engine

    # 1. model_hub: 0g per-slot filament breakdown falls back to weight_g / len(fils)
    item = {"title": "Big Box", "weight_g": 120.0, "duration_sec": 3600, "filaments": [{"type": "PLA", "color": "#FFFFFF", "grams": 0.0}]}
    spools = [{"id": 1, "material": "PLA", "hex": "#FFFFFF", "remaining_g": 5.0, "cost_per_kg": 60.0, "archived": 0}]
    model_hub.match_model_against_spools(item, spools)
    assert item["spool_match_status"] == "insufficient"
    assert item["estimated_cost_pln"] > 5.0

    # 2. model_hub: passes_pro_filters_24 enforces PA/PC engineering material filter
    assert model_hub.passes_pro_filters_24({"title": "PLA Benchy", "filaments": [{"type": "PLA"}]}, material="PA") is False
    assert model_hub.passes_pro_filters_24({"title": "PA-CF Bracket", "filaments": [{"type": "PA-CF"}]}, material="PA") is True

    # 3. model_hub: enrich_model_pro_metadata ignores archived spools
    arch_item = {"title": "Clip", "weight_g": 20.0, "filaments": [{"type": "PLA", "grams": 20.0}]}
    model_hub.enrich_model_pro_metadata(
        arch_item,
        [{"id": 1, "material": "PLA", "hex": "#FFFFFF", "remaining_g": 50.0, "assigned_slots": ["A1"], "archived": 1}],
    )
    assert arch_item["ams_palette_match_pct"] == 0
    assert arch_item["spool_killer_pct"] == 0.0

    # 4. mesh_engine: 3MF unit="meter" + build transform scaling & OBJ tab-delimited + bad vertex preserving indices
    mf_path = tmp_path / "unit_meter.3mf"
    model_xml = """<model unit="meter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
      <resources>
        <object id="1" type="model">
          <mesh>
            <vertices>
              <vertex x="0" y="0" z="0"/>
              <vertex x="0.01" y="0" z="0"/>
              <vertex x="0" y="0.01" z="0"/>
              <vertex x="0" y="0" z="0.01"/>
            </vertices>
            <triangles>
              <triangle v1="0" v2="1" v3="2"/>
              <triangle v1="0" v2="1" v3="3"/>
            </triangles>
          </mesh>
        </object>
      </resources>
      <build>
        <item objectid="1" transform="2 0 0 0 2 0 0 0 2 0 0 0"/>
      </build>
    </model>"""
    with zipfile.ZipFile(mf_path, "w") as zf:
        zf.writestr("3D/3dmodel.model", model_xml)
    st = mesh_engine.compute_mesh_stats(mf_path)
    assert abs(st.dim_x_mm - 20.0) < 0.2  # 0.01m * 1000mm/m * scale(2) = 20mm!

    obj_path = tmp_path / "tab.obj"
    obj_path.write_text("v\t0\t0\t0\nv\tbad\tnan\t0\nv\t10\t0\t0\nv\t0\t10\t0\nf\t1\t3\t4\n", encoding="utf-8")
    obj_tris = mesh_engine._read_obj_triangles(obj_path)
    assert len(obj_tris) == 1
    assert obj_tris[0][1] == (10.0, 0.0, 0.0)

    # 5. mesh_engine: infinite volume never raises OverflowError
    assert mesh_engine.estimate_print_from_volume(float("inf"), float("inf")) == (0.0, 0)

    # 6. recommendation_engine: missing effective_cost_per_kg no longer raises KeyError
    bundle = recommendation_engine.build_offline_curated_recommendations(
        spools=[{"id": 1, "material": "PLA", "color_name": "White", "remaining_g": 500.0, "cost_per_kg": 75.0}],
        prints=[],
        orders=[],
        motogodziny=0.0,
    )
    assert bundle["smart_blueprints"]


def test_streamdeck_svg_renderer_and_android_mqtt_helper_contracts():
    # Live Node check: svg_renderer never emits NaN% on bad AI Guard scores or bad customLowGrams
    js_check = (
        "const r = require('./integrations/streamdeck/com.spoolpilot.sdPlugin/bin/svg_renderer.js');"
        "const snap = { serverReachable: true, printer: { online: true, gcode_state: 'RUNNING' }, "
        "aiGuard: { enabled: true, status: 'alert', anomaly_score: 'bad', spaghetti_score: 'oops', blob_score: null }, "
        "activeSpool: { spool: { material: 'PLA', color_name: 'Red', remaining_g: 50, label_weight: 1000 } } };"
        "const k1 = r.renderProgressKeySvg(snap, 0);"
        "const k2 = r.renderAiGuardKeySvg(snap, false);"
        "const sv = r.resolveSpoolView(snap, 'active', 'not-a-num');"
        "if (k1.includes('NaN') || k2.includes('NaN') || !Number.isFinite(sv.lowThr)) process.exit(1);"
        "console.log('OK', sv.lowThr);"
    )
    res = subprocess.run(["node", "-e", js_check], cwd=str(ROOT), capture_output=True, text=True)
    assert res.returncode == 0, res.stderr

    mqtt_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java").read_text(encoding="utf-8")
    assert 'port == 443 ? host : (host + ":" + port)' in mqtt_java
    assert '"HEAD".equalsIgnoreCase(method)' in mqtt_java

    gs_js = (ROOT / "frontend" / "gcode_studio.js").read_text(encoding="utf-8")
    assert "const seq = ++gs.mgrSeq;" in gs_js
    assert "clearTimeout(gs.melTimer);" in gs_js


def test_offline_early_dryer_stop_reconciles_auto_completed_timer(tmp_path: Path, monkeypatch):
    import sqlite3
    from datetime import datetime, timedelta, timezone
    from fastapi.testclient import TestClient

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        r_sp = client.post(
            "/api/spools",
            json={"brand": "Bambu Lab", "material": "PETG", "color_name": "Black", "rgba": "000000FF"},
        )
        assert r_sp.status_code == 200
        sp_id = r_sp.json()["id"]

        now = datetime.now(timezone.utc)
        started_at = (now - timedelta(hours=10)).strftime("%Y-%m-%d %H:%M:%S")
        until_at = (now - timedelta(hours=4)).strftime("%Y-%m-%d %H:%M:%S")
        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute(
            "UPDATE spools SET drying_started_at = ?, drying_until = ?, drying_target_temp = 65 WHERE id = ?",
            (started_at, until_at, sp_id),
        )
        conn.commit()
        conn.close()

        # Deterministically run the background auto-completer FIRST (simulating PC waking up before phone syncs)
        async def _run_auto():
            c = await db_mod.get_db()
            try:
                return await main_mod._auto_complete_expired_dryers(c)
            finally:
                await c.close()

        asyncio.run(_run_auto())
        logs_before = client.get(f"/api/drying-logs?spool_id={sp_id}").json()["items"]
        assert len(logs_before) == 1
        assert abs(float(logs_before[0]["duration_hours"]) - 6.0) < 0.2

        # Phone now syncs an earlier stop (4h after start)
        stop_dt = now - timedelta(hours=6)
        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_reconcile_dry_1",
                        "kind": "dryer_stop",
                        "spool_id": sp_id,
                        "complete": True,
                        "ts": stop_dt.isoformat(),
                    }
                ]
            },
        )
        assert r_sync.status_code == 200
        assert r_sync.json()["applied"] == 1

        logs_after = client.get(f"/api/drying-logs?spool_id={sp_id}").json()["items"]
        assert len(logs_after) == 1  # reconciled in place, no duplicate log row
        assert abs(float(logs_after[0]["duration_hours"]) - 4.0) < 0.2
        assert logs_after[0]["dried_at"].startswith(stop_dt.strftime("%Y-%m-%d %H:"))

        conn2 = sqlite3.connect(db_mod.get_db_path())
        db_last_at, db_last_hrs = conn2.execute(
            "SELECT last_dried_at, last_dried_hours FROM spools WHERE id = ?",
            (sp_id,),
        ).fetchone()
        conn2.close()
        assert abs(float(db_last_hrs) - 4.0) < 0.2
        assert str(db_last_at).startswith(stop_dt.strftime("%Y-%m-%d %H:"))

