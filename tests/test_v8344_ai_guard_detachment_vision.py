"""Regression tests for v8.3.44: AI Guard Bed Detachment Detection, Shadow-Lift, 2-Frame Comparison & Local Log Timestamps."""

from __future__ import annotations

import asyncio
import io
import json
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parents[1]


def _make_jpeg(rgb: tuple[int, int, int], size: tuple[int, int] = (320, 180)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, rgb).save(buf, format="JPEG")
    return buf.getvalue()


def test_enhance_frame_for_vision_lifts_dark_bambu_camera_shadows():
    """Dark shadowed printer frames (like A1/A1 Mini PEI bed shadows) must be shadow-lifted into readable JPEGs."""
    from backend.ai_guard import _enhance_frame_for_vision

    dark = Image.new("RGB", (320, 180), (32, 34, 38))
    # Add a small bright LED reflection spot on the right edge like Bambu A1 Mini
    for x in range(280, 315):
        for y in range(20, 160):
            dark.putpixel((x, y), (220, 220, 210))
    buf = io.BytesIO()
    dark.save(buf, format="JPEG")
    raw_bytes = buf.getvalue()

    enh_bytes = _enhance_frame_for_vision(raw_bytes)
    img_raw = Image.open(io.BytesIO(raw_bytes)).convert("L")
    img_enh = Image.open(io.BytesIO(enh_bytes)).convert("L")
    mean_raw = ImageStat.Stat(img_raw).mean[0]
    mean_enh = ImageStat.Stat(img_enh).mean[0]
    assert mean_enh > mean_raw + 15.0, f"Expected dark frame lift, got raw={mean_raw:.1f} -> enh={mean_enh:.1f}"


def test_gemini_vision_sends_two_frames_and_promotes_detachment_score(monkeypatch):
    """Gemini Vision must send [prev_frame, cur_frame] when available and promote detachment_score into alert."""
    import backend.ai_guard as ag

    ag._LAST_WORKING_MODEL = None
    captured_payloads: list[dict] = []

    class _FakeResp:
        def __init__(self, code: int, payload: dict):
            self.status_code = code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    async def _fake_post(self, url, json=None, *args, **kwargs):
        captured_payloads.append({"url": str(url), "body": json})
        return _FakeResp(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"status":"alert","spaghetti_score":0,"blob_score":10,"detachment_score":94,"anomaly_score":40,"summary":"3DBenchy detached and tilted sideways against the toolhead."}'
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)

    guard = ag.AICameraGuard()
    res = asyncio.run(
        guard._analyze_gemini_vision(
            _make_jpeg((90, 95, 100)),
            api_key="AIzaTestDetachmentKey",
            layer_info="Printer status: RUNNING. Job: 3DBenchy. Progress: 45%, layer: 90/200.",
            lang="en",
            printer_label="Bambu A1 Mini",
            prev_jpeg_bytes=_make_jpeg((75, 80, 85)),
            prev_age_sec=35,
        )
    )
    assert res is not None
    assert "gemini-3.8-flash" in captured_payloads[0]["url"]
    parts = captured_payloads[0]["body"]["contents"][0]["parts"]
    inline_imgs = [p for p in parts if "inline_data" in p]
    assert len(inline_imgs) == 2, f"Expected 2 images (prev + current), got {len(inline_imgs)}"
    assert "detachment" in parts[0]["text"].lower()
    assert "tilted" in parts[0]["text"].lower()
    assert res["status"] == "alert"
    assert res["detachment_score"] == 94.0
    assert res["anomaly_score"] == 94.0
    assert res["confidence"] == 94.0
    ag._LAST_WORKING_MODEL = None


def test_manual_inspect_forces_fresh_frame_and_caches_prev_frame(tmp_path, monkeypatch):
    """Manual Inspect AI Frame must pass force_refresh=True and feed previous frame into subsequent checks."""
    import backend.ai_guard as ag
    import backend.db as db_mod

    monkeypatch.setattr(db_mod, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "spoolpilot_v8344.db")

    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, is_active) "
                "VALUES ('A1 Mini', '0309TEST0001', '192.168.1.50', '12345678', 'A1 Mini', 'Bambu Lab', 'bambu', 1)"
            )
            await db_mod.set_setting(conn, "gemini_api_key", "AIzaManualFreshKey")
            await conn.commit()
        finally:
            await conn.close()

        guard = ag.AICameraGuard()
        frames = [_make_jpeg((80, 90, 100)), _make_jpeg((110, 120, 130))]
        capture_calls: list[bool] = []
        gemini_prev_seen: list[bool] = []

        async def _fake_capture(_hub, _prow, force_refresh: bool = False):
            capture_calls.append(force_refresh)
            return frames[min(len(capture_calls) - 1, len(frames) - 1)]

        async def _fake_gemini(jpeg_bytes, api_key, layer_info="", lang="en", printer_label="", prev_jpeg_bytes=None, prev_age_sec=0):
            gemini_prev_seen.append(prev_jpeg_bytes is not None)
            return {
                "dark_frame": False,
                "status": "ok",
                "engine": "gemini_vision (gemini-3.8-flash)",
                "spaghetti_score": 0.0,
                "blob_score": 0.0,
                "detachment_score": 0.0,
                "diagonal_chaos_pct": 0.0,
                "anomaly_score": 4.0,
                "confidence": 4.0,
                "summary": "Clean upright print.",
                "summary_pl": "Clean upright print.",
            }

        monkeypatch.setattr(guard, "_capture_frame", _fake_capture)
        monkeypatch.setattr(guard, "_analyze_gemini_vision", _fake_gemini)

        async def _noop(*_a, **_kw):
            return None

        hub = SimpleNamespace(
            state={"printer_id": 1, "gcode_state": "RUNNING", "current_layer": 40, "total_layers": 120, "progress_pct": 33, "subtask_name": "3DBenchy.3mf"},
            supports_chamber_light=lambda: True,
            broadcast_raw=_noop,
        )

        # 1st manual trigger: force_refresh=True, no prev frame yet
        await guard.inspect_now(hub, manual_trigger=True)
        assert capture_calls == [True]
        assert gemini_prev_seen == [False]

        # Advance cached prev timestamp slightly so >= 1s elapsed and run 2nd check
        guard._prev_frame_mono = time.monotonic() - 12.0
        await guard.inspect_now(hub, manual_trigger=True)
        assert capture_calls == [True, True]
        assert gemini_prev_seen == [False, True]

    asyncio.run(_run())


def test_android_ai_logs_local_timezone_and_nowrap_badge():
    """Android AI Guard logs must convert SQLite UTC timestamps to local time, show model tag, and keep pill nowrap."""
    aw = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert "const fmtMobUtcShort = (iso) =>" in aw
    assert 'id="mob-ai-pill" style="white-space:nowrap;flex-shrink:0"' in aw
    assert "engLbl ? escM(engLbl)" in aw
