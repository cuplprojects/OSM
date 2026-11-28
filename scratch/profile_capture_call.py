import time
import os
import cv2
import numpy as np

from PyQt6.QtWidgets import QApplication
from czur_app.document_manager import DocumentManager
from czur_app.ui.main_window import MainWindow

app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

# Initialize MainWindow
t0 = time.time()
win = MainWindow()
print(f"MainWindow init: {(time.time()-t0)*1000:.1f}ms")

# Pre-seed 22 pages
for i in range(22):
    img = np.ones((800, 600, 3), dtype=np.uint8) * 200
    win.doc_manager.add_scanned_image(image_input=img)

print(f"Doc manager pages: {len(win.doc_manager.pages)}")

# Now simulate trigger_capture with live session ACTIVE
win.osm_view._live_session_active = True
win.osm_view._live_session_pdf_path = "scratch/bench_imgs/live_session.pdf"
win.osm_view.live_booklet_images = [f"scratch/bench_imgs/p_{i}.jpg" for i in range(22)]
win.osm_view._live_session_pdf_images = list(win.osm_view.live_booklet_images)
win.combo_scan_mode.setCurrentIndex(win.combo_scan_mode.findData("book"))

win.last_frame_raw = np.ones((1080, 1920, 3), dtype=np.uint8) * 220
cv2.putText(win.last_frame_raw, "Page 23", (1600, 950), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 2)

t0 = time.time()
win.trigger_capture()
t_total = time.time() - t0
print(f"FULL trigger_capture: {t_total*1000:.1f}ms")

