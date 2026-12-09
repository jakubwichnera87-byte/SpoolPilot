"""Klipper / Moonraker REST & Webcam driver (Creality K1/K2/V3 KE, Elegoo Neptune 4, Voron, QIDI, Sovol, RatRig)."""

from __future__ import annotations

import logging
from pathlib import PurePosixPath
from typing import Any

import httpx

logger = logging.getLogger(__name__)

from .base import BADGE_BETA, BasePrinterDriver, PrinterTelemetry, as_dict, finite_float, safe_int
from .filament_math import mm_to_grams

MOONRAKER_STATE_MAP: dict[str, str] = {
    "standby": "IDLE",
    "printing": "RUNNING",
    "paused": "PAUSE",
    "complete": "FINISH",
    "cancelled": "FAILED",
    "canceled": "FAILED",
    "error": "FAILED",
    "startup": "IDLE",  # Klippy firmware start-up, not print preparation (must not open a print session)
    "shutdown": "OFFLINE",
}


def _clean_job_title(filename: str) -> str:
    if not filename:
        return ""
    name = PurePosixPath(filename.replace("\\", "/")).name
    for suf in (".gcode.3mf", ".3mf", ".gcode", ".gco", ".ufp"):
        if name.lower().endswith(suf):
            name = name[: -len(suf)]
            break
    return name.strip()


