"""Complete Bambu Lab Hardware Catalog, Multi-AMS Slot Topology & Model Detection for BambuSpool v6.0.0.

Covers all Bambu Lab 3D printers:
- A1 Mini, A1 (Bedslinger series, Port 6000 TLS camera)
- P1P, P1S (CoreXY series, Port 6000 TLS camera)
- X1, X1C, X1E (CoreXY flagship/enterprise series, LiDAR, chamber sensor/heater, Port 322 RTSPS camera)
- H2D, H2D Laser (Dual-Nozzle 350×320×325 mm manufacturing hub, 65°C active chamber, AMS 2 Pro & AMS HT)

Covers all Bambu Lab Filament Systems:
- AMS Lite (4 open slots, RFID)
- AMS Standard (1–4 cascaded units = up to 16 enclosed slots A1–D4, RH/temp sensors)
- AMS 2 Pro (1–4 cascaded units = up to 16 enclosed slots A1–D4, active 65°C dryer, vent valve, ceramic inlets)
- AMS HT (1–8 cascaded high-temperature single-spool units, active 85°C dryer, TPU bypass)
- External Spool Holder (1 or 2 spools for Dual-Nozzle H2D)
"""

from __future__ import annotations

from typing import Any

EXTERNAL_AMS_ID = 255
EXTERNAL_AMS_ID_2 = 254
AMS_HT_BASE_ID = 128


def _make_printer_spec(
    *,
    model: str,
    full_name: str,
    series: str,
    kinematics: str,
    bed_x: int,
    bed_y: int,
    bed_z: int,
    max_nozzle_c: int,
    max_bed_c: int,
    enclosed: bool,
    camera_protocol: str,
    default_ams_type: str,
    supported_ams: list[str],
    max_ams_units: int,
    max_ht_units: int,
    avg_watts: int,
    default_price_pln: int,
    serial_prefixes: list[str],
    studio_machine: str,
    studio_preset: str,
    slicer_suffix: str,
    chamber_sensor: bool = False,
    chamber_heater: bool = False,
    max_chamber_c: int = 0,
    lidar: bool = False,
    dual_nozzle: bool = False,
    laser_module: bool = False,
    aux_fan: bool = False,
    chamber_fan: bool = False,
) -> dict[str, Any]:
    vol_label = f"{bed_x}³ mm" if (bed_x == bed_y == bed_z) else f"{bed_x}×{bed_y}×{bed_z} mm"
    return {
        "model": model,
        "full_name": full_name,
        "series": series,
        "kinematics": kinematics,
        "bed_x": bed_x,
        "bed_y": bed_y,
        "bed_z": bed_z,
        "bed_dims_mm": [bed_x, bed_y, bed_z],
        "build_volume_label": vol_label,
        "max_nozzle_c": max_nozzle_c,
        "nozzle_max_c": max_nozzle_c,
        "max_bed_c": max_bed_c,
        "bed_max_c": max_bed_c,
        "enclosed": enclosed,
        "chamber_sensor": chamber_sensor,
        "chamber_heater": chamber_heater,
        "max_chamber_c": max_chamber_c,
        "lidar": lidar,
        "dual_nozzle": dual_nozzle,
        "laser_module": laser_module,
        "aux_fan": aux_fan,
        "chamber_fan": chamber_fan,
        "camera_protocol": camera_protocol,
        "default_ams_type": default_ams_type,
        "supported_ams": supported_ams,
        "max_ams_units": max_ams_units,
        "max_ht_units": max_ht_units,
        "avg_watts": avg_watts,
        "default_price_pln": default_price_pln,
        "serial_prefixes": serial_prefixes,
        "studio_machine": studio_machine,
        "studio_preset": studio_preset,
        "slicer_suffix": slicer_suffix,
    }


