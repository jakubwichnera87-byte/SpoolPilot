"""Pure-Python headless Chrome/Edge CDP harness and isolated server runners.

Uses ``chrome.exe`` (fallback ``msedge.exe``) with ``--headless=new`` and
``--remote-debugging-port=0``, driven over ``websockets`` without Playwright.
"""

from __future__ import annotations

import asyncio
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import urlparse

import httpx
from websockets.asyncio.client import connect as ws_connect

REPO_ROOT = Path(__file__).resolve().parent.parent
ANDROID_WWW_DIR = REPO_ROOT / "android" / "assets" / "www"

_CHROME_CANDIDATES = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)

_DEVTOOLS_WS_RE = re.compile(r"DevTools listening on (ws://127\.0\.0\.1:\d+/devtools/browser/[^\s]+)")

_KEY_DEFINITIONS: dict[str, tuple[str, int]] = {
    "Escape": ("Escape", 27),
    "Enter": ("Enter", 13),
    "Tab": ("Tab", 9),
    "Backspace": ("Backspace", 8),
    "ArrowDown": ("ArrowDown", 40),
    "ArrowUp": ("ArrowUp", 38),
}


def find_chrome_executable() -> Path:
    env_path = (os.environ.get("SPOOLPILOT_CHROME_PATH") or "").strip()
    if env_path and Path(env_path).is_file():
        return Path(env_path)
    for cand in _CHROME_CANDIDATES:
        if cand.is_file():
            return cand
    for name in ("chrome", "google-chrome", "msedge", "chromium"):
        resolved = shutil.which(name)
        if resolved:
            return Path(resolved)
    raise FileNotFoundError("Neither Google Chrome nor Microsoft Edge was found on this machine.")


def pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class IsolatedSpoolPilotServer:
    """Runs ``uvicorn backend.main:app`` on 127.0.0.1:<ephemeral> in an isolated temp sandbox."""

    def __init__(
        self,
        root_dir: Path | None = None,
        *,
        extra_env: dict[str, str] | None = None,
    ) -> None:
        if root_dir is None:
            self._owns_root = True
            self.root_dir = Path(tempfile.mkdtemp(prefix="spoolpilot_srv_")).resolve()
        else:
            self._owns_root = False
            self.root_dir = Path(root_dir).resolve()
            self.root_dir.mkdir(parents=True, exist_ok=True)

        self.data_dir = self.root_dir / "data"
        self.home_dir = self.root_dir / "home"
        self.appdata_dir = self.home_dir / "AppData" / "Roaming"
        self.localappdata_dir = self.home_dir / "AppData" / "Local"
        self.studio_appdata_dir = self.appdata_dir / "BambuStudio"
        self.backup_dir = self.root_dir / "backups"
        self.export_dir = self.root_dir / "exports"
        for d in (
            self.data_dir,
            self.home_dir,
            self.appdata_dir,
            self.localappdata_dir,
            self.backup_dir,
            self.export_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

        self.extra_env = dict(extra_env or {})
        self.port: int = 0
        self.proc: subprocess.Popen[str] | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def db_path(self) -> Path:
        legacy = self.data_dir / "bambuspool.db"
        if legacy.exists():
            return legacy
        sp = self.data_dir / "spoolpilot.db"
        if sp.exists():
            return sp
        return legacy

    def _build_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env.pop("PYTEST_CURRENT_TEST", None)
        env["PYTHONPATH"] = str(REPO_ROOT)
        env["SPOOLPILOT_DATA_DIR"] = str(self.data_dir)
        env["BAMBUSPOOL_DATA_DIR"] = str(self.data_dir)
        env["USERPROFILE"] = str(self.home_dir)
        env["APPDATA"] = str(self.appdata_dir)
        env["LOCALAPPDATA"] = str(self.localappdata_dir)
        env["BAMBUSPOOL_STUDIO_APPDATA_DIR"] = str(self.studio_appdata_dir)
        env["BAMBUSPOOL_BACKUP_DIR"] = str(self.backup_dir)
        env["BAMBUSPOOL_EXPORT_DIR"] = str(self.export_dir)
        env["BAMBUSPOOL_TEST_NO_EXPLORER"] = "1"
        env.update(self.extra_env)
        return env

    def start(self, *, reuse_port: bool = False, timeout: float = 25.0) -> str:
        if self.proc is not None and self.proc.poll() is None:
            return self.base_url

        if not reuse_port or self.port <= 0:
            self.port = pick_free_port()

        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(self.port),
            "--log-level",
            "warning",
        ]
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            env=self._build_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        deadline = time.monotonic() + timeout
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                out = ""
                if self.proc.stdout is not None:
                    out = self.proc.stdout.read()
                raise RuntimeError(
                    f"SpoolPilot uvicorn exited early (rc={self.proc.returncode}): {out[-1500:]}"
                )
            try:
                r = httpx.get(f"{self.base_url}/api/updater/status", timeout=1.0)
                if r.status_code == 200:
                    return self.base_url
            except Exception as exc:
                last_err = exc
            time.sleep(0.1)

        out = ""
        self.stop()
        raise TimeoutError(
            f"SpoolPilot server failed to become ready on {self.base_url} within {timeout}s ({last_err}) {out}"
        )

    def stop(self, timeout: float = 6.0) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=3.0)
        if self.proc.stdout is not None:
            try:
                self.proc.stdout.close()
            except OSError:
                pass
        self.proc = None

    def kill(self) -> None:
        """Hard kill (SIGKILL/TerminateProcess) for power-loss simulation."""
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=5.0)
        if self.proc.stdout is not None:
            try:
                self.proc.stdout.close()
            except OSError:
                pass
        self.proc = None

    def restart(self, *, reuse_port: bool = True, timeout: float = 25.0) -> str:
        """Stop and restart uvicorn on the same data_dir."""
        self.stop()
        if reuse_port and self.port > 0:
            # Wait briefly for Windows socket teardown so reuse_port binds cleanly.
            deadline = time.monotonic() + 3.0
            bound = False
            while time.monotonic() < deadline:
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                        sock.bind(("127.0.0.1", self.port))
                    bound = True
                    break
                except OSError:
                    time.sleep(0.05)
            if not bound:
                self.port = pick_free_port()
        return self.start(reuse_port=reuse_port, timeout=timeout)

    def api_client(self, timeout: float = 15.0) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, timeout=timeout)

    def cleanup(self) -> None:
        self.stop()
        if self._owns_root:
            shutil.rmtree(self.root_dir, ignore_errors=True)

    def __enter__(self) -> IsolatedSpoolPilotServer:
        self.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.cleanup()


