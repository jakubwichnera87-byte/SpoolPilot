from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOBILE_HTML = ROOT / "android" / "assets" / "www" / "index.html"
MOBILE_GS_JS = ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js"
PC_GS_JS = ROOT / "frontend" / "gcode_studio.js"


def test_mobile_merge_bundle_protects_pending_orders_queue_bookmarks_and_cloud_deductions():
    html = MOBILE_HTML.read_text(encoding="utf-8")
    assert "const hasPendingOrderOps =" in html
    assert "const hasPendingQueueOps =" in html
    assert "const hasPendingBookmarkOps =" in html
    assert "if (rawIncomingBm !== null && !hasPendingBookmarkOps)" in html
    assert "!hasPendingOrderOps && Array.isArray(bundle.orders)" in html
    assert "!hasPendingQueueOps && Array.isArray(bundle.queue)" in html
    assert "let appliedMobileAheadPrints = [];" in html
    assert "appliedMobileAheadPrints = mobileAheadPrints;" in html
    assert "if (!hasPendingSpoolOps && opts.fromPc && appliedMobileAheadPrints.length > 0)" in html


def test_mobile_gcode_studio_uses_native_bridge_rpc_and_native_binary_downloads():
    js = MOBILE_GS_JS.read_text(encoding="utf-8")
    assert 'if (!isFormData && typeof callPcIfReachable === "function")' in js
    assert "window.mobGsDownloadFile = function" in js
    assert "Bridge.downloadBinaryToDownloads(fullUrl, safeName, mime, Boolean(shareAfter))" in js
    assert 'target="_blank"' not in js


def test_pc_gcode_studio_zip_download_keeps_websocket_alive_and_localizes_dup_toast():
    js = PC_GS_JS.read_text(encoding="utf-8")
    assert "window.location.href = res.download_url;" not in js
    assert "Usunięto ${res.removed_count ?? 0} duplikatów profili." in js