PRINTER_MODELS: dict[str, dict[str, Any]] = {
    "A1 Mini": _make_printer_spec(
        model="A1 Mini",
        full_name="Bambu Lab A1 Mini",
        series="A1",
        kinematics="bedslinger",
        bed_x=180,
        bed_y=180,
        bed_z=180,
        max_nozzle_c=300,
        max_bed_c=80,
        enclosed=False,
        camera_protocol="tls_6000",
        default_ams_type="ams_lite",
        supported_ams=["ams_lite", "ams_2_pro", "ams_ht", "none"],
        max_ams_units=1,
        max_ht_units=2,
        avg_watts=85,
        default_price_pln=899,
        serial_prefixes=["030"],
        studio_machine="Bambu Lab A1 mini",
        studio_preset="Bambu Lab A1 mini 0.4 nozzle",
        slicer_suffix="@BBL A1M",
    ),
    "A1": _make_printer_spec(
        model="A1",
        full_name="Bambu Lab A1",
        series="A1",
        kinematics="bedslinger",
        bed_x=256,
        bed_y=256,
        bed_z=256,
        max_nozzle_c=300,
        max_bed_c=100,
        enclosed=False,
        camera_protocol="tls_6000",
        default_ams_type="ams_lite",
        supported_ams=["ams_lite", "ams_2_pro", "ams_ht", "none"],
        max_ams_units=1,
        max_ht_units=2,
        avg_watts=115,
        default_price_pln=1499,
        serial_prefixes=["039"],
        studio_machine="Bambu Lab A1",
        studio_preset="Bambu Lab A1 0.4 nozzle",
        slicer_suffix="@BBL A1",
    ),
    "P1P": _make_printer_spec(
        model="P1P",
        full_name="Bambu Lab P1P",
        series="P1",
        kinematics="corexy",
        bed_x=256,
        bed_y=256,
        bed_z=256,
        max_nozzle_c=300,
        max_bed_c=100,
        enclosed=False,
        camera_protocol="tls_6000",
        default_ams_type="ams_std",
        supported_ams=["ams_std", "ams_2_pro", "ams_ht", "none"],
        max_ams_units=4,
        max_ht_units=4,
        avg_watts=110,
        default_price_pln=2299,
        serial_prefixes=["01S"],
        studio_machine="Bambu Lab P1P",
        studio_preset="Bambu Lab P1P 0.4 nozzle",
        slicer_suffix="@BBL P1P",
    ),
    "P1S": _make_printer_spec(
        model="P1S",
        full_name="Bambu Lab P1S",
        series="P1",
        kinematics="corexy",
        bed_x=256,
        bed_y=256,
        bed_z=256,
        max_nozzle_c=300,
        max_bed_c=100,
        enclosed=True,
        aux_fan=True,
        chamber_fan=True,
        camera_protocol="tls_6000",
        default_ams_type="ams_std",
        supported_ams=["ams_std", "ams_2_pro", "ams_ht", "none"],
        max_ams_units=4,
        max_ht_units=4,
        avg_watts=120,
        default_price_pln=2699,
        serial_prefixes=["01P"],
        studio_machine="Bambu Lab P1S",
        studio_preset="Bambu Lab P1S 0.4 nozzle",
        slicer_suffix="@BBL X1C",
    ),
    "X1": _make_printer_spec(
        model="X1",
        full_name="Bambu Lab X1",
        series="X1",
        kinematics="corexy",
        bed_x=256,
        bed_y=256,
        bed_z=256,
        max_nozzle_c=300,
        max_bed_c=110,
        enclosed=True,
        chamber_sensor=True,
        lidar=True,
        aux_fan=True,
        chamber_fan=True,
        camera_protocol="rtsps_322",
        default_ams_type="ams_std",
        supported_ams=["ams_std", "ams_2_pro", "ams_ht", "none"],
        max_ams_units=4,
        max_ht_units=4,
        avg_watts=135,
        default_price_pln=4199,
        serial_prefixes=["00W"],
        studio_machine="Bambu Lab X1",
        studio_preset="Bambu Lab X1 0.4 nozzle",
        slicer_suffix="@BBL X1",
    ),
    "X1C": _make_printer_spec(
        model="X1C",
        full_name="Bambu Lab X1 Carbon",
        series="X1",
        kinematics="corexy",
        bed_x=256,
        bed_y=256,
        bed_z=256,
        max_nozzle_c=300,
        max_bed_c=110,
        enclosed=True,
        chamber_sensor=True,
        lidar=True,
        aux_fan=True,
        chamber_fan=True,
        camera_protocol="rtsps_322",
        default_ams_type="ams_std",
        supported_ams=["ams_std", "ams_2_pro", "ams_ht", "none"],
        max_ams_units=4,
        max_ht_units=4,
        avg_watts=140,
        default_price_pln=5199,
        serial_prefixes=["00M"],
        studio_machine="Bambu Lab X1 Carbon",
        studio_preset="Bambu Lab X1 Carbon 0.4 nozzle",
        slicer_suffix="@BBL X1C",
    ),
    "X1E": _make_printer_spec(
        model="X1E",
        full_name="Bambu Lab X1E",
        series="X1",
        kinematics="corexy",
        bed_x=256,
        bed_y=256,
        bed_z=256,
        max_nozzle_c=320,
        max_bed_c=120,
        enclosed=True,
        chamber_sensor=True,
        chamber_heater=True,
        max_chamber_c=60,
        lidar=True,
        aux_fan=True,
        chamber_fan=True,
        camera_protocol="rtsps_322",
        default_ams_type="ams_std",
        supported_ams=["ams_std", "ams_2_pro", "ams_ht", "none"],
        max_ams_units=4,
        max_ht_units=4,
        avg_watts=220,
        default_price_pln=10999,
        serial_prefixes=["03W"],
        studio_machine="Bambu Lab X1E",
        studio_preset="Bambu Lab X1E 0.4 nozzle",
        slicer_suffix="@BBL X1E",
    ),
    "H2D": _make_printer_spec(
        model="H2D",
        full_name="Bambu Lab H2D",
        series="H2D",
        kinematics="corexy",
        bed_x=350,
        bed_y=320,
        bed_z=325,
        max_nozzle_c=350,
        max_bed_c=120,
        enclosed=True,
        chamber_sensor=True,
        chamber_heater=True,
        max_chamber_c=65,
        dual_nozzle=True,
        aux_fan=True,
        chamber_fan=True,
        camera_protocol="rtsps_322",
        default_ams_type="ams_2_pro",
        supported_ams=["ams_2_pro", "ams_std", "ams_ht", "none"],
        max_ams_units=4,
        max_ht_units=8,
        avg_watts=280,
        default_price_pln=8499,
        serial_prefixes=["094"],
        studio_machine="Bambu Lab H2D",
        studio_preset="Bambu Lab H2D 0.4 nozzle",
        slicer_suffix="@BBL H2D",
    ),
    "H2D Laser": _make_printer_spec(
        model="H2D Laser",
        full_name="Bambu Lab H2D Laser Edition",
        series="H2D",
        kinematics="corexy",
        bed_x=350,
        bed_y=320,
        bed_z=325,
        max_nozzle_c=350,
        max_bed_c=120,
        enclosed=True,
        chamber_sensor=True,
        chamber_heater=True,
        max_chamber_c=65,
        dual_nozzle=True,
        laser_module=True,
        aux_fan=True,
        chamber_fan=True,
        camera_protocol="rtsps_322",
        default_ams_type="ams_2_pro",
        supported_ams=["ams_2_pro", "ams_std", "ams_ht", "none"],
        max_ams_units=4,
        max_ht_units=8,
        avg_watts=310,
        default_price_pln=11999,
        serial_prefixes=["095"],
        studio_machine="Bambu Lab H2D",
        studio_preset="Bambu Lab H2D 0.4 nozzle",
        slicer_suffix="@BBL H2D",
    ),
}


