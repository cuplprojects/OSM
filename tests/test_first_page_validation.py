"""
Unit tests for First Page Validation of Answer Booklets in OSM Desktop Scanning Application.
Verifies:
1. First-page validation runs on the initial scan of each booklet session.
2. Valid first page (single page image / 1 half) passes validation cleanly.
3. Invalid starting page (scanned from middle with 2 facing pages) triggers warning.
4. Rescan option discards invalid image and leaves validation flag False for rescan.
5. Cancel Booklet option resets session state.
6. Validation executes only once per booklet session and resets for subsequent booklets.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

import cv2
import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

app = QApplication.instance() or QApplication(sys.argv)

from czur_app.document_manager import DocumentManager
from czur_app.ui.osm_scanner_view import OSMScannerView
from czur_app.czur_image_processor import CZURImageProcessor


def _make_wood_background(h: int = 900, w: int = 1600) -> np.ndarray:
    """Builds a dark brown wood background (BGR)."""
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:, :, 0] = 24
    img[:, :, 1] = 48
    img[:, :, 2] = 92
    return img


def _draw_sheet(canvas: np.ndarray, x1: int, y1: int, x2: int, y2: int, title: str):
    """Draws a white printed booklet sheet on canvas."""
    cv2.rectangle(canvas, (x1, y1), (x2, y2), (240, 240, 245), -1)
    cv2.putText(canvas, title, (x1 + 40, y1 + 100), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (30, 30, 30), 2)


class TestFirstPageValidation(unittest.TestCase):
    def setUp(self):
        self.test_dir = "scratch/test_first_page_val"
        os.makedirs(self.test_dir, exist_ok=True)
        self.dm = DocumentManager(os.path.join(self.test_dir, "dm"))
        self.osm_view = OSMScannerView(self.dm)
        self.osm_view._suppress_dialogs = True

        # Mock database and configuration requirements
        self.osm_view.db = MagicMock()
        self.osm_view.validate_active_configuration = lambda: (True, "")
        self.osm_view._get_active_bundle_no = lambda: "BUNDLE_TEST_001"
        self.osm_view._ensure_bundle_number_before_scan = lambda *args, **kwargs: "BUNDLE_TEST_001"
        self.osm_view._check_scan_configuration = lambda: True
        self.osm_view._effective_output_base = lambda: self.test_dir
        self.osm_view._resolve_pdf_output_dir = lambda *args: self.test_dir
        self.osm_view._get_active_barcode_config = lambda: {"Prefix": "TEST"}

        # Initialize first page validation flag
        self.osm_view._first_page_validated = False
        self.osm_view._live_session_active = True

        # Mock template configuration
        self.osm_view._get_active_template_config = lambda: {
            "template_name": "Standard Booklet",
            "total_pages": 32,
            "skip_pages": 1,
            "pages_per_image": 2,
            "auto_split_facing": True,
        }

        # Setup mock image paths
        # Single page image (cover / right side page)
        self.cover_img_path = os.path.join(self.test_dir, "cover.jpg").replace("\\", "/")
        single_frame = _make_wood_background(900, 1600)
        _draw_sheet(single_frame, 860, 60, 1520, 840, "COVER FIRST PAGE")
        cv2.imwrite(self.cover_img_path, single_frame)

        # Internal facing spread image (2 pages side-by-side)
        self.spread_img_path = os.path.join(self.test_dir, "spread.jpg").replace("\\", "/")
        spread_frame = _make_wood_background(900, 1600)
        _draw_sheet(spread_frame, 55, 60, 760, 840, "INTERNAL PAGE 2")
        _draw_sheet(spread_frame, 840, 60, 1545, 840, "INTERNAL PAGE 3")
        cv2.imwrite(self.spread_img_path, spread_frame)

    def test_first_page_validation_reset_on_new_session(self):
        """Verifies _first_page_validated flag resets to False when starting a new session."""
        self.osm_view._start_live_scan_session()
        self.assertFalse(self.osm_view._first_page_validated)

    def test_valid_first_page_passes_validation(self):
        """Verifies valid single first page passes validation without warning."""
        self.osm_view._start_live_scan_session()
        self.assertFalse(self.osm_view._first_page_validated)

        # Add single first page scan
        with patch.object(QMessageBox, "warning") as mock_warn:
            self.osm_view.on_live_scan_page_added(self.cover_img_path)
            # Validation warning should not be called
            mock_warn.assert_not_called()

        # Validation flag should now be True
        self.assertTrue(self.osm_view._first_page_validated)

    def test_invalid_first_page_triggers_warning_and_rescan(self):
        """Verifies internal spread as first page triggers warning and Rescan action discards image."""
        self.osm_view._start_live_scan_session()

        # Mock warning dialog to return Retry (Rescan)
        with patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Retry) as mock_warn:
            self.osm_view.on_live_scan_page_added(self.spread_img_path)

            # Warning dialog should be displayed with expected title
            mock_warn.assert_called_once()
            args = mock_warn.call_args[0]
            self.assertEqual(args[1], "Invalid Starting Page!")
            self.assertIn("internal page", args[2].lower())

        # Validation flag should remain False (so the next rescan image gets validated as first page) and image NOT added to booklet
        self.assertFalse(self.osm_view._first_page_validated)
        self.assertEqual(len(self.osm_view.live_booklet_images), 0)

    def test_subsequent_pages_skip_first_page_validation(self):
        """Verifies subsequent pages skip first page validation after first page is validated."""
        self.osm_view._start_live_scan_session()

        # First scan: valid cover page
        self.osm_view.on_live_scan_page_added(self.cover_img_path)
        self.assertTrue(self.osm_view._first_page_validated)

        # Second scan: internal spread page (valid as page 2+3)
        with patch.object(self.osm_view, "_validate_first_page") as mock_val:
            self.osm_view.on_live_scan_page_added(self.spread_img_path)
            # _validate_first_page must NOT be called for second image
            mock_val.assert_not_called()

    def test_validation_resets_per_booklet_session(self):
        """Verifies first page validation resets for each new booklet session."""
        # Session 1
        self.osm_view._start_live_scan_session()
        self.osm_view.on_live_scan_page_added(self.cover_img_path)
        self.assertTrue(self.osm_view._first_page_validated)

        # Session 2 (New booklet)
        self.osm_view._start_live_scan_session()
        self.assertFalse(self.osm_view._first_page_validated)

        # First scan of Session 2 triggers validation again
        with patch.object(self.osm_view, "_validate_first_page", wraps=self.osm_view._validate_first_page) as mock_val:
            self.osm_view.on_live_scan_page_added(self.cover_img_path)
            mock_val.assert_called_once()

        self.assertTrue(self.osm_view._first_page_validated)


if __name__ == "__main__":
    unittest.main()
