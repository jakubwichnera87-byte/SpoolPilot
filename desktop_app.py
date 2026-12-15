"""Native Windows Desktop Application for BambuSpool Ultimate v7.1 MAX (.exe).

Features:
- Native Windows 11 desktop window (Edge WebView2 via pywebview — no browser URL bar, ALLOW_DOWNLOADS enabled!)
- Floating "Always-on-Top" Mini-HUD Widget Window (`on_top=True`) with dynamic camera auto-resize (375x235 -> 375x375)
- Native pywebview JS Bridge (`js_api`): `toggle_mini_hud()`, `set_hud_camera_open(open_bool)`, `reveal_in_explorer(path)`
- Windows 11 Taskbar Progress Bar (`ITaskbarList3` via ctypes — green/amber/red live print progress on taskbar icon!)
- Dynamic Live System Tray Icon: renders real-time progress % ring & percentage right next to the Windows clock,
  plus live hover tooltip (%, Layer, ETA, Nozzle & Bed °C)!
- Supports `--minimized` CLI flag for silent Windows startup into System Tray.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from PIL import Image, ImageDraw, ImageFont

try:
    import pystray
except Exception:  # pragma: no cover - headless Linux CI without X11
    pystray = None  # type: ignore[assignment]

try:
    import webview
except Exception:  # pragma: no cover - headless Linux CI without GUI runtime
    webview = None  # type: ignore[assignment]

APP_VERSION = "10.0.2"
WINDOW_TITLE = "SpoolPilot — Bambu Lab 3D Printer & Filament Command Center"


def _apply_windows_dark_titlebar(hwnd: int, dark: bool = True) -> None:
    """Apply Windows 10/11 immersive dark titlebar (DWMWA_USE_IMMERSIVE_DARK_MODE) so the native window chrome matches the UI."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # Win11 / Win10 20H1 (20), Win10 1903 fallback (19)
            try:
                dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(hwnd)), ctypes.c_uint(attr), ctypes.byref(val), ctypes.sizeof(val))
            except Exception:
                pass
    except Exception:
        pass


def _db_has_user_records(db_path: Path) -> bool:
    if not db_path.is_file() or db_path.stat().st_size == 0:
        return False
    import sqlite3
    from urllib.parse import quote

    try:
        uri_path = quote(db_path.as_posix(), safe="/:")
        conn = sqlite3.connect(f"file:{uri_path}?mode=ro", uri=True)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            sp = int(conn.execute("SELECT COUNT(*) FROM spools").fetchone()[0] or 0) if "spools" in tables else 0
            pr = int(conn.execute("SELECT COUNT(*) FROM printers").fetchone()[0] or 0) if "printers" in tables else 0
            return sp > 0 or pr > 0
        finally:
            conn.close()
    except Exception:
        return False


def _maybe_migrate_legacy_appdata(legacy_home: Path, target_home: Path) -> None:
    """Safely migrates legacy BambuSpoolData DB into SpoolPilotData if target is empty & legacy is populated."""
    legacy_db = legacy_home / "data" / "bambuspool.db"
    target_db = target_home / "data" / "bambuspool.db"
    if not _db_has_user_records(legacy_db):
        return
    if _db_has_user_records(target_db):
        return
    import shutil
    import sqlite3

    target_db.parent.mkdir(parents=True, exist_ok=True)
    src = None
    dst = None
    try:
        src = sqlite3.connect(str(legacy_db), timeout=10.0)
        dst = sqlite3.connect(str(target_db), timeout=10.0)
        src.backup(dst)
    finally:
        if dst is not None:
            dst.close()
        if src is not None:
            src.close()
    for sub in ("photos", "thumbnails"):
        src_sub = legacy_home / "data" / sub
        dst_sub = target_home / "data" / sub
        if src_sub.is_dir() and not dst_sub.exists():
            try:
                shutil.copytree(src_sub, dst_sub)
            except Exception:
                pass


if getattr(sys, "frozen", False):
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    _local_app = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    _legacy_home = _local_app / "BambuSpoolData"
    _new_home = _local_app / "SpoolPilotData"
    try:
        _maybe_migrate_legacy_appdata(_legacy_home, _new_home)
    except Exception:
        pass
    APP_HOME = _new_home if _db_has_user_records(_new_home / "data" / "bambuspool.db") else (
        _legacy_home if _db_has_user_records(_legacy_home / "data" / "bambuspool.db") else _new_home
    )
    _exe_dir = Path(sys.executable).resolve().parent
    _portable_candidates = [_exe_dir / "data", _exe_dir.parent / "data", _exe_dir.parent.parent / "data"]
else:
    BUNDLE_DIR = Path(__file__).resolve().parent
    APP_HOME = BUNDLE_DIR
    _portable_candidates = [BUNDLE_DIR / "data"]

def _is_temp_dir_path(raw: str | Path | None) -> bool:
    s = str(raw or "").strip()
    if not s:
        return False
    try:
        tmp_root = Path(tempfile.gettempdir()).resolve()
        p = Path(s).resolve()
        return p == tmp_root or p.is_relative_to(tmp_root)
    except Exception:
        return False


def _data_dir_fingerprint(path: Path) -> str:
    return hashlib.sha256(os.path.normcase(str(path.resolve())).encode("utf-8")).hexdigest()[:16]


def _sanitize_frozen_temp_data_dir_env(argv: list[str] | None = None, is_frozen: bool | None = None) -> None:
    """Prevent an installed frozen SpoolPilot.exe from ever inheriting a temporary test/fuzz
    SPOOLPILOT_DATA_DIR / BAMBUSPOOL_DATA_DIR (e.g. from an installer launched out of a temp sandbox)."""
    frozen_flag = getattr(sys, "frozen", False) if is_frozen is None else bool(is_frozen)
    args = sys.argv if argv is None else argv
    if not frozen_flag or "--smoke-test" in args or os.environ.get("SPOOLPILOT_ALLOW_TEMP_DATA_DIR") == "1":
        return
    for key in ("SPOOLPILOT_DATA_DIR", "BAMBUSPOOL_DATA_DIR"):
        if _is_temp_dir_path(os.environ.get(key)):
            os.environ.pop(key, None)


