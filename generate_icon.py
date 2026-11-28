"""Generate multi-resolution BambuSpool emerald spool icon (.ico and .png)."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


def build_icons(out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark emerald-slate background card
    draw.rounded_rectangle((16, 16, size - 16, size - 16), radius=112, fill=(14, 22, 31, 255))
    draw.rounded_rectangle(
        (20, 20, size - 20, size - 20),
        radius=108,
        outline=(0, 174, 66, 220),
        width=10,
    )

    cx, cy = size // 2, size // 2
    # Outer spool rim
    draw.ellipse((cx - 178, cy - 178, cx + 178, cy + 178), fill=(0, 174, 66, 255))
    # Wound filament ring
    draw.ellipse((cx - 146, cy - 146, cx + 146, cy + 146), fill=(34, 214, 102, 255))
    # Inner hub ring
    draw.ellipse((cx - 78, cy - 78, cx + 78, cy + 78), fill=(18, 26, 36, 255), outline=(255, 255, 255, 230), width=12)
    # Center bore
    draw.ellipse((cx - 34, cy - 34, cx + 34, cy + 34), fill=(10, 14, 19, 255))

    # Spool spokes
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        x1 = cx + dx * 78
        y1 = cy + dy * 78
        x2 = cx + dx * 168
        y2 = cy + dy * 168
        draw.line((x1, y1, x2, y2), fill=(14, 22, 31, 210), width=16)

    png_path = out_dir / "bambuspool.png"
    ico_path = out_dir / "bambuspool.ico"
    img.save(png_path, format="PNG")
    img.save(
        ico_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    return ico_path, png_path


if __name__ == "__main__":
    base = Path(__file__).resolve().parent / "assets"
    ico, png = build_icons(base)
    print(f"Generated {ico} and {png}")
