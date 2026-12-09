"""OctoPrint / Generic Marlin REST & Webcam driver (Ender-3, CR-10, Anycubic, Artillery, Marlin)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

from .base import BADGE_BETA, BasePrinterDriver, PrinterTelemetry, as_dict, finite_float, finite_float_or_none, safe_int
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
                p_data = p_resp.json()

                j_data: dict[str, Any] = {}
                j_resp = await client.get(f"{self.base_url}/api/job", headers=self._headers())
                if j_resp.status_code == 200 and j_resp.content:
                    j_data = j_resp.json() or {}
        except Exception as exc:
            tel.error_message = f"OctoPrint unreachable: {exc}"
            return tel

        if not isinstance(p_data, dict):
            tel.error_message = "OctoPrint returned malformed JSON payload."
            return tel
        j_data = as_dict(j_data)

        try:
            state_blk = as_dict(p_data.get("state"))
            flags = as_dict(state_blk.get("flags"))
            raw_text = str(state_blk.get("text") or j_data.get("state") or "Operational").strip()
            low_text = raw_text.lower()

            prog = as_dict(j_data.get("progress"))
            raw_comp = prog.get("completion")
            comp_float = max(0.0, min(100.0, finite_float(raw_comp, 0.0)))
            pct = int(round(comp_float))

            if flags.get("finishing"):
                mapped_state = "FINISH"
                pct = 100
                self._was_printing = False
            elif flags.get("cancelling") or flags.get("error") or "cancelling" in low_text:
                mapped_state = "FAILED"
                self._was_printing = False
            elif (
                ("offline" in low_text or "closed" in low_text)
                and not flags.get("printing")
                and not flags.get("cancelling")
            ) or (
                flags.get("closedOrError")
                and not flags.get("printing")
                and not flags.get("cancelling")
                and not flags.get("error")
            ):
                mapped_state = "OFFLINE"
                self._was_printing = False
            elif "error" in low_text:
                mapped_state = "FAILED"
                self._was_printing = False
            elif flags.get("paused") or flags.get("pausing") or "paused" in low_text or "pausing" in low_text:
                mapped_state = "PAUSE"
                self._was_printing = True
            elif flags.get("resuming") or low_text.startswith("resuming"):
                # Transitional state after "Resume": still the same print. Mapping it to IDLE made the hub close the
                # job as failed and open a second one a few seconds later.
                mapped_state = "RUNNING"
                self._was_printing = True
            elif flags.get("printing") or "printing" in low_text:
                mapped_state = "RUNNING"
                self._was_printing = True
            elif low_text.startswith("starting") and (self._was_printing or as_dict(as_dict(j_data.get("job")).get("file")).get("name")):
                mapped_state = "PREPARE"
                self._was_printing = True
            elif self._was_printing and pct >= 99:
                mapped_state = "FINISH"
                pct = 100
                self._was_printing = False
            else:
                mapped_state = "IDLE"
                self._was_printing = False

            temps = as_dict(p_data.get("temperature"))
            tool0 = as_dict(temps.get("tool0"))
            bed = as_dict(temps.get("bed"))
            chamber = as_dict(temps.get("chamber"))

            job_blk = as_dict(j_data.get("job"))
            file_blk = as_dict(job_blk.get("file"))
            gcode_file = str(file_blk.get("name") or "").strip()
            disp_name = str(file_blk.get("display") or gcode_file).strip()
            for suf in (".gcode", ".gco", ".3mf"):
                if disp_name.lower().endswith(suf):
                    disp_name = disp_name[: -len(suf)]
                    break

            rem_sec = finite_float(prog.get("printTimeLeft"), 0.0)
            rem_min = max(0, safe_int(rem_sec / 60.0, 0)) if rem_sec > 0.0 else 0

            fil_blk = as_dict(job_blk.get("filament"))
            total_len_mm = sum(
                max(0.0, finite_float(as_dict(v).get("length"), 0.0))
                for k, v in fil_blk.items()
                if str(k).startswith("tool")
            )
            if total_len_mm <= 0.0:
                total_len_mm = max(0.0, finite_float(fil_blk.get("length"), 0.0))
            direct_used_mm = max(0.0, finite_float(prog.get("filament_used") or prog.get("filamentUsed"), 0.0))

            if direct_used_mm > 0.0:
                fil_mm = direct_used_mm
            elif total_len_mm > 0.0:
                scale = 1.0 if mapped_state == "FINISH" else (comp_float / 100.0)
                fil_mm = total_len_mm * scale
            else:
                fil_mm = 0.0

            fil_g = finite_float(mm_to_grams(fil_mm, self.material_hint), 0.0)

            cur_layer = safe_int(prog.get("currentLayer") or prog.get("layer"), 0)
            tot_layers = safe_int(prog.get("totalLayers") or prog.get("total_layers"), 0)

            if mapped_state == "IDLE":
                pct = 0
                rem_min = 0
                fil_mm = 0.0
                fil_g = 0.0
                cur_layer = 0
                tot_layers = 0

            tel.online = mapped_state != "OFFLINE"
            tel.state = mapped_state
            tel.raw_state = raw_text
            tel.progress_pct = pct
            tel.layer = max(0, cur_layer)
            tel.total_layers = max(0, tot_layers)
            tel.nozzle_temp = round(finite_float(tool0.get("actual"), 0.0), 1)
            tel.nozzle_target = round(finite_float(tool0.get("target"), 0.0), 1)
            tel.bed_temp = round(finite_float(bed.get("actual"), 0.0), 1)
            tel.bed_target = round(finite_float(bed.get("target"), 0.0), 1)
            chamber_val = finite_float_or_none(chamber.get("actual"))
            if chamber_val is not None:
                tel.chamber_temp = round(chamber_val, 1)
            tel.filament_used_mm = round(fil_mm, 2)
            tel.filament_used_g = fil_g
            tel.gcode_file = gcode_file
            tel.job_name = disp_name
            tel.remaining_minutes = rem_min
            return tel
        except Exception as exc:
            tel.online = False
            tel.error_message = f"OctoPrint telemetry parse error: {exc}"
            return tel

    async def test_connection(self) -> dict[str, Any]:
        res = await super().test_connection()
        if res.get("ok") and self.base_url:
            try:
                async with httpx.AsyncClient(timeout=2.5, verify=False) as client:
                    vr = await client.get(f"{self.base_url}/api/version", headers=self._headers())
                    if vr.status_code == 200:
                        vinfo = as_dict(vr.json())
                        ver = vinfo.get("text") or vinfo.get("server") or ""
                        if ver:
                            res["firmware_version"] = str(ver)
            except Exception as exc:
                logger.debug("OctoPrint version probe failed: %s", exc)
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
