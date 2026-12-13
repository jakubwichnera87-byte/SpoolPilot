"""40+ One-Click Multi-Vendor 3D Printer Hardware Presets for SpoolPilot v8.0."""

from __future__ import annotations

from typing import Any

PRINTER_PRESETS: list[dict[str, Any]] = [
    # ── Bambu Lab (Verified • LAN MQTT + AMS / RFID + Bambu Cloud v2) ────────
    {
        "id": "bambu_a1_mini",
        "brand": "Bambu Lab",
        "name": "Bambu Lab A1 Mini",
        "driver_type": "bambu",
        "support_badge": "Verified",
        "model_code": "N1",
        "bed_x": 180,
        "bed_y": 180,
        "bed_z": 180,
        "avg_watts": 95,
        "default_port": 8883,
        "ams_type": "ams_lite",
        "supports_ams": True,
        "default_camera_url": "",
        "protocol_label": "Bambu LAN MQTT + TLS 6000",
    },
    {
        "id": "bambu_a1",
        "brand": "Bambu Lab",
        "name": "Bambu Lab A1",
        "driver_type": "bambu",
        "support_badge": "Verified",
        "model_code": "N2S",
        "bed_x": 256,
        "bed_y": 256,
        "bed_z": 256,
        "avg_watts": 130,
        "default_port": 8883,
        "ams_type": "ams_lite",
        "supports_ams": True,
        "default_camera_url": "",
        "protocol_label": "Bambu LAN MQTT + TLS 6000",
    },
    {
        "id": "bambu_p1p",
        "brand": "Bambu Lab",
        "name": "Bambu Lab P1P",
        "driver_type": "bambu",
        "support_badge": "Verified",
        "model_code": "C11",
        "bed_x": 256,
        "bed_y": 256,
        "bed_z": 256,
        "avg_watts": 140,
        "default_port": 8883,
        "ams_type": "ams_std",
        "supports_ams": True,
        "default_camera_url": "",
        "protocol_label": "Bambu LAN MQTT + TLS 6000",
    },
    {
        "id": "bambu_p1s",
        "brand": "Bambu Lab",
        "name": "Bambu Lab P1S",
        "driver_type": "bambu",
        "support_badge": "Verified",
        "model_code": "C12",
        "bed_x": 256,
        "bed_y": 256,
        "bed_z": 256,
        "avg_watts": 150,
        "default_port": 8883,
        "ams_type": "ams_std",
        "supports_ams": True,
        "default_camera_url": "",
        "protocol_label": "Bambu LAN MQTT + TLS 6000",
    },
    {
        "id": "bambu_x1c",
        "brand": "Bambu Lab",
        "name": "Bambu Lab X1 Carbon",
        "driver_type": "bambu",
        "support_badge": "Verified",
        "model_code": "BL-P001",
        "bed_x": 256,
        "bed_y": 256,
        "bed_z": 256,
        "avg_watts": 165,
        "default_port": 8883,
        "ams_type": "ams_std",
        "supports_ams": True,
        "default_camera_url": "",
        "protocol_label": "Bambu LAN MQTT + RTSPS 322",
    },
    {
        "id": "bambu_x1e",
        "brand": "Bambu Lab",
        "name": "Bambu Lab X1E",
        "driver_type": "bambu",
        "support_badge": "Verified",
        "model_code": "C13",
        "bed_x": 256,
        "bed_y": 256,
        "bed_z": 256,
        "avg_watts": 210,
        "default_port": 8883,
        "ams_type": "ams_std",
        "supports_ams": True,
        "default_camera_url": "",
        "protocol_label": "Bambu LAN MQTT + RTSPS 322",
    },
    {
        "id": "bambu_h2d",
        "brand": "Bambu Lab",
        "name": "Bambu Lab H2D",
        "driver_type": "bambu",
        "support_badge": "Verified",
        "model_code": "O1D",
        "bed_x": 350,
        "bed_y": 320,
        "bed_z": 325,
        "avg_watts": 260,
        "default_port": 8883,
        "ams_type": "ams_2_pro",
        "supports_ams": True,
        "default_camera_url": "",
        "protocol_label": "Bambu LAN MQTT + RTSPS 322",
    },
    {
        "id": "bambu_h2d_laser",
        "brand": "Bambu Lab",
        "name": "Bambu Lab H2D Laser",
        "driver_type": "bambu",
        "support_badge": "Verified",
        "model_code": "O1E",
        "bed_x": 350,
        "bed_y": 320,
        "bed_z": 325,
        "avg_watts": 280,
        "default_port": 8883,
        "ams_type": "ams_2_pro",
        "supports_ams": True,
        "default_camera_url": "",
        "protocol_label": "Bambu LAN MQTT + RTSPS 322",
    },
]


def get_printer_preset_by_id(preset_id: str | None) -> dict[str, Any] | None:
    if not preset_id:
        return None
    target = str(preset_id).strip().lower()
    for p in PRINTER_PRESETS:
        if p["id"].lower() == target:
            return dict(p)
    return None


def get_printer_preset_by_model(model_code: str | None) -> dict[str, Any] | None:
    if not model_code:
        return None
    target = str(model_code).strip().upper()
    for p in PRINTER_PRESETS:
        if str(p["model_code"]).upper() == target:
            return dict(p)
    return None
