"""Golden Test Fixtures Parity Suite (Python side of Python <-> TypeScript parity contract).

The exact same JSON payloads in `tests/fixtures/*.json` are executed by Vitest in
`ui/src/standalone/__tests__/goldenFixtures.test.ts` so PC (Python) and standalone Android (TS)
can never drift on Bambu colors, RFID matching, Precision Accounting v2, EMA, or Cloud grams.
"""
from __future__ import annotations

import json
from pathlib import Path

from backend.filament_catalog import resolve_bambu_rfid_color_name, resolve_bambu_rfid_line
from backend.gcode_analysis import (
    build_filament_accounting_breakdown,
    classify_runout_risk,
    compute_density_ratio_with_meta,
    compute_self_calibrated_waste_pct,
    resolve_effective_waste_pct,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def test_golden_bambu_colors_and_lines():
    fx = _load("bambu_colors.json")
    for case in fx["color_cases"]:
        got = resolve_bambu_rfid_color_name(
            case["rgba"],
            case["material"],
            case["subtype"],
            case["tray_info_idx"],
        )
        assert got == case["expected_name"], f"Color mismatch for {case}: got {got}"

    for case in fx["line_cases"]:
        mat, sub, label = resolve_bambu_rfid_line(
            case["tray_type"],
            case["tray_sub_brands"],
            case["tray_info_idx"],
        )
        assert mat == case["expected_material"]
        assert sub == case["expected_subtype"]
        assert label == case["expected_label"]


def test_golden_precision_accounting_v2_and_ema():
    fx = _load("precision_accounting_v2.json")

    for c in fx["material_cases"]:
        assert resolve_effective_waste_pct(2, fx["material_factors"], c["material"], c["subtype"]) == (c["pct"], c["source"])

    for c in fx["density_cases"]:
        ratio, meta = compute_density_ratio_with_meta(
            c["spool_density"],
            c["spool_material"],
            c["spool_subtype"],
            c["slicer_density"],
            c["slicer_material"],
            slicer_density_source=c["slicer_density_source"],
        )
        assert abs(ratio - c["expected_ratio"]) < 1e-4, c["name"]
        assert meta["applied"] is c["expected_applied"], c["name"]
        assert meta["density_source"] == c["expected_source"], c["name"]

    for c in fx["breakdown_cases"]:
        total_g, bd = build_filament_accounting_breakdown(
            c["raw_g"],
            waste_multiplier_pct=c["waste_multiplier_pct"],
            startup_overhead_g=c["startup_overhead_g"],
            add_overhead=c["add_overhead"],
            overhead_source=c["overhead_source"],
            flow_cali_active=c["flow_cali_active"],
            density_ratio=c["density_ratio"],
            ams_changes_count=c["ams_changes_count"],
            ams_change_waste_g=c["ams_change_waste_g"],
        )
        assert total_g == c["expected_total_g"], f"{c['name']}: {total_g}"
        assert bd["waste_factor_g"] == c["expected_waste_factor_g"], c["name"]
        assert bd["ams_waste_g"] == c["expected_ams_waste_g"], c["name"]

    for c in fx["ema_cases"]:
        res = compute_self_calibrated_waste_pct(
            c["current_waste_pct"],
            c["expected_remaining_g"],
            c["measured_remaining_g"],
            c["grams_used_since_last_weigh"],
        )
        assert res["updated"] is c["expected_updated"], c["name"]
        assert res["reason"] == c["expected_reason"], c["name"]
        assert abs(res["new_waste_pct"] - c["expected_new_waste_pct"]) < 0.02, c["name"]
        assert abs(res["drift_g"] - c["expected_drift_g"]) < 0.1, c["name"]

    for c in fx["runout_risk_cases"]:
        res = classify_runout_risk(c["after_print_raw_g"], c["drift_margin_g"])
        assert res["level"] == c["expected_level"]
        assert abs(res["shortfall_g"] - c["expected_shortfall_g"]) < 0.01


def test_golden_repair_before_after():
    fx = _load("repair_before_after.json")
    case = fx["spool_overdeduction_case"]
    sp = case["spool"]
    repaired_name = resolve_bambu_rfid_color_name(sp["rgba"], sp["material"], sp["subtype"])
    assert repaired_name == case["expected_repaired_color_name"]

    old_sum = sum(p["old_deducted_g"] for p in case["prints"])
    new_sum = 0.0
    for p in case["prints"]:
        total_g, _ = build_filament_accounting_breakdown(
            p["base_slicer_g"],
            waste_multiplier_pct=p["waste_pct"],
            startup_overhead_g=p["overhead_g"],
            add_overhead=True,
            density_ratio=1.0,
        )
        new_sum += total_g
    assert abs(old_sum - case["expected_old_sum_g"]) < 0.05
    assert abs(new_sum - case["expected_new_sum_g"]) < 0.05
    assert abs((old_sum - new_sum) - case["expected_saved_g"]) < 0.05


def test_golden_mqtt_and_cloud_fixtures_schema():
    mqtt_fx = _load("mqtt_ams_telemetry.json")
    assert mqtt_fx["ams_printing_payload"]["print"]["gcode_state"] == "RUNNING"
    assert int(mqtt_fx["ams_printing_payload"]["print"]["spd_lvl"]) == 3
    assert mqtt_fx["external_spool_active_payload"]["print"]["ams"]["tray_now"] == "254"

    cloud_fx = _load("cloud_tasks_grams.json")
    t1 = cloud_fx["single_color_runout_task"]
    used_so_far = round(t1["weight"] * (t1["progress_pct"] / 100.0), 1)
    rem_needed = round(t1["weight"] - used_so_far, 1)
    after_print = round(t1["spool_remaining_g"] - t1["weight"], 1)
    assert abs(used_so_far - t1["expected_used_so_far_g"]) < 0.2
    assert abs(rem_needed - t1["expected_remaining_needed_g"]) < 0.2
    assert max(0, after_print) == t1["expected_after_print_g"]
    assert classify_runout_risk(after_print, 10.0)["shortfall_g"] == t1["expected_shortfall_g"]
    assert classify_runout_risk(after_print, 10.0)["level"] == t1["expected_risk_level"]

    rfid_fx = _load("rfid_dedupe_scenarios.json")
    assert len(rfid_fx["scenarios"]) == 3


def test_golden_ams_backup_runout_parity():
    from backend.services.ams_backup import evaluate_ams_backup_coverage

    fx = _load("ams_backup_runout.json")
    for case in fx["cases"]:
        res = evaluate_ams_backup_coverage(
            active_spool=case["active_spool"],
            active_ams_id=case["active_ams_id"],
            active_slot_id=case["active_slot_id"],
            slots=case["slots"],
            after_print_g=case["after_print_g"],
            drift_margin_g=case["drift_margin_g"],
        )
        assert res["backup_covered"] is case["expected_backup_covered"], case["name"]
        assert len(res["backup_spools"]) == case["expected_backup_count"], case["name"]
        first_slot = res["backup_spools"][0]["slot_label"] if res["backup_spools"] else None
        assert first_slot == case["expected_first_backup_slot"], case["name"]
        assert abs(float(res["pooled_after_print_g"]) - float(case["expected_pooled_after_print_g"])) < 0.05, case["name"]



def test_mqtt_report_recognition():
    from backend.printer_hub import has_printer_reading

    cases = _load("mqtt_ams_telemetry.json")["report_recognition"]
    for group, expected in (("accept", True), ("ignore", False)):
        for frame in cases[group]:
            assert has_printer_reading(frame.get("print")) is expected, frame


def test_mqtt_partial_job_sequence(tmp_path, monkeypatch):
    import asyncio
    from backend import db
    from backend.printer_hub import PrinterHub

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))

    async def simulate():
        await db.init_db()
        machine = PrinterHub()
        for i, frame in enumerate(_load("mqtt_ams_telemetry.json")["partial_job_sequence"]):
            await machine._handle_mqtt_payload(frame)
            assert machine.state["progress_pct"] == [21, 50, 50, 100, 0][i]
            if i < 2:
                assert machine.state["active_slot"]["slot_id"] == 1
        assert machine.state["current_layer"] == machine.state["remaining_minutes"] == 0
        await machine.wait_for_finalizations(timeout=3)

    asyncio.run(simulate())