_sanitize_frozen_temp_data_dir_env()

if "BAMBUSPOOL_DATA_DIR" not in os.environ and "SPOOLPILOT_DATA_DIR" not in os.environ:
    _existing_portable = next(
        (d for d in _portable_candidates if (d / "bambuspool.db").is_file() or (d / "spoolpilot.db").is_file()),
        None,
    )
    os.environ["BAMBUSPOOL_DATA_DIR"] = str(_existing_portable if _existing_portable else (APP_HOME / "data"))

import backend.db as _db_mod  # noqa: E402
from backend.backup_sync import reveal_path_in_windows_explorer  # noqa: E402
from backend.db import ensure_dirs, get_data_dir, get_db_path  # noqa: E402
from backend.main import app as fastapi_app  # noqa: E402

PORT = int(os.environ.get("SPOOLPILOT_PORT") or os.environ.get("BAMBUSPOOL_PORT") or "8090")
APP_URL = f"http://127.0.0.1:{PORT}"


def _get_logs_dir() -> Path:
    fn = getattr(_db_mod, "get_logs_dir", None)
    if callable(fn):
        return Path(fn())
    return get_data_dir() / "logs"


def setup_logging() -> None:
    ensure_dirs()
    logs_dir = _get_logs_dir()
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "bambuspool_desktop.log"
    handler = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(handler)


def is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.6)
        return s.connect_ex(("127.0.0.1", port)) == 0


class WindowsTaskbarProgress:
    """Optional Windows 11/10 taskbar progress indicator via COM ITaskbarList3 (100% safe try/except)."""

    TBPF_NOPROGRESS = 0x0
    TBPF_INDETERMINATE = 0x1
    TBPF_NORMAL = 0x2
    TBPF_ERROR = 0x4
    TBPF_PAUSED = 0x8

    def __init__(self, window_title: str) -> None:
        self.window_title = window_title
        self._ptr: ctypes.c_void_p | None = None
        self._set_val_fn: Any = None
        self._set_state_fn: Any = None
        self._failed = sys.platform != "win32"

    def _ensure_com(self) -> bool:
        if self._failed:
            return False
        if self._ptr is not None:
            return True
        try:
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", ctypes.c_ulong),
                    ("Data2", ctypes.c_ushort),
                    ("Data3", ctypes.c_ushort),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

            ole32 = ctypes.windll.ole32
            ole32.CoInitialize(None)

            clsid_taskbar = GUID(
                0x56FDF344,
                0xFD6D,
                0x11D0,
                (ctypes.c_ubyte * 8)(0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90),
            )
            iid_taskbar3 = GUID(
                0xEA1AFB91,
                0x9E28,
                0x4B86,
                (ctypes.c_ubyte * 8)(0x90, 0xE9, 0x9E, 0x9F, 0x8A, 0x5E, 0xEF, 0xAF),
            )

            ptr = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(
                ctypes.byref(clsid_taskbar),
                None,
                1 | 4,  # CLSCTX_INPROC_SERVER | CLSCTX_LOCAL_SERVER
                ctypes.byref(iid_taskbar3),
                ctypes.byref(ptr),
            )
            if hr != 0 or not ptr.value:
                self._failed = True
                return False

            vtable = ctypes.cast(
                ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0],
                ctypes.POINTER(ctypes.c_void_p),
            )
            hr_init_proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
            set_val_proto = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.HWND, ctypes.c_uint64, ctypes.c_uint64
            )
            set_state_proto = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.HWND, ctypes.c_int
            )

            hr_init_fn = hr_init_proto(vtable[3])
            if hr_init_fn(ptr) != 0:
                self._failed = True
                return False

            self._ptr = ptr
            self._set_val_fn = set_val_proto(vtable[9])
            self._set_state_fn = set_state_proto(vtable[10])
            return True
        except Exception:
            self._failed = True
            return False

    def update(self, state: str, pct: int) -> None:
        if not self._ensure_com():
            return
        try:
            from ctypes import wintypes

            find_win = ctypes.windll.user32.FindWindowW
            find_win.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
            find_win.restype = wintypes.HWND
            hwnd = find_win(None, self.window_title)
            if not hwnd:
                return
            st = (state or "IDLE").upper()
            clamped = max(1, min(100, int(pct or 0)))
            if st == "RUNNING":
                self._set_state_fn(self._ptr, hwnd, self.TBPF_NORMAL)
                self._set_val_fn(self._ptr, hwnd, clamped, 100)
            elif st in ("PREPARE", "SLICING"):
                if pct and pct > 0:
                    self._set_state_fn(self._ptr, hwnd, self.TBPF_NORMAL)
                    self._set_val_fn(self._ptr, hwnd, clamped, 100)
                else:
                    self._set_state_fn(self._ptr, hwnd, self.TBPF_INDETERMINATE)
            elif st == "PAUSE":
                self._set_state_fn(self._ptr, hwnd, self.TBPF_PAUSED)
                self._set_val_fn(self._ptr, hwnd, clamped, 100)
            elif st == "FAILED":
                self._set_state_fn(self._ptr, hwnd, self.TBPF_ERROR)
                self._set_val_fn(self._ptr, hwnd, max(15, clamped), 100)
            else:
                self._set_state_fn(self._ptr, hwnd, self.TBPF_NOPROGRESS)
        except Exception:
            pass


