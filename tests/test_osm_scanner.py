"""
Unit & Integration Tests for OSM Scanner Engine
"""

import os
import shutil
import tempfile
import unittest
import numpy as np
import cv2

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.connection import get_db_connection
from services.file_loader import FileLoader
from services.barcode_reader import BarcodeReader
from services.page_number_validator import PageNumberValidator
from utils.pdf_generator import PDFGenerator
from czur_app.czur_image_processor import CZURImageProcessor
from czur_app.document_manager import DocumentManager


class TestOSMScanner(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.db = get_db_connection()

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_dpi_quality_and_brightness(self):
        """Verify image brightness adjustment, DPI scaling, and quality compression controls."""
        # 1. Brightness Adjustment
        base_img = np.full((100, 100, 3), 120, dtype=np.uint8)
        brighter = CZURImageProcessor.adjust_brightness_contrast(base_img, brightness=40)
        darker = CZURImageProcessor.adjust_brightness_contrast(base_img, brightness=-40)
        self.assertGreater(float(np.mean(brighter)), float(np.mean(base_img)))
        self.assertLess(float(np.mean(darker)), float(np.mean(base_img)))

        # 2. DPI Scaling
        scaled_150 = CZURImageProcessor.scale_image_dpi(base_img, target_dpi=150, base_dpi=300)
        self.assertEqual(scaled_150.shape[:2], (50, 50))
        scaled_600 = CZURImageProcessor.scale_image_dpi(base_img, target_dpi=600, base_dpi=300)
        self.assertEqual(scaled_600.shape[:2], (200, 200))

        # 3. DocumentManager with custom DPI, Quality, and Brightness
        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "dm_scans"))
        dm.dpi = 200
        dm.quality = 85
        dm.brightness = 15
        pages = dm.add_scanned_image(base_img)
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0].dpi, 200)
        self.assertEqual(pages[0].quality, 85)
        self.assertEqual(pages[0].brightness, 15)

        pdf_path = os.path.join(self.test_dir, "test_custom_quality.pdf")
        ok_pdf = dm.export_pdf(pdf_path, dpi=200, quality=80, brightness=10)
        self.assertTrue(ok_pdf)
        self.assertTrue(os.path.exists(pdf_path))
        self.assertGreater(os.path.getsize(pdf_path), 100)

        # 4. PDFGenerator with custom DPI, Quality, and Brightness
        booklet_dir = os.path.join(self.test_dir, "booklet_dpi")
        os.makedirs(booklet_dir, exist_ok=True)
        img_p = os.path.join(booklet_dir, "page_01.jpg")
        cv2.imwrite(img_p, base_img)

        out_pdf_dir = os.path.join(self.test_dir, "output_dpi")
        success, msg, _, pdf_rep = PDFGenerator.generate_pdf_per_folder_with_page_validation(
            input_folder=booklet_dir,
            output_folder=out_pdf_dir,
            project_name="TEST_PROJ",
            barcode_prefix="TEST",
            template_config={"total_pages": 1, "skip_pages": 0},
            validate_page_numbers=False,
            dpi=150,
            quality=75,
            brightness=20
        )
        self.assertTrue(success, f"PDF generation failed: {msg}")
        self.assertTrue(os.path.exists(pdf_rep["pdf_location"]))

    def test_database_and_templates(self):
        """Verify database initialization, template listing, saving, and pdf records."""
        templates = self.db.get_templates()
        self.assertGreater(len(templates), 0, "Default templates should be seeded.")

        # Save new template
        tid = self.db.save_template({
            "template_name": "Test Template 4P",
            "total_pages": 4,
            "skip_pages": 0,
            "page_no_position": "100,100,200,100",
            "barcode_dimensions": "100,100,200,100",
            "page_dimension": "A4"
        })
        self.assertIsNotNone(tid)

        saved_t = self.db.get_template_by_id(tid)
        self.assertIsNotNone(saved_t)
        self.assertEqual(saved_t["template_name"], "Test Template 4P")
        self.assertEqual(saved_t["total_pages"], 4)

        # Test insert PDF record
        rec_id = self.db.insert_pdf_record(
            pdf_name="TEST-B001.pdf",
            pdf_location="/tmp/TEST-B001.pdf",
            generated_barcode="MATH-TEST-B001",
            inbuilt_barcode="B001",
            total_pages=4,
            status="VALID"
        )
        self.assertIsNotNone(rec_id)

        # Search record
        records = self.db.get_pdf_records(search_query="MATH-TEST")
        self.assertTrue(any(r["generated_barcode"] == "MATH-TEST-B001" for r in records))

        # Sync to server Scripts table
        self.db.sync_with_mysql()

        # Search script record in server Scripts table
        script_rec = self.db.get_script_by_barcode("MATH-TEST-B001")
        self.assertIsNotNone(script_rec, "Script record should be retrieved from pdf_records.")
        self.assertEqual(script_rec["GeneratedBarcode"], "MATH-TEST-B001")
        self.assertEqual(script_rec["InBuiltBarcode"], "B001")
        self.assertIn(script_rec["Status"], ["VALID", "pending", "allocated"])

    def test_barcode_reader_and_generator(self):
        """Verify barcode generation and parsing."""
        tracking_bc = BarcodeReader.format_tracking_barcode("EXAM2026", "STUDENT_999", 1)
        self.assertEqual(tracking_bc, "EXAM2026-STUDENT_999-P01")

        # Generate barcode image
        bc_img = BarcodeReader.generate_barcode_image("12345678")
        self.assertIsNotNone(bc_img)

        # Parse ROI
        roi = BarcodeReader.parse_roi("1850, 150, 300, 150")
        self.assertEqual(roi, (1850, 150, 300, 150))

    def test_page_number_extractor(self):
        """Verify regex extraction and OCR error correction of page numbers."""
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("Page 5"), 5)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("5 / 32"), 5)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("Page No: 12"), 12)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("08"), 8)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("- 14 -"), 14)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("[ 5 ]"), 5)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("| 1 |"), 1)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("Page 5 of 32"), 5)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("page no. 18"), 18)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("Page l"), 1) # letter l -> 1
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("Page O5"), 5) # letter O -> 05 -> 5
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("Page S"), 5) # letter S -> 5

    def test_sequence_validation_and_pdf_generation(self):
        """Create synthetic booklet images and verify end-to-end PDF generation & validation."""
        booklet_dir = os.path.join(self.test_dir, "booklet_101")
        os.makedirs(booklet_dir, exist_ok=True)

        image_paths = []
        for i in range(1, 4):
            img = np.ones((800, 600, 3), dtype=np.uint8) * 255
            # Draw page number text in top right
            cv2.putText(img, f"Page {i}", (420, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
            cv2.putText(img, f"Answer Sheet Page {i} Content", (50, 400), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (50, 50, 50), 1)
            img_path = os.path.join(booklet_dir, f"page_{i:02d}.jpg")
            cv2.imwrite(img_path, img)
            image_paths.append(img_path)

        # Test FileLoader
        loaded_imgs = FileLoader.get_booklet_images(booklet_dir)
        self.assertEqual(len(loaded_imgs), 3)

        # Test PDF Generator
        out_pdf_dir = os.path.join(self.test_dir, "output")
        success, msg, val_rep, pdf_rep = PDFGenerator.generate_pdf_per_folder_with_page_validation(
            input_folder=booklet_dir,
            output_folder=out_pdf_dir,
            project_name="TEST_PROJ",
            barcode_prefix="TEST",
            template_config={
                "total_pages": 3,
                "skip_pages": 0,
                "page_no_position": "350,20,230,100"
            },
            validate_page_numbers=False # Test fast PDF assembly first
        )

        self.assertTrue(success, f"PDF generation failed: {msg}")
        self.assertTrue(os.path.exists(pdf_rep["pdf_location"]))
        self.assertGreater(os.path.getsize(pdf_rep["pdf_location"]), 500)

    def test_authentication_and_permissions(self):
        """Verify user authentication, password hashing, and permission checks."""
        from services.auth_manager import AuthManager

        auth = AuthManager.get_instance()

        # 1. Test Admin Login
        success, msg, user = auth.login("admin@osm.com", "Admin@123")
        self.assertTrue(success, f"Admin login should succeed: {msg}")
        self.assertEqual(user["RoleName"].lower(), "admin")
        self.assertTrue(auth.is_admin())
        self.assertTrue(auth.has_permission("CREATE_PROJECT"))
        self.assertTrue(auth.has_permission("MANAGE_SETTINGS"))
        self.assertTrue(auth.has_permission("SCANNER_CONTROL"))

        # 2. Test Invalid Password
        bad_success, bad_msg, _ = auth.login("admin@osm.com", "WrongPassword123")
        self.assertFalse(bad_success)

        # 3. Test Operator Login
        op_success, op_msg, op_user = auth.login("operator@osm.com", "Operator@123")
        self.assertTrue(op_success, f"Operator login should succeed: {op_msg}")
        self.assertTrue(auth.is_operator())
        self.assertTrue(auth.has_permission("SCANNER_CONTROL") or auth.has_permission("CREATE_SCRIPT"))


if __name__ == "__main__":
    unittest.main()
