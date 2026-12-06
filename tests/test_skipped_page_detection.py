import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PyQt6.QtWidgets import QApplication

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

app = QApplication.instance() or QApplication(sys.argv)

from czur_app.document_manager import DocumentManager
from czur_app.ui.osm_scanner_view import OSMScannerView
from services.page_number_validator import PageNumberValidator


class TestSkippedPageDetection(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.dm = DocumentManager(os.path.join(self.tmp_dir.name, "dm"))
        self.img_paths = []
        for idx in range(1, 6):
            img = np.full((600, 450, 3), 245, dtype=np.uint8)
            cv2.putText(img, f"PAGE {idx}", (80, 220 + idx * 12), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (20, 20, 20), 3)
            p = os.path.join(self.tmp_dir.name, f"scan_{idx}_left.jpg").replace("\\", "/")
            cv2.imwrite(p, img)
            self.img_paths.append(p)
        self.right_img = os.path.join(self.tmp_dir.name, "scan_6_right.jpg").replace("\\", "/")
        r_img = np.full((600, 450, 3), 245, dtype=np.uint8)
        cv2.putText(r_img, "PAGE 6", (80, 290), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (20, 20, 20), 3)
        cv2.imwrite(self.right_img, r_img)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_validator_flags_single_and_multi_page_skips(self):
        tpl = {"total_pages": 32, "skip_pages": 1, "has_page_number": 1, "page_no_position": "100,100,120,80"}
        with patch.object(
            PageNumberValidator,
            "read_page_number_from_image",
            return_value={"page_number": 5, "raw_text": "5", "confidence": 0.96, "success": True, "zone": "tpl_1"},
        ):
            res = PageNumberValidator.validate_page_sequence_on_scan(
                self.img_paths[3],
                scan_idx=4,  # exp = 3, det = 5 -> skipped 3, 4
                template_config=tpl,
                previous_detected_pages=[1, 2],
            )
        self.assertFalse(res["is_seq_valid"])
        self.assertEqual(res["seq_error_type"], "JUMP")
        self.assertIn("Missing Pages 3-4", res["status"])

    def test_validator_catches_skip_even_when_prior_duplicate_shifts_expected_page(self):
        tpl = {"total_pages": 32, "skip_pages": 1, "has_page_number": 1, "page_no_position": "100,100,120,80"}
        with patch.object(
            PageNumberValidator,
            "read_page_number_from_image",
            return_value={"page_number": 4, "raw_text": "4", "confidence": 0.97, "success": True, "zone": "tpl_1"},
        ):
            # Previous duplicate [1, 2, 2] pushes scan_idx=5 expected_page to 4,
            # yet Page 3 was never scanned -> must detect JUMP!
            res = PageNumberValidator.validate_page_sequence_on_scan(
                self.img_paths[4],
                scan_idx=5,
                template_config=tpl,
                previous_detected_pages=[1, 2, 2],
            )
        self.assertFalse(res["is_seq_valid"])
        self.assertEqual(res["seq_error_type"], "JUMP")
        self.assertIn("Missing Page 3", res["status"])

    def test_validator_uses_right_roi_for_right_spread_half(self):
        tpl = {
            "total_pages": 32,
            "skip_pages": 0,
            "has_page_number": 1,
            "page_no_position": "10,10,80,40",
            "right_page_no_position": "350,520,80,50",
        }
        seen_rois = []

        def fake_ocr(_img, page_no_position=None, expected_page=None, template_config=None):
            seen_rois.append(page_no_position)
            return {"page_number": 6, "raw_text": "6", "confidence": 0.98, "success": True, "zone": "tpl_1"}

        with patch.object(PageNumberValidator, "read_page_number_from_image", side_effect=fake_ocr):
            PageNumberValidator.validate_page_sequence_on_scan(
                self.right_img,
                scan_idx=6,
                template_config=tpl,
                previous_detected_pages=[1, 2, 3, 4, 5],
            )
        self.assertEqual(seen_rois, ["350,520,80,50"])

    def test_live_analysis_and_batch_prioritize_skipped_page_jump_alert(self):
        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            osm.live_booklet_images = list(self.img_paths)
            osm.live_detected_pages = [None, 1, 2, 2, None]
            osm.live_sequence_errors = []
            osm.table_live_pages.setRowCount(5)

            # Live worker returned OK because expected_page==4 after earlier duplicate,
            # but _on_live_page_analyzed must still catch skipped Page 3 against live_detected_pages!
            evt = {
                "row": 4,
                "scan_idx": 5,
                "det_page": 4,
                "exp_page": 4,
                "raw_text": "4",
                "conf": 0.97,
                "status": "✔ Page 4 (In Sequence)",
                "is_seq_valid": True,
                "seq_error_type": None,
                "total_exp": 32,
                "image_path": self.img_paths[4],
            }
            osm._on_live_page_analyzed(evt)
            self.assertFalse(evt["is_seq_valid"])
            self.assertEqual(evt["seq_error_type"], "JUMP")
            self.assertIn("Missing Page 3", evt["status"])

            # Reset live_detected_pages without duplicates so batch JUMP priority is isolated cleanly:
            # Spread batch has Left UNDETECTED (row 3) and Right JUMP (row 4 -> Page 5, skipping 3-4)
            osm.live_detected_pages = [None, 1, 2, None, 5]
            for idx_img, im_p in enumerate(self.img_paths):
                im = np.full((600, 450, 3), 245, dtype=np.uint8)
                cv2.rectangle(im, (30 + idx_img * 45, 80 + idx_img * 40), (220 + idx_img * 45, 280 + idx_img * 40), (20, 20, 20), -1)
                cv2.imwrite(im_p, im)
            osm._live_dup_fingerprints.clear()

            emitted = []
            osm.live_session_page_analyzed.connect(lambda d: emitted.append(d))
            osm._pending_live_batches = {
                "jump_batch": {
                    "expected": 2,
                    "completed": 0,
                    "rows": [3, 4],
                    "results": [],
                    "suppress_popup": False,
                    "force_link_pairs": [],
                }
            }
            osm._record_live_batch_completion("jump_batch", {
                "row": 3, "scan_idx": 4, "det_page": None, "exp_page": 3,
                "raw_text": "", "conf": 0.0, "status": "⚠ Page Undetected",
                "is_seq_valid": False, "seq_error_type": "UNDETECTED",
                "total_exp": 32, "image_path": self.img_paths[3],
            })
            osm._record_live_batch_completion("jump_batch", {
                "row": 4, "scan_idx": 5, "det_page": 5, "exp_page": 4,
                "raw_text": "5", "conf": 0.98, "status": "✖ Sequence Jump: Missing Pages 3-4 (Detected Page 5)",
                "is_seq_valid": False, "seq_error_type": "JUMP",
                "total_exp": 32, "image_path": self.img_paths[4],
            })
            merged = emitted[-1]
            self.assertEqual(merged["seq_error_type"], "JUMP")
            self.assertTrue(merged["force_popup"])

            # Two-page single-click spread: Right half (Scan #17, Page 15) finishes BEFORE
            # Left half (Scan #16, Page 14, currently None in live_detected_pages) -> NO false JUMP!
            spread_imgs = list(self.img_paths[:3]) + [self.img_paths[3], self.right_img]
            osm.live_booklet_images = spread_imgs
            osm.live_detected_pages = [None, 12, 13, None, None]  # row 3 (Page 14) still pending
            osm.table_live_pages.setRowCount(5)

            with patch.object(
                PageNumberValidator,
                "read_page_number_from_image",
                return_value={"page_number": 15, "raw_text": "15", "confidence": 0.98, "success": True, "zone": "tpl_1"},
            ):
                val_res = PageNumberValidator.validate_page_sequence_on_scan(
                    self.right_img,
                    scan_idx=17,
                    template_config={"total_pages": 32, "skip_pages": 2, "has_page_number": 1, "page_no_position": "10,10,80,40"},
                    previous_detected_pages=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, None],
                )
            self.assertTrue(val_res["is_seq_valid"])
            self.assertIsNone(val_res["seq_error_type"])

            r_evt = {
                "row": 4,
                "scan_idx": 5,
                "det_page": 15,
                "exp_page": 15,
                "raw_text": "15",
                "conf": 0.98,
                "status": "✔ Page 15 (In Sequence)",
                "is_seq_valid": True,
                "seq_error_type": None,
                "total_exp": 32,
                "image_path": self.right_img,
            }
            osm._on_live_page_analyzed(r_evt)
            self.assertTrue(r_evt["is_seq_valid"])
            self.assertIsNone(r_evt["seq_error_type"])
        finally:
            osm.close()

    def test_skipped_spread_shows_both_pages_and_discards_both_12_and_13(self):
        from PyQt6.QtWidgets import QDialog
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        # Pages 1..9 already scanned; user skips 10 & 11 and scans spread (12, 13) in one click
        p12_path = os.path.join(self.tmp_dir.name, "spread_p12_13_left.jpg").replace("\\", "/")
        p13_path = os.path.join(self.tmp_dir.name, "spread_p12_13_right.jpg").replace("\\", "/")
        for p, txt in ((p12_path, "PAGE 12"), (p13_path, "PAGE 13")):
            im = np.full((600, 450, 3), 245, dtype=np.uint8)
            cv2.putText(im, txt, (70, 300), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (20, 20, 20), 3)
            cv2.imwrite(p, im)

        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            prior_imgs = []
            for k in range(1, 12):
                kp = os.path.join(self.tmp_dir.name, f"prior_{k}.jpg").replace("\\", "/")
                im = np.full((600, 450, 3), 245, dtype=np.uint8)
                cv2.rectangle(im, (20 + (k % 5) * 40, 60 + k * 25), (120 + (k % 5) * 40, 180 + k * 25), (30, 30, 30), -1)
                cv2.imwrite(kp, im)
                prior_imgs.append(kp)

            osm.live_booklet_images = list(prior_imgs) + [p12_path, p13_path]  # 11 priors -> #12 & #13 are scans 12, 13
            osm.live_detected_pages = [None, None, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13]
            osm.table_live_pages.setRowCount(len(osm.live_booklet_images))
            osm._live_path_meta = {
                p12_path: {"page_side": "left", "spread_stem": "spread_p12_13"},
                p13_path: {"page_side": "right", "spread_stem": "spread_p12_13"},
            }
            osm._live_spread_groups = {
                p12_path: [p12_path, p13_path],
                p13_path: [p12_path, p13_path],
            }

            emitted = []
            osm.live_session_page_analyzed.connect(lambda d: emitted.append(d))
            osm._pending_live_batches = {
                "skip_10_11": {
                    "expected": 2,
                    "completed": 0,
                    "rows": [11, 12],
                    "results": [],
                    "suppress_popup": False,
                    "force_link_pairs": [],
                }
            }
            osm._record_live_batch_completion("skip_10_11", {
                "row": 11, "scan_idx": 12, "det_page": 12, "exp_page": 10,
                "raw_text": "12", "conf": 0.98,
                "status": "✖ Sequence Jump: Missing Pages 10-11 (Detected Page 12)",
                "is_seq_valid": False, "seq_error_type": "JUMP",
                "total_exp": 32, "image_path": p12_path,
            })
            osm._record_live_batch_completion("skip_10_11", {
                "row": 12, "scan_idx": 13, "det_page": 13, "exp_page": 11,
                "raw_text": "13", "conf": 0.98,
                "status": "✖ Sequence Jump: Missing Pages 11-12 (Detected Page 13)",
                "is_seq_valid": False, "seq_error_type": "JUMP",
                "total_exp": 32, "image_path": p13_path,
            })

            merged = emitted[-1]
            self.assertEqual(merged["seq_error_type"], "JUMP")
            self.assertIn("Missing Pages 10-11", merged["status"])
            self.assertIn("Detected Pages 12 & 13", merged["status"])
            self.assertEqual(len(merged.get("spread_batch_items", [])), 2)
            self.assertEqual([x["scan_idx"] for x in merged["spread_batch_items"]], [12, 13])

            dlg = SequenceCorrectionDialog(
                image_path=merged["image_path"],
                scan_idx=merged["scan_idx"],
                total_exp=32,
                expected_page=merged["exp_page"],
                detected_page=merged["det_page"],
                raw_text=merged["raw_text"],
                confidence=merged["conf"],
                status=merged["status"],
                seq_error_type=merged["seq_error_type"],
                spread_batch_items=merged["spread_batch_items"],
            )
            try:
                self.assertTrue(dlg.is_multi_page_comparison)
                self.assertFalse(dlg.is_duplicate_comparison)
                self.assertEqual(dlg.view_stack.currentIndex(), 1)
                self.assertEqual(dlg.get_discard_spread_indices(), [13, 12])
                self.assertIn("2 Pages Side-by-Side", dlg.lbl_view_title.text())
                with patch.object(dlg, "_confirm_discard_dialog", return_value=True) as mock_confirm:
                    dlg._on_rescan_page()
                self.assertIn("Discard both pages", mock_confirm.call_args.kwargs["headline"])
                self.assertEqual(dlg.result_action, "RESCAN")
            finally:
                dlg.close()

            # Applying DISCARD / RESCAN in OSMScannerView removes BOTH Page 12 (#12) and Page 13 (#13)
            osm._suppress_dialogs = False
            osm.isVisible = lambda: True

            def exec_discard_both(dlg_self):
                self.assertEqual(dlg_self.get_discard_spread_indices(), [13, 12])
                dlg_self.result_action = "DISCARD"
                return QDialog.DialogCode.Accepted

            with patch.object(SequenceCorrectionDialog, "exec", exec_discard_both):
                osm.show_sequence_correction_dialog(merged, parent=osm)

            self.assertEqual(len(osm.live_booklet_images), 11)
            self.assertNotIn(p12_path, osm.live_booklet_images)
            self.assertNotIn(p13_path, osm.live_booklet_images)
        finally:
            osm.close()


if __name__ == "__main__":
    unittest.main()