def test_partial_frames_between_identically_named_jobs(tmp_path, monkeypatch):
    import asyncio
    from backend import db
    from backend.printer_hub import PrinterHub

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))

    async def simulate():
        await db.init_db()
        machine = PrinterHub()
        for case in _load("mqtt_ams_telemetry.json")["consecutive_jobs"]:
            await machine._handle_mqtt_payload({"print": case["print"]})
            values = [machine.state[k] for k in ("progress_pct", "current_layer", "total_layers", "remaining_minutes")]
            assert values == case["expected"], case["print"]
        await machine.wait_for_finalizations(timeout=3)

    asyncio.run(simulate())


def test_complete_offline_catalog():
    from scripts.export_builtin_catalog import TARGET, catalog
    assert json.loads(TARGET.read_text(encoding="utf-8")) == catalog()


def test_first_observed_cloud_print_grams():
    case = _load("cloud_tasks_grams.json")["first_observed_print"]
    grams, _ = build_filament_accounting_breakdown(
        case["amsDetailMapping"][0]["weight"], waste_multiplier_pct=2.0,
        startup_overhead_g=1.5, add_overhead=True, density_ratio=1.0,
    )
    assert grams == case["expected_debit_g"]


def test_ams_lite_initial_weights_and_uuid_fallback():
    from backend.printer_hub import PrinterHub, _rfid_initial_used_g

    for case in _load("rfid_dedupe_scenarios.json")["capacity"]:
        tray = PrinterHub._build_tray_dict(
            None, 0, 0, {**case, "tag_uid": "00000000", "tray_uuid": "A1B2C3D4"}, True
        )
        assert tray["is_rfid"] and tray["tray_uuid"] == "A1B2C3D4"
        assert tray["tray_weight"] - _rfid_initial_used_g(tray["tray_weight"], tray["remain"]) == case["expected_remaining"]


