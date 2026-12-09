"""PrusaLink REST v1 & Camera Snapshot driver (Prusa MK4, MK4S, CORE One, XL, MINI+)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

from .base import BADGE_BETA, BasePrinterDriver, PrinterTelemetry, as_dict, finite_float, finite_float_or_none, safe_int
from .filament_math import mm_to_grams

PRUSALINK_STATE_MAP: dict[str, str] = {
    "IDLE": "IDLE",
    "READY": "IDLE",
    "BUSY": "PREPARE",
    "PRINTING": "RUNNING",
    "PAUSED": "PAUSE",
    "ATTENTION": "PAUSE",
    "FINISHED": "FINISH",
    "STOPPED": "FAILED",
    "ERROR": "FAILED",
}


class PrusaLinkDriver(BasePrinterDriver):
    driver_type = "prusalink"
    support_badge = BADGE_BETA
    supports_ams = False
    supports_chamber_light = False
    default_port = 80

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._last_job_id: int | None = None
        self._use_digest: bool = False
        self._digest_auth_obj: httpx.DigestAuth | None = None
        self._digest_auth_key: str = ""

    def _headers(self) -> dict[str, str]:
        hdrs = {"Accept": "application/json"}
        if self.api_key and not self._use_digest:
            hdrs["X-Api-Key"] = self.api_key
        return hdrs

    def _digest_auth(self) -> httpx.DigestAuth | None:
        if not self.api_key:
            return None
        if self._digest_auth_obj is None or self._digest_auth_key != self.api_key:
            self._digest_auth_obj = httpx.DigestAuth("maker", self.api_key)
            self._digest_auth_key = self.api_key
        return self._digest_auth_obj

    async def _request(self, client: httpx.AsyncClient, method: str, path: str) -> httpx.Response:
        url = f"{self.base_url}{path}"
        if self._use_digest and self.api_key:
            resp = await client.request(method, url, headers={"Accept": "application/json"}, auth=self._digest_auth())
            if resp.status_code == 401:
                alt = await client.request(method, url, headers={"Accept": "application/json", "X-Api-Key": self.api_key})
                if alt.status_code != 401:
                    self._use_digest = False
                    return alt
            return resp
        resp = await client.request(method, url, headers=self._headers())
        if resp.status_code == 401 and self.api_key:
            www_auth = (resp.headers.get("www-authenticate") or "").lower()
            if "digest" in www_auth:
                self._use_digest = True
                return await client.request(
                    method, url, headers={"Accept": "application/json"}, auth=self._digest_auth()
                )
        return resp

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

        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, verify=False) as client:
                s_resp = await self._request(client, "GET", "/api/v1/status")
                if s_resp.status_code in (401, 403):
                    tel.error_message = "PrusaLink authentication failed (check API Key / Password)."
                    return tel
                if s_resp.status_code != 200:
                    tel.error_message = f"PrusaLink HTTP {s_resp.status_code}"
                    return tel
                s_data = s_resp.json()

                j_data: dict[str, Any] = {}
                j_resp = await self._request(client, "GET", "/api/v1/job")
                if j_resp.status_code == 200 and j_resp.content:
                    j_data = j_resp.json() or {}
        except Exception as exc:
            tel.error_message = f"PrusaLink unreachable: {exc}"
            return tel

        if not isinstance(s_data, dict):
            tel.error_message = "PrusaLink returned malformed JSON payload."
            return tel
        j_data = as_dict(j_data)

        try:
            pr = as_dict(s_data.get("printer"))
            st_job = as_dict(s_data.get("job"))
            raw_state = str(pr.get("state") or j_data.get("state") or "IDLE").strip().upper()
            mapped_state = PRUSALINK_STATE_MAP.get(raw_state, "IDLE")
            # BUSY / ATTENTION also happen outside a print (homing, calibration, preheat or a menu action). Without an
            # active job they must not open a print session, or every calibration left a phantom "failed" print.
            has_job = bool(j_data) or st_job.get("id") is not None
            if raw_state in ("BUSY", "ATTENTION") and not has_job:
                mapped_state = "IDLE"

            job_id = j_data.get("id") if j_data.get("id") is not None else st_job.get("id")
            if job_id is not None:
                parsed_jid = safe_int(job_id, -1)
                if parsed_jid >= 0:
                    self._last_job_id = parsed_jid
            elif j_resp.status_code == 204 or not has_job:
                self._last_job_id = None

            raw_prog = j_data.get("progress") if j_data.get("progress") is not None else st_job.get("progress")
            pct = int(round(max(0.0, min(100.0, finite_float(raw_prog, 0.0)))))
            if mapped_state == "FINISH":
                pct = 100

            rem_sec = j_data.get("time_remaining") if j_data.get("time_remaining") is not None else st_job.get("time_remaining")
            rem_sec_f = finite_float(rem_sec, 0.0)
            rem_min = max(0, safe_int(rem_sec_f / 60.0, 0)) if rem_sec_f > 0.0 else 0

            file_obj = as_dict(j_data.get("file"))
            meta = as_dict(file_obj.get("meta"))
            gcode_file = str(file_obj.get("name") or "").strip()
            disp_name = str(file_obj.get("display_name") or gcode_file).strip()
            for suf in (".bgcode", ".gcode", ".3mf"):
                if disp_name.lower().endswith(suf):
                    disp_name = disp_name[: -len(suf)]
                    break

            # Extract filament usage (live status/job fields or scaled slicer metadata)
            fil_mm = max(
                0.0,
                finite_float(
                    j_data.get("filament_used_mm")
                    or st_job.get("filament_used_mm")
                    or pr.get("filament_used_mm"),
                    0.0,
                ),
            )
            fil_g = max(0.0, finite_float(j_data.get("filament_used_g") or st_job.get("filament_used_g"), 0.0))

            def _sum_meta_float(val: Any) -> float:
                if isinstance(val, (list, tuple)):
                    return sum(max(0.0, finite_float(part, 0.0)) for part in val)
                if isinstance(val, str) and "," in val:
                    return sum(max(0.0, finite_float(part.strip(), 0.0)) for part in val.split(",") if part.strip())
                return max(0.0, finite_float(val, 0.0))

            meta_mm = _sum_meta_float(meta.get("filament used [mm]") or meta.get("filament_used_mm"))
            meta_g = _sum_meta_float(meta.get("filament used [g]") or meta.get("filament_used_g"))
            scale = 1.0 if mapped_state == "FINISH" else (max(0.0, min(100.0, float(pct))) / 100.0)

            if fil_mm <= 0.0 and meta_mm > 0.0 and scale > 0.0:
                fil_mm = round(meta_mm * scale, 2)
            if fil_g <= 0.0 and meta_g > 0.0 and scale > 0.0:
                fil_g = round(meta_g * scale, 2)
            elif fil_g <= 0.0 and fil_mm > 0.0:
                fil_g = finite_float(mm_to_grams(fil_mm, self.material_hint), 0.0)

            tot_layers = safe_int(meta.get("layer_count") or meta.get("total_layer_count") or j_data.get("total_layers"), 0)
            cur_layer = safe_int(j_data.get("current_layer") or st_job.get("current_layer"), 0)
            if cur_layer <= 0 and tot_layers > 0 and pct > 0:
                cur_layer = max(1, int(round(tot_layers * (pct / 100.0))))

            tel.online = True
            tel.state = mapped_state
            tel.raw_state = raw_state
            tel.progress_pct = pct
            tel.layer = max(0, cur_layer)
            tel.total_layers = max(0, tot_layers)
            tel.nozzle_temp = round(finite_float(pr.get("temp_nozzle"), 0.0), 1)
            tel.nozzle_target = round(finite_float(pr.get("target_nozzle"), 0.0), 1)
            tel.bed_temp = round(finite_float(pr.get("temp_bed"), 0.0), 1)
            tel.bed_target = round(finite_float(pr.get("target_bed"), 0.0), 1)
            chamber_val = finite_float_or_none(pr.get("temp_chamber"))
            if chamber_val is not None:
                tel.chamber_temp = round(chamber_val, 1)
            tel.filament_used_mm = round(fil_mm, 2)
            tel.filament_used_g = round(fil_g, 2)
            tel.gcode_file = gcode_file
            tel.job_name = disp_name
            tel.remaining_minutes = rem_min
            return tel
        except Exception as exc:
            tel.online = False
            tel.error_message = f"PrusaLink telemetry parse error: {exc}"
            return tel

    async def test_connection(self) -> dict[str, Any]:
        res = await super().test_connection()
        if res.get("ok") and self.base_url:
            try:
                async with httpx.AsyncClient(timeout=2.5, verify=False) as client:
                    fw = ""
                    ir = await self._request(client, "GET", "/api/v1/info")
                    if ir.status_code == 200:
                        info = as_dict(ir.json())
                        fw = str(info.get("firmware") or info.get("version") or "").strip()
                    if not fw:
                        vr = await self._request(client, "GET", "/api/version")
                        if vr.status_code == 200:
                            ver = as_dict(vr.json())
                            fw = str(ver.get("firmware") or ver.get("text") or ver.get("server") or "").strip()
                    if fw:
                        res["firmware_version"] = fw
            except Exception as exc:
                logger.debug("PrusaLink info probe failed: %s", exc)
        return res

    async def _resolve_active_job_id(self, client: httpx.AsyncClient) -> int | None:
        resp = await self._request(client, "GET", "/api/v1/job")
        if resp.status_code == 204:
            self._last_job_id = None
            return None
        if resp.status_code == 200 and resp.content:
            jid = as_dict(resp.json()).get("id")
            if jid is not None:
                parsed_jid = safe_int(jid, -1)
                if parsed_jid >= 0:
                    self._last_job_id = parsed_jid
                    return self._last_job_id
        return self._last_job_id

    async def pause(self) -> tuple[bool, str]:
        if not self.base_url:
            return False, "Missing printer IP address."
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, verify=False) as client:
                jid = await self._resolve_active_job_id(client)
                if jid is None:
                    return False, "No active PrusaLink job ID found."
                resp = await self._request(client, "PUT", f"/api/v1/job/{jid}/pause")
                if resp.status_code in (200, 202, 204):
                    return True, f"PrusaLink paused job #{jid}"
                return False, f"PrusaLink HTTP {resp.status_code} on pause"
        except Exception as exc:
            return False, f"PrusaLink pause failed: {exc}"

    async def resume(self) -> tuple[bool, str]:
        if not self.base_url:
            return False, "Missing printer IP address."
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, verify=False) as client:
                jid = await self._resolve_active_job_id(client)
                if jid is None:
                    return False, "No active PrusaLink job ID found."
                resp = await self._request(client, "PUT", f"/api/v1/job/{jid}/resume")
                if resp.status_code in (200, 202, 204):
                    return True, f"PrusaLink resumed job #{jid}"
                return False, f"PrusaLink HTTP {resp.status_code} on resume"
        except Exception as exc:
            return False, f"PrusaLink resume failed: {exc}"

    async def stop(self) -> tuple[bool, str]:
        if not self.base_url:
            return False, "Missing printer IP address."
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, verify=False) as client:
                jid = await self._resolve_active_job_id(client)
                if jid is None:
                    return False, "No active PrusaLink job ID found."
                resp = await self._request(client, "DELETE", f"/api/v1/job/{jid}")
                if resp.status_code in (200, 202, 204):
                    return True, f"PrusaLink stopped job #{jid}"
                return False, f"PrusaLink HTTP {resp.status_code} on stop"
        except Exception as exc:
            return False, f"PrusaLink stop failed: {exc}"

    async def get_camera_snapshot(self) -> bytes | None:
        urls = self.resolve_camera_candidates(
            [
                "{base_url}/api/v1/cameras/snap",
                "http://{host}/webcam/?action=snapshot",
            ]
        )
        auth = self._digest_auth() if self._use_digest else None
        headers = {} if self._use_digest else self._headers()
        headers.pop("Accept", None)
        snap = await self._fetch_http_snapshot(urls, headers=headers, auth=auth)
        if snap is None and self.api_key and not self._use_digest:
            # Retry with HTTP Digest in case camera endpoint requires Digest auth first
            snap = await self._fetch_http_snapshot(urls, headers={}, auth=self._digest_auth())
        return snap
