"""Regression tests for v8.3.44: AI Guard Bed Detachment Detection, Shadow-Lift, 2-Frame Comparison & Local Log Timestamps."""

from __future__ import annotations

import asyncio
import io
import json
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parents[1]


def _make_jpeg(rgb: tuple[int, int, int], size: tuple[int, int] = (320, 180)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, rgb).save(buf, format="JPEG")
    return buf.getvalue()








def test_android_ai_logs_local_timezone_and_nowrap_badge():
    """Android AI Guard logs must convert SQLite UTC timestamps to local time, show model tag, and keep pill nowrap."""
    aw = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert "const fmtMobUtcShort = (iso) =>" in aw
    assert 'id="mob-ai-pill" style="white-space:nowrap;flex-shrink:0"' in aw
    assert "engLbl ? escM(engLbl)" in aw
