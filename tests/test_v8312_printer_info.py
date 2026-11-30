"""v8.3.12: extra printer report fields and live slicer settings."""

from __future__ import annotations

import asyncio

from backend import printer_hub as ph
from backend.printer_hub import PrinterHub


def _hub(monkeypatch) -> tuple[PrinterHub, list[dict]]:
    sent: list[dict] = []

    async def fake_emit(**kw):  # noqa: ANN003, ANN202
        sent.append(kw)
        return {}

    monkeypatch.setattr(ph, "emit_notification", fake_emit)
    hub = PrinterHub()
    hub._notif_prefs = {"language": "pl", "firmware_notified": ""}
    hub._prefs_loaded_mono = 1e18  # never reload from the DB in this test
    return hub, sent


def test_printer_info_fields_and_partial_updates(monkeypatch) -> None:
    hub, _ = _hub(monkeypatch)
    pr = {
        "nozzle_diameter": "0.4",
        "nozzle_type": "stainless_steel",
        "sdcard": True,
        "spd_mag": 124,
        "gcode_file_prepare_percent": "45",
        "print_error": 0x0300_4001,
        "ipcam": {"timelapse": "enable", "ipcam_record": "enable"},
        "xcam": {"first_layer_inspector": True, "spaghetti_detector": False},
        "design_id": "123456",
        "profile_id": "789",
    }
    asyncio.run(hub._parse_printer_info(pr))
    info = hub.state["printer_info"]
    assert info["nozzle_diameter"] == "0.4" and info["sdcard"] is True and info["speed_pct"] == 124
    assert info["download_pct"] == 45 and info["print_error"] == "0300_4001" and info["timelapse"] is True
    assert info["first_layer_inspector"] is True and info["spaghetti_detector"] is False
    assert info["makerworld_url"] == "https://makerworld.com/models/123456#profileId-789"
    asyncio.run(hub._parse_printer_info({"spd_mag": 100}))  # partial report keeps the rest
    assert hub.state["printer_info"]["nozzle_diameter"] == "0.4" and hub.state["printer_info"]["speed_pct"] == 100
    asyncio.run(hub._parse_printer_info({"print_error": 0, "design_id": "0"}))
    assert hub.state["printer_info"]["print_error"] == "" and hub.state["printer_info"]["makerworld_url"] == ""


def test_firmware_update_detected_once(monkeypatch) -> None:
    hub, sent = _hub(monkeypatch)
    hub.state["firmware_version"] = "01.04.00.00"

    async def fake_db():  # noqa: ANN202
        class _C:
            async def execute(self, *a, **k):  # noqa: ANN002, ANN003, ANN202
                return None

            async def commit(self):  # noqa: ANN202
                return None

            async def close(self):  # noqa: ANN202
                return None

        return _C()

    async def fake_set(conn, key, val):  # noqa: ANN001, ANN202
        return None

    monkeypatch.setattr(ph, "get_db", fake_db)
    monkeypatch.setattr(ph, "set_setting", fake_set)
    upg = {"upgrade_state": {"new_ver_list": [{"name": "ota", "cur_ver": "01.04.00.00", "new_ver": "01.05.00.00"}]}}
    asyncio.run(hub._parse_printer_info(upg))
    assert hub.state["printer_info"]["firmware_new"] == "01.05.00.00"
    assert len([s for s in sent if s["category"] == "firmware"]) == 1
    # app restart: same version already announced -> no second notification
    hub.state["printer_info"] = {}
    asyncio.run(hub._parse_printer_info(upg))
    assert len([s for s in sent if s["category"] == "firmware"]) == 1
    # same version as installed -> nothing new
    asyncio.run(hub._parse_printer_info({"upgrade_state": {"new_ver_list": [{"name": "ota", "cur_ver": "01.05.00.00", "new_ver": "01.05.00.00"}]}}))
    assert hub.state["printer_info"]["firmware_new"] == ""


def test_nozzle_mismatch_warning(monkeypatch) -> None:
    hub, sent = _hub(monkeypatch)
    hub.state["printer_info"] = {"nozzle_diameter": "0.4"}
    asyncio.run(hub._check_nozzle_mismatch({"nozzle": "0.4"}))
    assert not sent
    asyncio.run(hub._check_nozzle_mismatch({"nozzle": "0.2"}))
    assert sent and "0.2" in sent[0]["body"] and "0.4" in sent[0]["body"]


def test_tray_carries_pressure_advance() -> None:
    hub = PrinterHub()
    full = {"ams": {"ams": [{"id": "0", "tray": [{"id": "0", "tray_type": "PLA", "tray_color": "000000FF", "k": 0.02, "cali_idx": 3}]}]}}
    asyncio.run(hub._update_ams_and_trays(full))
    t = hub.state["ams_trays"]["0:0"]
    assert t["k"] == 0.02 and t["cali_idx"] == 3


def test_hms_wiki_section_follows_printer_model() -> None:
    from backend.printer_hub import _hms_wiki_series

    assert _hms_wiki_series("A1 Mini") == "a1-mini" and _hms_wiki_series("A1") == "a1"
    assert _hms_wiki_series("P1S") == "p1" and _hms_wiki_series("H2D") == "h2" and _hms_wiki_series("X1C") == "x1"
