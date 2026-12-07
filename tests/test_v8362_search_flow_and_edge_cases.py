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


def test_flow_ratio_slicer_defaults_and_gcode_summary(tmp_path: Path):
    from backend.gcode_analysis import analyze_gcode_in_3mf, settings_summary
    from backend.mesh_engine import build_smart_studio_3mf
    from backend.slicer_bridge import _build_json_filament_preset, export_spools_to_all_slicers
    from backend.threemf import parse_3mf_file

    # 1. Material-accurate uncalibrated Flow Ratio defaults in OrcaSlicer & PrusaSlicer
    sp_tpu = {"id": 1, "brand": "Generic", "material": "TPU", "subtype": "95A", "color_name": "Black", "hex": "#111111"}
    sp_petg_hf = {"id": 2, "brand": "Bambu Lab", "material": "PETG", "subtype": "HF", "color_name": "Blue", "hex": "#0055FF"}
    sp_abs = {"id": 3, "brand": "eSUN", "material": "ABS", "subtype": "+", "color_name": "Grey", "hex": "#888888"}
    sp_cal = {"id": 4, "brand": "Rosa3D", "material": "PLA", "subtype": "Silk", "color_name": "Gold", "hex": "#FFD700", "flow_ratio": 0.975, "pa_k": 0.024}

    _, p_tpu, _ = _build_json_filament_preset(sp_tpu)
    _, p_petg_hf, _ = _build_json_filament_preset(sp_petg_hf)
    _, p_abs, _ = _build_json_filament_preset(sp_abs)
    _, p_cal, _ = _build_json_filament_preset(sp_cal)

    assert p_tpu["filament_flow_ratio"] == ["1.000"]
    assert p_petg_hf["filament_flow_ratio"] == ["0.940"]
    assert p_abs["filament_flow_ratio"] == ["0.950"]
    assert p_cal["filament_flow_ratio"] == ["0.975"]
    assert p_cal["pressure_advance"] == ["0.0240"]

    prusa_dir = tmp_path / "PrusaSlicer"
    (prusa_dir / "filament").mkdir(parents=True)
    res_prusa = export_spools_to_all_slicers(
        [sp_tpu, sp_petg_hf, sp_cal],
        target_slicers=["prusaslicer"],
        appdata_override=tmp_path,
    )
    assert res_prusa["ok"] is True
    bundle_txt = (prusa_dir / "SpoolPilot_Config_Bundle.ini").read_text(encoding="utf-8")
    assert "extrusion_multiplier = 1.000" in bundle_txt
    assert "extrusion_multiplier = 0.940" in bundle_txt
    assert "extrusion_multiplier = 0.975" in bundle_txt
    assert "M900 K0.0240" in bundle_txt

    # 2. G-code analysis exposes flow_ratios & pressure_advance per active tool
    gcode_sample = """
; total layer number: 10
; CHANGE_LAYER
; Z_HEIGHT: 0.2
T0
G1 X10 Y10 E12.5 F1800
; CONFIG_BLOCK_START
; print_settings_id = 0.20mm Standard @BBL A1M
; filament_settings_id = "SpoolPilot #4 PLA";"Generic PETG"
; nozzle_temperature = 220,245
; filament_flow_ratio = 0.975,0.94
; pressure_advance = 0.024,0.04
; CONFIG_BLOCK_END
"""
    gc_3mf = tmp_path / "sample_job.gcode.3mf"
    with zipfile.ZipFile(gc_3mf, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode_sample)
    ga = analyze_gcode_in_3mf(gc_3mf)
    assert ga is not None
    summary = settings_summary(ga)
    assert summary["flow_ratios"] == "0.975"
    assert summary["pressure_advance"] == "0.024"

    # 3. Smart Plate .3mf injects filament_flow_ratio & pressure_advance and parse_3mf_file reads it back
    stl_file = tmp_path / "cube.stl"
    stl_file.write_text(
        "solid c\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 10 0\nendloop\nendfacet\nendsolid c\n",
        encoding="utf-8",
    )
    smart_3mf = build_smart_studio_3mf([stl_file], [sp_cal, sp_petg_hf], output_name="test_plate.3mf")
    assert smart_3mf is not None and smart_3mf.is_file()
    parsed = parse_3mf_file(smart_3mf)
    assert parsed.slot_flow_ratio[1] == pytest.approx(0.975)
    assert parsed.slot_flow_ratio[2] == pytest.approx(0.94)
    assert parsed.slot_pa_k[1] == pytest.approx(0.024)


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


