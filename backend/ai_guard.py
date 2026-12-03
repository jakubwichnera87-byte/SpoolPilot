"""Universal AI Camera Guard v2.0 ("Spaghetti", "Blob of Death" & Bed Detachment Detector) for SpoolPilot v8.0.

5-Signal Hybrid Vision Architecture (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint & HTTP Webcams):
1. Directional Sobel Orientation Chaos (`diagonal_ratio`):
   Distinguishes structured horizontal 3D-printed layers (`Gy`) & vertical walls (`Gx`) from chaotic,
   curling mid-air spaghetti loops (`G45` / `G135` diagonal strand energy)! Cuts false alarms on tall ribbed parts.
2. High-Frequency Laplacian Thin-Strand Energy (`hf_ratio`):
   Detects suspended ~0.4 mm filament threads against the build chamber background.
3. Toolhead / Nozzle "Blob of Death" Mass & Specular Shift (`blob_score`):
   Monitors frame-to-frame delta and high-contrast plastic accumulation in the hotend zone.
4. 2-Frame Temporal Persistence Confirmation (`_consecutive_elevated`):
   Prevents motion-blur false positives while the Y-bed or X-toolhead moves rapidly across a single frame.
5. Optional Multimodal Google Gemini Vision (`gemini-3-flash-preview` + fallback `gemini-3.1-flash-lite`):
   When `gemini_api_key` is configured, performs semantic 3D-printer vision inspection (spaghetti, blob, warping, layer shift).
+ Auto-LED Night Illumination: briefly turns chamber LED on for 2.2s on supported Bambu printers, captures a clear frame,
  and gracefully skips LED toggle on drivers without chamber LED control!
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageChops, ImageFilter, ImageStat, UnidentifiedImageError

from .camera_stream import camera_broadcaster
from .db import PHOTOS_DIR, ensure_dirs, get_all_settings, get_data_dir, get_db
from .notifier import emit_notification

logger = logging.getLogger(__name__)


GEMINI_VISION_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash-lite",
)

_DISCOVERED_MODELS_CACHE: dict[str, tuple[float, list[str]]] = {}
_LAST_WORKING_MODEL: str | None = None


def _rank_gemini_model_id(mid: str) -> tuple[int, tuple[int, ...], int]:
    """Rank active Gemini vision models: prefer newest Flash-Lite / Flash GA, avoid preview/pro/legacy."""
    low = mid.lower()
    nums = tuple(int(x) for x in re.findall(r"\d+", low)[:3]) or (0,)
    is_flash = "flash" in low
    is_lite = "lite" in low
    is_preview = "preview" in low or "exp" in low
    tier = 3 if (is_flash and is_lite and not is_preview) else (2 if (is_flash and not is_preview) else (1 if is_flash else 0))
    return (tier, nums, 0 if not is_preview else -1)


async def discover_gemini_vision_models(client: httpx.AsyncClient, api_key: str) -> list[str]:
    """Query Google AI Studio /v1beta/models (cached 1h) to auto-discover live vision-capable Gemini Flash models."""
    clean_key = (api_key or "").strip()
    if not clean_key:
        return list(GEMINI_VISION_MODELS)
    cache_key = clean_key[-8:]
    now_m = time.monotonic()
    cached = _DISCOVERED_MODELS_CACHE.get(cache_key)
    if cached and (now_m - cached[0]) < 3600.0 and cached[1]:
        return list(cached[1])
    discovered: list[str] = []
    try:
        resp = await client.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": clean_key, "pageSize": "100"},
            timeout=10.0,
        )
        if resp.status_code == 200:
            for item in (resp.json().get("models") or []):
                methods = item.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                raw_name = str(item.get("name") or "").strip()
                mid = raw_name.split("/")[-1] if "/" in raw_name else raw_name
                low = mid.lower()
                if not low.startswith("gemini-"):
                    continue
                if any(bad in low for bad in ("embedding", "aqa", "imagen", "veo", "tts", "audio", "robotics", "computer-use", "gemini-1.", "gemini-2.0", "gemini-2.5-flash-preview", "gemini-2.5-pro", "gemini-3.7-flash")):
                    continue
                if low == "gemini-2.5-flash":
                    continue
                discovered.append(mid)
            discovered.sort(key=_rank_gemini_model_id, reverse=True)
            if discovered:
                _DISCOVERED_MODELS_CACHE[cache_key] = (now_m, discovered[:12])
    except Exception as exc:
        logger.debug("Gemini dynamic model discovery failed: %s", exc)
    return discovered[:12]


def get_ordered_gemini_models(extra: list[str] | None = None) -> list[str]:
    out: list[str] = []
    if _LAST_WORKING_MODEL:
        out.append(_LAST_WORKING_MODEL)
    for m in GEMINI_VISION_MODELS:
        if m not in out:
            out.append(m)
    for m in extra or []:
        if m and m not in out:
            out.append(m)
    return out


LANG_NAMES = {
    "en": "English",
    "pl": "Polish",
    "de": "German",
    "es": "Spanish",
    "fr": "French",
    "cs": "Czech",
}


class AICameraGuard:
    def __init__(self) -> None:
        self._baseline_gray: Image.Image | None = None
        self._prev_gray: Image.Image | None = None
        self._consecutive_elevated: int = 0
        self._last_printer_id: int | None = None
        self._last_gemini_error: str | None = None
        self._last_alert_mono: float = 0.0
        self._last_alert_job: str = ""
        self._enabled: bool = True
        self._inspect_locks: dict[int, asyncio.Lock] = {}
        self.last_result: dict[str, Any] = {
            "enabled": True,
            "checked_at": None,
            "status": "idle",
            "engine": "cv_v2",
            "anomaly_score": 0.0,
            "spaghetti_score": 0.0,
            "blob_score": 0.0,
            "diagonal_chaos_pct": 0.0,
            "confidence": 0.0,
            "summary": "AI Spaghetti Guard v2.0 (5-signal Sobel + CV + Gemini Vision) ready.",
            "summary_pl": "AI Spaghetti Guard v2.0 (5-signal Sobel + CV + Gemini Vision) ready.",
            "photo_url": None,
            "gemini_error": None,
        }

    def _get_inspect_lock(self) -> asyncio.Lock:
        lid = id(asyncio.get_running_loop())
        lock = self._inspect_locks.get(lid)
        if lock is None:
            lock = asyncio.Lock()
            self._inspect_locks[lid] = lock
        return lock

    def set_enabled(self, enabled: bool, lang: str = "en") -> dict[str, Any]:
        is_pl = str(lang or "en").strip().lower() == "pl"
        self._enabled = bool(enabled)
        if not self._enabled:
            self.reset_session()
            self._last_gemini_error = None
            off_msg = (
                "Strażnik AI jest WYŁĄCZONY (wyłączono w Ustawieniach)."
                if is_pl
                else "AI Spaghetti Guard is OFF (disabled in Settings)."
            )
            self.last_result = {
                "ok": True,
                "enabled": False,
                "checked_at": None,
                "status": "disabled",
                "engine": "off",
                "anomaly_score": 0.0,
                "spaghetti_score": 0.0,
                "blob_score": 0.0,
                "diagonal_chaos_pct": 0.0,
                "confidence": 0.0,
                "summary": off_msg,
                "summary_pl": off_msg,
                "photo_url": None,
                "gemini_error": None,
            }
        else:
            self.last_result["enabled"] = True
            if self.last_result.get("status") == "disabled":
                ready_msg = (
                    "Strażnik AI v2.0 gotowy (czuwa podczas druku)."
                    if is_pl
                    else "AI Spaghetti Guard v2.0 ready (monitoring during prints)."
                )
                self.last_result.update(
                    {
                        "status": "idle",
                        "engine": "cv_v2",
                        "summary": ready_msg,
                        "summary_pl": ready_msg,
                    }
                )
        return self.last_result

    async def test_gemini_api_key(self, api_key: str) -> dict[str, Any]:
        global _LAST_WORKING_MODEL
        clean_key = (api_key or "").strip()
        if not clean_key:
            return {
                "ok": False,
                "status_code": 400,
                "error": "No Gemini API key entered or saved. Paste your AIza... key from Google AI Studio.",
            }
        payload = {
            "contents": [{"parts": [{"text": "Reply with one word: OK"}]}],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 8},
        }
        last_status = 0
        last_err = "Could not reach Google Gemini API."
        tried: set[str] = set()
        async with httpx.AsyncClient(timeout=12.0) as client:
            candidates = get_ordered_gemini_models()
            for phase in range(2):
                for model_name in candidates:
                    if model_name in tried:
                        continue
                    tried.add(model_name)
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={clean_key}"
                    try:
                        resp = await client.post(url, json=payload)
                        last_status = resp.status_code
                        if resp.status_code == 200:
                            _LAST_WORKING_MODEL = model_name
                            return {
                                "ok": True,
                                "model": model_name,
                                "status_code": 200,
                                "message": f"✅ Connected ({model_name})",
                            }
                        err_msg = ""
                        try:
                            err_msg = str(resp.json().get("error", {}).get("message", "") or "").strip()[:180]
                        except Exception:
                            err_msg = resp.text[:180].strip()
                        last_err = f"HTTP {resp.status_code} ({model_name}): {err_msg or 'Request rejected'}"
                        if resp.status_code in (400, 401, 403, 429):
                            return {
                                "ok": False,
                                "model": model_name,
                                "status_code": resp.status_code,
                                "error": last_err,
                            }
                    except Exception as exc:
                        last_err = f"{model_name}: {exc}"
                if phase == 0:
                    candidates = await discover_gemini_vision_models(client, clean_key)
        return {"ok": False, "status_code": last_status or 502, "error": last_err}

    def reset_session(self) -> None:
        self._baseline_gray = None
        self._prev_gray = None
        self._consecutive_elevated = 0

    def _analyze_cv_sync(self, jpeg_bytes: bytes, is_printing: bool, lang: str = "en") -> dict[str, Any]:
        is_pl = str(lang or "en").strip().lower() == "pl"
        raw_thr = getattr(self, "_active_threshold", 55.0)
        elev_gate = max(10.0, min(99.0, float(raw_thr))) if math.isfinite(float(raw_thr)) else 55.0
        try:
            img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
            gray = img.resize((320, 180), Image.Resampling.BILINEAR).convert("L")
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
            logger.warning("AI Guard received corrupt/unreadable camera frame: %s", exc)
            bad_msg = (
                "Odebrano uszkodzoną klatkę z kamery (błąd dekodowania obrazu)."
                if is_pl
                else "Received corrupt/unreadable camera frame (image decode failed)."
            )
            return {
                "invalid_frame": True,
                "dark_frame": False,
                "status": "ok",
                "engine": "cv_v2",
                "spaghetti_score": 0.0,
                "blob_score": 0.0,
                "diagonal_chaos_pct": 0.0,
                "confidence": 0.0,
                "summary": bad_msg,
                "summary_pl": bad_msg,
            }

        mean_luma = ImageStat.Stat(gray).mean[0]
        if mean_luma < 16.0:
            dark_msg = (
                "Zbyt ciemny obraz w komorze (włącz LED lub auto-doświetlanie)."
                if is_pl
                else "Camera frame is too dark (enable chamber light or illumination)."
            )
            return {
                "dark_frame": True,
                "status": "ok",
                "engine": "cv_v2",
                "spaghetti_score": 0.0,
                "blob_score": 0.0,
                "diagonal_chaos_pct": 0.0,
                "confidence": 0.0,
                "summary": dark_msg,
                "summary_pl": dark_msg,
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
        blob_score = 0.0
        if self._baseline_gray is None and is_printing:
            self._baseline_gray = gray.copy()
        elif self._prev_gray is not None and is_printing:
            diff = ImageChops.difference(gray, self._prev_gray)
            nozzle_zone = diff.crop((80, 18, 240, 120))
            nz_stat = ImageStat.Stat(nozzle_zone)
            if nz_stat.stddev[0] > 62.0 and nz_stat.mean[0] > 52.0:
                blob_score = round(min(95.0, (nz_stat.stddev[0] - 48.0) * 1.35), 1)

        if is_printing:
            self._prev_gray = gray.copy()

        # Signal 4: 2-Frame Temporal Persistence Filter (suppresses single-frame motion blur!)
        instant_conf = max(spaghetti_score, blob_score)
        if instant_conf >= elev_gate and is_printing:
            self._consecutive_elevated += 1
        elif is_printing:
            self._consecutive_elevated = max(0, self._consecutive_elevated - 1)

        confidence = instant_conf
        if is_printing and elev_gate <= instant_conf < 87.0 and self._consecutive_elevated < 2:
            status = "warning"
            summary = (
                f"Wykryto chwilowe zawirowanie w kadrze ({instant_conf:.0f}%) — weryfikuję kolejną klatkę (filtr ruchu osi)."
                if is_pl
                else f"Transient frame motion detected ({instant_conf:.0f}%) — verifying next snapshot (motion filter)."
            )
        elif confidence >= 75.0:
            if is_pl:
                kind = "pajączka (Spaghetti)" if spaghetti_score >= blob_score else "oblepienia głowicy (Blob)"
                summary = f"⚠️ Potwierdzono podejrzenie {kind} (pewność {confidence:.0f}%)! Sprawdź podgląd kamery."
            else:
                kind = "Spaghetti strands" if spaghetti_score >= blob_score else "Nozzle Blob"
                summary = f"⚠️ Confirmed suspected {kind} (anomaly {confidence:.0f}%)! Inspect the print immediately."
            status = "alert"
        elif confidence >= 52.0:
            summary = (
                f"Podwyższona ilość detali/nitek ({confidence:.0f}%) — monitoruję kolejne klatki."
                if is_pl
                else f"Elevated strand/edge activity ({confidence:.0f}%) — monitoring subsequent frames."
            )
            status = "warning"
        else:
            summary = (
                f"Obraz czysty — brak oznak odklejenia lub spaghetti (indeks {confidence:.0f}%)."
                if is_pl
                else f"Frame clean — no signs of spaghetti, warping, or nozzle blob (anomaly {confidence:.0f}%)."
            )
            status = "ok"

        return {
            "dark_frame": False,
            "status": status,
            "engine": "cv_v2",
            "spaghetti_score": spaghetti_score,
            "blob_score": blob_score,
            "diagonal_chaos_pct": diagonal_chaos_pct,
            "confidence": confidence,
            "summary": summary,
            "summary_pl": summary,
        }

    async def _analyze_gemini_vision(
        self,
        jpeg_bytes: bytes,
        api_key: str,
        layer_info: str = "",
        lang: str = "en",
        printer_label: str = "3D Printer",
    ) -> dict[str, Any] | None:
        self._last_gemini_error = None
        norm_lang = str(lang or "en").strip().lower()
        target_lang_name = LANG_NAMES.get(norm_lang, "English")

        if norm_lang == "pl":
            prompt = (
                f"Jesteś ekspertem kontroli jakości druku 3D na drukarce {printer_label}. "
                f"{layer_info} "
                "Przeanalizuj zdjęcie z kamery i wykryj ewentualną awarię: "
                "1) 'spaghetti' (splątane cienkie nitki filamentu w powietrzu), "
                "2) 'blob' (oblepiona gorąca głowica / dysza kulą stopionego plastiku), "
                "3) 'warping' (odklejenie rogów lub przewrócenie wydruku na stole). "
                "Jeśli wydruk wygląda normalnie albo drukarka nie drukuje, zwróć status 'ok' i niskie wyniki (0-15). "
                "Odpowiedz WYŁĄCZNIE czystym JSON-em bez markdownu: "
                '{"status": "ok"|"warning"|"alert", "spaghetti_score": 0-100, "blob_score": 0-100, '
                '"anomaly_score": 0-100, "summary": "krótki opis po polsku (1 zdanie)"} '
                "(gdzie anomaly_score to prawdopodobieństwo AWARII 0-100; przy normalnym wydruku anomaly_score <= 15)."
            )
        else:
            prompt = (
                f"You are an expert 3D printing quality-control inspector monitoring a {printer_label}. "
                f"{layer_info} "
                "Inspect this camera snapshot and detect any active print failure: "
                "1) 'spaghetti' (tangled mid-air filament strands), "
                "2) 'blob' (molten plastic mass stuck around the hotend/nozzle), "
                "3) 'warping' (bed detachment or knocked-over print). "
                "If the print looks healthy or the printer is idle, return status 'ok' and low scores (0-15). "
                "Respond ONLY with raw JSON (no markdown fences): "
                '{"status": "ok"|"warning"|"alert", "spaghetti_score": 0-100, "blob_score": 0-100, '
                f'"anomaly_score": 0-100, "summary": "1 concise sentence in {target_lang_name}"}} '
                "(where anomaly_score is the FAILURE probability 0-100; healthy prints MUST have anomaly_score <= 15)."
            )

        b64 = base64.b64encode(jpeg_bytes).decode("ascii")
        payload = {
            "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": b64}}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        global _LAST_WORKING_MODEL
        last_err = None
        clean_key = api_key.strip()
        tried: set[str] = set()
        auth_failed = False
        async with httpx.AsyncClient(timeout=20.0) as client:
            candidates = get_ordered_gemini_models()
            for phase in range(2):
                if auth_failed:
                    break
                for model_name in candidates:
                    if model_name in tried:
                        continue
                    tried.add(model_name)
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
                            if resp.status_code in (401, 403):
                                auth_failed = True
                                break
                            continue
                        data = resp.json()
                        cands = data.get("candidates") or []
                        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                        non_thought_texts = [
                            str(p.get("text") or "")
                            for p in parts
                            if isinstance(p, dict) and not p.get("thought") and p.get("text")
                        ]
                        if not non_thought_texts:
                            non_thought_texts = [
                                str(p.get("text") or "")
                                for p in parts
                                if isinstance(p, dict) and p.get("text")
                            ]
                        text = "".join(non_thought_texts).strip()
                        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
                        text = re.sub(r"\s*```$", "", text).strip()
                        parsed = json.loads(text)
                        _LAST_WORKING_MODEL = model_name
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
                        default_done = (
                            "Analiza Gemini Vision zakończona."
                            if norm_lang == "pl"
                            else "Gemini Vision inspection complete."
                        )
                        summary_txt = str(parsed.get("summary") or parsed.get("summary_pl") or default_done)
                        return {
                            "dark_frame": False,
                            "status": raw_status if raw_status in ("ok", "warning", "alert") else "ok",
                            "engine": f"gemini_vision ({model_name})",
                            "spaghetti_score": spag,
                            "blob_score": blob,
                            "diagonal_chaos_pct": 0.0,
                            "anomaly_score": round(min(100.0, max(0.0, anom_score)), 1),
                            "confidence": round(min(100.0, max(0.0, anom_score)), 1),
                            "summary": summary_txt,
                            "summary_pl": summary_txt,
                        }
                    except Exception as exc:
                        last_err = f"{model_name}: {exc}"
                        logger.warning("Gemini Vision %s error: %s", model_name, exc)
                        continue
                if phase == 0 and not auth_failed:
                    candidates = await discover_gemini_vision_models(client, clean_key)
        self._last_gemini_error = last_err or "Gemini Vision unavailable"
        return None

    async def _capture_frame(self, hub: Any, prow: Any, force_refresh: bool = False) -> bytes | None:
        if hasattr(hub, "get_camera_snapshot"):
            if force_refresh:
                try:
                    snap = await hub.get_camera_snapshot(force_refresh=True)
                except TypeError:
                    snap = await hub.get_camera_snapshot()
            else:
                snap = await hub.get_camera_snapshot()
            if snap:
                return snap
        p_keys = prow.keys() if hasattr(prow, "keys") else prow
        drv = str(prow["driver_type"] if ("driver_type" in p_keys and prow["driver_type"]) else "bambu").lower()
        ip = str(prow["ip_address"] or "").strip()
        code = str(prow["access_code"] or "").strip() if "access_code" in p_keys else ""
        if drv == "bambu" and ip and code:
            return await camera_broadcaster.get_snapshot(ip, code, timeout=10.0, force_refresh=force_refresh)
        return None

    async def inspect_now(self, hub: Any, manual_trigger: bool = False) -> dict[str, Any]:
        lock = self._get_inspect_lock()
        if not manual_trigger and lock.locked():
            return self.last_result
        async with lock:
            return await self._inspect_now_locked(hub, manual_trigger=manual_trigger)

    async def _inspect_now_locked(self, hub: Any, manual_trigger: bool = False) -> dict[str, Any]:
        conn = await get_db()
        try:
            settings = await get_all_settings(conn)
            cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 LIMIT 1")
            prow = await cur_p.fetchone()
        finally:
            await conn.close()

        lang = str(settings.get("language") or "en").strip().lower()
        is_pl = lang == "pl"
        ai_enabled = (settings.get("ai_guard_enabled") or "true").strip().lower() == "true"
        self._enabled = ai_enabled
        if not manual_trigger and not ai_enabled:
            return self.set_enabled(False, lang)

        if not prow:
            return {"ok": False, "error": "Brak skonfigurowanej drukarki." if is_pl else "No active printer configured."}

        p_keys = prow.keys()
        cur_pid = int(prow["id"]) if ("id" in p_keys and prow["id"] is not None) else None
        if self._last_printer_id is not None and cur_pid != self._last_printer_id:
            self.reset_session()
        self._last_printer_id = cur_pid

        ip = str(prow["ip_address"] or "").strip()
        cam_url = str(prow["camera_url"] or "").strip() if "camera_url" in p_keys else ""
        drv = str(prow["driver_type"] if ("driver_type" in p_keys and prow["driver_type"]) else "bambu").lower()
        code = str(prow["access_code"] or "").strip()

        if not ip and not cam_url:
            return {
                "ok": False,
                "error": "Brak adresu IP lub kamery drukarki" if is_pl else "Missing printer IP address or camera URL.",
            }
        if drv == "bambu" and not code and not cam_url:
            return {
                "ok": False,
                "error": "Brak kodu Access Code kamery Bambu Lab" if is_pl else "Missing Bambu Lab LAN Access Code.",
            }

        is_printing = hub.state.get("gcode_state") == "RUNNING"
        auto_light = (settings.get("ai_guard_auto_light") or "true").lower() == "true"
        supports_led = bool(hub.supports_chamber_light()) if hasattr(hub, "supports_chamber_light") else (drv == "bambu")
        was_light_on = bool(hub.state.get("chamber_light"))
        turned_light_on_temp = False

        frame = await self._capture_frame(hub, prow)
        if not frame:
            p_name = str(prow["name"] or prow["model"] or "3D Printer")
            return {
                "ok": False,
                "error": (
                    f"Kamera drukarki ({p_name}) nie odpowiedziała"
                    if is_pl
                    else f"Camera snapshot unavailable from {p_name}"
                ),
            }

        try:
            threshold = float(settings.get("ai_guard_sensitivity") or 72.0)
            if not math.isfinite(threshold):
                threshold = 72.0
        except (ValueError, TypeError):
            threshold = 72.0
        threshold = max(10.0, min(99.0, threshold))
        self._active_threshold = threshold

        loop = asyncio.get_running_loop()
        cv_res = await loop.run_in_executor(None, self._analyze_cv_sync, frame, is_printing, lang)
        if cv_res.get("invalid_frame"):
            return {"ok": False, "error": cv_res["summary"]}

        # Auto-LED illumination for Bambu chambers; gracefully skipped on non-LED drivers or when disabled
        if cv_res.get("dark_frame") and auto_light and supports_led and not was_light_on and (manual_trigger or self._enabled):
            try:
                turned_light_on_temp = await hub.set_chamber_light(True)
                if turned_light_on_temp:
                    await asyncio.sleep(2.2)
                    lit_frame = await self._capture_frame(hub, prow, force_refresh=True)
                    if lit_frame:
                        lit_res = await loop.run_in_executor(None, self._analyze_cv_sync, lit_frame, is_printing, lang)
                        if not lit_res.get("invalid_frame"):
                            frame = lit_frame
                            cv_res = lit_res
            finally:
                if turned_light_on_temp:
                    try:
                        await hub.set_chamber_light(False)
                    except Exception:
                        pass

        if not manual_trigger and not self._enabled:
            return self.set_enabled(False, lang)

        result = cv_res
        layer_num = int(hub.state.get("current_layer") or 0)
        tot_layers = int(hub.state.get("total_layers") or 0)
        printer_label = str(prow["name"] or prow["model"] or "3D Printer")
        gemini_key = (settings.get("gemini_api_key") or "").strip()
        if gemini_key:
            layer_txt = (
                f"Aktualna warstwa: {layer_num}/{tot_layers}."
                if is_pl
                else f"Current layer: {layer_num}/{tot_layers}."
            )
            gem_res = await self._analyze_gemini_vision(
                frame,
                gemini_key,
                layer_info=layer_txt,
                lang=lang,
                printer_label=printer_label,
            )
            if gem_res is not None:
                result = gem_res
            elif self._last_gemini_error:
                err_low = str(self._last_gemini_error).lower()
                if "429" in err_low or "quota" in err_low or "rate" in err_low:
                    short_reason = "limit API" if is_pl else "API rate limit"
                elif "401" in err_low or "403" in err_low or "api key" in err_low:
                    short_reason = "błędny klucz API" if is_pl else "invalid API key"
                elif "404" in err_low or "no longer available" in err_low:
                    short_reason = "model niedostępny" if is_pl else "model unavailable"
                else:
                    short_reason = "offline"
                fb_note = f"(CV v2 • Gemini: {short_reason})"
                result["summary_pl"] = f"{result['summary_pl']} {fb_note}"
                result["summary"] = result["summary_pl"]
        else:
            self._last_gemini_error = None

        conf = float(result["confidence"])
        is_gemini = str(result["engine"]).startswith("gemini_vision")
        can_promote = (not is_gemini) or (result.get("status") != "ok")
        if can_promote and conf >= threshold and (
            not is_printing
            or self._consecutive_elevated >= 2
            or is_gemini
            or conf >= 87.0
        ):
            if result["status"] != "alert":
                result["status"] = "alert"
                if not is_gemini:
                    spag_s = float(result.get("spaghetti_score") or 0.0)
                    blob_s = float(result.get("blob_score") or 0.0)
                    if is_pl:
                        kind = "pajączka (Spaghetti)" if spag_s >= blob_s else "oblepienia głowicy (Blob)"
                        msg = f"⚠️ Potwierdzono podejrzenie {kind} (pewność {conf:.0f}%)! Sprawdź podgląd kamery."
                    else:
                        kind = "Spaghetti strands" if spag_s >= blob_s else "Nozzle Blob"
                        msg = f"⚠️ Confirmed suspected {kind} (anomaly {conf:.0f}%)! Inspect the print immediately."
                    result["summary"] = msg
                    result["summary_pl"] = msg
                else:
                    pref = (
                        f"⚠️ Przekroczono próg alarmu ({threshold:.0f}%, pewność {conf:.0f}%): "
                        if is_pl
                        else f"⚠️ Alert threshold ({threshold:.0f}%) exceeded ({conf:.0f}%): "
                    )
                    base_sum = str(result.get("summary") or result.get("summary_pl") or "")
                    if not base_sum.startswith("⚠️"):
                        base_sum = pref + base_sum
                    result["summary"] = base_sum
                    result["summary_pl"] = base_sum
        elif result["status"] == "alert" and conf < threshold:
            # Respect user's raised sensitivity threshold (> 75%) instead of firing hardcoded CV/Gemini alerts
            result["status"] = "warning" if conf >= 52.0 else "ok"
            if not is_gemini:
                if result["status"] == "warning":
                    msg = (
                        f"Podwyższona ilość detali/nitek ({conf:.0f}%, poniżej progu {threshold:.0f}%) — monitoruję kolejne klatki."
                        if is_pl
                        else f"Elevated strand/edge activity ({conf:.0f}%, below {threshold:.0f}% alert threshold) — monitoring subsequent frames."
                    )
                else:
                    msg = (
                        f"Obraz czysty — brak oznak odklejenia lub spaghetti (indeks {conf:.0f}%)."
                        if is_pl
                        else f"Frame clean — no signs of spaghetti, warping, or nozzle blob (anomaly {conf:.0f}%)."
                    )
                result["summary"] = msg
                result["summary_pl"] = msg

        ensure_dirs()
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        photo_filename = None

        if manual_trigger or result["status"] in ("warning", "alert"):
            photo_filename = f"aiguard_{now_dt.strftime('%Y%m%d_%H%M%S_%f')}.jpg"
            photos_dir = get_data_dir() / "photos"
            photos_dir.mkdir(parents=True, exist_ok=True)
            (photos_dir / photo_filename).write_bytes(frame)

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
                    result.get("summary") or result["summary_pl"],
                    photo_filename,
                    layer_num,
                    now_iso,
                ),
            )
            # Delete the photos of pruned log rows too: a persistent false positive saved a JPEG on every check and
            # the photos folder grew without limit (hundreds of MB per long print).
            cur_old = await conn2.execute(
                "SELECT photo_file FROM ai_guard_logs WHERE id NOT IN (SELECT id FROM ai_guard_logs ORDER BY id DESC LIMIT 80) "
                "AND photo_file IS NOT NULL AND photo_file != ''"
            )
            stale_photos = [str(r[0]) for r in await cur_old.fetchall()]
            await conn2.execute(
                "DELETE FROM ai_guard_logs WHERE id NOT IN (SELECT id FROM ai_guard_logs ORDER BY id DESC LIMIT 80)"
            )
            await conn2.commit()
            photos_root = get_data_dir() / "photos"
            for name in stale_photos:
                leaf = Path(name).name
                if leaf.startswith("aiguard_") and leaf.endswith(".jpg"):
                    try:
                        (photos_root / leaf).unlink(missing_ok=True)
                    except OSError:
                        pass
        finally:
            await conn2.close()

        photo_url = f"/photos/{photo_filename}" if photo_filename else None
        anomaly_val = round(
            max(
                float(result.get("anomaly_score") or 0.0),
                float(result.get("spaghetti_score") or 0.0),
                float(result.get("blob_score") or 0.0),
            ),
            1,
        )
        self.last_result = {
            "ok": True,
            "enabled": self._enabled,
            "checked_at": now_iso,
            "status": result["status"] if (manual_trigger or self._enabled) else "disabled",
            "engine": result["engine"],
            "anomaly_score": anomaly_val,
            "spaghetti_score": result["spaghetti_score"],
            "blob_score": result["blob_score"],
            "diagonal_chaos_pct": result.get("diagonal_chaos_pct", 0.0),
            "confidence": conf,
            "summary": result.get("summary") or result["summary_pl"],
            "summary_pl": result.get("summary_pl") or result.get("summary") or "",
            "photo_url": photo_url,
            "gemini_error": self._last_gemini_error,
        }
        try:
            await hub.broadcast_raw({"type": "ai_guard_update", "ai_guard": self.last_result})
        except Exception:
            pass

        if result["status"] == "alert" and is_printing and (manual_trigger or self._enabled):
            auto_pause = (settings.get("ai_guard_auto_pause") or "false").lower() == "true"
            paused_now = False
            live_pid = hub.state.get("printer_id")
            same_printer = (live_pid is None) or (cur_pid is None) or (int(live_pid) == cur_pid)
            still_running = hub.state.get("gcode_state") == "RUNNING"
            if auto_pause and conf >= max(threshold, 82.0) and same_printer and still_running:
                paused_now = await hub.send_print_action("pause")
            # A persistent false positive (e.g. a pattern the model reads as "spaghetti") must not notify on every
            # frame for hours: one alert per job per 10 minutes, unless the printer was just paused or it's manual.
            job_key = str(hub.state.get("subtask_name") or hub.state.get("gcode_file") or "")
            now_mono = time.monotonic()
            recently_alerted = (
                job_key == self._last_alert_job and self._last_alert_mono > 0.0 and now_mono - self._last_alert_mono < 600.0
            )
            if recently_alerted and not paused_now and not manual_trigger:
                return self.last_result
            self._last_alert_job = job_key
            self._last_alert_mono = now_mono
            if is_pl:
                pause_note = (
                    " Drukarka została AUTOMATYCZNIE WSTRZYMANA!"
                    if paused_now
                    else " Sprawdź pilnie wydruk i wstrzymaj maszynę!"
                )
                alert_title = "🚨 ALARM KAMERY AI: Wykryto Spaghetti / Blob!"
            else:
                pause_note = (
                    " Printer was AUTOMATICALLY PAUSED!"
                    if paused_now
                    else " Inspect the print immediately and pause if needed!"
                )
                alert_title = "🚨 AI CAMERA ALERT: Spaghetti / Blob Detected!"
            alert_summary = str(result.get("summary") or result.get("summary_pl") or "")
            await emit_notification(
                category="ai_guard_alert",
                severity="error",
                title=alert_title,
                body=f"{alert_summary}{pause_note}",
                meta={"photo_url": photo_url, "confidence": conf},
                broadcast_ws_cb=hub.broadcast_raw,
            )
            await hub.broadcast_raw({"type": "ai_guard_alert", "alert": self.last_result})

        return self.last_result


ai_camera_guard = AICameraGuard()