def test_slot_hardware_reports_material_independently_of_inventory():
    from backend.printer_hub import PrinterHub

    data = _load("mqtt_ams_telemetry.json")["material_conflict"]
    trays = data["print"]["ams"]["ams"][0]["tray"]
    hardware = [PrinterHub._build_tray_dict(None, 0, index, item, True) for index, item in enumerate(trays)]
    assert [item["tray_type"] for item in hardware] == ["PETG", "PLA"]
    assert [item["slot_id"] for item in hardware] == [0, 1]


def test_cloud_task_flat_trays_and_external_positions():
    from backend.bambu_cloud import map_cloud_ams_detail

    for row in _load("cloud_tasks_grams.json")["slot_keys"]:
        assert ":".join(map(str, map_cloud_ams_detail(row))) == row["key"]


def test_stopped_layer_grams_include_only_unskipped_extrusion():
    from backend.gcode_analysis import GcodeAnalysis, slot_grams_from_analysis
    ga = GcodeAnalysis(total_layers=3,mm_layer_tool={1:{0:40},2:{0:40,1:60},3:{0:40}},
                       obj_layer_tool={101:{2:{0:10},3:{0:10}}})
    for sample in _load("stopped_layer.json"):
        for offset,key in [(0,"full_g"),(-1,"before_g")]:
            grams = slot_grams_from_analysis(ga,{1:12,2:6},sample["layer"]+offset,{101:1} if sample["skipped"] else {})
            assert grams[sample["slot"]] == sample[key]


def test_same_colour_is_not_a_material_match():
    from backend.bambu_cloud import material_conflict
    for case in _load("cloud_tasks_grams.json")["material_checks"]:
        assert material_conflict(case["report"], case["reel"]) is case["conflict"]


