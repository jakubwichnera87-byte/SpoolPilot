"""Bambu Lab Printer Driver registry & factory for SpoolPilot v9.0."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .bambu_driver import BambuPrinterDriver
from .base import BADGE_BETA, BADGE_VERIFIED, BasePrinterDriver, PrinterTelemetry, ensure_jpeg_bytes
from .filament_math import MATERIAL_DENSITY_G_CM3, get_material_density, grams_to_mm, mm_to_grams

if TYPE_CHECKING:
    from ..printer_hub import PrinterHub

DRIVER_REGISTRY: dict[str, type[BasePrinterDriver]] = {
    "bambu": BambuPrinterDriver,
}


def normalize_driver_type(driver_type: str | None) -> str:
    return "bambu"


def get_driver_badge(driver_type: str | None) -> str:
    return BADGE_VERIFIED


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


__all__ = [
    "BADGE_BETA",
    "BADGE_VERIFIED",
    "BasePrinterDriver",
    "BambuPrinterDriver",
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
