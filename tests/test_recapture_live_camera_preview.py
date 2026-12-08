import os
import sys
import tempfile
import unittest

import cv2
import numpy as np
from PyQt6.QtWidgets import QApplication, QWidget

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from czur_app.ui.booklet_completion_dialog import PostScanningCorrectionDialog


class _FakeMainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self._active = True
        self.last_frame_time = 100.0
        self.last_frame_raw = np.full((480, 640, 3), 220, dtype=np.uint8)
        cv2.putText(self.last_frame_raw, "LIVE", (180, 260), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (20, 90, 60), 4)

    def has_active_camera(self):
        return self._active


class TestRecaptureLiveCameraPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.page1 = os.path.join(self.tmp_dir.name, "page_1.jpg")
        self.staged = os.path.join(self.tmp_dir.name, "staged.jpg")
        img = np.full((300, 220, 3), 245, dtype=np.uint8)
        cv2.imwrite(self.page1, img)
        cv2.imwrite(self.staged, img)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_live_camera_shown_initially_and_after_retake(self):
        mw = _FakeMainWindow()
        dlg = PostScanningCorrectionDialog(
            live_booklet_images=[self.page1],
            live_detected_pages=[1],
            live_sequence_errors=[],
            template_config={"skip_pages": 0},
            barcode_config={},
            main_window=mw,
        )
        try:
            dlg.show()
            self.app.processEvents()

            # 0. On open: no page selected & neither preview panel is shown by default
            self.assertEqual(dlg.table_pages.currentRow(), -1)
            self.assertFalse(dlg.right_widget.isVisible())
            self.assertFalse(dlg._live_cam_timer.isActive())

            # 1. Click a page row -> shows ONLY single Current Page Image + Retake button
            dlg.table_pages.selectRow(0)
            self.app.processEvents()
            self.assertTrue(dlg.right_widget.isVisible())
            self.assertTrue(dlg.box_current_image.isVisible())
            self.assertFalse(dlg.box_staged_image.isVisible())
            self.assertTrue(dlg.btn_start_retake.isVisible())
            self.assertFalse(dlg.btn_recapture.isVisible())
            self.assertFalse(dlg._live_cam_timer.isActive())

            # 2. Click Retake Picture -> reveals Live Camera Feed + capture/replace controls
            dlg.btn_start_retake.click()
            self.app.processEvents()
            self.assertTrue(dlg.box_staged_image.isVisible())
            self.assertTrue(dlg.btn_recapture.isVisible())
            self.assertEqual(dlg.preview_stack.currentIndex(), 0)
            self.assertEqual(dlg.lbl_preview_hdr.text(), "LIVE CAMERA FEED")
            self.assertFalse(dlg.live_camera_preview.show_info_overlay)
            self.assertFalse(dlg.live_camera_preview._block_low_light)
            self.assertFalse(dlg.live_camera_preview._is_camera_offline)
            self.assertIsNotNone(dlg.live_camera_preview._pixmap)
            self.assertFalse(dlg.live_camera_preview._pixmap.isNull())
            self.assertTrue(dlg._live_cam_timer.isActive())
            # Trigger a repaint to verify clean rendering without HUD/low-light banner errors
            dlg.live_camera_preview.grab()

            # Staging a captured replacement switches stack to the preview canvas
            dlg._display_staged_preview(self.staged)
            self.assertEqual(dlg.preview_stack.currentIndex(), 1)
            self.assertEqual(dlg.lbl_preview_hdr.text(), "NEWLY CAPTURED PAGE (PREVIEW)")
            self.assertFalse(dlg._live_cam_timer.isActive())
            self.assertTrue(dlg.btn_retake.isEnabled())
            self.assertTrue(dlg.btn_replace.isEnabled())

            # Clicking Retake returns immediately to the live camera feed
            dlg._on_retake_clicked()
            self.assertEqual(dlg.preview_stack.currentIndex(), 0)
            self.assertEqual(dlg.lbl_preview_hdr.text(), "LIVE CAMERA FEED")
            self.assertTrue(dlg._live_cam_timer.isActive())
            self.assertFalse(dlg.btn_retake.isEnabled())
            self.assertFalse(dlg.btn_replace.isEnabled())
        finally:
            dlg.done(0)
            self.assertFalse(dlg._live_cam_timer.isActive())

    def test_camera_offline_and_parent_window_resolution(self):
        mw = _FakeMainWindow()
        mw._active = False
        child_host = QWidget(mw)

        dlg = PostScanningCorrectionDialog(
            live_booklet_images=[self.page1],
            live_detected_pages=[1],
            live_sequence_errors=[],
            template_config={"skip_pages": 0},
            barcode_config={},
            main_window=None,
            parent=child_host,
        )
        try:
            self.assertIs(dlg.main_window, mw)
            dlg.table_pages.selectRow(0)
            dlg._enter_live_retake_mode()
            self.assertEqual(dlg.preview_stack.currentIndex(), 0)
            self.assertTrue(dlg.live_camera_preview._is_camera_offline)
            self.assertEqual(dlg.live_camera_preview._offline_message, "No Camera Connected")
        finally:
            dlg.close()
            self.assertFalse(dlg._live_cam_timer.isActive())


if __name__ == "__main__":
    unittest.main()