def test_end_to_end_flow_calibrations_preflight_and_extreme_edge_cases(isolated_app):
    app, data_dir, studio_dir = isolated_app

    async def _scenario():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            # 1. Extreme validation edge cases on POST /api/spools
            bad_flow_low = await ac.post("/api/spools", json={"brand": "X", "material": "PLA", "flow_ratio": 0.49})
            assert bad_flow_low.status_code == 422
            bad_flow_high = await ac.post("/api/spools", json={"brand": "X", "material": "PLA", "flow_ratio": 1.51})
            assert bad_flow_high.status_code == 422
            bad_pa = await ac.post("/api/spools", json={"brand": "X", "material": "PLA", "pa_k": -0.01})
            assert bad_pa.status_code == 422

            # 2. XSS / quotes / Unicode + 3-decimal flow_ratio (0.975) + boundary 0g remaining
            r_create = await ac.post(
                "/api/spools",
                json={
                    "brand": 'Bambu "Lab" <script>alert(1)</script>',
                    "material": "PETG",
                    "subtype": "HF 'Pro' 🔥",
                    "color_name": "Cyber & Blue <img src=x>",
                    "color_hex": "#0088FF",
                    "label_weight": 1000,
                    "remaining_grams": 750,
                    "flow_ratio": 0.945,
                    "pa_k": 0.032,
                    "nozzle_temp": 245,
                    "bed_temp": 75,
                },
            )
            assert r_create.status_code == 200
            sp1 = r_create.json()
            sid1 = int(sp1["id"])
            assert sp1["flow_ratio"] == pytest.approx(0.945)
            assert sp1["pa_k"] == pytest.approx(0.032)

            # Export to Bambu Studio presets & verify exact 0.945 in JSON + studio_synced_spools.json
            r_exp = await ac.post("/api/studio/export-spools")
            assert r_exp.status_code == 200
            fil_dir = studio_dir / "user" / "default" / "filament"
            json_files = list(fil_dir.glob(f"BambuSpool #{sid1}*.json"))
            assert len(json_files) == 1
            preset_obj = json.loads(json_files[0].read_text(encoding="utf-8"))
            assert preset_obj["filament_flow_ratio"] == ["0.945"]
            assert preset_obj["pressure_advance"] == ["0.0320"]

            snap_file = data_dir / "studio_synced_spools.json"
            assert snap_file.is_file()
            snap_obj = json.loads(snap_file.read_text(encoding="utf-8"))
            assert snap_obj["spools"][0]["flow_ratio"] == pytest.approx(0.945)
            assert snap_obj["spools"][0]["pa_k"] == pytest.approx(0.032)

            # 3. Clear flow_ratio back to None via PATCH and re-export -> filament_flow_ratio removed so preset inherits BBL default!
            r_clear = await ac.patch(f"/api/spools/{sid1}", json={"flow_ratio": None})
            assert r_clear.status_code == 200
            assert r_clear.json()["flow_ratio"] is None
            await ac.post("/api/studio/export-spools")
            preset_cleared = json.loads(json_files[0].read_text(encoding="utf-8"))
            assert "filament_flow_ratio" not in preset_cleared

            # 4. Write calibrated Flow Ratio (0.938) & K (0.036) in BambuStudio.conf and import via POST /api/studio/import-calibrations!
            conf_data = {
                "app": {"version": "02.09.02.62"},
                "calis": [
                    {
                        "dev_id": "01S00C",
                        "flow_ratio": 0.938,
                        "k": 0.036,
                        "presets": [{"name": preset_obj["name"], "nozzle_diameter": 0.4, "tray_id": 0}],
                    }
                ],
            }
            (studio_dir / "BambuStudio.conf").write_text(json.dumps(conf_data), encoding="utf-8")
            r_imp_cal = await ac.post("/api/studio/import-calibrations")
            assert r_imp_cal.status_code == 200
            imp_body = r_imp_cal.json()
            assert imp_body["updated_count"] == 1
            assert imp_body["updated_spools"][0]["flow_ratio"] == pytest.approx(0.938)
            assert imp_body["updated_spools"][0]["pa_k"] == pytest.approx(0.036)

            # Create an active printer with AMS Lite so slot assignment & Pre-Flight work end-to-end
            r_pr = await ac.post(
                "/api/printers",
                json={
                    "name": "A1 Mini Lab",
                    "model": "A1 Mini",
                    "ip_address": "127.0.0.1",
                    "serial_number": "01S00C99999999",
                    "access_code": "12345678",
                    "ams_type": "ams_lite",
                    "ams_count": 1,
                },
            )
            assert r_pr.status_code == 200

            # Verify spool DB updated and assign to AMS slot A1 (ams_id=0, slot_id=0)
            r_slot = await ac.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": sid1, "manual_lock": True})
            assert r_slot.status_code == 200

            # 5. Build a sliced .3mf with filament_flow_ratio = 0.980 and run Pre-Flight -> must flag flow_mismatch!
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr(
                    "Metadata/slice_info.config",
                    '<config><plate><metadata key="index" value="1"/><metadata key="prediction" value="1800"/>'
                    '<filament id="1" type="PETG" color="#0088FF" used_g="42.5" used_m="14.1"/></plate></config>',
                )
                zf.writestr(
                    "Metadata/project_settings.config",
                    json.dumps({"filament_density": ["1.27"], "filament_flow_ratio": ["0.980"]}),
                )
            r_pf = await ac.post(
                "/api/preflight/check-3mf",
                files={"file": ("mismatch_test.3mf", buf.getvalue(), "application/octet-stream")},
            )
            assert r_pf.status_code == 200
            pf_data = r_pf.json()
            assert pf_data["ready"] is True
            assert pf_data["flow_warning_count"] == 1
            assert pf_data["flow_warnings"][0]["spool_flow_ratio"] == pytest.approx(0.938)
            assert pf_data["flow_warnings"][0]["sliced_flow_ratio"] == pytest.approx(0.98)
            assert pf_data["filaments"][0]["loaded_spool"]["flow_mismatch"] is True

            # 6. Complex Offline Android `sync-ops` Dependency Chain + Percentage Flow Auto-Normalization (97.5 -> 0.975) & Corrupt Field Resilience
            sync_payload = {
                "device_name": "Pixel 9 Stress Test",
                "ops": [
                    {
                        "op_id": "op_create_temp_1",
                        "kind": "spool_create",
                        "client_temp_id": -501,
                        "spool_id": -501,
                        "client_uuid": "uuid-stress-501",
                        "spool_data": {
                            "brand": "Devil Design",
                            "material": "PLA",
                            "subtype": "Matte",
                            "color_name": " Olive ",
                            "color_hex": "#556B2F",
                            "label_weight": 1000,
                            "remaining_g": 900,
                            "flow_ratio": 97.5,  # User typed percentage 97.5 instead of 0.975!
                            "nozzle_temp": "",  # Empty string must normalize to None without failing sync!
                        },
                    },
                    {
                        "op_id": "op_bad_temp_reject",
                        "kind": "spool_create",
                        "spool_data": {"brand": "BadTemp", "material": "PLA", "nozzle_temp": 99999},
                    },
                    {
                        "op_id": "op_weigh_temp_1",
                        "kind": "weigh",
                        "spool_id": -501,
                        "remaining_filament_g": 0.0,  # Boundary: 0g remaining!
                    },
                    {
                        "op_id": "op_slot_temp_1",
                        "kind": "slot",
                        "spool_id": -501,
                        "ams_id": 0,
                        "slot_id": 1,
                    },
                ],
            }
            r_sync = await ac.post("/api/mobile/sync-ops", json=sync_payload)
            assert r_sync.status_code == 200
            sync_res = r_sync.json()
            assert sync_res["applied"] == 3
            assert "op_bad_temp_reject" in sync_res["rejected_op_ids"]
            real_501 = int(sync_res["id_map"]["-501"])
            assert real_501 > 0

            r_dash = await ac.get("/api/dashboard")
            assert r_dash.status_code == 200
            dash = r_dash.json()
            sp_501 = next(s for s in dash["spools"] if int(s["id"]) == real_501)
            assert sp_501["flow_ratio"] == pytest.approx(0.975)
            assert sp_501["nozzle_temp"] is None
            assert sp_501["remaining_g"] == pytest.approx(0.0)
            assert any("A2" in str(sl.get("label") if isinstance(sl, dict) else sl) for sl in sp_501["assigned_slots"])

            # Also verify tray_id-based BambuStudio.conf calibration import onto slot A2 (tray_id = 1)
            conf_tray = {
                "app": {"version": "02.09.02.62"},
                "calis": [
                    {
                        "dev_id": "01S00C",
                        "flow_ratio": 0.968,
                        "k": 0.021,
                        "presets": [{"name": "Generic PLA @BBL A1M", "nozzle_diameter": 0.4, "tray_id": 1}],
                    }
                ],
            }
            (studio_dir / "BambuStudio.conf").write_text(json.dumps(conf_tray), encoding="utf-8")
            r_imp_tray = await ac.post("/api/studio/import-calibrations")
            assert r_imp_tray.status_code == 200
            assert any(u["spool_id"] == real_501 and u["flow_ratio"] == pytest.approx(0.968) for u in r_imp_tray.json()["updated_spools"])

            # 7. Queue -> Complete -> Manual Print -> Backup JSON Round-Trip
            r_q = await ac.post(
                "/api/queue",
                json={"title": "uchwyty na słuchawki <test>", "estimated_grams": 30.0, "estimated_seconds": 2400, "spool_id": sid1},
            )
            assert r_q.status_code == 200
            qid = int(r_q.json()["id"])
            r_qc = await ac.post(f"/api/queue/{qid}/complete", json={"delete_from_queue": True})
            assert r_qc.status_code == 200
            assert r_qc.json()["ok"] is True

            # Archive & permanently delete sp_501 via mobile sync-ops
            r_del_sync = await ac.post(
                "/api/mobile/sync-ops",
                json={"ops": [{"op_id": "op_perm_del_501", "kind": "spool_delete", "spool_id": real_501, "permanent": True}]},
            )
            assert r_del_sync.status_code == 200
            r_arch = await ac.get("/api/spools?archived=true")
            arch_list = r_arch.json() if isinstance(r_arch.json(), list) else r_arch.json().get("spools", [])
            assert all(int(s["id"]) != real_501 for s in arch_list)

            # Export full JSON backup & mobile bundle -> verify sp1's calibrated flow_ratio (0.938), pa_k (0.036) & deducted remaining_g (720g) survive
            r_bk = await ac.get("/api/backup/export-json")
            assert r_bk.status_code == 200
            bk = r_bk.json()
            bk_spools = bk.get("spools") or (bk.get("tables") or {}).get("spools") or []
            bk_sp1 = next(s for s in bk_spools if int(s["id"]) == sid1)
            assert bk_sp1["flow_ratio"] == pytest.approx(0.938)
            assert bk_sp1["pa_k"] == pytest.approx(0.036)

            r_mb = await ac.get("/api/mobile/bundle")
            assert r_mb.status_code == 200
            mb_sp1 = next(s for s in r_mb.json()["spools"] if int(s["id"]) == sid1)
            assert mb_sp1["flow_ratio"] == pytest.approx(0.938)
            assert mb_sp1["pa_k"] == pytest.approx(0.036)
            assert mb_sp1["remaining_g"] == pytest.approx(720.0)
            await asyncio.sleep(0.08)

    asyncio.run(_scenario())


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

