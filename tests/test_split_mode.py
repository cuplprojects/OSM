import os
import sys
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

app = QApplication.instance() or QApplication(sys.argv)

from czur_app.czur_image_processor import CZURImageProcessor
from czur_app.document_manager import DocumentManager
from czur_app.ui.main_window import MainWindow


def _make_wood_background(h: int = 900, w: int = 1600) -> np.ndarray:
    """Builds a realistic dark brown wood-grain desk surface (BGR)."""
    img = np.zeros((h, w, 3), dtype=np.uint8)
    # BGR: warm dark brown (~B=25, G=50, R=95) with subtle vertical grain stripes
    img[:, :, 0] = 24
    img[:, :, 1] = 48
    img[:, :, 2] = 92
    for x in range(0, w, 12):
        delta = (x * 7) % 18 - 9
        img[:, x:x + 6, 2] = np.clip(92 + delta, 50, 130)
        img[:, x:x + 6, 1] = np.clip(48 + delta // 2, 25, 80)
    return img


def _draw_booklet_sheet(canvas: np.ndarray, x1: int, y1: int, x2: int, y2: int, title: str):
    """Draws a crisp white/pink printed booklet sheet inside canvas bounds."""
    cv2.rectangle(canvas, (x1, y1), (x2, y2), (240, 240, 245), -1)
    cv2.rectangle(canvas, (x1 + 25, y1 + 35), (x2 - 25, y1 + 140), (195, 190, 235), 3)
    for ry in range(y1 + 180, y2 - 60, 42):
        cv2.line(canvas, (x1 + 40, ry), (x2 - 40, ry), (185, 185, 200), 2)
    cv2.putText(canvas, title, (x1 + 60, y1 + 105), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (30, 30, 30), 3)


class TestSplitModeAndCrop(unittest.TestCase):
    def setUp(self):
        self.test_dir = "scratch/test_split_mode"
        os.makedirs(self.test_dir, exist_ok=True)
        self.dm = DocumentManager(os.path.join(self.test_dir, "dm"))

    def test_select_populated_halves_keeps_single_sheet_on_one_side_of_wood_or_mat(self):
        # Cover/flat page on Right half, empty brown wooden table on Left half
        frame_right_only = _make_wood_background(900, 1600)
        _draw_booklet_sheet(frame_right_only, 860, 60, 1520, 840, "COVER RIGHT")

        halves_r = CZURImageProcessor.select_populated_split_halves(frame_right_only, crop_background=True)
        self.assertEqual(len(halves_r), 1)
        self.assertEqual(halves_r[0][0], "right")
        # Ensure empty left wood background was discarded and right page cropped cleanly around sheet
        rh, rw = halves_r[0][1].shape[:2]
        self.assertLess(rw, 780)
        self.assertGreater(np.mean(halves_r[0][1]), 160.0)

        # Cover/flat page on Left half, empty dark black mat on Right half
        frame_left_only = np.full((900, 1600, 3), 22, dtype=np.uint8)
        _draw_booklet_sheet(frame_left_only, 70, 55, 730, 845, "COVER LEFT")
        halves_l = CZURImageProcessor.select_populated_split_halves(frame_left_only, crop_background=True)
        self.assertEqual(len(halves_l), 1)
        self.assertEqual(halves_l[0][0], "left")

        # Two pages side-by-side (Left + Right) -> splits into 2 populated halves
        frame_both = _make_wood_background(900, 1600)
        _draw_booklet_sheet(frame_both, 55, 60, 760, 840, "PAGE 2")
        _draw_booklet_sheet(frame_both, 840, 60, 1545, 840, "PAGE 3")
        halves_b = CZURImageProcessor.select_populated_split_halves(frame_both, crop_background=True)
        self.assertEqual(len(halves_b), 2)
        self.assertEqual([h[0] for h in halves_b], ["left", "right"])

    def test_split_off_keeps_blue_center_line_and_captures_single_page_without_dividing(self):
        win = MainWindow()
        try:
            win.doc_manager = self.dm
            win.block_low_light = False
            win.play_beep_enabled = False
            win.has_active_camera = lambda: True

            # Default / Split OFF: button shows Split: OFF AND camera blue center line MUST still be shown
            win._set_scan_mode_by_key("single")
            self.assertFalse(win.btn_split_mode.isChecked())
            self.assertEqual(win.btn_split_mode.text(), "Split: OFF")
            self.assertTrue(win.camera_view.show_center_line)

            # Frame with 2 halves visually present, captured while Split is OFF -> must NOT split into 2!
            frame_both = _make_wood_background(900, 1600)
            _draw_booklet_sheet(frame_both, 55, 60, 760, 840, "LEFT")
            _draw_booklet_sheet(frame_both, 840, 60, 1545, 840, "RIGHT")
            win.last_frame_raw = frame_both.copy()

            with patch.object(CZURImageProcessor, "detect_object_or_hand", return_value=(False, "none", "Clear", 0)):
                win.trigger_capture(show_popup=False)
                self.assertEqual(len(win.doc_manager.pages), 1, "Split OFF must capture 1 unsplit page")

                # Toggle Split ON -> blue center line remains visible; 1 page on Right side yields 1 cropped page
                win.btn_split_mode.click()
                self.assertTrue(win.btn_split_mode.isChecked())
                self.assertEqual(win.btn_split_mode.text(), "Split: ON")
                self.assertTrue(win.camera_view.show_center_line)

                frame_single_right = _make_wood_background(900, 1600)
                _draw_booklet_sheet(frame_single_right, 860, 60, 1520, 840, "COVER SHEET")
                win.last_frame_raw = frame_single_right.copy()
                win.trigger_capture(show_popup=False)
                self.assertEqual(len(win.doc_manager.pages), 2, "Split ON with 1 populated side must save 1 page")

                # Split ON with 2 pages side-by-side yields 2 split pages
                frame_two_new = _make_wood_background(900, 1600)
                _draw_booklet_sheet(frame_two_new, 55, 60, 760, 840, "PAGE 4")
                cv2.rectangle(frame_two_new, (150, 420), (620, 720), (15, 15, 15), 5)
                _draw_booklet_sheet(frame_two_new, 840, 60, 1545, 840, "PAGE 5")
                cv2.circle(frame_two_new, (1180, 560), 110, (15, 15, 15), 5)
                win.last_frame_raw = frame_two_new.copy()
                win.trigger_capture(show_popup=False)
                self.assertEqual(len(win.doc_manager.pages), 4, "Split ON with 2 populated sides must save 2 pages")
        finally:
            win.close()

    def test_split_on_by_default_and_finalize_disabled_when_empty(self):
        win = MainWindow()
        try:
            # 1. Scan mode Auto Split must be ON by default at startup
            self.assertTrue(win.btn_split_mode.isChecked())
            self.assertEqual(win.btn_split_mode.text(), "Split: ON")
            self.assertEqual(win.combo_scan_mode.currentData(), "book")

            # 2. Finalize Save PDF must be disabled when gallery & live booklet have 0 pages
            win.osm_view.live_booklet_images.clear()
            win.doc_manager.pages.clear()
            win._update_banner_ui_active({"project_name": "P", "total_pages": 4, "pdf_filename": "draft.pdf"})
            self.assertFalse(win.btn_banner_finalize.isEnabled())
            self.assertFalse(win.osm_view.btn_compile_live.isEnabled())

            # Clicking while empty must not trigger compilation
            with patch.object(win.osm_view, "_compile_live_booklet") as mock_comp:
                win._on_banner_finalize_clicked()
                mock_comp.assert_not_called()

            # Adding a page enables Finalize Save PDF; clearing disables it again
            img = _make_wood_background(400, 300)
            win.doc_manager.add_scanned_image(img, auto_deskew=False, auto_crop=False)
            win.refresh_sidebar_pages()
            self.assertTrue(win.btn_banner_finalize.isEnabled())

            win.doc_manager.clear_project()
            win.refresh_sidebar_pages()
            self.assertFalse(win.btn_banner_finalize.isEnabled())
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
