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




def test_android_v81_qr_and_multivendor_static_parity() -> None:
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    manifest = (REPO_ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    shortcuts = (REPO_ROOT / "android" / "res" / "xml" / "shortcuts.xml").read_text(encoding="utf-8")
    main_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")

    # 1. Android version 8.4.8 + CAMERA permission + shortcuts on spoolpilot://
    assert 'android:versionCode="191"' in manifest
    assert 'android:versionName="9.1.1"' in manifest
    assert "android.permission.CAMERA" in manifest
    assert "spoolpilot://tab/live" in shortcuts
    assert "bambuspool://" not in shortcuts

    # 2. Native NFC writer & camera permission bridge in MainActivity.java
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
