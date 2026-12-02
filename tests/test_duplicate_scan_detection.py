import os
import sys
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

app = QApplication.instance() or QApplication(sys.argv)

from czur_app.czur_image_processor import CZURImageProcessor
from czur_app.document_manager import DocumentManager
from czur_app.ui.main_window import MainWindow
from czur_app.ui.osm_scanner_view import OSMScannerView
from services.page_number_validator import PageNumberValidator


def _make_page_image(label: str, seed_offset: int = 0) -> np.ndarray:
    img = np.full((900, 700, 3), 245, dtype=np.uint8)
    for y in range(120, 820, 45):
        cv2.line(img, (60, y + seed_offset), (640, y + seed_offset), (180, 180, 210), 2)
    cv2.putText(img, label, (180, 260 + seed_offset), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (20, 20, 20), 4)
    return img


class TestDuplicateScanDetection(unittest.TestCase):
    def setUp(self):
        self.test_dir = "scratch/test_duplicate_scan"
        os.makedirs(self.test_dir, exist_ok=True)
        self.dm = DocumentManager(os.path.join(self.test_dir, "dm"))

    def test_frame_fingerprint_catches_identical_page_and_allows_different_page(self):
        p1 = _make_page_image("Page 1 Content", seed_offset=0)
        p1_noise = np.clip(p1.astype(np.int16) + 4, 0, 255).astype(np.uint8)
        p2 = _make_page_image("Page 2 Different Writing", seed_offset=20)
        cv2.rectangle(p2, (120, 350), (540, 620), (30, 30, 30), 4)

        fp1 = CZURImageProcessor.compute_frame_fingerprint(p1)
        self.assertIsNotNone(fp1)

        is_dup_same, ratio_same = CZURImageProcessor.is_duplicate_scan_frame(p1, fp1)
        self.assertTrue(is_dup_same)
        self.assertLess(ratio_same, 0.02)

        is_dup_flicker, _ = CZURImageProcessor.is_duplicate_scan_frame(p1_noise, fp1)
        self.assertTrue(is_dup_flicker)

        is_dup_diff, ratio_diff = CZURImageProcessor.is_duplicate_scan_frame(p2, fp1)
        self.assertFalse(is_dup_diff)
        self.assertGreaterEqual(ratio_diff, 0.02)

    def test_main_window_trigger_capture_opens_correction_dialog_on_duplicate_scan(self):
        from PyQt6.QtWidgets import QDialog
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        win = MainWindow()
        try:
            win.doc_manager = self.dm
            win.block_low_light = False
            win.play_beep_enabled = False
            win.has_active_camera = lambda: True

            page_img = _make_page_image("Page 1 Sheet", seed_offset=0)
            win.last_frame_raw = page_img.copy()

            opened_dialogs = []

            def fake_exec(dlg_self):
                opened_dialogs.append((dlg_self.seq_error_type, dlg_self.status_msg))
                dlg_self.result_action = "DISCARD"
                return QDialog.DialogCode.Accepted

            with patch.object(CZURImageProcessor, "detect_object_or_hand", return_value=(False, "none", "Clear", 0)), \
                 patch.object(QMessageBox, "warning") as mock_warn, \
                 patch.object(SequenceCorrectionDialog, "exec", fake_exec):
                # 1st scan succeeds
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(win.doc_manager.pages), 1)
                self.assertEqual(mock_warn.call_count, 0)
                self.assertEqual(len(opened_dialogs), 0)

                # 2nd scan of same untouched page must open SequenceCorrectionDialog (not QMessageBox)
                win.trigger_capture(show_popup=True)
                self.assertEqual(mock_warn.call_count, 0)
                self.assertEqual(len(opened_dialogs), 1)
                self.assertEqual(opened_dialogs[0][0], "DUPLICATE")
                self.assertIn("Same page scanned twice", opened_dialogs[0][1])
                # Choosing DISCARD in the correction dialog removes the duplicate page
                self.assertEqual(len(win.doc_manager.pages), 1)

                # After discard cleared fingerprint, scanning again works cleanly
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(win.doc_manager.pages), 2)
        finally:
            win.close()

    def test_live_session_visual_duplicate_emits_duplicate_even_when_ocr_off(self):
        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            osm._live_session_active = True
            osm.validate_active_configuration = lambda: (True, "")
            osm._get_active_template_config = lambda: {"total_pages": 4, "skip_pages": 1, "has_barcode": False}
            osm._get_ocr_validation_mode = lambda: "off"
            osm._append_page_to_live_pdf = lambda *args, **kwargs: None

            events = []
            osm.live_session_page_analyzed.connect(lambda d: events.append(d))

            img_path = os.path.join(self.test_dir, "dup_live.jpg").replace("\\", "/")
            cv2.imwrite(img_path, _make_page_image("Cover Page", 0))

            osm.on_live_scan_page_added(img_path, is_visual_duplicate=True)
            self.assertEqual(len(events), 1)
            self.assertFalse(events[0]["is_seq_valid"])
            self.assertEqual(events[0]["seq_error_type"], "DUPLICATE")
            self.assertTrue(events[0]["force_popup"])
        finally:
            osm.close()

    def test_live_worker_race_and_spread_duplicate_detection(self):
        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            osm.live_detected_pages = [1]
            osm.live_sequence_errors = []
            osm.table_live_pages.setRowCount(2)

            # Simulate worker #2 finishing after worker #1 appended Page 1, even though worker #2 ran before Page 1 finished
            data = {
                "row": 1,
                "scan_idx": 2,
                "det_page": 1,
                "exp_page": 2,
                "raw_text": "1",
                "conf": 0.95,
                "status": "✖ Sequence Mismatch: Expected Page 2, got Page 1",
                "is_seq_valid": False,
                "seq_error_type": "MISMATCH",
                "details": "",
                "is_skipped": False,
                "candidate_bc": None,
                "total_exp": 4,
                "image_path": "dummy.jpg",
            }
            osm._on_live_page_analyzed(data)
            self.assertEqual(data["seq_error_type"], "DUPLICATE")
            self.assertIn("Duplicate Page 1", data["status"])

            # Verify Book Mode facing spread checks previous_detected_pages
            spread_img = np.full((800, 1200, 3), 245, dtype=np.uint8)
            tpl = {"total_pages": 8, "skip_pages": 0, "has_page_number": True, "pages_per_image": 2}
            with patch.object(PageNumberValidator, "read_page_number_from_image", return_value={"page_number": 2, "raw_text": "2", "confidence": 0.9}), \
                 patch.object(PageNumberValidator, "detect_spread_page_numbers", return_value={"success": True, "left_page": 1, "right_page": 2, "raw_text": "1 | 2", "confidence": 0.9}):
                res = PageNumberValidator.validate_page_sequence_on_scan(
                    spread_img,
                    scan_idx=1,
                    template_config=tpl,
                    previous_detected_pages=[1, 2],
                )
                self.assertFalse(res["is_seq_valid"])
                self.assertEqual(res["seq_error_type"], "DUPLICATE")
        finally:
            osm.close()


if __name__ == "__main__":
    unittest.main()
