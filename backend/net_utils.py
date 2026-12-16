"""Network, currency conversion, and QR pairing helpers for SpoolPilot."""

from __future__ import annotations

import base64
import html
import io
import ipaddress
import json
import math
import socket
import subprocess
from typing import Any
from urllib.parse import urlencode

import qrcode


def get_local_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127.") and not ip.startswith("100."):
                return ip
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            cand = str(info[4][0])
            if cand.startswith(("192.168.", "10.", "172.")):
                return cand
    except Exception:
        pass
    return "127.0.0.1"


FX_RATES_FROM_PLN: dict[str, float] = {
    "PLN": 1.0,
    "EUR": 0.2326,
    "USD": 0.25,
    "GBP": 0.196,
    "CZK": 5.85,
}


def convert_pln(amount_pln: float, currency: str = "PLN") -> float:
    cur = str(currency or "PLN").strip().upper() or "PLN"
    rate = FX_RATES_FROM_PLN.get(cur, 1.0)
    try:
        val = float(amount_pln or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(val):
        return 0.0
    return round(val * rate, 2)


def _is_tailscale_ipv4(cand: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(cand.strip())
        return ip in ipaddress.IPv4Network("100.64.0.0/10")
    except ValueError:
        return False


_TAILSCALE_CACHE_TS: float = 0.0
_TAILSCALE_CACHE_VAL: str = ""


def get_tailscale_ip() -> str:
    """Detects an active Tailscale VPN IPv4 address (100.64.0.0/10) on the host if present (60s TTL cache)."""
    global _TAILSCALE_CACHE_TS, _TAILSCALE_CACHE_VAL
    import time as _time
    now = _time.monotonic()
    if _TAILSCALE_CACHE_TS > 0.0 and (now - _TAILSCALE_CACHE_TS) < 60.0:
        return _TAILSCALE_CACHE_VAL
    found = ""
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            cand = str(info[4][0])
            if _is_tailscale_ipv4(cand):
                found = cand
                break
    except Exception:
        pass
    if not found:
        try:
            res = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=3)
            if res.returncode == 0 and res.stdout:
                for line in res.stdout.splitlines():
                    cand = line.strip()
                    if cand and _is_tailscale_ipv4(cand):
                        found = cand
                        break
        except Exception:
            pass
    _TAILSCALE_CACHE_TS = now
    _TAILSCALE_CACHE_VAL = found
    return found


def make_qr_png_bytes(url: str) -> bytes:
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=6, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_qr_data_uri(url: str) -> str:
    return "data:image/png;base64," + base64.b64encode(make_qr_png_bytes(url)).decode("ascii")


def render_mobile_pair_landing_page(
    lan_url: str,
    tailscale_url: str,
    pair_token: str,
    printer_name: str = "3D Printer",
    spools_count: int = 0,
    lang: str = "en",
    apk_url: str = "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest",
    test_build: bool = False,
) -> str:
    """Renders the 1-tap Mobile QR Pairing landing page when scanned with Android's system camera."""
    is_pl = str(lang or "en").strip().lower().startswith("pl")
    qs = urlencode({"lan": lan_url, "ts": tailscale_url or "", "t": pair_token})
    deep_link = f"spoolpilot://pair?{qs}"
    package = "app.bambuspool.test" if test_build else "app.bambuspool"
    intent_link = f"intent://pair?{qs}#Intent;scheme=spoolpilot;package={package};end"
    # Both APKs register the same custom scheme. On TEST use an explicit
    # Android intent so the stable app cannot intercept the pairing attempt.
    if test_build:
        deep_link = intent_link

    esc_pr = html.escape(printer_name or "SpoolPilot PC", quote=True)
    esc_lan = html.escape(lan_url, quote=True)
    esc_ts = html.escape(tailscale_url, quote=True) if tailscale_url else ""

    hdr = "📱 Parowanie SpoolPilot Android z PC" if is_pl else "📱 Pair SpoolPilot Android with PC"
    sub = (
        f"Wykryto serwer PC: <strong>{esc_pr}</strong> • Szpule w magazynie: <strong>{spools_count}</strong>"
        if is_pl
        else f"PC Server detected: <strong>{esc_pr}</strong> • Spools in inventory: <strong>{spools_count}</strong>"
    )
    btn_pair = "⚡ Połącz automatycznie w aplikacji SpoolPilot" if is_pl else "⚡ Connect Automatically in SpoolPilot App"
    if test_build:
        btn_pair = "Otwórz SpoolPilot TEST" if is_pl else "Open SpoolPilot TEST"
    btn_apk = (
        "📥 Pobierz SpoolPilot APK (GitHub Releases)"
        if is_pl
        else "📥 Download SpoolPilot APK (GitHub Releases)"
    )
    hint = (
        "Jeśli aplikacja SpoolPilot jest już zainstalowana na telefonie, otworzy się automatycznie i pobierze pełną konfigurację drukarek, szpul oraz sieci."
        if is_pl
        else "If SpoolPilot is installed on your phone, it will open automatically and import your printers, spools, and network settings."
    )

    ts_line = f"<div style='margin-top:4px;color:#c4b5fd'>🛡️ Tailscale VPN: <code>{esc_ts}</code></div>" if esc_ts else ""

    return f"""<!DOCTYPE html>
<html lang="{'pl' if is_pl else 'en'}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>SpoolPilot — QR Pairing</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; background: #090d14; color: #f8fafc; padding: 20px; max-width: 460px; margin: 0 auto; }}
  .card {{ background: #131b26; border: 1.5px solid rgba(0,174,66,0.55); border-radius: 20px; padding: 22px; text-align: center; box-shadow: 0 18px 40px rgba(0,0,0,0.45); }}
  .logo {{ width: 64px; height: 64px; border-radius: 18px; background: rgba(0,174,66,0.18); border: 2px solid #00ae42; display: flex; align-items: center; justify-content: center; font-size: 30px; margin: 0 auto 12px; }}
  h1 {{ font-size: 1.2rem; margin: 0 0 8px; }}
  .muted {{ color: #94a3b8; font-size: 0.86rem; line-height: 1.45; }}
  .net-box {{ background: #0c1118; border: 1px solid #1e293b; border-radius: 12px; padding: 10px 12px; margin: 14px 0; font-size: 0.8rem; color: #86efac; word-break: break-all; }}
  .btn {{ display: block; width: 100%; box-sizing: border-box; text-decoration: none; padding: 14px 16px; margin-top: 10px; border-radius: 12px; font-weight: 800; font-size: 0.95rem; cursor: pointer; border: 1px solid #2a3a50; background: #1a2433; color: #f8fafc; }}
  .btn-p {{ background: #00ae42; border-color: #00c84d; color: #05130a; }}
</style>
</head>
<body>
  <div class="card">
    <div class="logo">🟢</div>
    <h1>{hdr}</h1>
    <div class="muted">{sub}</div>
    <div class="net-box">
      🏠 Wi-Fi LAN: <code>{esc_lan}</code>
      {ts_line}
    </div>
    <a id="btn-deep" class="btn btn-p" href="{html.escape(deep_link, quote=True)}">{btn_pair}</a>
    <a class="btn" href="{html.escape(apk_url, quote=True)}" target="_blank" rel="noopener noreferrer">{btn_apk}</a>
    <p class="muted" style="margin-top:14px;font-size:0.78rem">{hint}</p>
  </div>
<script>
  setTimeout(function() {{
    window.location.href = {json.dumps(deep_link)};
  }}, 250);
  document.getElementById('btn-deep').addEventListener('click', function() {{
    if (this.href.startsWith("intent:")) return;
    setTimeout(function() {{
      window.location.href = {json.dumps(intent_link)};
    }}, 600);
  }});
</script>
</body>
</html>"""
