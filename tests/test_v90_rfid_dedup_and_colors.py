"""Regression tests for Bambu Lab RFID spool deduplication and accurate color naming."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.filament_catalog import resolve_bambu_rfid_color_name, resolve_bambu_rfid_line  # noqa: E402
from backend.printer_hub import PrinterHub, _guess_color_name  # noqa: E402


def test_bambu_rfid_color_names_respect_material_line_and_tray_info_idx():
    # Shared #FFFFFF must resolve per Bambu line — never blindly "Ivory White" for PLA Basic!
    assert resolve_bambu_rfid_color_name("FFFFFFFF", material="PLA", subtype="Basic", tray_info_idx="GFA00") == "Jade White"
    assert resolve_bambu_rfid_color_name("FFFFFFFF", material="PLA", subtype="Matte", tray_info_idx="GFA01") == "Ivory White"
    assert resolve_bambu_rfid_color_name("FFFFFFFF", material="PETG", subtype="HF", tray_info_idx="GFG02") == "White"

    # Shared #000000 must resolve Charcoal for PLA Matte vs Black for PLA Basic / PETG HF
    assert resolve_bambu_rfid_color_name("000000FF", material="PLA", subtype="Basic", tray_info_idx="GFA00") == "Black"
    assert resolve_bambu_rfid_color_name("000000FF", material="PLA", subtype="Matte", tray_info_idx="GFA01") == "Charcoal"
    assert resolve_bambu_rfid_color_name("000000FF", material="PETG", subtype="HF", tray_info_idx="GFG02") == "Black"

    # Full-catalog Bambu colors previously missing from 12-color dict
    assert _guess_color_name("C12E1FFF", material="PLA", subtype="Basic", tray_info_idx="GFA00") == "Red"
    assert _guess_color_name("68724DFF", material="PLA", subtype="Matte", tray_info_idx="GFA01") == "Dark Green"
    assert _guess_color_name("0078BFFF", material="PLA", subtype="Matte", tray_info_idx="GFA01") == "Marine Blue"
    assert _guess_color_name("BC0900FF", material="PETG", subtype="HF", tray_info_idx="GFG02") == "Red"
    assert _guess_color_name("1F79E5FF", material="PETG", subtype="HF", tray_info_idx="GFG02") == "Lake Blue"

    # Missing tray_sub_brands falls back cleanly to tray_info_idx
    mat, sub, line = resolve_bambu_rfid_line("PLA", "", "GFA01")
    assert (mat, sub, line) == ("PLA", "Matte", "PLA Matte")
    assert _guess_color_name("000000FF", material="PLA", subtype="", tray_info_idx="GFA01") == "Charcoal"

    # Custom DB catalog entry takes priority
    custom = [("Bambu Lab", "PLA Basic", "Special Mint", "#22CC99")]
    assert _guess_color_name("22CC99FF", material="PLA", subtype="Basic", catalog_rows=custom) == "Special Mint"

    # Unrelated unknown color returns #HEX instead of wrong color name
    assert _guess_color_name("01FE99FF", material="PLA", subtype="Basic") == "#01FE99"


def test_sync_rfid_slot_links_existing_manual_spools_without_duplicating(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    import backend.db as db_mod

    async def scenario():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            cur_p = await conn.execute(
                "INSERT INTO printers (name, model, ip_address, serial_number, access_code, is_active) "
                "VALUES ('A1 Mini', 'A1 Mini', '192.168.1.50', '0309CA0001', '12345678', 1)"
            )
            pid = cur_p.lastrowid

            # 1. Manual Bambu PLA Basic Jade White (with user weight & notes)
            c1 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, notes) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Jade White', 'FFFFFFFF', 1000.0, 123.5, 'Moja szpula')"
            )
            sp_jade = c1.lastrowid

            # 2. Manual Bambu PLA Matte Charcoal picked from UI catalog (#1E293B) and renamed to Polish!
            c2 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, notes) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Czarny mat', '1E293BFF', 1000.0, 50.0, 'Matowa')"
            )
            sp_charcoal = c2.lastrowid

            # 3. Manual Prusament PLA Red — must NEVER be merged with a Bambu RFID spool!
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Prusament', 'PLA', 'Basic', 'Red', 'C12E1FFF', 1000.0, 0.0)"
            )

            # 4. Two identical manual Bambu PLA Basic Black rolls (multi-roll safety!)
            c4a = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Black', '000000FF', 1000.0, 200.0)"
            )
            sp_blk1 = c4a.lastrowid
            c4b = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Black', '000000FF', 1000.0, 0.0)"
            )
            sp_blk2 = c4b.lastrowid
            await conn.commit()

            hub = PrinterHub()
            hub.state["printer_id"] = pid
            hub.state["ams"] = [{"id": 0, "trays": [{"slot_id": i, "present": True} for i in range(4)]}]

            # Load Jade White RFID into slot 0 -> must link sp_jade, NOT insert duplicate!
            await hub._sync_rfid_slot(0, 0, {
                "present": True, "is_rfid": True,
                "tray_uuid": "11112222333344445555666677778888",
                "tag_uid": "AA11BB22",
                "tray_type": "PLA", "tray_sub_brands": "PLA Basic", "tray_info_idx": "GFA00",
                "rgba": "FFFFFFFF", "tray_weight": 1000.0, "remain": 80,
            })
            # Load Matte Charcoal RFID (#000000FF) into slot 1 -> must link sp_charcoal (preserving Polish name!)
            await hub._sync_rfid_slot(0, 1, {
                "present": True, "is_rfid": True,
                "tray_uuid": "22223333444455556666777788889999",
                "tag_uid": "CC33DD44",
                "tray_type": "PLA", "tray_sub_brands": "PLA Matte", "tray_info_idx": "GFA01",
                "rgba": "000000FF", "tray_weight": 1000.0, "remain": 95,
            })
            # Load Bambu PLA Basic Red RFID -> must NOT hijack Prusament Red -> creates new spool with color_name="Red"
            await hub._sync_rfid_slot(0, 2, {
                "present": True, "is_rfid": True,
                "tray_uuid": "3333444455556666777788889999AAAA",
                "tag_uid": "EE55FF66",
                "tray_type": "PLA", "tray_sub_brands": "PLA Basic", "tray_info_idx": "GFA00",
                "rgba": "C12E1FFF", "tray_weight": 1000.0, "remain": 0,
            })
            # Load two distinct physical PLA Basic Black rolls -> links sp_blk1 then sp_blk2, 3rd creates new!
            await hub._sync_rfid_slot(0, 3, {
                "present": True, "is_rfid": True,
                "tray_uuid": "444455556666777788889999AAAABBBB",
                "tag_uid": "11AA22BB",
                "tray_type": "PLA", "tray_sub_brands": "PLA Basic", "tray_info_idx": "GFA00",
                "rgba": "000000FF", "tray_weight": 1000.0, "remain": 70,
            })
            await hub._sync_rfid_slot(1, 0, {
                "present": True, "is_rfid": True,
                "tray_uuid": "55556666777788889999AAAABBBBCCCC",
                "tag_uid": "33CC44DD",
                "tray_type": "PLA", "tray_sub_brands": "PLA Basic", "tray_info_idx": "GFA00",
                "rgba": "000000FF", "tray_weight": 1000.0, "remain": 100,
            })
            await hub._sync_rfid_slot(1, 1, {
                "present": True, "is_rfid": True,
                "tray_uuid": "6666777788889999AAAABBBBCCCCDDDD",
                "tag_uid": "55EE66FF",
                "tray_type": "PLA", "tray_sub_brands": "PLA Basic", "tray_info_idx": "GFA00",
                "rgba": "000000FF", "tray_weight": 1000.0, "remain": 100,
            })

            rows = await (await conn.execute("SELECT * FROM spools ORDER BY id ASC")).fetchall()
            # Started with 5 manual spools; only Bambu Red (not Prusament) + 3rd Black roll should be created -> 7 total!
            assert len(rows) == 7, f"Expected 7 spools (5 original + 2 new), got {len(rows)}"

            by_id = {int(r["id"]): dict(r) for r in rows}
            assert by_id[sp_jade]["is_rfid"] == 1
            assert by_id[sp_jade]["tray_uuid"] == "11112222333344445555666677778888"
            assert by_id[sp_jade]["weight_used"] == pytest.approx(123.5)
            assert by_id[sp_jade]["notes"] == "Moja szpula"

            assert by_id[sp_charcoal]["is_rfid"] == 1
            assert by_id[sp_charcoal]["tray_uuid"] == "22223333444455556666777788889999"
            assert by_id[sp_charcoal]["color_name"] == "Czarny mat"
            assert by_id[sp_charcoal]["weight_used"] == pytest.approx(50.0)

            assert by_id[sp_blk1]["tray_uuid"] == "444455556666777788889999AAAABBBB"
            assert by_id[sp_blk2]["tray_uuid"] == "55556666777788889999AAAABBBBCCCC"

            new_red = next(r for r in rows if r["tray_uuid"] == "3333444455556666777788889999AAAA")
            assert new_red["brand"] == "Bambu Lab"
            assert new_red["color_name"] == "Red"
            assert new_red["weight_used"] == pytest.approx(0.0)  # remain==0 must stay unknown (0 used), not empty!
        finally:
            await conn.close()

    asyncio.run(scenario())


def test_cloud_sync_pass6b_links_manual_bambu_spool_to_cloud_rfid_and_names_color(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    import backend.bambu_cloud as bc
    import backend.db as db_mod

    cloud_hits = [
        # Existing manual Matte Charcoal spool now seen with RFID in Bambu Cloud
        {
            "id": 901,
            "RFID": "ABCDEF1234567890",
            "filamentVendor": "Bambu Lab",
            "filamentType": "PLA",
            "filamentName": "PLA Matte",
            "color": "#000000",
            "colorName": "",
            "netWeight": 850,
            "totalNetWeight": 1000,
            "note": "",
        },
        # Brand-new Bambu PLA Basic White RFID spool with empty colorName -> must resolve to "Jade White"
        {
            "id": 902,
            "RFID": "FEDCBA0987654321",
            "filamentVendor": "Bambu Lab",
            "filamentType": "PLA",
            "filamentName": "PLA Basic",
            "color": "#FFFFFF",
            "colorName": "",
            "netWeight": 1000,
            "totalNetWeight": 1000,
            "note": "",
        },
    ]

    async def fake_fetch_v2(token, region="global", client=None):
        return list(cloud_hits)

    class DummyResp:
        status_code = 200
        content = b'{"ok":true}'
        text = '{"ok":true}'
        def json(self):
            return {"ok": True}

    monkeypatch.setattr(bc, "fetch_cloud_filament_v2", fake_fetch_v2)
    monkeypatch.setattr(httpx.AsyncClient, "put", AsyncMock(return_value=DummyResp()))
    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(return_value=DummyResp()))

    async def scenario():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_rfid_test")
            cur = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Charcoal', '1E293BFF', 1000.0, 150.0)"
            )
            manual_id = cur.lastrowid
            await conn.commit()

            res = await bc.sync_cloud_filament_manager(conn=conn)
            assert res["ok"] is True
            assert res["imported"] == 1  # ONLY 902 imported; 901 linked to manual_id!

            rows = await (await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")).fetchall()
            assert len(rows) == 2
            linked = next(r for r in rows if int(r["id"]) == manual_id)
            assert linked["is_rfid"] == 1
            assert linked["tray_uuid"] == "ABCDEF1234567890"
            assert linked["cloud_spool_id"] == 901

            imported = next(r for r in rows if int(r["id"]) != manual_id)
            assert imported["color_name"] == "Jade White"
            assert imported["tray_uuid"] == "FEDCBA0987654321"
        finally:
            await conn.close()

    asyncio.run(scenario())