AMS_TYPES: dict[str, dict[str, Any]] = {
    "ams_lite": {
        "id": "ams_lite",
        "name": "AMS Lite",
        "short_name": "AMS Lite",
        "slots_per_unit": 4,
        "max_units": 1,
        "max_total_slots": 4,
        "enclosed": False,
        "rfid": True,
        "humidity_sensor": False,
        "temp_sensor": False,
        "active_dryer": False,
        "max_dry_temp_c": 0,
        "vent_valve": False,
        "ceramic_inlets": False,
        "tpu_bypass": False,
        "description_pl": "4 sloty otwarte z czytnikiem RFID (seria A1 / A1 Mini)",
        "description_en": "4 open spool slots with RFID reader (A1 / A1 Mini series)",
    },
    "ams_std": {
        "id": "ams_std",
        "name": "AMS (Standard)",
        "short_name": "AMS",
        "slots_per_unit": 4,
        "max_units": 4,
        "max_total_slots": 16,
        "enclosed": True,
        "rfid": True,
        "humidity_sensor": True,
        "temp_sensor": True,
        "active_dryer": False,
        "max_dry_temp_c": 0,
        "vent_valve": False,
        "ceramic_inlets": False,
        "tpu_bypass": False,
        "description_pl": "4 sloty zamknięte na moduł, kaskadowanie 1–4 modułów (do 16 slotów A1–D4), czujnik wilgotności RH i temperatury",
        "description_en": "4 enclosed slots per unit, cascade 1–4 units (up to 16 slots A1–D4), RH & temperature sensors",
    },
    "ams_2_pro": {
        "id": "ams_2_pro",
        "name": "AMS 2 Pro (65°C)",
        "short_name": "AMS 2 Pro",
        "slots_per_unit": 4,
        "max_units": 4,
        "max_total_slots": 16,
        "enclosed": True,
        "rfid": True,
        "humidity_sensor": True,
        "temp_sensor": True,
        "active_dryer": True,
        "max_dry_temp_c": 65,
        "vent_valve": True,
        "ceramic_inlets": True,
        "tpu_bypass": False,
        "description_pl": "4 sloty zamknięte na moduł, kaskadowanie 1–4 modułów (do 16 slotów A1–D4), aktywna suszarka do 65°C, elektrozawór wentylacji, wloty ceramiczne, czujnik RH% i °C",
        "description_en": "4 enclosed slots per unit, cascade 1–4 units (A1–D4), active 65°C filament dryer, electromagnetic vent valve, ceramic inlets, RH% & °C sensors",
    },
    "ams_ht": {
        "id": "ams_ht",
        "name": "AMS HT (85°C)",
        "short_name": "AMS HT",
        "slots_per_unit": 1,
        "max_units": 8,
        "max_total_slots": 8,
        "enclosed": True,
        "rfid": True,
        "humidity_sensor": True,
        "temp_sensor": True,
        "active_dryer": True,
        "max_dry_temp_c": 85,
        "vent_valve": True,
        "ceramic_inlets": True,
        "tpu_bypass": True,
        "description_pl": "1-szpulowy moduł wysokotemperaturowy, aktywne suszenie do 85°C pod PAHT-CF/PPA-CF/PC/ASA + bypass TPU, czujnik RH% i °C, kaskadowanie do 8 szt.",
        "description_en": "1-spool high-temp unit, active drying up to 85°C for PAHT-CF/PPA-CF/PC/ASA + TPU bypass, RH% & °C sensors, cascade up to 8 units",
    },
    "none": {
        "id": "none",
        "name": "Single / External Spool (No AMS)",
        "short_name": "External",
        "slots_per_unit": 0,
        "max_units": 0,
        "max_total_slots": 0,
        "enclosed": False,
        "rfid": False,
        "humidity_sensor": False,
        "temp_sensor": False,
        "active_dryer": False,
        "max_dry_temp_c": 0,
        "vent_valve": False,
        "ceramic_inlets": False,
        "tpu_bypass": True,
        "description_pl": "Tylko uchwyt szpuli zewnętrznej",
        "description_en": "External / single spool holder",
    },
}