class AndroidStaticServer:
    """Serves ``android/assets/www/`` on 127.0.0.1:<ephemeral> for Chrome CDP Android WebView tests."""

    def __init__(self, www_dir: Path = ANDROID_WWW_DIR, seed_bundle: dict[str, Any] | None = None) -> None:
        self.www_dir = Path(www_dir)
        self.seed_bundle = seed_bundle or {
            "spools": [],
            "prints": [],
            "smart_blueprints": [],
            "settings": {"language": "en", "update_channel": "stable"},
        }
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def index_url(self) -> str:
        return f"{self.base_url}/index.html"

    def start(self) -> str:
        if self._httpd is not None:
            return self.base_url
        www_dir = self.www_dir
        seed_bytes = json.dumps(self.seed_bundle).encode("utf-8")

        class _Handler(SimpleHTTPRequestHandler):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, directory=str(www_dir), **kwargs)

            def log_message(self, fmt: str, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                req_path = self.path.split("?", 1)[0]
                if req_path == "/seed_bundle.json" and not (www_dir / "seed_bundle.json").is_file():
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(seed_bytes)))
                    self.end_headers()
                    self.wfile.write(seed_bytes)
                    return
                if req_path == "/favicon.ico" and not (www_dir / "favicon.ico").is_file():
                    self.send_response(204)
                    self.end_headers()
                    return
                super().do_GET()

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        self._thread = None

    def __enter__(self) -> AndroidStaticServer:
        self.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.stop()


