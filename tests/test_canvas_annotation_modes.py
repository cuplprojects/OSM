import os
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication
from czur_app.ui.visual_template_editor import (
    TemplateDrawingCanvas,
    VisualTemplateEditorDialog,
)


def _ensure_qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    return app


class TestCanvasAnnotationModes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _ensure_qapp()

    def _collect_drawn_labels(self, canvas: TemplateDrawingCanvas):
        labels = []
        with patch.object(
            canvas,
            "_draw_roi_box",
            side_effect=lambda _painter, _roi, color, label, **kwargs: labels.append(label),
        ):
            canvas.grab()
            self.app.processEvents()
        return labels

    def _has_color(self, img, hex_color: str) -> bool:
        target = hex_color.lower()
        for y in range(0, img.height(), 1):
            for x in range(0, img.width(), 2):
                if img.pixelColor(x, y).name().lower() == target:
                    return True
        return False

    def test_paint_only_draws_active_mode_annotation(self):
        canvas = TemplateDrawingCanvas()
        canvas.resize(800, 600)
        canvas.create_mock_page(1)
        canvas.roi_page_crop = (40, 40, 1120, 1520)
        canvas.roi_page_no = (800, 70, 320, 140)
        canvas.roi_right_page_no = (1000, 70, 180, 140)
        canvas.roi_barcode = (400, 70, 420, 160)
        canvas.roi_blur = (0, 0, canvas.img_w, canvas.img_h)
        canvas.has_page_number = True
        canvas.has_barcode = True
        canvas.is_facing_spread = False

        # MODE_NONE: no annotation overlays shown
        canvas.set_mode(TemplateDrawingCanvas.MODE_NONE)
        self.assertEqual(self._collect_drawn_labels(canvas), [])

        # MODE_PAGE_CROP: only Page Boundary
        canvas.set_mode(TemplateDrawingCanvas.MODE_PAGE_CROP)
        self.assertEqual(self._collect_drawn_labels(canvas), ["Page Boundary"])

        # MODE_PAGE_NO: only Page Number Box (single page)
        canvas.set_mode(TemplateDrawingCanvas.MODE_PAGE_NO)
        self.assertEqual(self._collect_drawn_labels(canvas), ["Page Number Box"])

        # MODE_PAGE_NO with facing spread: Page Number Box + Right Page Number Box only
        canvas.is_facing_spread = True
        self.assertEqual(
            self._collect_drawn_labels(canvas),
            ["Page Number Box", "Right Page Number Box"],
        )

        # MODE_BARCODE: only Barcode Box
        canvas.set_mode(TemplateDrawingCanvas.MODE_BARCODE)
        self.assertEqual(self._collect_drawn_labels(canvas), ["Barcode Box"])

        # MODE_BLUR: only Confidential Mask
        canvas.set_mode(TemplateDrawingCanvas.MODE_BLUR)
        self.assertEqual(
            self._collect_drawn_labels(canvas),
            ["Full Confidential Mask (Cover)"],
        )

    def test_draw_tool_buttons_isolate_rendered_annotation(self):
        with patch.object(VisualTemplateEditorDialog, "_populate_template_selector", return_value=None):
            dlg = VisualTemplateEditorDialog(parent=None)
        try:
            dlg.canvas.resize(800, 600)
            dlg.canvas.create_mock_page(1)
            dlg.canvas.roi_page_crop = (40, 40, 1120, 1520)
            dlg.canvas.roi_page_no = (800, 70, 320, 140)
            dlg.canvas.roi_barcode = (400, 70, 420, 160)
            dlg.canvas.roi_blur = (0, 0, dlg.canvas.img_w, dlg.canvas.img_h)

            dlg.rad_page_crop.click()
            self.assertEqual(dlg.canvas.current_mode, TemplateDrawingCanvas.MODE_PAGE_CROP)
            self.assertEqual(self._collect_drawn_labels(dlg.canvas), ["Page Boundary"])
            img_crop = dlg.canvas.grab().toImage()
            self.assertTrue(self._has_color(img_crop, "#10b981"))
            self.assertFalse(self._has_color(img_crop, "#f43f5e"))

            dlg.rad_page_no.click()
            self.assertEqual(dlg.canvas.current_mode, TemplateDrawingCanvas.MODE_PAGE_NO)
            self.assertEqual(self._collect_drawn_labels(dlg.canvas), ["Page Number Box"])
            img_pno = dlg.canvas.grab().toImage()
            self.assertTrue(self._has_color(img_pno, "#0f766e"))
            self.assertFalse(self._has_color(img_pno, "#10b981"))
            self.assertFalse(self._has_color(img_pno, "#f43f5e"))

            dlg.rad_barcode.click()
            self.assertEqual(dlg.canvas.current_mode, TemplateDrawingCanvas.MODE_BARCODE)
            self.assertEqual(self._collect_drawn_labels(dlg.canvas), ["Barcode Box"])
            img_bc = dlg.canvas.grab().toImage()
            self.assertTrue(self._has_color(img_bc, "#f59e0b"))
            self.assertFalse(self._has_color(img_bc, "#f43f5e"))

            dlg.rad_blur.click()
            self.assertEqual(dlg.canvas.current_mode, TemplateDrawingCanvas.MODE_BLUR)
            self.assertEqual(
                self._collect_drawn_labels(dlg.canvas),
                ["Full Confidential Mask (Cover)"],
            )
            img_blur = dlg.canvas.grab().toImage()
            self.assertTrue(self._has_color(img_blur, "#f43f5e"))
            self.assertFalse(self._has_color(img_blur, "#10b981"))

            # Toggling active button off returns to MODE_NONE with clean canvas
            dlg.rad_blur.click()
            self.assertEqual(dlg.canvas.current_mode, TemplateDrawingCanvas.MODE_NONE)
            self.assertEqual(self._collect_drawn_labels(dlg.canvas), [])
        finally:
            dlg.close()

    def test_new_template_has_no_default_annotation_boxes(self):
        import cv2
        import numpy as np
        import tempfile

        with patch.object(VisualTemplateEditorDialog, "_populate_template_selector", return_value=None):
            dlg = VisualTemplateEditorDialog(parent=None)
        try:
            self.assertIsNone(dlg.canvas.roi_page_crop)
            self.assertIsNone(dlg.canvas.roi_page_no)
            self.assertIsNone(dlg.canvas.roi_right_page_no)
            self.assertIsNone(dlg.canvas.roi_barcode)
            self.assertIsNone(dlg.canvas.roi_blur)

            with tempfile.TemporaryDirectory() as tmpdir:
                sample_path = os.path.join(tmpdir, "sample.jpg")
                cv2.imwrite(sample_path, np.full((800, 600, 3), 240, dtype=np.uint8))
                dlg.canvas.resize(800, 600)
                self.assertTrue(dlg.canvas.load_image(sample_path))

            self.assertIsNone(dlg.canvas.roi_page_crop)
            self.assertIsNone(dlg.canvas.roi_page_no)
            self.assertIsNone(dlg.canvas.roi_barcode)
            self.assertIsNone(dlg.canvas.roi_blur)

            for btn in (dlg.rad_page_crop, dlg.rad_page_no, dlg.rad_barcode, dlg.rad_blur):
                btn.click()
                self.assertEqual(self._collect_drawn_labels(dlg.canvas), [])
        finally:
            dlg.close()


