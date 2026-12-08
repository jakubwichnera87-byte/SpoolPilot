"""Regression tests preventing temp sandboxes / tests from:
1. Writing or rotating backups inside the user's real Documents / Google Drive / OneDrive folders.
2. Launching the real Windows Inno Setup installer from a temporary SPOOLPILOT_DATA_DIR sandbox
   (even when PYTEST_CURRENT_TEST is unset, e.g., standalone fuzzers) or leaking temp env vars
   into the spawned installer / relaunched SpoolPilot.exe.
3. Allowing frozen SpoolPilot.exe to inherit a temp SPOOLPILOT_DATA_DIR/BAMBUSPOOL_DATA_DIR or
   attach its UI to a backend serving a different data_dir on port 8090.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

import desktop_app
from backend import backup_sync, db as db_mod, main as main_mod, updater


def test_backup_sync_isolated_in_temp_runtime_even_without_pytest_env(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "sandbox_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.delenv("BAMBUSPOOL_BACKUP_DIR", raising=False)
    monkeypatch.delenv("BAMBUSPOOL_EXPORT_DIR", raising=False)
    # Simulate a standalone script (no PYTEST_CURRENT_TEST) pointing at a temp data dir
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)

    assert backup_sync._is_isolated_temp_runtime() is True
    assert backup_sync.get_default_backups_dir() == data_dir / "backups"
    assert backup_sync.get_default_exports_dir() == data_dir / "exports"

    # Guard: cloud detector must never be used to write into real user folders during temp sandbox runs
    real_docs = Path.home() / "Documents" / "BambuSpool_Backups"
    asyncio.run(db_mod.init_db())
    res = asyncio.run(backup_sync.run_backup_now())
    assert res["ok"] is True
    assert res["saved_paths"]
    for sp in res["saved_paths"]:
        p = Path(sp).resolve()
        assert p.is_relative_to(data_dir.resolve()), f"Backup escaped temp sandbox to {p}"
        assert not p.is_relative_to(real_docs.resolve()) if real_docs.exists() else True

    listed = backup_sync.list_existing_backups()
    assert listed
    for item in listed:
        assert Path(item["path"]).resolve().is_relative_to(data_dir.resolve())


def test_updater_sanitizes_temp_env_and_refuses_real_install_from_temp_dir(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "fuzz_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_BACKUP_DIR", str(tmp_path / "bak"))
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)

    # 1. _sanitized_installer_env strips temp overrides while keeping non-temp custom paths
    clean = updater._sanitized_installer_env()
    assert "SPOOLPILOT_DATA_DIR" not in clean
    assert "BAMBUSPOOL_DATA_DIR" not in clean
    assert "BAMBUSPOOL_BACKUP_DIR" not in clean

    custom_non_temp = str(Path(__file__).resolve().parent)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", custom_non_temp)
    clean_custom = updater._sanitized_installer_env()
    assert clean_custom.get("SPOOLPILOT_DATA_DIR") == custom_non_temp

    # 2. install_windows_update never launches the installer from a temp sandbox even with dry_run=False
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    asyncio.run(db_mod.init_db())

    launched: list[list[str]] = []
    monkeypatch.setattr(updater, "_launch_detached_installer", lambda cmd: launched.append(cmd))

    async def fake_stream(url, dest_path, current_version, **kwargs):
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(b"MZfakeinstaller")
        return dest_path

    monkeypatch.setattr(updater, "_stream_verified_download", fake_stream)
    good_url = f"https://github.com/{updater.GITHUB_REPO}/releases/download/v8.3.90/SpoolPilot_Setup_v8.3.90.exe"
    res = asyncio.run(
        updater.install_windows_update(
            "8.3.89",
            printer_gcode_state="IDLE",
            force_download_url=good_url,
            dry_run=False,
        )
    )
    assert res["ok"] is True
    assert res["launched"] is False
    assert res["dry_run"] is True
    assert launched == []


def test_desktop_app_blocks_frozen_temp_data_dir_and_rejects_mismatched_backend_data_dir(
    tmp_path: Path, monkeypatch
) -> None:
    tmp_data = tmp_path / "leaked_temp_data"
    tmp_data.mkdir(parents=True, exist_ok=True)

    # Frozen normal run strips temp SPOOLPILOT_DATA_DIR / BAMBUSPOOL_DATA_DIR
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_data))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_data))
    monkeypatch.delenv("SPOOLPILOT_ALLOW_TEMP_DATA_DIR", raising=False)
    desktop_app._sanitize_frozen_temp_data_dir_env(argv=["SpoolPilot.exe"], is_frozen=True)
    assert "SPOOLPILOT_DATA_DIR" not in os.environ
    assert "BAMBUSPOOL_DATA_DIR" not in os.environ

    # Smoke-test flag preserves temp data dir
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_data))
    desktop_app._sanitize_frozen_temp_data_dir_env(argv=["SpoolPilot.exe", "--smoke-test"], is_frozen=True)
    assert os.environ.get("SPOOLPILOT_DATA_DIR") == str(tmp_data)

    # /api/updater/status exposes data_dir_hash matching desktop_app._data_dir_fingerprint
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_data))
    asyncio.run(db_mod.init_db())
    with TestClient(main_mod.app) as client:
        r = client.get("/api/updater/status")
        assert r.status_code == 200
        body = r.json()
        expected_hash = hashlib.sha256(
            os.path.normcase(str(tmp_data.resolve())).encode("utf-8")
        ).hexdigest()[:16]
        assert body["data_dir_hash"] == expected_hash
        assert desktop_app._data_dir_fingerprint(tmp_data) == expected_hash

    # DesktopController.ensure_backend_running refuses to attach when running backend serves a different data_dir
    replaced: list[int] = []
    started: list[bool] = []
    port_state = {"open": True}

    monkeypatch.setattr(desktop_app, "is_port_open", lambda _p: port_state["open"])
    monkeypatch.setattr(desktop_app, "inspect_running_backend", lambda _p: ("SpoolPilot", desktop_app.APP_VERSION))

    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "installed_channel": "stable",
                "installed_sha": "",
                "data_dir_hash": "deadbeef00000000",  # different data_dir!
            }

    monkeypatch.setattr(desktop_app.httpx, "get", lambda *a, **kw: _FakeResp())

    def fake_term(port: int, allow_python: bool = False) -> bool:
        replaced.append(port)
        port_state["open"] = False
        return True

    monkeypatch.setattr(desktop_app, "_terminate_stale_server_on_port", fake_term)

    class _FakeServer:
        def __init__(self, _cfg):
            self.should_exit = False

        def run(self):
            started.append(True)
            port_state["open"] = True

    monkeypatch.setattr(desktop_app.uvicorn, "Server", _FakeServer)
    ctrl = desktop_app.DesktopController(start_minimized=True)
    ctrl.ensure_backend_running()
    assert replaced == [ctrl.port], "Must terminate backend running against a different data_dir"
    assert started == [True], "Must start a fresh backend on the expected data_dir"


def test_reveal_explorer_and_downloads_watcher_never_touch_host_in_temp_sandbox(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "sandbox_host_guard"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("BAMBUSPOOL_TEST_NO_EXPLORER", raising=False)

    # 1. reveal_path_in_windows_explorer stays dry_run in temp sandbox (never spawns explorer.exe)
    res = backup_sync.reveal_path_in_windows_explorer(str(data_dir))
    assert res["ok"] is True
    assert res.get("dry_run") is True

    # 2. _poll_windows_downloads_watcher exits immediately without touching real Downloads
    called = []
    monkeypatch.setattr(main_mod, "get_db", lambda: called.append(True))
    asyncio.run(main_mod._poll_windows_downloads_watcher())
    assert called == []

