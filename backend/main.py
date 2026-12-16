"""FastAPI application factory for SpoolPilot (clean modular router architecture)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import pi_server
from .core import *  # noqa: F401, F403
from .core import (
    APP_VERSION,
    FRONTEND_DIR,
    PHOTOS_DIR,
    THUMBNAILS_DIR,
    _is_local_request,
    _request_has_pair_auth,
    _resolve_media_file,
    _sanitize_json_obj,
    ensure_dirs,
    hub,
    lifespan,
)
from .gcode_studio.router import router as gcode_studio_router
from .routers import ALL_ROUTERS

FRONTEND_DIST_DIR = FRONTEND_DIR / "dist"

app = FastAPI(title="SpoolPilot", version=APP_VERSION, lifespan=lifespan)

# CORS: only the app's own UIs may read API responses cross-origin. Android WebView loads
# file:///android_asset/www/index.html (Origin: null) or https://appassets.androidplatform.net.
# Sensitive mutations & secret endpoints still require loopback or paired Bearer/X-SpoolPilot-Token auth.
_CORS_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost|127\.\d{1,3}\.\d{1,3}\.\d{1,3}|\[::1\]"
    r"|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
    r"|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}"
    r"|[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net"
    r"|[a-z0-9-]+\.local"
    r")(:\d{1,5})?$"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://appassets.androidplatform.net"],
    allow_origin_regex=_CORS_ORIGIN_REGEX,
    allow_methods=["*"],
    allow_headers=["*"],
)

_REMOTE_PUBLIC_API_GET_PATHS = frozenset(
    {
        "/api/health",
        "/api/mobile/pair-claim",
        "/api/mobile/pair-info",
        "/api/mobile/bundle",
        "/api/dashboard",
        "/api/dryers/active",
        "/api/cloud/devices",
        "/api/downloads/info",
        "/api/backup/export-json",
    }
)


@app.middleware("http")
async def _remote_pair_auth_middleware(request: Request, call_next):
    path = request.url.path or ""
    if pi_server.enabled() and not _is_local_request(request):
        public = request.method in ("GET", "HEAD") and path in ("/api/health", "/api/mobile/pair-claim", "/pair")
        if not public and request.method != "OPTIONS" and not await _request_has_pair_auth(request):
            if path == "/" and request.method == "GET":
                return pi_server.sign_in_page()
            return JSONResponse({"detail": "Raspberry Pi pairing required."}, status_code=401)
        return await call_next(request)
    if path.startswith("/api/") and not _is_local_request(request):
        method = request.method.upper()
        if method == "PATCH" and path == "/api/settings":
            return await call_next(request)
        is_public_read = method in ("GET", "HEAD", "OPTIONS") and path in _REMOTE_PUBLIC_API_GET_PATHS
        is_sensitive_get = (
            method in ("GET", "HEAD")
            and path.startswith(
                ("/api/backups/", "/api/backup/", "/api/settings", "/api/system/", "/api/updater/", "/api/cloud/")
            )
            and path not in _REMOTE_PUBLIC_API_GET_PATHS
        )
        if (not is_public_read and method not in ("GET", "HEAD", "OPTIONS")) or is_sensitive_get:
            if not await _request_has_pair_auth(request):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Remote API access requires local PC access or Authorization: Bearer <mobile_pair_token>."},
                )
    response = await call_next(request)
    if path.startswith(("/static/", "/assets/")):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.exception_handler(RequestValidationError)
async def _validation_exception_handler(_request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": _sanitize_json_obj(exc.errors())})


@app.post("/pi/session", include_in_schema=False)
async def pi_session(request: Request):
    if not pi_server.enabled():
        return JSONResponse({"ok": False}, status_code=404)
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer ") or not await _request_has_pair_auth(request):
        return JSONResponse({"ok": False}, status_code=401)
    return pi_server.signed_in(request, auth[7:].strip())


@app.delete("/pi/session", include_in_schema=False)
async def end_pi_session():
    res = JSONResponse({"ok": True})
    res.delete_cookie(pi_server.COOKIE)
    return res


@app.get("/api/health")
async def api_health(request: Request):
    info = {"ok": True, "title": app.title, "version": app.version}
    if pi_server.enabled():
        info.update(pi_server=True, pairing_required=not await _request_has_pair_auth(request))
    return info


@app.api_route("/thumbnails/{filename:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_thumbnail_file(filename: str):
    return FileResponse(_resolve_media_file("thumbnails", filename, THUMBNAILS_DIR))


@app.api_route("/photos/{filename:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_photo_file(filename: str):
    return FileResponse(_resolve_media_file("photos", filename, PHOTOS_DIR))


# Mount all modular API routers
for _router in ALL_ROUTERS:
    app.include_router(_router)
app.include_router(gcode_studio_router)

# Static assets & SPA entry (unified frontend/dist/ with fallback to legacy frontend/)
ensure_dirs()
THUMBNAILS_DIR.mkdir(parents=True, exist_ok=True)
PHOTOS_DIR.mkdir(parents=True, exist_ok=True)


def _resolve_spa_index() -> Path:
    dist_idx = FRONTEND_DIST_DIR / "index.html"
    if dist_idx.is_file():
        return dist_idx
    return FRONTEND_DIR / "index.html"


@app.get("/")
async def index_page():
    return FileResponse(_resolve_spa_index())


if (FRONTEND_DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")), name="dist_assets")
if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