SUPPORTED_LANGUAGES: list[dict[str, str]] = [
    {"code": "en", "id": "en", "name": "English", "label": "🇬🇧 English", "flag": "🇬🇧"},
    {"code": "pl", "id": "pl", "name": "Polski", "label": "🇵🇱 Polski", "flag": "🇵🇱"},
    {"code": "de", "id": "de", "name": "Deutsch", "label": "🇩🇪 Deutsch", "flag": "🇩🇪"},
    {"code": "es", "id": "es", "name": "Español", "label": "🇪🇸 Español", "flag": "🇪🇸"},
    {"code": "fr", "id": "fr", "name": "Français", "label": "🇫🇷 Français", "flag": "🇫🇷"},
    {"code": "cs", "id": "cs", "name": "Čeština", "label": "🇨🇿 Čeština", "flag": "🇨🇿"},
]

_CLOUD_MODEL_CODE_MAP: dict[str, str] = {
    "N1": "A1 Mini",
    "N2S": "A1",
    "C11": "P1P",
    "C12": "P1S",
    "C13": "X1E",
    "BL-P001": "X1C",
    "BL-P002": "X1",
    "O1D": "H2D",
    "O1E": "H2D Laser",
    "O1L": "H2D Laser",
}

_SERIAL_PREFIX_MAP: dict[str, str] = {
    prefix.upper(): model_name
    for model_name, spec in PRINTER_MODELS.items()
    for prefix in spec["serial_prefixes"]
}


