"""PC Thin-Client Remote Server mode configuration & health probing.

Allows Windows `SpoolPilot.exe` to operate either as:
- `local`: full local FastAPI + SQLite + Bambu Cloud server (default)
- `remote`: thin native desktop client (WebView2 + Windows Tray % icon + Taskbar progress bar)
  connected to a 24/7 Raspberry Pi 3B or remote SpoolPilot server over LAN / Tailscale
  WITHOUT spawning a second local backend or duplicate Bambu Cloud connection.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

DESKTOP_MODE_FILENAME = "desktop_mode.json"


def normalize_remote_url(raw: str | None) -> str:
    txt = str(raw or "").strip().rstrip("/")
    if not txt:
        return ""
    if "://" not in txt:
        txt = f"http://{txt}"
    try:
        parsed = urlparse(txt)
        port = parsed.port  # urllib validates numeric range lazily
    except ValueError:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.hostname or port == 0 or any(c.isspace() for c in parsed.hostname):
        return ""
    # Reconstruct clean origin (strip path/query/credentials)
    port_part = f":{port}" if port else ""
    host = parsed.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"{parsed.scheme}://{host}{port_part}"


def get_desktop_mode_path(data_dir: Path) -> Path:
    return Path(data_dir) / DESKTOP_MODE_FILENAME


def load_desktop_mode_config(data_dir: Path) -> dict[str, str]:
    defaults = {
        "mode": "local",
        "remote_url": "",
        "tailscale_url": "",
        "pair_token": "",
    }
    p = get_desktop_mode_path(data_dir)
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                mode = "remote" if str(raw.get("mode") or "").strip().lower() == "remote" else "local"
                remote_url = normalize_remote_url(raw.get("remote_url"))
                tailscale_url = normalize_remote_url(raw.get("tailscale_url"))
                if tailscale_url == remote_url:
                    tailscale_url = ""
                pair_token = str(raw.get("pair_token") or "").strip()
                if mode == "remote" and not (remote_url or tailscale_url):
                    mode = "local"
                defaults = {
                    "mode": mode,
                    "remote_url": remote_url,
                    "tailscale_url": tailscale_url,
                    "pair_token": pair_token,
                }
        except Exception:
            pass

    # Optional environment override (e.g., shortcut or CI testing)
    env_remote = normalize_remote_url(os.environ.get("SPOOLPILOT_REMOTE_URL"))
    if env_remote:
        defaults["mode"] = "remote"
        defaults["remote_url"] = env_remote
        env_tok = str(os.environ.get("SPOOLPILOT_REMOTE_TOKEN") or "").strip()
        if env_tok:
            defaults["pair_token"] = env_tok

    return defaults


def save_desktop_mode_config(
    data_dir: Path,
    *,
    mode: str,
    remote_url: str = "",
    tailscale_url: str = "",
    pair_token: str = "",
) -> dict[str, str]:
    clean_remote = normalize_remote_url(remote_url)
    clean_ts = normalize_remote_url(tailscale_url)
    if clean_ts == clean_remote:
        clean_ts = ""
    clean_tok = str(pair_token or "").strip()
    clean_mode = "remote" if str(mode or "").strip().lower() == "remote" else "local"
    if clean_mode == "remote" and not (clean_remote or clean_ts):
        raise ValueError("Remote Client mode requires a valid http(s):// server URL.")

    cfg = {
        "mode": clean_mode,
        "remote_url": clean_remote,
        "tailscale_url": clean_ts,
        "pair_token": clean_tok,
    }
    p = get_desktop_mode_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    return cfg


def probe_remote_server(url: str, pair_token: str = "", timeout_s: float = 3.5) -> dict[str, Any]:
    clean_url = normalize_remote_url(url)
    if not clean_url:
        return {"ok": False, "url": "", "error": "Invalid server URL (expected http://IP:8090)."}

    headers: dict[str, str] = {"Accept": "application/json"}
    if str(pair_token or "").strip():
        headers["Authorization"] = f"Bearer {str(pair_token).strip()}"

    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
            r_health = client.get(f"{clean_url}/api/health", headers=headers)
            if r_health.status_code != 200:
                return {
                    "ok": False,
                    "url": clean_url,
                    "error": f"Server returned HTTP {r_health.status_code} on /api/health",
                }
            health = r_health.json() if r_health.content else {}
            if not isinstance(health, dict) or not health.get("ok"):
                return {
                    "ok": False,
                    "url": clean_url,
                    "error": "Endpoint responded, but is not a valid SpoolPilot server.",
                }

            if health.get("pairing_required"):
                return {"ok": False, "url": clean_url, "error": "Raspberry Pi pairing key required. / Podaj klucz parowania Raspberry Pi."}

            sys_info: dict[str, Any] = {}
            try:
                r_sys = client.get(f"{clean_url}/api/system/info", headers=headers)
                if r_sys.status_code == 200:
                    j = r_sys.json()
                    if isinstance(j, dict):
                        sys_info = j
            except Exception:
                pass

            return {
                "ok": True,
                "url": clean_url,
                "title": str(health.get("title") or "SpoolPilot"),
                "version": str(health.get("version") or sys_info.get("version") or ""),
                "raspberry_pi_model": sys_info.get("raspberry_pi_model"),
                "headless": bool(sys_info.get("headless")),
                "os": sys_info.get("os"),
                "memory": sys_info.get("memory"),
                "db_quick_check": (sys_info.get("database") or {}).get("quick_check"),
            }
    except Exception as exc:
        return {
            "ok": False,
            "url": clean_url,
            "error": f"Cannot reach {clean_url} ({type(exc).__name__}: {exc})",
        }


def resolve_reachable_remote_url(
    remote_url: str,
    tailscale_url: str = "",
    pair_token: str = "",
    timeout_s: float = 2.5,
) -> tuple[str, str]:
    """Return `(active_url, route)` trying LAN URL first, then Tailscale URL."""
    lan = normalize_remote_url(remote_url)
    ts = normalize_remote_url(tailscale_url)
    if lan:
        res_lan = probe_remote_server(lan, pair_token=pair_token, timeout_s=timeout_s)
        if res_lan.get("ok"):
            return lan, "lan"
    if ts and ts != lan:
        res_ts = probe_remote_server(ts, pair_token=pair_token, timeout_s=timeout_s)
        if res_ts.get("ok"):
            return ts, "tailscale"
    return (lan or ts), "offline_fallback"
