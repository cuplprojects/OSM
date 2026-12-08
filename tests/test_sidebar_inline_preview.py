import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

from czur_app.ui.main_window import MainWindow


class TestSidebarInlinePreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.win = MainWindow()
        self.win.doc_manager.set_workspace_dir(self.tmpdir.name)

    def tearDown(self):
        try:
            self.win.sdk_client.stop_video_stream()
        except Exception:
            pass
        try:
            self.win.close()
        except Exception:
            pass
        self.tmpdir.cleanup()

    def test_click_sidebar_image_shows_on_same_page_with_close_option(self):
        # Switch explicitly to Live Camera Preview
        cam_widget = getattr(self.win, "camera_tab_wrapper", None) or self.win.camera_view
        self.win.switch_main_tab_widget(cam_widget)

        img1 = np.full((600, 450, 3), 240, dtype=np.uint8)
        cv2.putText(img1, "PAGE ONE", (60, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (20, 20, 20), 3)
        img2 = np.full((600, 450, 3), 240, dtype=np.uint8)
        cv2.putText(img2, "PAGE TWO", (60, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (20, 20, 20), 3)

        self.win.doc_manager.add_scanned_image(img1)
        self.win.doc_manager.add_scanned_image(img2)
        self.win.refresh_sidebar_pages(select_last=True, incremental=False)
        self.assertEqual(self.win.sidebar_page_list.count(), 2)

        # Clicking Page 1 item must show image on the SAME Live Camera Preview page (not jump to Gallery tab)
        item0 = self.win.sidebar_page_list.item(0)
        self.win._on_sidebar_page_clicked(item0)

        self.assertIs(
            self.win.osm_view.stack_pages.currentWidget(),
            cam_widget,
            "Clicking a sidebar image must stay on the Live Camera Preview page",
        )
        self.assertIs(
            self.win.camera_preview_stack.currentWidget(),
            self.win.inline_page_preview_panel,
            "Inline image preview panel must be displayed on the same page",
        )
        self.assertIsNotNone(self.win.inline_page_viewer._pixmap)
        self.assertFalse(self.win.inline_page_viewer._pixmap.isNull())
        self.assertEqual(self.win.lbl_inline_preview_title.text(), "Page 1 of 2")
        self.assertFalse(self.win.btn_inline_prev.isEnabled())
        self.assertTrue(self.win.btn_inline_next.isEnabled())

        # Navigate Next on the same page
        self.win.btn_inline_next.click()
        self.assertEqual(self.win._inline_preview_idx, 1)
        self.assertEqual(self.win.lbl_inline_preview_title.text(), "Page 2 of 2")

        # Click Close button -> returns to Live Camera feed on the same page
        self.win.btn_close_inline_preview.click()
        self.assertIs(
            self.win.camera_preview_stack.currentWidget(),
            self.win.camera_view,
            "Clicking Close must return to the live camera preview",
        )
        self.assertEqual(self.win._inline_preview_idx, -1)

        # Open again and close via Esc key
        self.win._on_sidebar_page_clicked(item0)
        self.assertIs(self.win.camera_preview_stack.currentWidget(), self.win.inline_page_preview_panel)
        self.assertFalse(hasattr(self.win, "btn_sidebar_view_all"))
        self.assertFalse(hasattr(self.win.osm_view, "btn_nav_gallery"))
        self.assertIsNone(getattr(self.win.osm_view, "tab_gallery", None))
        esc_evt = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        self.win.keyPressEvent(esc_evt)
        self.assertIs(self.win.camera_preview_stack.currentWidget(), self.win.camera_view)

    def test_discard_selected_page_one_keeps_page_two_and_syncs_sidebar(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog

        img1 = np.full((600, 450, 3), 240, dtype=np.uint8)
        cv2.putText(img1, "FIRST PAGE", (50, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 3)
        img2 = np.full((600, 450, 3), 220, dtype=np.uint8)
        cv2.putText(img2, "SECOND PAGE", (50, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 3)

        p1 = self.win.doc_manager.add_scanned_image(img1)[0]
        p2 = self.win.doc_manager.add_scanned_image(img2)[0]
        self.win.refresh_sidebar_pages(select_last=True, incremental=False)
        self.assertEqual(self.win.sidebar_page_list.count(), 2)

        # Open Page 1 in inline preview
        self.win._on_sidebar_page_clicked(self.win.sidebar_page_list.item(0))
        self.assertEqual(self.win._inline_preview_idx, 0)

        # Discard Page 1 -> Page 1 is removed, old Page 2 becomes Page 1, sidebar shows 1 item
        with patch("czur_app.ui.osm_scanner_view.StyledConfirmDialog.exec", return_value=QDialog.DialogCode.Accepted):
            self.win.discard_sidebar_page(0)

        self.assertEqual(len(self.win.doc_manager.pages), 1)
        self.assertIs(self.win.doc_manager.pages[0], p2)
        self.assertNotIn(p1, self.win.doc_manager.pages)
        self.assertEqual(self.win.sidebar_page_list.count(), 1)
        self.assertEqual(self.win.lbl_sidebar_pages_title.text(), "Pages (1)")

    def test_discard_and_rescan_places_next_scan_at_discarded_position(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog

        img1 = np.full((600, 450, 3), 240, dtype=np.uint8)
        cv2.putText(img1, "ORIG P1", (60, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 3)
        img2 = np.full((600, 450, 3), 230, dtype=np.uint8)
        cv2.putText(img2, "ORIG P2", (60, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 3)
        img_new = np.full((600, 450, 3), 210, dtype=np.uint8)
        cv2.putText(img_new, "REPL P1", (60, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 3)

        p1 = self.win.doc_manager.add_scanned_image(img1)[0]
        p2 = self.win.doc_manager.add_scanned_image(img2)[0]
        self.win.refresh_sidebar_pages(select_last=True, incremental=False)
        self.win._show_sidebar_page_inline(0)

        # Discard & Rescan Page 1
        with patch("czur_app.ui.osm_scanner_view.StyledConfirmDialog.exec", return_value=QDialog.DialogCode.Accepted):
            self.win.discard_and_rescan_sidebar_page(0)

        self.assertEqual(len(self.win.doc_manager.pages), 1)
        self.assertIs(self.win.doc_manager.pages[0], p2)
        self.assertEqual(self.win._pending_rescan_insert_idx, 0)
        self.assertIs(self.win.camera_preview_stack.currentWidget(), self.win.camera_view)

        # Scan replacement page -> must land at index 0 (Page 1), shifting p2 to Page 2
        repl_pages = self.win.doc_manager.add_scanned_image(img_new)
        self.win._dispatch_captured_pages(repl_pages, is_dup=False, show_popup=False)

        self.assertEqual(len(self.win.doc_manager.pages), 2)
        self.assertIs(self.win.doc_manager.pages[0], repl_pages[0])
        self.assertIs(self.win.doc_manager.pages[1], p2)
        self.assertEqual(self.win.doc_manager.pages[0].page_num, 1)
        self.assertEqual(self.win.doc_manager.pages[1].page_num, 2)
        self.assertEqual(self.win.sidebar_page_list.currentRow(), 0)
        self.assertIsNone(self.win._pending_rescan_insert_idx)

    def test_osm_discard_page_two_immediately_updates_sidebar_and_preview(self):
        img1 = np.full((600, 450, 3), 240, dtype=np.uint8)
        img2 = np.full((600, 450, 3), 225, dtype=np.uint8)
        p1 = self.win.doc_manager.add_scanned_image(img1)[0]
        p2 = self.win.doc_manager.add_scanned_image(img2)[0]
        self.win.osm_view._live_session_active = True
        self.win.osm_view.live_booklet_images = [p1.processed_path, p2.processed_path]
        self.win.osm_view._live_session_pdf_images = [p1.processed_path, p2.processed_path]
        self.win.refresh_sidebar_pages(select_last=True, incremental=False)
        self.win._show_sidebar_page_inline(1)

        # Discarding Page 2 from live correction must immediately remove Page 2 from sidebar & preview
        self.win.osm_view.discard_page(2, sync_doc_manager=True)

        self.assertEqual(len(self.win.doc_manager.pages), 1)
        self.assertEqual(self.win.sidebar_page_list.count(), 1)
        self.assertEqual(self.win.lbl_sidebar_pages_title.text(), "Pages (1)")
        self.assertEqual(self.win._inline_preview_idx, 0)
        self.assertEqual(self.win.lbl_inline_preview_title.text(), "Page 1 of 1")

    def test_context_menu_targets_selected_sidebar_and_opened_preview_page(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QMenu

        img1 = np.full((600, 450, 3), 240, dtype=np.uint8)
        img2 = np.full((600, 450, 3), 225, dtype=np.uint8)
        self.win.doc_manager.add_scanned_image(img1)
        self.win.doc_manager.add_scanned_image(img2)
        self.win.refresh_sidebar_pages(select_last=True, incremental=False)

        captured_menus = []

        def fake_menu_exec(menu_self, _pos):
            captured_menus.append([a.text() for a in menu_self.actions() if a.text()])
            return None

        # Select Page 1 in sidebar & open menu on Page 1
        item0 = self.win.sidebar_page_list.item(0)
        rect0 = self.win.sidebar_page_list.visualItemRect(item0)
        with patch.object(QMenu, "exec", fake_menu_exec):
            self.win._on_sidebar_context_menu(rect0.center())
        self.assertIn("Delete Image (Page 1)", captured_menus[-1])
        self.assertIn("Replace Image (Live Preview) — Page 1", captured_menus[-1])
        self.assertIn("Discard && Rescan Page 1", captured_menus[-1])

        # Open Page 2 preview & right-click preview -> actions target Page 2 only
        self.win._show_sidebar_page_inline(1)
        with patch.object(QMenu, "exec", fake_menu_exec):
            self.win._on_inline_preview_context_menu(self.win.inline_page_viewer.rect().center())
        self.assertIn("Delete Image (Page 2)", captured_menus[-1])
        self.assertIn("Replace Image (Live Preview) — Page 2", captured_menus[-1])
        self.assertIn("Discard && Rescan Page 2", captured_menus[-1])

    def test_inline_preview_live_camera_feed_and_replace_in_place(self):
        img1 = np.full((500, 380, 3), 240, dtype=np.uint8)
        cv2.putText(img1, "ORIG 1", (60, 240), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 2)
        repl = np.full((500, 380, 3), 215, dtype=np.uint8)
        cv2.putText(repl, "NEW 1", (60, 240), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 2)
        repl_path = os.path.join(self.tmpdir.name, "repl.jpg")
        cv2.imwrite(repl_path, repl)

        p1 = self.win.doc_manager.add_scanned_image(img1)[0]
        self.win.refresh_sidebar_pages(select_last=True, incremental=False)
        self.win.has_active_camera = lambda: True
        self.win.last_frame_time = 123.0
        self.win.last_frame_raw = repl.copy()

        # Click image -> shows single Current Page Image only (Live Camera Feed hidden until Retake clicked)
        self.win._on_sidebar_page_clicked(self.win.sidebar_page_list.item(0))
        self.assertFalse(self.win._inline_retake_active)
        self.assertTrue(self.win.inline_box_live.isHidden())
        self.assertFalse(self.win.btn_inline_start_retake.isHidden())
        self.assertTrue(self.win.btn_inline_recapture.isHidden())
        self.assertFalse(self.win._inline_live_cam_timer.isActive())

        # Click Retake -> reveals Live Camera Feed + capture/replace options
        self.win._enter_inline_retake_mode()
        self.assertTrue(self.win._inline_retake_active)
        self.assertFalse(self.win.inline_box_live.isHidden())
        self.assertTrue(self.win.btn_inline_start_retake.isHidden())
        self.assertFalse(self.win.btn_inline_recapture.isHidden())
        self.assertEqual(self.win.inline_preview_stack.currentIndex(), 0)
        self.assertEqual(self.win.lbl_inline_live_hdr.text(), "LIVE CAMERA FEED")
        self.assertFalse(self.win.inline_live_camera._is_camera_offline)
        self.assertFalse(self.win.btn_inline_replace.isEnabled())

        # Stage capture -> switches right pane to preview & enables Replace Page
        self.win._display_inline_staged_preview(repl_path)
        self.assertEqual(self.win.inline_preview_stack.currentIndex(), 1)
        self.assertEqual(self.win.lbl_inline_live_hdr.text(), "NEWLY CAPTURED PAGE (PREVIEW)")
        self.assertTrue(self.win.btn_inline_replace.isEnabled())

        # Replace Page -> updates page in-place & returns to single-page preview
        self.win._on_inline_replace_clicked()
        self.assertEqual(len(self.win.doc_manager.pages), 1)
        self.assertEqual(self.win.doc_manager.pages[0].processed_path, repl_path)
        self.assertFalse(self.win._inline_retake_active)
        self.assertTrue(self.win.inline_box_live.isHidden())
        self.assertIsNot(self.win.doc_manager.pages[0].raw_path, None)

        self.win._close_inline_page_preview()
        self.assertFalse(self.win._inline_live_cam_timer.isActive())


if __name__ == "__main__":
    unittest.main()