def get_printer_spec(model_str: str | None) -> dict[str, Any]:
    """Resolve any printer model name/code/alias to its canonical specification dict (fallback: 'A1 Mini')."""
    if not model_str:
        return dict(PRINTER_MODELS["A1 Mini"])

    s = model_str.strip()
    if s in PRINTER_MODELS:
        return dict(PRINTER_MODELS[s])

    up = s.upper()
    if up in _CLOUD_MODEL_CODE_MAP:
        return dict(PRINTER_MODELS[_CLOUD_MODEL_CODE_MAP[up]])

    low = s.lower().replace("bambu lab", "").replace("-", " ").replace("_", " ").strip()
    alias_map = {
        "a1 mini": "A1 Mini",
        "a1mini": "A1 Mini",
        "a1m": "A1 Mini",
        "a1": "A1",
        "p1p": "P1P",
        "p1s": "P1S",
        "x1": "X1",
        "x1c": "X1C",
        "x1 carbon": "X1C",
        "x1carbon": "X1C",
        "x1e": "X1E",
        "h2d laser": "H2D Laser",
        "h2d laser edition": "H2D Laser",
        "h2d": "H2D",
    }
    if low in alias_map:
        return dict(PRINTER_MODELS[alias_map[low]])

    # Substring fallback ordered from most specific to shortest
    for needle, target in (
        ("h2d laser", "H2D Laser"),
        ("h2d", "H2D"),
        ("a1 mini", "A1 Mini"),
        ("a1mini", "A1 Mini"),
        ("a1m", "A1 Mini"),
        ("x1e", "X1E"),
        ("x1c", "X1C"),
        ("x1 carbon", "X1C"),
        ("p1s", "P1S"),
        ("p1p", "P1P"),
        ("x1", "X1"),
        ("a1", "A1"),
    ):
        if needle in low:
            return dict(PRINTER_MODELS[target])

    return dict(PRINTER_MODELS["A1 Mini"])


def detect_model_from_cloud_device(dev: dict[str, Any]) -> str:
    """Detect canonical Bambu Lab printer model from Cloud bind device object (model code, product name & 3-char SN prefix)."""
    if not isinstance(dev, dict):
        return "A1 Mini"

    serial = str(dev.get("dev_id") or dev.get("serial_number") or "").strip().upper()
    model_code = str(dev.get("dev_model_name") or "").strip().upper()
    prod_name = str(dev.get("dev_product_name") or "").strip()
    dev_name = str(dev.get("name") or "").strip()
    combined_low = f"{model_code} {prod_name} {dev_name}".lower()

    # Check H2D Laser explicitly via serial prefix 095 or product name containing "laser"
    if len(serial) >= 3 and serial[:3] == "095":
        return "H2D Laser"
    if "h2d" in combined_low and "laser" in combined_low:
        return "H2D Laser"
    if model_code == "O1D" and "laser" in combined_low:
        return "H2D Laser"

    # 1. Exact Bambu Cloud internal model code (N1, N2S, C11, C12, C13, BL-P001, BL-P002, O1D)
    if model_code in _CLOUD_MODEL_CODE_MAP:
        return _CLOUD_MODEL_CODE_MAP[model_code]

    prod_up = prod_name.upper()
    if prod_up in _CLOUD_MODEL_CODE_MAP:
        return _CLOUD_MODEL_CODE_MAP[prod_up]

    # 2. 3-character Bambu Lab serial number prefix (030, 039, 01S, 01P, 00W, 00M, 03W, 094, 095)
    if len(serial) >= 3 and serial[:3] in _SERIAL_PREFIX_MAP:
        return _SERIAL_PREFIX_MAP[serial[:3]]

    # 3. Human-readable product / device name
    for candidate in (prod_name, model_code, dev_name):
        if candidate:
            spec = get_printer_spec(candidate)
            if spec["model"] != "A1 Mini" or any(k in candidate.lower() for k in ("mini", "n1", "030")):
                return spec["model"]

    return "A1 Mini"


def format_slot_label(ams_id: int, slot_id: int, ams_type: str = "ams_lite", lang: str = "en") -> str:
    """Format human-readable slot label for single/multi AMS, AMS HT, and External spools."""
    is_pl = str(lang or "en").strip().lower() == "pl"
    if ams_id == EXTERNAL_AMS_ID:
        return "Zewnętrzna" if is_pl else "External"
    if ams_id == EXTERNAL_AMS_ID_2:
        return "Zewnętrzna #2" if is_pl else "External #2"
    if AMS_HT_BASE_ID <= ams_id < EXTERNAL_AMS_ID_2:
        return f"AMS HT #{ams_id - 127}"
    if 0 <= ams_id <= 3:
        return f"AMS {'ABCD'[ams_id]}{slot_id + 1}"
    if 4 <= ams_id < AMS_HT_BASE_ID:
        letter = chr(ord("A") + (ams_id % 26))
        return f"AMS {letter}{slot_id + 1}"
    return f"Slot {ams_id}:{slot_id + 1}"


