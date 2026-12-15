"""Regression tests for SpoolPilot v8.3.39:
- 100% local offline Color Catalog on Android (built-in 130-color catalog + APK bundled seed_bundle.json bridge
  + non-blocking PC merge) working in Shopping List & Spool Editor even with PC off / Airplane Mode / APK upgrade.
- Expanded official Bambu Lab color catalog in backend/db.py (PLA Basic, PLA Matte, PLA Silk, PETG HF, PETG Basic,
  PETG Translucent, ABS, ASA, TPU 95A HF).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db as db_mod
from backend import main as main_mod


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_backend_color_catalog_has_expanded_bambu_and_multibrand_palette(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(main_mod.app) as client:
        res = client.get("/api/catalogs")
        assert res.status_code == 200
        colors = res.json()["colors"]
        assert len(colors) >= 125
        bambu_mats = {c["material"] for c in colors if c["manufacturer"] == "Bambu Lab"}
        for expected_mat in (
            "PLA Basic",
            "PLA Matte",
            "PLA Silk",
            "PETG HF",
            "PETG Basic",
            "PETG Translucent",
            "ABS",
            "ASA",
            "TPU 95A HF",
        ):
            assert expected_mat in bambu_mats, f"Missing Bambu material: {expected_mat}"


def test_android_embeds_full_local_offline_color_catalog_and_java_bridge():
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    m = re.search(r"const MOB_BUILTIN_COLOR_CATALOG = (\[[\s\S]*?\]);", mob_html)
    assert m is not None, "Missing embedded MOB_BUILTIN_COLOR_CATALOG in Android HTML"
    embedded = json.loads(m.group(1))
    assert len(embedded) >= 125

    expected_keys = {
        (mfr.lower(), mat.lower(), name.lower())
        for mfr, mat, name, _ in (*db_mod.DEFAULT_COLOR_CATALOG, *db_mod.CATALOG_ADDITIONS)
    }
    embedded_keys = {(r[0].lower(), r[1].lower(), r[2].lower()) for r in embedded}
    assert expected_keys.issubset(embedded_keys)

    for token in (
        "function getMobBuiltinColorCatalog(",
        "function mergeMobCatalogColors(",
        "function ensureMobLocalColorCatalogSync(",
        "Bridge.loadBundledColorCatalog",
    ):
        assert token in mob_html, f"Missing Android token: {token}"

    mqtt_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java").read_text(encoding="utf-8")
    assert "public static String loadBundledSeedRaw(" in mqtt_java
    assert "public static String loadBundledColorCatalogRaw(" in mqtt_java

    main_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    assert "public String loadBundledColorCatalog()" in main_java
