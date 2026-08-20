# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build for Kaff.

Built as a one-folder app rather than one-file: MediaPipe and Qt together are a
few hundred megabytes, and a one-file build re-extracts all of it into a temp
directory on every launch - painful for something that starts with Windows and
lives in the tray. The user still gets a single KaffSetup.exe; Inno Setup packs
this folder into it.
"""
from PyInstaller.utils.hooks import collect_all

datas = [
    ("assets/models/hand_landmarker.task", "assets/models"),
    ("assets/logo.svg", "assets"),
    ("assets/icon.ico", "assets"),
]
binaries = []
hiddenimports = ["PyQt6.QtMultimedia"]

# MediaPipe ships native libraries and graph data that no import hook can see.
mp_datas, mp_binaries, mp_hidden = collect_all("mediapipe")
datas += mp_datas
binaries += mp_binaries
hiddenimports += mp_hidden

a = Analysis(
    ["launcher.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # matplotlib is unused by Kaff but sits in mediapipe.tasks.vision's import
    # chain (drawing_utils), so it has to ship.
    excludes=["tkinter", "PyQt6.QtWebEngineCore", "scipy", "pandas", "PyQt5", "PySide6"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Kaff",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # tray app: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Kaff",
)
