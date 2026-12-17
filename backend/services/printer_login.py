"""Refresh a stale Bambu LAN code for a single paired local printer."""
from __future__ import annotations

import asyncio
from ipaddress import ip_address, ip_network
import re

from .. import bambu_cloud, db
from . import lan_ftps


def _local(address):
    host, _ = lan_ftps.parse_host_and_ftps_port(address)
    try:
        ip = ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or any(ip in ip_network(block) for block in (
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))


async def _read(profile):
    conn = await db.get_db()
    try:
        row = await (await conn.execute(
            "SELECT * FROM printers WHERE id=? AND is_active=1 AND COALESCE(lan_only,0)=0 "
            "AND COALESCE(driver_type,'bambu')='bambu'", (profile["id"],))).fetchone()
        if row is None or any(row[k]!=profile[k] for k in ("ip_address","serial_number","access_code")):
            return None
        if str(await db.get_setting(conn,"cloud_sync_enabled","true")).lower()!="true":
            return None
        token = await db.get_setting(conn,"bambu_cloud_token")
        region = await db.get_setting(conn,"bambu_cloud_region","global") or "global"
        return (token,region) if token else None
    finally:
        await conn.close()


async def refresh(profile, active):
    """Never try other devices, change the address, or persist an untested replacement."""
    serial = str(profile["serial_number"] or "").strip().upper()
    address = profile["ip_address"]
    if not serial or profile["lan_only"] or not _local(address) or not active():
        return False
    auth = await _read(profile)
    if not auth:
        return False
    try:
        devices = await asyncio.wait_for(bambu_cloud.get_bound_devices(*auth),timeout=6)
        matches = [d for d in devices if str(d.get("dev_id") or "").strip().upper()==serial]
        if len(matches)!=1:
            return False
        code = str(matches[0].get("dev_access_code") or "").strip()
        if not re.fullmatch(r"[a-zA-Z0-9]{8}",code) or code==str(profile["access_code"] or "").strip():
            return False
        if not active() or await _read(profile)!=auth:
            return False
        ok = await asyncio.to_thread(lan_ftps.check_login, address, code)
        if not ok or not active() or await _read(profile)!=auth:
            return False
    except Exception:
        return False
    conn = await db.get_db()
    try:
        if not active():
            return False
        result = await conn.execute(
            "UPDATE printers SET access_code=?,updated_at=datetime('now') WHERE id=? AND is_active=1 "
            "AND COALESCE(lan_only,0)=0 AND serial_number=? AND ip_address=? AND access_code IS ?",
            (code,profile["id"],profile["serial_number"],address,profile["access_code"]))
        await conn.commit()
        return result.rowcount==1
    finally:
        await conn.close()