def render_dynamic_tray_icon(base_img: Image.Image, state: str, pct: int, bed_c: float, cool_thr: float = 35.0) -> Image.Image:
    """Draws a crisp 64x64 tray icon with live progress arc when printing or blue badge when cooling."""
    if state not in ("RUNNING", "PREPARE", "PAUSE") and bed_c <= cool_thr:
        return base_img

    img = Image.new("RGBA", (64, 64), (12, 18, 26, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), outline=(38, 53, 72, 255), width=7)

    if state in ("RUNNING", "PREPARE", "PAUSE"):
        col = (245, 158, 11, 255) if state == "PAUSE" else (0, 210, 84, 255)
        angle = max(12, int(3.6 * max(0, min(100, pct))))
        draw.arc((4, 4, 60, 60), start=-90, end=-90 + angle, fill=col, width=7)
        txt = f"{pct}"
    else:
        draw.arc((4, 4, 60, 60), start=-90, end=270, fill=(56, 189, 248, 255), width=6)
        txt = f"{int(round(bed_c))}°"

    font = None
    for _fp in ("segoeui.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(_fp, 24)
            break
        except Exception:
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=24)
        except TypeError:
            font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), txt, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((64 - tw) / 2 - bbox[0], (64 - th) / 2 - bbox[1]), txt, fill=(255, 255, 255, 255), font=font)
    return img


class DesktopJsApi:
    """Clean JS-callable bridge exposed as `window.pywebview.api` in main & Mini-HUD windows."""

    def __init__(self, controller: DesktopController) -> None:
        self._ctrl = controller



    def reveal_in_explorer(self, path: str) -> dict[str, Any]:
        return self._ctrl.reveal_in_explorer(path)

    def show_main_window(self) -> dict[str, Any]:
        self._ctrl.show_window()
        return {"ok": True}

    def get_app_version(self) -> str:
        return APP_VERSION

    def get_desktop_mode(self) -> dict[str, Any]:
        return self._ctrl.get_desktop_mode_info()

    def test_remote_server(self, url: str, pair_token: str = "") -> dict[str, Any]:
        from backend.services.desktop_mode import probe_remote_server
        return probe_remote_server(url, pair_token=pair_token)

    def set_desktop_mode(
        self,
        mode: str,
        remote_url: str = "",
        tailscale_url: str = "",
        pair_token: str = "",
        restart: bool = True,
    ) -> dict[str, Any]:
        return self._ctrl.apply_desktop_mode(
            mode=mode,
            remote_url=remote_url,
            tailscale_url=tailscale_url,
            pair_token=pair_token,
            restart=restart,
        )


def inspect_running_backend(port: int) -> tuple[str | None, str | None]:
    """Queries /openapi.json on localhost:port and returns (title, version) if reachable."""
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/openapi.json", timeout=1.5)
        if r.status_code == 200:
            info = (r.json() or {}).get("info") or {}
            return str(info.get("title") or ""), str(info.get("version") or "")
    except Exception:
        pass
    return None, None


def _find_free_local_port(start_port: int = PORT + 1, tries: int = 25) -> int:
    for cand in range(start_port, start_port + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", cand))
                return cand
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _parse_listening_pids_from_netstat(out: str, port: int, my_pid: int) -> set[int]:
    """Locale-independent parser for Windows `netstat -ano -p TCP` listening sockets."""
    port_str = str(port)
    pids: set[int] = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        local_addr, foreign_addr = parts[1], parts[2]
        if local_addr.rsplit(":", 1)[-1] != port_str:
            continue
        # Windows localizes the state column (LISTENING / NASŁUCHIWANIE / ABHÖREN / ÉCOUTE / ESCUCHANDO / NASLOUCHÁNÍ),
        # while the foreign address of every listening TCP socket is always 0.0.0.0:0, [::]:0, or *:*.
        is_listening = foreign_addr in ("0.0.0.0:0", "[::]:0", "*:*") or parts[3].upper() in (
            "LISTENING",
            "LISTEN",
            "NASŁUCHIWANIE",
            "ABHÖREN",
            "ÉCOUTE",
            "ESCUCHANDO",
            "NASLOUCHÁNÍ",
        )
        if not is_listening:
            continue
        try:
            pid = int(parts[-1])
            if pid > 4 and pid != my_pid:
                pids.add(pid)
        except ValueError:
            pass
    return pids


def _terminate_stale_server_on_port(port: int, allow_python: bool = False) -> bool:
    """Finds and terminates a stale SpoolPilot/BambuSpool listener holding localhost:port.

    A bare `python` process is only killed when the caller confirmed (via /openapi.json) that it really is an old
    SpoolPilot/BambuSpool backend — otherwise an unrelated Python dev server on the same port would be killed.
    """
    if sys.platform != "win32":
        return False
    my_pid = os.getpid()
    try:
        out = subprocess.check_output(
            ["netstat", "-ano", "-p", "TCP"],
            text=True,
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=4.0,
        )
        pids = _parse_listening_pids_from_netstat(out, port, my_pid)
    except Exception:
        return False

    killed_any = False
    for pid in pids:
        try:
            proc_info = subprocess.check_output(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                text=True,
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=3.0,
            ).lower()
            kill_keys = ("spoolpilot", "bambuspool", "python") if allow_python else ("spoolpilot", "bambuspool")
            if any(k in proc_info for k in kill_keys):
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    timeout=5.0,
                )
                killed_any = True
        except Exception:
            continue
    if killed_any:
        for _ in range(25):
            if not is_port_open(port):
                return True
            time.sleep(0.15)
    return killed_any and not is_port_open(port)