class TestLiveScanObjectDetection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _ensure_qapp()

    def _make_sample_frame_and_bytes(self):
        import cv2
        import numpy as np

        frame = np.full((720, 1280, 3), 230, dtype=np.uint8)
        cv2.rectangle(frame, (80, 80), (1200, 640), (40, 40, 40), 3)
        ok, buf = cv2.imencode(".jpg", frame)
        assert ok
        return frame, buf.tobytes()

    def test_live_object_detection_updates_preview_and_clears(self):
        from czur_app.ui.visual_template_editor import TemplateLiveScanDialog, CZURImageProcessor

        frame, jpg_bytes = self._make_sample_frame_and_bytes()
        with patch.object(TemplateLiveScanDialog, "_start_camera_feed", return_value=None):
            dlg = TemplateLiveScanDialog(main_window=None, parent=None)
        try:
            dlg._last_obj_check_ts = 0.0
            with patch.object(
                CZURImageProcessor,
                "detect_object_or_hand",
                return_value=(True, "hand", "Hand detected on document", 0.12),
            ):
                dlg._on_frame_received(jpg_bytes, {"raw_frame": frame})

            self.assertTrue(dlg._object_or_hand_detected)
            self.assertTrue(dlg.preview._hand_detected)
            self.assertFalse(dlg.btn_capture.isEnabled())
            self.assertIn("Object Detected", dlg.lbl_status_badge.text())
            self.assertIn("Object Detected", dlg.lbl_notify.text())

            # Object removed on next interval
            dlg._last_obj_check_ts = 0.0
            with patch.object(
                CZURImageProcessor,
                "detect_object_or_hand",
                return_value=(False, "", "", 0.0),
            ):
                dlg._on_frame_received(jpg_bytes, {"raw_frame": frame})

            self.assertFalse(dlg._object_or_hand_detected)
            self.assertFalse(dlg.preview._hand_detected)
            self.assertTrue(dlg.btn_capture.isEnabled())
            self.assertEqual(dlg.lbl_status_badge.text(), "● Scanner Stream Active")
            self.assertIn("Press Spacebar to capture", dlg.lbl_notify.text())
        finally:
            dlg.close()

    def test_capture_blocked_when_object_detected(self):
        from PyQt6.QtWidgets import QMessageBox
        from czur_app.ui.visual_template_editor import TemplateLiveScanDialog, CZURImageProcessor

        frame, _ = self._make_sample_frame_and_bytes()
        with patch.object(TemplateLiveScanDialog, "_start_camera_feed", return_value=None):
            dlg = TemplateLiveScanDialog(main_window=None, parent=None)
        try:
            dlg._last_raw_frame = frame
            with patch.object(
                CZURImageProcessor,
                "detect_object_or_hand",
                return_value=(True, "object", "Foreign object on page", 0.09),
            ), patch.object(QMessageBox, "warning") as mock_warn:
                dlg._on_capture_clicked()

            self.assertTrue(mock_warn.called)
            self.assertIn("Object Detected", mock_warn.call_args[0][1])
            self.assertEqual(dlg.captured_file_paths, [])
            self.assertFalse(dlg.btn_capture.isEnabled())
        finally:
            dlg.close()

    def test_live_scan_defaults_to_original_no_filter_with_auto_crop(self):
        import cv2
        import numpy as np
        from czur_app.ui.visual_template_editor import TemplateLiveScanDialog, CZURImageProcessor

        # Warm off-white page centered inside a wide black scanner mat
        frame = np.full((1080, 1920, 3), 15, dtype=np.uint8)
        frame[120:960, 420:1500] = (205, 220, 232)
        cv2.putText(frame, "PAGE 01", (850, 220), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (50, 50, 50), 2)

        with patch.object(TemplateLiveScanDialog, "_start_camera_feed", return_value=None):
            dlg = TemplateLiveScanDialog(main_window=None, parent=None)
        captured_path = None
        try:
            self.assertEqual(dlg.combo_color_mode.currentData(), "raw_camera")
            self.assertTrue(dlg.chk_crop.isChecked())
            dlg._last_raw_frame = frame
            with patch.object(
                CZURImageProcessor,
                "detect_object_or_hand",
                return_value=(False, "", "", 0.0),
            ):
                dlg._on_capture_clicked()

            self.assertEqual(len(dlg.captured_file_paths), 1)
            captured_path = dlg.captured_file_paths[0]
            saved = cv2.imread(captured_path)
            self.assertIsNotNone(saved)
            # Black scanner mat margins cropped down tightly
            self.assertLess(saved.shape[1], 1300)
            self.assertLess(saved.shape[0], 950)
            # Natural warm off-white paper color preserved (not bleached to pure white 255)
            center_bgr = saved[saved.shape[0] // 2, saved.shape[1] // 2]
            self.assertLess(int(center_bgr[0]), 230)
            self.assertGreater(int(center_bgr[2]), 210)
        finally:
            if captured_path and os.path.exists(captured_path):
                try:
                    os.remove(captured_path)
                except Exception:
                    pass
            dlg.close()


if __name__ == "__main__":
    unittest.main()
