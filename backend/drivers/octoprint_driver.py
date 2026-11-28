"""OctoPrint / Generic Marlin REST & Webcam driver (Ender-3, CR-10, Anycubic, Artillery, Marlin)."""

from __future__ import annotations

from typing import Any

import httpx

from .base import BADGE_BETA, BasePrinterDriver, PrinterTelemetry
from .filament_math import mm_to_grams


class OctoPrintDriver(BasePrinterDriver):
    driver_type = "octoprint"
    support_badge = BADGE_BETA
    supports_ams = False
    supports_chamber_light = False
    default_port = 80

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._was_printing: bool = False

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
            tel.error_message = "Missing OctoPrint IP address."
            return tel

        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, verify=False) as client:
                p_resp = await client.get(f"{self.base_url}/api/printer", headers=self._headers())
                if p_resp.status_code in (401, 403):
                    tel.error_message = "OctoPrint authentication failed (check X-Api-Key)."
                    return tel
                if p_resp.status_code == 409:
                    tel.error_message = "OctoPrint reachable, but printer serial port is disconnected (HTTP 409)."
                    return tel
                if p_resp.status_code != 200:
                    tel.error_message = f"OctoPrint HTTP {p_resp.status_code}"
                    return tel
                p_data = p_resp.json() or {}

                j_data: dict[str, Any] = {}
                j_resp = await client.get(f"{self.base_url}/api/job", headers=self._headers())
                if j_resp.status_code == 200 and j_resp.content:
                    j_data = j_resp.json() or {}
        except Exception as exc:
            tel.error_message = f"OctoPrint unreachable: {exc}"
            return tel

        state_blk = p_data.get("state") or {}
        flags = state_blk.get("flags") or {}
        raw_text = str(state_blk.get("text") or j_data.get("state") or "Operational").strip()
        low_text = raw_text.lower()

        prog = j_data.get("progress") or {}
        raw_comp = prog.get("completion")
        try:
            pct = int(round(max(0.0, min(100.0, float(raw_comp or 0.0)))))
        except (ValueError, TypeError):
            pct = 0

        if flags.get("printing") or "printing" in low_text:
            mapped_state = "RUNNING"
            self._was_printing = True
        elif flags.get("paused") or flags.get("pausing") or "paused" in low_text:
            mapped_state = "PAUSE"
            self._was_printing = True
        elif flags.get("cancelling") or flags.get("error") or "cancelling" in low_text or "error" in low_text:
            mapped_state = "FAILED"
            self._was_printing = False
        elif flags.get("finishing") or pct >= 100 or (self._was_printing and pct >= 99):
            mapped_state = "FINISH"
            pct = 100
            self._was_printing = False
        else:
            mapped_state = "IDLE"
            self._was_printing = False

        temps = p_data.get("temperature") or {}
        tool0 = temps.get("tool0") or {}
        bed = temps.get("bed") or {}
        chamber = temps.get("chamber") or {}

        job_blk = j_data.get("job") or {}
        file_blk = job_blk.get("file") or {}
        gcode_file = str(file_blk.get("name") or "").strip()
        disp_name = str(file_blk.get("display") or gcode_file).strip()
        for suf in (".gcode", ".gco", ".3mf"):
            if disp_name.lower().endswith(suf):
                disp_name = disp_name[: -len(suf)]
                break

        rem_sec = prog.get("printTimeLeft")
        rem_min = max(0, int(round(float(rem_sec or 0.0) / 60.0))) if rem_sec else 0

        fil_blk = job_blk.get("filament") or {}
        tool0_fil = fil_blk.get("tool0") if isinstance(fil_blk.get("tool0"), dict) else {}
        total_len_mm = float(tool0_fil.get("length") or 0.0)
        direct_used_mm = float(prog.get("filament_used") or prog.get("filamentUsed") or 0.0)

        if direct_used_mm > 0.0:
            fil_mm = direct_used_mm
        elif total_len_mm > 0.0:
            scale = 1.0 if mapped_state == "FINISH" else (max(0.0, min(100.0, float(raw_comp or 0.0))) / 100.0)
            fil_mm = total_len_mm * scale
        else:
            fil_mm = 0.0

        fil_g = mm_to_grams(fil_mm, self.material_hint)

        cur_layer = int(prog.get("currentLayer") or prog.get("layer") or 0)
        tot_layers = int(prog.get("totalLayers") or prog.get("total_layers") or 0)

        tel.online = True
        tel.state = mapped_state
        tel.raw_state = raw_text
        tel.progress_pct = pct
        tel.layer = max(0, cur_layer)
        tel.total_layers = max(0, tot_layers)
        tel.nozzle_temp = round(float(tool0.get("actual") or 0.0), 1)
        tel.nozzle_target = round(float(tool0.get("target") or 0.0), 1)
        tel.bed_temp = round(float(bed.get("actual") or 0.0), 1)
        tel.bed_target = round(float(bed.get("target") or 0.0), 1)
        if chamber.get("actual") is not None:
            tel.chamber_temp = round(float(chamber["actual"]), 1)
        tel.filament_used_mm = round(fil_mm, 2)
        tel.filament_used_g = fil_g
        tel.gcode_file = gcode_file
        tel.job_name = disp_name
        tel.remaining_minutes = rem_min
        return tel

    async def test_connection(self) -> dict[str, Any]:
        res = await super().test_connection()
        if res.get("ok") and self.base_url:
            try:
                async with httpx.AsyncClient(timeout=2.5, verify=False) as client:
                    vr = await client.get(f"{self.base_url}/api/version", headers=self._headers())
                    if vr.status_code == 200:
                        vinfo = vr.json() or {}
                        ver = vinfo.get("text") or vinfo.get("server") or ""
                        if ver:
                            res["firmware_version"] = str(ver)
            except Exception:
                pass
        return res

    async def _post_job_command(self, body: dict[str, Any], label: str) -> tuple[bool, str]:
        if not self.base_url:
            return False, "Missing OctoPrint IP address."
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, verify=False) as client:
                resp = await client.post(f"{self.base_url}/api/job", headers=self._headers(), json=body)
                if resp.status_code in (200, 202, 204):
                    return True, f"OctoPrint command sent: {label}"
                return False, f"OctoPrint HTTP {resp.status_code} on {label}"
        except Exception as exc:
            return False, f"OctoPrint command failed: {exc}"

    async def pause(self) -> tuple[bool, str]:
        return await self._post_job_command({"command": "pause", "action": "pause"}, "pause")

    async def resume(self) -> tuple[bool, str]:
        return await self._post_job_command({"command": "pause", "action": "resume"}, "resume")

    async def stop(self) -> tuple[bool, str]:
        return await self._post_job_command({"command": "cancel"}, "cancel")

    async def get_camera_snapshot(self) -> bytes | None:
        urls = self.resolve_camera_candidates(
            [
                "http://{host}/webcam/?action=snapshot",
                "http://{host}:8080/?action=snapshot",
                "{base_url}/webcam/?action=snapshot",
            ]
        )
        return await self._fetch_http_snapshot(urls, headers=self._headers())
