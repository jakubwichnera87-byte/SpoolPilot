"""v8.3.8: the in-app Windows update must not kill its own installer, and the app must come back afterwards."""

from __future__ import annotations

import re
from pathlib import Path

from backend import updater

ROOT = Path(__file__).resolve().parents[1]


def test_installer_does_not_kill_its_own_process_tree() -> None:
    iss = (ROOT / "installer.iss").read_text(encoding="utf-8")
    kills = re.findall(r"Exec\('taskkill\.exe',\s*'([^']*)'", iss)
    assert kills, "installer should still close running SpoolPilot/BambuSpool"
    for args in kills:
        assert "/T" not in args.split(), f"taskkill {args!r} would also kill the installer (child of SpoolPilot.exe)"


def test_installer_restarts_app_after_silent_update() -> None:
    iss = (ROOT / "installer.iss").read_text(encoding="utf-8")
    run = iss.split("[Run]", 1)[1].split("[", 1)[0]
    silent_lines = [ln for ln in run.splitlines() if "SpoolPilot.exe" in ln and "WizardSilent" in ln]
    assert silent_lines and "skipifsilent" not in silent_lines[0]


def test_installer_is_launched_detached(monkeypatch) -> None:
    calls: list[tuple] = []

    class _P:
        def __init__(self, args, **kw) -> None:
            calls.append((args, kw))

    monkeypatch.setattr(updater.subprocess, "Popen", _P)
    cmd = ["C:/Users/Jan Kowalski/AppData/setup.exe", "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"]
    updater._launch_detached_installer(cmd)
    args, kw = calls[0]
    assert args == cmd  # passed straight through, no shell re-parsing of the path
    if updater.os.name == "nt":
        assert kw["creationflags"] & updater.subprocess.DETACHED_PROCESS
    else:
        assert kw.get("start_new_session") is True
