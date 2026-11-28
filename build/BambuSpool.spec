# -*- mode: python ; coding: utf-8 -*-
import os

ROOT_DIR = os.path.abspath(os.path.join(SPECPATH, '..'))

a = Analysis(
    [os.path.join(ROOT_DIR, 'desktop_app.py')],
    pathex=[ROOT_DIR],
    binaries=[],
    datas=[
        (os.path.join(ROOT_DIR, 'frontend'), 'frontend'),
        (os.path.join(ROOT_DIR, 'assets'), 'assets'),
        (os.path.join(ROOT_DIR, 'dist', 'BambuSpool-Android.apk'), 'dist'),
    ],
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
    name='BambuSpool',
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
    name='BambuSpool',
)
