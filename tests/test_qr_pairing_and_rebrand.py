"""
Automated tests for:
1. Full QR / NFC / HTML rebranding from BambuSpool -> SpoolPilot (`spoolpilot://spool/<id>`, `/spools/labels`, `/s/<id>`, `/quote/sheet`).
2. 1-Scan PC <-> Android QR Code Pairing flow (`/api/mobile/pair-info`, `/pair`, `/api/mobile/pair-claim`, `/api/mobile/pair-rotate`).
3. Android v8.1 multi-vendor parity static checks (QR URI, camera scanner modal, Moonraker/PrusaLink/OctoPrint presets & direct LAN polling, Universal Slicer Bridge).

Strictly uses isolated temp SQLite directories — never touches `data/bambuspool.db` or physical printers.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.asyncio
async def test_qr_rebrand_and_mobile_qr_pairing_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))

    import backend.db as db_mod
    import backend.main as main_mod

    db_mod.DATA_DIR = tmp_path
    db_mod.DB_PATH = tmp_path / "bambuspool.db"
    main_mod.DATA_DIR = tmp_path
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = tmp_path / "_no_bambuddy"

    await db_mod.init_db()
    conn = await db_mod.get_db()
    try:
        await conn.execute(
            """
            INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, port, api_key, is_active)
            VALUES ('Voron 2.4 Workshop', 'MOONRAKER-01', '198.51.100.24', '', 'Voron 2.4 350', 'Voron Design', 'moonraker', 7125, '', 1)
            """
        )
        cur = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, cost_per_kg)
            VALUES ('Prusament', 'PETG', 'CF', 'Jet Black', '1E293BFF', 1000.0, 200.0, 250.0, 29.0)
            """
        )
        spool_id = int(cur.lastrowid)
        await conn.commit()
    finally:
        await conn.close()

    transport = httpx.ASGITransport(app=main_mod.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8765") as client:
        # 1. Spool QR endpoint must emit `spoolpilot://spool/{id}` with zero `bambuspool` references
        r_qr = await client.get(f"/api/spools/{spool_id}/qr")
        assert r_qr.status_code == 200
        qr_json = r_qr.json()
        assert qr_json["nfc_deep_link"] == f"spoolpilot://spool/{spool_id}"
        assert "bambuspool" not in str(qr_json).lower()
        assert qr_json["qr_data_uri"].startswith("data:image/png;base64,")

        # 2. Printable QR labels sheet & Quick Spool NFC page must use SpoolPilot branding + spoolpilot:// deep link
        r_labels = await client.get("/spools/labels")
        assert r_labels.status_code == 200
        assert "SpoolPilot" in r_labels.text
        assert "BambuSpool" not in r_labels.text

        r_quick = await client.get(f"/s/{spool_id}")
        assert r_quick.status_code == 200
        assert "SpoolPilot" in r_quick.text
        assert f"spoolpilot://spool/{spool_id}" in r_quick.text
        assert "BambuSpool" not in r_quick.text

        # 3. Quote sheet must also use SpoolPilot branding
        r_quote = await client.get("/quote/sheet?part_name=TestBracket&grams=45&hours=2.0")
        assert r_quote.status_code == 200
        assert "SpoolPilot" in r_quote.text
        assert "BambuSpool" not in r_quote.text

        # 4. 1-Scan PC -> Android QR Pairing endpoints
        r_pair_info = await client.get("/api/mobile/pair-info")
        assert r_pair_info.status_code == 200
        pinfo = r_pair_info.json()
        assert pinfo["ok"] is True
        assert pinfo["pair_deep_link"].startswith("spoolpilot://pair?")
        assert "/pair?" in pinfo["pair_url"]
        assert pinfo["qr_data_uri"].startswith("data:image/png;base64,")

        parsed = urlparse(pinfo["pair_url"])
        qs = parse_qs(parsed.query)
        assert "lan" in qs and "t" in qs
        token_1 = qs["t"][0]
        assert len(token_1) >= 16

        # Landing page `/pair` (opened if scanned by system camera app)
        r_landing = await client.get(f"/pair?t={token_1}&lan=http://127.0.0.1:8765")
        assert r_landing.status_code == 200
        assert "spoolpilot://pair?" in r_landing.text
        assert "/download/apk" in r_landing.text
        assert "BambuSpool" not in r_landing.text

        # Valid token claim returns full mobile bundle + printer fleet + endpoints
        r_claim = await client.get(f"/api/mobile/pair-claim?t={token_1}&lang=en")
        assert r_claim.status_code == 200
        claim = r_claim.json()
        assert claim["ok"] is True
        assert claim["paired"] is True
        assert claim["lan_base_url"].endswith(":8765")
        assert len(claim["bundle"]["spools"]) == 1
        assert claim["bundle"]["printers_list"][0]["driver_type"] == "moonraker"

        # Invalid token must be rejected with 403
        r_bad = await client.get("/api/mobile/pair-claim?t=invalid_token_xyz")
        assert r_bad.status_code == 403

        # Rotating token invalidates old QR code and issues a fresh working token
        r_rot = await client.post("/api/mobile/pair-rotate")
        assert r_rot.status_code == 200
        rot = r_rot.json()
        assert rot["ok"] is True
        token_2 = parse_qs(urlparse(rot["pair_url"]).query)["t"][0]
        assert token_2 != token_1

        r_old_after_rot = await client.get(f"/api/mobile/pair-claim?t={token_1}")
        assert r_old_after_rot.status_code == 403

        r_new_claim = await client.get(f"/api/mobile/pair-claim?t={token_2}")
        assert r_new_claim.status_code == 200
        assert r_new_claim.json()["paired"] is True


def test_android_v81_qr_and_multivendor_static_parity() -> None:
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    manifest = (REPO_ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    shortcuts = (REPO_ROOT / "android" / "res" / "xml" / "shortcuts.xml").read_text(encoding="utf-8")
    main_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")

    # 1. Android version 8.3.30 + CAMERA permission + shortcuts on spoolpilot://
    assert 'android:versionCode="114"' in manifest
    assert 'android:versionName="8.3.30"' in manifest
    assert "android.permission.CAMERA" in manifest
    assert "spoolpilot://tab/live" in shortcuts
    assert "bambuspool://" not in shortcuts

    # 2. Native NFC writer & camera permission bridge in MainActivity.java
    assert '"spoolpilot://spool/" +' in main_java
    assert '"bambuspool://spool/" +' not in main_java
    assert "onPermissionRequest" in main_java
    assert "window.onNativeQrScanned" in main_java

    # 3. Mobile QR spool label uses spoolpilot://spool/ + built-in QR scanner + multi-vendor fleet + slicer bridge
    assert "const uriText = `spoolpilot://spool/${sp.id}`;" in mob_html
    assert "bambuspool://spool/${sp.id}" not in mob_html
    assert 'id="qr-scan-modal"' in mob_html
    assert "function handleScannedQrPayload(" in mob_html
    assert "const MOB_MULTIVENDOR_PRESETS =" in mob_html
    assert "function pollDirectMultiVendorLan(" in mob_html
    assert "function testMobilePrinterConnection(" in mob_html
    assert "function exportAllSlicersFromMobile(" in mob_html
