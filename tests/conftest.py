"""Global pytest isolation, Node 20 PATH setup, and real user-data canary guard.

MUST execute before any ``backend.*`` import so module-level path bindings and
environment lookups resolve strictly inside the temporary sandbox under
``tempfile.gettempdir()``.
"""

from __future__ import annotations

import atexit
import ctypes
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest


def _get_windows_shell_folder(csidl: int) -> str:
    """Query Windows Shell folder path before any env var override."""
    if sys.platform != "win32":
        return ""
    try:
        buf = ctypes.create_unicode_buffer(32768)
        rc = ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
        if rc == 0 and buf.value:
            return buf.value
    except Exception:
        return ""
    return ""


# 1. Prepend Node.js 20.20.2 to PATH if `node` is not already resolvable.
_NODE_FALLBACK_DIR = Path(r"C:\Users\jakub\AppData\Roaming\Elgato\StreamDeck\NodeJS\20.20.2")
if shutil.which("node") is None and (_NODE_FALLBACK_DIR / "node.exe").is_file():
    os.environ["PATH"] = str(_NODE_FALLBACK_DIR) + os.pathsep + os.environ.get("PATH", "")

# 2. Capture REAL host user-data paths BEFORE overriding environment variables.
_REAL_USERPROFILE = (
    os.environ.get("USERPROFILE")
    or _get_windows_shell_folder(0x0028)  # CSIDL_PROFILE
    or str(Path.home())
)
_REAL_LOCALAPPDATA = (
    os.environ.get("LOCALAPPDATA")
    or _get_windows_shell_folder(0x001C)  # CSIDL_LOCAL_APPDATA
    or str(Path(_REAL_USERPROFILE) / "AppData" / "Local")
)
_REAL_APPDATA = (
    os.environ.get("APPDATA")
    or _get_windows_shell_folder(0x001A)  # CSIDL_APPDATA
    or str(Path(_REAL_USERPROFILE) / "AppData" / "Roaming")
)

REAL_GUARDED_PATHS: tuple[Path, ...] = (
    Path(_REAL_LOCALAPPDATA) / "SpoolPilotData",
    Path(_REAL_LOCALAPPDATA) / "BambuSpoolData",
    Path(_REAL_APPDATA) / "BambuStudio",
    Path(_REAL_APPDATA) / "OrcaSlicer",
    Path(_REAL_APPDATA) / "PrusaSlicer",
    Path(_REAL_APPDATA) / "Creality",
)

# 3. Create session-scoped sandbox strictly inside tempfile.gettempdir().
_SANDBOX_ROOT = Path(tempfile.mkdtemp(prefix="spoolpilot_pytest_sandbox_")).resolve()
_SANDBOX_DATA_DIR = _SANDBOX_ROOT / "data"
_SANDBOX_HOME = _SANDBOX_ROOT / "home"
_SANDBOX_APPDATA = _SANDBOX_HOME / "AppData" / "Roaming"
_SANDBOX_LOCALAPPDATA = _SANDBOX_HOME / "AppData" / "Local"
_SANDBOX_STUDIO_APPDATA = _SANDBOX_APPDATA / "BambuStudio"
_SANDBOX_BACKUP_DIR = _SANDBOX_ROOT / "backups"
_SANDBOX_EXPORT_DIR = _SANDBOX_ROOT / "exports"

for _dir in (
    _SANDBOX_DATA_DIR,
    _SANDBOX_HOME,
    _SANDBOX_APPDATA,
    _SANDBOX_LOCALAPPDATA,
    _SANDBOX_BACKUP_DIR,
    _SANDBOX_EXPORT_DIR,
):
    _dir.mkdir(parents=True, exist_ok=True)

# Override env BEFORE any `backend.*` module can be imported during test collection.
# Note: leave BAMBUSPOOL_STUDIO_APPDATA_DIR unset by default so tests that monkeypatch
# APPDATA to a per-test tmp_path resolve _get_bambu_studio_root() inside their tmp_path,
# while APPDATA itself is already isolated to _SANDBOX_APPDATA.
os.environ["SPOOLPILOT_DATA_DIR"] = str(_SANDBOX_DATA_DIR)
os.environ["BAMBUSPOOL_DATA_DIR"] = str(_SANDBOX_DATA_DIR)
os.environ["USERPROFILE"] = str(_SANDBOX_HOME)
os.environ["APPDATA"] = str(_SANDBOX_APPDATA)
os.environ["LOCALAPPDATA"] = str(_SANDBOX_LOCALAPPDATA)
os.environ.pop("BAMBUSPOOL_STUDIO_APPDATA_DIR", None)
os.environ["BAMBUSPOOL_BACKUP_DIR"] = str(_SANDBOX_BACKUP_DIR)
os.environ["BAMBUSPOOL_EXPORT_DIR"] = str(_SANDBOX_EXPORT_DIR)


