"""
Application icon and Windows taskbar identity helpers for OSM Scanner Studio.
"""

import pathlib
import sys
from typing import Optional

from PyQt6.QtGui import QIcon

_ASSETS_DIR = pathlib.Path(__file__).resolve().parent / "assets"
APP_ICON_ICO = _ASSETS_DIR / "app_icon.ico"
APP_ICON_PNG = _ASSETS_DIR / "app_icon.png"
APP_ICON_SVG = _ASSETS_DIR / "app_icon.svg"

WINDOWS_APP_USER_MODEL_ID = "OSMScannerStudio.DesktopApp.1.0"

_cached_icon: Optional[QIcon] = None


def set_windows_app_id(app_id: str = WINDOWS_APP_USER_MODEL_ID) -> None:
    """Set explicit Windows AppUserModelID so the taskbar uses the app's icon instead of python.exe's."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def get_app_icon() -> QIcon:
    """Return the application QIcon loaded from the bundled multi-resolution icon assets."""
    global _cached_icon
    if _cached_icon is not None and not _cached_icon.isNull():
        return _cached_icon

    icon = QIcon()
    if APP_ICON_ICO.exists():
        icon = QIcon(str(APP_ICON_ICO))
    elif APP_ICON_PNG.exists():
        icon = QIcon(str(APP_ICON_PNG))
    elif APP_ICON_SVG.exists():
        icon = QIcon(str(APP_ICON_SVG))

    _cached_icon = icon
    return icon

