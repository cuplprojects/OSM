"""
CZUR Scanner Controller & Processing Suite - Application Entry Point
"""

import sys
import os
import logging

# Ensure root workspace is in sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from czur_app.app_icon import get_app_icon, set_windows_app_id
from czur_app.theme import theme_manager
from czur_app.ui.main_window import MainWindow
from czur_app.ui.login_dialog import LoginDialog

def main():
    # Setup logging (console + persistent user log file for frozen builds)
    log_handlers = [logging.StreamHandler()]
    try:
        log_dir = os.path.join(
            os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
            "OSMScannerStudio",
            "logs",
        )
        os.makedirs(log_dir, exist_ok=True)
        log_handlers.append(
            logging.FileHandler(os.path.join(log_dir, "app.log"), encoding="utf-8")
        )
    except Exception:
        pass
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
        handlers=log_handlers,
        force=True,
    )

    # Assign explicit Windows AppUserModelID before QApplication so taskbar uses our app icon
    set_windows_app_id()

    # Enable High DPI scaling
    if hasattr(Qt.ApplicationAttribute, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_EnableHighDpiScaling, True)
    if hasattr(Qt.ApplicationAttribute, "AA_UseHighDpiPixmaps"):
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName("OSM Portal - Scanner Studio")
    app.setWindowIcon(get_app_icon())
    app.setFont(QFont("Segoe UI", 10))
    theme_manager.apply_theme(theme_manager.THEME_LIGHT, app)
    app.setStyleSheet(theme_manager.get_theme_qss())

    # Authentication Gateway (Sign In - OSM Scanner Studio)
    login_dlg = LoginDialog()
    login_dlg.showMaximized()
    login_dlg.raise_()
    login_dlg.activateWindow()
    if login_dlg.exec() != LoginDialog.DialogCode.Accepted:
        sys.exit(0)

    window = MainWindow()
    window.showMaximized()
    window.raise_()
    window.activateWindow()

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
