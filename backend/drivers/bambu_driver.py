"""Bambu Lab Cloud MQTT + AMS/RFID driver (Verified)."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

logger = logging.getLogger(__name__)

from ..bambu_hardware import get_printer_spec
from .base import BADGE_VERIFIED, BasePrinterDriver, PrinterTelemetry, normalize_host_and_base_url

if TYPE_CHECKING:
    from ..printer_hub import PrinterHub


class BambuPrinterDriver(BasePrinterDriver):
    driver_type = "bambu"
    support_badge = BADGE_VERIFIED
    supports_ams = True
    supports_chamber_light = True
    default_port = 8883

    def __init__(self, *args: Any, hub: PrinterHub | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._hub = hub
        self._spec = get_printer_spec(self.model_code)

    def _hub_matches_printer(self) -> bool:
        if self._hub is None:
            return False
        st = self._hub.state or {}
        st_ip_raw = str(st.get("ip_address") or "").strip()
        st_sn = str(st.get("serial_number") or "").strip()
        st_host = normalize_host_and_base_url(st_ip_raw, 0, self.default_port)[0].strip().lower() if st_ip_raw else ""
        my_host = (self.host or "").strip().lower()
        same_host = bool(my_host and st_host and st_host == my_host)
        same_serial = bool(self.serial_number and st_sn and st_sn.upper() == self.serial_number.strip().upper())
        return same_host or same_serial

    async def get_status(self) -> PrinterTelemetry:
        tel = PrinterTelemetry(
            driver_type=self.driver_type,
            support_badge=self.support_badge,
            supports_ams=True,
            supports_chamber_light=True,
        )
        if self._hub_matches_printer():
            st = self._hub.state
            tel.online = bool(
                st.get("printer_online")
                or st.get("connected")
                or st.get("lan_connected")
                or st.get("cloud_mqtt_connected")
            )
            raw_gstate = str(st.get("gcode_state") or "")
            tel.raw_state = raw_gstate or ("IDLE" if tel.online else "OFFLINE")
            tel.state = (raw_gstate or "IDLE") if tel.online else "OFFLINE"
            tel.progress_pct = int(st.get("progress_pct") or 0)
            tel.layer = int(st.get("current_layer") or 0)
            tel.total_layers = int(st.get("total_layers") or 0)
            tel.nozzle_temp = float(st.get("nozzle_temp") or 0.0)
            tel.nozzle_target = float(st.get("nozzle_target") or 0.0)
            tel.bed_temp = float(st.get("bed_temp") or 0.0)
            tel.bed_target = float(st.get("bed_target") or 0.0)
            tel.chamber_temp = st.get("chamber_temp")
            tel.job_name = str(st.get("subtask_name") or "")
            tel.gcode_file = str(st.get("gcode_file") or "")
            tel.remaining_minutes = int(st.get("remaining_minutes") or 0)
            tel.firmware_version = str(st.get("firmware_version") or "")
            if not tel.online:
                tel.error_message = str(st.get("lan_error") or "Bambu printer offline / MQTT disconnected.")
            return tel

        tel.online = False
        tel.state = "OFFLINE"
        tel.error_message = "Sign in to Bambu Cloud to receive live printer telemetry."
        return tel

    async def pause(self) -> tuple[bool, str]:
        if self._hub_matches_printer():
            return await self._hub._bambu_print_action("pause")
        return False, "Bambu Cloud MQTT session is not active for this printer."

    async def resume(self) -> tuple[bool, str]:
        if self._hub_matches_printer():
            return await self._hub._bambu_print_action("resume")
        return False, "Bambu Cloud MQTT session is not active for this printer."

    async def stop(self) -> tuple[bool, str]:
        if self._hub_matches_printer():
            return await self._hub._bambu_print_action("stop")
        return False, "Bambu Cloud MQTT session is not active for this printer."

    async def get_slots(self) -> list[dict[str, Any]]:
        if self._hub_matches_printer():
            return list((self._hub.state.get("ams_trays") or {}).values())
        return []

    async def get_camera_snapshot(self, force_refresh: bool = False) -> bytes | None:
        return None

    async def test_connection(self) -> dict[str, Any]:
        """Probe Direct LAN TLS MQTT (:8883) & FTPS (:990) when IP + Access Code are provided;
        otherwise fall back to live hub status."""
        if self.host and self.access_code:
            from ..services.lan_ftps import ftps_probe
            from ..services.lan_pro import probe_bambu_lan_mqtt

            mqtt_res, ftps_res = await asyncio.gather(
                probe_bambu_lan_mqtt(
                    self.raw_ip or self.host, self.access_code, serial_number=self.serial_number,
                    explicit_port=self.port, timeout_s=self.timeout_sec or 3.5,
                ),
                ftps_probe(
                    self.raw_ip or self.host, self.access_code,
                    timeout=min(3.5, float(self.timeout_sec or 3.5)),
                ),
            )
            if mqtt_res.get("ok") and mqtt_res.get("telemetry_received"):
                ftps_note = " + FTPS :990 OK" if ftps_res.get("ok") else ""
                gstate = mqtt_res.get("gcode_state") or "ONLINE"
                return {
                    "ok": True,
                    "driver_type": self.driver_type,
                    "support_badge": self.support_badge,
                    "state": gstate,
                    "lan_mqtt_ok": True,
                    "telemetry_received": True,
                    "lan_ftps_ok": bool(ftps_res.get("ok")),
                    "detected_serial": mqtt_res.get("detected_serial") or self.serial_number,
                    "latency_ms": mqtt_res.get("latency_ms"),
                    "message": f"Direct LAN MQTT :{mqtt_res.get('port', 8883)}{ftps_note} ({gstate}) — live report received",
                }
            reason = ("MQTT connected, but no fresh printer report." if mqtt_res.get("auth_ok")
                      else mqtt_res.get("error") or "Direct LAN MQTT connection failed.")
            return {
                "ok": False,
                "driver_type": self.driver_type,
                "support_badge": self.support_badge,
                "state": "OFFLINE",
                "lan_mqtt_ok": bool(mqtt_res.get("auth_ok")),
                "telemetry_received": False,
                "lan_ftps_ok": bool(ftps_res.get("ok")),
                "error": reason,
                "message": reason,
            }

        return await super().test_connection()