def android_bridge_init_script(
    lang: str,
    pc_base_url: str,
    android_base_url: str,
    *,
    online: bool = True,
    pair_token: str = "",
    seed_mob: dict[str, Any] | None = None,
) -> str:
    """Return an init script installing ``window.NativeBridge`` for Android WebView CDP testing."""
    initial_mob = dict(seed_mob or {})
    initial_mob.setdefault("pc_url", pc_base_url)
    if pair_token:
        initial_mob.setdefault("pc_pair_token", pair_token)
    st = dict(initial_mob.get("settings") or {})
    st.setdefault("language", lang)
    st.setdefault("update_channel", "stable")
    initial_mob["settings"] = st
    seed_mob_json = json.dumps(initial_mob)

    return f"""
    if (!window.localStorage.getItem('bs_lang')) {{
      window.localStorage.setItem('bs_lang', {json.dumps(lang)});
    }}
    if (!window.localStorage.getItem('bs_server_url')) {{
      window.localStorage.setItem('bs_server_url', {json.dumps(pc_base_url)});
    }}
    if (!window.localStorage.getItem('bs_mob')) {{
      window.localStorage.setItem('bs_mob', {json.dumps(seed_mob_json)});
    }}
    const _QA_PC_BASE = {json.dumps(pc_base_url)};
    const _QA_AND_BASE = {json.dumps(android_base_url)};
    window.__qaOnline = {json.dumps(bool(online))};
    window.__qaSetOnline = (v) => {{ window.__qaOnline = !!v; }};
    window.__qaNativeCalls = [];
    window.NativeBridge = {{
      loadState: () => window.localStorage.getItem('bs_mob') || '{{}}',
      saveState: (s) => {{ try {{ window.localStorage.setItem('bs_mob', s); }} catch (_) {{}} return true; }},
      saveStateAsync: (s) => {{ setTimeout(() => {{ try {{ window.localStorage.setItem('bs_mob', s); }} catch (_) {{}} }}, 0); }},
      getNetworkMode: () => window.__qaOnline ? 'wifi' : 'offline',
      getServerUrl: () => _QA_PC_BASE,
      setServerUrl: (u) => {{ window.__qaNativeCalls.push({{ fn: 'setServerUrl', args: [u] }}); }},
      getPref: (k, d) => (k === 'lang' || k === 'language') ? (window.localStorage.getItem('bs_lang') || {json.dumps(lang)}) : (d || ''),
      setPref: (k, v) => {{
        window.__qaNativeCalls.push({{ fn: 'setPref', args: [k, v] }});
        if (k === 'lang' || k === 'language') window.localStorage.setItem('bs_lang', String(v || 'en'));
      }},
      vibrate: () => {{}},
      vibrateShort: () => {{}},
      notifyUser: (t, b) => {{ window.__qaNativeCalls.push({{ fn: 'notifyUser', args: [t, b] }}); }},
      speakPolish: (t) => {{ window.__qaNativeCalls.push({{ fn: 'speakPolish', args: [t] }}); }},
      speakText: (t, l) => {{ window.__qaNativeCalls.push({{ fn: 'speakText', args: [t, l] }}); }},
      startMqtt: () => {{}},
      stopLockScreenBar: () => {{}},
      previewLockScreenBar: () => {{}},
      sendMqttCommand: (cmd) => {{ window.__qaNativeCalls.push({{ fn: 'sendMqttCommand', args: [cmd] }}); return false; }},
      clearFinishedPrintState: () => {{}},
      isNfcSupported: () => true,
      armNfcWrite: (p) => {{ window.__qaNativeCalls.push({{ fn: 'armNfcWrite', args: [p] }}); }},
      cancelNfcWrite: () => {{ window.__qaNativeCalls.push({{ fn: 'cancelNfcWrite', args: [] }}); }},
      openExternalUrl: (u) => {{ window.__qaNativeCalls.push({{ fn: 'openExternalUrl', args: [u] }}); }},
      openBambuHandy: () => false,
      saveExportToDownloads: (fn) => {{
        window.__qaNativeCalls.push({{ fn: 'saveExportToDownloads', args: [fn] }});
        return JSON.stringify({{ ok: true, path: '/Downloads/' + fn, uri: 'file:///' + fn }});
      }},
      shareExportFile: (fn) => JSON.stringify({{ ok: true, path: '/Downloads/' + fn, uri: 'content://downloads/' + fn }}),
      saveExportViaSafPicker: () => {{}},
      openBackupViaSafPicker: () => {{}},
      downloadBinaryToDownloads: () => {{}},
      httpRequestAsync: (cbId, method, urlStr, bodyJson, bearerToken) => {{
        const target = String(urlStr || '');
        const isLocal = target.startsWith(_QA_PC_BASE) || target.startsWith(_QA_AND_BASE);
        if (!window.__qaOnline || !isLocal) {{
          Promise.resolve().then(() => {{
            if (window.__onNativeHttpAsync) {{
              window.__onNativeHttpAsync(cbId, JSON.stringify({{
                ok: false,
                status: 0,
                error: window.__qaOnline ? 'external_offline_qa_stub' : 'offline_simulated',
              }}));
            }}
          }});
          return;
        }}
        const headers = {{ 'Accept': 'application/json' }};
        if (bearerToken) headers['Authorization'] = 'Bearer ' + bearerToken;
        if (bodyJson) headers['Content-Type'] = 'application/json; charset=utf-8';
        fetch(target, {{
          method: method || 'GET',
          headers,
          body: (bodyJson && method !== 'GET' && method !== 'HEAD') ? bodyJson : undefined,
        }})
          .then(async r => {{
            const t = await r.text();
            if (window.__onNativeHttpAsync) {{
              window.__onNativeHttpAsync(cbId, JSON.stringify({{ ok: r.ok, status: r.status, body: t }}));
            }}
          }})
          .catch(err => {{
            if (window.__onNativeHttpAsync) {{
              window.__onNativeHttpAsync(cbId, JSON.stringify({{ ok: false, status: 0, error: String(err) }}));
            }}
          }});
      }},
    }};
    """


