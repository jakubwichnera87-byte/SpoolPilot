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
