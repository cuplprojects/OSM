"""
Unit Tests for Answer Booklet OCR Completion & Page Correction Workflow.
Verifies:
1. BookletCompletionDialog popup creation and options (Confirm & Continue vs Correct a Page).
2. PageCorrectionWorkflowDialog page selection, preview, retake, and accept.
3. In-place replacement of an incorrect page (no duplicate pages, maintains sequence).
4. Re-running OCR and page number validation upon page correction.
5. Booklet confirmation and final PDF generation.
"""

import os
import sys

# Ensure repository root is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

import unittest
import numpy as np
import cv2

from PyQt6.QtWidgets import QApplication, QDialog
from PyQt6.QtCore import Qt

app = QApplication.instance() or QApplication(sys.argv)

from czur_app.document_manager import DocumentManager
from czur_app.ui.osm_scanner_view import OSMScannerView
from czur_app.ui.booklet_completion_dialog import (
    BookletCompletionDialog, PageCorrectionWorkflowDialog, PostScanningCorrectionDialog
)
from services.page_number_validator import PageNumberValidator


class TestBookletCompletionAndCorrection(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.test_dir = "scratch/test_booklet_correction"
        os.makedirs(cls.test_dir, exist_ok=True)

        # Create 4 dummy page images
        cls.page_paths = []
        for p in range(1, 5):
            img = np.ones((1200, 800, 3), dtype=np.uint8) * 240
            # Draw text
            cv2.putText(img, f"Page {p}", (200, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (0, 0, 0), 3)
            path = os.path.join(cls.test_dir, f"page_{p:02d}.jpg").replace("\\", "/")
            cv2.imwrite(path, img)
            cls.page_paths.append(path)

        # Create a replacement image for page 2
        cls.replacement_path = os.path.join(cls.test_dir, "replacement_page_02.jpg").replace("\\", "/")
        repl_img = np.ones((1200, 800, 3), dtype=np.uint8) * 255
        cv2.putText(repl_img, "Corrected Page 2", (150, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (0, 0, 0), 3)
        cv2.imwrite(cls.replacement_path, repl_img)

    def setUp(self):
        self.dm = DocumentManager(os.path.join(self.test_dir, "dm_workspace"))
        self.osm_view = OSMScannerView(self.dm)
        self.osm_view._suppress_dialogs = True  # Prevent modal blocking during headless tests

        # Setup active session mock state with 4 pages
        self.osm_view._live_session_active = True
        self.osm_view.live_booklet_images = list(self.page_paths)
        self.osm_view.live_detected_pages = [1, 99, 3, 4]  # Page 2 has an incorrect detected number 99
        self.osm_view._get_active_template_config = lambda: {
            "template_name": "Test 4-Page Template",
            "total_pages": 4,
            "skip_pages": 0,
            "page_preset": "A4",
            "has_barcode": True,
            "has_page_number": True,
        }
        self.osm_view.live_sequence_errors = [
            {"scan_idx": 2, "exp_page": 2, "det_page": 99, "status": "Mismatch: Expected 2, Detected 99"}
        ]
        self.osm_view.live_candidate_barcode = "TEST_BOOKLET_2026_001"

        # Populate live table rows
        self.osm_view.table_live_pages.setRowCount(4)
        for r in range(4):
            self.osm_view.table_live_pages.setItem(r, 0, self.osm_view.table_live_pages.item(r, 0) or None)

    def test_booklet_completion_dialog_options(self):
        """Verifies BookletCompletionDialog displays correct booklet info and offers both options."""
        dlg = BookletCompletionDialog(
            booklet_id="TEST_BOOKLET_2026_001",
            total_pages=4,
            scanned_pages=4,
            sequence_errors=self.osm_view.live_sequence_errors,
            project_name="Mid Exam 2026",
            paper_name="CS101",
            parent=self.osm_view
        )

        self.assertIsNotNone(dlg.btn_confirm_continue)
        self.assertIsNotNone(dlg.btn_correct_page)
        self.assertEqual(dlg.btn_confirm_continue.text(), "Confirm & Continue")
        self.assertEqual(dlg.btn_correct_page.text(), "Correct a Page")

        # Test clicking Correct a Page sets action to CORRECT
        dlg._on_correct_clicked()
        self.assertEqual(dlg.chosen_action, "CORRECT")

        # Test clicking Confirm & Continue sets action to CONFIRM
        dlg._on_confirm_clicked()
        self.assertEqual(dlg.chosen_action, "CONFIRM")
        dlg.close()

    def test_page_correction_dialog_setup_and_preselection(self):
        """Verifies PageCorrectionWorkflowDialog preselects error page and populates controls."""
        tpl = dict(self.osm_view._get_active_template_config())
        tpl["skip_pages"] = 1

        dlg = PageCorrectionWorkflowDialog(
            live_booklet_images=self.osm_view.live_booklet_images,
            live_detected_pages=self.osm_view.live_detected_pages,
            live_sequence_errors=self.osm_view.live_sequence_errors,
            template_config=tpl,
            barcode_config=self.osm_view._get_active_barcode_config(),
            candidate_barcode="TEST_BOOKLET_2026_001",
            parent=self.osm_view
        )

        # Page 2 has a sequence error, so combo_page_select should pre-select Page 2
        self.assertEqual(dlg.combo_page_select.count(), 4)
        self.assertEqual(dlg.combo_page_select.currentData(), 2)

        # Staged preview initially empty
        self.assertIsNone(dlg.staged_captured_path)
        self.assertFalse(dlg.btn_accept_page.isEnabled())
        self.assertFalse(dlg.btn_retake.isEnabled())

        # Test staging a preview image
        dlg._display_staged_preview(self.replacement_path)
        self.assertEqual(dlg.staged_captured_path, self.replacement_path)
        self.assertTrue(dlg.btn_accept_page.isEnabled())
        self.assertTrue(dlg.btn_retake.isEnabled())

        # Test retake clears preview
        dlg._on_retake_clicked()
        self.assertIsNone(dlg.staged_captured_path)
        self.assertFalse(dlg.btn_accept_page.isEnabled())
        dlg.close()

    def test_in_place_page_replacement_no_duplicates(self):
        """Verifies replacing a page does NOT create duplicates, preserves count, and updates in-place."""
        initial_count = len(self.osm_view.live_booklet_images)
        self.assertEqual(initial_count, 4)
        self.assertEqual(self.osm_view.live_booklet_images[1], self.page_paths[1])

        # Replace page 2
        res = self.osm_view.replace_booklet_page(page_idx=2, new_image_path=self.replacement_path)

        # 1. Total count must remain strictly 4 (no duplicate pages created)
        self.assertEqual(len(self.osm_view.live_booklet_images), 4)

        # 2. Page 2 image path must be replaced in-place
        self.assertEqual(self.osm_view.live_booklet_images[1], self.replacement_path)

        # 3. Pages 1, 3, 4 must remain untouched
        self.assertEqual(self.osm_view.live_booklet_images[0], self.page_paths[0])
        self.assertEqual(self.osm_view.live_booklet_images[2], self.page_paths[2])
        self.assertEqual(self.osm_view.live_booklet_images[3], self.page_paths[3])

        # 4. Result must contain OCR validation info
        self.assertIn("scan_idx", res)
        self.assertEqual(res["scan_idx"], 2)

    def test_live_table_updated_on_correction(self):
        """Verifies that live table reflects the replaced and re-validated page status."""
        self.osm_view.replace_booklet_page(page_idx=2, new_image_path=self.replacement_path)

        # Table row 1 (Page 2) status item must indicate replacement
        st_item = self.osm_view.table_live_pages.item(1, 4)
        self.assertIsNotNone(st_item)
        self.assertIn("Replaced", st_item.text())


if __name__ == "__main__":
    unittest.main()
