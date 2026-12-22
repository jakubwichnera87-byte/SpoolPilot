"""Per-slot AMS % drift learning from pure Wi-Fi MQTT telemetry (zero extra hardware).

Inspired by bambu-filament-guard's per-tray reliability learning:
- Compares AMS reported percentage drop `(start_pct - end_pct) * label_weight / 100`
  against Precision Accounting v2 actual grams on sound completed prints.
- Records real run-dry events when an active low-stock tray (<= 15% / <= 150 g)
  empties mid-print, with automatic tangle retraction if the same RFID spool
  returns during the same job.
- Only ever makes the safety reserve stricter (`max(base_drift_margin, learned_reserve)`).

Locked to `tests/fixtures/ams_tray_drift.json` with TypeScript `ui/src/standalone/amsTrayDrift.ts`.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

EMA_ALPHA = 0.25
MIN_SAMPLE_GRAMS = 5.0
MAX_RUN_DRY_PCT = 15
MAX_RUN_DRY_GRAMS = 100.0
MAX_LEARNED_RESERVE_G = 100.0


def tray_drift_key(
    serial_number: str | None,
    ams_id: int,
    slot_id: int,
    printer_id: int | None = None,
) -> str:
    ser = str(serial_number or "").strip().upper()
    prefix = ser if ser else f"P{int(printer_id or 0)}"
    return f"{prefix}:{int(ams_id)}:{int(slot_id)}"


def _round_half_up(v: float, decimals: int) -> float:
    f = 10 ** decimals
    if v >= 0.0:
        return math.floor(v * f + 0.5 + 1e-12) / f
    return -math.floor((-v) * f + 0.5 + 1e-12) / f


def compute_recommended_reserve_g(rec: dict[str, Any] | None) -> float:
    """Compute conservative per-slot extra reserve in grams from learned bias & run-dry history."""
    if not isinstance(rec, dict):
        return 0.0
    run_dry_g = max(0.0, float(rec.get("run_dry_g") or 0.0))
    run_dry_samples = int(rec.get("run_dry_samples") or 0)
    samples = int(rec.get("samples") or 0)
    ema_err = float(rec.get("ema_error_g") or 0.0)
    max_under = max(0.0, float(rec.get("max_under_read_g") or 0.0))

    from_run_dry = run_dry_g if run_dry_samples >= 1 else 0.0
    from_bias = (max(0.0, ema_err) * 1.5 + max_under * 0.5) if samples >= 2 else 0.0
    return _round_half_up(min(MAX_LEARNED_RESERVE_G, max(from_run_dry, from_bias)), 1)


def effective_tray_drift_margin_g(
    base_margin_g: float,
    drift_map: dict[str, Any] | None,
    serial_number: str | None,
    ams_id: int | None,
    slot_id: int | None,
    printer_id: int | None = None,
    *,
    enabled: bool = True,
) -> tuple[float, float]:
    """Return (effective_margin_g, learned_tray_reserve_g). Learning only ever makes checks stricter."""
    base = max(0.0, round(float(base_margin_g or 0.0), 1))
    if not enabled or not isinstance(drift_map, dict) or ams_id is None or slot_id is None:
        return base, 0.0
    key = tray_drift_key(serial_number, int(ams_id), int(slot_id), printer_id)
    rec = drift_map.get(key)
    if not isinstance(rec, dict) and serial_number and printer_id is not None:
        rec = drift_map.get(tray_drift_key("", int(ams_id), int(slot_id), printer_id))
    learned = compute_recommended_reserve_g(rec)
    return round(max(base, learned), 1), learned


def update_tray_drift_from_print(
    drift_map: dict[str, Any],
    *,
    serial_number: str | None,
    printer_id: int | None,
    ams_id: int,
    slot_id: int,
    start_pct: int | float | None,
    end_pct: int | float | None,
    label_weight_g: float,
    actual_g: float,
    now_iso: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Update per-slot AMS % drift record from one sound completed print. Returns (updated_map, accepted)."""
    out = dict(drift_map or {})
    if (
        start_pct is None
        or end_pct is None
        or not math.isfinite(float(start_pct))
        or not math.isfinite(float(end_pct))
        or not math.isfinite(float(label_weight_g))
        or not math.isfinite(float(actual_g))
    ):
        return out, False

    s_pct = float(start_pct)
    e_pct = float(end_pct)
    lw = float(label_weight_g)
    act = float(actual_g)
    if not (0.0 < e_pct < s_pct <= 100.0) or lw <= 0.0 or act < MIN_SAMPLE_GRAMS:
        return out, False

    ams_drop_g = ((s_pct - e_pct) * lw) / 100.0
    if ams_drop_g < 1.0:
        return out, False

    error_g = act - ams_drop_g
    # Reject wild anomalies (e.g., wrong spool weight or unrecorded mid-print swap).
    if abs(error_g) > max(120.0, act * 0.6):
        return out, False

    ratio = max(0.5, min(2.0, act / ams_drop_g))
    key = tray_drift_key(serial_number, ams_id, slot_id, printer_id)
    prev = dict(out.get(key) or {}) if isinstance(out.get(key), dict) else {}
    prev_samples = int(prev.get("samples") or 0)
    prev_ema_err = float(prev.get("ema_error_g") or 0.0)
    prev_ema_ratio = float(prev.get("ema_ratio") or 1.0)
    prev_max_under = max(0.0, float(prev.get("max_under_read_g") or 0.0))

    if prev_samples <= 0:
        new_ema_err = round(error_g, 2)
        new_ema_ratio = round(ratio, 4)
        new_max_under = round(max(0.0, error_g), 2)
    else:
        new_ema_err = round(prev_ema_err * (1.0 - EMA_ALPHA) + error_g * EMA_ALPHA, 2)
        new_ema_ratio = round(prev_ema_ratio * (1.0 - EMA_ALPHA) + ratio * EMA_ALPHA, 4)
        decayed = prev_max_under * 0.9 if error_g <= 0.0 else prev_max_under
        new_max_under = round(max(decayed, max(0.0, error_g)), 2)

    rec: dict[str, Any] = {
        **prev,
        "ams_id": int(ams_id),
        "slot_id": int(slot_id),
        "samples": prev_samples + 1,
        "ema_error_g": new_ema_err,
        "ema_ratio": new_ema_ratio,
        "max_under_read_g": new_max_under,
        "run_dry_g": round(max(0.0, float(prev.get("run_dry_g") or 0.0)), 1),
        "run_dry_samples": int(prev.get("run_dry_samples") or 0),
        "last_updated": now_iso or datetime.now(timezone.utc).isoformat(),
    }
    rec["recommended_reserve_g"] = compute_recommended_reserve_g(rec)
    out[key] = rec
    return out, True


