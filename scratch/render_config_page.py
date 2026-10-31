import sys
import os
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from PyQt6.QtWidgets import QApplication
from czur_app.document_manager import DocumentManager
from czur_app.ui.osm_scanner_view import OSMScannerView
from czur_app.theme import DARK_THEME_QSS

def render_config_snapshot():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(DARK_THEME_QSS)

    dm = DocumentManager()
    view = OSMScannerView(dm)
    view.resize(1280, 840)
    view.show()

    # Navigate to project configuration page for Project 1
    view.open_project_configuration(1)
    app.processEvents()
    time.sleep(0.5)
    app.processEvents()

    pixmap = view.grab()
    out_dir = r"C:\Users\Sarvagya Singh\.gemini\antigravity-ide\brain\b8f8917a-50fb-40f1-8bea-190454a00004\scratch"
    out_path = os.path.join(out_dir, "project_config_rendered.png")
    pixmap.save(out_path)
    print("Snapshot saved:", out_path)

if __name__ == "__main__":
    render_config_snapshot()
