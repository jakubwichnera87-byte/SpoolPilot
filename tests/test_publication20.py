"""Keep both public entry points, their assets and the versioned download links usable."""
from pathlib import Path
import json
import re
import shutil
import zipfile
from urllib.parse import unquote, urlsplit

import pytest

from scripts.build_guide import DOCS, REPO, ROOT, package

TAG = "v" + json.loads((ROOT / "ui/package.json").read_text())["version"]
DOWNLOADS = {
    f"SpoolPilot_Setup_{TAG}.exe", f"SpoolPilot-{TAG}.apk",
    f"SpoolPilot-Raspberry-Pi-{TAG}.tar.gz", f"SpoolPilot-Guide-{TAG}.zip", "SHA256SUMS.txt",
}


def targets(page: Path):
    html = page.read_text(encoding="utf-8")
    if page.suffix == ".md":
        yield from re.findall(r"\]\(([^) ]+)\)", html)
    yield from re.findall(r'(?:href|src)="([^"]+)"', html)
    yield from re.findall(r'url\("([^"]+)"\)', html)


def test_public_links_and_local_anchors():
    pages = [
        ROOT / "README.md", ROOT / "README_PL.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md",
        ROOT / "CHANGELOG.md", ROOT / "CHANGELOG_PL.md", DOCS / "index.html", DOCS / "en.html",
        *DOCS.rglob("*.md"), *(DOCS / "site").glob("*.css"),
    ]
    broken = []
    for page in pages:
        for href in targets(page):
            target = urlsplit(href)
            if href.startswith((f"{REPO}/blob/main/", f"{REPO}/blob/{TAG}/")):
                path = ROOT / unquote(target.path.split("/", 5)[-1])
            elif target.scheme:
                continue
            else:
                path = page.parent / unquote(target.path) if target.path else page
            if target.path.endswith("/") and not target.fragment:
                # GitHub renders an archive folder as a list of release notes.
                if not path.resolve().is_relative_to(ROOT) or not any(path.glob("*.md")):
                    broken.append((page.name, href))
            elif not path.is_file() or not path.resolve().is_relative_to(ROOT):
                broken.append((page.name, href))
            elif target.fragment and f'id="{target.fragment}"' not in path.read_text(encoding="utf-8"):
                broken.append((page.name, href))
    assert not broken, broken


def test_download_names_and_language_pairs():
    release = DOCS / "releases" / f"{TAG}.md"
    for page in (release, ROOT / "README.md", ROOT / "README_PL.md", DOCS / "index.html", DOCS / "en.html"):
        files = {href.split("/")[-1] for href in targets(page) if href.startswith(f"{REPO}/releases/download/{TAG}/")}
        expected = DOWNLOADS if page.suffix == ".md" else DOWNLOADS - {f"SpoolPilot-Guide-{TAG}.zip"}
        assert files == expected, page
    anchors = []
    for file in ("DOKUMENTACJA_PL.md", "DOCUMENTATION_EN.md"):
        anchors.append(re.findall(r'<a id="(.+?)">', (DOCS / file).read_text(encoding="utf-8")))
    assert anchors[0] == anchors[1] and len(anchors[0]) >= 9
    for doc in (ROOT / "CHANGELOG.md", ROOT / "CHANGELOG_PL.md"):
        assert TAG[1:] in doc.read_text(encoding="utf-8").split("## ")[1]


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Offline guide build requires pandoc")
def test_offline_guide(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    out = tmp_path / "guide.zip"
    package(out, TAG)
    with zipfile.ZipFile(out) as guide:
        assert guide.testzip() is None
        assert all(not name.endswith((".db", ".jks", ".keystore", ".py")) for name in guide.namelist())
        guide.extractall(tmp_path)
    files = sorted(tmp_path.glob("*.html"))
    assert len(files) == 12
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(offline=True, viewport={"width": 320, "height": 760})
        page.set_default_timeout(4000)
        external = []
        page.on("request", lambda req: external.append(req.url) if req.url.startswith("http") else None)
        for file in files:
            lang = "pl" if file.stem == "index" or file.stem.endswith("-pl") else "en"
            page.goto(file.as_uri())
            assert page.locator("html").get_attribute("lang") == lang
            assert page.locator("h1").count() == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), file
            assert page.evaluate("[...document.images].every(i => i.complete && i.naturalWidth > 0)"), file
            assert page.evaluate("[...document.querySelectorAll('a[href]')].every(a => !/\\.md(?:#|$)/.test(a.href) || a.protocol === 'https:')")
        assert not external
        page.goto((tmp_path / "index.html").as_uri())
        page.locator('a[href="manual-pl.html#stock"]').click()
        assert page.url.endswith("manual-pl.html#stock")
        page.locator(".languages [lang=en]").click()
        assert page.url.endswith("manual-en.html")
        browser.close()
