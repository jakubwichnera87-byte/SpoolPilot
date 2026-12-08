"""Global pytest safety harness: isolate APPDATA so NO test ever touches real BambuStudio / OrcaSlicer folders."""

from __future__ import annotations

from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def _isolate_appdata_for_all_tests(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    fake_appdata: Path = tmp_path_factory.mktemp("isolated_appdata")
    monkeypatch.setenv("APPDATA", str(fake_appdata))
    yield fake_appdata