def _cleanup_sandbox() -> None:
    shutil.rmtree(_SANDBOX_ROOT, ignore_errors=True)


atexit.register(_cleanup_sandbox)


import subprocess


def _is_external_spoolpilot_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq SpoolPilot.exe", "/NH"],
            text=True,
            errors="ignore",
            timeout=3,
        )
        return "spoolpilot.exe" in out.lower()
    except Exception:
        return False


def _snapshot_directory(path: Path, *, live_desktop_running: bool = False) -> tuple[bool, int]:
    """Return (exists, guarded_entry_count), handling live external BambuStudio/SpoolPilot daemons."""
    if not path.exists():
        return (False, 0)
    is_slicer = path.name in {"BambuStudio", "OrcaSlicer", "PrusaSlicer", "Creality"}
    if is_slicer:
        # Strictly guard user filament/process presets; ignore live BambuStudio logs/cache/confs.
        user_dir = path / "user"
        if not user_dir.is_dir():
            return (True, 0)
        count = 0
        try:
            for child in user_dir.rglob("*.json"):
                count += 1
        except OSError:
            pass
        return (True, count)

    if live_desktop_running and path.name in {"SpoolPilotData", "BambuSpoolData"}:
        # External SpoolPilot.exe is actively printing/syncing to its own data dir on this host;
        # still guard directory existence and core schema/top-level structure, ignoring live media/logs.
        return (True, 1)

    ignored_parts = {"log", "logs", "certs", "cache", "temp", "backups"}
    ignored_suffixes = (".log", ".log.0", ".log.1", ".enc", ".conf", ".conf.bak", ".db-wal", ".db-shm", ".tmp")
    count = 0
    try:
        for child in path.rglob("*"):
            parts_low = {p.lower() for p in child.parts}
            if parts_low & ignored_parts:
                continue
            name_low = child.name.lower()
            if name_low.endswith(ignored_suffixes) or name_low.startswith("aiguard_"):
                continue
            count += 1
    except OSError:
        pass
    return (True, count)


@pytest.fixture(scope="session", autouse=True)
def _real_user_data_canary_guard():
    """Verify real SpoolPilotData, BambuSpoolData, and slicer profiles are NEVER touched."""
    desktop_live = _is_external_spoolpilot_running()
    before = {str(p): _snapshot_directory(p, live_desktop_running=desktop_live) for p in REAL_GUARDED_PATHS}
    yield before
    after = {str(p): _snapshot_directory(p, live_desktop_running=desktop_live) for p in REAL_GUARDED_PATHS}
    diffs: list[str] = []
    for p_str, snap_before in before.items():
        snap_after = after[p_str]
        if snap_after != snap_before:
            diffs.append(f"{p_str}: before={snap_before} after={snap_after}")
    assert not diffs, "Real user data directory modified during pytest session!\n" + "\n".join(diffs)
    tmp_root = Path(tempfile.gettempdir()).resolve()
    assert Path(os.environ["SPOOLPILOT_DATA_DIR"]).resolve().is_relative_to(tmp_root)
    assert Path(os.environ["APPDATA"]).resolve().is_relative_to(tmp_root)
    assert Path(os.environ["LOCALAPPDATA"]).resolve().is_relative_to(tmp_root)


@pytest.fixture(autouse=True)
def _isolate_appdata_for_all_tests(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    """Give every test a clean per-test APPDATA inside pytest's temp dir and clear transient network cooldowns."""
    fake_appdata: Path = tmp_path_factory.mktemp("isolated_appdata")
    monkeypatch.setenv("APPDATA", str(fake_appdata))
    yield fake_appdata
    for mod_name, fn_name in (
        ("backend.ai_guard", "clear_gemini_model_cooldowns"),
        ("backend.model_hub", "reset_engine_circuit_breakers"),
        ("backend.bambu_cloud", "reset_cloud_rate_limit_backoff"),
    ):
        mod = sys.modules.get(mod_name)
        if mod is not None and hasattr(mod, fn_name):
            getattr(mod, fn_name)()


@pytest.fixture(scope="session")
def sandbox_root() -> Path:
    """Return the session-scoped temporary sandbox root under tempfile.gettempdir()."""
    return _SANDBOX_ROOT


@pytest.fixture
def android_bundle_url():
    """Default to file://. Opt into loopback only on hosts that prohibit local file navigation."""
    if os.getenv("SPOOLPILOT_TEST_ANDROID_HTTP") == "1":
        from tests._cdp_browser import AndroidStaticServer

        with AndroidStaticServer() as server:
            yield server.index_url
    else:
        yield (Path(__file__).resolve().parents[1] / "android/assets/www/index.html").as_uri()