class _CdpConnection:
    """Async JSON-RPC transport over a single CDP WebSocket."""

    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self._ws: Any = None
        self._next_id = 0
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._handlers: dict[str, list[Any]] = {}
        self._recv_task: asyncio.Task[None] | None = None

    async def connect(self) -> None:
        self._ws = await ws_connect(self.ws_url, max_size=None, open_timeout=15, close_timeout=5)
        self._recv_task = asyncio.create_task(self._recv_loop())

    async def _recv_loop(self) -> None:
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                if "id" in msg:
                    fut = self._pending.pop(int(msg["id"]), None)
                    if fut is not None and not fut.done():
                        if "error" in msg:
                            fut.set_exception(RuntimeError(f"CDP error {msg['error']}"))
                        else:
                            fut.set_result(msg.get("result") or {})
                elif "method" in msg:
                    method = str(msg["method"])
                    params = msg.get("params") or {}
                    for cb in list(self._handlers.get(method, [])):
                        try:
                            cb(params)
                        except Exception:
                            pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            for fut in list(self._pending.values()):
                if not fut.done():
                    fut.set_exception(exc)
            self._pending.clear()

    def on(self, method: str, cb: Any) -> None:
        self._handlers.setdefault(method, []).append(cb)

    async def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 20.0) -> dict[str, Any]:
        if self._ws is None:
            raise RuntimeError("CDP connection is closed")
        self._next_id += 1
        cmd_id = self._next_id
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[cmd_id] = fut
        payload = {"id": cmd_id, "method": method, "params": params or {}}
        await self._ws.send(json.dumps(payload))
        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        except Exception:
            self._pending.pop(cmd_id, None)
            raise

    async def close(self) -> None:
        if self._recv_task is not None:
            self._recv_task.cancel()
            try:
                await self._recv_task
            except BaseException:
                pass
            self._recv_task = None
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None


