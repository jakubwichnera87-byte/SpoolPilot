"""
SpoolPilot — Elgato Stream Deck Plugin Icon Generator, Manifest Validator & `.streamDeckPlugin` Packager.

Generates crisp @1x/@2x PNG assets, validates `com.spoolpilot.sdPlugin/manifest.json` against Elgato SDK v2 rules,
and packages `dist/SpoolPilot-StreamDeck-v<version>.streamDeckPlugin` ready for double-click installation & GitHub Releases.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
PLUGIN_DIR = HERE / "com.spoolpilot.sdPlugin"
DIST_DIR = REPO_ROOT / "dist"


def _resolve_manifest_semver() -> str:
    try:
        raw = json.loads((PLUGIN_DIR / "manifest.json").read_text(encoding="utf-8")).get("Version", "8.4.3.0")
        parts = [p for p in str(raw).split(".") if p.isdigit()]
        if len(parts) >= 3:
            return ".".join(parts[:3])
    except Exception:
        pass
    return "8.4.3"


OUTPUT_ARCHIVE = DIST_DIR / f"SpoolPilot-StreamDeck-v{_resolve_manifest_semver()}.streamDeckPlugin"

REQUIRED_ACTIONS: dict[str, list[str]] = {
    "com.spoolpilot.progress": ["Keypad", "Encoder"],
    "com.spoolpilot.temps": ["Keypad", "Encoder"],
    "com.spoolpilot.spool": ["Keypad", "Encoder"],
    "com.spoolpilot.led": ["Keypad"],
    "com.spoolpilot.pause": ["Keypad"],
    "com.spoolpilot.aiguard": ["Keypad"],
}


def _draw_action_glyph(draw: ImageDraw.ImageDraw, kind: str, size: int, fg: tuple[int, int, int, int], accent: tuple[int, int, int, int]) -> None:
    """Draws clean supersampled vector glyphs for action list icons & default key states."""
    c = size // 2
    s = size / 100.0
    lw = max(2, round(6.5 * s))

    if kind == "progress":
        pad = round(18 * s)
        draw.ellipse([pad, pad, size - pad, size - pad], outline=(fg[0], fg[1], fg[2], 75), width=lw)
        draw.arc([pad, pad, size - pad, size - pad], start=-90, end=165, fill=accent, width=lw + round(2 * s))
        r_dot = max(2, round(7 * s))
        draw.ellipse([c - r_dot, c - r_dot, c + r_dot, c + r_dot], fill=fg)
    elif kind == "temps":
        bx0, bx1 = round(42 * s), round(58 * s)
        draw.rounded_rectangle([bx0, round(16 * s), bx1, round(66 * s)], radius=round(8 * s), outline=fg, width=lw)
        r_bulb = round(16 * s)
        cy = round(72 * s)
        draw.ellipse([c - r_bulb, cy - r_bulb, c + r_bulb, cy + r_bulb], fill=accent, outline=fg, width=max(2, lw - 1))
        draw.line([(c, round(32 * s)), (c, cy)], fill=accent, width=max(2, round(5 * s)))
    elif kind == "spool":
        r_out = round(33 * s)
        r_in = round(12 * s)
        draw.ellipse([c - r_out, c - r_out, c + r_out, c + r_out], outline=accent, width=max(3, round(10 * s)))
        draw.ellipse([c - r_in, c - r_in, c + r_in, c + r_in], outline=fg, width=lw)
    elif kind == "led":
        r_b = round(22 * s)
        cy = round(44 * s)
        draw.ellipse([c - r_b, cy - r_b, c + r_b, cy + r_b], fill=accent, outline=fg, width=lw)
        draw.rounded_rectangle([round(38 * s), round(66 * s), round(62 * s), round(82 * s)], radius=round(4 * s), fill=fg)
        for dx1, dy1, dx2, dy2 in [
            (50, 8, 50, 16),
            (18, 22, 25, 28),
            (82, 22, 75, 28),
        ]:
            draw.line([(round(dx1 * s), round(dy1 * s)), (round(dx2 * s), round(dy2 * s))], fill=fg, width=max(2, lw - 1))
    elif kind == "pause":
        pad = round(16 * s)
        draw.ellipse([pad, pad, size - pad, size - pad], outline=accent, width=lw)
        bw = round(8 * s)
        draw.rounded_rectangle([round(36 * s), round(34 * s), round(36 * s) + bw, round(66 * s)], radius=round(2 * s), fill=fg)
        draw.rounded_rectangle([round(56 * s), round(34 * s), round(56 * s) + bw, round(66 * s)], radius=round(2 * s), fill=fg)
    elif kind == "aiguard":
        pts = [
            (round(50 * s), round(14 * s)),
            (round(82 * s), round(26 * s)),
            (round(78 * s), round(62 * s)),
            (round(50 * s), round(86 * s)),
            (round(22 * s), round(62 * s)),
            (round(18 * s), round(26 * s)),
        ]
        draw.polygon(pts, outline=accent, width=lw)
        draw.line(
            [(round(36 * s), round(51 * s)), (round(46 * s), round(62 * s)), (round(66 * s), round(39 * s))],
            fill=fg,
            width=lw,
        )


def _render_supersampled(target_size: int, kind: str, is_key_bg: bool, monochrome: bool = False) -> Image.Image:
    ss = target_size * 4
    img = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    drw = ImageDraw.Draw(img)

    accents = {
        "progress": (0, 174, 66, 255),
        "temps": (245, 158, 11, 255),
        "spool": (56, 189, 248, 255),
        "led": (250, 204, 21, 255),
        "pause": (245, 158, 11, 255),
        "aiguard": (34, 197, 94, 255),
    }
    fg = (240, 246, 252, 255)
    acc = fg if monochrome else accents.get(kind, (0, 174, 66, 255))

    if is_key_bg:
        rad = round(ss * 0.16)
        drw.rounded_rectangle([0, 0, ss - 1, ss - 1], radius=rad, fill=(11, 16, 24, 255))
        pad = round(ss * 0.04)
        drw.rounded_rectangle(
            [pad, pad, ss - 1 - pad, ss - 1 - pad],
            radius=round(ss * 0.13),
            outline=(30, 41, 59, 255),
            width=max(4, round(ss * 0.02)),
        )

    _draw_action_glyph(drw, kind, ss, fg, acc)
    return img.resize((target_size, target_size), Image.Resampling.LANCZOS)


def generate_plugin_icons(plugin_dir: Path = PLUGIN_DIR) -> list[Path]:
    imgs_dir = plugin_dir / "imgs"
    act_dir = imgs_dir / "actions"
    act_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    # 1. Plugin Marketplace / Store Icon (256x256 & 512x512)
    brand_src = REPO_ROOT / "assets" / "bambuspool.png"
    for sz, suffix in ((256, ""), (512, "@2x")):
        out_p = imgs_dir / f"plugin_icon{suffix}.png"
        if brand_src.is_file():
            im = Image.open(brand_src).convert("RGBA").resize((sz, sz), Image.Resampling.LANCZOS)
        else:
            im = _render_supersampled(sz, "spool", is_key_bg=True, monochrome=False)
        im.save(out_p, format="PNG", optimize=True)
        written.append(out_p)

    # 2. Category Sidebar Icon (28x28 & 56x56 monochrome white on transparent)
    for sz, suffix in ((28, ""), (56, "@2x")):
        out_p = imgs_dir / f"category_icon{suffix}.png"
        _render_supersampled(sz, "spool", is_key_bg=False, monochrome=True).save(out_p, format="PNG", optimize=True)
        written.append(out_p)

    # 3. Six Action Icons (20x20 & 40x40 list icons + 72x72 & 144x144 default key images)
    for kind in ("progress", "temps", "spool", "led", "pause", "aiguard"):
        for sz, suffix in ((20, ""), (40, "@2x")):
            p_list = act_dir / f"{kind}{suffix}.png"
            _render_supersampled(sz, kind, is_key_bg=False, monochrome=True).save(p_list, format="PNG", optimize=True)
            written.append(p_list)

        for sz, suffix in ((72, ""), (144, "@2x")):
            p_key = act_dir / f"{kind}_key{suffix}.png"
            _render_supersampled(sz, kind, is_key_bg=True, monochrome=False).save(p_key, format="PNG", optimize=True)
            written.append(p_key)

    return written


def validate_manifest(plugin_dir: Path = PLUGIN_DIR) -> dict[str, Any]:
    manifest_path = plugin_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing manifest.json at {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest.get("SDKVersion") == 2, f"Expected SDKVersion 2, got {manifest.get('SDKVersion')}"
    assert manifest.get("UUID") == "com.spoolpilot", f"Unexpected root UUID: {manifest.get('UUID')}"
    assert manifest.get("Nodejs", {}).get("Version") == "20", "Nodejs.Version must be '20'"

    platforms = {entry.get("Platform") for entry in manifest.get("OS", [])}
    assert {"windows", "mac"}.issubset(platforms), f"OS must support windows and mac, got {platforms}"

    code_path = plugin_dir / str(manifest["CodePath"])
    assert code_path.is_file(), f"Missing CodePath file: {code_path}"

    pi_path = plugin_dir / str(manifest["PropertyInspectorPath"])
    assert pi_path.is_file(), f"Missing PropertyInspectorPath file: {pi_path}"

    for icon_key in ("Icon", "CategoryIcon"):
        rel = manifest[icon_key]
        for sfx in (".png", "@2x.png"):
            p = plugin_dir / f"{rel}{sfx}"
            assert p.is_file(), f"Missing {icon_key} asset: {p}"

    actions = manifest.get("Actions") or []
    found_uuids: dict[str, list[str]] = {}
    for act in actions:
        uuid = act["UUID"]
        found_uuids[uuid] = list(act.get("Controllers") or [])
        for sfx in (".png", "@2x.png"):
            ic_p = plugin_dir / f"{act['Icon']}{sfx}"
            assert ic_p.is_file(), f"Missing action icon for {uuid}: {ic_p}"
        for st in act.get("States") or []:
            for sfx in (".png", "@2x.png"):
                st_p = plugin_dir / f"{st['Image']}{sfx}"
                assert st_p.is_file(), f"Missing state image for {uuid}: {st_p}"
        if "Encoder" in act:
            layout = act["Encoder"].get("layout", "")
            if layout and not layout.startswith("$"):
                lp = plugin_dir / layout
                assert lp.is_file(), f"Missing custom Encoder layout for {uuid}: {lp}"

    assert found_uuids == REQUIRED_ACTIONS, f"Action mismatch: expected {REQUIRED_ACTIONS}, got {found_uuids}"
    return manifest


def build_streamdeck_plugin(output_path: Path = OUTPUT_ARCHIVE) -> Path:
    generate_plugin_icons(PLUGIN_DIR)
    validate_manifest(PLUGIN_DIR)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    skip_names = {".DS_Store", "Thumbs.db", "__pycache__"}

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(PLUGIN_DIR.rglob("*")):
            if not file_path.is_file():
                continue
            if any(part in skip_names for part in file_path.parts):
                continue
            arcname = f"{PLUGIN_DIR.name}/{file_path.relative_to(PLUGIN_DIR).as_posix()}"
            zf.write(file_path, arcname=arcname)

    with zipfile.ZipFile(output_path, "r") as zf_check:
        bad = zf_check.testzip()
        assert bad is None, f"Corrupted entry in .streamDeckPlugin archive: {bad}"
        names = set(zf_check.namelist())
        assert "com.spoolpilot.sdPlugin/manifest.json" in names
        assert "com.spoolpilot.sdPlugin/bin/plugin.js" in names
        assert "com.spoolpilot.sdPlugin/pi/pi.html" in names
        assert "com.spoolpilot.sdPlugin/layouts/temps.json" in names

    return output_path


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Build & verify the SpoolPilot Elgato Stream Deck SDK v2 plugin.")
    parser.add_argument("--output", type=Path, default=None, help="Custom output .streamDeckPlugin path")
    parser.add_argument("--alpha", action="store_true", help="Build rolling alpha artifact (dist/SpoolPilot-StreamDeck-alpha.streamDeckPlugin)")
    args = parser.parse_args()

    if args.output is not None:
        target_out = args.output
    elif args.alpha:
        target_out = DIST_DIR / "SpoolPilot-StreamDeck-alpha.streamDeckPlugin"
    else:
        target_out = OUTPUT_ARCHIVE

    built = build_streamdeck_plugin(output_path=target_out)
    size_kb = round(built.stat().st_size / 1024.0, 1)
    print(f"Built & verified Elgato Stream Deck package: {built} ({size_kb} KB)")
