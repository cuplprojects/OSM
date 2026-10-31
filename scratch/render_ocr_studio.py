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

def render_snapshot():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(DARK_THEME_QSS)

    dm = DocumentManager()

    # Create a realistic test examination page
    h, w = 1100, 850
    img = np.ones((h, w, 3), dtype=np.uint8) * 248

    # Header
    cv2.rectangle(img, (40, 40), (810, 160), (220, 220, 220), 2)
    cv2.putText(img, "STATE BOARD OF HIGHER EDUCATION", (160, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    cv2.putText(img, "ANNUAL CONVOCATION EXAMINATION 2026", (180, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (40, 40, 40), 2)
    cv2.putText(img, "Paper Code: CS-804 [Advanced System Architecture]", (150, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (60, 60, 60), 2)

    # Candidate Info Block
    cv2.putText(img, "Roll No: 2026-ENG-49182", (50, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (15, 15, 15), 2)
    cv2.putText(img, "Center Code: DEL-0914", (500, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (15, 15, 15), 2)
    cv2.putText(img, "Candidate Name: Sarvagya Singh", (50, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (15, 15, 15), 2)
    cv2.putText(img, "Total Pages: 32 [Page 01]", (500, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (15, 15, 15), 2)
    cv2.line(img, (40, 280), (810, 280), (180, 180, 180), 2)

    # Section A
    cv2.putText(img, "SECTION A - GENERAL QUESTIONS", (50, 320), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 120), 2)
    cv2.putText(img, "Q1. Explain the architectural advantages of GPU CUDA cores", (50, 370), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (30, 30, 30), 2)
    cv2.putText(img, "over traditional symmetric multiprocessing CPUs in tensor operations.", (80, 405), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (30, 30, 30), 2)
    cv2.putText(img, "Q2. Differentiate between Single-Instruction Multiple-Thread (SIMT)", (50, 460), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (30, 30, 30), 2)
    cv2.putText(img, "and standard SIMD vector processing pipelines.", (80, 495), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (30, 30, 30), 2)

    # Faint footer
    cv2.putText(img, "Page 1 of 32 -- Turn Over", (320, 1050), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (100, 100, 100), 2)

    page = dm.add_scanned_image(img)[0]

    widget = OCRInspectorWidget(dm)
    widget.resize(1300, 820)
    widget.show()
    widget.load_page(0)

    # Allow worker thread and UI events to process
    t0 = time.time()
    while time.time() - t0 < 8.0 and (widget.progress_bar.isVisible() or not page.ocr_data):
        app.processEvents()
        time.sleep(0.05)

    app.processEvents()

    pixmap = widget.grab()
    out_dir = r"C:\Users\Sarvagya Singh\.gemini\antigravity-ide\brain\b8f8917a-50fb-40f1-8bea-190454a00004\scratch"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "ocr_studio_rendered.png")
    pixmap.save(out_path)
    print("Snapshot saved:", out_path)

if __name__ == "__main__":
    render_snapshot()
