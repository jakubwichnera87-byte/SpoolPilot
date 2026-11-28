"""AI Camera Guard v2.0 ("Spaghetti", "Blob of Death" & Bed Detachment Detector) for Bambu Lab A1 Mini.

5-Signal Hybrid Vision Architecture:
1. Directional Sobel Orientation Chaos (`diagonal_ratio`):
   Distinguishes structured horizontal 3D-printed layers (`Gy`) & vertical walls (`Gx`) from chaotic,
   curling mid-air spaghetti loops (`G45` / `G135` diagonal strand energy)! Cuts false alarms on tall ribbed parts.
2. High-Frequency Laplacian Thin-Strand Energy (`hf_ratio`):
   Detects suspended ~0.4 mm filament threads against the A1 Mini background.
3. Toolhead / Nozzle "Blob of Death" Mass & Specular Shift (`blob_score`):
   Monitors frame-to-frame delta and high-contrast plastic accumulation in the hotend zone.
4. 2-Frame Temporal Persistence Confirmation (`_consecutive_elevated`):
   Prevents motion-blur false positives while the A1 Mini Y-bed or X-toolhead moves rapidly across a single frame.
5. Optional Multimodal Google Gemini Vision (`gemini-3-flash-preview` + fallback `gemini-3.1-flash-lite`):
   When `gemini_api_key` is configured, performs semantic 3D-printer vision inspection (spaghetti, blob, warping, layer shift).
+ Auto-LED Night Illumination: briefly turns LED on for 2.2s in dark rooms, captures a clear frame, and restores LED!
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from PIL import Image, ImageChops, ImageFilter, ImageStat

from .camera_stream import camera_broadcaster
from .db import PHOTOS_DIR, ensure_dirs, get_all_settings, get_db
from .notifier import emit_notification

logger = logging.getLogger(__name__)


GEMINI_VISION_MODELS = (
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
)


class AICameraGuard:
    def __init__(self) -> None:
        self._baseline_gray: Image.Image | None = None
        self._prev_gray: Image.Image | None = None
        self._consecutive_elevated: int = 0
        self._last_gemini_error: str | None = None
        self.last_result: dict[str, Any] = {
            "checked_at": None,
            "status": "idle",
            "engine": "cv_v2",
            "spaghetti_score": 0.0,
            "blob_score": 0.0,
            "diagonal_chaos_pct": 0.0,
            "confidence": 0.0,
            "summary_pl": "Strażnik AI v2.0 (5-sygnałowy Sobel + CV + Gemini) gotowy do pracy.",
            "photo_url": None,
            "gemini_error": None,
        }

    def reset_session(self) -> None:
        self._baseline_gray = None
        self._prev_gray = None
        self._consecutive_elevated = 0

    def _analyze_cv_sync(self, jpeg_bytes: bytes, is_printing: bool) -> dict[str, Any]:
        img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
        gray = img.resize((320, 180), Image.Resampling.BILINEAR).convert("L")

        mean_luma = ImageStat.Stat(gray).mean[0]
        if mean_luma < 16.0:
            return {
                "dark_frame": True,
                "status": "ok",
                "engine": "cv_v2",
                "spaghetti_score": 0.0,
                "blob_score": 0.0,
                "diagonal_chaos_pct": 0.0,
                "confidence": 0.0,
                "summary_pl": "Zbyt ciemny obraz w komorze (włącz LED lub auto-doświetlanie).",
            }

        # Central build plate & nozzle ROI (excludes outer room background)
        roi = gray.crop((48, 22, 272, 162))

        # Signal 1: Directional Sobel Kernels — Horizontal layers (Gy) & Vertical walls (Gx) vs Diagonal Curls (G45/G135)
        gx = roi.filter(ImageFilter.Kernel((3, 3), [-1, 0, 1, -2, 0, 2, -1, 0, 1], scale=1, offset=128))
        gy = roi.filter(ImageFilter.Kernel((3, 3), [-1, -2, -1, 0, 0, 0, 1, 2, 1], scale=1, offset=128))
        g45 = roi.filter(ImageFilter.Kernel((3, 3), [0, 1, 2, -1, 0, 1, -2, -1, 0], scale=1, offset=128))
        g135 = roi.filter(ImageFilter.Kernel((3, 3), [-2, -1, 0, -1, 0, 1, 0, 1, 2], scale=1, offset=128))

        mid = Image.new("L", roi.size, 128)
        ortho_max = ImageChops.lighter(ImageChops.difference(gx, mid), ImageChops.difference(gy, mid))
        diag_max = ImageChops.lighter(ImageChops.difference(g45, mid), ImageChops.difference(g135, mid))
        # Normal FDM horizontal layers (0°) & vertical walls (90°) yield diag_max/ortho_max <= 0.75 (0% chaos);
        # curled mid-air 45°/135° spaghetti loops yield diag_max/ortho_max > 1.0 (up to 100% chaos)!
        diag_ratio = ImageStat.Stat(diag_max).mean[0] / max(ImageStat.Stat(ortho_max).mean[0], 1.0)
        diagonal_chaos_pct = round(min(100.0, max(0.0, (diag_ratio - 0.78) * 220.0)), 1)

        # Signal 2: High-Frequency Laplacian Thin-Strand Energy
        edges = roi.filter(ImageFilter.FIND_EDGES)
        lap = roi.filter(ImageFilter.Kernel((3, 3), [-1, -1, -1, -1, 8, -1, -1, -1, -1], scale=1, offset=0))
        edge_mean = ImageStat.Stat(edges).mean[0]
        lap_mean = ImageStat.Stat(lap).mean[0]
        hf_ratio = lap_mean / max(edge_mean, 1.0)

        raw_spag = max(
            0.0,
            (edge_mean - 27.0) * 1.15
            + max(0.0, hf_ratio - 0.84) * 28.0
            + (diagonal_chaos_pct * 0.34 if edge_mean > 22.0 else 0.0),
        )
        spaghetti_score = round(min(99.0, raw_spag), 1)

        # Signal 3: Toolhead / Nozzle "Blob of Death" Mass & Contrast Anomaly
        # (High thresholds avoid false positives from normal A1 Mini X-toolhead travel between 150s snapshots)
        blob_score = 0.0
        if self._baseline_gray is None and is_printing:
            self._baseline_gray = gray.copy()
        elif self._prev_gray is not None and is_printing:
            diff = ImageChops.difference(gray, self._prev_gray)
            nozzle_zone = diff.crop((80, 18, 240, 120))
            nz_stat = ImageStat.Stat(nozzle_zone)
            if nz_stat.stddev[0] > 62.0 and nz_stat.mean[0] > 52.0:
                blob_score = round(min(95.0, (nz_stat.stddev[0] - 48.0) * 1.35), 1)

        self._prev_gray = gray.copy()

        # Signal 4: 2-Frame Temporal Persistence Filter (suppresses single-frame bedslinger motion blur!)
        instant_conf = max(spaghetti_score, blob_score)
        if instant_conf >= 55.0 and is_printing:
            self._consecutive_elevated += 1
        elif is_printing:
            self._consecutive_elevated = max(0, self._consecutive_elevated - 1)

        # Require 2 consecutive elevated frames for medium anomalies (55-86%), immediate alert only for extreme >= 87%
        confidence = instant_conf
        if is_printing and 55.0 <= instant_conf < 87.0 and self._consecutive_elevated < 2:
            status = "warning"
            summary = f"Wykryto chwilowe zawirowanie w kadrze ({instant_conf:.0f}%) — weryfikuję kolejną klatkę (filtr ruchu osi)."
        elif confidence >= 75.0:
            kind = "pajączka (Spaghetti)" if spaghetti_score >= blob_score else "oblepienia głowicy (Blob)"
            summary = f"⚠️ Potwierdzono podejrzenie {kind} (pewność {confidence:.0f}%)! Sprawdź podgląd kamery."
            status = "alert"
        elif confidence >= 52.0:
            summary = f"Podwyższona ilość detali/nitek ({confidence:.0f}%) — monitoruję kolejne klatki."
            status = "warning"
        else:
            summary = f"Obraz czysty — brak oznak odklejenia lub spaghetti (indeks {confidence:.0f}%)."
            status = "ok"

        return {
            "dark_frame": False,
            "status": status,
            "engine": "cv_v2",
            "spaghetti_score": spaghetti_score,
            "blob_score": blob_score,
            "diagonal_chaos_pct": diagonal_chaos_pct,
            "confidence": confidence,
            "summary_pl": summary,
        }

    async def _analyze_gemini_vision(self, jpeg_bytes: bytes, api_key: str, layer_info: str = "") -> dict[str, Any] | None:
        self._last_gemini_error = None
        prompt = (
            "Jesteś ekspertem kontroli jakości druku 3D na drukarce Bambu Lab A1 Mini. "
            f"{layer_info} "
            "Przeanalizuj zdjęcie z kamery i wykryj ewentualną awarię: "
            "1) 'spaghetti' (splątane cienkie nitki filamentu w powietrzu), "
            "2) 'blob' (oblepiona gorąca głowica / dysza kulą stopionego plastiku), "
            "3) 'warping' (odklejenie rogów lub przewrócenie wydruku na stole PEI). "
            "Jeśli wydruk wygląda normalnie albo drukarka nie drukuje, zwróć status 'ok' i niskie wyniki (0-15). "
            "Odpowiedz WYŁĄCZNIE czystym JSON-em bez markdownu: "
            '{"status": "ok"|"warning"|"alert", "spaghetti_score": 0-100, "blob_score": 0-100, '
            '"anomaly_score": 0-100, "summary_pl": "krótki opis po polsku (1 zdanie)"} '
            "(gdzie anomaly_score to prawdopodobieństwo AWARII 0-100; przy normalnym wydruku anomaly_score <= 15)."
        )
        b64 = base64.b64encode(jpeg_bytes).decode("ascii")
        payload = {
            "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": b64}}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        last_err = None
        clean_key = api_key.strip()
        async with httpx.AsyncClient(timeout=20.0) as client:
            for model_name in GEMINI_VISION_MODELS:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={clean_key}"
                try:
                    resp = await client.post(url, json=payload)
                    if resp.status_code != 200:
                        msg = ""
                        try:
                            msg = resp.json().get("error", {}).get("message", "")[:140]
                        except Exception:
                            msg = resp.text[:140]
                        last_err = f"HTTP {resp.status_code} ({model_name}): {msg}"
                        logger.warning("Gemini Vision %s failed: %s", model_name, last_err)
                        # Stop retrying other models if key itself is invalid/unauthorized
                        if resp.status_code in (401, 403):
                            break
                        continue
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    if text.startswith("```"):
                        text = text.strip("`").lstrip("json").strip()
                    parsed = json.loads(text)
                    self._last_gemini_error = None
                    spag = float(parsed.get("spaghetti_score") or 0.0)
                    blob = float(parsed.get("blob_score") or 0.0)
                    raw_status = str(parsed.get("status") or "ok").lower()
                    raw_anom = parsed.get("anomaly_score")
                    # Always store FAILURE/ANOMALY score (0-100) in confidence, never "98% confident it's OK"!
                    if raw_anom is not None:
                        anom_score = float(raw_anom)
                    elif raw_status == "ok":
                        anom_score = max(spag, blob)
                    else:
                        anom_score = max(spag, blob, float(parsed.get("confidence") or 0.0))
                    return {
                        "dark_frame": False,
                        "status": raw_status if raw_status in ("ok", "warning", "alert") else "ok",
                        "engine": f"gemini_vision ({model_name})",
                        "spaghetti_score": spag,
                        "blob_score": blob,
                        "diagonal_chaos_pct": 0.0,
                        "confidence": round(min(100.0, max(0.0, anom_score)), 1),
                        "summary_pl": str(parsed.get("summary_pl") or "Analiza Gemini Vision zakończona."),
                    }
                except Exception as exc:
                    last_err = f"{model_name}: {exc}"
                    logger.warning("Gemini Vision %s error: %s", model_name, exc)
                    continue
        self._last_gemini_error = last_err or "Gemini Vision unavailable"
        return None

    async def inspect_now(self, hub: Any, manual_trigger: bool = False) -> dict[str, Any]:
        conn = await get_db()
        try:
            settings = await get_all_settings(conn)
            cur_p = await conn.execute("SELECT ip_address, access_code FROM printers WHERE is_active = 1 LIMIT 1")
            prow = await cur_p.fetchone()
        finally:
            await conn.close()

        if not prow or not prow["ip_address"] or not prow["access_code"]:
            return {"ok": False, "error": "Brak skonfigurowanej drukarki"}

        ip, code = prow["ip_address"], prow["access_code"]
        is_printing = hub.state.get("gcode_state") == "RUNNING"
        auto_light = (settings.get("ai_guard_auto_light") or "true").lower() == "true"
        was_light_on = bool(hub.state.get("chamber_light"))
        turned_light_on_temp = False

        frame = await camera_broadcaster.get_snapshot(ip, code, timeout=10.0)
        if not frame:
            return {"ok": False, "error": "Kamera A1 Mini nie odpowiedziała"}

        loop = asyncio.get_running_loop()
        cv_res = await loop.run_in_executor(None, self._analyze_cv_sync, frame, is_printing)

        if cv_res.get("dark_frame") and auto_light and not was_light_on:
            try:
                turned_light_on_temp = await hub.set_chamber_light(True)
                if turned_light_on_temp:
                    await asyncio.sleep(2.2)
                    lit_frame = await camera_broadcaster.get_snapshot(ip, code, timeout=10.0)
                    if lit_frame:
                        frame = lit_frame
                        cv_res = await loop.run_in_executor(None, self._analyze_cv_sync, frame, is_printing)
            finally:
                if turned_light_on_temp:
                    await hub.set_chamber_light(False)

        result = cv_res
        layer_num = int(hub.state.get("current_layer") or 0)
        tot_layers = int(hub.state.get("total_layers") or 0)
        gemini_key = (settings.get("gemini_api_key") or "").strip()
        if gemini_key:
            gem_res = await self._analyze_gemini_vision(
                frame, gemini_key, layer_info=f"Aktualna warstwa: {layer_num}/{tot_layers}."
            )
            if gem_res is not None:
                result = gem_res
            elif self._last_gemini_error:
                result["summary_pl"] = f"{result['summary_pl']} [Gemini API błąd — fallback CV v2: {self._last_gemini_error[:90]}]"
        else:
            self._last_gemini_error = None

        threshold = float(settings.get("ai_guard_sensitivity") or 72.0)
        conf = float(result["confidence"])
        if conf >= threshold and (not is_printing or self._consecutive_elevated >= 2 or str(result["engine"]).startswith("gemini_vision") or conf >= 87.0):
            result["status"] = "alert"

        ensure_dirs()
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        photo_filename = None

        if manual_trigger or result["status"] in ("warning", "alert"):
            photo_filename = f"aiguard_{now_dt.strftime('%Y%m%d_%H%M%S')}.jpg"
            (PHOTOS_DIR / photo_filename).write_bytes(frame)

        conn2 = await get_db()
        try:
            await conn2.execute(
                """
                INSERT INTO ai_guard_logs (status, engine, spaghetti_score, blob_score, confidence, summary_pl, photo_file, layer_num, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result["status"],
                    result["engine"],
                    result["spaghetti_score"],
                    result["blob_score"],
                    conf,
                    result["summary_pl"],
                    photo_filename,
                    layer_num,
                    now_iso,
                ),
            )
            await conn2.execute("DELETE FROM ai_guard_logs WHERE id NOT IN (SELECT id FROM ai_guard_logs ORDER BY id DESC LIMIT 80)")
            await conn2.commit()
        finally:
            await conn2.close()

        photo_url = f"/photos/{photo_filename}" if photo_filename else None
        self.last_result = {
            "ok": True,
            "checked_at": now_iso,
            "status": result["status"],
            "engine": result["engine"],
            "spaghetti_score": result["spaghetti_score"],
            "blob_score": result["blob_score"],
            "diagonal_chaos_pct": result.get("diagonal_chaos_pct", 0.0),
            "confidence": conf,
            "summary_pl": result["summary_pl"],
            "photo_url": photo_url,
            "gemini_error": self._last_gemini_error,
        }

        if result["status"] == "alert" and is_printing:
            auto_pause = (settings.get("ai_guard_auto_pause") or "false").lower() == "true"
            paused_now = False
            if auto_pause and conf >= max(threshold, 82.0):
                paused_now = await hub.send_print_action("pause")
            pause_note = " Drukarka została AUTOMATYCZNIE WSTRZYMANA!" if paused_now else " Kliknij pilnie Wstrzymaj w aplikacji!"
            await emit_notification(
                category="ai_guard_alert",
                severity="error",
                title="🚨 ALARM KAMERY AI: Wykryto Spaghetti / Blob!",
                body=f"{result['summary_pl']}{pause_note}",
                meta={"photo_url": photo_url, "confidence": conf},
                broadcast_ws_cb=hub.broadcast_raw,
            )
            await hub.broadcast_raw({"type": "ai_guard_alert", "alert": self.last_result})

        return self.last_result


ai_camera_guard = AICameraGuard()