def _extract_live_unit_bounds(live_ams_trays: dict[Any, Any] | None) -> tuple[int, int]:
    """Inspect live MQTT tray keys ('0:0', '1:2', '128:0', ...) to detect extra connected AMS / AMS HT units."""
    if not live_ams_trays:
        return 0, 0
    max_std_units = 0
    max_ht_units = 0
    for raw_key in live_ams_trays.keys():
        ams_id: int | None = None
        if isinstance(raw_key, tuple) and len(raw_key) >= 1:
            try:
                ams_id = int(raw_key[0])
            except (ValueError, TypeError):
                ams_id = None
        elif isinstance(raw_key, str) and ":" in raw_key:
            try:
                ams_id = int(raw_key.split(":", 1)[0])
            except (ValueError, TypeError):
                ams_id = None
        if ams_id is None:
            continue
        if 0 <= ams_id < 4:
            max_std_units = max(max_std_units, ams_id + 1)
        elif AMS_HT_BASE_ID <= ams_id < AMS_HT_BASE_ID + 8:
            max_ht_units = max(max_ht_units, (ams_id - AMS_HT_BASE_ID) + 1)
    return max_std_units, max_ht_units


def build_slot_definitions(
    model: str,
    ams_type: str,
    ams_count: int,
    ht_count: int,
    live_ams_trays: dict[Any, Any] | None = None,
    lang: str = "en",
) -> list[dict[str, Any]]:
    """Generate the complete list of slot definitions for a given Bambu Lab printer & AMS topology."""
    spec = get_printer_spec(model)
    norm_ams_type = (ams_type or spec.get("default_ams_type") or "ams_lite").strip().lower()
    if norm_ams_type == "ams":
        norm_ams_type = "ams_std"
    if norm_ams_type not in AMS_TYPES:
        norm_ams_type = spec.get("default_ams_type") or "ams_lite"

    live_std_units, live_ht_units = _extract_live_unit_bounds(live_ams_trays)
    slots: list[dict[str, Any]] = []

    def _append_4slot_units(unit_count: int, unit_ams_type: str) -> None:
        for u in range(max(0, min(4, unit_count))):
            letter = "ABCD"[u]
            if unit_ams_type == "ams_lite" and unit_count == 1:
                unit_group = "AMS Lite"
            else:
                unit_group = f"AMS {letter}"

            for s in range(4):
                if unit_ams_type == "ams_lite":
                    subtitle = f"AMS Lite #{s + 1}" if unit_count == 1 else f"AMS Lite {letter} #{s + 1}"
                elif unit_ams_type == "ams_2_pro":
                    subtitle = f"AMS 2 Pro ({letter}{s + 1}) • 65°C"
                else:
                    subtitle = f"AMS {letter} • Slot #{s + 1}"

                slots.append(
                    {
                        "ams_id": u,
                        "slot_id": s,
                        "unit_group": unit_group,
                        "title": f"Slot {letter}{s + 1}",
                        "subtitle": subtitle,
                        "ams_type": unit_ams_type,
                        "is_external": False,
                    }
                )

    def _append_ht_units(count_ht: int) -> None:
        for i in range(max(0, min(8, count_ht))):
            slots.append(
                {
                    "ams_id": AMS_HT_BASE_ID + i,
                    "slot_id": 0,
                    "unit_group": f"AMS HT #{i + 1}",
                    "title": f"HT #{i + 1}",
                    "subtitle": "AMS HT 85°C",
                    "ams_type": "ams_ht",
                    "is_external": False,
                }
            )

    if norm_ams_type == "none":
        if live_std_units > 0:
            fallback_std_type = spec["default_ams_type"] if spec["default_ams_type"] != "none" else "ams_std"
            _append_4slot_units(live_std_units, fallback_std_type)
        eff_ht = max(int(ht_count or 0), live_ht_units)
        if eff_ht > 0:
            _append_ht_units(eff_ht)
    elif norm_ams_type == "ams_ht":
        if live_std_units > 0:
            fallback_std_type = spec["default_ams_type"] if spec["default_ams_type"] not in ("none", "ams_ht") else "ams_2_pro"
            _append_4slot_units(live_std_units, fallback_std_type)
        eff_ht = max(1, min(8, int(ht_count or ams_count or 1)), live_ht_units)
        _append_ht_units(eff_ht)
    else:
        eff_std = max(1, min(4, int(ams_count or 1)), live_std_units)
        _append_4slot_units(eff_std, norm_ams_type)
        eff_ht = max(int(ht_count or 0), live_ht_units)
        if eff_ht > 0:
            _append_ht_units(eff_ht)

    is_dual = bool(spec.get("dual_nozzle"))
    is_pl = str(lang or "en").strip().lower() == "pl"
    slots.append(
        {
            "ams_id": EXTERNAL_AMS_ID,
            "slot_id": 0,
            "unit_group": "External",
            "title": "Zewnętrzna" if is_pl else "External",
            "subtitle": (
                ("Uchwyt prawy (Dysza R)" if is_dual else "Uchwyt boczny")
                if is_pl
                else ("Right Holder (Nozzle R)" if is_dual else "Mounted / Side Holder")
            ),
            "ams_type": "external",
            "is_external": True,
        }
    )
    if is_dual:
        slots.append(
            {
                "ams_id": EXTERNAL_AMS_ID_2,
                "slot_id": 0,
                "unit_group": "External",
                "title": "Zewnętrzna L" if is_pl else "External L",
                "subtitle": "Uchwyt lewy (Dysza L)" if is_pl else "Left Holder (Nozzle L)",
                "ams_type": "external",
                "is_external": True,
            }
        )

    return slots


