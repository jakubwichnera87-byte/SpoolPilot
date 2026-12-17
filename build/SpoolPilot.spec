# -*- mode: python ; coding: utf-8 -*-
import glob
import os

from PyInstaller.utils.hooks import collect_all

ROOT_DIR = os.path.abspath(os.path.join(SPECPATH, '..'))

datas_list = [
    (os.path.join(ROOT_DIR, 'frontend'), 'frontend'),
    (os.path.join(ROOT_DIR, 'assets'), 'assets'),
]
binaries_list = []
hiddenimports_list = [
    'aiosqlite',
    'uvicorn.logging',
    'uvicorn.loops.auto',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan.on',
    'paho.mqtt.client',
    'qrcode',
    'qrcode.image.svg',
    'PIL.ImageFilter',
    'PIL.ImageChops',
    'PIL.ImageOps',
    'PIL.ImageStat',
    'webview',
    'webview.platforms.winforms',
    'webview.platforms.edgechromium',
    'webview.platforms.mshtml',
    'clr',
    'pythonnet',
    'clr_loader',
    'bottle',
    'proxy_tools',
    'backend.core',
    'backend.burn_rate',
    'backend.filament_catalog',
    'backend.net_utils',
    'backend.printer_presets',
    'backend.updater',
    'backend.debug_logger',
    'backend.routers',
    'backend.routers.dashboard',
    'backend.routers.spools',
    'backend.routers.slots',
    'backend.routers.prints',
    'backend.routers.accounting',
    'backend.routers.maintenance',
    'backend.routers.shopping',
    'backend.routers.sync',
    'backend.routers.settings',
    'backend.routers.debug',
    'backend.routers.lan',
    'backend.services',
    'backend.services.ams_backup',
    'backend.services.spool_split',
    'backend.services.diagnostics',
    'backend.services.desktop_mode',
    'backend.services.analytics_extra',
    'backend.services.lan_ftps',
    'backend.services.lan_pro',
    'backend.drivers',
    'backend.drivers.base',
    'backend.drivers.filament_math',
    'backend.drivers.bambu_driver',
    'backend.gcode_studio.calibration_towers',
    'backend.gcode_studio.gcode_inspector',
    'backend.gcode_studio.gcode_reference',
    'backend.gcode_studio.layer_events',
    'backend.gcode_studio.melody_composer',
]

# Collect native WebView2 / WinForms / Python.NET runtime DLLs so SpoolPilot.exe ALWAYS opens
# as a native desktop window on Windows (never falling back to the system web browser).
for _pkg in ('webview', 'pythonnet', 'clr_loader', 'pystray'):
    try:
        _d, _b, _h = collect_all(_pkg)
        datas_list += _d
        binaries_list += _b
        hiddenimports_list += _h
    except Exception:
        pass

_build_info_path = os.path.join(ROOT_DIR, 'build_info.json')
if os.path.isfile(_build_info_path):
    datas_list.append((_build_info_path, '.'))

import re as _re
_core_py_txt = open(os.path.join(ROOT_DIR, 'backend', 'core.py'), encoding='utf-8').read()
_ver_m = _re.search(r'APP_VERSION\s*=\s*"([^"]+)"', _core_py_txt)
_cur_ver = _ver_m.group(1) if _ver_m else ''
_dist_dir = os.path.join(ROOT_DIR, 'dist')
_apk_candidates = []
if _cur_ver:
    _apk_candidates.append(os.path.join(_dist_dir, f'SpoolPilot-v{_cur_ver}.apk'))
_apk_candidates.append(os.path.join(_dist_dir, 'SpoolPilot-alpha.apk'))
_apk_candidates += sorted(
    glob.glob(os.path.join(_dist_dir, 'SpoolPilot-*.apk')),
    key=lambda p: os.path.getmtime(p),
    reverse=True,
)
for _apk_path in _apk_candidates:
    if os.path.isfile(_apk_path):
        datas_list.append((_apk_path, 'dist'))
        break

a = Analysis(
    [os.path.join(ROOT_DIR, 'desktop_app.py')],
    pathex=[ROOT_DIR],
    binaries=binaries_list,
    datas=datas_list,
    hiddenimports=sorted(set(hiddenimports_list)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SpoolPilot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(ROOT_DIR, 'assets', 'bambuspool.ico')],
)
# Separate console entry points with the same frozen dependencies, without
# starting WebView, registering network listeners or running desktop startup.
def console_tool(name, module):
    entry = (module, os.path.join(ROOT_DIR, 'scripts', module + '.py'), 'PYSOURCE')
    return EXE(pyz, a.scripts[:-1] + [entry], [], exclude_binaries=True, name=name,
               strip=False, upx=False, console=True)

mcp = console_tool('SpoolPilot-MCP', 'spoolpilot_mcp')
studio = console_tool('SpoolPilot-Studio', 'spoolpilot_studio')
coll = COLLECT(
    exe, mcp, studio,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='SpoolPilot',
)
