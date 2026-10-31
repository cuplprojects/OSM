"""
Unit and integration tests for Enhanced CZUR OCR Engine & Interactive OCR Studio
"""

import os
import shutil
import tempfile
import unittest
import numpy as np
import cv2

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QPixmap, QImage

from czur_app.czur_ocr_engine import CZUROCREngine, OCRBlock, is_cuda_available, get_ocr_device_name
from czur_app.document_manager import DocumentManager
from czur_app.ui.ocr_view import OCRInspectorWidget, InteractiveOCRCanvas


class TestOCREngineAndStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.doc_manager = DocumentManager(workspace_dir=self.test_dir)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_cuda_and_device_info(self):
        """Verify device detection and naming."""
        engine = CZUROCREngine(['en'])
        dev_info = engine.device_info
        self.assertIn("use_gpu", dev_info)
        self.assertIn("device_name", dev_info)
        self.assertIn("cuda_available", dev_info)
        print(f"  [OK] Device info detected: {dev_info['device_name']} (GPU: {dev_info['use_gpu']})")

    def test_image_preprocessing_pipeline(self):
        """Verify deskew, shadow suppression, CLAHE, and sharpening."""
        # Create an artificial skewed image
        img = np.ones((500, 700, 3), dtype=np.uint8) * 230
        cv2.putText(img, "CZUR OCR TEST TEXT LINE", (60, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)

        angle = CZUROCREngine.estimate_deskew_angle(img)
        self.assertIsInstance(angle, float)

        deskewed = CZUROCREngine.deskew_image(img, 2.5)
        self.assertEqual(deskewed.shape, img.shape)

        preproc = CZUROCREngine.preprocess_image(img, enhance=True)
        self.assertEqual(len(preproc.shape), 2)
        self.assertEqual(preproc.shape[:2], img.shape[:2])

        bin_img = CZUROCREngine.binarize_adaptive(img)
        self.assertEqual(bin_img.shape[:2], img.shape[:2])
        print("  [OK] Image preprocessing stages (deskew, CLAHE, unsharp, adaptive threshold) verified")

    def test_reading_order_reconstruction(self):
        """Verify arbitrary bounding boxes get sorted into natural reading order lines."""
        raw_items = [
            ([[80, 60], [200, 60], [200, 95], [80, 95]], "OFFICIAL", 0.99),
            ([[210, 60], [500, 60], [500, 95], [210, 95]], "RECORD", 0.95),
            ([[80, 150], [300, 150], [300, 185], [80, 185]], "Candidate Name:", 0.98),
            ([[310, 150], [500, 150], [500, 185], [310, 185]], "Sarvagya Singh", 0.96),
        ]

        full_text, sorted_blocks, lines_meta, paras_meta = CZUROCREngine.reconstruct_reading_order(raw_items)
        self.assertEqual(len(lines_meta), 2)
        self.assertEqual(lines_meta[0]["text"], "OFFICIAL RECORD")
        self.assertEqual(lines_meta[1]["text"], "Candidate Name: Sarvagya Singh")
        self.assertEqual(len(sorted_blocks), 4)
        print("  [OK] Reading order sorting verified: accurately unified into 2 coherent lines")

    def test_ocr_recognition_end_to_end(self):
        """Verify end-to-end OCR recognition on generated test document."""
        img = np.ones((600, 900, 3), dtype=np.uint8) * 245
        cv2.putText(img, "CONFIDENTIAL EXAM PAPER", (80, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 2)
        cv2.putText(img, "Course Code: CS-101", (80, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 20), 2)

        engine = CZUROCREngine(['en'])
        res = engine.recognize_text(img, mode="fast")

        self.assertTrue(res["success"])
        self.assertIn("CONFIDENTIAL", res["full_text"])
        self.assertGreater(len(res["blocks"]), 0)
        self.assertIn("statistics", res)
        self.assertGreater(res["statistics"]["avg_confidence"], 0.5)
        print(f"  [OK] End-to-end OCR recognized {len(res['blocks'])} blocks with avg conf {res['statistics']['avg_confidence']*100:.1f}%")

    def test_interactive_ocr_canvas_and_widget(self):
        """Verify OCRInspectorWidget UI initialization and canvas features."""
        # Add a page to document manager
        img = np.ones((500, 700, 3), dtype=np.uint8) * 240
        cv2.putText(img, "Page One Test Document", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (10, 10, 10), 2)
        self.doc_manager.add_scanned_image(img)

        widget = OCRInspectorWidget(self.doc_manager)
        self.assertIsNotNone(widget.canvas)
        self.assertIsNotNone(widget.text_edit)

        # Load page
        widget.load_page(0)
        self.assertEqual(widget.current_page_idx, 0)
        self.assertIn("Page 1 of 1", widget.lbl_page_counter.text())

        # Test canvas zoom
        old_zoom = widget.canvas._zoom_factor
        widget.canvas.zoom_in()
        self.assertGreater(widget.canvas._zoom_factor, old_zoom)
        widget.canvas.reset_view()
        self.assertEqual(widget.canvas._zoom_factor, 1.0)

        # Test search query synchronization
        widget.search_box.setText("Test")
        self.assertEqual(widget.canvas._search_query, "test")

        print("  [OK] OCRInspectorWidget & InteractiveOCRCanvas controls and synchronization verified")


if __name__ == "__main__":
    unittest.main()
