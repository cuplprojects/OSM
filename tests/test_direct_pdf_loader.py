"""
Unit test for DirectPDFWorker and PDFProcessingLoaderDialog
"""

import os
import shutil
import tempfile
import unittest
import numpy as np
import cv2

from PyQt6.QtWidgets import QApplication
from czur_app.document_manager import DocumentManager
from czur_app.ui.osm_scanner_view import DirectPDFWorker, PDFProcessingLoaderDialog, OSMScannerView
from database.connection import get_db_connection


class TestDirectPDFLoader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.db = get_db_connection()

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_loader_dialog_initialization(self):
        """Verify PDFProcessingLoaderDialog properties and methods."""
        dlg = PDFProcessingLoaderDialog(title="Testing PDF Loader")
        self.assertEqual(dlg.windowTitle(), "Testing PDF Loader")
        self.assertIsNotNone(dlg.progress_bar)
        self.assertIsNotNone(dlg.lbl_status)

        # Test setting status
        dlg.set_status("Analyzing scan pages...", current=1, total=5)
        self.assertEqual(dlg.lbl_status.text(), "Analyzing scan pages...")
        self.assertEqual(dlg.progress_bar.value(), 1)
        self.assertEqual(dlg.progress_bar.maximum(), 5)
        print("  [OK] PDFProcessingLoaderDialog initialized and updated successfully")

    def test_osm_scanner_view_inline_loader_and_button(self):
        """Verify OSMScannerView has direct_pdf_loader and button loading states."""
        dm = DocumentManager()
        view = OSMScannerView(dm)
        self.assertTrue(hasattr(view, "direct_pdf_loader"))
        self.assertTrue(hasattr(view, "btn_gen_pdf_direct"))
        self.assertFalse(view.direct_pdf_loader.isVisible())

        # Test UI reset
        view._reset_direct_pdf_ui()
        self.assertTrue(view.btn_gen_pdf_direct.isEnabled())
        self.assertIn("Create PDF", view.btn_gen_pdf_direct.text())
        print("  [OK] OSMScannerView inline loader and direct PDF button state verified")


if __name__ == "__main__":
    unittest.main()
