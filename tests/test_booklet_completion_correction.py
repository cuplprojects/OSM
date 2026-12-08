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

        self.assertEqual(dlg.windowTitle(), "Booklet Completed")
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

    def test_browse_image_option_removed_from_correction_dialogs(self):
        """Verifies Browse Image button is absent from both PostScanningCorrectionDialog and SidebarRescanDialog."""
        from PyQt6.QtWidgets import QPushButton
        from czur_app.ui.main_window import SidebarRescanDialog

        dlg = PostScanningCorrectionDialog(
            live_booklet_images=self.osm_view.live_booklet_images,
            live_detected_pages=self.osm_view.live_detected_pages,
            live_sequence_errors=self.osm_view.live_sequence_errors,
            template_config=self.osm_view._get_active_template_config(),
            barcode_config={},
            candidate_barcode="TEST_NO_BROWSE",
            parent=self.osm_view,
        )
        try:
            self.assertFalse(hasattr(dlg, "btn_browse"))
            btn_texts = [b.text() for b in dlg.findChildren(QPushButton)]
            self.assertFalse(any("browse image" in t.lower() for t in btn_texts))
        finally:
            dlg.close()

        rescan_dlg = SidebarRescanDialog(main_window=None, page_num=2, parent=self.osm_view)
        try:
            self.assertFalse(hasattr(rescan_dlg, "btn_browse"))
            btn_texts_r = [b.text() for b in rescan_dlg.findChildren(QPushButton)]
            self.assertFalse(any("browse image" in t.lower() for t in btn_texts_r))
        finally:
            rescan_dlg.close()

    def test_completion_shows_booklet_completed_prompt_and_confirms(self):
        """Verifies _show_booklet_ocr_completion_dialog prompts BookletCompletionDialog first."""
        from unittest.mock import patch, MagicMock

        self.osm_view._suppress_dialogs = False
        self.osm_view.isVisible = lambda: True
        self.osm_view._compile_live_booklet = MagicMock()

        with patch("czur_app.ui.booklet_completion_dialog.BookletCompletionDialog") as mock_comp_cls:
            inst = MagicMock()
            inst.exec.return_value = QDialog.DialogCode.Accepted
            inst.chosen_action = "CONFIRM"
            mock_comp_cls.return_value = inst

            self.osm_view._show_booklet_ocr_completion_dialog()

            mock_comp_cls.assert_called_once()
            inst.exec.assert_called_once()
            self.osm_view._compile_live_booklet.assert_called_once_with(auto_finalize=True)

    def test_post_scanning_dialog_right_click_delete_image_emits_and_updates(self):
        """Verifies right-click context menu & delete_page_at remove an image from PostScanningCorrectionDialog."""
        from unittest.mock import patch
        from PyQt6.QtWidgets import QMenu

        dlg = PostScanningCorrectionDialog(
            live_booklet_images=list(self.osm_view.live_booklet_images),
            live_detected_pages=list(self.osm_view.live_detected_pages),
            live_sequence_errors=list(self.osm_view.live_sequence_errors),
            template_config=self.osm_view._get_active_template_config(),
            barcode_config={},
            candidate_barcode="TEST_DEL",
            parent=self.osm_view,
        )
        try:
            self.assertEqual(dlg.table_pages.contextMenuPolicy(), Qt.ContextMenuPolicy.CustomContextMenu)
            self.assertEqual(dlg.canvas_current.contextMenuPolicy(), Qt.ContextMenuPolicy.CustomContextMenu)

            captured_actions = []

            def fake_exec(menu_self, _pos):
                captured_actions.append([a.text() for a in menu_self.actions() if a.text()])
                return None

            rect_row1 = dlg.table_pages.visualRect(dlg.table_pages.model().index(1, 0))
            with patch.object(QMenu, "exec", fake_exec):
                dlg._on_table_context_menu(rect_row1.center())
            self.assertTrue(any("Delete Image" in t for t in captured_actions[-1]))

            deleted_signals = []
            dlg.page_deleted.connect(lambda idx: deleted_signals.append(idx))
            ok = dlg.delete_page_at(2, confirm=False)
            self.assertTrue(ok)
            self.assertEqual(deleted_signals, [2])
            self.assertEqual(len(dlg.live_booklet_images), 3)
            self.assertEqual(dlg.table_pages.rowCount(), 3)
        finally:
            dlg.close()

    def test_page_correction_dialog_setup_and_preselection(self):
        """Verifies no page is selected by default, single preview shows on click, and live controls show on Retake."""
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
        dlg.show()

        # Default: no page selected & right panel hidden
        self.assertEqual(dlg.combo_page_select.count(), 4)
        self.assertEqual(dlg.table_pages.currentRow(), -1)
        self.assertFalse(dlg.right_widget.isVisible())

        # Selecting Page 2 shows single-page preview only (no live camera until Retake clicked)
        dlg.combo_page_select.setCurrentIndex(1)
        self.assertEqual(dlg.combo_page_select.currentData(), 2)
        self.assertTrue(dlg.right_widget.isVisible())
        self.assertTrue(dlg.box_current_image.isVisible())
        self.assertFalse(dlg.box_staged_image.isVisible())
        self.assertTrue(dlg.btn_start_retake.isVisible())

        # Clicking Retake opens live feed & capture controls
        dlg._enter_live_retake_mode()
        self.assertTrue(dlg.box_staged_image.isVisible())
        self.assertTrue(dlg.btn_recapture.isVisible())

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

    def test_auto_rotate_for_template_and_recapture_helper(self):
        """Verifies CZURImageProcessor.auto_rotate_for_template and capture_frame_for_correction with auto_rotate enabled."""
        from types import SimpleNamespace
        from czur_app.czur_image_processor import CZURImageProcessor
        from czur_app.ui.main_window import MainWindow

        img = np.ones((800, 600, 3), dtype=np.uint8) * 245
        tpl = {"template_name": "T", "has_barcode": True, "barcode_position": "top-right"}
        rotated = CZURImageProcessor.auto_rotate_for_template(img, tpl, target_page_num=2)
        self.assertIsNotNone(rotated)
        self.assertEqual(rotated.shape[2], 3)

        # Call MainWindow.capture_frame_for_correction via a lightweight dummy self
        dummy_win = SimpleNamespace(
            has_active_camera=lambda: True,
            last_frame_raw=img,
            osm_view=self.osm_view,
            auto_rotate_template=True,
            doc_manager=self.dm,
            default_color_mode="color_enhanced",
            scan_orientation="auto",
            play_scan_beep=lambda: None,
            open_sidebar=lambda: None,
        )
        proc_path, raw_out, status = MainWindow.capture_frame_for_correction(dummy_win, target_page_num=2)
        self.assertEqual(status, "OK")
        self.assertIsNotNone(proc_path)
        self.assertTrue(os.path.exists(proc_path))
        self.assertIsNotNone(raw_out)

    def test_book_mode_recapture_splits_right_half_and_preserves_side(self):
        """Verifies Book Mode recapture splits landscape spread into Left or Right half matching _right.jpg."""
        from types import SimpleNamespace
        from czur_app.ui.main_window import MainWindow

        # Create synthetic 1600x900 2-page spread: left half white, right half has dark content box
        spread = np.full((900, 1600, 3), 245, dtype=np.uint8)
        cv2.putText(spread, "LEFT", (250, 450), cv2.FONT_HERSHEY_SIMPLEX, 3.0, (180, 180, 180), 4)
        cv2.rectangle(spread, (900, 120), (1500, 800), (20, 20, 20), 4)
        cv2.putText(spread, "RIGHT PAGE 1", (960, 450), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (10, 10, 10), 4)

        right_file = os.path.join(self.test_dir, "proc_20261202_121548_994_right.jpg").replace("\\", "/")
        cv2.imwrite(right_file, spread[:, 800:])

        dlg = PostScanningCorrectionDialog(
            live_booklet_images=[self.page_paths[0], right_file],
            live_detected_pages=[None, 3],
            live_sequence_errors=[{"scan_idx": 2, "exp_page": 1, "det_page": 3, "status": "Mismatch"}],
            template_config={"skip_pages": 1, "total_pages": 4, "pages_per_image": 2, "page_layout": "facing_spread"},
            barcode_config={},
            candidate_barcode="BOOKLET_TEST",
            parent=self.osm_view,
        )
        self.assertEqual(dlg._get_effective_recapture_side(2), "right")
        dlg.close()

        dummy_win = SimpleNamespace(
            has_active_camera=lambda: True,
            last_frame_raw=spread,
            osm_view=self.osm_view,
            auto_rotate_template=False,
            doc_manager=self.dm,
            default_color_mode="color_enhanced",
            scan_orientation="auto",
            combo_scan_mode=SimpleNamespace(currentData=lambda: "book"),
            play_scan_beep=lambda: None,
            open_sidebar=lambda: None,
        )
        proc_path, raw_out, status = MainWindow.capture_frame_for_correction(
            dummy_win, target_page_num=2, target_side="right"
        )
        self.assertEqual(status, "OK")
        self.assertIsNotNone(raw_out)
        self.assertEqual(raw_out.shape[1], 800)  # Split strictly to right half width (1600 // 2)
        self.assertIn("_right_", proc_path)

    def test_boxed_page_number_one_detected_accurately(self):
        """Verifies boxed '[ 1 ]' page number inside horizontal lines is read as 1 (not None or 3)."""
        img = np.full((1080, 760, 3), 248, dtype=np.uint8)
        for y in range(100, 1020, 36):
            cv2.line(img, (30, y), (730, y), (190, 170, 140), 1)
        cv2.rectangle(img, (362, 1002), (398, 1028), (20, 20, 20), 2)
        cv2.putText(img, "1", (373, 1022), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (15, 15, 15), 2)

        res = PageNumberValidator.read_page_number_from_image(img, expected_page=None)
        self.assertTrue(res["success"])
        self.assertEqual(res["page_number"], 1)

    def test_cover_skip_keeps_live_detected_pages_index_aligned(self):
        """
        Regression test: Skipped cover pages (Scan #1, #2) must NOT shift subsequent detected
        page numbers (Page 1, 2, 3) into wrong scan slots in PostScanningCorrectionDialog.
        """
        self.osm_view._reset_live_booklet(keep_session_active=True)
        self.osm_view._live_session_active = True
        self.osm_view.validate_active_configuration = lambda: (True, "")
        self.osm_view._get_active_template_config = lambda: {
            "template_name": "Cover 2 + 3 Pages",
            "total_pages": 5,
            "skip_pages": 2,
            "has_barcode": False,
            "has_page_number": True,
        }
        self.osm_view._append_page_to_live_pdf = lambda *args, **kwargs: None

        # Simulate 5 scans added (2 covers + pages 1, 2, 3)
        paths = [self.page_paths[0], self.page_paths[1], self.page_paths[2], self.page_paths[3], self.replacement_path]
        for idx, p in enumerate(paths):
            self.osm_view.live_booklet_images.append(p)
            self.osm_view.live_detected_pages.append(None)
            self.osm_view.table_live_pages.insertRow(idx)

        # Simulated OCR results arriving (2 skipped covers + valid pages 1, 2, 3)
        self.osm_view._on_live_page_analyzed({"row": 0, "scan_idx": 1, "det_page": None, "exp_page": None, "raw_text": "[Cover Page 1]", "conf": 1.0, "status": "COVER_PAGE", "is_seq_valid": True, "seq_error_type": None, "is_skipped": True, "total_exp": 5, "image_path": paths[0]})
        self.osm_view._on_live_page_analyzed({"row": 1, "scan_idx": 2, "det_page": None, "exp_page": None, "raw_text": "[Cover Page 2]", "conf": 1.0, "status": "COVER_PAGE", "is_seq_valid": True, "seq_error_type": None, "is_skipped": True, "total_exp": 5, "image_path": paths[1]})
        self.osm_view._on_live_page_analyzed({"row": 2, "scan_idx": 3, "det_page": 1, "exp_page": 1, "raw_text": "1", "conf": 0.99, "status": "OK", "is_seq_valid": True, "seq_error_type": None, "is_skipped": False, "total_exp": 5, "image_path": paths[2]})
        self.osm_view._on_live_page_analyzed({"row": 3, "scan_idx": 4, "det_page": 2, "exp_page": 2, "raw_text": "2", "conf": 0.99, "status": "OK", "is_seq_valid": True, "seq_error_type": None, "is_skipped": False, "total_exp": 5, "image_path": paths[3]})
        self.osm_view._on_live_page_analyzed({"row": 4, "scan_idx": 5, "det_page": 3, "exp_page": 3, "raw_text": "3", "conf": 0.99, "status": "OK", "is_seq_valid": True, "seq_error_type": None, "is_skipped": False, "total_exp": 5, "image_path": paths[4]})

        self.assertEqual(self.osm_view.live_detected_pages, [None, None, 1, 2, 3])

        dlg = PostScanningCorrectionDialog(
            live_booklet_images=self.osm_view.live_booklet_images,
            live_detected_pages=self.osm_view.live_detected_pages,
            live_sequence_errors=self.osm_view.live_sequence_errors,
            template_config={"skip_pages": 2, "total_pages": 5},
            barcode_config={},
            candidate_barcode="TEST_ALIGN",
            parent=self.osm_view,
        )
        try:
            cats = [r["category"] for r in dlg.page_records]
            dets = [r["detected_page"] for r in dlg.page_records]
            self.assertEqual(cats, ["VALID", "VALID", "VALID", "VALID", "VALID"])
            self.assertEqual(dets, [None, None, 1, 2, 3])
        finally:
            dlg.close()

    def test_gallery_and_sidebar_cleared_when_booklet_pdf_created(self):
        """Verifies finalizing a booklet PDF clears doc_manager.pages, gallery, sidebar list, and renders StyledInfoDialog cleanly."""
        from czur_app.ui.main_window import MainWindow
        from czur_app.ui.osm_scanner_view import StyledInfoDialog

        win = MainWindow()
        try:
            win.doc_manager = self.dm
            win.osm_view.doc_manager = self.dm
            win.gallery_view.doc_manager = self.dm
            win.osm_view._suppress_dialogs = True
            win.osm_view._live_session_active = True
            win.osm_view._live_session_pdf_path = os.path.join(self.test_dir, "draft_clear_test.pdf").replace("\\", "/")
            win.osm_view._live_session_pdf_dir = self.test_dir
            win.osm_view.validate_active_configuration = lambda: (True, "")
            win.osm_view._get_active_template_config = lambda: {
                "template_name": "Clear Test",
                "total_pages": 2,
                "skip_pages": 0,
                "has_barcode": False,
                "has_page_number": False,
            }
            win.osm_view._get_ocr_validation_mode = lambda: "off"
            win.osm_view._append_page_to_live_pdf = lambda *args, **kwargs: None

            # Add 2 scanned pages into doc_manager + sidebar + gallery + live booklet
            img = np.full((600, 400, 3), 245, dtype=np.uint8)
            pages = win.doc_manager.add_scanned_image(img.copy(), auto_deskew=False, auto_crop=False)
            pages += win.doc_manager.add_scanned_image(img.copy(), auto_deskew=False, auto_crop=False)
            for p in pages:
                win.osm_view.on_live_scan_page_added(p.processed_path or p.raw_path)
            win.gallery_view.refresh_gallery()
            win.refresh_sidebar_pages()
            win._last_scanned_frame_fingerprint = np.zeros((240, 320), dtype=np.uint8)

            self.assertEqual(len(win.doc_manager.pages), 2)
            self.assertEqual(win.sidebar_page_list.count(), 2)
            self.assertEqual(win.gallery_view.thumb_list.count(), 2)

            # Finalize booklet PDF
            win.osm_view._compile_live_booklet(show_dialog=False)

            # Gallery, sidebar, doc_manager, and duplicate fingerprint must all be cleared for the next booklet
            self.assertEqual(len(win.osm_view.live_booklet_images), 0)
            self.assertEqual(len(win.doc_manager.pages), 0)
            self.assertEqual(win.sidebar_page_list.count(), 0)
            self.assertEqual(win.gallery_view.thumb_list.count(), 0)
            self.assertIsNone(win._last_scanned_frame_fingerprint)
            self.assertTrue(win.osm_view._live_session_active)

            # Verify StyledInfoDialog expands cleanly for multi-line PDF summary without clipping
            info = StyledInfoDialog(
                "PDF Created",
                "Booklet PDF Successfully Finalized!",
                "<b>File:</b> OSM/1/1/copies/TEST.pdf<br><b>Pages:</b> 34<br><b>Barcode:</b> TEST<br>Line 4<br>Line 5",
                parent=win,
            )
            self.assertGreaterEqual(info.height(), 230)
            info.close()
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
