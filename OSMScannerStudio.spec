# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller build specification for OSM Scanner Studio (Windows).
Builds a standalone directory bundle at dist/OSMScannerStudio/OSMScannerStudio.exe.
"""

import os
from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

block_cipher = None

datas = [
    ("czur_app/assets", "czur_app/assets"),
    ("models/easyocr", "models/easyocr"),
    (".env.example", "."),
]
binaries = []
hiddenimports = [
    "PyQt6.QtSvg",
    "PIL.ImageQt",
    "mysql.connector",
    "mysql.connector.plugins.mysql_native_password",
    "mysql.connector.plugins.caching_sha2_password",
    "mysql.connector.locales.eng.client_error",
    "cv2",
    "numpy",
    "reportlab",
    "qrcode",
    "docx",
    "torch",
    "torchvision",
    "skimage",
    "scipy",
    "easyocr",
    "pefile",
    "openpyxl",
]

# Collect python-barcode fonts & data, pyzbar native DLLs, mysql.connector plugins/C-ext, websockets, easyocr charsets
b_datas, b_bins, b_hid = collect_all("barcode")
datas += b_datas
binaries += b_bins
hiddenimports += b_hid

binaries += collect_dynamic_libs("pyzbar")
datas += collect_data_files("easyocr")
m_datas, m_bins, m_hid = collect_all("mysql.connector")
datas += m_datas
binaries += m_bins
hiddenimports += m_hid
hiddenimports += collect_submodules("websockets")

# Collect mysql/vendor native auth plugin DLLs (e.g. mysql_native_password.dll)
try:
    import mysql as _mysql_pkg
    _mysql_vendor = os.path.join(os.path.dirname(_mysql_pkg.__file__), "vendor")
    if os.path.isdir(_mysql_vendor):
        for _root, _dirs, _files in os.walk(_mysql_vendor):
            for _fn in _files:
                if _fn.lower().endswith(".dll"):
                    _rel = os.path.relpath(_root, os.path.dirname(_mysql_pkg.__file__))
                    binaries.append((os.path.join(_root, _fn), os.path.join("mysql", _rel)))
except Exception:
    pass

# Do not accidentally bundle local secret .env or dev db_config.json inside the build
_EXCLUDED_EXTS = (".lib", ".pdb", ".exp", ".cuh", ".h", ".hpp")

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "_tkinter",
        "matplotlib",
        "pandas",
        "PyQt5",
        "PySide6",
        "PySide2",
        "IPython",
        "notebook",
        "playwright",
        "selenium",
        "pytest",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Strip non-runtime dev files (.lib static archives, headers, PDBs) and local secrets if matched
a.binaries = [
    entry for entry in a.binaries
    if not str(entry[0]).lower().endswith(_EXCLUDED_EXTS)
]
a.datas = [
    entry for entry in a.datas
    if not str(entry[0]).lower().endswith(_EXCLUDED_EXTS)
    and os.path.basename(str(entry[0])).lower() not in (".env", "db_config.json")
]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OSMScannerStudio",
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
    icon="czur_app/assets/app_icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="OSMScannerStudio",
)