class MoonrakerDriver(BasePrinterDriver):
    driver_type = "moonraker"
    support_badge = BADGE_BETA
    supports_ams = False
    supports_chamber_light = False
    default_port = 7125

    def _headers(self) -> dict[str, str]:
        hdrs = {"Accept": "application/json"}
        if self.api_key:
            hdrs["X-Api-Key"] = self.api_key
        return hdrs

    async def get_status(self) -> PrinterTelemetry:
        tel = PrinterTelemetry(
            driver_type=self.driver_type,
            support_badge=self.support_badge,
            supports_ams=False,
            supports_chamber_light=False,
        )
        if not self.base_url:
            tel.error_message = "Missing printer IP address."
            return tel

        query_url = (
            f"{self.base_url}/printer/objects/query"
            "?print_stats&extruder&heater_bed&virtual_sdcard&display_status&webhooks"
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, verify=False) as client:
                resp = await client.get(query_url, headers=self._headers())
                if resp.status_code in (401, 403):
                    tel.error_message = "Moonraker authentication failed (check API Key)."
                    return tel
                if resp.status_code != 200:
                    tel.error_message = f"Moonraker HTTP {resp.status_code}"
                    return tel
                payload = resp.json()
        except Exception as exc:
            tel.error_message = f"Moonraker unreachable: {exc}"
            return tel

        if not isinstance(payload, dict):
            tel.error_message = "Moonraker returned malformed JSON payload."
            return tel

        try:
            status_obj = as_dict(as_dict(payload.get("result")).get("status"))
            if not status_obj:
                tel.online = False
                tel.state = "OFFLINE"
                tel.error_message = "Moonraker reachable, but Klippy MCU is not ready or powered off."
                return tel
            webhooks = as_dict(status_obj.get("webhooks"))
            wh_state = str(webhooks.get("state") or "").strip().lower()
            if wh_state in ("shutdown", "error", "disconnected"):
                tel.online = False
                tel.state = "OFFLINE"
                tel.raw_state = wh_state
                tel.error_message = str(
                    webhooks.get("state_message") or f"Klippy MCU {wh_state} (printer offline)."
                ).strip()
                return tel
            p_stats = as_dict(status_obj.get("print_stats"))
            extruder = as_dict(status_obj.get("extruder"))
            bed = as_dict(status_obj.get("heater_bed"))
            vsd = as_dict(status_obj.get("virtual_sdcard"))
            disp = as_dict(status_obj.get("display_status"))

            raw_state = str(p_stats.get("state") or "standby").strip().lower()
            mapped_state = MOONRAKER_STATE_MAP.get(raw_state, "IDLE")

            # display_status.progress comes from M73; slicers that do not emit M73 leave it at 0 (not None),
            # so also fall back to the file-position progress from virtual_sdcard when it is 0.
            disp_prog = max(0.0, min(1.0, finite_float(disp.get("progress"), 0.0)))
            vsd_prog = max(0.0, min(1.0, finite_float(vsd.get("progress"), 0.0)))
            prog_float = disp_prog if disp_prog > 0.0 else vsd_prog
            pct = int(round(prog_float * 100.0))
            if mapped_state == "FINISH":
                pct = 100
            elif mapped_state == "IDLE":
                pct = 0

            info_blk = as_dict(p_stats.get("info"))
            cur_layer = 0 if mapped_state == "IDLE" else safe_int(info_blk.get("current_layer"), 0)
            tot_layers = 0 if mapped_state == "IDLE" else safe_int(info_blk.get("total_layer"), 0)

            fil_mm = 0.0 if mapped_state == "IDLE" else max(0.0, finite_float(p_stats.get("filament_used"), 0.0))
            fil_g = 0.0 if mapped_state == "IDLE" else finite_float(mm_to_grams(fil_mm, self.material_hint), 0.0)

            gcode_file = str(p_stats.get("filename") or "").strip()
            job_name = _clean_job_title(gcode_file)

            rem_min = 0
            print_dur_s = max(0.0, finite_float(p_stats.get("print_duration"), 0.0))
            if mapped_state in ("RUNNING", "PAUSE") and 0.01 <= prog_float < 1.0 and print_dur_s > 5.0:
                est_total_s = print_dur_s / prog_float
                rem_min = max(1, safe_int(max(0.0, est_total_s - print_dur_s) / 60.0, 0))

            tel.online = mapped_state != "OFFLINE"
            tel.state = mapped_state
            tel.raw_state = raw_state
            tel.progress_pct = pct
            tel.layer = max(0, cur_layer)
            tel.total_layers = max(0, tot_layers)
            tel.nozzle_temp = round(finite_float(extruder.get("temperature"), 0.0), 1)
            tel.nozzle_target = round(finite_float(extruder.get("target"), 0.0), 1)
            tel.bed_temp = round(finite_float(bed.get("temperature"), 0.0), 1)
            tel.bed_target = round(finite_float(bed.get("target"), 0.0), 1)
            tel.filament_used_mm = round(fil_mm, 2)
            tel.filament_used_g = fil_g
            tel.gcode_file = gcode_file
            tel.job_name = job_name
            tel.remaining_minutes = rem_min
            return tel
        except Exception as exc:
            tel.online = False
            tel.error_message = f"Moonraker telemetry parse error: {exc}"
            return tel

    async def test_connection(self) -> dict[str, Any]:
        res = await super().test_connection()
        if res.get("ok") and self.base_url:
            try:
                async with httpx.AsyncClient(timeout=2.5, verify=False) as client:
                    info_r = await client.get(f"{self.base_url}/printer/info", headers=self._headers())
                    if info_r.status_code == 200:
                        sw = as_dict(as_dict(info_r.json()).get("result")).get("software_version") or ""
                        if sw:
                            res["firmware_version"] = str(sw)
            except Exception as exc:
                logger.debug("Moonraker printer/info probe failed: %s", exc)
        return res

    async def _post_action(self, endpoint: str, label: str) -> tuple[bool, str]:
        if not self.base_url:
            return False, "Missing printer IP address."
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, verify=False) as client:
                resp = await client.post(f"{self.base_url}{endpoint}", headers=self._headers())
                if resp.status_code in (200, 201, 204):
                    return True, f"Moonraker command sent: {label}"
                return False, f"Moonraker HTTP {resp.status_code} on {endpoint}"
        except Exception as exc:
            return False, f"Moonraker command failed: {exc}"

    async def pause(self) -> tuple[bool, str]:
        return await self._post_action("/printer/print/pause", "pause")

    async def resume(self) -> tuple[bool, str]:
        return await self._post_action("/printer/print/resume", "resume")

    async def stop(self) -> tuple[bool, str]:
        return await self._post_action("/printer/print/cancel", "cancel")

    async def get_camera_snapshot(self) -> bytes | None:
        urls = self.resolve_camera_candidates(
            [
                "http://{host}/webcam/?action=snapshot",
                "http://{host}:8080/?action=snapshot",
                "{base_url}/webcam/?action=snapshot",
                "http://{host}/webcam/snapshot",
            ]
        )
        return await self._fetch_http_snapshot(urls, headers=self._headers())
