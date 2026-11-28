import unittest
import os
import shutil
import tempfile
import numpy as np
from PyQt6.QtWidgets import QApplication
from czur_app.ui.visual_template_editor import VisualTemplateEditorDialog, TemplateLiveScanDialog


class TestTemplateLiveScan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.editor = VisualTemplateEditorDialog(template_data=None)

    def tearDown(self):
        self.editor.close()

    def test_live_scan_button_exists(self):
        """Verifies that the Live Scan button is present in the editor toolbar alongside Load Sample."""
        self.assertTrue(hasattr(self.editor, "btn_live_scan"))
        self.assertEqual(self.editor.btn_live_scan.text(), "Live Scan")
        self.assertTrue(hasattr(self.editor, "btn_load_img"))
        self.assertEqual(self.editor.btn_load_img.text(), "Load Sample")

    def test_live_scan_capture_single_page(self):
        """Verifies TemplateLiveScanDialog captures a single page and stages it for the editor canvas."""
        dlg = TemplateLiveScanDialog(main_window=None, parent=self.editor)
        # Mock incoming frame
        mock_frame = np.ones((1080, 1920, 3), dtype=np.uint8) * 220
        dlg._last_raw_frame = mock_frame
        dlg.combo_scan_mode.setCurrentIndex(0)  # Single page

        dlg._on_capture_clicked()

        self.assertGreaterEqual(len(dlg.captured_file_paths), 1)
        first_path = dlg.captured_file_paths[0]
        self.assertTrue(os.path.exists(first_path))

        # Simulate loading into editor
        self.editor.sample_page_files = [first_path]
        self.editor.current_sample_page_idx = 0
        self.editor._update_sample_page_display()

        self.assertEqual(len(self.editor.sample_page_files), 1)
        self.assertIn("Page 1 of 1", self.editor.lbl_page_indicator.text())
        dlg.close()

    def test_live_scan_capture_facing_spread(self):
        """Verifies book mode splits into left and right sample pages."""
        dlg = TemplateLiveScanDialog(main_window=None, parent=self.editor)
        mock_frame = np.ones((1080, 1920, 3), dtype=np.uint8) * 220
        dlg._last_raw_frame = mock_frame
        # Select Facing Spread (book)
        idx_book = dlg.combo_scan_mode.findData("book")
        self.assertGreaterEqual(idx_book, 0)
        dlg.combo_scan_mode.setCurrentIndex(idx_book)

        dlg._on_capture_clicked()

        self.assertEqual(len(dlg.captured_file_paths), 2)
        for p in dlg.captured_file_paths:
            self.assertTrue(os.path.exists(p))
        dlg.close()


if __name__ == "__main__":
    unittest.main()
