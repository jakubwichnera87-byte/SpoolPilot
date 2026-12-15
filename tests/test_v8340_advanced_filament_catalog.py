"""Regression tests for SpoolPilot v8.3.40:
- Comprehensive multi-brand & multi-material filament catalog (580+ colors, 15 manufacturers,
  dedicated PLA Matte / Matt / PolyTerra PLA Matte / ePLA-Matte palettes for every brand).
- Upgrade-safe DB seeding (merges missing built-in colors even into pre-existing non-empty DBs).
- POST /api/catalogs/colors custom color creation & upsert + material_meta / brand_meta exposure.
- Full PC & Android offline parity (embedded 580+ catalog, category/hue filters, stock badges, parser).
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db as db_mod
from backend import filament_catalog as fc_mod
from backend import main as main_mod


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_catalog_api_returns_15_brands_550plus_colors_and_matte_for_every_brand(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(main_mod.app) as client:
        res = client.get("/api/catalogs")
        assert res.status_code == 200
        payload = res.json()
        colors = payload["colors"]
        assert len(colors) >= 550
        assert "material_meta" in payload and "pla_matte" in payload["material_meta"]
        assert "brand_meta" in payload and "bambu lab" in payload["brand_meta"]

        by_brand: dict[str, set[str]] = {}
        for c in colors:
            by_brand.setdefault(c["manufacturer"], set()).add(c["material"])

        expected_brands = {
            "Bambu Lab",
            "Polymaker",
            "Sunlu",
            "eSUN",
            "Elegoo",
            "Prusament",
            "Overture",
            "Creality",
            "Rosa3D",
            "Spectrum Filaments",
            "Fiberlogy",
            "Devil Design",
            "Eryone",
            "Anycubic",
            "3DJake",
        }
        assert expected_brands.issubset(set(by_brand.keys()))

        # Every single manufacturer must provide a tailored PLA Matte / Matt palette
        for brand in expected_brands:
            mats = by_brand[brand]
            has_matte = any(("matte" in m.lower()) or ("matt" in m.lower()) for m in mats)
            assert has_matte, f"Brand {brand} is missing a PLA Matte material line! Lines: {sorted(mats)}"

        # Bambu Lab full official lineup check
        bambu_mats = by_brand["Bambu Lab"]
        for req_line in (
            "PLA Basic",
            "PLA Matte",
            "PLA Silk",
            "PLA Metal",
            "PLA Marble",
            "PLA Sparkle",
            "PLA Galaxy",
            "PLA Glow",
            "PLA Wood",
            "PLA-CF",
            "PETG HF",
            "PETG Basic",
            "PETG Translucent",
            "PETG-CF",
            "ABS",
            "ASA",
            "TPU 95A HF",
            "PAHT-CF",
            "PC",
            "Support for PLA",
        ):
            assert req_line in bambu_mats, f"Bambu Lab missing material line: {req_line}"

        # Bambu Lab PLA Matte must include full core matte shades
        bambu_matte_colors = {
            c["color_name"] for c in colors if c["manufacturer"] == "Bambu Lab" and c["material"] == "PLA Matte"
        }
        assert len(bambu_matte_colors) >= 24
        assert {"Charcoal", "Ivory White", "Ash Gray", "Scarlet Red", "Terracotta", "Dark Green"} <= bambu_matte_colors


def test_init_db_upgrades_non_empty_legacy_catalog_without_duplicates(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    db_path = db_mod.get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # Simulate a legacy database that already has 1 custom color row but is missing PLA Matte & other brands
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE color_catalog (id INTEGER PRIMARY KEY AUTOINCREMENT, manufacturer TEXT NOT NULL, material TEXT DEFAULT '', color_name TEXT NOT NULL, hex_color TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO color_catalog (manufacturer, material, color_name, hex_color) VALUES ('MyCustomBrand', 'PLA Custom', 'Neon Cyan', '#00FFFF')"
    )
    conn.commit()
    conn.close()

    with TestClient(main_mod.app) as client:
        cols1 = client.get("/api/catalogs").json()["colors"]
        expected_total = len(fc_mod.get_full_builtin_color_catalog()) + 1
        assert len(cols1) == expected_total
        assert any(c["manufacturer"] == "MyCustomBrand" and c["color_name"] == "Neon Cyan" for c in cols1)
        assert any(c["manufacturer"] == "Bambu Lab" and c["material"] == "PLA Matte" and c["color_name"] == "Charcoal" for c in cols1)

        # Second init_db() must insert zero duplicates
        client.portal.call(db_mod.init_db)
        cols2 = client.get("/api/catalogs").json()["colors"]
        assert len(cols2) == expected_total


def test_add_custom_catalog_color_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(main_mod.app) as client:
        r_bad = client.post(
            "/api/catalogs/colors",
            json={"manufacturer": "Bambu Lab", "material": "PLA Matte", "color_name": "BadHex", "hex_color": "not-hex"},
        )
        assert r_bad.status_code == 422

        r1 = client.post(
            "/api/catalogs/colors",
            json={"manufacturer": "FormFutura", "material": "MattPLA", "color_name": "Forest Moss", "hex_color": "3a5a40"},
        )
        assert r1.status_code == 200
        assert r1.json()["color"]["hex_color"] == "#3A5A40"

        # Upsert same key with updated hex should not create duplicate
        r2 = client.post(
            "/api/catalogs/colors",
            json={"manufacturer": "FormFutura", "material": "MattPLA", "color_name": "Forest Moss", "hex_color": "#4A6A50"},
        )
        assert r2.status_code == 200
        assert r2.json()["color"]["hex_color"] == "#4A6A50"

        all_cols = client.get("/api/catalogs").json()["colors"]
        matches = [c for c in all_cols if c["manufacturer"] == "FormFutura" and c["color_name"] == "Forest Moss"]
        assert len(matches) == 1
        assert matches[0]["hex_color"] == "#4A6A50"


def test_pc_and_android_advanced_catalog_browser_parity():
    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    for token in (
        "const PC_CATALOG_CATEGORIES =",
        "const PC_CATALOG_HUES =",
        "function classifyCatalogMaterial(",
        "function parseCatalogMaterialLine(",
        "function classifyHexHueFamily(",
        "window.shopRefreshCatalogBrowser =",
        "window.shopAddCustomCatalogColor =",
        "shop-cat-pills",
        "shop-mat-pills",
        "shop-cat-hue-bar",
        "shop-cat-info-strip",
    ):
        assert token in pc_js, f"Missing PC catalog token: {token}"

    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    m = re.search(r"const MOB_BUILTIN_COLOR_CATALOG = (\[[\s\S]*?\]);", mob_html)
    assert m is not None
    embedded = json.loads(m.group(1))
    backend_all = fc_mod.get_full_builtin_color_catalog()
    assert len(embedded) == len(backend_all)
    assert len(embedded) >= 550

    for token in (
        "const MOB_CATALOG_MATERIAL_META =",
        "const MOB_CATALOG_BRAND_META =",
        "const MOB_CATALOG_CATEGORIES =",
        "const MOB_CATALOG_HUES =",
        "function mobClassifyCatalogMaterial(",
        "function mobParseCatalogMaterialLine(",
        "function mobClassifyHexHueFamily(",
        "function mobShopRefreshCatalogBrowser(",
        "async function mobShopAddCustomCatalogColor(",
        "ms-cat-pills",
        "ms-mat-pills",
        "ms-hue-bar",
        "ms-info-strip",
    ):
        assert token in mob_html, f"Missing Android catalog token: {token}"
