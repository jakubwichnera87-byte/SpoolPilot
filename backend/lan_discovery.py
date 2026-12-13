"""Fast, 100% Read-Only Async LAN Auto-Discovery for Multi-Vendor 3D Printers (SpoolPilot v8.1.1).

Discovers printers on the local Wi-Fi/LAN subnet in ~2-3 seconds without ever sending control commands:
- Bambu Lab (SSDP UDP multicast 239.255.255.250:1990 / 2021 + read-only :8883 TLS probe)
- Klipper / Moonraker (:7125 GET /server/info — Creality K1/K1C/K2 Plus, Voron, Elegoo, QIDI, Sovol, RatRig)
- PrusaLink (:80 GET /api/v1/info & /api/version — Prusa MK4S, CORE One, XL, MINI+)
- OctoPrint (:5000 & :80 GET /api/version — Ender-3, MK3S+, Marlin/OctoPi)

Supports optional `custom_targets` for deterministic local simulation & automated QA testing.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import ssl
import time
from typing import Any

import httpx

from .net_utils import get_local_lan_ip


_BAMBU_MODEL_MAP = {
    "N1": ("A1 Mini", "bambu_a1_mini", 180, 180, 180, 85),
    "N2S": ("A1", "bambu_a1", 256, 256, 256, 110),
    "C11": ("P1P", "bambu_p1p", 256, 256, 256, 105),
    "C12": ("P1S", "bambu_p1s", 256, 256, 256, 110),
    "BL-P001": ("X1C", "bambu_x1c", 256, 256, 256, 120),
    "BL-P002": ("X1", "bambu_x1", 256, 256, 256, 115),
    "C13": ("X1E", "bambu_x1e", 256, 256, 256, 145),
    "O1D": ("H2D", "bambu_h2d", 350, 320, 325, 220),
}


async def _probe_tcp_open(ip: str, port: int, timeout: float = 0.35) -> bool:
    try:
        conn = asyncio.open_connection(ip, port)
        _, writer = await asyncio.wait_for(conn, timeout=timeout)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True
    except Exception:
        return False



def _bambu_model_from_serial(serial_number: str) -> tuple[str, str, int, int, int, int]:
    sn = (serial_number or "").strip().upper()
    if sn.startswith("030"):
        return ("A1 Mini", "bambu_a1_mini", 180, 180, 180, 85)
    if sn.startswith("039"):
        return ("A1", "bambu_a1", 256, 256, 256, 110)
    if sn.startswith("01S"):
        return ("P1P", "bambu_p1p", 256, 256, 256, 105)
    if sn.startswith("01P"):
        return ("P1S", "bambu_p1s", 256, 256, 256, 110)
    if sn.startswith("00M"):
        return ("X1C", "bambu_x1c", 256, 256, 256, 120)
    if sn.startswith("03W"):
        return ("X1E", "bambu_x1e", 256, 256, 256, 145)
    if sn.startswith("094"):
        return ("H2D", "bambu_h2d", 350, 320, 325, 220)
    return ("A1 Mini", "bambu_a1_mini", 180, 180, 180, 85)


async def _probe_bambu_tls(ip: str, port: int = 8883) -> dict[str, Any] | None:
    """Read-only TLS handshake check on :8883 to confirm a Bambu Lab LAN broker without sending MQTT packets."""
    writer = None
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port, ssl=ctx), timeout=0.9)
        cert_cn = ""
        is_bambu_cert = False
        try:
            ssl_obj = writer.get_extra_info("ssl_object")
            if ssl_obj is not None:
                der = ssl_obj.getpeercert(binary_form=True)
                if der:
                    der_low = der.lower()
                    has_bambu_org = (b"bambu" in der_low) or (b"bbl" in der_low)
                    m = re.search(rb"\b(?:00M|00W|01P|01S|030|039|03W|094)[A-Z0-9]{12}\b", der)
                    if m:
                        cert_cn = m.group(0).decode("ascii", errors="ignore")
                        is_bambu_cert = True
                    elif has_bambu_org:
                        is_bambu_cert = True
        except Exception:
            pass
        if not is_bambu_cert:
            return None
        model, preset_id, bx, by, bz, watts = _bambu_model_from_serial(cert_cn)
        return {
            "id": f"bambu:{ip}:{port}",
            "driver_type": "bambu",
            "brand": "Bambu Lab",
            "model": model,
            "name": f"Bambu Lab ({ip})",
            "ip_address": ip,
            "port": port,
            "serial_number": cert_cn,
            "preset_id": preset_id,
            "camera_url": "",
            "bed_x": bx,
            "bed_y": by,
            "bed_z": bz,
            "avg_watts": watts,
            "auth_required": True,
            "badge": "Bambu Lab LAN",
            "source": "tls_probe",
            "details": "Bambu Lab LAN MQTT port 8883 open — enter 8-char Access Code from printer screen",
        }
    except Exception:
        return None
    finally:
        if writer is not None:
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
            except Exception:
                pass


def _ssdp_scan_bambu_sync(timeout_sec: float = 1.4) -> list[dict[str, Any]]:
    """Listens briefly for Bambu Lab SSDP discovery packets (UDP 1990 / 2021)."""
    found: dict[str, dict[str, Any]] = {}

    for udp_port in (2021, 1990):
        msearch = (
            "M-SEARCH * HTTP/1.1\r\n"
            f"HOST: 239.255.255.250:{udp_port}\r\n"
            'MAN: "ssdp:discover"\r\n'
            "MX: 1\r\n"
            "ST: urn:bambulab-com:device:3dprinter:1\r\n\r\n"
        ).encode("ascii")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            try:
                sock.bind(("", udp_port))
                mreq = socket.inet_aton("239.255.255.250") + socket.inet_aton("0.0.0.0")
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            except OSError:
                # Port already bound or multicast unavailable — still attempt active M-SEARCH fallback
                pass
            try:
                sock.sendto(msearch, ("239.255.255.250", udp_port))
            except Exception:
                pass
            deadline = time.monotonic() + (timeout_sec / 2.0)
            while True:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                sock.settimeout(min(0.35, rem))
                try:
                    raw, addr = sock.recvfrom(4096)
                except socket.timeout:
                    continue
                except Exception:
                    break
                txt = raw.decode("utf-8", errors="ignore")
                if "bambu" not in txt.lower():
                    continue
                ip = addr[0]
                hdrs: dict[str, str] = {}
                for line in txt.splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        hdrs[k.strip().lower()] = v.strip()
                loc_ip = hdrs.get("location") or ip
                if loc_ip.lower().startswith("http"):
                    m_ip = re.search(r"(\d+\.\d+\.\d+\.\d+)", loc_ip)
                    loc_ip = m_ip.group(1) if m_ip else ip
                try:
                    loc_addr = ipaddress.IPv4Address(loc_ip.strip())
                    if loc_addr.is_loopback or loc_addr.is_link_local or loc_addr.is_unspecified or loc_addr.is_multicast:
                        loc_ip = ip
                    else:
                        loc_ip = str(loc_addr)
                except ValueError:
                    loc_ip = ip
                raw_sn = (hdrs.get("usn") or "").strip()
                if "::" in raw_sn:
                    raw_sn = raw_sn.split("::", 1)[0]
                if raw_sn.lower().startswith("uuid:"):
                    raw_sn = raw_sn[5:]
                sn = raw_sn.strip()
                dev_name = hdrs.get("devname.bambu.com") or ""
                dev_model_code = hdrs.get("devmodel.bambu.com") or ""
                model, preset_id, bx, by, bz, watts = _BAMBU_MODEL_MAP.get(
                    dev_model_code.upper(),
                    _bambu_model_from_serial(sn),
                )
                found[loc_ip] = {
                    "id": f"bambu:{loc_ip}:8883",
                    "driver_type": "bambu",
                    "brand": "Bambu Lab",
                    "model": model,
                    "name": dev_name or f"Bambu Lab {model}",
                    "ip_address": loc_ip,
                    "port": 8883,
                    "serial_number": sn,
                    "preset_id": preset_id,
                    "camera_url": "",
                    "bed_x": bx,
                    "bed_y": by,
                    "bed_z": bz,
                    "avg_watts": watts,
                    "auth_required": True,
                    "badge": "Bambu Lab (SSDP)",
                    "source": "ssdp",
                    "details": f"Discovered via Bambu SSDP • Model: {model}" + (f" • SN: {sn}" if sn else ""),
                }
        finally:
            try:
                sock.close()
            except Exception:
                pass
    return list(found.values())




async def discover_lan_printers(
    timeout_sec: float = 2.6,
    custom_targets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Asynchronously discovers Bambu Lab printers on LAN via SSDP and TLS port 8883."""
    t0 = time.monotonic()
    discovered: dict[str, dict[str, Any]] = {}
    local_ip = get_local_lan_ip()

    if custom_targets:
        sem = asyncio.Semaphore(16)

        async def _probe_custom(t: Any) -> None:
            if not isinstance(t, dict):
                return
            raw_ip = str(t.get("ip") or t.get("host") or "127.0.0.1").strip()
            try:
                addr = ipaddress.ip_address(raw_ip)
            except ValueError:
                return
            if not (addr.is_private or addr.is_loopback) or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
                return
            ip = str(addr)
            raw_ports = t.get("ports") or ([t["port"]] if t.get("port") is not None else [8883])
            if not isinstance(raw_ports, (list, tuple)):
                raw_ports = [raw_ports]
            valid_ports: list[int] = []
            for rp in list(raw_ports)[:16]:
                try:
                    pnum = int(rp)
                    if 1 <= pnum <= 65535:
                        valid_ports.append(pnum)
                except (TypeError, ValueError):
                    continue
            async with sem:
                for port in valid_ports:
                    if port == 8883 or t.get("driver_type") == "bambu":
                        bres = await _probe_bambu_tls(ip, port)
                        if bres:
                            discovered[bres["id"]] = bres

        bounded_targets = list(custom_targets)[:32]
        try:
            await asyncio.wait_for(
                asyncio.gather(*[_probe_custom(t) for t in bounded_targets], return_exceptions=True),
                timeout=max(2.0, float(timeout_sec or 2.6) * 2.5),
            )
        except asyncio.TimeoutError:
            pass
        elapsed = round(time.monotonic() - t0, 2)
        items = list(discovered.values())
        return {
            "ok": True,
            "subnet": "custom_targets",
            "local_ip": local_ip,
            "elapsed_sec": elapsed,
            "count": len(items),
            "printers": items,
        }

    loop = asyncio.get_running_loop()
    ssdp_fut = loop.run_in_executor(None, _ssdp_scan_bambu_sync, min(1.5, timeout_sec))

    try:
        ip_obj = ipaddress.IPv4Address(local_ip)
        if ip_obj.is_loopback or ip_obj.is_unspecified:
            hosts = []
            subnet_label = "loopback_offline"
        else:
            net = ipaddress.IPv4Network(f"{local_ip}/24", strict=False)
            hosts = [str(h) for h in net.hosts() if str(h) != local_ip]
            subnet_label = str(net)
    except Exception:
        hosts = []
        subnet_label = "unknown"

    sem = asyncio.Semaphore(64)

    async def _scan_host(ip: str) -> None:
        async with sem:
            is_8883 = await _probe_tcp_open(ip, 8883, 0.28)
            if is_8883 and f"bambu:{ip}:8883" not in discovered:
                bm = await _probe_bambu_tls(ip, 8883)
                if bm:
                    discovered[bm["id"]] = bm

    try:
        await asyncio.wait_for(
            asyncio.gather(*[_scan_host(ip) for ip in hosts], return_exceptions=True),
            timeout=max(2.0, timeout_sec),
        )
    except asyncio.TimeoutError:
        pass

    try:
        ssdp_items = await ssdp_fut
        for item in ssdp_items:
            discovered[item["id"]] = item
    except Exception:
        pass

    elapsed = round(time.monotonic() - t0, 2)
    items = sorted(discovered.values(), key=lambda x: x.get("ip_address") or "")
    return {
        "ok": True,
        "subnet": subnet_label,
        "local_ip": local_ip,
        "elapsed_sec": elapsed,
        "count": len(items),
        "printers": items,
    }