class DesktopController:
    def __init__(self, start_minimized: bool = False, cli_remote_url: str = "", force_local: bool = False) -> None:
        from backend.services.desktop_mode import load_desktop_mode_config, normalize_remote_url

        self.start_minimized = start_minimized
        self.port: int = PORT
        self.app_url: str = APP_URL
        mode_cfg = load_desktop_mode_config(get_data_dir())
        if force_local:
            mode_cfg["mode"] = "local"
        elif cli_remote_url:
            clean_cli = normalize_remote_url(cli_remote_url)
            if clean_cli:
                mode_cfg["mode"] = "remote"
                mode_cfg["remote_url"] = clean_cli
        self.desktop_mode: str = mode_cfg["mode"]
        self.remote_url: str = mode_cfg["remote_url"]
        self.remote_tailscale_url: str = mode_cfg["tailscale_url"]
        self.remote_pair_token: str = mode_cfg["pair_token"]
        self.remote_route: str = "local"
        self.window: webview.Window | None = None
        self.tray: pystray.Icon | None = None
        self.uvicorn_server: uvicorn.Server | None = None
        self._server_thread: threading.Thread | None = None
        self.owns_server = False
        self.quitting = False
        self._shutdown_lock = threading.Lock()
        self._shutdown_done = False
        self._instance_mutex: int | None = None
        self._close_to_tray: bool = self._detect_saved_close_to_tray()
        self.base_icon: Image.Image | None = None
        self.js_api = DesktopJsApi(self)

    def _remote_headers(self) -> dict[str, str]:
        if self.desktop_mode == "remote" and self.remote_pair_token:
            return {"Authorization": f"Bearer {self.remote_pair_token}"}
        return {}

    def get_desktop_mode_info(self) -> dict[str, Any]:
        return {
            "supported": True,
            "mode": self.desktop_mode,
            "remote_url": self.remote_url,
            "tailscale_url": self.remote_tailscale_url,
            "pair_token": self.remote_pair_token,
            "active_url": self.app_url,
            "route": self.remote_route,
        }

    def _restart_desktop_process(self) -> None:
        try:
            if getattr(sys, "frozen", False):
                cmd = [sys.executable]
            else:
                cmd = [sys.executable, str(Path(__file__).resolve())]
            env = dict(os.environ)
            env["SPOOLPILOT_ALLOW_MULTI_INSTANCE"] = "1"
            subprocess.Popen(cmd, env=env, close_fds=(sys.platform != "win32"))
        except Exception as exc:
            logging.warning("Failed spawning restarted SpoolPilot desktop process: %s", exc)
            return
        threading.Timer(0.45, lambda: self.quit_app()).start()

    def apply_desktop_mode(
        self,
        *,
        mode: str,
        remote_url: str = "",
        tailscale_url: str = "",
        pair_token: str = "",
        restart: bool = True,
    ) -> dict[str, Any]:
        from backend.services.desktop_mode import save_desktop_mode_config

        try:
            cfg = save_desktop_mode_config(
                get_data_dir(),
                mode=mode,
                remote_url=remote_url,
                tailscale_url=tailscale_url,
                pair_token=pair_token,
            )
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        self.desktop_mode = cfg["mode"]
        self.remote_url = cfg["remote_url"]
        self.remote_tailscale_url = cfg["tailscale_url"]
        self.remote_pair_token = cfg["pair_token"]
        if restart:
            self._restart_desktop_process()
        return {"ok": True, "restarting": bool(restart), **self.get_desktop_mode_info()}

    def switch_to_local_mode_from_tray(self, *_args) -> None:
        self.apply_desktop_mode(
            mode="local",
            remote_url=self.remote_url,
            tailscale_url=self.remote_tailscale_url,
            pair_token=self.remote_pair_token,
            restart=True,
        )

    @staticmethod
    def _detect_saved_close_to_tray() -> bool:
        try:
            import sqlite3
            db_f = get_db_path()
            if db_f.is_file():
                con = sqlite3.connect(str(db_f))
                try:
                    row = con.execute("SELECT value FROM settings WHERE key = 'close_to_tray' LIMIT 1").fetchone()
                    if row and row[0] is not None:
                        return str(row[0]).strip().lower() not in ("false", "0", "no", "off")
                finally:
                    con.close()
        except Exception:
            pass
        return True

    def _acquire_single_instance_mutex(self) -> bool:
        """Prevent duplicate SpoolPilot.exe instances & trays on Windows via a per-user Named Mutex."""
        if sys.platform != "win32" or os.environ.get("SPOOLPILOT_ALLOW_MULTI_INSTANCE") == "1":
            return True
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.CreateMutexW(None, False, "Local\\SpoolPilot_SingleInstance")
            last_err = kernel32.GetLastError()
            if handle:
                self._instance_mutex = int(handle)
            if last_err == 183:  # ERROR_ALREADY_EXISTS
                return False
        except Exception as exc:
            logging.debug("Single-instance mutex check skipped: %s", exc)
        return True

    @staticmethod
    def _focus_existing_window() -> bool:
        if sys.platform != "win32":
            return False
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowW(None, WINDOW_TITLE)
            if hwnd:
                user32.ShowWindow(int(hwnd), 9)  # SW_RESTORE
                user32.SetForegroundWindow(int(hwnd))
                return True
        except Exception:
            pass
        return False

    def _set_port(self, port: int) -> None:
        self.port = int(port)
        self.app_url = f"http://127.0.0.1:{self.port}"

    def ensure_backend_running(self) -> None:
        if self.desktop_mode == "remote" and (self.remote_url or self.remote_tailscale_url):
            from backend.services.desktop_mode import resolve_reachable_remote_url

            active_url, route = resolve_reachable_remote_url(
                self.remote_url,
                self.remote_tailscale_url,
                pair_token=self.remote_pair_token,
                timeout_s=2.5,
            )
            self.app_url = active_url
            self.remote_route = route
            self.owns_server = False
            logging.info(
                "SpoolPilot Desktop running in THIN-CLIENT REMOTE MODE -> %s (route=%s, local backend skipped).",
                self.app_url,
                route,
            )
            return
        if is_port_open(self.port):
            run_title, run_ver = inspect_running_backend(self.port)
            same_build = run_title == "SpoolPilot" and run_ver == APP_VERSION
            if same_build:
                try:
                    from backend.updater import get_installed_build_info

                    own_bi = get_installed_build_info(APP_VERSION)
                    r_st = httpx.get(f"http://127.0.0.1:{self.port}/api/updater/status", timeout=1.5)
                    if r_st.status_code == 200:
                        st_j = r_st.json() or {}
                        run_ch = str(st_j.get("installed_channel") or "").strip().lower()
                        run_sha = str(st_j.get("installed_sha") or "").strip().lower()[:7]
                        run_data_hash = str(st_j.get("data_dir_hash") or "").strip().lower()
                        own_ch = str(own_bi.get("channel") or "").strip().lower()
                        own_sha = str(own_bi.get("commit_sha") or "").strip().lower()[:7]
                        own_data_hash = _data_dir_fingerprint(get_data_dir())
                        if (
                            (run_ch and own_ch and run_ch != own_ch)
                            or (run_sha and own_sha and run_sha != own_sha)
                            or (run_data_hash and run_data_hash != own_data_hash)
                        ):
                            same_build = False
                except Exception as exc:
                    logging.debug("Updater build-info probe skipped: %s", exc)
            if same_build:
                logging.info("Matching SpoolPilot v%s backend already running on port %d — attaching UI.", APP_VERSION, self.port)
                return
            is_ours = str(run_title or "").strip().lower() in ("spoolpilot", "bambuspool", "bambuspool ultimate")
            if is_ours:
                logging.warning(
                    "Stale backend detected on port %d (title=%r, version=%r != %r) — replacing with fresh v%s server.",
                    self.port,
                    run_title,
                    run_ver,
                    APP_VERSION,
                    APP_VERSION,
                )
                _terminate_stale_server_on_port(self.port, allow_python=True)
                if is_port_open(self.port):
                    fallback_port = _find_free_local_port(self.port + 1)
                    logging.warning("Port %d still busy after stale takeover attempt; starting v%s on fallback port %d.", self.port, APP_VERSION, fallback_port)
                    self._set_port(fallback_port)
            else:
                fallback_port = _find_free_local_port(self.port + 1)
                logging.warning(
                    "Port %d is occupied by an unrelated service (title=%r); starting SpoolPilot on fallback port %d.",
                    self.port,
                    run_title,
                    fallback_port,
                )
                self._set_port(fallback_port)
        self.owns_server = True
        cfg = uvicorn.Config(fastapi_app, host="0.0.0.0", port=self.port, log_config=None, access_log=False)
        self.uvicorn_server = uvicorn.Server(cfg)
        t = threading.Thread(target=self.uvicorn_server.run, name="spoolpilot-uvicorn", daemon=True)
        self._server_thread = t
        t.start()
        for _ in range(40):
            if is_port_open(self.port):
                break
            if not t.is_alive():
                logging.error("Embedded uvicorn server exited prematurely while binding port %d.", self.port)
                break
            time.sleep(0.2)

    def load_tray_image(self) -> Image.Image:
        for candidate in (
            BUNDLE_DIR / "assets" / "bambuspool.png",
            BUNDLE_DIR / "assets" / "bambuspool.ico",
        ):
            if candidate.is_file():
                return Image.open(candidate).convert("RGBA").resize((64, 64))
        return Image.new("RGBA", (64, 64), (0, 174, 66, 255))

    def show_window(self, *_args) -> None:
        if self.window is not None:
            self.window.show()
            self.window.restore()



    def _read_desktop_db_prefs(self) -> tuple[dict[str, str], str]:
        prefs: dict[str, str] = {}
        active_drv = "bambu"
        try:
            import sqlite3
            from backend.db import get_db_path

            db_p = get_db_path()
            if db_p.is_file():
                conn = sqlite3.connect(str(db_p), timeout=3.0)
                try:
                    for k, v in conn.execute(
                        "SELECT key, value FROM settings WHERE key IN ('backup_local_dir',)"
                    ).fetchall():
                        prefs[str(k)] = str(v or "")
                    row = conn.execute("SELECT driver_type FROM printers WHERE is_active = 1 LIMIT 1").fetchone()
                    if row and row[0]:
                        active_drv = str(row[0]).strip().lower() or "bambu"
                finally:
                    conn.close()
        except Exception as exc:
            logging.debug("Failed reading desktop DB prefs: %s", exc)
        return prefs, active_drv

    def reveal_in_explorer(self, raw_path: str) -> dict[str, Any]:
        prefs, _ = self._read_desktop_db_prefs()
        return reveal_path_in_windows_explorer(raw_path, settings=prefs)

    def sync_cloud_now(self, *_args) -> None:
        def _bg() -> None:
            try:
                httpx.post(f"{self.app_url}/api/cloud/sync", headers=self._remote_headers(), timeout=20.0)
            except Exception as exc:
                logging.warning("Background cloud sync request failed: %s", exc)
        threading.Thread(target=_bg, daemon=True).start()


    def open_in_browser(self, *_args) -> None:
        webbrowser.open(self.app_url)

    def _shutdown_backend_gracefully(self) -> None:
        with self._shutdown_lock:
            if self._shutdown_done:
                return
            self._shutdown_done = True
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        if self.owns_server and self.uvicorn_server is not None:
            self.uvicorn_server.should_exit = True
            if self._server_thread is not None and self._server_thread.is_alive():
                try:
                    # Wait up to 16s so PrinterHub.stop() can finish flushing runtime + pending print finalizations!
                    self._server_thread.join(timeout=16.0)
                except Exception as exc:
                    logging.debug("Updater build-info probe skipped: %s", exc)

    def quit_app(self, *_args, from_closing: bool = False) -> None:
        if self.quitting:
            return
        self.quitting = True
        if not from_closing and self.window is not None:
            try:
                self.window.destroy()
            except Exception:
                pass
        self._shutdown_backend_gracefully()
        if not from_closing:
            try:
                logging.shutdown()
            except Exception:
                pass
            os._exit(0)

    def _tray_live_updater_loop(self) -> None:
        time.sleep(3.0)
        taskbar = WindowsTaskbarProgress(WINDOW_TITLE)
        while not self.quitting:
            try:
                r = httpx.get(f"{self.app_url}/api/dashboard", headers=self._remote_headers(), timeout=4.0)
                if r.status_code == 200:
                    dash = r.json()
                    pr = dash.get("printer") or {}
                    st_cfg = dash.get("settings") or {}
                    lang = str(st_cfg.get("language") or "en").lower()
                    is_pl = lang == "pl"
                    cool_thr = float(st_cfg.get("bed_cooled_temp_c") or 35.0)
                    self._close_to_tray = bool(st_cfg.get("close_to_tray", True))
                    st = (pr.get("gcode_state") or "IDLE").upper()
                    pct = int(pr.get("progress_pct") or 0)
                    bed = float(pr.get("bed_temp") or 0.0)
                    noz = float(pr.get("nozzle_temp") or 0.0)
                    eta = int(pr.get("remaining_minutes") or 0)
                    job = str(pr.get("subtask_name") or "").strip()
                    cloud_info = dash.get("cloud") or {}
                    cloud_expired = bool(cloud_info.get("session_expired"))
                    taskbar.update(st, pct)
                    if self.tray is not None and self.base_icon is not None:
                        if getattr(self, "_last_tray_lang", None) != is_pl:
                            try:
                                self.tray.menu = self._build_tray_menu(is_pl)
                                self.tray.update_menu()
                                self._last_tray_lang = is_pl
                            except Exception:
                                pass
                        icon_sig = (st, pct if st in ("RUNNING", "PREPARE", "PAUSE") else 0, int(round(bed)) if bed > cool_thr else 0)
                        if getattr(self, "_last_tray_icon_sig", None) != icon_sig:
                            self.tray.icon = render_dynamic_tray_icon(self.base_icon, st, pct, bed, cool_thr)
                            self._last_tray_icon_sig = icon_sig
                        if cloud_expired:
                            self.tray.title = (
                                "SpoolPilot: ⚠️ Sesja Bambu Cloud wygasła — zaloguj się ponownie"
                                if is_pl
                                else "SpoolPilot: ⚠️ Bambu Cloud session expired — sign in again"
                            )[:120]
                        elif st in ("RUNNING", "PREPARE", "PAUSE"):
                            eta_txt = f"{eta // 60}h {eta % 60}m" if eta >= 60 else f"{eta}m"
                            job_part = f" • {job[:28]}" if job else ""
                            self.tray.title = (
                                f"SpoolPilot: {pct}% (~{eta_txt}){job_part} | Stół {bed:.0f}°C"
                                if is_pl
                                else f"SpoolPilot: {pct}% (~{eta_txt}){job_part} | Bed {bed:.0f}°C"
                            )[:120]
                        elif st == "FINISH" and bed > cool_thr:
                            self.tray.title = (
                                f"SpoolPilot: Studzenie stołu ({bed:.0f}°C) | Dysza {noz:.0f}°C"
                                if is_pl
                                else f"SpoolPilot: Cooling Bed ({bed:.0f}°C) | Nozzle {noz:.0f}°C"
                            )[:120]
                        else:
                            self.tray.title = (
                                f"SpoolPilot: ☁️ Gotowa | Stół {bed:.0f}°C Dysza {noz:.0f}°C"
                                if is_pl
                                else f"SpoolPilot: ☁️ Ready | Bed {bed:.0f}°C Nozzle {noz:.0f}°C"
                            )[:120]
            except Exception as exc:
                logging.debug("Tray live update poll error: %s", exc)
            time.sleep(8.0)

    def _detect_saved_lang(self) -> str:
        try:
            import sqlite3

            db_f = get_db_path()
            if db_f.is_file():
                con = sqlite3.connect(str(db_f))
                try:
                    row = con.execute("SELECT value FROM settings WHERE key = 'language' LIMIT 1").fetchone()
                    if row and row[0]:
                        return str(row[0]).strip().lower()
                finally:
                    con.close()
        except Exception:
            pass
        return "en"

    @staticmethod
    def _window_state_path() -> Path:
        return get_data_dir() / "window_state.json"

    @classmethod
    def load_window_state(cls) -> dict[str, int | None]:
        defaults: dict[str, int | None] = {"width": 1460, "height": 920, "x": None, "y": None}
        try:
            import json

            p = cls._window_state_path()
            if not p.is_file():
                return defaults
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return defaults
            w = max(960, min(3840, int(raw.get("width") or 1460)))
            h = max(620, min(2160, int(raw.get("height") or 920)))
            x_raw = raw.get("x")
            y_raw = raw.get("y")
            x = max(0, min(3400, int(x_raw))) if x_raw is not None else None
            y = max(0, min(1800, int(y_raw))) if y_raw is not None else None
            return {"width": w, "height": h, "x": x, "y": y}
        except Exception:
            return defaults

    @classmethod
    def save_window_state(cls, width: int | None, height: int | None, x: int | None = None, y: int | None = None) -> None:
        try:
            import json

            cur = cls.load_window_state()
            if width is not None and int(width) >= 960:
                cur["width"] = max(960, min(3840, int(width)))
            if height is not None and int(height) >= 620:
                cur["height"] = max(620, min(2160, int(height)))
            if x is not None and -50 <= int(x) <= 3400:
                cur["x"] = max(0, int(x))
            if y is not None and -50 <= int(y) <= 1800:
                cur["y"] = max(0, int(y))
            p = cls._window_state_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(cur, indent=2), encoding="utf-8")
        except Exception as exc:
            logging.debug("Failed saving window_state.json: %s", exc)

    def _capture_current_window_state(self) -> None:
        if self.window is None:
            return
        try:
            self.save_window_state(
                getattr(self.window, "width", None),
                getattr(self.window, "height", None),
                getattr(self.window, "x", None),
                getattr(self.window, "y", None),
            )
        except Exception:
            pass

    def _on_window_resized(self, width: int, height: int) -> None:
        self.save_window_state(width, height)

    def _on_window_moved(self, x: int, y: int) -> None:
        self.save_window_state(None, None, x, y)

    @staticmethod
    def _legacy_startup_links() -> list[Path]:
        appdata = os.environ.get("APPDATA") or ""
        if not appdata:
            return []
        startup_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        return [startup_dir / "SpoolPilot.lnk", startup_dir / "BambuSpool.lnk"]

    @classmethod
    def is_windows_autostart_enabled(cls) -> bool:
        if sys.platform != "win32":
            return False
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as k:
                val, _ = winreg.QueryValueEx(k, "SpoolPilot")
                if str(val or "").strip():
                    return True
        except Exception:
            pass
        for lnk in cls._legacy_startup_links():
            if lnk.name == "SpoolPilot.lnk" and lnk.is_file():
                return True
        return False

    def toggle_windows_autostart(self, *_args) -> None:
        if sys.platform != "win32":
            return
        try:
            import winreg  # type: ignore[import-not-found]

            currently_on = self.is_windows_autostart_enabled()
            # Always clean up legacy Startup folder shortcuts and old BambuSpool Run key to prevent double-launches
            for lnk in self._legacy_startup_links():
                try:
                    if lnk.is_file():
                        lnk.unlink()
                except OSError:
                    pass
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
                try:
                    winreg.DeleteValue(k, "BambuSpool")
                except FileNotFoundError:
                    pass
                if currently_on:
                    try:
                        winreg.DeleteValue(k, "SpoolPilot")
                    except FileNotFoundError:
                        pass
                else:
                    cmd = (
                        f'"{sys.executable}" --minimized'
                        if getattr(sys, "frozen", False)
                        else f'"{sys.executable}" "{Path(__file__).resolve()}" --minimized'
                    )
                    winreg.SetValueEx(k, "SpoolPilot", 0, winreg.REG_SZ, cmd)
            if self.tray is not None:
                self.tray.update_menu()
        except Exception as exc:
            logging.warning("Toggle Windows autostart failed: %s", exc)

    def _build_tray_menu(self, is_pl: bool):
        items = [
            pystray.MenuItem("Otwórz SpoolPilot" if is_pl else "Open SpoolPilot", self.show_window, default=True),
            pystray.MenuItem("☁️ Synchronizuj chmurę" if is_pl else "☁️ Sync Cloud History", self.sync_cloud_now),
        ]
        if self.desktop_mode == "remote":
            items.append(
                pystray.MenuItem(
                    f"📡 Zdalny: {self.app_url}" if is_pl else f"📡 Remote: {self.app_url}",
                    None,
                    enabled=False,
                )
            )
            items.append(
                pystray.MenuItem(
                    "💻 Przełącz na lokalny serwer PC" if is_pl else "💻 Switch back to Local PC Server",
                    self.switch_to_local_mode_from_tray,
                )
            )
        if sys.platform == "win32":
            items.append(
                pystray.MenuItem(
                    "🚀 Autostart z Windows (w zasobniku)" if is_pl else "🚀 Start with Windows (Tray)",
                    self.toggle_windows_autostart,
                    checked=lambda _item: self.is_windows_autostart_enabled(),
                )
            )
        items.extend(
            [
                pystray.MenuItem("🌐 Otwórz w przeglądarce" if is_pl else "🌐 Open in Web Browser", self.open_in_browser),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Zamknij całkowicie" if is_pl else "Quit SpoolPilot", self.quit_app),
            ]
        )
        return pystray.Menu(*items)

    def start_tray(self) -> None:
        if pystray is None:
            return
        self.base_icon = self.load_tray_image()
        is_pl = self._detect_saved_lang() == "pl"
        self._last_tray_lang = is_pl
        menu = self._build_tray_menu(is_pl)
        self.tray = pystray.Icon("SpoolPilot", self.base_icon, WINDOW_TITLE, menu)
        threading.Thread(target=self.tray.run, name="spoolpilot-tray", daemon=True).start()
        threading.Thread(target=self._tray_live_updater_loop, name="spoolpilot-tray-live", daemon=True).start()

    def on_closing(self) -> bool:
        self._capture_current_window_state()
        if self.quitting:
            return True
        if self.tray is None or not getattr(self, "_close_to_tray", True):
            threading.Thread(
                target=lambda: self.quit_app(from_closing=True),
                name="spoolpilot-close-quit",
                daemon=True,
            ).start()
            return True
        if self.window is not None:
            self.window.hide()
        return False

    def _launch_standalone_app_window(self) -> subprocess.Popen[Any] | None:
        """Fallback native-style frameless app window (msedge/chrome --app=...) with zero URL bar or browser tabs."""
        if sys.platform != "win32":
            return None
        ws = self.load_window_state()
        candidates = [
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
        app_profile = get_data_dir() / "desktop_app_profile"
        app_profile.mkdir(parents=True, exist_ok=True)
        for exe in candidates:
            if exe.is_file():
                try:
                    return subprocess.Popen(
                        [
                            str(exe),
                            f"--app={self.app_url}",
                            f"--user-data-dir={app_profile}",
                            f"--window-size={ws['width']},{ws['height']}",
                            "--no-first-run",
                            "--no-default-browser-check",
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except Exception as exc:
                    logging.warning("Standalone --app launch failed for %s: %s", exe, exc)
        return None

    def _serve_in_browser_fallback(self) -> None:
        app_proc = None
        if not self.start_minimized:
            app_proc = self._launch_standalone_app_window()
            if app_proc is None:
                try:
                    webbrowser.open(self.app_url)
                except Exception:
                    pass
        try:
            while not self.quitting:
                if app_proc is not None and app_proc.poll() is not None and (self.tray is None or not getattr(self, "_close_to_tray", True)):
                    self.quit_app()
                    break
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.quit_app()

    def run(self) -> None:
        setup_logging()
        if not self._acquire_single_instance_mutex():
            logging.info("Another SpoolPilot desktop instance is already running — focusing existing window and exiting.")
            if not self.start_minimized:
                self._focus_existing_window()
            return
        self.ensure_backend_running()
        self.start_tray()

        if webview is None:
            logging.warning("pywebview is not available — launching standalone desktop app window for %s.", self.app_url)
            self._serve_in_browser_fallback()
            return

        try:
            import re as _re
            webview.settings["ALLOW_DOWNLOADS"] = True
            _wv_args = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS") or ""
            _dbg_port_m = _re.search(r"--remote-debugging-port=(\d+)", _wv_args)
            if _dbg_port_m:
                webview.settings["REMOTE_DEBUGGING_PORT"] = int(_dbg_port_m.group(1))
                webview.settings["OPEN_DEVTOOLS_IN_DEBUG"] = False
                logging.info("WebView2 CI remote debugging enabled on port %s", _dbg_port_m.group(1))
        except Exception:
            pass

        try:
            ws = self.load_window_state()
            win_kwargs: dict[str, Any] = {
                "title": WINDOW_TITLE,
                "url": self.app_url,
                "width": int(ws["width"] or 1460),
                "height": int(ws["height"] or 920),
                "min_size": (960, 620),
                "hidden": self.start_minimized,
                "background_color": "#0a0e13",
                "text_select": True,
                "js_api": self.js_api,
            }
            if ws["x"] is not None and ws["y"] is not None:
                win_kwargs["x"] = int(ws["x"])
                win_kwargs["y"] = int(ws["y"])
            self.window = webview.create_window(**win_kwargs)
            self.window.events.closing += self.on_closing
            if sys.platform == "win32":
                def _on_win_shown() -> None:
                    try:
                        hwnd = ctypes.windll.user32.FindWindowW(None, WINDOW_TITLE)
                        if hwnd:
                            _apply_windows_dark_titlebar(int(hwnd), True)
                    except Exception:
                        pass
                try:
                    self.window.events.shown += _on_win_shown
                except Exception:
                    pass
            try:
                self.window.events.resized += self._on_window_resized
                self.window.events.moved += self._on_window_moved
            except Exception:
                pass
            if sys.platform == "win32":
                _wv_debug_mode = "--remote-debugging-port=" in (os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS") or "")
                _wv_storage = str(get_data_dir() / "webview2_data")
                try:
                    if _wv_debug_mode:
                        webview.start(gui="edgechromium", debug=True, private_mode=False, storage_path=_wv_storage)
                    else:
                        webview.start(gui="edgechromium")
                except Exception as edge_exc:
                    logging.exception("WebView2 (edgechromium) failed (%s) — retrying default pywebview backend.", edge_exc)
                    webview.start()
            else:
                webview.start()
        except Exception as exc:
            logging.exception("Embedded WebView failed (%s) — falling back to standalone app window at %s.", exc, self.app_url)
            self._serve_in_browser_fallback()
        finally:
            self._capture_current_window_state()
            self.quitting = True
            self._shutdown_backend_gracefully()


def run_headless_smoke_test() -> int:
    """Headless self-verification for compiled `SpoolPilot.exe` on a clean isolated `SPOOLPILOT_DATA_DIR`."""
    import json
    import sqlite3

    setup_logging()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        test_port = s.getsockname()[1]

    cfg = uvicorn.Config(fastapi_app, host="127.0.0.1", port=test_port, log_config=None, access_log=False)
    srv = uvicorn.Server(cfg)
    t = threading.Thread(target=srv.run, name="bambuspool-smoke-uvicorn", daemon=True)
    t.start()

    base = f"http://127.0.0.1:{test_port}"
    result: dict[str, Any] = {
        "ok": False,
        "version": APP_VERSION,
        "frozen": bool(getattr(sys, "frozen", False)),
        "bundle_dir": str(BUNDLE_DIR),
        "data_dir": str(get_data_dir()),
        "port": test_port,
        "checks": {},
    }
    try:
        ready = False
        for _ in range(50):
            if is_port_open(test_port):
                ready = True
                break
            time.sleep(0.15)
        if not ready:
            raise RuntimeError("Uvicorn server did not bind within timeout")

        with httpx.Client(timeout=10.0) as client:
            r_html = client.get(f"{base}/")
            r_dash = client.get(f"{base}/api/dashboard")
            r_spools = client.get(f"{base}/api/spools")
            r_gs = client.get(f"{base}/api/gcode-studio/catalog")
            r_bkp = client.get(f"{base}/api/backups/overview")

        dash_json = r_dash.json()
        ctrl = DesktopController(start_minimized=True)
        icon = render_dynamic_tray_icon(ctrl.load_tray_image(), "RUNNING", 42, 60.0)

        db_f = get_db_path()
        con = sqlite3.connect(str(db_f))
        try:
            qc = con.execute("PRAGMA quick_check;").fetchone()[0]
            cc = con.execute("SELECT COUNT(*) FROM color_catalog;").fetchone()[0]
        finally:
            con.close()

        win_webview_ok = True
        if sys.platform == "win32":
            win_webview_ok = webview is not None
            if win_webview_ok:
                try:
                    import importlib

                    importlib.import_module("webview.platforms.winforms")
                    importlib.import_module("webview.platforms.edgechromium")
                except Exception as wv_exc:
                    win_webview_ok = False
                    result["webview_import_error"] = str(wv_exc)

        checks = {
            "root_html_200": r_html.status_code == 200 and "SpoolPilot" in r_html.text,
            "dashboard_200": r_dash.status_code == 200 and isinstance(dash_json, dict),
            "default_language_en": str((dash_json.get("settings") or {}).get("language") or "") == "en",
            "spools_200": r_spools.status_code == 200,
            "gcode_studio_catalog_200": r_gs.status_code == 200 and bool(r_gs.json().get("presets")),
            "backups_overview_200": r_bkp.status_code == 200 and r_bkp.json().get("ok") is True,
            "tray_icon_rendered": icon.size == (64, 64),
            "sqlite_quick_check_ok": qc == "ok",
            "seeded_color_catalog": int(cc) >= 40,
            "clean_empty_install": len(dash_json.get("spools") or []) == 0,
            "native_webview_ready": win_webview_ok,
        }
        result["checks"] = checks
        result["ok"] = all(checks.values())
    except Exception as exc:
        result["error"] = str(exc)
    finally:
        srv.should_exit = True
        t.join(timeout=4.0)

    out_file = get_data_dir() / "smoke_test_result.json"
    out_file.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    if sys.stdout is not None:
        try:
            print("SMOKE_TEST_RESULT:", json.dumps(result, ensure_ascii=False), flush=True)
        except Exception:
            pass
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    if "--smoke-test" in sys.argv:
        sys.exit(run_headless_smoke_test())
    minimized = "--minimized" in sys.argv
    force_local = "--local" in sys.argv
    cli_remote = ""
    for _idx, _arg in enumerate(sys.argv[1:], start=1):
        if _arg.startswith("--remote-url="):
            cli_remote = _arg.split("=", 1)[1].strip()
        elif _arg == "--remote-url" and _idx + 1 < len(sys.argv):
            cli_remote = sys.argv[_idx + 1].strip()
    DesktopController(start_minimized=minimized, cli_remote_url=cli_remote, force_local=force_local).run()
