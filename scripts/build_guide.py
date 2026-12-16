"""Build the portable bilingual site from the same Markdown as GitHub (Pandoc 2.17+)."""
from __future__ import annotations

import argparse
from html import escape
from pathlib import Path
import posixpath
import re
import subprocess
from urllib.parse import urlsplit
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
REPO = "https://github.com/jakubwichnera87-byte/SpoolPilot"
HOME = {"pl": "index.html", "en": "en.html"}
CHAPTERS = {
    "manual": {"pl": "DOKUMENTACJA_PL", "en": "DOCUMENTATION_EN"},
    "pi": {"pl": "RASPBERRY_PI_3B", "en": "RASPBERRY_PI_EN"},
    "testing": {"pl": "TESTING_PL", "en": "TESTING"},
    "comparison": {"pl": "COMPARISON_PL", "en": "COMPARISON"},
    "security": {"pl": "../SECURITY", "en": "../SECURITY"},
}
LABELS = {
    "pl": ["Podręcznik", "Raspberry Pi", "Testy", "Porównanie", "Bezpieczeństwo"],
    "en": ["Manual", "Raspberry Pi", "Testing", "Comparison", "Security"],
}


def links(html: str, language: str, tag: str) -> str:
    local = {"README.md": HOME["en"], "README_PL.md": HOME["pl"], "LICENSE": "LICENSE.txt"}
    for chapter, files in CHAPTERS.items():
        for lang in ("pl", "en"):
            name = posixpath.normpath(f"docs/{files[lang]}.md")
            local[name] = f"{chapter}-{lang}.html"
    local["SECURITY.md"] = f"security-{language}.html"

    def resolve(match: re.Match) -> str:
        url = match.group(1).replace(f"{REPO}/blob/main/", "../")
        parsed = urlsplit(url)
        if parsed.scheme or not parsed.path or parsed.path.endswith(".html") or url.startswith(("site/", "screenshots/")):
            return match.group(0)
        relative = posixpath.normpath("docs/" + parsed.path)
        if relative == "SECURITY.md" and parsed.fragment in HOME:
            return f'href="security-{parsed.fragment}.html"'
        dest = local.get(relative, f"{REPO}/blob/{tag}/{relative}")
        if parsed.fragment:
            dest += "#" + parsed.fragment
        return f'href="{dest}"'

    return re.sub(r'href="([^"]+)"', resolve, html)


def responsive_table(match: re.Match) -> str:
    """Keep table semantics on desktop and repeat the headings per record on phones."""
    table = match.group()
    headings = re.findall(r"<th\b[^>]*>(.*?)</th>", table, re.S)
    if not headings:
        return table
    labels = [re.sub("<[^>]+>", "", label).strip().replace('"', "&quot;") for label in headings]
    column = 0

    def label_cell(cell: re.Match) -> str:
        nonlocal column
        title = labels[column % len(labels)]
        column += 1
        return f'<td data-title="{title}"'

    return '<div class="table-wrap">' + re.sub(r"<td\b", label_cell, table) + "</div>"


def render(chapter: str, lang: str, tag: str) -> str:
    text = (DOCS / (CHAPTERS[chapter][lang] + ".md")).read_text(encoding="utf-8")
    if chapter == "security":
        text = text.split(f'<a id="{lang}"></a>', 1)[1].split("<a id=", 1)[0].strip()
        text = text.replace("## ", "# ").replace("](docs/", "](")
    article = subprocess.run(
        ["pandoc", "-f", "gfm", "-t", "html", "--wrap=none", "--no-highlight"],
        input=text, capture_output=True, check=True, encoding="utf-8",
    ).stdout
    article = re.sub(r"<table\b.*?</table>", responsive_table, article, flags=re.S)
    article = re.sub(r'<p><a id="([^"]+)"></a></p>', r'<div id="\1"></div>', article)
    title = escape(LABELS[lang][list(CHAPTERS).index(chapter)])
    switch = "".join(
        f'<a href="{chapter}-{key}.html" lang="{key}"'
        + (' aria-current="page"' if key == lang else "") + f'>{key.upper()}</a>' for key in HOME
    )
    sections = "".join(
        f'<a href="{key}-{lang}.html"' + (' aria-current="page"' if key == chapter else "") + f'>{label}</a>'
        for key, label in zip(CHAPTERS, LABELS[lang])
    )
    top = "Na górę" if lang == "pl" else "Back to top"
    return links(f"""<!doctype html>
<html lang="{lang}">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · SpoolPilot</title>
<link rel="icon" href="site/mark.svg" type="image/svg+xml">
<link rel="stylesheet" href="site/site.css">
<link rel="stylesheet" href="site/guide.css">
<body id="top" class="guide">
<header class="wrap"><a class="brand" href="{HOME[lang]}"><img src="site/mark.svg" width="40" height="40" alt="">SpoolPilot</a>
<div class="languages">{switch}</div></header>
<main class="wrap"><nav>{sections}</nav><article>{article}<a href="#top">↑ {top}</a></article></main>
</body></html>""", lang, tag)


def package(output: Path, tag: str) -> None:
    pages: dict[str, str] = {}
    files = {"LICENSE.txt": ROOT / "LICENSE"}
    for path in [*(DOCS / "site").glob("*"), *(DOCS / "screenshots").glob("*.png")]:
        if path.suffix in {".js", ".css", ".woff2", ".svg", ".png", ".txt"}:
            files[path.relative_to(DOCS).as_posix()] = path
    for lang, filename in HOME.items():
        pages[filename] = links((DOCS / filename).read_text(encoding="utf-8"), lang, tag)
        for chapter in CHAPTERS:
            pages[f"{chapter}-{lang}.html"] = render(chapter, lang, tag)

    for name, html in pages.items():
        for url in re.findall(r'(?:href|src)="([^"]+)"', html):
            link = urlsplit(url)
            if link.scheme:
                continue
            target = link.path or name
            if target not in pages and target not in files:
                raise ValueError(f"{name} -> {url}")
            if link.fragment and f'id="{link.fragment}"' not in pages[target]:
                raise ValueError(f"Unknown anchor in {name} -> {url}")
    output.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, path in sorted(files.items()):
            archive.write(path, name)
        for name, html in sorted(pages.items()):
            archive.writestr(name, html)
    print(f"{output.name} · {len(pages)} pages, {len(files)} local resources")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    package(args.output, args.tag)
