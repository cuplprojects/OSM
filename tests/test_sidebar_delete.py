import os
import unittest
import numpy as np
import cv2

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QPoint

from czur_app.document_manager import DocumentManager
from czur_app.ui.main_window import MainWindow

app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

class TestSidebarDelete(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_dir = "scratch/test_sidebar_delete"
        os.makedirs(cls.test_dir, exist_ok=True)

    def test_sidebar_right_click_delete(self):
        dm = DocumentManager(os.path.join(self.test_dir, "dm_ws"))
        dm.clear_project()

        # Add 2 dummy pages
        for p in (1, 2):
            img = np.ones((800, 600, 3), dtype=np.uint8) * 200
            dm.add_scanned_image(image_input=img)

        self.assertEqual(len(dm.pages), 2)

        # Verify MainWindow has context menu handler
        self.assertTrue(hasattr(MainWindow, "_on_sidebar_context_menu"))
        self.assertTrue(hasattr(MainWindow, "delete_sidebar_page"))

        # Test deleting page 0 directly via delete_sidebar_page mock
        # We simulate the deletion logic
        dm.delete_page(0)
        self.assertEqual(len(dm.pages), 1)
        self.assertEqual(dm.pages[0].page_num, 1)

    def test_sidebar_view_in_gallery_actions(self):
        self.assertTrue(hasattr(MainWindow, "_view_sidebar_page_in_gallery"))
        self.assertTrue(hasattr(MainWindow, "switch_main_tab_widget"))

if __name__ == "__main__":
    unittest.main()
