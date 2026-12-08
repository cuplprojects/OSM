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

                # Strictly re-scanning the same untouched sheet again STILL catches it as duplicate
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(opened_dialogs), 2)
                self.assertEqual(len(win.doc_manager.pages), 1)

                # Turning to a genuinely different next page succeeds cleanly without popup
                next_img = _make_page_image("Page 2 Distinct", seed_offset=25)
                cv2.rectangle(next_img, (100, 400), (580, 720), (20, 20, 20), 4)
                win.last_frame_raw = next_img
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(opened_dialogs), 2)
                self.assertEqual(len(win.doc_manager.pages), 2)
        finally:
            win.close()

    def test_book_mode_duplicate_spread_shows_all_pages_and_discards_all_or_single_card(self):
        from PyQt6.QtWidgets import QDialog
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        win = MainWindow()
        try:
            win.doc_manager = self.dm
            win.block_low_light = False
            win.play_beep_enabled = False
            win.has_active_camera = lambda: True
            idx_book = win.combo_scan_mode.findData("book")
            if idx_book >= 0:
                win.combo_scan_mode.setCurrentIndex(idx_book)

            def _make_spread(left_lbl: str, right_lbl: str) -> np.ndarray:
                left = _make_page_image(left_lbl, seed_offset=0)
                right = _make_page_image(right_lbl, seed_offset=18)
                cv2.circle(right, (350, 560), 110, (30, 30, 30), 4)
                return np.hstack([left, right])

            spread_2_3 = _make_spread("Page 2 Left", "Page 3 Right")
            win.last_frame_raw = spread_2_3.copy()

            opened = []

            def fake_exec_discard_all(dlg_self):
                opened.append(list(dlg_self.duplicate_images))
                dlg_self.result_action = "DISCARD"
                return QDialog.DialogCode.Accepted

            with patch.object(CZURImageProcessor, "detect_object_or_hand", return_value=(False, "none", "Clear", 0)), \
                 patch.object(SequenceCorrectionDialog, "exec", fake_exec_discard_all):
                # Scan Page 2 & 3 once -> split into 2 halves
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(win.doc_manager.pages), 2)

                # Scan Page 2 & 3 again -> must collect ALL 4 occurrences (P2 Orig + Dup, P3 Orig + Dup)
                # and DISCARD must remove BOTH duplicate halves leaving 2 originals
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(opened), 1)
                self.assertEqual(len(opened[0]), 4)
                dup_scans = [d for d in opened[0] if d.get("is_duplicate")]
                self.assertEqual(len(dup_scans), 2)
                self.assertEqual(len(win.doc_manager.pages), 2)

            # Now test individual card right-click delete + Discard & Rescan
            opened.clear()

            def fake_exec_delete_cards_one_by_one(dlg_self):
                opened.append(list(dlg_self.duplicate_images))
                dup_entries = dlg_self.get_discard_duplicate_entries()
                # Delete Page 2 Duplicate individually (without confirmation popup) -> 2 occurrences remain (Page 3 group)
                dlg_self.delete_duplicate_card(dup_entries[0], confirm=False)
                self.assertEqual(len(dlg_self.duplicate_images), 2)
                # Delete Page 3 Duplicate individually -> resolves dialog cleanly
                rem_dups = dlg_self.get_discard_duplicate_entries()
                dlg_self.delete_duplicate_card(rem_dups[0], confirm=False)
                return QDialog.DialogCode.Accepted

            with patch.object(CZURImageProcessor, "detect_object_or_hand", return_value=(False, "none", "Clear", 0)), \
                 patch.object(SequenceCorrectionDialog, "exec", fake_exec_delete_cards_one_by_one):
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(opened), 1)
                self.assertEqual(len(opened[0]), 4)
                self.assertEqual(len(win.doc_manager.pages), 2)

            # Finally test RESCAN discards all duplicate occurrences and accepts next spread cleanly
            def fake_exec_rescan(dlg_self):
                dlg_self.result_action = "RESCAN"
                return QDialog.DialogCode.Accepted

            with patch.object(CZURImageProcessor, "detect_object_or_hand", return_value=(False, "none", "Clear", 0)), \
                 patch.object(SequenceCorrectionDialog, "exec", fake_exec_rescan):
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(win.doc_manager.pages), 2)

                left4 = _make_page_image("Page 4 New Left", seed_offset=35)
                cv2.rectangle(left4, (80, 420), (540, 740), (15, 15, 15), 5)
                right5 = _make_page_image("Page 5 New Right", seed_offset=45)
                cv2.rectangle(right5, (100, 380), (580, 720), (15, 15, 15), 5)
                spread_4_5 = np.hstack([left4, right5])
                win.last_frame_raw = spread_4_5
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(win.doc_manager.pages), 4)
        finally:
            win.close()

    def test_start_scan_book_mode_cover_plus_identical_blank_spread_keeps_p2_and_p3_original_and_p4_p5_duplicate(self):
        """
        Regression test for Start Scan (Live Booklet + Book Mode):
        Scan #1 = Cover Page 1
        Click 1 on [Page 2, Page 3] (even if nearly identical blank ruled sheets!) -> Scan #2 (Original), Scan #3 (Original)
        Click 2 on same [Page 2, Page 3] -> Scan #4 (Duplicate of Scan #2), Scan #5 (Duplicate of Scan #3)
        Must group {2, 4} and {3, 5} separately so Page 2 & Page 3 are Original and Page 4 & Page 5 are Duplicate!
        """
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        win = MainWindow()
        try:
            win.doc_manager = self.dm
            win.block_low_light = False
            win.play_beep_enabled = False
            win.has_active_camera = lambda: True
            idx_book = win.combo_scan_mode.findData("book")
            if idx_book >= 0:
                win.combo_scan_mode.setCurrentIndex(idx_book)

            osm = win.osm_view
            osm._live_session_active = True
            osm._suppress_dialogs = True
            osm.validate_active_configuration = lambda: (True, "")
            osm._get_active_template_config = lambda: {
                "total_pages": 6,
                "skip_pages": 1,
                "has_barcode": False,
                "has_page_number": True,
                "sequence_ocr_mode": "off",
            }
            osm._get_ocr_validation_mode = lambda: "off"
            osm._append_page_to_live_pdf = lambda *a, **kw: None

            # Use visually nearly identical blank ruled sheets on both Left (Page 2) and Right (Page 3)
            blank_left = _make_page_image("2", seed_offset=0)
            blank_right = _make_page_image("3", seed_offset=0)
            spread_2_3 = np.hstack([blank_left, blank_right])

            # Cover scan (#1): temporarily single half or single sheet
            cover_img = _make_page_image("Cover", seed_offset=30)
            cv2.rectangle(cover_img, (120, 320), (540, 620), (30, 30, 30), 5)

            events = []
            osm.live_session_page_analyzed.connect(lambda d: events.append(d))

            with patch.object(CZURImageProcessor, "detect_object_or_hand", return_value=(False, "none", "Clear", 0)):
                # Scan 1 (single cover using single/Split OFF briefly, then Split ON)
                idx_single = win.combo_scan_mode.findData("single")
                if idx_single >= 0:
                    win.combo_scan_mode.setCurrentIndex(idx_single)
                win.last_frame_raw = cover_img.copy()
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(osm.live_booklet_images), 1)

                # Switch to Book Mode and click Page 2 & Page 3 once -> Scans #2 & #3
                if idx_book >= 0:
                    win.combo_scan_mode.setCurrentIndex(idx_book)
                win.last_frame_raw = spread_2_3.copy()
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(osm.live_booklet_images), 3)

                # Click same Page 2 & Page 3 again -> Scans #4 & #5 (must NOT merge 2,3,4,5 into one group!)
                win.trigger_capture(show_popup=True)
                self.assertEqual(len(osm.live_booklet_images), 5)

            final_dup_events = [e for e in events if not e.get("batch_pending") and e.get("seq_error_type") == "DUPLICATE"]
            self.assertTrue(final_dup_events, "Expected coalesced DUPLICATE event for re-scanned Page 2 & 3 spread")
            dup_items = final_dup_events[-1].get("duplicate_images", [])
            self.assertEqual(len(dup_items), 4, f"Expected 4 cards (2,4 and 3,5), got: {dup_items}")

            by_scan = {item["scan_idx"]: item for item in dup_items}
            self.assertTrue(by_scan[2]["is_original"], f"Scan #2 must be Original: {by_scan[2]}")
            self.assertTrue(by_scan[3]["is_original"], f"Scan #3 must be Original: {by_scan[3]}")
            self.assertTrue(by_scan[4]["is_duplicate"], f"Scan #4 must be Duplicate: {by_scan[4]}")
            self.assertTrue(by_scan[5]["is_duplicate"], f"Scan #5 must be Duplicate: {by_scan[5]}")
            self.assertNotEqual(by_scan[2]["dup_group_id"], by_scan[3]["dup_group_id"])
            self.assertEqual(by_scan[2]["dup_group_id"], by_scan[4]["dup_group_id"])
            self.assertEqual(by_scan[3]["dup_group_id"], by_scan[5]["dup_group_id"])

            dlg = SequenceCorrectionDialog(
                image_path=final_dup_events[-1]["image_path"],
                scan_idx=final_dup_events[-1]["scan_idx"],
                total_exp=6,
                expected_page=5,
                detected_page=None,
                status=final_dup_events[-1]["status"],
                seq_error_type="DUPLICATE",
                duplicate_images=dup_items,
            )
            try:
                self.assertEqual(dlg.get_discard_duplicate_indices(), [5, 4])
            finally:
                dlg.close()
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

    def test_sequence_dialog_shows_side_by_side_for_two_and_grid_for_more_than_two(self):
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        paths = []
        for idx in range(5):
            p = os.path.join(self.test_dir, f"dup_grid_{idx + 1}.jpg").replace("\\", "/")
            cv2.imwrite(p, _make_page_image("Page 1 Sheet", seed_offset=0))
            paths.append(p)

        # Case A: 2 duplicate images -> side-by-side (1 row x 2 cols)
        dup2 = [
            {"scan_idx": 1, "image_path": paths[0], "label": "Scan #1 (Original)", "is_current": False},
            {"scan_idx": 2, "image_path": paths[1], "label": "Scan #2 (Current Duplicate)", "is_current": True},
        ]
        dlg2 = SequenceCorrectionDialog(
            image_path=paths[1],
            scan_idx=2,
            total_exp=2,
            expected_page=2,
            detected_page=1,
            status="✖ Duplicate Scan",
            seq_error_type="DUPLICATE",
            duplicate_images=dup2,
        )
        try:
            from PyQt6.QtCore import Qt
            self.assertTrue(bool(dlg2.windowState() & Qt.WindowState.WindowMaximized))
            self.assertLessEqual(dlg2.right_scroll.maximumWidth(), 280)
            self.assertTrue(dlg2.is_duplicate_comparison)
            self.assertEqual(dlg2.view_stack.currentIndex(), 1)
            self.assertEqual(dlg2.dup_grid_layout.count(), 2)
            self.assertIn("2 Images Side-by-Side", dlg2.lbl_view_title.text())
            p0 = dlg2.dup_grid_layout.getItemPosition(0)[:2]
            p1 = dlg2.dup_grid_layout.getItemPosition(1)[:2]
            self.assertEqual(p0, (0, 0))
            self.assertEqual(p1, (0, 1))
            # Grid view hides "Single Zoom View" toggle and Prev/Next buttons
            self.assertTrue(dlg2.btn_toggle_dup_view.isHidden())
            self.assertTrue(dlg2.btn_dup_prev.isHidden())
            self.assertTrue(dlg2.btn_dup_next.isHidden())

            # Clicking Zoom / Inspect opens single zoom with Previous/Next and Compare toggle
            dlg2._inspect_duplicate_card(dup2[0])
            self.assertEqual(dlg2.view_stack.currentIndex(), 0)
            self.assertFalse(dlg2.btn_toggle_dup_view.isHidden())
            self.assertIs(dlg2.btn_dup_prev.parentWidget(), dlg2.single_preview_wrapper)
            self.assertIs(dlg2.btn_dup_next.parentWidget(), dlg2.single_preview_wrapper)
            dlg2.single_preview_wrapper.resize(900, 600)
            dlg2._reposition_side_nav_buttons()
            self.assertFalse(dlg2.btn_dup_prev.icon().isNull())
            self.assertFalse(dlg2.btn_dup_next.icon().isNull())
            self.assertLess(dlg2.btn_dup_prev.x(), 40)
            self.assertGreater(dlg2.btn_dup_next.x(), 800)
            self.assertEqual(dlg2.btn_dup_prev.y(), dlg2.btn_dup_next.y())
            self.assertFalse(dlg2.btn_dup_prev.isHidden())
            self.assertFalse(dlg2.btn_dup_next.isHidden())
            self.assertFalse(dlg2.btn_dup_prev.isEnabled())
            self.assertTrue(dlg2.btn_dup_next.isEnabled())
            self.assertIn("(1 of 2)", dlg2.lbl_view_title.text())

            # Step to Next directly inside Zoom / Inspect without returning to grid
            dlg2.btn_dup_next.click()
            self.assertEqual(dlg2._current_inspect_idx, 1)
            self.assertTrue(dlg2.btn_dup_prev.isEnabled())
            self.assertFalse(dlg2.btn_dup_next.isEnabled())
            self.assertIn("(2 of 2)", dlg2.lbl_view_title.text())

            # Return to comparison view
            dlg2._toggle_duplicate_view_mode()
            self.assertEqual(dlg2.view_stack.currentIndex(), 1)
        finally:
            dlg2.close()

        # Case B: >2 duplicate images (5 copies) -> 3-column grid layout with all 5 images
        dup5 = [
            {
                "scan_idx": i + 1,
                "image_path": paths[i],
                "label": f"Scan #{i + 1} ({'Original' if i == 0 else ('Current Duplicate' if i == 4 else 'Duplicate')})",
                "is_current": (i == 4),
            }
            for i in range(5)
        ]
        dlg5 = SequenceCorrectionDialog(
            image_path=paths[4],
            scan_idx=5,
            total_exp=5,
            expected_page=5,
            detected_page=1,
            status="✖ Duplicate Scan",
            seq_error_type="DUPLICATE",
            duplicate_images=dup5,
        )
        try:
            self.assertTrue(dlg5.is_duplicate_comparison)
            self.assertEqual(dlg5.view_stack.currentIndex(), 1)
            self.assertEqual(dlg5.dup_grid_layout.count(), 5)
            self.assertIn("5 Matching Images", dlg5.lbl_view_title.text())
            positions = [dlg5.dup_grid_layout.getItemPosition(i)[:2] for i in range(5)]
            self.assertEqual(positions, [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1)])
        finally:
            dlg5.close()

    def test_main_window_passes_all_two_and_three_duplicate_images(self):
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

            captured_dups = []

            def fake_exec(dlg_self):
                captured_dups.append(list(dlg_self.duplicate_images))
                dlg_self.result_action = "IGNORE"
                return QDialog.DialogCode.Accepted

            with patch.object(CZURImageProcessor, "detect_object_or_hand", return_value=(False, "none", "Clear", 0)), \
                 patch.object(SequenceCorrectionDialog, "exec", fake_exec):
                win.trigger_capture(show_popup=True)  # Scan 1
                win.trigger_capture(show_popup=True)  # Scan 2 (dup -> IGNORE keeps it)
                win.trigger_capture(show_popup=True)  # Scan 3 (dup -> matches 1, 2, 3)

            self.assertEqual(len(captured_dups), 2)
            self.assertEqual(len(captured_dups[0]), 2)
            self.assertEqual(len(captured_dups[1]), 3)
        finally:
            win.close()

    def test_osm_live_page_number_duplicate_collects_three_matching_scans(self):
        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            imgs = []
            for i in range(3):
                p = os.path.join(self.test_dir, f"osm_dup_{i + 1}.jpg").replace("\\", "/")
                cv2.imwrite(p, _make_page_image(f"Sample {i + 1}", seed_offset=0))
                imgs.append(p)
            osm.live_booklet_images = imgs
            osm.live_detected_pages = [1, 1]
            osm.live_sequence_errors = []
            osm.table_live_pages.setRowCount(3)

            data = {
                "row": 2,
                "scan_idx": 3,
                "det_page": 1,
                "exp_page": 3,
                "raw_text": "1",
                "conf": 0.95,
                "status": "✖ Sequence Mismatch",
                "is_seq_valid": False,
                "seq_error_type": "MISMATCH",
                "details": "",
                "is_skipped": False,
                "candidate_bc": None,
                "total_exp": 4,
                "image_path": imgs[2],
            }
            osm._on_live_page_analyzed(data)
            self.assertEqual(data["seq_error_type"], "DUPLICATE")
            self.assertEqual(len(data.get("duplicate_images", [])), 3)
        finally:
            osm.close()

    def test_book_mode_split_duplicate_shows_both_halves_and_queues_second_popup(self):
        from PyQt6.QtWidgets import QDialog
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        # Case A: OSM Book Mode split -> neither half is suppressed, concurrent alerts queue in FIFO order
        osm = OSMScannerView(self.dm)
        try:
            osm.validate_active_configuration = lambda: (True, "")
            osm._get_active_template_config = lambda: {"total_pages": 32, "skip_pages": 0, "has_barcode": False}
            osm._get_ocr_validation_mode = lambda: "off"
            osm._append_page_to_live_pdf = lambda *args, **kwargs: None

            p4 = _make_page_image("PAGE 4 LEFT", seed_offset=0)
            p5 = _make_page_image("PAGE 5 RIGHT", seed_offset=20)
            cv2.rectangle(p5, (140, 400), (500, 620), (40, 40, 40), 4)

            paths = []
            for label, img in [("p4_orig.jpg", p4), ("p5_orig.jpg", p5), ("p4_dup.jpg", p4), ("p5_dup.jpg", p5)]:
                fp = os.path.join(self.test_dir, label).replace("\\", "/")
                cv2.imwrite(fp, img)
                paths.append(fp)

            osm.live_booklet_images = [paths[0], paths[1], paths[2], paths[3]]
            osm.live_detected_pages = [4, 5, 4, 5]
            osm.table_live_pages.setRowCount(4)
            osm.isVisible = lambda: True

            shown_alerts = []

            def fake_exec(dlg_self):
                shown_alerts.append({
                    "scan_idx": dlg_self.scan_idx,
                    "det": dlg_self.detected_page,
                    "dup_paths": [os.path.basename(d["image_path"]) for d in dlg_self.duplicate_images],
                })
                # While Page 4 dialog is open, simulate Page 5 duplicate alert arriving concurrently
                if len(shown_alerts) == 1:
                    d5 = {
                        "row": 3,
                        "scan_idx": 4,
                        "det_page": 5,
                        "exp_page": 5,
                        "raw_text": "5",
                        "conf": 0.99,
                        "status": "✖ Duplicate Page 5! (Already scanned)",
                        "is_seq_valid": False,
                        "seq_error_type": "DUPLICATE",
                        "total_exp": 32,
                        "image_path": paths[3],
                        "duplicate_images": osm._collect_duplicate_images_for_live_scan(3, 5, False, paths[3]),
                    }
                    osm.show_sequence_correction_dialog(d5, parent=osm)
                dlg_self.result_action = "DISCARD"
                return QDialog.DialogCode.Accepted

            d4 = {
                "row": 2,
                "scan_idx": 3,
                "det_page": 4,
                "exp_page": 4,
                "raw_text": "4",
                "conf": 0.99,
                "status": "✖ Duplicate Page 4! (Already scanned)",
                "is_seq_valid": False,
                "seq_error_type": "DUPLICATE",
                "total_exp": 32,
                "image_path": paths[2],
                "duplicate_images": osm._collect_duplicate_images_for_live_scan(2, 4, False, paths[2]),
            }

            with patch.object(SequenceCorrectionDialog, "exec", fake_exec):
                osm.show_sequence_correction_dialog(d4, parent=osm)
                # Flush any queued QTimer trigger
                for _ in range(15):
                    app.processEvents()
                    import time
                    time.sleep(0.02)

            # Consolidated popup shows ALL duplicated halves (p4 & p5), discards both at once,
            # and suppresses stale queued popup for already-discarded d5.
            self.assertEqual(len(shown_alerts), 1)
            self.assertEqual(shown_alerts[0]["dup_paths"], ["p4_orig.jpg", "p4_dup.jpg", "p5_orig.jpg", "p5_dup.jpg"])
            self.assertEqual(osm.live_booklet_images, [paths[0], paths[1]])

            # Verify MainWindow._dispatch_captured_pages coalesces book-mode halves under one batch_id without suppressing final popup
            win = MainWindow()
            try:
                win.doc_manager = self.dm
                recorded_calls = []
                win.osm_view._live_session_active = True
                win.osm_view.validate_active_configuration = lambda: (True, "")
                win.osm_view.on_live_scan_page_added = lambda *a, **kw: recorded_calls.append(
                    (kw.get("suppress_popup"), kw.get("batch_total"))
                )
                pg_l = win.doc_manager.add_scanned_image(p4, auto_deskew=False, auto_crop=False)[0]
                pg_r = win.doc_manager.add_scanned_image(p5, auto_deskew=False, auto_crop=False)[0]
                win._dispatch_captured_pages([pg_l, pg_r], is_dup=True, show_popup=True)
                self.assertEqual(recorded_calls, [(False, 2), (False, 2)])

                recorded_calls.clear()
                win._dispatch_captured_pages([pg_l, pg_r], is_dup=False, show_popup=True)
                self.assertEqual(recorded_calls, [(False, 2), (False, 2)])

                # Verify Standard Scanning collects ALL 4 halves when Book Mode splits a spread scanned twice
                win.doc_manager.clear_project()
                o_l = win.doc_manager.add_scanned_image(p4, auto_deskew=False, auto_crop=False)[0]
                o_r = win.doc_manager.add_scanned_image(p5, auto_deskew=False, auto_crop=False)[0]
                d_l = win.doc_manager.add_scanned_image(p4, auto_deskew=False, auto_crop=False)[0]
                d_r = win.doc_manager.add_scanned_image(p5, auto_deskew=False, auto_crop=False)[0]
                items = win._collect_duplicate_images([d_l, d_r])
                self.assertEqual(len(items), 4)
            finally:
                win.close()
        finally:
            osm.close()

    def test_discard_and_rescan_removes_both_split_duplicate_scans(self):
        from PyQt6.QtWidgets import QDialog
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        p4 = _make_page_image("SPREAD L", seed_offset=0)
        p5 = _make_page_image("SPREAD R", seed_offset=20)
        cv2.rectangle(p5, (140, 400), (500, 620), (40, 40, 40), 4)

        osm = OSMScannerView(self.dm)
        try:
            osm._live_session_active = True
            osm.validate_active_configuration = lambda: (True, "")
            osm._get_active_template_config = lambda: {"total_pages": 32, "skip_pages": 0, "has_barcode": False}
            osm._get_ocr_validation_mode = lambda: "off"
            osm._append_page_to_live_pdf = lambda *args, **kwargs: None

            paths = []
            for label, img in [("s1_l.jpg", p4), ("s2_r.jpg", p5), ("s3_l.jpg", p4), ("s4_r.jpg", p5)]:
                fp = os.path.join(self.test_dir, label).replace("\\", "/")
                cv2.imwrite(fp, img)
                paths.append(fp)

            osm.live_booklet_images = [paths[0], paths[1], paths[2], paths[3]]
            osm._live_session_pdf_images = list(osm.live_booklet_images)
            osm._live_spread_groups = {paths[2]: [paths[2], paths[3]], paths[3]: [paths[2], paths[3]]}
            osm.table_live_pages.setRowCount(4)
            osm.isVisible = lambda: True

            dup_items = osm._collect_duplicate_images_for_live_scan(3, None, True, paths[3])
            self.assertEqual(len(dup_items), 4)
            curr_indices = [d["scan_idx"] for d in dup_items if d.get("is_current")]
            self.assertEqual(curr_indices, [3, 4])

            # 1) Dialog exposes discard_scan_indices = [3, 4] and formats "Scans #3 & #4"
            dlg = SequenceCorrectionDialog(
                image_path=paths[3],
                scan_idx=4,
                total_exp=32,
                expected_page=4,
                detected_page=None,
                raw_text="[Visual Duplicate Detected]",
                status="✖ Duplicate Scan",
                seq_error_type="DUPLICATE",
                duplicate_images=dup_items,
            )
            try:
                self.assertEqual(dlg.get_discard_duplicate_indices(), [4, 3])
                with patch.object(dlg, "_confirm_discard_dialog", return_value=True) as mock_confirm:
                    dlg._on_rescan_page()
                self.assertIn("2 duplicate occurrences", mock_confirm.call_args.kwargs["headline"])
                self.assertIn("Scan #3", mock_confirm.call_args.kwargs["description"])
                self.assertIn("Scan #4", mock_confirm.call_args.kwargs["description"])
                self.assertEqual(dlg.result_action, "RESCAN")
            finally:
                dlg.close()

            # 2) Applying RESCAN in OSMScannerView removes BOTH scans 3 & 4 (leaving only 1 & 2)
            def exec_rescan(dlg_self):
                dlg_self.result_action = "RESCAN"
                return QDialog.DialogCode.Accepted

            data = {
                "row": 3,
                "scan_idx": 4,
                "det_page": None,
                "exp_page": 4,
                "raw_text": "[Visual Duplicate Detected]",
                "conf": 1.0,
                "status": "✖ Duplicate Scan",
                "seq_error_type": "DUPLICATE",
                "total_exp": 32,
                "image_path": paths[3],
                "duplicate_images": dup_items,
            }
            with patch.object(SequenceCorrectionDialog, "exec", exec_rescan):
                osm.show_sequence_correction_dialog(data, parent=osm)

            self.assertEqual(len(osm.live_booklet_images), 2)
            self.assertEqual(osm.live_booklet_images, [paths[0], paths[1]])

            # 3) Applying DISCARD in OSMScannerView also removes BOTH duplicate scans together
            osm.live_booklet_images = [paths[0], paths[1], paths[2], paths[3]]
            osm._live_session_pdf_images = list(osm.live_booklet_images)
            osm.table_live_pages.setRowCount(4)

            def exec_discard(dlg_self):
                dlg_self.result_action = "DISCARD"
                return QDialog.DialogCode.Accepted

            with patch.object(SequenceCorrectionDialog, "exec", exec_discard):
                osm.show_sequence_correction_dialog(data, parent=osm)

            self.assertEqual(len(osm.live_booklet_images), 2)
            self.assertEqual(osm.live_booklet_images, [paths[0], paths[1]])
        finally:
            osm.close()

    def test_spread_collector_includes_all_four_even_when_one_half_drifts(self):
        # Left blank page has slight ruled-line crop shift (>2% change), Right page matches exact duplicate:
        # Both Spread A halves (#4, #5) and both Spread B halves (#6, #7) must still all be shown (4 images total).
        p4_orig = _make_page_image("LEFT BLANK", seed_offset=0)
        p4_shifted = _make_page_image("LEFT BLANK SHIFT", seed_offset=22)
        p5 = _make_page_image("RIGHT CONTENT", seed_offset=0)

        osm = OSMScannerView(self.dm)
        try:
            prefix = []
            for i in range(3):
                c_img = _make_page_image(f"COVER {i}", seed_offset=10 + i * 8)
                cv2.rectangle(c_img, (80 + i * 90, 340), (320 + i * 90, 620), (25, 25, 25), 5)
                prefix.append(c_img)
            names_imgs = [
                ("c1.jpg", prefix[0]), ("c2.jpg", prefix[1]), ("c3.jpg", prefix[2]),
                ("p4_orig.jpg", p4_orig), ("p5_orig.jpg", p5),
                ("p4_dup.jpg", p4_shifted), ("p5_dup.jpg", p5),
            ]
            paths = []
            for fname, im in names_imgs:
                fp = os.path.join(self.test_dir, fname).replace("\\", "/")
                cv2.imwrite(fp, im)
                paths.append(fp)

            osm.live_booklet_images = paths
            osm._live_spread_groups = {
                paths[3]: [paths[3], paths[4]],
                paths[4]: [paths[3], paths[4]],
                paths[5]: [paths[5], paths[6]],
                paths[6]: [paths[5], paths[6]],
            }
            dup_items = osm._collect_duplicate_images_for_live_scan(6, None, True, paths[6])
            self.assertEqual(len(dup_items), 4)
            self.assertEqual([d["scan_idx"] for d in dup_items], [4, 6, 5, 7])
            self.assertEqual({d["scan_idx"]: d["is_current"] for d in dup_items}, {4: False, 5: False, 6: True, 7: True})
        finally:
            osm.close()

    def test_repeated_rescan_and_four_time_non_consecutive_duplicates(self):
        # 1) After Discard & Rescan cleared _last_scanned_frame_fingerprint, rescanning Page 2 & 3 again
        # (even with OCR undetected on Page 3!) still catches BOTH Page 2 & Page 3 and pairs all 4 images.
        p2 = _make_page_image("PAGE 2", seed_offset=0)
        p3 = _make_page_image("PAGE 3", seed_offset=18)
        cv2.rectangle(p3, (120, 380), (500, 620), (30, 30, 30), 4)
        p4 = _make_page_image("PAGE 4", seed_offset=35)
        cv2.circle(p4, (350, 480), 90, (25, 25, 25), 5)
        p_cov = _make_page_image("COVER", seed_offset=55)
        cv2.rectangle(p_cov, (80, 120), (520, 260), (20, 20, 20), 6)

        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            osm.live_detected_pages = [None, 2, 3]
            osm.live_sequence_errors = []

            names_imgs = [
                ("cov.jpg", p_cov),
                ("p2_a.jpg", p2), ("p3_a.jpg", p3),
                ("p2_b.jpg", p2), ("p3_b.jpg", p3),
                ("mid_p4.jpg", p4),
                ("p2_c.jpg", p2), ("p3_c.jpg", p3),
                ("p2_d.jpg", p2),
            ]
            paths = []
            for fname, im in names_imgs:
                fp = os.path.join(self.test_dir, fname).replace("\\", "/")
                cv2.imwrite(fp, im)
                paths.append(fp)

            osm.live_booklet_images = list(paths[:5])
            osm._live_spread_groups = {
                paths[1]: [paths[1], paths[2]], paths[2]: [paths[1], paths[2]],
                paths[3]: [paths[3], paths[4]], paths[4]: [paths[3], paths[4]],
            }
            osm.table_live_pages.setRowCount(5)

            # Analyze Scan #4 (Page 2 OCR dup) -> automatically pairs Scan #5 (Page 3 visual match)
            d_left = {
                "row": 3, "scan_idx": 4, "det_page": 2, "exp_page": 4,
                "raw_text": "2", "conf": 0.99, "status": "✖ Sequence Mismatch",
                "is_seq_valid": False, "seq_error_type": "MISMATCH",
                "total_exp": 32, "image_path": paths[3],
            }
            osm._on_live_page_analyzed(d_left)
            self.assertEqual(d_left["seq_error_type"], "DUPLICATE")
            self.assertEqual([d["scan_idx"] for d in d_left["duplicate_images"]], [2, 4, 3, 5])

            # Analyze Scan #5 (Page 3 OCR undetected!) -> STILL promoted to DUPLICATE via visual check
            d_right = {
                "row": 4, "scan_idx": 5, "det_page": None, "exp_page": 5,
                "raw_text": "", "conf": 0.0, "status": "[!] Undetected",
                "is_seq_valid": False, "seq_error_type": "UNDETECTED",
                "total_exp": 32, "image_path": paths[4],
            }
            osm._on_live_page_analyzed(d_right)
            self.assertEqual(d_right["seq_error_type"], "DUPLICATE")

            # 2) Non-consecutive 4 occurrences of Page 2 (#2, #4, #7, #9) PLUS 3 occurrences of Page 3 (#3, #5, #8) all detected & shown
            osm.live_booklet_images = list(paths)
            osm.live_detected_pages = [None, 2, 3, 2, 3, 4, 2, 3, 2]
            dup_4x = osm._collect_duplicate_images_for_live_scan(8, 2, True, paths[8])
            self.assertEqual([d["scan_idx"] for d in dup_4x], [2, 4, 7, 9, 3, 5, 8])

            # 3) MainWindow._is_duplicate_scan catches non-consecutive repeat captures too
            win = MainWindow()
            try:
                win.doc_manager = self.dm
                win.block_low_light = False
                win.has_active_camera = lambda: True
                pg_a = win.doc_manager.add_scanned_image(p2, auto_deskew=False, auto_crop=False)[0]
                pg_a._raw_capture_fp = CZURImageProcessor.compute_frame_fingerprint(p2)
                pg_b = win.doc_manager.add_scanned_image(p4, auto_deskew=False, auto_crop=False)[0]
                pg_b._raw_capture_fp = CZURImageProcessor.compute_frame_fingerprint(p4)
                win._last_scanned_frame_fingerprint = pg_b._raw_capture_fp
                self.assertTrue(win._is_duplicate_scan(p2))
            finally:
                win.close()
        finally:
            osm.close()

    def test_multiple_duplicate_pairs_show_all_occurrences_across_all_pages(self):
        # Exact scenario:
        # Page 2 & Page 3 clicked 3 times (3x Page 2, 3x Page 3),
        # then Page 8 & Page 9 clicked 2 times (2x Page 8, 2x Page 9).
        # Every duplicate check must return ALL 10 duplicated occurrences across all 4 groups.
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        p2 = _make_page_image("PAGE 2", seed_offset=0)
        p3 = _make_page_image("PAGE 3", seed_offset=16)
        cv2.rectangle(p3, (120, 380), (480, 620), (30, 30, 30), 4)
        p8 = _make_page_image("PAGE 8", seed_offset=32)
        cv2.circle(p8, (320, 460), 75, (25, 25, 25), 5)
        p9 = _make_page_image("PAGE 9", seed_offset=48)
        cv2.line(p9, (120, 340), (520, 660), (20, 20, 20), 6)

        specs = [
            ("20261205_174700_100_left.jpg", p2, 2),
            ("20261205_174700_100_right.jpg", p3, 3),
            ("20261205_174702_200_left.jpg", p2, 2),
            ("20261205_174702_200_right.jpg", p3, None),  # OCR missed 2nd click of Page 3
            ("20261205_174704_300_left.jpg", p2, 2),
            ("20261205_174704_300_right.jpg", p3, 3),
            ("20261205_174707_400_left.jpg", p8, 8),
            ("20261205_174707_400_right.jpg", p9, 9),
            ("20261205_174710_500_left.jpg", p8, 8),
            ("20261205_174710_500_right.jpg", p9, None),  # OCR missed 2nd click of Page 9
        ]

        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            paths = []
            det_pages = []
            for fname, im, det_p in specs:
                fp = os.path.join(self.test_dir, fname).replace("\\", "/")
                cv2.imwrite(fp, im)
                paths.append(fp)
                det_pages.append(det_p)

            osm.live_booklet_images = list(paths)
            osm.live_detected_pages = list(det_pages)
            osm.table_live_pages.setRowCount(len(paths))

            # Notice NO manual _live_spread_groups: stem matching must still pair spreads cleanly
            entries = osm._collect_duplicate_images_for_live_scan(
                row=-1,
                det_page=None,
                is_visual=True,
                curr_rows={8, 9},
            )
            self.assertEqual(len(entries), 10)
            self.assertEqual(
                [d["scan_idx"] for d in entries],
                [1, 3, 5, 2, 4, 6, 7, 9, 8, 10],
            )
            self.assertEqual(len({d["dup_group_id"] for d in entries}), 4)
            # Current batch (scans #9, #10) marked as is_current while #7, #8 stay Original
            by_idx = {d["scan_idx"]: d for d in entries}
            self.assertTrue(by_idx[9]["is_current"])
            self.assertTrue(by_idx[10]["is_current"])
            self.assertTrue(by_idx[1]["is_original"])
            self.assertTrue(by_idx[2]["is_original"])
            self.assertTrue(by_idx[7]["is_original"])
            self.assertTrue(by_idx[8]["is_original"])

            # Batch completion callback must also include all 10 occurrences across 4 pages
            emitted = []
            osm.live_session_page_analyzed.connect(lambda d: emitted.append(d))
            osm._pending_live_batches = {
                "b_8_9": {
                    "expected": 2,
                    "completed": 0,
                    "rows": [8, 9],
                    "results": [],
                    "suppress_popup": False,
                    "force_link_pairs": [],
                }
            }
            osm._record_live_batch_completion("b_8_9", {
                "row": 8, "scan_idx": 9, "det_page": 8, "exp_page": 9,
                "raw_text": "8", "conf": 0.99, "status": "✖ Duplicate Page 8",
                "is_seq_valid": False, "seq_error_type": "DUPLICATE",
                "total_exp": 32, "image_path": paths[8],
            })
            osm._record_live_batch_completion("b_8_9", {
                "row": 9, "scan_idx": 10, "det_page": None, "exp_page": 10,
                "raw_text": "", "conf": 0.0, "status": "[!] Undetected",
                "is_seq_valid": False, "seq_error_type": "UNDETECTED",
                "total_exp": 32, "image_path": paths[9],
            })
            final_evt = emitted[-1]
            self.assertEqual(len(final_evt["duplicate_images"]), 10)
            self.assertIn("4 Page(s) (10 Occurrences)", final_evt["status"])

            # Dialog displays all 10 cards and discards all 6 duplicate copies while keeping all 4 originals
            dlg = SequenceCorrectionDialog(
                image_path=paths[8],
                scan_idx=9,
                total_exp=32,
                expected_page=9,
                detected_page=8,
                raw_text="8",
                status=final_evt["status"],
                seq_error_type="DUPLICATE",
                duplicate_images=final_evt["duplicate_images"],
            )
            try:
                self.assertEqual(len(dlg.duplicate_images), 10)
                self.assertIn("10 Occurrences across 4 Pages", dlg.lbl_view_title.text())
                self.assertIn("10 Occurrences (4 Pages)", dlg.lbl_banner_title.text())
                self.assertEqual(dlg.get_discard_duplicate_indices(), [10, 9, 6, 5, 4, 3])
            finally:
                dlg.close()

            osm.discard_pages_batch([10, 9, 6, 5, 4, 3], for_rescan=False, sync_doc_manager=False)
            self.assertEqual(osm.live_booklet_images, [paths[0], paths[1], paths[6], paths[7]])
        finally:
            osm.close()

    def test_ocr_misread_different_pages_not_duplicate_and_original_protected(self):
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        # Visually distinct pages: Page 16 (dark left gutter + block) vs Page 8 (clean left margin + oval)
        p16 = _make_page_image("PAGE 16", seed_offset=0)
        cv2.rectangle(p16, (0, 0), (95, 900), (15, 15, 15), -1)
        cv2.rectangle(p16, (180, 420), (540, 680), (35, 35, 35), 6)

        p8 = _make_page_image("PAGE 8", seed_offset=28)
        cv2.circle(p8, (350, 520), 110, (25, 25, 25), 6)

        p16_path = os.path.join(self.test_dir, "20261205_181028_left.jpg").replace("\\", "/")
        p8_path = os.path.join(self.test_dir, "20261205_180848_left.jpg").replace("\\", "/")
        p8_dup_path = os.path.join(self.test_dir, "20261205_181100_left.jpg").replace("\\", "/")
        cv2.imwrite(p16_path, p16)
        cv2.imwrite(p8_path, p8)
        cv2.imwrite(p8_dup_path, p8)

        # 1) Even if OCR misreads both p16 and p8 as '6', distinct pages must NOT pair as DUPLICATE
        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            osm.live_booklet_images = [p8_path, p16_path]
            osm.live_detected_pages = [6, None]
            osm.live_sequence_errors = []
            osm.table_live_pages.setRowCount(2)

            evt = {
                "row": 1, "scan_idx": 2, "det_page": 6, "exp_page": 4,
                "raw_text": "6", "conf": 0.99, "status": "✖ Duplicate Page 6! (Already scanned)",
                "is_seq_valid": False, "seq_error_type": "DUPLICATE",
                "total_exp": 32, "image_path": p16_path,
            }
            osm._on_live_page_analyzed(evt)
            self.assertNotEqual(evt["seq_error_type"], "DUPLICATE")
            self.assertEqual(evt["seq_error_type"], "JUMP")
            self.assertEqual(osm._collect_duplicate_images_for_live_scan(1, 6, False, p16_path), [])
        finally:
            osm.close()

        # 2) When a real newly scanned duplicate (is_current=True) is inserted at an earlier slot (#1)
        #    than an already-present original scan (#3, is_current=False), the pre-existing scan stays Original
        #    and Discard targets ONLY the newly inserted Current Duplicate (#1), never deleting the Original (#3).
        recs = [
            {"scan_idx": 1, "image_path": p8_dup_path, "detected_page": 8, "is_current": True, "page_side": "left"},
            {"scan_idx": 2, "image_path": p16_path, "detected_page": 16, "is_current": False, "page_side": "left"},
            {"scan_idx": 3, "image_path": p8_path, "detected_page": 8, "is_current": False, "page_side": "left"},
        ]
        entries = CZURImageProcessor.collect_all_duplicate_entries(recs)
        self.assertEqual(len(entries), 2)
        by_idx = {e["scan_idx"]: e for e in entries}
        self.assertTrue(by_idx[3]["is_original"])
        self.assertFalse(by_idx[3]["is_duplicate"])
        self.assertFalse(by_idx[3]["is_current"])
        self.assertFalse(by_idx[1]["is_original"])
        self.assertTrue(by_idx[1]["is_duplicate"])
        self.assertTrue(by_idx[1]["is_current"])

        dlg = SequenceCorrectionDialog(
            image_path=p8_dup_path,
            scan_idx=1,
            total_exp=32,
            expected_page=1,
            detected_page=8,
            raw_text="8",
            status="✖ Duplicate Page 8",
            seq_error_type="DUPLICATE",
            duplicate_images=entries,
        )
        try:
            self.assertEqual(dlg.get_discard_duplicate_indices(), [1])
        finally:
            dlg.close()

    def test_camera_shifted_duplicate_spread_with_undetected_and_ocr_misread_shows_all_matched_pages(self):
        """
        Regression test for real-world camera-shifted duplicate spread:
        Spread 1 = Scan #2 (undetected back-cover text) + Scan #3 (Page 1).
        Spread 2 = Scan #4 (5px camera-shifted back-cover, UNDETECTED) + Scan #5 (5px shifted Page 1 misread as Page 3).
        Must detect DUPLICATE (not UNDETECTED), link both {2,4} and {3,5}, show all 4 matched pages, and label origin.
        """
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

        cov = _make_page_image("COVER", seed_offset=40)
        left_orig = _make_page_image("Please do not write", seed_offset=5)
        cv2.putText(left_orig, "DO NOT WRITE HERE", (80, 420), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 3)
        right_orig = _make_page_image("1", seed_offset=10)
        cv2.putText(right_orig, "VKSU", (70, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (20, 20, 20), 3)

        # Shift by (14, 10) full-res px (~5px in 320x240 fingerprint) + slight exposure offset
        m_shift = np.float32([[1, 0, 14], [0, 1, 10]])
        left_shifted = cv2.warpAffine(left_orig, m_shift, (left_orig.shape[1], left_orig.shape[0]), borderValue=(245, 245, 245))
        left_shifted = np.clip(left_shifted.astype(np.int16) - 6, 0, 255).astype(np.uint8)
        right_shifted = cv2.warpAffine(right_orig, m_shift, (right_orig.shape[1], right_orig.shape[0]), borderValue=(245, 245, 245))

        osm = OSMScannerView(self.dm)
        osm._suppress_dialogs = True
        try:
            names_imgs = [
                ("cov.jpg", cov),
                ("s1_left.jpg", left_orig), ("s1_right.jpg", right_orig),
                ("s2_left.jpg", left_shifted), ("s2_right.jpg", right_shifted),
            ]
            paths = []
            for fname, im in names_imgs:
                fp = os.path.join(self.test_dir, fname).replace("\\", "/")
                cv2.imwrite(fp, im)
                paths.append(fp)

            osm.live_booklet_images = list(paths)
            osm.live_detected_pages = [None, None, 1, None, None]
            osm._live_path_meta = {
                paths[1]: {"page_side": "left", "spread_stem": "s1"},
                paths[2]: {"page_side": "right", "spread_stem": "s1"},
                paths[3]: {"page_side": "left", "spread_stem": "s2"},
                paths[4]: {"page_side": "right", "spread_stem": "s2"},
            }
            osm._live_spread_groups = {
                paths[1]: [paths[1], paths[2]], paths[2]: [paths[1], paths[2]],
                paths[3]: [paths[3], paths[4]], paths[4]: [paths[3], paths[4]],
            }
            osm._pending_live_batches = {
                "batch_s2": {"expected": 2, "completed": 0, "results": [], "suppress_popup": False}
            }
            osm.table_live_pages.setRowCount(5)

            events = []
            osm.live_session_page_analyzed.connect(lambda d: events.append(d))

            # Scan #4: camera-shifted back-cover (OCR undetected)
            osm._on_live_page_analyzed({
                "row": 3, "scan_idx": 4, "det_page": None, "exp_page": 2,
                "raw_text": "", "conf": 0.0, "status": "⚠ Page Undetected (Expected Page 2)",
                "is_seq_valid": False, "seq_error_type": "UNDETECTED",
                "total_exp": 5, "image_path": paths[3],
            }, batch_id="batch_s2")

            # Scan #5: camera-shifted Page 1 (OCR misread as Page 3 matching exp_page=3)
            osm._on_live_page_analyzed({
                "row": 4, "scan_idx": 5, "det_page": 3, "exp_page": 3,
                "raw_text": "3", "conf": 0.90, "status": "✔ Page 3 (In Sequence)",
                "is_seq_valid": True, "seq_error_type": None,
                "total_exp": 5, "image_path": paths[4],
            }, batch_id="batch_s2")

            final_evts = [e for e in events if not e.get("batch_pending")]
            self.assertTrue(final_evts)
            merged = final_evts[-1]
            self.assertEqual(merged["seq_error_type"], "DUPLICATE")
            dup_imgs = merged.get("duplicate_images", [])
            self.assertEqual([d["scan_idx"] for d in dup_imgs], [2, 4, 3, 5])
            by_idx = {d["scan_idx"]: d for d in dup_imgs}
            self.assertEqual(by_idx[4]["duplicate_of_scan_idx"], 2)
            self.assertEqual(by_idx[5]["duplicate_of_scan_idx"], 3)
            self.assertIn("Current Duplicate of Scan #2", by_idx[4]["label"])

            dlg = SequenceCorrectionDialog(
                image_path=merged["image_path"],
                scan_idx=merged["scan_idx"],
                total_exp=5,
                expected_page=2,
                detected_page=None,
                status=merged["status"],
                seq_error_type=merged["seq_error_type"],
                duplicate_images=dup_imgs,
            )
            try:
                self.assertTrue(dlg.is_duplicate_comparison)
                self.assertEqual(len(dlg.duplicate_images), 4)
                self.assertEqual(dlg.get_discard_duplicate_indices(), [5, 4])
            finally:
                dlg.close()
        finally:
            osm.close()


if __name__ == "__main__":
    unittest.main()