def commit_tray_run_dry(
    drift_map: dict[str, Any],
    *,
    serial_number: str | None,
    printer_id: int | None,
    ams_id: int,
    slot_id: int,
    last_pct: int | float | None,
    label_weight_g: float,
    retracted_by_tangle: bool = False,
    now_iso: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Commit a confirmed run-dry reading (what AMS reported right before emptying mid-print)."""
    out = dict(drift_map or {})
    if retracted_by_tangle or last_pct is None or not math.isfinite(float(last_pct)) or label_weight_g <= 0.0:
        return out, False
    pct = float(last_pct)
    if pct <= 0.0 or pct > MAX_RUN_DRY_PCT:
        return out, False
    reading_g = round(min(MAX_RUN_DRY_GRAMS, (pct * float(label_weight_g)) / 100.0), 1)
    if reading_g <= 0.0:
        return out, False

    key = tray_drift_key(serial_number, ams_id, slot_id, printer_id)
    prev = dict(out.get(key) or {}) if isinstance(out.get(key), dict) else {}
    prev_n = int(prev.get("run_dry_samples") or 0)
    prev_rd = max(0.0, float(prev.get("run_dry_g") or 0.0))
    new_rd = reading_g if prev_n <= 0 else round(prev_rd * (1.0 - EMA_ALPHA) + reading_g * EMA_ALPHA, 1)

    rec: dict[str, Any] = {
        **prev,
        "ams_id": int(ams_id),
        "slot_id": int(slot_id),
        "samples": int(prev.get("samples") or 0),
        "ema_error_g": round(float(prev.get("ema_error_g") or 0.0), 2),
        "ema_ratio": round(float(prev.get("ema_ratio") or 1.0), 4),
        "max_under_read_g": round(max(0.0, float(prev.get("max_under_read_g") or 0.0)), 2),
        "run_dry_g": new_rd,
        "run_dry_samples": prev_n + 1,
        "last_updated": now_iso or datetime.now(timezone.utc).isoformat(),
    }
    rec["recommended_reserve_g"] = compute_recommended_reserve_g(rec)
    out[key] = rec
    return out, True
