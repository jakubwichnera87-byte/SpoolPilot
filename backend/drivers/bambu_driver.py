"""Bambu Lab LAN MQTT + AMS/RFID + Port 6000 TLS / Port 322 RTSPS camera driver (Verified)."""

from __future__ import annotations

import asyncio
import logging
import ssl
from typing import TYPE_CHECKING, Any

logger = logging.getLogger(__name__)

from ..bambu_hardware import get_printer_spec
from ..camera_stream import camera_broadcaster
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

        # Standalone read-only TLS port 8883 reachability + credential handshake probe
        if not self.host:
            tel.error_message = "Missing Bambu Lab LAN IP address."
            return tel
        if not self.access_code:
            tel.error_message = "Missing 8-character LAN Access Code."
            return tel

        ok, msg = await asyncio.get_running_loop().run_in_executor(None, self._probe_mqtt_tls_sync)
        tel.online = ok
        tel.state = "IDLE" if ok else "OFFLINE"
        tel.error_message = "" if ok else msg
        return tel

    def _probe_mqtt_tls_sync(self) -> tuple[bool, str]:
        try:
            import paho.mqtt.client as mqtt
        except Exception:
            # Fallback TCP/TLS socket handshake if paho-mqtt is unavailable
            import socket

            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            try:
                with socket.create_connection((self.host, self.port or 8883), timeout=self.timeout_sec) as raw_sock:
                    with ctx.wrap_socket(raw_sock, server_hostname=self.host):
                        return True, "TLS 8883 reachable"
            except Exception as exc:
                return False, f"Bambu TLS 8883 unreachable: {exc}"

        result_box: dict[str, Any] = {"done": False, "rc": -1, "err": ""}
        try:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
        except AttributeError:
            client = mqtt.Client(protocol=mqtt.MQTTv311)

        client.username_pw_set("bblp", self.access_code)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        client.tls_set_context(ctx)
        client.tls_insecure_set(True)

        def on_connect(_c: Any, _u: Any, _f: Any, reason_code: Any, *_args: Any) -> None:
            rc_val = getattr(reason_code, "value", reason_code)
            try:
                result_box["rc"] = int(rc_val)
            except Exception:
                result_box["rc"] = 0 if str(reason_code).lower() == "success" else 5
            result_box["done"] = True
            try:
                _c.disconnect()
            except Exception as exc:
                logger.debug("Bambu probe disconnect failed: %s", exc)

        client.on_connect = on_connect
        try:
            import socket as _sock
            import time

            # Pre-check TCP reachability bounded by timeout_sec so connect_async/loop_stop never blocks past deadline
            t0 = time.monotonic()
            with _sock.create_connection((self.host, self.port or 8883), timeout=min(self.timeout_sec, 3.0)):
                pass
            rem = max(0.5, self.timeout_sec - (time.monotonic() - t0))
            client.connect_async(self.host, self.port or 8883, keepalive=10)
            client.loop_start()

            deadline = time.monotonic() + rem
            while not result_box["done"] and time.monotonic() < deadline:
                time.sleep(0.08)
        except Exception as exc:
            return False, f"Bambu LAN MQTT connection failed: {exc}"
        finally:
            try:
                client.disconnect()
            except Exception as exc:
                logger.debug("Bambu probe cleanup disconnect failed: %s", exc)
            try:
                client.loop_stop()
            except Exception as exc:
                logger.debug("Bambu probe cleanup loop_stop failed: %s", exc)

        if not result_box["done"]:
            return False, f"Timed out connecting to {self.host}:{self.port or 8883} (is LAN Live / Developer Mode reachable?)"
        if result_box["rc"] == 0:
            return True, "Authenticated with Bambu Lab MQTT over TLS 8883."
        return False, f"Bambu MQTT rejected credentials (code {result_box['rc']} — verify LAN Access Code)."

    async def pause(self) -> tuple[bool, str]:
        if self._hub_matches_printer():
            return await self._hub._bambu_print_action("pause")
        return False, "Bambu MQTT hub session is not active for this printer."

    async def resume(self) -> tuple[bool, str]:
        if self._hub_matches_printer():
            return await self._hub._bambu_print_action("resume")
        return False, "Bambu MQTT hub session is not active for this printer."

    async def stop(self) -> tuple[bool, str]:
        if self._hub_matches_printer():
            return await self._hub._bambu_print_action("stop")
        return False, "Bambu MQTT hub session is not active for this printer."

    async def get_slots(self) -> list[dict[str, Any]]:
        if self._hub_matches_printer():
            return list((self._hub.state.get("ams_trays") or {}).values())
        return []

    async def get_camera_snapshot(self, force_refresh: bool = False) -> bytes | None:
        if self.camera_url:
            custom_snap = await self._fetch_http_snapshot(self.resolve_camera_candidates([]))
            if custom_snap:
                return custom_snap
        if not self.host or not self.access_code:
            return None
        cam_proto = self._spec.get("camera_protocol", "tls_6000")
        return await camera_broadcaster.get_snapshot(
            self.host,
            self.access_code,
            protocol=cam_proto,
            force_refresh=force_refresh,
        )
