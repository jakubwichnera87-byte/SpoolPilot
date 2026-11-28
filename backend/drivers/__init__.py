"""Universal Multi-Vendor Printer Driver registry & factory for SpoolPilot v8.0."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .bambu_driver import BambuPrinterDriver
from .base import BADGE_BETA, BADGE_VERIFIED, BasePrinterDriver, PrinterTelemetry, ensure_jpeg_bytes
from .filament_math import MATERIAL_DENSITY_G_CM3, get_material_density, grams_to_mm, mm_to_grams
from .moonraker_driver import MoonrakerDriver
from .octoprint_driver import OctoPrintDriver
from .prusalink_driver import PrusaLinkDriver

if TYPE_CHECKING:
    from ..printer_hub import PrinterHub

DRIVER_REGISTRY: dict[str, type[BasePrinterDriver]] = {
    "bambu": BambuPrinterDriver,
    "moonraker": MoonrakerDriver,
    "klipper": MoonrakerDriver,
    "prusalink": PrusaLinkDriver,
    "octoprint": OctoPrintDriver,
}


def normalize_driver_type(driver_type: str | None) -> str:
    raw = str(driver_type or "bambu").strip().lower()
    if raw == "klipper":
        return "moonraker"
    if raw in DRIVER_REGISTRY:
        return raw
    return "bambu"


def get_driver_badge(driver_type: str | None) -> str:
    norm = normalize_driver_type(driver_type)
    return BADGE_VERIFIED if norm == "bambu" else BADGE_BETA


def create_printer_driver(
    driver_type: str | None,
    ip_address: str,
    port: int = 0,
    api_key: str = "",
    access_code: str = "",
    serial_number: str = "",
    camera_url: str = "",
    model_code: str = "",
    material_hint: str = "PLA",
    hub: PrinterHub | None = None,
    timeout_sec: float = 4.5,
) -> BasePrinterDriver:
    norm = normalize_driver_type(driver_type)
    cls = DRIVER_REGISTRY[norm]
    if norm == "bambu":
        return BambuPrinterDriver(
            ip_address=ip_address,
            port=port,
            api_key=api_key,
            access_code=access_code,
            serial_number=serial_number,
            camera_url=camera_url,
            model_code=model_code,
            material_hint=material_hint,
            hub=hub,
            timeout_sec=timeout_sec,
        )
    return cls(
        ip_address=ip_address,
        port=port,
        api_key=api_key,
        access_code=access_code,
        serial_number=serial_number,
        camera_url=camera_url,
        model_code=model_code,
        material_hint=material_hint,
        timeout_sec=timeout_sec,
    )


__all__ = [
    "BADGE_BETA",
    "BADGE_VERIFIED",
    "BasePrinterDriver",
    "BambuPrinterDriver",
    "MoonrakerDriver",
    "PrusaLinkDriver",
    "OctoPrintDriver",
    "PrinterTelemetry",
    "MATERIAL_DENSITY_G_CM3",
    "get_material_density",
    "mm_to_grams",
    "grams_to_mm",
    "ensure_jpeg_bytes",
    "normalize_driver_type",
    "get_driver_badge",
    "create_printer_driver",
]
