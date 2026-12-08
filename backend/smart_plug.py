"""Wi-Fi Smart Plug integration (TP-Link Tapo/Kasa, Shelly, Tasmota/Nous, Tuya, Webhook)
with Live Power Metering (W / V / kWh) and Safe Night Auto-Off after Nozzle & PEI Bed Cooldown!
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from .db import get_all_settings, get_db, set_setting
from .notifier import emit_notification

logger = logging.getLogger(__name__)


def _validate_and_format_plug_url(raw_ip: str) -> str:
    """Validate smart plug IP/URL: bracket bare IPv6 and reject loopback/link-local/unspecified SSRF targets."""
    s = (raw_ip or "").strip().rstrip("/")
    if not s:
        raise ValueError("Smart plug IP address is missing")
    if s.lower().startswith(("http://", "https://")):
        url = s
    else:
        # Bracket bare IPv6 literal (e.g. "fd00::10" -> "[fd00::10]")
        host_cand = s
        if ":" in host_cand and not host_cand.startswith("["):
            try:
                ipaddress.ip_address(host_cand)
                host_cand = f"[{host_cand}]"
            except ValueError:
                pass
        url = f"http://{host_cand}"
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Invalid smart plug URL: {raw_ip}")
    host_low = parsed.hostname.strip().lower().rstrip(".")
    if host_low in ("localhost", "localhost.localdomain") or host_low.endswith(".localhost"):
        raise ValueError("Smart plug loopback host is not allowed")
    try:
        ip_obj = ipaddress.ip_address(host_low)
        if ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
            raise ValueError(f"Smart plug target IP is not allowed: {host_low}")
    except ValueError as exc:
        if "not allowed" in str(exc):
            raise
    return url


class SmartPlugManager:
    def __init__(self) -> None:
        self.state: dict[str, Any] = {
            "enabled": False,
            "plug_type": "shelly",
            "ip": "",
            "reachable": False,
            "is_on": None,
            "power_watts": 0.0,
            "voltage_v": 0.0,
            "today_kwh": 0.0,
            "auto_off_armed": False,
            "auto_off_status_pl": "Wyłączony",
            "countdown_sec": None,
            "last_error": None,
        }
        self._auto_off_armed: bool = False
        self._awaiting_cooldown: bool = False
        self._saw_active_print: bool = False
        self._cooldown_reached_mono: float | None = None
        self._auto_off_locks: dict[int, asyncio.Lock] = {}

    def _get_auto_off_lock(self) -> asyncio.Lock:
        lid = id(asyncio.get_running_loop())
        lock = self._auto_off_locks.get(lid)
        if lock is None:
            lock = asyncio.Lock()
            self._auto_off_locks[lid] = lock
        return lock

    async def set_auto_off_armed(self, armed: bool) -> dict[str, Any]:
        self._auto_off_armed = armed
        if not armed:
            self._awaiting_cooldown = False
            self._saw_active_print = False
        else:
            # Do not immediately cut power on a pre-existing cold FINISH state when arming
            self._awaiting_cooldown = False
            self._saw_active_print = False
        self._cooldown_reached_mono = None
        conn = await get_db()
        try:
            await set_setting(conn, "smart_plug_auto_off_night", "true" if armed else "false")
            await conn.commit()
        finally:
            await conn.close()
        self.state["auto_off_armed"] = armed
        self.state["auto_off_status_pl"] = (
            "🌙 Uzbrojony: wyłączy zasilanie po wydruku, gdy dysza < 50°C i stół ≤ 35°C"
            if armed
            else "Wyłączony"
        )
        return self.state

    async def poll_status(self) -> dict[str, Any]:
        conn = await get_db()
        try:
            settings = await get_all_settings(conn)
        finally:
            await conn.close()

        enabled = (settings.get("smart_plug_enabled") or "false").lower() == "true"
        ptype = (settings.get("smart_plug_type") or "shelly").strip().lower()
        ip = (settings.get("smart_plug_ip") or "").strip()
        self._auto_off_armed = (settings.get("smart_plug_auto_off_night") or "false").lower() == "true"
        try:
            off_noz = float(settings.get("smart_plug_off_nozzle_c") or 50.0)
            if not (20.0 <= off_noz <= 120.0):
                off_noz = 50.0
        except (ValueError, TypeError):
            off_noz = 50.0

        self.state["enabled"] = enabled
        self.state["plug_type"] = ptype
        self.state["ip"] = ip
        self.state["auto_off_armed"] = self._auto_off_armed
        self.state["off_nozzle_c"] = off_noz

        if not enabled or not ip:
            self.state["reachable"] = False
            return self.state

        try:
            if ptype == "shelly":
                info = await self._poll_shelly(ip)
            elif ptype in ("tapo", "kasa"):
                info = await self._poll_kasa_tapo(
                    ip,
                    settings.get("smart_plug_user") or "",
                    settings.get("smart_plug_password") or "",
                )
            elif ptype == "tasmota":
                info = await self._poll_tasmota(ip)
            elif ptype == "tuya":
                info = await asyncio.get_running_loop().run_in_executor(
                    None,
                    self._poll_tuya_sync,
                    ip,
                    settings.get("smart_plug_device_id") or "",
                    settings.get("smart_plug_local_key") or "",
                )
            elif ptype == "webhook":
                info = {
                    "reachable": True,
                    "is_on": True if self.state.get("is_on") is None else bool(self.state.get("is_on")),
                    "power_watts": float(self.state.get("power_watts") or 0.0),
                    "voltage_v": float(self.state.get("voltage_v") or 230.0),
                    "today_kwh": float(self.state.get("today_kwh") or 0.0),
                }
            else:
                info = {"reachable": True, "is_on": True, "power_watts": 0.0, "voltage_v": 230.0, "today_kwh": 0.0}

            self.state.update(info)
            self.state["last_error"] = None
        except Exception as exc:
            self.state["reachable"] = False
            self.state["last_error"] = str(exc)
        return self.state

    async def switch_power(self, turn_on: bool) -> dict[str, Any]:
        conn = await get_db()
        try:
            settings = await get_all_settings(conn)
        finally:
            await conn.close()

        ptype = (settings.get("smart_plug_type") or "shelly").strip().lower()
        ip = (settings.get("smart_plug_ip") or "").strip()
        if not ip:
            return {"ok": False, "error": "Smart plug IP address is missing"}

        def _plug_http_base(raw_ip: str) -> str:
            return _validate_and_format_plug_url(raw_ip)

        try:
            if ptype == "shelly":
                base = _plug_http_base(ip)
                async with httpx.AsyncClient(timeout=8.0) as client:
                    # Try Gen2/Gen3 RPC first, fallback to Gen1 /relay/0
                    r = await client.get(f"{base}/rpc/Switch.Set", params={"id": 0, "on": str(turn_on).lower()})
                    if r.status_code != 200:
                        r2 = await client.get(f"{base}/relay/0", params={"turn": "on" if turn_on else "off"})
                        r2.raise_for_status()
            elif ptype in ("tapo", "kasa"):
                from kasa import Credentials, Discover

                user = (settings.get("smart_plug_user") or "").strip()
                pw = settings.get("smart_plug_password") or ""
                creds = Credentials(user, pw) if user else None
                dev = await Discover.discover_single(ip, credentials=creds, timeout=8)
                if dev is None:
                    raise RuntimeError("Kasa/Tapo plug did not respond")
                try:
                    await dev.update()
                    if turn_on:
                        await dev.turn_on()
                    else:
                        await dev.turn_off()
                finally:
                    try:
                        await dev.disconnect()
                    except Exception:
                        pass
            elif ptype == "tasmota":
                base = _plug_http_base(ip)
                async with httpx.AsyncClient(timeout=8.0) as client:
                    r = await client.get(f"{base}/cm", params={"cmnd": f"Power {'On' if turn_on else 'Off'}"})
                    r.raise_for_status()
            elif ptype == "tuya":
                def _tuya_sw() -> None:
                    import tinytuya
                    d = tinytuya.OutletDevice(
                        settings.get("smart_plug_device_id") or "",
                        ip,
                        settings.get("smart_plug_local_key") or "",
                    )
                    d.set_version(3.3)
                    d.set_socketTimeout(4)
                    d.set_socketRetryLimit(1)
                    try:
                        res = d.turn_on() if turn_on else d.turn_off()
                    finally:
                        try:
                            d.close()
                        except Exception:
                            pass
                    if not isinstance(res, dict) or res.get("Error") or res.get("Err"):
                        err_msg = (res.get("Error") if isinstance(res, dict) else None) or "Tuya command failed"
                        raise RuntimeError(str(err_msg))

                await asyncio.get_running_loop().run_in_executor(None, _tuya_sw)
            elif ptype == "webhook":
                url = _validate_and_format_plug_url(ip)
                async with httpx.AsyncClient(timeout=8.0) as client:
                    r = await client.post(url, json={"state": "on" if turn_on else "off"})
                    r.raise_for_status()
            else:
                return {"ok": False, "error": f"Unsupported smart plug type: {ptype}"}

            self.state["is_on"] = turn_on
            if not turn_on:
                self.state["power_watts"] = 0.0
            return {"ok": True, "is_on": turn_on}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def check_night_auto_off(self, hub: Any, print_just_finished: bool = False) -> None:
        """Wait after print finish until nozzle < 50C AND bed <= target_c, hold 60s grace, then cut power!"""
        lock = self._get_auto_off_lock()
        if lock.locked() and not print_just_finished:
            return
        async with lock:
            await self._check_night_auto_off_locked(hub, print_just_finished=print_just_finished)

    async def _check_night_auto_off_locked(self, hub: Any, print_just_finished: bool = False) -> None:
        if not self._auto_off_armed or not self.state.get("enabled"):
            self._awaiting_cooldown = False
            self._saw_active_print = False
            self.state["countdown_sec"] = None
            return

        gstate = (hub.state.get("gcode_state") or "").upper()
        if gstate in ("RUNNING", "PREPARE", "PAUSE"):
            self._saw_active_print = True
            self._awaiting_cooldown = False
            self._cooldown_reached_mono = None
            self.state["countdown_sec"] = None
            self.state["auto_off_status_pl"] = "🌙 Drukowanie trwa — wyłączę gniazdko po zakończeniu i ostygnięciu"
            return

        if print_just_finished or (gstate == "FINISH" and self._saw_active_print):
            self._awaiting_cooldown = True

        if not self._awaiting_cooldown and self._cooldown_reached_mono is None:
            return

        # Hardware safety: NEVER cut AC power if printer telemetry is disconnected or nozzle sensor reads <= 5°C
        # (uninitialized / failed thermistor), otherwise cutting power while hot causes heat-creep jams!
        is_online = bool(
            hub.state.get("printer_online")
            or hub.state.get("connected")
            or hub.state.get("lan_connected")
            or hub.state.get("cloud_mqtt_connected")
        )
        import math
        nozzle_c = float(hub.state.get("nozzle_temp") or 0.0)
        nozzle_2_c = float(hub.state.get("nozzle_2_temp") or 0.0)
        bed_c = float(hub.state.get("bed_temp") or 0.0)
        if not (math.isfinite(nozzle_c) and math.isfinite(nozzle_2_c) and math.isfinite(bed_c)):
            self._cooldown_reached_mono = None
            self.state["countdown_sec"] = None
            self.state["auto_off_status_pl"] = "⚠️ Oczekiwanie na ważną telemetrię temperatury drukarki przed wyłączeniem…"
            return
        eff_nozzle_c = max(nozzle_c, nozzle_2_c)
        if not is_online or gstate == "OFFLINE" or eff_nozzle_c <= 5.0:
            self._cooldown_reached_mono = None
            self.state["countdown_sec"] = None
            self.state["auto_off_status_pl"] = "⚠️ Oczekiwanie na ważną telemetrię temperatury drukarki przed wyłączeniem…"
            return

        target_noz_c = float(self.state.get("off_nozzle_c") or 50.0)
        target_bed_c = float(hub.state.get("bed_cooldown_target") or 35.0)

        if eff_nozzle_c > target_noz_c or bed_c > target_bed_c:
            self._cooldown_reached_mono = None
            self.state["countdown_sec"] = None
            self.state["auto_off_status_pl"] = (
                f"🌙 Czekam na ostygnięcie przed odcięciem prądu (Dysza {eff_nozzle_c:.0f}°C→<{target_noz_c:.0f}°C, Stół {bed_c:.0f}°C→≤{target_bed_c:.0f}°C)"
            )
            return

        # Both nozzle(s) and bed are safely cool! Start 60s grace countdown
        if self._cooldown_reached_mono is None:
            self._cooldown_reached_mono = time.monotonic()

        elapsed = time.monotonic() - self._cooldown_reached_mono
        rem = max(0, int(60 - elapsed))
        self.state["countdown_sec"] = rem
        self.state["auto_off_status_pl"] = f"🔌 Drukarka ostygła! Wyłączenie zasilania za {rem} s…"

        if rem <= 0:
            self.state["countdown_sec"] = None
            sw = await self.switch_power(False)
            if sw.get("ok"):
                self._auto_off_armed = False
                self._awaiting_cooldown = False
                self._saw_active_print = False
                self._cooldown_reached_mono = None
                await self.set_auto_off_armed(False)
                prefs = getattr(hub, "_notif_prefs", None) or {}
                is_pl = str(prefs.get("language") or "en").strip().lower() == "pl"
                await emit_notification(
                    category="system",
                    severity="success",
                    title="🌙 Auto-Off: Wyłączono zasilanie drukarki!" if is_pl else "🌙 Auto-Off: printer power switched off",
                    body=(
                        f"Dysza ({eff_nozzle_c:.1f}°C) i stół PEI ({bed_c:.1f}°C) bezpiecznie ostygły — odcięto smart-gniazdko."
                        if is_pl
                        else f"Nozzle ({eff_nozzle_c:.1f}°C) and bed ({bed_c:.1f}°C) cooled down safely — the smart plug was switched off."
                    ),
                    broadcast_ws_cb=hub.broadcast_raw,
                )
            else:
                # Keep armed so transient Wi-Fi blip retries on next cycle after a brief backoff
                self._cooldown_reached_mono = time.monotonic() - 45.0
                self.state["auto_off_status_pl"] = f"⚠️ Nie udało się wyłączyć gniazdka ({sw.get('error') or 'błąd sieci'}) — ponowię próbę…"

    # --- Protocol Pollers ---

    @staticmethod
    def _http_base(ip: str) -> str:
        return _validate_and_format_plug_url(ip)

    async def _poll_shelly(self, ip: str) -> dict[str, Any]:
        base = self._http_base(ip)
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{base}/rpc/Switch.GetStatus?id=0")
            if r.status_code == 200:
                d = r.json()
                wh = float((d.get("aenergy") or {}).get("total") or 0.0)
                return {
                    "reachable": True,
                    "is_on": bool(d.get("output")),
                    "power_watts": round(float(d.get("apower") or 0.0), 1),
                    "voltage_v": round(float(d.get("voltage") or 230.0), 1),
                    "today_kwh": round(wh / 1000.0, 3),
                }
            r1 = await client.get(f"{base}/status")
            r1.raise_for_status()
            d1 = r1.json()
            meter = (d1.get("meters") or [{}])[0]
            relay = (d1.get("relays") or [{}])[0]
            return {
                "reachable": True,
                "is_on": bool(relay.get("ison")),
                "power_watts": round(float(meter.get("power") or 0.0), 1),
                "voltage_v": 230.0,
                "today_kwh": round(float(meter.get("total") or 0.0) / 60000.0, 3),
            }

    async def _poll_kasa_tapo(self, ip: str, user: str, password: str) -> dict[str, Any]:
        from kasa import Credentials, Discover, Module

        creds = Credentials(user, password) if user else None
        dev = await Discover.discover_single(ip, credentials=creds, timeout=6)
        try:
            await dev.update()
            watts = 0.0
            voltage = 230.0
            today_kwh = 0.0
            energy_mod = dev.modules.get(Module.Energy)
            if energy_mod is not None:
                watts = float(getattr(energy_mod, "current_consumption", 0.0) or 0.0)
                voltage = float(getattr(energy_mod, "voltage", 230.0) or 230.0)
                today_kwh = float(getattr(energy_mod, "consumption_today", 0.0) or 0.0)
            return {
                "reachable": True,
                "is_on": bool(dev.is_on),
                "power_watts": round(watts, 1),
                "voltage_v": round(voltage, 1),
                "today_kwh": round(today_kwh, 3),
            }
        finally:
            await dev.disconnect()

    async def _poll_tasmota(self, ip: str) -> dict[str, Any]:
        base = self._http_base(ip)
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{base}/cm", params={"cmnd": "Status 0"})
            r.raise_for_status()
            d = r.json()
            sts = d.get("StatusSTS") or {}
            en = (d.get("StatusSNS") or {}).get("ENERGY") or {}
            raw_pwr = sts.get("POWER")
            if raw_pwr is None:
                raw_pwr = sts.get("POWER1")
            if raw_pwr is None:
                is_on_val: bool | None = None
            else:
                is_on_val = str(raw_pwr).strip().upper() in ("ON", "1", "TRUE")
            return {
                "reachable": True,
                "is_on": is_on_val,
                "power_watts": round(float(en.get("Power") or 0.0), 1),
                "voltage_v": round(float(en.get("Voltage") or 230.0), 1),
                "today_kwh": round(float(en.get("Today") or 0.0), 3),
            }

    def _poll_tuya_sync(self, ip: str, dev_id: str, local_key: str) -> dict[str, Any]:
        import tinytuya

        d = tinytuya.OutletDevice(dev_id, ip, local_key)
        d.set_version(3.3)
        d.set_socketTimeout(4)
        st = d.status()
        if not isinstance(st, dict) or st.get("Error") or st.get("Err") or not isinstance(st.get("dps"), dict):
            err_msg = (st.get("Error") if isinstance(st, dict) else None) or "Tuya plug unreachable"
            raise RuntimeError(str(err_msg))
        dps = st["dps"]
        is_on = bool(dps.get("1", dps.get("20", True)))
        # Tuya DPS 19 ("cur_power") is always in 0.1 W units; older v3.1 plugs report power on DPS 5 (also 0.1 W on
        # most models). The previous "> 400 means deciwatts" guess turned an idle 10 W printer (raw 100) into 100 W.
        if dps.get("19") is not None:
            watts = float(dps.get("19") or 0.0) / 10.0
        else:
            raw_p = float(dps.get("5", 0.0) or 0.0)
            watts = raw_p / 10.0 if raw_p > 400 else raw_p
        return {
            "reachable": True,
            "is_on": is_on,
            "power_watts": round(watts, 1),
            "voltage_v": 230.0,
            "today_kwh": 0.0,
        }


smart_plug_manager = SmartPlugManager()