def get_default_maintenance_items(model: str, lang: str = "en") -> list[tuple[str, str, float, str]]:
    """Return model-tailored maintenance schedule tuples: (name, description, interval_hours, icon)."""
    is_pl = str(lang or "en").strip().lower() == "pl"
    spec = get_printer_spec(model)
    series = spec["series"]

    if not is_pl:
        if series in ("P1", "X1"):
            en_items: list[tuple[str, str, float, str]] = [
                (
                    "Wash PEI Build Plate",
                    "Wash the PEI plate with warm water and dish soap to remove oils and restore first-layer adhesion.",
                    40.0,
                    "🧼",
                ),
                (
                    "Clean X-Axis Carbon Rods (IPA)",
                    "Wipe carbon rods with a lint-free cloth and isopropyl alcohol (never apply grease to carbon rods!).",
                    100.0,
                    "✨",
                ),
                (
                    "Lubricate Z-Axis Lead Screws",
                    "Wipe old grease from the Z lead screws and apply a thin coat of PTFE/lithium grease.",
                    150.0,
                    "💧",
                ),
                (
                    "Inspect Nozzle, Extruder & Filament Cutter",
                    "Clean nozzle tip and silicone sock, inspect extruder gears and filament cutter blade.",
                    200.0,
                    "🔥",
                ),
            ]
            if spec.get("enclosed"):
                en_items.append(
                    (
                        "Replace Activated Carbon Chamber Filter",
                        "Replace the chamber carbon filter (especially when printing ABS/ASA/PC/PA).",
                        300.0,
                        "🌬️",
                    )
                )
            return en_items

        if series == "H2D":
            en_items = [
                (
                    "Wash PEI Build Plate",
                    "Wash the PEI plate with warm soapy water for reliable first-layer adhesion.",
                    40.0,
                    "🧼",
                ),
                (
                    "Lubricate Linear Rails & Z Lead Screws",
                    "Clean and lubricate linear motion rails and Z lead screws.",
                    120.0,
                    "💧",
                ),
                (
                    "Inspect Dual-Nozzle Toolhead & Cutters",
                    "Clean both L/R nozzles, silicone socks, and verify nozzle switching mechanism.",
                    150.0,
                    "🔥",
                ),
                (
                    "Check CoreXY Belts, Pulleys & Chamber Filter",
                    "Verify CoreXY belt tension, idler pulleys, and 65°C chamber filter state.",
                    250.0,
                    "📏",
                ),
            ]
            if spec.get("laser_module"):
                en_items.append(
                    (
                        "Clean Laser Module Lens & Shields",
                        "Wipe laser optics and safety sensors with lint-free swabs and IPA.",
                        25.0,
                        "🔦",
                    )
                )
            return en_items

        return [
            (
                "Wash PEI Build Plate",
                "Wash the build plate with warm water and dish soap to remove residue and improve adhesion.",
                35.0,
                "🧼",
            ),
            (
                "Lubricate Linear Rails / Rods (X/Y/Z)",
                "Apply a light coat of machine oil or PTFE grease to motion rails for smooth travel.",
                80.0,
                "💧",
            ),
            (
                "Inspect Nozzle, Extruder & Silicone Sock",
                "Clean nozzle residue, inspect hotend silicone sock and extruder drive gears.",
                150.0,
                "🔥",
            ),
            (
                "Check Belt Tension, Rollers & PTFE Tubes",
                "Check X/Y belt tension, motion rollers, and PTFE filament guide tubes.",
                200.0,
                "📏",
            ),
        ]

    if series in ("P1", "X1"):
        items: list[tuple[str, str, float, str]] = [
            (
                "Mycie płyty stołu PEI",
                "Umyj płytę PEI ciepłą wodą z płynem do naczyń (usuwa tłuszcz i zapewnia idealną adhezję).",
                40.0,
                "🧼",
            ),
            (
                "Czyszczenie prętów węglowych osi X (IPA)",
                "Przetrzyj pręty węglowe czystą ściereczką bezpyłową nasączoną alkoholem IPA (nie nakładaj smaru na pręty węglowe!).",
                100.0,
                "✨",
            ),
            (
                "Smarowanie śrub trapezowych osi Z",
                "Oczyść 3 śruby trapezowe osi Z ze starego smaru i nałóż świeży smar litowy/PTFE.",
                150.0,
                "💧",
            ),
            (
                "Przegląd dyszy, ekstrudera i obcinaka filamentu",
                "Oczyść dyszę i silikonową osłonę, sprawdź koła ekstrudera oraz stan nożyka obcinającego filament.",
                200.0,
                "🔥",
            ),
        ]
        if spec.get("enclosed"):
            items.append(
                (
                    "Wymiana filtra węglowego komory",
                    "Wymień wkład z węglem aktywnym w komorze roboczej (szczególnie przy druku ABS/ASA/PC/PA).",
                    300.0,
                    "🌬️",
                )
            )
        return items

    if series == "H2D":
        items = [
            (
                "Mycie płyty stołu PEI",
                "Umyj płytę PEI ciepłą wodą z płynem do naczyń dla pewnej przyczepności pierwszej warstwy.",
                40.0,
                "🧼",
            ),
            (
                "Smarowanie prowadnic liniowych i śrub osi Z",
                "Oczyść i nasmaruj prowadnice liniowe oraz śruby trapezowe osi Z cienką warstwą oleju/smaru.",
                120.0,
                "💧",
            ),
            (
                "Przegląd podwójnej głowicy Dual-Nozzle i obcinaków",
                "Oczyść obie dysze (L/R), osłony silikonowe oraz sprawdź mechanizm przełączania dysz i rolki/paski.",
                150.0,
                "🔥",
            ),
            (
                "Kontrola pasków napędowych, rolek i filtra komory",
                "Sprawdź naciąg pasków CoreXY, rolki prowadzące oraz stan filtra komory grzewczej 65°C.",
                250.0,
                "📏",
            ),
        ]
        if spec.get("laser_module"):
            items.append(
                (
                    "Czyszczenie soczewki modułu laserowego i osłon",
                    "Przetrzyj soczewkę lasera i czujniki bezpyłowym wacikiem z IPA po pracach cięcia/grawerowania.",
                    25.0,
                    "🔦",
                )
            )
        return items

    # Default: A1 / A1 Mini (Bedslinger)
    return [
        (
            "Mycie płyty stołu PEI",
            "Umyj płytę stołu ciepłą wodą z płynem do naczyń (usuwa tłuszcz i poprawia adhezję).",
            35.0,
            "🧼",
        ),
        (
            "Smarowanie prowadnic liniowych (X/Y/Z)",
            "Nałóż cienką warstwę oleju/smaru na prowadnice liniowe dla cichej i płynnej pracy.",
            80.0,
            "💧",
        ),
        (
            "Przegląd dyszy, ekstrudera i skarpety silikonowej",
            "Oczyść dyszę z nagaru, sprawdź stan silikonowej osłony hotendu i obcinaka filamentu.",
            150.0,
            "🔥",
        ),
        (
            "Kontrola pasków, rolek i rurek PTFE",
            "Sprawdź naciąg pasków X/Y oraz stan rurek teflonowych PTFE w rozdzielaczu nad głowicą.",
            200.0,
            "📏",
        ),
    ]
