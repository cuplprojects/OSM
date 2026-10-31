import sys
import os
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import numpy as np
import cv2

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QPixmap, QImage
from czur_app.document_manager import DocumentManager
from czur_app.ui.ocr_view import OCRInspectorWidget
from czur_app.theme import DARK_THEME_QSS

def render_search_snapshot():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(DARK_THEME_QSS)

    dm = DocumentManager()

    h, w = 1100, 850
    img = np.ones((h, w, 3), dtype=np.uint8) * 248

    cv2.putText(img, "STATE BOARD OF HIGHER EDUCATION", (160, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    cv2.putText(img, "ANNUAL CONVOCATION EXAMINATION 2026", (180, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (40, 40, 40), 2)
    cv2.putText(img, "Roll No: 2026-ENG-49182", (50, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (15, 15, 15), 2)
    cv2.putText(img, "Candidate Name: Sarvagya Singh", (50, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (15, 15, 15), 2)

    page = dm.add_scanned_image(img)[0]

    widget = OCRInspectorWidget(dm)
    widget.resize(1300, 820)
    widget.show()
    widget.load_page(0)

    t0 = time.time()
    while time.time() - t0 < 6.0 and (widget.progress_bar.isVisible() or not page.ocr_data):
        app.processEvents()
        time.sleep(0.05)

    # Trigger search query for '2026'
    widget.search_box.setText("2026")
    app.processEvents()

    pixmap = widget.grab()
    out_dir = r"C:\Users\Sarvagya Singh\.gemini\antigravity-ide\brain\b8f8917a-50fb-40f1-8bea-190454a00004\scratch"
    out_path = os.path.join(out_dir, "ocr_studio_search_rendered.png")
    pixmap.save(out_path)
    print("Search snapshot saved:", out_path)

if __name__ == "__main__":
    render_search_snapshot()
