# -*- mode: python ; coding: utf-8 -*-
import os

ROOT_DIR = os.path.abspath(os.path.join(SPECPATH, '..'))

datas_list = [
    (os.path.join(ROOT_DIR, 'frontend'), 'frontend'),
    (os.path.join(ROOT_DIR, 'assets'), 'assets'),
]
apk_v8 = os.path.join(ROOT_DIR, 'dist', 'SpoolPilot-v8.0.0.apk')
if os.path.isfile(apk_v8):
    datas_list.append((apk_v8, 'dist'))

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
        'kasa',
        'tinytuya',
        'PIL.ImageFilter',
        'PIL.ImageChops',
        'PIL.ImageOps',
        'PIL.ImageStat',
        'backend.burn_rate',
        'backend.rpg_catalog',
        'backend.categories_catalog',
        'backend.printer_presets',
        'backend.slicer_bridge',
        'backend.drivers',
        'backend.drivers.base',
        'backend.drivers.filament_math',
        'backend.drivers.bambu_driver',
        'backend.drivers.moonraker_driver',
        'backend.drivers.prusalink_driver',
        'backend.drivers.octoprint_driver',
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
