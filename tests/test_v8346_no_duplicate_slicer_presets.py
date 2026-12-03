"""v8.3.46 regression tests: permanently eliminate duplicate weight-suffixed slicer .json presets."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend import bambu_studio, db, main as main_mod, slicer_bridge


def _spool(sid: int = 5, rem_g: float = 1000.0, cost: float = 69.0, flow: float | None = None, archived: bool = False) -> dict:
    sp = {
        "id": sid,
        "brand": "Bambu Lab",
        "material": "PLA",
        "color_name": "Matte Ivory White",
        "hex": "#F4F2EA",
        "remaining_g": rem_g,
        "cost_per_kg": cost,
        "archived": archived,
    }
    if flow is not None:
        sp["flow_ratio"] = flow
    return sp


def test_weight_changes_never_create_duplicate_json_presets_across_all_slicers(tmp_path: Path):
    """Exporting the same spool after multiple prints (1000g -> 842g -> 615g -> 120g) must NEVER
    create extra .json/.info/.ini files or churn unchanged files, even if legacy callers pass include_*=True.
    """
    appdata = tmp_path / "AppData"
    bs_dir = appdata / "BambuStudio" / "user" / "123456789" / "filament"
    bs_dir.mkdir(parents=True, exist_ok=True)

    # First export at 1000g (even with legacy include_remaining_in_name=True)
    r1 = slicer_bridge.export_spools_to_all_slicers(
        [_spool(5, 1000.0)],
        bambu_uid="123456789",
        include_remaining_in_name=True,
        appdata_override=appdata,
    )
    assert r1["ok"] is True
    assert r1["slicers"]["bambu_studio"]["exported_count"] == 1
    assert r1["slicers"]["bambu_studio"]["files_written"] >= 1

    bs_jsons = list(bs_dir.glob("*.json"))
    assert len(bs_jsons) == 1
    first_stem = bs_jsons[0].stem
    assert "[1000g]" not in first_stem and "(1000g)" not in first_stem
    first_info = (bs_dir / f"{first_stem}.info").read_text(encoding="utf-8")
    assert "sync_info = create" in first_info

    # Subsequent weight changes: 842g, 615g, 120g -> MUST remain the exact same 1 file with 0 disk rewrites!
    for w in (842.0, 615.0, 120.0):
        rn = slicer_bridge.export_spools_to_all_slicers(
            [_spool(5, w)],
            bambu_uid="123456789",
            include_remaining_in_name=True,
            appdata_override=appdata,
        )
        assert rn["ok"] is True
        assert rn["slicers"]["bambu_studio"]["files_written"] == 0
        assert rn["slicers"]["bambu_studio"]["unchanged_count"] >= 1
        assert rn["slicers"]["orcaslicer"]["files_written"] == 0
        assert rn["slicers"]["creality_print"]["files_written"] == 0

        assert [p.stem for p in bs_dir.glob("*.json")] == [first_stem]
        assert len(list((appdata / "OrcaSlicer" / "user" / "default" / "filament").glob("*.json"))) == 1
        assert len(list((appdata / "Creality" / "Creality Print" / "6.0" / "user" / "default" / "filament").glob("*.json"))) == 1
        assert len(list((appdata / "PrusaSlicer" / "filament").glob("*.ini"))) == 1

    # Metadata change (cost/flow) updates the SAME file in-place with sync_info = update (still 1 file!)
    r_upd = bambu_studio.export_spools_to_bambu_studio_presets(
        [_spool(5, 120.0, cost=89.0, flow=0.96)],
        bambu_uid="123456789",
        appdata_override=appdata / "BambuStudio",
    )
    assert r_upd["ok"] is True
    assert r_upd["files_written"] >= 1
    assert [p.stem for p in bs_dir.glob("*.json")] == [first_stem]
    upd_json = json.loads((bs_dir / f"{first_stem}.json").read_text(encoding="utf-8"))
    assert upd_json["filament_cost"] == ["89"]
    assert upd_json["filament_flow_ratio"] == ["0.960"]
    upd_info = (bs_dir / f"{first_stem}.info").read_text(encoding="utf-8")
    assert "sync_info = update" in upd_info

    # Archiving the spool deletes its .json and .info cleanly
    r_arch = bambu_studio.export_spools_to_bambu_studio_presets(
        [_spool(5, 0.0, archived=True)],
        bambu_uid="123456789",
        appdata_override=appdata / "BambuStudio",
    )
    assert r_arch["ok"] is True
    assert r_arch["exported_count"] == 0
    assert list(bs_dir.glob("*.json")) == []
    assert list(bs_dir.glob("*.info")) == []


def test_cleanup_and_sync_sweep_legacy_weight_duplicates_preserving_custom_presets(tmp_path: Path):
    """Pre-existing cluttered weight-suffixed BambuSpool & SpoolPilot files across all slicers
    are automatically swept away while non-managed user presets remain untouched.
    """
    appdata = tmp_path / "AppData"
    bs_fil = appdata / "BambuStudio" / "user" / "987654" / "filament"
    bs_base = bs_fil / "base"
    orca_fil = appdata / "OrcaSlicer" / "user" / "default" / "filament"
    creality_fil = appdata / "Creality" / "Creality Print" / "6.0" / "user" / "default" / "filament"
    prusa_fil = appdata / "PrusaSlicer" / "filament"
    for d in (bs_fil, bs_base, orca_fil, creality_fil, prusa_fil):
        d.mkdir(parents=True, exist_ok=True)

    # Plant legacy weight-suffixed clutter across all 4 slicers
    clutter = [
        bs_fil / "BambuSpool #5 Bambu Lab PLA Matte Ivory White [1000g].json",
        bs_fil / "BambuSpool #5 Bambu Lab PLA Matte Ivory White [1000g].info",
        bs_fil / "BambuSpool #5 Bambu Lab PLA Matte Ivory White [842g].json",
        bs_fil / "BambuSpool #5 Bambu Lab PLA Matte Ivory White [842g].info",
        bs_fil / "SpoolPilot #5 Bambu Lab PLA Matte Ivory White (710g).json",
        bs_base / "BambuSpool #5 Bambu Lab PLA Matte Ivory White [600g].json",
        orca_fil / "SpoolPilot #5 Bambu Lab PLA Matte Ivory White (950g).json",
        orca_fil / "SpoolPilot #5 Bambu Lab PLA Matte Ivory White (950g).info",
        orca_fil / "BambuSpool #5 Bambu Lab PLA Matte Ivory White [800g].json",
        creality_fil / "SpoolPilot #5 Bambu Lab PLA Matte Ivory White (950g).json",
        prusa_fil / "SpoolPilot #5 Bambu Lab PLA Matte Ivory White (950g).ini",
    ]
    for f in clutter:
        f.write_text("{}", encoding="utf-8")

    # Plant user's own unrelated custom presets — MUST NEVER be touched!
    user_custom_bs = bs_fil / "My Custom Silk PLA.json"
    user_custom_orca = orca_fil / "My Custom PETG.json"
    user_custom_bs.write_text('{"name":"My Custom Silk PLA"}', encoding="utf-8")
    user_custom_orca.write_text('{"name":"My Custom PETG"}', encoding="utf-8")

    # 1. Direct startup/manual cleanup helper sweeps all legacy weight-suffixed duplicates
    clean_res = slicer_bridge.cleanup_duplicate_slicer_presets(bambu_uid="987654", appdata_override=appdata)
    assert clean_res["ok"] is True
    assert clean_res["removed_files"] == len(clutter)
    assert clean_res["removed_by_slicer"]["bambu_studio"] == 6
    assert clean_res["removed_by_slicer"]["orcaslicer"] == 3
    assert clean_res["removed_by_slicer"]["creality_print"] == 1
    assert clean_res["removed_by_slicer"]["prusaslicer"] == 1
    for f in clutter:
        assert not f.exists()
    assert user_custom_bs.is_file()
    assert user_custom_orca.is_file()

    # 2. Plant weight clutter again & verify export_spools_to_bambu_studio_presets also sweeps it and counts removed_duplicates
    dup_json = bs_fil / "BambuSpool #5 Bambu Lab PLA Matte Ivory White [450g].json"
    dup_info = bs_fil / "BambuSpool #5 Bambu Lab PLA Matte Ivory White [450g].info"
    dup_json.write_text("{}", encoding="utf-8")
    dup_info.write_text("sync_info = create\n", encoding="utf-8")

    exp_res = bambu_studio.export_spools_to_bambu_studio_presets(
        [_spool(5, 410.0)],
        bambu_uid="987654",
        appdata_override=appdata / "BambuStudio",
    )
    assert exp_res["ok"] is True
    assert exp_res["removed_duplicates"] == 2
    assert not dup_json.exists() and not dup_info.exists()
    assert user_custom_bs.is_file()
    managed_jsons = [p for p in bs_fil.glob("BambuSpool #*.json")]
    assert len(managed_jsons) == 1
    assert "[410g]" not in managed_jsons[0].name


def test_db_migration_and_api_permanently_disable_weight_in_preset_name(tmp_path: Path, monkeypatch):
    """Upgrading from older DB with studio_weight_in_preset_name='true' resets it to 'false',
    PATCH /api/settings coerces it to 'false', and POST /api/studio/cleanup-duplicates works.
    """
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda: None)

    asyncio.run(db.init_db())
    db_file = db.get_db_path()
    # Simulate an older user DB that had studio_weight_in_preset_name = 'true'
    con = sqlite3.connect(str(db_file))
    con.execute("UPDATE settings SET value = 'true' WHERE key = 'studio_weight_in_preset_name'")
    con.commit()
    con.close()

    # Re-running init_db() migration must reset it to 'false'
    asyncio.run(db.init_db())
    con2 = sqlite3.connect(str(db_file))
    row = con2.execute("SELECT value FROM settings WHERE key = 'studio_weight_in_preset_name'").fetchone()
    con2.close()
    assert row is not None and row[0] == "false"

    with TestClient(main_mod.app) as client:
        # Attempt by legacy client to re-enable it via PATCH /api/settings -> coerced to False
        r_patch = client.patch("/api/settings", json={"studio_weight_in_preset_name": True})
        assert r_patch.status_code == 200
        assert client.get("/api/dashboard").json()["settings"]["studio_weight_in_preset_name"] is False
        assert client.get("/api/studio/sync-status").json()["studio_weight_in_preset_name"] is False
        assert client.get("/api/mobile/bundle").json()["settings"]["studio_weight_in_preset_name"] is False

        # Dedicated cleanup endpoint works
        monkeypatch.setattr(
            main_mod,
            "cleanup_duplicate_slicer_presets",
            lambda bambu_uid=None: {"ok": True, "removed_files": 4, "removed_by_slicer": {"bambu_studio": 4}},
        )
        r_clean = client.post("/api/studio/cleanup-duplicates")
        assert r_clean.status_code == 200
        assert r_clean.json()["ok"] is True
        assert r_clean.json()["removed_files"] == 4
