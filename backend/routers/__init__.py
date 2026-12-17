"""Modular FastAPI routers for SpoolPilot v10.0."""

from __future__ import annotations

from .dashboard import router as dashboard_router
from .spools import router as spools_router
from .slots import router as slots_router
from .prints import router as prints_router
from .accounting import router as accounting_router
from .maintenance import router as maintenance_router
from .shopping import router as shopping_router
from .sync import router as sync_router
from .settings import router as settings_router
from .studio import router as studio_router
from .debug import router as debug_router
from .lan import router as lan_router

ALL_ROUTERS = [
    dashboard_router,
    studio_router,
    spools_router,
    slots_router,
    prints_router,
    accounting_router,
    maintenance_router,
    shopping_router,
    sync_router,
    settings_router,
    debug_router,
    lan_router,
]
