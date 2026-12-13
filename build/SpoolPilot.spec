# -*- mode: python ; coding: utf-8 -*-
import glob
import os

ROOT_DIR = os.path.abspath(os.path.join(SPECPATH, '..'))

datas_list = [
    (os.path.join(ROOT_DIR, 'frontend'), 'frontend'),
    (os.path.join(ROOT_DIR, 'assets'), 'assets'),
]
_build_info_path = os.path.join(ROOT_DIR, 'build_info.json')
if os.path.isfile(_build_info_path):
    datas_list.append((_build_info_path, '.'))

_dist_dir = os.path.join(ROOT_DIR, 'dist')
_apk_candidates = [
    os.path.join(_dist_dir, _n)
    for _n in (
        'SpoolPilot-v9.0.0.apk',
        'SpoolPilot-alpha.apk',
    )
] + sorted(glob.glob(os.path.join(_dist_dir, 'SpoolPilot-*.apk')), reverse=True)
for _apk_path in _apk_candidates:
    if os.path.isfile(_apk_path):
        datas_list.append((_apk_path, 'dist'))
        break

a = Analysis(
    [os.path.join(ROOT_DIR, 'desktop_app.py')],
    pathex=[ROOT_DIR],
    binaries=[],
    datas=datas_list,
    hiddenimports=[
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
        'backend.burn_rate',
        'backend.filament_catalog',
        'backend.net_utils',
        'backend.rpg_catalog',
        'backend.categories_catalog',
        'backend.printer_presets',
        'backend.lan_discovery',
        'backend.updater',
        'backend.preflight_and_spoolman',
        'backend.drivers',
        'backend.drivers.base',
        'backend.drivers.filament_math',
        'backend.drivers.bambu_driver',
        'backend.gcode_studio.calibration_towers',
        'backend.gcode_studio.gcode_inspector',
        'backend.gcode_studio.gcode_reference',
        'backend.gcode_studio.layer_events',
        'backend.gcode_studio.melody_composer',
    ],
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
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(ROOT_DIR, 'assets', 'bambuspool.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='SpoolPilot',
)
