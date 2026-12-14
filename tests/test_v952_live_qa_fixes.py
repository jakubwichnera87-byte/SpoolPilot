"""Regression test suite for SpoolPilot v9.5.2 Live Dual-App QA fixes."""
from __future__ import annotations

import asyncio
import importlib
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def test_v952_version_parity_everywhere() -> None:
    import backend.main as main_mod

    assert main_mod.app.version == "9.5.2"
    assert 'APP_VERSION = "9.5.2"' in (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert '#define AppVersion "9.5.2"' in (ROOT / "installer.iss").read_text(encoding="utf-8")
    man = (ROOT / "android/AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:versionName="9.5.2"' in man
    assert 'android:versionCode="203"' in man
    assert 'return "9.5.2";' in (ROOT / "android/src/app/bambuspool/MainActivity.java").read_text(encoding="utf-8")
    assert "SpoolPilot-Android/9.5.2" in (ROOT / "android/src/app/bambuspool/MqttHelper.java").read_text(encoding="utf-8")
    mob_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert "<title>SpoolPilot v9.5.2" in mob_html
    assert "v8.4" not in mob_html.splitlines()[5]
    mob_gs = (ROOT / "android/assets/www/gcode_studio_mobile.js").read_text(encoding="utf-8")
    assert "Calibration Towers v8.4" not in mob_gs
    assert "Wieże Kalibracyjne v8.4" not in mob_gs


def test_v952_pc_settings_form_allows_2decimal_waste_without_silent_block() -> None:
    html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    assert '<form id="form-settings" class="form-stack" novalidate>' in html
    assert 'step="any" id="inp-waste-mult-pct"' in html
    assert 'step="any" id="inp-per-print-overhead"' in html
    assert 'step="any" id="inp-depr-rate"' in html
    assert 'step="any" id="inp-m983-overhead"' in html
    assert 'step="any" id="inp-manual-purge-g"' in html
    assert 'step="any" id="inp-ams-change-waste-g"' in html


def test_v952_pc_light_theme_and_waste_kpi_css_present() -> None:
    css = (ROOT / "frontend/styles.css").read_text(encoding="utf-8")
    assert 'html[data-theme="light"] .topbar button.status-pill' in css
    assert 'html[data-theme="light"] .subtab-pills' in css
    assert 'html[data-theme="light"] .live-strip-temps .temp-chip' in css
    assert ".waste-kpi {" in css
    assert ".print-title-trigger" in css


def test_v952_pc_i18n_and_model_hub_fixes() -> None:
    from backend.model_hub import build_external_platform_links

    en_links = build_external_platform_links("gridfinity", lang="en")
    pl_links = build_external_platform_links("gridfinity", lang="pl")
    assert any("all portals" in x["badge"] for x in en_links)
    assert all("BambuSpool" not in x["hint"] for x in en_links + pl_links)
    assert any("wszystkie portale" in x["badge"] for x in pl_links)

    i18n = (ROOT / "frontend/i18n.js").read_text(encoding="utf-8")
    assert '"ams.header_single": "{ams} + External Spool"' in i18n
    assert '"set.btn_open_gcode_wiz"' in i18n
    assert '"set.thingiverse_ph"' in i18n

    app_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    assert "class=\"input usage-fix-inp\"" in app_js
    assert "togglePrintCardDetails" in app_js
    assert "renderPcMonthlyBalance" in app_js

    gs_js = (ROOT / "frontend/gcode_studio.js").read_text(encoding="utf-8")
    assert "localizeDefaultProfileName" in gs_js
    assert "gsTranslateWizLog(w)" in gs_js


def test_v952_prints_failed_filter_includes_cancelled_and_manual_excludes_cloud(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SPOOLPILOT_NO_AUTO_CONNECT", "1")
    import backend.db as db_mod
    import backend.main as main_mod

    importlib.reload(db_mod)
    importlib.reload(main_mod)

    async def _seed():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                """INSERT INTO prints (title, filename, status, source, filament_grams, planned_grams,
                   filament_type, filament_color, cost_pln, duration_seconds, grams_deducted)
                   VALUES
                   ('Cloud OK', 'a.3mf', 'completed', 'cloud', 20, 20, 'PLA', '#FFFFFF', 2, 600, 1),
                   ('Cloud Cancelled', 'b.3mf', 'cancelled', 'cloud', 10, 20, 'PLA', '#FFFFFF', 1, 300, 1),
                   ('Manual Failed', 'c.3mf', 'failed', 'manual', 5, 10, 'PETG', '#000000', 0.5, 180, 1)"""
            )
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())
    with TestClient(main_mod.app) as client:
        r_man = client.get("/api/prints?source=manual")
        assert r_man.status_code == 200
        titles_man = [x["title"] for x in r_man.json()["items"]]
        assert titles_man == ["Manual Failed"]

        r_fail = client.get("/api/prints?status=failed")
        assert r_fail.status_code == 200
        titles_fail = {x["title"] for x in r_fail.json()["items"]}
        assert titles_fail == {"Cloud Cancelled", "Manual Failed"}


def test_v952_android_live_qa_fixes() -> None:
    mob_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    mob_gs = (ROOT / "android/assets/www/gcode_studio_mobile.js").read_text(encoding="utf-8")

    # 1. Auto-daily backup guarded by window.NativeBridge so browser never triggers surprise download
    assert "function runAutoDailyBackupIfEnabled() {\n      if (!window.NativeBridge) return;" in mob_html
    # 2. Finish spool toast includes inline Undo action
    assert "actionLabel: pl ? \"↩️ Cofnij\" : \"↩️ Undo\"" in mob_html
    # 3. More drawer update button localized inside _localizeMobMoreAndAmsModal()
    idx_loc = mob_html.index("function _localizeMobMoreAndAmsModal()")
    assert 'setT("more-check-upd-btn"' in mob_html[idx_loc : idx_loc + 1200]
    # 4. Dead WebDAV / Dropbox API inputs removed from Android settings
    assert 'id="st-webdav-url"' not in mob_html
    assert 'id="st-dropbox-token"' not in mob_html
    # 5. Chamber temp nowrap & AMS title natural wrap
    assert "white-space: nowrap;\n      flex-shrink: 0;" in mob_html
    assert "#mob-ams-title {\n      font-size: 0.90rem;\n      white-space: normal;" in mob_html
    # 6. G-code Studio forces PC catalog check on init and translates safety notices & Tools labels
    assert 'apiPc("/api/gcode-studio/catalog", { force: true })' in mob_gs
    assert "mobGsTranslateNotice(w)" in mob_gs
    assert 'tr("Prędkość %", "Speed %")' in mob_gs
    assert 'tr("Własny G-code", "Custom G-code")' in mob_gs
