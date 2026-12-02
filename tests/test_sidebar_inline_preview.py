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


if __name__ == "__main__":
    unittest.main()
