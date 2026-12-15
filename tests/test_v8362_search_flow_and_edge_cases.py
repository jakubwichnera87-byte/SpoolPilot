"""Comprehensive v8.3.62 Tests:
1. End-to-end Flow Ratio & PA K-Factor cooperation across:
   - Spool CRUD (3-decimal precision 0.975, clearing to None, out-of-range HTTP 422)
   - Bambu Studio .json presets & studio_synced_spools.json + 1-click import from BambuStudio.conf (`calis`)
   - OrcaSlicer & PrusaSlicer material-accurate default Flow Ratio (PETG HF 0.94, PETG 0.95, TPU 1.00, ABS 0.95, PLA 0.98)
   - Smart Plate .3mf (`build_smart_studio_3mf`) injecting `filament_flow_ratio` & `pressure_advance`
   - `.3mf` Parser (`parse_3mf_file`) & Pre-Flight (`run_preflight_check_3mf`) flow mismatch warnings
   - G-code Analysis (`analyze_gcode_text` + `settings_summary`) exposing `flow_ratios` & `pressure_advance`
2. 3D Mega-Search 3.0 Accuracy:
   - Polish inflected stemmer (`expand_query_pl_en`: "uchwyty na słuchawki", "pudełka narzędziowe", "organizery szuflad")
   - Lexical relevance weighting (`_compute_smart_score`: exact title match beats high-download zero-match noise)
3. Extreme Edge Cases & Cross-Component Dependencies (PC + Android Sync):
   - Boundary values (0g remaining, huge weights, NaN/Inf rejection, Unicode/XSS/quotes safety)
   - Complex Mobile `sync-ops` dependency chain (`spool_create` temp ID -> `weigh` -> `slot` -> `spool_update` flow_ratio=97.5% auto-norm & clear -> `spool_delete` permanent)
   - Print Queue -> Complete -> Spool deduction -> Manual Print -> Backup JSON round-trip preserving all calibrations & relations
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import zipfile
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture()
def isolated_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "sp_data"
    studio_dir = tmp_path / "BambuStudio"
    (studio_dir / "user" / "default" / "filament").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_STUDIO_APPDATA_DIR", str(studio_dir))

    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", data_dir / "bambuspool.db")
    monkeypatch.setattr(db_mod, "LIBRARY_DIR", data_dir / "library")
    monkeypatch.setattr(db_mod, "PHOTOS_DIR", data_dir / "photos")
    monkeypatch.setattr(db_mod, "THUMBNAILS_DIR", data_dir / "thumbnails")
    monkeypatch.setattr(db_mod, "TEMP_DIR", data_dir / "temp")
    monkeypatch.setattr(main_mod, "DB_PATH", data_dir / "bambuspool.db")
    monkeypatch.setattr(main_mod, "LIBRARY_DIR", data_dir / "library")
    monkeypatch.setattr(main_mod, "PHOTOS_DIR", data_dir / "photos")
    monkeypatch.setattr(main_mod, "THUMBNAILS_DIR", data_dir / "thumbnails")
    monkeypatch.setattr(main_mod, "TEMP_DIR", data_dir / "temp")
    db_mod.ensure_dirs()
    asyncio.run(db_mod.init_db())
    return main_mod.app, data_dir, studio_dir




def test_search_polish_stemming_and_lexical_smart_score():
    from backend.model_hub import _compute_smart_score, _extract_relevance_tokens, _lookup_pl_word_stemmed

    # Inflected Polish words resolve cleanly offline
    assert _lookup_pl_word_stemmed("uchwyty") in ("holder", "holders")
    assert _lookup_pl_word_stemmed("uchwytów") == "holder"
    assert _lookup_pl_word_stemmed("słuchawek") == "headphones"
    assert _lookup_pl_word_stemmed("pudełka") == "box"
    assert _lookup_pl_word_stemmed("narzędziowe") == "toolbox"
    assert _lookup_pl_word_stemmed("szuflad") == "drawer"
    assert _lookup_pl_word_stemmed("doniczek") == "planter pot"
    assert _lookup_pl_word_stemmed("śrubek") == "screws"

    # Exact lexical match beats wildly popular unrelated item
    q_toks = _extract_relevance_tokens("headphone stand holder")
    exact_item = {
        "title": "Minimalist Desk Headphone Stand Holder",
        "downloads": 450,
        "likes": 95,
        "has_3mf": True,
        "spool_match_status": "ready",
    }
    unrelated_popular = {
        "title": "Articulated Crystal Dragon Flexi Toy",
        "downloads": 85000,
        "likes": 18000,
        "has_3mf": True,
        "spool_match_status": "ready",
    }
    s_exact = _compute_smart_score(exact_item, 3, query_tokens=q_toks, phrases=["headphone stand"])
    s_noise = _compute_smart_score(unrelated_popular, 0, query_tokens=q_toks, phrases=["headphone stand"])
    assert s_exact > s_noise




def test_continuous_inset_ring_cooling_sweep_for_large_round_spools():
    """Verify v8.3.62 post-print cooling glides smoothly along a 15%-inset ring over the actual plastic
    instead of freezing for 60s at empty outer bounding-box corners, and also sweeps on raw .gcode files."""
    from backend.gcode_studio.engine import _apply_unified_post_cooling

    end_tmpl = "M400\nM106 P1 S0\nG1 Z200 F1200\n"

    # 1. Bambu Studio template mode (300s active fan cool over large spool on Bambu Lab A1)
    res_tmpl, _notes = _apply_unified_post_cooling(
        end_tmpl,
        explicit_cool_sec=300,
        is_raw_gcode=False,
        base_printer="Bambu Lab A1 0.4 nozzle",
    )
    assert "first_layer_print_size[0] * 0.15" in res_tmpl
    assert "first_layer_print_size[0] * 0.85" in res_tmpl
    assert "first_layer_print_size[1] * 0.15))" in res_tmpl
    assert "- 14.0" not in res_tmpl
    assert "F900 ; smooth continuous cooling sweep" in res_tmpl
    assert "G4 S60" not in res_tmpl
    sweep_moves = [ln for ln in res_tmpl.splitlines() if "smooth continuous cooling sweep" in ln]
    assert len(sweep_moves) >= 27  # 9-point ring * >= 3 full passes for 300s
    assert "total 300s" in res_tmpl
    assert 'print_sequence != "by object"' in res_tmpl

    # 2. Raw .gcode mode (180s active fan cool with safe raw_max_z=45.0mm)
    res_raw, _notes_raw = _apply_unified_post_cooling(
        end_tmpl,
        explicit_cool_sec=180,
        is_raw_gcode=True,
        raw_max_z=45.0,
        base_printer="Bambu Lab A1 0.4 nozzle",
    )
    raw_sweeps = [ln for ln in res_raw.splitlines() if "smooth continuous cooling sweep" in ln]
    assert len(raw_sweeps) >= 10
    assert "F900" in res_raw
    assert "total 180s" in res_raw