class CdpPage:
    """Synchronous Playwright-like page wrapper backed by Chrome DevTools Protocol."""

    def __init__(
        self,
        browser: CdpBrowser,
        browser_context_id: str,
        target_id: str,
        page_ws_url: str,
    ) -> None:
        self._browser = browser
        self._context_id = browser_context_id
        self._target_id = target_id
        self._conn = _CdpConnection(page_ws_url)
        self._load_event: asyncio.Event | None = None
        self._req_urls: dict[str, str] = {}
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []
        self.http_errors: list[str] = []
        self.http_error_records: list[dict[str, Any]] = []
        self._closed = False

    def _run(self, coro: Any, timeout: float = 30.0) -> Any:
        return self._browser._run_coro(coro, timeout=timeout)

    async def _async_init(
        self,
        width: int,
        height: int,
        scale: float,
        mobile: bool,
        init_scripts: list[str] | None,
    ) -> None:
        await self._conn.connect()
        self._load_event = asyncio.Event()

        def _on_load(_params: dict[str, Any]) -> None:
            if self._load_event is not None:
                self._load_event.set()

        def _on_console(params: dict[str, Any]) -> None:
            if params.get("type") == "error":
                args = params.get("args") or []
                parts = []
                for a in args:
                    if "value" in a:
                        parts.append(str(a["value"]))
                    elif "description" in a:
                        parts.append(str(a["description"]))
                    else:
                        parts.append(str(a.get("type", "")))
                self.console_errors.append(" ".join(parts).strip() or "console.error")

        def _on_log(params: dict[str, Any]) -> None:
            entry = params.get("entry") or {}
            if entry.get("level") == "error" and entry.get("source") != "network":
                self.console_errors.append(str(entry.get("text") or "log.error"))

        def _on_exception(params: dict[str, Any]) -> None:
            details = params.get("exceptionDetails") or {}
            exc = details.get("exception") or {}
            desc = exc.get("description") or details.get("text") or "Uncaught JS exception"
            self.page_errors.append(str(desc))

        def _on_request(params: dict[str, Any]) -> None:
            rid = str(params.get("requestId") or "")
            req = params.get("request") or {}
            if rid and req.get("url"):
                self._req_urls[rid] = str(req["url"])

        def _on_response(params: dict[str, Any]) -> None:
            resp = params.get("response") or {}
            status = int(resp.get("status") or 0)
            url = str(resp.get("url") or "")
            if status >= 400:
                self.http_errors.append(f"{status} {url}")
                self.http_error_records.append({"status": status, "url": url})

        self._conn.on("Page.loadEventFired", _on_load)
        self._conn.on("Runtime.consoleAPICalled", _on_console)
        self._conn.on("Log.entryAdded", _on_log)
        self._conn.on("Runtime.exceptionThrown", _on_exception)
        self._conn.on("Network.requestWillBeSent", _on_request)
        self._conn.on("Network.responseReceived", _on_response)

        await self._conn.call("Page.enable")
        await self._conn.call("Runtime.enable")
        await self._conn.call("DOM.enable")
        await self._conn.call("Network.enable")
        await self._conn.call("Log.enable")
        await self._conn.call(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": int(width),
                "height": int(height),
                "deviceScaleFactor": float(scale),
                "mobile": bool(mobile),
            },
        )
        for src in init_scripts or []:
            await self._conn.call("Page.addScriptToEvaluateOnNewDocument", {"source": src})

    def clear_errors(self) -> None:
        self.console_errors.clear()
        self.page_errors.clear()
        self.http_errors.clear()
        self.http_error_records.clear()

    def add_init_script(self, js: str) -> None:
        self._run(self._conn.call("Page.addScriptToEvaluateOnNewDocument", {"source": js}))

    def set_viewport(self, width: int, height: int, scale: float = 1.0, mobile: bool = False) -> None:
        self._run(
            self._conn.call(
                "Emulation.setDeviceMetricsOverride",
                {
                    "width": int(width),
                    "height": int(height),
                    "deviceScaleFactor": float(scale),
                    "mobile": bool(mobile),
                },
            )
        )

    def set_zoom(self, factor: float = 1.0) -> None:
        self.eval(f"document.documentElement.style.zoom = {json.dumps(str(factor))}")

    def goto(self, url: str, timeout: float = 20.0, settle_ms: int = 250) -> None:
        async def _go() -> None:
            assert self._load_event is not None
            self._load_event.clear()
            res = await self._conn.call("Page.navigate", {"url": url}, timeout=timeout)
            if res.get("errorText"):
                raise RuntimeError(f"Page.navigate failed for {url}: {res['errorText']}")
            await asyncio.wait_for(self._load_event.wait(), timeout=timeout)

        self._run(_go(), timeout=timeout + 2.0)
        self.wait_for("document.readyState === 'complete'", timeout=timeout)
        if settle_ms > 0:
            time.sleep(settle_ms / 1000.0)

    def reload(self, ignore_cache: bool = True, timeout: float = 20.0, settle_ms: int = 250) -> None:
        async def _rl() -> None:
            assert self._load_event is not None
            self._load_event.clear()
            await self._conn.call("Page.reload", {"ignoreCache": bool(ignore_cache)}, timeout=timeout)
            await asyncio.wait_for(self._load_event.wait(), timeout=timeout)

        self._run(_rl(), timeout=timeout + 2.0)
        self.wait_for("document.readyState === 'complete'", timeout=timeout)
        if settle_ms > 0:
            time.sleep(settle_ms / 1000.0)

    def eval(self, js: str, await_promise: bool = True, timeout: float = 15.0) -> Any:
        res = self._run(
            self._conn.call(
                "Runtime.evaluate",
                {
                    "expression": js,
                    "returnByValue": True,
                    "awaitPromise": bool(await_promise),
                },
                timeout=timeout,
            ),
            timeout=timeout + 2.0,
        )
        if "exceptionDetails" in res:
            details = res["exceptionDetails"]
            exc = details.get("exception") or {}
            msg = exc.get("description") or details.get("text") or "JS evaluation error"
            raise RuntimeError(f"CDP eval error: {msg}\nJS: {js[:300]}")
        result_obj = res.get("result") or {}
        if result_obj.get("subtype") == "error":
            raise RuntimeError(f"CDP eval returned error: {result_obj.get('description')}")
        return result_obj.get("value")

    def wait_for(self, predicate_js: str, timeout: float = 10.0, interval: float = 0.05) -> Any:
        deadline = time.monotonic() + timeout
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            try:
                val = self.eval(predicate_js, await_promise=True, timeout=min(5.0, timeout))
                if val:
                    return val
                last_err = None
            except Exception as exc:
                last_err = exc
            time.sleep(interval)
        raise TimeoutError(f"Timed out after {timeout}s waiting for JS predicate: {predicate_js!r} ({last_err})")

    def exists(self, selector: str) -> bool:
        return bool(self.eval(f"!!document.querySelector({json.dumps(selector)})"))

    def count(self, selector: str) -> int:
        return int(self.eval(f"document.querySelectorAll({json.dumps(selector)}).length") or 0)

    def is_visible(self, selector: str) -> bool:
        return bool(
            self.eval(
                f"""(() => {{
                  const el = document.querySelector({json.dumps(selector)});
                  if (!el) return false;
                  const cs = getComputedStyle(el);
                  if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
                  const r = el.getBoundingClientRect();
                  return r.width > 0 && r.height > 0;
                }})()"""
            )
        )

    def text(self, selector: str) -> str:
        val = self.eval(
            f"(() => {{ const el = document.querySelector({json.dumps(selector)}); return el ? (el.textContent || '').trim() : ''; }})()"
        )
        return str(val or "")

    def value(self, selector: str) -> str:
        val = self.eval(
            f"(() => {{ const el = document.querySelector({json.dumps(selector)}); return el ? String(el.value ?? '') : ''; }})()"
        )
        return str(val or "")

    def click(self, selector: str, timeout: float = 5.0) -> None:
        self.wait_for(
            f"""(() => {{
              const el = document.querySelector({json.dumps(selector)});
              if (!el) return false;
              const cs = getComputedStyle(el);
              if (cs.display === 'none' || cs.visibility === 'hidden') return false;
              const r = el.getBoundingClientRect();
              return r.width > 0 && r.height > 0;
            }})()""",
            timeout=timeout,
        )
        coords = self.eval(
            f"""(() => {{
              const el = document.querySelector({json.dumps(selector)});
              el.scrollIntoView({{ block: 'center', inline: 'center' }});
              const r = el.getBoundingClientRect();
              return {{ x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height }};
            }})()"""
        )
        x = float(coords["x"])
        y = float(coords["y"])

        async def _mouse_click() -> None:
            await self._conn.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
            await self._conn.call(
                "Input.dispatchMouseEvent",
                {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1},
            )
            await self._conn.call(
                "Input.dispatchMouseEvent",
                {"type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1},
            )

        self._run(_mouse_click())

    def fill(self, selector: str, value: str, timeout: float = 5.0) -> None:
        self.wait_for(f"!!document.querySelector({json.dumps(selector)})", timeout=timeout)
        ok = self.eval(
            f"""(() => {{
              const el = document.querySelector({json.dumps(selector)});
              if (!el) return false;
              el.scrollIntoView({{ block: 'center', inline: 'center' }});
              el.focus();
              const proto = el.tagName === 'TEXTAREA'
                ? window.HTMLTextAreaElement.prototype
                : window.HTMLInputElement.prototype;
              const desc = Object.getOwnPropertyDescriptor(proto, 'value');
              if (desc && desc.set) desc.set.call(el, {json.dumps(str(value))});
              else el.value = {json.dumps(str(value))};
              el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              el.dispatchEvent(new Event('change', {{ bubbles: true }}));
              return true;
            }})()"""
        )
        if not ok:
            raise RuntimeError(f"Failed to fill selector {selector!r}")

    def select(self, selector: str, value: str, timeout: float = 5.0) -> None:
        self.wait_for(f"!!document.querySelector({json.dumps(selector)})", timeout=timeout)
        res = self.eval(
            f"""(() => {{
              const el = document.querySelector({json.dumps(selector)});
              if (!el) return {{ ok: false, reason: 'missing' }};
              const target = {json.dumps(str(value))};
              const hasOpt = Array.from(el.options || []).some(o => o.value === target);
              if (!hasOpt) return {{ ok: false, reason: 'missing_option', options: Array.from(el.options || []).map(o => o.value) }};
              el.value = target;
              el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              el.dispatchEvent(new Event('change', {{ bubbles: true }}));
              return {{ ok: el.value === target, value: el.value }};
            }})()"""
        )
        if not (res and res.get("ok")):
            raise RuntimeError(f"Failed to select {value!r} on {selector!r}: {res}")

    def press_key(self, key: str) -> None:
        key_name, vk = _KEY_DEFINITIONS.get(key, (key, ord(key[0].upper()) if len(key) == 1 else 0))

        async def _press() -> None:
            await self._conn.call(
                "Input.dispatchKeyEvent",
                {"type": "rawKeyDown", "key": key_name, "code": key_name, "windowsVirtualKeyCode": vk},
            )
            await self._conn.call(
                "Input.dispatchKeyEvent",
                {"type": "keyUp", "key": key_name, "code": key_name, "windowsVirtualKeyCode": vk},
            )

        self._run(_press())

    def broken_images(self) -> list[dict[str, Any]]:
        res = self.eval(
            """(() => {
              return Array.from(document.querySelectorAll('img'))
                .filter(img => {
                  const src = (img.getAttribute('src') || '').trim();
                  if (!src) return false;
                  const cs = getComputedStyle(img);
                  if (cs.display === 'none' || cs.visibility === 'hidden') return false;
                  if (!img.getClientRects().length) return false;
                  if (img.loading === 'lazy' && !img.complete) return false;
                  return !img.complete || img.naturalWidth === 0;
                })
                .map(img => ({ id: img.id || '', src: img.src || '', alt: img.alt || '' }));
            })()"""
        )
        return list(res or [])

    def horizontal_overflow(self) -> int:
        val = self.eval("Math.max(0, Math.round(document.documentElement.scrollWidth - window.innerWidth))")
        return int(val or 0)

    def assert_clean(self, *, ignore_http_prefixes: tuple[str, ...] = ()) -> None:
        filtered_http = [
            err for err in self.http_errors
            if not any(err.split(" ", 1)[1].startswith(p) for p in ignore_http_prefixes if " " in err)
        ]
        assert not self.console_errors, f"Browser console.error detected: {self.console_errors}"
        assert not self.page_errors, f"Browser pageerror detected: {self.page_errors}"
        assert not filtered_http, f"Browser HTTP >= 400 detected: {filtered_http}"
        imgs = self.broken_images()
        assert not imgs, f"Broken <img> elements (naturalWidth === 0): {imgs}"

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._run(self._async_close(), timeout=5.0)
        except Exception:
            pass

    async def _async_close(self) -> None:
        await self._conn.close()
        try:
            await self._browser._browser_conn.call("Target.closeTarget", {"targetId": self._target_id}, timeout=3.0)
        except Exception:
            pass
        try:
            await self._browser._browser_conn.call(
                "Target.disposeBrowserContext",
                {"browserContextId": self._context_id},
                timeout=3.0,
            )
        except Exception:
            pass

    def __enter__(self) -> CdpPage:
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()


class CdpBrowser:
    """Headless Chrome/Edge browser manager driven via CDP over ``websockets``."""

    def __init__(self, executable_path: Path | None = None) -> None:
        self.executable_path = executable_path or find_chrome_executable()
        self.user_data_dir = Path(tempfile.mkdtemp(prefix="spoolpilot_chrome_profile_")).resolve()
        self.proc: subprocess.Popen[str] | None = None
        self.debug_port: int = 0
        self.browser_ws_url: str = ""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._browser_conn: _CdpConnection | None = None
        self._pages: list[CdpPage] = []

    def start(self, timeout: float = 20.0) -> CdpBrowser:
        if self.proc is not None:
            return self

        cmd = [
            str(self.executable_path),
            "--headless=new",
            "--remote-debugging-port=0",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--disable-sync",
            "--metrics-recording-only",
            "--mute-audio",
            f"--user-data-dir={self.user_data_dir}",
            "about:blank",
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        stderr_q: queue.Queue[str] = queue.Queue()

        def _drain_stderr() -> None:
            assert self.proc is not None and self.proc.stderr is not None
            for line in self.proc.stderr:
                stderr_q.put(line)

        threading.Thread(target=_drain_stderr, daemon=True).start()

        deadline = time.monotonic() + timeout
        stderr_lines: list[str] = []
        active_port_file = self.user_data_dir / "DevToolsActivePort"
        while time.monotonic() < deadline:
            if active_port_file.is_file():
                try:
                    lines = active_port_file.read_text(encoding="utf-8").splitlines()
                    if len(lines) >= 2 and lines[0].strip().isdigit():
                        self.debug_port = int(lines[0].strip())
                        ws_path = lines[1].strip()
                        self.browser_ws_url = f"ws://127.0.0.1:{self.debug_port}{ws_path}"
                        break
                except OSError:
                    pass
            while not stderr_q.empty():
                line = stderr_q.get_nowait()
                stderr_lines.append(line)
                m = _DEVTOOLS_WS_RE.search(line)
                if m:
                    self.browser_ws_url = m.group(1)
                    parsed = urlparse(self.browser_ws_url)
                    self.debug_port = int(parsed.port or 0)
                    break
            if self.browser_ws_url:
                break
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"Chrome exited early (rc={self.proc.returncode}): {''.join(stderr_lines)[-1000:]}"
                )
            time.sleep(0.05)

        if not self.browser_ws_url:
            self.close()
            raise TimeoutError(
                f"Timed out waiting for Chrome DevTools WS URL ({''.join(stderr_lines)[-800:]})"
            )

        ready = threading.Event()

        def _loop_runner() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            ready.set()
            loop.run_forever()

        self._thread = threading.Thread(target=_loop_runner, daemon=True)
        self._thread.start()
        ready.wait(timeout=5.0)

        self._browser_conn = _CdpConnection(self.browser_ws_url)
        self._run_coro(self._browser_conn.connect(), timeout=15.0)
        return self

    def _run_coro(self, coro: Any, timeout: float = 30.0) -> Any:
        if self._loop is None:
            raise RuntimeError("CdpBrowser loop is not running")
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return fut.result(timeout=timeout)

    def new_page(
        self,
        width: int = 1280,
        height: int = 800,
        scale: float = 1.0,
        mobile: bool = False,
        init_scripts: list[str] | None = None,
    ) -> CdpPage:
        if self._browser_conn is None:
            raise RuntimeError("Call CdpBrowser.start() before new_page()")

        async def _create() -> tuple[str, str]:
            assert self._browser_conn is not None
            ctx_res = await self._browser_conn.call("Target.createBrowserContext", {"disposeOnDetach": True})
            ctx_id = str(ctx_res["browserContextId"])
            tgt_res = await self._browser_conn.call(
                "Target.createTarget",
                {"url": "about:blank", "browserContextId": ctx_id},
            )
            tgt_id = str(tgt_res["targetId"])
            return ctx_id, tgt_id

        ctx_id, tgt_id = self._run_coro(_create(), timeout=15.0)
        page_ws = f"ws://127.0.0.1:{self.debug_port}/devtools/page/{tgt_id}"
        page = CdpPage(self, ctx_id, tgt_id, page_ws)
        self._run_coro(page._async_init(width, height, scale, mobile, init_scripts), timeout=15.0)
        self._pages.append(page)
        return page

    def close(self) -> None:
        for p in list(self._pages):
            try:
                p.close()
            except Exception:
                pass
        self._pages.clear()

        if self._browser_conn is not None and self._loop is not None:
            try:
                self._run_coro(self._browser_conn.call("Browser.close"), timeout=3.0)
            except Exception:
                pass
            try:
                self._run_coro(self._browser_conn.close(), timeout=3.0)
            except Exception:
                pass
            self._browser_conn = None

        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)
            if self._thread is not None:
                self._thread.join(timeout=3.0)
            self._loop = None
            self._thread = None

        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=4.0)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=3.0)
            if self.proc.stderr is not None:
                try:
                    self.proc.stderr.close()
                except OSError:
                    pass
            self.proc = None

        shutil.rmtree(self.user_data_dir, ignore_errors=True)

    def __enter__(self) -> CdpBrowser:
        return self.start()

    def __exit__(self, *_args: Any) -> None:
        self.close()
