# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller build specification for OSMScanner (Windows).
Includes MySQL auth plugins/locales, PyZbar DLLs, barcode fonts, UI assets, and EasyOCR models.
"""

import os
import sys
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
    "czur_app.device_utils",
    "czur_app.czur_dll_bridge",
    "czur_app.usb_button_service",
    "database.connection",
    "database.sync_service",
    "services.auth_manager",
    "services.barcode_reader",
    "utils.pdf_generator",
]

for pkg in ("barcode", "pyzbar", "mysql.connector"):
    p_datas, p_bins, p_hid = collect_all(pkg)
    datas += p_datas
    binaries += p_bins
    hiddenimports += p_hid

binaries += collect_dynamic_libs("pyzbar")
binaries += collect_dynamic_libs("cv2")
datas += collect_data_files("easyocr")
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

# Explicitly guarantee Python & VC++ runtime DLLs are bundled into _internal (.)
_runtime_search_dirs = [
    sys.base_prefix,
    os.path.join(sys.base_prefix, "DLLs"),
    sys.prefix,
    os.path.join(sys.prefix, "DLLs"),
    os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"),
]
_required_runtime_dlls = (
    f"python{sys.version_info.major}{sys.version_info.minor}.dll",
    f"python{sys.version_info.major}.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
    "msvcp140.dll",
)
_optional_runtime_dlls = (
    "msvcp140_1.dll",
    "concrt140.dll",
    "vcomp140.dll",
    "libcrypto-1_1.dll",
    "libssl-1_1.dll",
    "libffi-7.dll",
    "sqlite3.dll",
)
_seen_dlls = {os.path.basename(str(src)).lower() for src, _ in binaries}
for _dll_name in _required_runtime_dlls + _optional_runtime_dlls:
    if _dll_name.lower() in _seen_dlls:
        continue
    _found_path = None
    for _dir in _runtime_search_dirs:
        _cand = os.path.join(_dir, _dll_name)
        if os.path.isfile(_cand):
            _found_path = _cand
            break
    if _found_path:
        binaries.append((_found_path, "."))
        _seen_dlls.add(_dll_name.lower())
    elif _dll_name in _required_runtime_dlls:
        raise FileNotFoundError(
            f"Required Python/VC++ runtime DLL '{_dll_name}' was not found in {_runtime_search_dirs}"
        )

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
    name="OSMScanner",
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
    name="OSMScanner",
)
