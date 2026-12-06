"""Regression tests for v8.3.43: Deep Bug Audit Fixes, Gemini 2026 Models & Calm UI Polish."""

from __future__ import annotations

import asyncio
import io
import json
import re
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def _make_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (24, 140, 72)).save(buf, format="JPEG")
    return buf.getvalue()


def test_gemini_vision_models_exclude_deprecated_and_discover_ranks_correctly():
    """Deprecated gemini-2.5-flash / gemini-3.7-flash must be excluded; dynamic discovery ranks Flash GA highest."""
    import backend.ai_guard as ag
    from backend.label_scanner import SCANNER_GEMINI_MODELS

    for bad in ("gemini-2.5-flash", "gemini-3.7-flash"):
        assert bad not in ag.GEMINI_VISION_MODELS
        assert bad not in SCANNER_GEMINI_MODELS

    assert ag.GEMINI_VISION_MODELS[0] == "gemini-3.8-flash"
    assert "gemini-3.5-flash-lite" in ag.GEMINI_VISION_MODELS

    class _FakeResp:
        def __init__(self, code: int, payload: dict):
            self.status_code = code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    class _FakeClient:
        async def get(self, url, params=None, headers=None, timeout=10.0):
            assert headers and headers.get("x-goog-api-key") == "AIzaTestDiscoveryKey99"
            assert not params or "key" not in params
            return _FakeResp(
                200,
                {
                    "models": [
                        {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-3.7-flash", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-2.0-flash", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-3.8-flash-lite-tts", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
                        {"name": "models/gemini-3-flash-preview", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-4.0-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                    ]
                },
            )

    ag._DISCOVERED_MODELS_CACHE.clear()
    discovered = asyncio.run(ag.discover_gemini_vision_models(_FakeClient(), "AIzaTestDiscoveryKey99"))
    assert "gemini-2.5-flash" not in discovered
    assert "gemini-3.7-flash" not in discovered
    assert "gemini-2.0-flash" not in discovered
    assert "gemini-3.8-flash-lite-tts" not in discovered
    assert "text-embedding-004" not in discovered
    assert discovered[0] == "gemini-3.8-flash"
    assert discovered[1] == "gemini-4.0-flash-lite"
    assert "gemini-3.5-flash-lite" in discovered


def test_ai_guard_gemini_404_falls_back_to_discovered_model(monkeypatch):
    """When static models return 404 (model no longer available), AI Guard auto-discovers and succeeds."""
    import backend.ai_guard as ag

    ag._DISCOVERED_MODELS_CACHE.clear()
    ag._LAST_WORKING_MODEL = None

    class _FakeResp:
        def __init__(self, code: int, payload: dict):
            self.status_code = code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    called_models: list[str] = []

    async def _fake_get(self, url, *args, **kwargs):
        return _FakeResp(
            200,
            {
                "models": [
                    {"name": "models/gemini-4.1-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                ]
            },
        )

    async def _fake_post(self, url, *args, **kwargs):
        called_models.append(str(url))
        if "gemini-4.1-flash-lite" in str(url):
            return _FakeResp(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "status": "ok",
                                                "spaghetti_score": 2.0,
                                                "blob_score": 1.0,
                                                "summary": "Clean layers visible on PEI plate.",
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        return _FakeResp(404, {"error": {"message": "This model is no longer available to new users."}})

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)

    guard = ag.AICameraGuard()
    res = asyncio.run(
        guard._analyze_gemini_vision(
            _make_jpeg_bytes(),
            api_key="AIzaTestFallbackKey404",
            layer_info="Layer 42/100 (42%)",
            lang="en",
        )
    )
    assert res is not None
    assert res["status"] == "ok"
    assert res["engine"] == "gemini_vision (gemini-4.1-flash-lite)"
    assert ag._LAST_WORKING_MODEL == "gemini-4.1-flash-lite"
    assert any("gemini-4.1-flash-lite" in u for u in called_models)
    ag._LAST_WORKING_MODEL = None


def test_printer_hub_online_offline_notif_and_reattach_and_cancelled_deferral(tmp_path, monkeypatch):
    """Verify _emit_online_offline_notif has no TypeError, _set_printer_online saves reattach duration, and CancelledError drains deferred finalizations."""
    import backend.db as db_mod
    from backend.printer_hub import PrinterHub

    monkeypatch.setattr(db_mod, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "spoolpilot_v8343.db")

    async def _run():
        await db_mod.init_db()
        hub = PrinterHub()
        hub.state["printer_id"] = 1
        hub.state["printer_name"] = "Bambu P1S"
        hub._offline_since_mono = time.monotonic() - 125.0

        # 1. _emit_online_offline_notif must NOT raise TypeError and must insert a DB notification
        await hub._emit_online_offline_notif(came_online=False, mode="lan_mqtt")
        conn = await db_mod.get_db()
        try:
            cur = await conn.execute("SELECT category, title FROM notifications ORDER BY id DESC LIMIT 1")
            row = await cur.fetchone()
            assert row is not None
            assert "Offline" in row["title"]
        finally:
            await conn.close()

        # 2. _set_printer_online preserves _pending_offline_reattach_sec before clearing _offline_since_mono
        hub._set_printer_online("lan_mqtt")
        assert hub._offline_since_mono is None
        assert hub._pending_offline_reattach_sec >= 120.0

        # 3. _reconcile_orphaned_printing_rows MUST skip IDs in _finalizing_print_ids
        conn2 = await db_mod.get_db()
        try:
            cur_ins = await conn2.execute(
                """
                INSERT INTO prints (printer_id, title, filename, status, started_at)
                VALUES (1, 'ActiveFinalizeJob', 'job.3mf', 'finalizing', datetime('now'))
                """
            )
            fin_id = int(cur_ins.lastrowid)
            await conn2.commit()
        finally:
            await conn2.close()

        hub._finalizing_print_ids.add(fin_id)
        await hub._reconcile_orphaned_printing_rows("IDLE", min_age_sec=0)
        conn3 = await db_mod.get_db()
        try:
            cur_chk = await conn3.execute("SELECT status FROM prints WHERE id = ?", (fin_id,))
            row_chk = await cur_chk.fetchone()
            assert row_chk["status"] == "finalizing"
        finally:
            await conn3.close()
        hub._finalizing_print_ids.discard(fin_id)

        # 4. CancelledError inside _handle_mqtt_payload_locked must STILL spawn deferred finalizations in finally:
        spawned: list[tuple[str, str]] = []
        done_evt = asyncio.Event()

        async def _fake_fin(sess, outcome):
            spawned.append((sess.task_id, outcome))
            done_evt.set()

        async def _cancel_after_defer(_payload):
            hub._deferred_finalizations.append((SimpleNamespace(task_id="cancelled-job-9", print_db_id=None), "success"))
            raise asyncio.CancelledError()

        hub._finalize_detached_session = _fake_fin
        hub._handle_mqtt_payload_locked = _cancel_after_defer
        with pytest.raises(asyncio.CancelledError):
            await hub._handle_mqtt_payload({"print": {}})
        await asyncio.wait_for(done_evt.wait(), timeout=2.0)
        await hub.wait_for_finalizations(timeout=2.0)
        assert spawned == [("cancelled-job-9", "success")]

    asyncio.run(_run())


def test_qr_labels_preserve_cold_plate_zero_and_unset_temps():
    """Cold plate bed_temp=0 must render 0°C (not 60°C), and missing nozzle/bed temps must not be fabricated."""
    from backend.qr_nfc_pricing import render_printable_qr_labels_html

    html_cold = render_printable_qr_labels_html(
        [
            {
                "id": 1,
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Ivory White",
                "hex": "#FFFFFF",
                "remaining_grams": 800,
                "initial_grams": 1000,
                "nozzle_temp": 215,
                "bed_temp": 0,
            },
            {
                "id": 2,
                "brand": "eSUN",
                "material": "PETG",
                "subtype": "",
                "color_name": "Clear",
                "hex": "#DDDDDD",
                "remaining_grams": 500,
                "initial_grams": 1000,
                "nozzle_temp": None,
                "bed_temp": None,
            },
        ],
        host_url="http://127.0.0.1:8090",
    )
    assert "215°C/0°C" in html_cold
    assert "220°C" not in html_cold
    assert "60°C" not in html_cold


def test_patch_settings_validates_ai_guard_sensitivity_bounds(tmp_path, monkeypatch):
    """PATCH /api/settings must validate ai_guard_sensitivity in [0, 100] and reject garbage values with 422."""
    import backend.db as db_mod
    import backend.main as main_mod
    from fastapi.testclient import TestClient

    monkeypatch.setattr(db_mod, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "spoolpilot_sens.db")

    with TestClient(main_mod.app) as client:
        r_ok = client.patch("/api/settings", json={"ai_guard_sensitivity": 65})
        assert r_ok.status_code == 200
        r_bad_str = client.patch("/api/settings", json={"ai_guard_sensitivity": "not-a-number"})
        assert r_bad_str.status_code == 422
        r_bad_hi = client.patch("/api/settings", json={"ai_guard_sensitivity": 250})
        assert r_bad_hi.status_code == 422


def test_android_native_and_webview_v8343_fixes():
    """Verify Android PrintProgressService workerGen/offline delivery, MainActivity lifecycle guards, and WebView fixes."""
    pps = (ROOT / "android/src/app/bambuspool/PrintProgressService.java").read_text(encoding="utf-8")
    assert "private volatile int workerGen = 0;" in pps
    assert "workerGen++;" in pps
    assert "markPrinterOfflineInternal(String modeLabel, boolean keepBroker, int expectedGen, boolean allowStopIfIdle)" in pps
    assert "markPrinterOfflineInternal(modeLabel, false, myGen, false);" in pps

    ma = (ROOT / "android/src/app/bambuspool/MainActivity.java").read_text(encoding="utf-8")
    assert "if (!launchingChildActivity)" in ma
    assert "onSaveInstanceState(Bundle outState)" in ma
    assert "pendingJsCalls" in ma
    assert "flushPendingJsCalls();" in ma
    assert 'MqttHelper.optStr(stJson, "pc_pair_token", "")' in ma

    aw = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert "Bridge.shareText(s.title, txt);" in aw
    assert 'live.connStatus !== "offline"' in aw
    assert '"gemini-3.5-flash-lite"' in aw
    assert '"gemini-2.5-flash"' not in aw


def test_pc_parse_catalog_material_line_and_frontend_guards():
    """Execute PC parseCatalogMaterialLine in Node across tricky multi-brand lines and check UI guards."""
    app_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    m = re.search(r"function parseCatalogMaterialLine\(matName\)\s*\{[\s\S]*?\n\}", app_js)
    assert m, "parseCatalogMaterialLine not found"
    script = (
        m.group(0)
        + """
        const cases = [
          ["PolyTerra PLA Matte", "PLA", "PolyTerra Matte"],
          ["ePLA-Matte", "PLA", "e Matte"],
          ["CR-Silk", "PLA", "CR-Silk"],
          ["FiberSilk", "PLA", "FiberSilk"],
          ["TPU 95A HF", "TPU", "95A HF"],
          ["PLA-CF", "PLA-CF", ""],
          ["PETG HF", "PETG", "HF"],
        ];
        for (const [inp, expMat, expSub] of cases) {
          const got = parseCatalogMaterialLine(inp);
          if (got.material !== expMat || got.subtype !== expSub) {
            throw new Error(`Mismatch for ${inp}: got ${JSON.stringify(got)}, expected ${expMat}/${expSub}`);
          }
        }
        console.log("OK");
        """
    )
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert "OK" in proc.stdout

    # Check PC offline & lang-switch guards
    assert "if (!pr || !isPrinterOnline(pr))" in app_js
    assert 'const parsed = parseCatalogMaterialLine(m[2].trim());' in app_js
    assert 'setSpoolMaterialSafe(parsed.material, parsed.subtype);' in app_js
    assert '"#my-shopping-list-card",' not in app_js