def test_live_mass_is_not_inferred_from_time_or_previous_job(monkeypatch):
    from backend import core
    from backend.printer_hub import ActivePrintSession
    from backend.services.live_plan import read_plan
    from backend.threemf import FilamentSlotEstimate, Parsed3MF

    task = _load("cloud_tasks_grams.json")["single_feed_live"]
    reel = dict(id=19, material="PLA", remaining_g=task["stock"], brand="Sim", rgba="445566FF", label_weight=1000)
    slot = dict(ams_id=0, slot_id=1, title="A2", spool=reel)
    state = dict(gcode_state="RUNNING", total_layers=225, active_slot=dict(ams_id=0, slot_id=1),
                 printer_id=1, serial_number=task["deviceId"], subtask_id=str(task["id"]))
    session = ActivePrintSession(printer_id=1, subtask_id=str(task["id"]), ams_mapping=[1])
    monkeypatch.setattr(core.hub, "_active_session", session)

    def live(**settings):
        return core._compute_active_print_filament(
            state, [slot], [reel], [dict(status="printing", id=12, filament_grams=67.8)],
            settings=dict(waste_multiplier_pct="0", per_print_overhead_g="0") | settings)

    for pct, layer, minutes in task["phases"]:
        state.update(progress_pct=pct, current_layer=layer, remaining_minutes=minutes)
        unknown = live(waste_multiplier_pct="2.24", per_print_overhead_g="1.5")
        assert not unknown["has_usage_estimate"] and unknown["runout_risk"] == "unknown"
        assert unknown["estimated_total_g"] == unknown["used_so_far_g"] == session.max_used_so_far_g == 0
    for changes in ({"deviceId": "OTHER"}, {"id": 44}, {"status": 2}, {"weight": 55}):
        assert read_plan(state, session, [dict(task, **changes)]) is None
    assert read_plan(state, session, [task, task]) is None
    session.cloud_plan = read_plan(state, session, [task])
    for pct, layer, minutes in task["phases"]:
        state.update(progress_pct=pct, current_layer=layer, remaining_minutes=minutes)
        info = live()
        assert info["plan_source"] == "cloud"
        assert info["raw_estimated_total_g"] == info["plate_grams"] == task["weight"]
        assert info["spool_after_g"] == round(task["remaining"], 1)
        if layer == 0:
            assert info["used_so_far_g"] == 0
    adjusted = live(waste_multiplier_pct="2", per_print_overhead_g="1.5")
    assert adjusted["estimated_total_g"] == 201.29
    assert adjusted["plate_grams"] == task["weight"]
    session.parsed_3mf = Parsed3MF(total_grams=188, slots=[FilamentSlotEstimate(1, 188)])
    assert live()["plate_grams"] == 188 and live()["plan_source"] == "3mf"
    state["subtask_id"] = "90000"
    assert not live()["has_usage_estimate"]


def test_mqtt_preference():
    from backend.printer_hub import mqtt_preference
    for case in _load("mqtt_ams_telemetry.json")["routing"]:
        settings = {"bambu_cloud_uid": "fixture", "bambu_cloud_token": "fixture"} if case["cloud"] else {}
        mode = mqtt_preference(case["lan_only"], settings)
        selected = ("lan" if case["local"] and mode != "cloud_only" else
                    "cloud" if case["cloud"] and mode != "lan_only" else "none")
        assert selected == case["expected"]
    assert mqtt_preference(None, settings) == "auto"


def test_real_empty_reel_drives_smoothed_correction():
    from backend.gcode_analysis import compute_self_calibrated_waste_pct
    case = _load("precision_accounting_v2.json")["empty_spool"]
    result = compute_self_calibrated_waste_pct(case["old"], case["label"]-case["used"], 0, case["used"])
    assert result["updated"] and result["drift_g"] == case["drift"]
    assert result["new_waste_pct"] == case["new"]


def test_open_print_phone_snapshot_only_exports_unambiguous_feeds():
    from backend.services.active_feed import mobile_feed
    expected = _load("cloud_tasks_grams.json")["phone_handoff"]["open"]["running_feed"]
    raw = dict(version=1, slots=[[0, 1, 10]], materials=[[0, 1, "PLA"]], changes=[], swaps=[])
    assert mobile_feed(json.dumps(raw)) == expected
    assert mobile_feed(json.dumps(dict(raw, changes=[[12, 0, 1, 11]]))) == {}
    assert mobile_feed(json.dumps(dict(raw, swaps=[{"old_spool_id": 10}]))) == {}
    assert mobile_feed("{") == {}
    assert mobile_feed(None) is None


def test_header_materials_follow_project_tools(tmp_path):
    import json
    from pathlib import Path
    import zipfile
    from backend.threemf import parse_3mf_file
    cases=json.loads((Path(__file__).parent/"fixtures/plate_materials.json").read_text())
    path=tmp_path/"test.gcode.3mf"
    for case in cases:
        header=f"; total filament weight [g] = {case['grams']}\n; filament used [g] = "+", ".join(map(str,case["weights"]))
        for project in (False,True):
            with zipfile.ZipFile(path,"w") as z:
                if project:
                    z.writestr("Metadata/project_settings.config",json.dumps({"filament_type":case["types"]}))
                else:
                    header+="\n; filament_type = "+";".join(case["types"])
                z.writestr("Metadata/plate_1.gcode",header.split("\n; filament_type")[0] if project else header)
            plan=parse_3mf_file(path,1)
            assert plan.total_grams==case["grams"]
            assert [s.filament_type for s in plan.slots]==case["expected"]
            assert [s.slot_id for s in plan.slots]==[i+1 for i,g in enumerate(case["weights"]) if g]
