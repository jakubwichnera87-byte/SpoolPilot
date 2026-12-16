"""Opt-in Raspberry Pi service. The browser uses a session cookie, clients use pairing."""
from __future__ import annotations

import hashlib
import hmac
import os
import platform
import shutil
import time

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from .db import get_data_dir, get_db_path

START = time.monotonic()
COOKIE = "spoolpilot_pi"


def enabled() -> bool:
    return os.getenv("SPOOLPILOT_PI") == "1"


def status() -> dict:
    usage = shutil.disk_usage(get_data_dir())
    db = get_db_path()
    return {
        "architecture": platform.machine(),
        "uptime_seconds": int(time.monotonic() - START),
        "free_mib": usage.free // 1048576,
        "database_kib": db.stat().st_size // 1024 if db.exists() else 0,
    }


def session_proof(token: str) -> str:
    return hmac.new(token.encode(), b"spoolpilot-pi-browser-v1", hashlib.sha256).hexdigest()


def valid_cookie(request: Request, token: str) -> bool:
    if not enabled() or not token:
        return False
    origin = request.headers.get("origin", "")
    if origin and origin not in ("http://" + request.headers.get("host", ""), "https://" + request.headers.get("host", "")):
        return False
    proof = request.cookies.get(COOKIE, "")
    return bool(proof) and hmac.compare_digest(session_proof(token).encode(), proof.encode())


def sign_in_page() -> HTMLResponse:
    return HTMLResponse("""<!doctype html><html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SpoolPilot · Raspberry Pi</title>
<style>body{margin:0;min-height:100dvh;background:#101419;color:#f6f7fa;display:grid;place-items:center;
font:16px/1.5 system-ui,sans-serif}main{width:min(88%,25rem);margin:2rem auto}b{color:#bbf253}
h1{font-size:1.55rem}p{color:#afb9c6}input,button{box-sizing:border-box;font:inherit;width:100%;
border:1px solid #434c53;background:#1a2028;color:inherit;padding:.75rem;border-radius:.75rem;margin:.5rem 0}
button{color:#111820;background:#baf251;font-weight:650;cursor:pointer}code{color:#f6f7fa;overflow-wrap:anywhere}
[role=alert]{color:#ffb481}</style></head>
<body><main><b>SpoolPilot · Raspberry Pi</b><h1>Połącz z serwerem</h1>
<p>Na Raspberry Pi otwórz katalog aplikacji i uruchom <code>python3 scripts/pi_control.py pair</code>.
Wklej klucz wyświetlony w terminalu.</p>
<form id="gate" method="post"><label>Klucz parowania<input id="key" type="password" maxlength="256" required
autocomplete="current-password"></label><button>Połącz</button><div role="alert"></div></form></main>
<script>
const form = document.querySelector('form');
async function enter(key) {
  const err = form.querySelector('[role=alert]');
  err.textContent = '';
  try {
    const resp = await fetch('/pi/session', {method:'POST', headers:{Authorization:'Bearer '+key.trim()}});
    if (resp.ok) { location.replace('/'); return; }
    err.textContent = 'Sprawdź klucz parowania.';
  } catch {err.textContent = 'Serwer jest niedostępny.';}
}
form.onsubmit = e => {e.preventDefault();enter(document.getElementById('key').value)};
async function desktop(){
  const api=window.pywebview?.api;
  if (!api?.get_desktop_mode) return;
  const cfg=await api.get_desktop_mode();
  if (cfg?.mode==='remote' && cfg.pair_token && [cfg.remote_url,cfg.tailscale_url].includes(location.origin)) {
    await enter(cfg.pair_token);
  }
}
window.addEventListener('pywebviewready', desktop, {once:true});
if (window.pywebview?.api) desktop();
</script></body></html>""", headers={"Cache-Control":"no-store", "X-Frame-Options":"DENY",
                                      "Referrer-Policy":"no-referrer"})


def signed_in(request: Request, token: str) -> JSONResponse:
    res = JSONResponse({"ok": True}, headers={"Cache-Control":"no-store"})
    res.set_cookie(COOKIE, session_proof(token), httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return res
