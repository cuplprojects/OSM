"""
Unit & Integration Tests for OSM Scanner Engine
"""

import hashlib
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
        # Enclosures, circled digits, and bracket OCR error recovery
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("[ 1 ]"), 1)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("[ 14 ]"), 14)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("(28)"), 28)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("(29)"), 29)
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("34", expected_page=14), 14) # bracket [ misread as 3
        self.assertEqual(PageNumberValidator.extract_page_number_from_text("28  9", expected_page=28), 28)

    def test_page_number_candidate_rois_and_scaling(self):
        """Verify proportional coordinate scaling and 2-page spread ROI projections."""
        # 1. Dimension parser
        self.assertEqual(PageNumberValidator.parse_dimensions("2193x2922"), (2193, 2922))
        self.assertEqual(PageNumberValidator.parse_dimensions("A4"), (2193, 2922))
        self.assertEqual(PageNumberValidator.parse_dimensions((1920, 1080)), (1920, 1080))

        # 2. 2-Page Landscape spread (1920x1080) with single-page portrait template (2193x2922)
        # Template bottom center: x:1006, y:2704, w:301, h:162
        cands_even = PageNumberValidator.compute_candidate_rois(
            img_shape=(1080, 1920),
            page_no_position="x:1006, y:2704, width:301, height:162",
            template_dimension="2193x2922",
            expected_page=12  # even -> left page first
        )
        cand_names_even = [c[0] for c in cands_even]
        self.assertIn("tpl_left", cand_names_even)
        self.assertIn("tpl_right", cand_names_even)
        # For even expected page, left page candidate comes first
        self.assertLess(cand_names_even.index("tpl_left"), cand_names_even.index("tpl_right"))

        # 3. For odd expected page, right page candidate comes first
        cands_odd = PageNumberValidator.compute_candidate_rois(
            img_shape=(1080, 1920),
            page_no_position="x:1006, y:2704, width:301, height:162",
            template_dimension="2193x2922",
            expected_page=13  # odd -> right page first
        )
        cand_names_odd = [c[0] for c in cands_odd]
        self.assertLess(cand_names_odd.index("tpl_right"), cand_names_odd.index("tpl_left"))

        # 4. Fallback search bands are present
        self.assertTrue(any("fb_" in name for name in cand_names_odd))

        # 5. End-to-end OCR test on real scan if available on this machine
        real_scan_p1 = r"C:\Users\Sarvagya Singh\CZUR_Scans\processed\proc_20261113_153905_859.jpg"
        if os.path.exists(real_scan_p1):
            tpl_cfg = {
                "page_dimension": "2193x2922",
                "page_no_position": "x:1006, y:2704, width:301, height:162"
            }
            res_12 = PageNumberValidator.read_page_number_from_image(real_scan_p1, expected_page=12, template_config=tpl_cfg)
            self.assertTrue(res_12["success"])
            self.assertEqual(res_12["page_number"], 12)

            res_13 = PageNumberValidator.read_page_number_from_image(real_scan_p1, expected_page=13, template_config=tpl_cfg)
            self.assertTrue(res_13["success"])
            self.assertEqual(res_13["page_number"], 13)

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

    def test_first_scan_then_generate_pdf_and_on_the_go_project_scan(self):
        """
        Verify:
        1. Standard scanning: first scan pages, then generate PDF.
        2. Project configuration validation: enforce configuration before scanning.
        3. Configured scanning: check configuration on scanning and create PDF on the go.
        """
        from PyQt6.QtWidgets import QApplication
        from czur_app.ui.osm_scanner_view import OSMScannerView

        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        # =====================================================================
        # 1. Standard Scanning: First Scan Pages, Then Generate PDF
        # =====================================================================
        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "standard_scans"))
        img1 = np.full((600, 800, 3), 250, dtype=np.uint8)
        img2 = np.full((600, 800, 3), 240, dtype=np.uint8)
        cv2.putText(img1, "Page 1 Content", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
        cv2.putText(img2, "Page 2 Content", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)

        # Scan page 1 and page 2 first
        p1 = dm.add_scanned_image(img1)
        p2 = dm.add_scanned_image(img2)
        self.assertEqual(len(dm.pages), 2)

        # After scanning, generate PDF
        standard_pdf_path = os.path.join(self.test_dir, "standard_output.pdf")
        ok_pdf = dm.export_pdf(standard_pdf_path)
        self.assertTrue(ok_pdf, "Standard PDF generation should succeed after scanning")
        self.assertTrue(os.path.exists(standard_pdf_path))
        self.assertGreater(os.path.getsize(standard_pdf_path), 500)

        # =====================================================================
        # 2. Check Configuration Before Scanning (Enforce Configure Project)
        # =====================================================================
        osm_view = OSMScannerView(dm)

        # Clear project/template to test configuration requirement
        osm_view.combo_project_select.clear()
        is_configured, err = osm_view.validate_active_configuration()
        self.assertFalse(is_configured, "Unconfigured project must fail validation")
        self.assertIn("project", err.lower())

        # =====================================================================
        # 3. Configure Project & Start Scanning Session
        # =====================================================================
        # Re-populate project
        osm_view._load_masters_data()
        projects = self.db.get_projects()
        if not projects:
            self.db.save_project({"project_name": "Test Examination Project", "subject_code": "EXAM101"})
            projects = self.db.get_projects()

        osm_view.combo_project_select.setCurrentIndex(0)
        proj_id = osm_view.combo_project_select.currentData()
        self.assertIsNotNone(proj_id)

        # Ensure valid template, barcode, and output folder
        tid = self.db.save_template({
            "template_name": "Test Valid Live 2P",
            "total_pages": 2,
            "skip_pages": 0,
            "page_range": "1-2",
            "page_no_position": "100,100,200,100",
            "barcode_dimensions": "100,100,200,100",
            "page_dimension": "A4"
        })
        osm_view._load_masters_data()
        idx_tpl = osm_view.combo_template.findData(tid)
        if idx_tpl != -1:
            osm_view.combo_template.setCurrentIndex(idx_tpl)
        else:
            osm_view.combo_template.setCurrentIndex(0)

        barcodes = self.db.get_barcodes()
        self.assertGreater(len(barcodes), 0)
        osm_view.combo_barcode.setCurrentIndex(0)

        out_live_dir = os.path.join(self.test_dir, "live_copies")
        osm_view.txt_config_output_folder.setText(out_live_dir)

        # Verify configuration is now valid
        is_cfg_valid, cfg_err = osm_view.validate_active_configuration()
        self.assertTrue(is_cfg_valid, f"Project should be valid after configuration: {cfg_err}")

        # Start live scan session (compulsory bundle number entered first)
        osm_view.txt_live_bundle_no.setText("BND-LIVE-01")
        osm_view._suppress_dialogs = True
        osm_view._start_live_scan_session()
        osm_view._suppress_dialogs = False
        self.assertTrue(osm_view._live_session_active, "Live session should be active after configuration")
        live_pdf_path = osm_view._live_session_pdf_path
        self.assertIsNotNone(live_pdf_path)

        # =====================================================================
        # 4. On Scanning Check Configuration & Create PDF On The Go
        # =====================================================================
        scan_file_1 = os.path.join(self.test_dir, "live_scan_p1.jpg")
        scan_file_2 = os.path.join(self.test_dir, "live_scan_p2.jpg")
        cv2.imwrite(scan_file_1, img1)
        cv2.imwrite(scan_file_2, img2)

        # Scan page 1 -> creates PDF on the go with page 1
        osm_view.on_live_scan_page_added(scan_file_1)
        self.assertEqual(len(osm_view.live_booklet_images), 1)
        self.assertTrue(os.path.exists(live_pdf_path), "PDF must be created on the go on first scan")
        size_after_p1 = os.path.getsize(live_pdf_path)
        self.assertGreater(size_after_p1, 500)

        # Scan page 2 -> updates PDF on the go with page 2
        osm_view.on_live_scan_page_added(scan_file_2)
        self.assertEqual(len(osm_view.live_booklet_images), 2)
        self.assertTrue(os.path.exists(live_pdf_path))
        size_after_p2 = os.path.getsize(live_pdf_path)
        self.assertGreater(size_after_p2, size_after_p1, "On-the-go PDF should grow with each scanned page")

        # Verify configuration checking during scan (invalidate folder to test check)
        saved_out_folder = osm_view.txt_config_output_folder.text()
        osm_view.txt_config_output_folder.setText("")
        chk_valid, chk_msg = osm_view.validate_active_configuration()
        self.assertFalse(chk_valid, "Configuration check on scanning must catch empty output folder")
        osm_view.txt_config_output_folder.setText(saved_out_folder)

        # Finalize booklet without blocking dialog -> On-The-Go session stays open for next booklet
        osm_view._compile_live_booklet(show_dialog=False)
        self.assertTrue(osm_view._live_session_active, "On-the-go PDF session should remain active after finalizing a booklet")
        self.assertEqual(len(osm_view.live_booklet_images), 0, "Booklet images should reset for the next booklet")
        self.assertIsNotNone(osm_view._live_session_pdf_path, "Fresh draft PDF path should be prepared for next booklet")

        # Explicitly closing the session resets _live_session_active to False
        osm_view._reset_live_booklet(keep_session_active=False)
        self.assertFalse(osm_view._live_session_active, "Session should close when explicitly stopped/reset")

    def test_usb_button_configuration_and_triggers(self):
        """Verify USB press-and-scan button learning, key trigger, debounce, and CZUR event handling."""
        from PyQt6.QtWidgets import QApplication, QWidget
        from PyQt6.QtGui import QKeyEvent
        from PyQt6.QtCore import QEvent, Qt, QSettings
        from czur_app.usb_button_service import USBButtonManager

        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        settings = QSettings("OSM", "CZUR_Scanner")
        orig_enabled = settings.value("usb_button_enabled", 1)
        orig_key = settings.value("usb_button_key", "F12")
        orig_cooldown = settings.value("usb_button_cooldown_ms", 800)

        try:
            settings.setValue("usb_button_enabled", 1)
            settings.setValue("usb_button_key", "F8")
            settings.setValue("usb_button_cooldown_ms", 500)
            settings.sync()

            mgr = USBButtonManager()
            mgr.start()

            triggered = []
            learned = []
            mgr.scan_triggered.connect(lambda p: triggered.append(p))
            mgr.button_learned.connect(lambda p: learned.append(p))

            dummy_w = QWidget()

            # 1. Learning mode should capture custom USB button key without triggering scan
            mgr.start_learning()
            ev_learn = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F9, Qt.KeyboardModifier.NoModifier)
            mgr.eventFilter(dummy_w, ev_learn)
            self.assertEqual(len(learned), 1)
            self.assertEqual(learned[0]["key_name"], "F9")
            self.assertEqual(len(triggered), 0)

            # 2. Pressing configured key F8 triggers scan
            ev_f8 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F8, Qt.KeyboardModifier.NoModifier)
            consumed = mgr.eventFilter(dummy_w, ev_f8)
            self.assertTrue(consumed)
            self.assertEqual(len(triggered), 1)
            self.assertEqual(triggered[0]["key"], "F8")

            # 3. Immediate second press within cooldown is debounced
            mgr.eventFilter(dummy_w, ev_f8)
            self.assertEqual(len(triggered), 1, "Debounce cooldown must suppress rapid double-triggers")

            # 4. CZUR hardware event after cooldown triggers scan
            mgr._last_trigger_ts = 0.0
            mgr.handle_czur_event({"event": "capture.hardgrab_detected", "device_id": "et18"})
            self.assertEqual(len(triggered), 2)
            self.assertEqual(triggered[1]["source"], "czur_hardware")

            mgr.stop()
        finally:
            settings.setValue("usb_button_enabled", orig_enabled)
            settings.setValue("usb_button_key", orig_key)
            settings.setValue("usb_button_cooldown_ms", orig_cooldown)
            settings.sync()

    def test_template_first_page_high_quality_and_brightness(self):
        """Verify template DPI, high quality, and Page-1-only brightness apply to Page 1 without double-brightening."""
        import numpy as np
        import cv2
        from czur_app.document_manager import DocumentManager
        from czur_app.czur_image_processor import ColorMode
        from utils.pdf_generator import PDFGenerator

        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "tpl_bright_ws"))
        tpl = {
            "template_name": "Cover Bright 600DPI",
            "total_pages": 2,
            "skip_pages": 0,
            "page_range": "1-2",
            "dpi": 600,
            "quality": 100,
            "brightness": 50,
            "brightness_pages": "1",
        }

        # Uniform gray synthetic page (value 100)
        gray_img = np.full((600, 800, 3), 100, dtype=np.uint8)

        p1 = dm.add_scanned_image(
            gray_img.copy(),
            color_mode=ColorMode.ORIGINAL,
            remove_fingers=False,
            auto_deskew=False,
            auto_crop=False,
            flatten_curve=False,
            template_config=tpl,
            auto_rotate_template=False,
            brightness=None,
            dpi=None,
            quality=None,
            target_page_num=1,
        )[0]

        p2 = dm.add_scanned_image(
            gray_img.copy(),
            color_mode=ColorMode.ORIGINAL,
            remove_fingers=False,
            auto_deskew=False,
            auto_crop=False,
            flatten_curve=False,
            template_config=tpl,
            auto_rotate_template=False,
            brightness=None,
            dpi=None,
            quality=None,
            target_page_num=2,
        )[0]

        self.assertEqual(p1.dpi, 600)
        self.assertEqual(p1.quality, 100)
        self.assertEqual(p1.brightness, 50)
        self.assertTrue(p1.template_brightness_applied)

        self.assertEqual(p2.dpi, 600)
        self.assertEqual(p2.quality, 100)
        self.assertEqual(p2.brightness, 0)
        self.assertFalse(p2.template_brightness_applied)

        img1_proc = cv2.imread(p1.processed_path)
        img2_proc = cv2.imread(p2.processed_path)
        self.assertGreater(float(np.mean(img1_proc)), float(np.mean(img2_proc)) + 30.0)

        out_pdf = os.path.join(self.test_dir, "tpl_bright.pdf")
        ok = PDFGenerator.assemble_pdf_from_images(
            image_paths=[p1.processed_path, p2.processed_path],
            output_pdf_path=out_pdf,
            barcode_value=None,
            stamp_barcode=False,
            template_config=tpl,
            skip_brightness_paths={p1.processed_path},
        )
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(out_pdf))

    def test_smart_auto_trigger_hand_detection(self):
        """Verify that smart auto-trigger strictly prevents capture when hands are resting on the page."""
        import numpy as np
        import cv2
        from czur_app.czur_image_processor import CZURImageProcessor, PageTurnDetector
        from czur_app.ui.camera_view import CameraPreviewWidget

        # 1. Test algorithm against user's actual hand-on-document image if present
        hand_img_path = r"C:\Users\Sarvagya Singh\.gemini\antigravity\brain\1bb73421-3c65-45ed-b9d5-0bb08918e5b1\.user_uploaded\media_1794561077054_20b03b8c.jpg"
        clean_img_path = r"C:\Users\Sarvagya Singh\.gemini\antigravity\brain\1bb73421-3c65-45ed-b9d5-0bb08918e5b1\.user_uploaded\media_1794481025694_d7f11137.jpg"

        if os.path.exists(hand_img_path):
            hand_img = cv2.imread(hand_img_path)
            has_hand, hand_mask, area = CZURImageProcessor.detect_hand_present(hand_img)
            self.assertTrue(has_hand, "Failed to detect hand on user sample image")
            self.assertGreater(area, 2000, "Hand blob area should be substantial")

        if os.path.exists(clean_img_path):
            clean_img = cv2.imread(clean_img_path)
            has_hand_clean, _, _ = CZURImageProcessor.detect_hand_present(clean_img)
            self.assertFalse(has_hand_clean, "False positive detected on clean ruled page")

        # Test user's camera feed with wooden desk border (no hand on page)
        user_screenshot_path = r"C:\Users\Sarvagya Singh\.gemini\antigravity\brain\1bb73421-3c65-45ed-b9d5-0bb08918e5b1\.user_uploaded\media_1794563187193_322a61e4.jpg"
        if os.path.exists(user_screenshot_path):
            screenshot = cv2.imread(user_screenshot_path)
            cam_crop = screenshot[180:530, 260:920]
            has_hand_crop, _, _ = CZURImageProcessor.detect_hand_present(cam_crop)
            self.assertFalse(has_hand_crop, "False positive detected on camera feed with wooden desk margin")

        # 2. Test synthetic frames
        # Clean white page with ruled red lines (common exam booklet)
        clean_page = np.full((720, 1080, 3), 245, dtype=np.uint8)
        for y in range(50, 700, 30):
            cv2.line(clean_page, (40, y), (1040, y), (180, 100, 220), 2)  # Pink/red ruled lines

        has_hand_syn_clean, _, _ = CZURImageProcessor.detect_hand_present(clean_page)
        self.assertFalse(has_hand_syn_clean, "Ruled lines should not be classified as a hand")

        # Page with skin-toned hand/fingers blob
        hand_page = clean_page.copy()
        # Draw realistic skin-tone blob (BGR approx: 110, 130, 195)
        cv2.ellipse(hand_page, (540, 450), (120, 220), 0, 0, 360, (110, 130, 195), -1)
        has_hand_syn, _, area_syn = CZURImageProcessor.detect_hand_present(hand_page)
        self.assertTrue(has_hand_syn, "Synthetic hand patch should be detected")

        # 3. Test PageTurnDetector with stationary hand
        detector = PageTurnDetector(diff_threshold=10, motion_threshold=0.03, still_threshold=0.008, min_still_cycles=3, cooldown_seconds=0.0)

        # Feed 10 consecutive frames of hand resting motionless on the page
        for cycle in range(10):
            should_cap, status = detector.process_frame(hand_page)
            self.assertFalse(should_cap, f"Auto-trigger must NEVER capture while hand is present (cycle {cycle})")
            self.assertTrue(detector.last_hand_detected)
            self.assertIn("Hand detected", status)

        # Now remove hand (page with motion/turning)
        turn_page = np.full((720, 1080, 3), 150, dtype=np.uint8)
        should_cap, status = detector.process_frame(turn_page)
        self.assertFalse(should_cap)
        self.assertFalse(detector.last_hand_detected)

        # Settle back to stationary clean document
        next_page = clean_page.copy()
        cv2.rectangle(next_page, (100, 100), (900, 600), (40, 40, 40), -1)
        detector.process_frame(next_page)  # motion decay
        detector.process_frame(next_page)  # cycle 1
        detector.process_frame(next_page)  # cycle 2
        should_cap_final, status_final = detector.process_frame(next_page)  # cycle 3 -> trigger!
        self.assertTrue(should_cap_final, "Auto-trigger should fire once hand is removed and document is steady")

        # 4. Test CameraPreviewWidget hand detected warning banner state
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        cam_view = CameraPreviewWidget()
        self.assertFalse(cam_view._hand_detected)
        cam_view.set_hand_detected(True)
        self.assertTrue(cam_view._hand_detected)
        cam_view.clear_frame()
        self.assertFalse(cam_view._hand_detected)

    def test_page_sequence_check_on_every_scan(self):
        """
        Verify that when On-The-Go PDF scanning is used, page sequence is checked on every scan
        according to template configuration (cover skips, page range, duplicates, jumps, disabled numbering).
        """
        from PyQt6.QtWidgets import QApplication
        from czur_app.ui.osm_scanner_view import OSMScannerView

        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        # 1. Test PageNumberValidator.validate_page_sequence_on_scan logic directly
        # A) Cover page skip configuration
        tpl_cover = {
            "template_name": "Test Cover Skip",
            "total_pages": 10,
            "skip_pages": 2,
            "page_range": "1-8",
            "has_page_number": 1
        }
        # Dummy blank image
        dummy_img = np.full((300, 400, 3), 255, dtype=np.uint8)

        # Scan 1: within skip_pages=2 -> should be skipped cover page
        res_scan1 = PageNumberValidator.validate_page_sequence_on_scan(dummy_img, scan_idx=1, template_config=tpl_cover)
        self.assertTrue(res_scan1["is_skipped"])
        self.assertTrue(res_scan1["is_seq_valid"])
        self.assertIn("COVER_PAGE", res_scan1["status"])
        self.assertIsNone(res_scan1["expected_page"])

        # Scan 2: within skip_pages=2 -> should also be skipped cover page
        res_scan2 = PageNumberValidator.validate_page_sequence_on_scan(dummy_img, scan_idx=2, template_config=tpl_cover)
        self.assertTrue(res_scan2["is_skipped"])
        self.assertTrue(res_scan2["is_seq_valid"])
        self.assertIn("COVER_PAGE", res_scan2["status"])

        # Scan 3: after skip_pages=2 -> expected page is range_start + (3 - 1 - 2) = 1
        # Create image with text "Page 1"
        img_p1 = np.full((300, 400, 3), 255, dtype=np.uint8)
        cv2.putText(img_p1, "Page 1", (50, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)
        res_scan3 = PageNumberValidator.validate_page_sequence_on_scan(img_p1, scan_idx=3, template_config=tpl_cover)
        self.assertFalse(res_scan3["is_skipped"])
        self.assertEqual(res_scan3["expected_page"], 1)

        # B) Custom page range configuration (e.g. range 5-15, skip 0)
        tpl_custom_range = {
            "template_name": "Test Range 5-15",
            "total_pages": 11,
            "skip_pages": 0,
            "page_range": "5-15",
            "has_page_number": 1
        }
        res_range_p1 = PageNumberValidator.validate_page_sequence_on_scan(dummy_img, scan_idx=1, template_config=tpl_custom_range)
        self.assertEqual(res_range_p1["expected_page"], 5)

        # C) Disabled page numbering configuration (has_page_number=0)
        tpl_no_num = {
            "template_name": "No Page Numbers",
            "total_pages": 5,
            "skip_pages": 0,
            "has_page_number": 0
        }
        res_no_num = PageNumberValidator.validate_page_sequence_on_scan(dummy_img, scan_idx=1, template_config=tpl_no_num)
        self.assertTrue(res_no_num["is_seq_valid"])
        self.assertEqual(res_no_num["status"], "DISABLED_BY_CONFIG")

        # D) Duplicate detection
        # Suppose previous scans already detected Page 1:
        res_dup = PageNumberValidator.validate_page_sequence_on_scan(
            img_p1, scan_idx=4, template_config=tpl_cover, previous_detected_pages=[1]
        )
        # If detected is 1, it should flag DUPLICATE
        if res_dup["detected_page"] == 1:
            self.assertFalse(res_dup["is_seq_valid"])
            self.assertEqual(res_dup["seq_error_type"], "DUPLICATE")
            self.assertIn("Duplicate", res_dup["status"])

        # 2. End-to-end integration test with OSMScannerView On-The-Go PDF session
        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "seq_scans"))
        osm_view = OSMScannerView(dm)
        osm_view._load_masters_data()

        tid = self.db.save_template({
            "template_name": "Test Live Seq Template",
            "total_pages": 2,
            "skip_pages": 0,
            "page_range": "1-2",
            "has_page_number": 1,
            "page_dimension": "A4",
            "page_no_position": "100,100,300,150"
        })
        osm_view._load_masters_data()
        idx_t = osm_view.combo_template.findData(tid)
        if idx_t != -1:
            osm_view.combo_template.setCurrentIndex(idx_t)

        out_live_dir = os.path.join(self.test_dir, "seq_copies")
        osm_view.txt_config_output_folder.setText(out_live_dir)
        osm_view.txt_live_bundle_no.setText("BND-SEQ-01")
        osm_view._suppress_dialogs = True
        osm_view._start_live_scan_session()
        osm_view._suppress_dialogs = False
        self.assertTrue(osm_view._live_session_active)

        analyzed_events = []
        osm_view.live_session_page_analyzed.connect(lambda data: analyzed_events.append(data))

        test_p1 = os.path.join(self.test_dir, "test_seq_p1.jpg")
        cv2.imwrite(test_p1, img_p1)

        # Scan page
        osm_view.on_live_scan_page_added(test_p1)

        # Wait for worker thread to finish analysis and process Qt events
        if hasattr(osm_view, '_active_live_workers'):
            for w in list(osm_view._active_live_workers):
                w.wait(5000)
        app.processEvents()

        # Verify page analysis event was emitted with sequence status
        self.assertGreaterEqual(len(analyzed_events), 1)
        evt = analyzed_events[0]
        self.assertEqual(evt["scan_idx"], 1)
        self.assertIn("is_seq_valid", evt)
        self.assertIn("status", evt)
        self.assertEqual(evt["exp_page"], 1)

        # Clean up
        osm_view._reset_live_booklet(keep_session_active=False)

    def test_page_number_availability_checkbox_and_template_flow(self):
        """Verify page number availability checkbox in Visual Template Editor and OSM view."""
        from unittest.mock import patch
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        from czur_app.ui.visual_template_editor import VisualTemplateEditorDialog
        from czur_app.ui.osm_scanner_view import OSMScannerView

        # 1. Initialize VisualTemplateEditorDialog
        dlg = VisualTemplateEditorDialog(parent=None)
        self.assertTrue(dlg.chk_has_page_no.isChecked())
        self.assertTrue(dlg.txt_page_no_pos.isEnabled())
        self.assertTrue(dlg.canvas.has_page_number)

        # 2. Toggle checkbox off (Page number NOT available)
        dlg.chk_has_page_no.setChecked(False)
        self.assertFalse(dlg.txt_page_no_pos.isEnabled())
        self.assertFalse(dlg.rad_page_no.isEnabled())
        self.assertFalse(dlg.btn_test_ocr.isEnabled())
        self.assertFalse(dlg.canvas.has_page_number)

        # 3. Save template with page number disabled (mock QMessageBox to prevent modal block in headless)
        sample_path = os.path.join(self.test_dir, "sample_cover.png")
        cv2.imwrite(sample_path, np.full((300, 200, 3), 240, dtype=np.uint8))
        dlg.sample_page_files = [sample_path]
        dlg.txt_tpl_name.setText("Test Template No Page Number")
        dlg.txt_barcode_pos.setText("1200,120,600,220")
        dlg.txt_blur_pos.setText("FULL")
        dlg.spin_blur_pages.setValue(1)
        with patch("czur_app.ui.visual_template_editor.TemplateSaveSummaryDialog.exec", return_value=1), \
             patch("czur_app.ui.visual_template_editor.QMessageBox.information"), \
             patch("czur_app.ui.visual_template_editor.QMessageBox.critical"):
            dlg._save_template()
        saved_id = dlg.template_data.get("template_id")
        self.assertIsNotNone(saved_id)

        # 4. Fetch from database and verify persistence
        saved_tpl = self.db.get_template_by_id(saved_id)
        self.assertIsNotNone(saved_tpl)
        self.assertEqual(int(saved_tpl.get("has_page_number", 1)), 0)

        # 5. Populate dialog from saved template and verify checkbox loads unchecked
        dlg2 = VisualTemplateEditorDialog(template_data=saved_tpl, parent=None)
        self.assertFalse(dlg2.chk_has_page_no.isChecked())
        self.assertFalse(dlg2.txt_page_no_pos.isEnabled())
        self.assertFalse(dlg2.canvas.has_page_number)

        # 6. Verify OSMScannerView template selection syncs with page number checkbox
        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "pno_scans"))
        osm_view = OSMScannerView(dm)
        osm_view._load_masters_data()
        idx = osm_view.combo_template.findData(saved_id)
        if idx != -1:
            osm_view.combo_template.setCurrentIndex(idx)
            osm_view._on_template_selection_changed(idx)
            # OCR sequence validation checkbox should automatically uncheck when page numbers not available
            self.assertFalse(osm_view.chk_enable_ocr_val.isChecked())

        dlg.close()
        dlg2.close()

    def test_sequence_error_correction_dialog_and_workflow(self):
        """Verify SequenceCorrectionDialog and manual correction / rescan workflow on sequence error."""
        from PyQt6.QtWidgets import QApplication, QTableWidgetItem
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog
        from czur_app.ui.osm_scanner_view import OSMScannerView

        # Create dummy test image
        img_path = os.path.join(self.test_dir, "test_err_page.jpg")
        cv2.imwrite(img_path, np.full((1200, 800, 3), 245, dtype=np.uint8))

        # 1. Instantiate SequenceCorrectionDialog
        dlg = SequenceCorrectionDialog(
            image_path=img_path,
            scan_idx=6,
            total_exp=32,
            expected_page=4,
            detected_page=9,
            raw_text="9",
            confidence=0.85,
            status="Sequence Jump: Missing Page 4 (Detected Page 9)",
            seq_error_type="JUMP",
            page_no_roi="600,100,150,80",
            parent=None
        )
        self.assertEqual(dlg.spin_page_number.value(), 4)
        self.assertIsNotNone(dlg.canvas._pixmap_item)

        # 2. Test Correct Action
        dlg.spin_page_number.setValue(4)
        dlg._on_apply_correction()
        self.assertEqual(dlg.result_action, "CORRECT")
        self.assertEqual(dlg.corrected_page_number, 4)
        dlg.close()

        # 3. Test OSMScannerView integration
        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "corr_scans"))
        osm_view = OSMScannerView(dm)
        osm_view.live_booklet_images = [img_path, img_path]
        osm_view.live_detected_pages = [1, 9]  # 2nd scan erroneously detected 9
        osm_view.live_sequence_errors = [{"scan_idx": 2, "det_page": 9, "exp_page": 2}]

        # Populate mock rows
        osm_view.table_live_pages.setRowCount(2)
        osm_view.table_live_pages.setItem(0, 0, QTableWidgetItem("Page 1"))
        osm_view.table_live_pages.setItem(0, 1, QTableWidgetItem("1"))
        osm_view.table_live_pages.setItem(1, 0, QTableWidgetItem("Page 2"))
        osm_view.table_live_pages.setItem(1, 1, QTableWidgetItem("9"))

        # Apply correction to Scan 2 -> Page 2
        analyzed_events = []
        osm_view.live_session_page_analyzed.connect(lambda d: analyzed_events.append(d))
        osm_view.apply_manual_page_correction(scan_idx=2, corrected_page=2)

        self.assertEqual(osm_view.live_detected_pages[1], 2)
        self.assertEqual(len(osm_view.live_sequence_errors), 0)
        self.assertIn("Corrected", osm_view.table_live_pages.item(1, 1).text())
        self.assertGreaterEqual(len(analyzed_events), 1)
        self.assertTrue(analyzed_events[-1]["is_seq_valid"])

        # 4. Test Discard and Rescan
        osm_view.discard_and_rescan_page(scan_idx=2)
        self.assertEqual(len(osm_view.live_booklet_images), 1)
        self.assertEqual(len(osm_view.live_detected_pages), 1)
        self.assertEqual(osm_view.table_live_pages.rowCount(), 1)

    def test_two_page_spread_detection_and_split_workflow(self):
        """Verify handling of open 2-page booklet spreads: detection, dialog split controls, and OSM view split."""
        from PyQt6.QtWidgets import QApplication, QTableWidgetItem
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog
        from czur_app.ui.osm_scanner_view import OSMScannerView

        # 1. Create synthetic 2-page landscape spread (Page 4 and Page 5)
        spread_img = np.full((1000, 1500, 3), 250, dtype=np.uint8)
        cv2.rectangle(spread_img, (50, 50), (700, 950), (200, 200, 200), 2)
        cv2.putText(spread_img, "4", (350, 900), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 2)
        cv2.rectangle(spread_img, (800, 50), (1450, 950), (200, 200, 200), 2)
        cv2.putText(spread_img, "5", (1100, 900), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 2)

        spread_path = os.path.join(self.test_dir, "test_spread_4_5.jpg")
        cv2.imwrite(spread_path, spread_img)

        # 2. Test SequenceCorrectionDialog with 2-page spread
        dlg = SequenceCorrectionDialog(
            image_path=spread_path,
            scan_idx=4,
            total_exp=34,
            expected_page=2,
            detected_page=5,
            raw_text="5",
            confidence=0.99,
            status="Sequence Jump: Missing Page 2 (Detected Page 5)",
            seq_error_type="JUMP",
            parent=None
        )
        self.assertTrue(dlg.is_spread, "Wide landscape image must be auto-identified as a two-page spread")
        self.assertFalse(dlg.spread_page_container.isHidden())
        self.assertTrue(dlg.single_page_container.isHidden())
        self.assertEqual(dlg.spin_left_page.value(), 4)
        self.assertEqual(dlg.spin_right_page.value(), 5)

        # Trigger Split action
        dlg._on_split_pages()
        self.assertEqual(dlg.result_action, "SPLIT")
        self.assertEqual(dlg.split_left_page, 4)
        self.assertEqual(dlg.split_right_page, 5)
        dlg.close()

        # 3. Test OSMScannerView.split_and_apply_two_pages
        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "split_scans"))
        osm_view = OSMScannerView(dm)
        osm_view.live_booklet_images = [spread_path]
        osm_view.live_detected_pages = [5]
        osm_view.live_sequence_errors = [{"scan_idx": 1, "det_page": 5, "exp_page": 2}]

        osm_view.table_live_pages.setRowCount(1)
        osm_view.table_live_pages.setItem(0, 0, QTableWidgetItem("Page 1"))
        osm_view.table_live_pages.setItem(0, 1, QTableWidgetItem("5"))
        osm_view.table_live_pages.setItem(0, 2, QTableWidgetItem("Analyzing..."))
        osm_view.table_live_pages.setItem(0, 3, QTableWidgetItem("-"))
        osm_view.table_live_pages.setItem(0, 4, QTableWidgetItem("Error"))

        # Execute Split into Page 4 and Page 5
        osm_view.split_and_apply_two_pages(scan_idx=1, left_page=4, right_page=5)

        self.assertEqual(len(osm_view.live_booklet_images), 2, "Spread should be split into 2 individual page images")
        self.assertTrue(os.path.exists(osm_view.live_booklet_images[0]))
        self.assertTrue(os.path.exists(osm_view.live_booklet_images[1]))
        self.assertEqual(osm_view.live_detected_pages[0], 4)
        self.assertEqual(osm_view.live_detected_pages[1], 5)
        self.assertEqual(len(osm_view.live_sequence_errors), 0, "Sequence errors must be resolved upon split")
        self.assertEqual(osm_view.table_live_pages.rowCount(), 2)
        self.assertIn("Split L", osm_view.table_live_pages.item(0, 1).text())
        self.assertIn("Split R", osm_view.table_live_pages.item(1, 1).text())

    def test_configure_single_page_and_two_page_in_one_image(self):
        """
        Verify:
        1. Template configuration supports 'Single Page (1 Page per Image)' and 'Two Pages in One Image (Facing Spread)'.
        2. Database persists pages_per_image, page_layout, auto_split_facing, and first_spread_inside_cover.
        3. VisualTemplateEditorDialog loads and saves the capture format options.
        4. OSMScannerView displays page layout selector and controls auto-split and first-spread options.
        5. PageNumberValidator validates spread sequence progression according to pages_per_image setting.
        """
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        from czur_app.ui.visual_template_editor import VisualTemplateEditorDialog
        from czur_app.ui.osm_scanner_view import OSMScannerView
        from czur_app.document_manager import DocumentManager
        from services.page_number_validator import PageNumberValidator

        # 1. Save two-page facing spread template in database
        tpl_data = {
            "template_name": "Test Facing Spread 2P",
            "total_pages": 34,
            "skip_pages": 1,
            "pages_per_image": 2,
            "page_layout": "facing_spread",
            "auto_split_facing": True,
            "first_spread_inside_cover": True
        }
        tpl_id = self.db.save_template(tpl_data)
        self.assertIsNotNone(tpl_id)

        # 2. Retrieve template and verify persisted options
        saved_tpl = self.db.get_template_by_id(tpl_id)
        self.assertIsNotNone(saved_tpl)
        self.assertEqual(saved_tpl.get("pages_per_image"), 2)
        self.assertEqual(saved_tpl.get("page_layout"), "facing_spread")
        self.assertTrue(bool(saved_tpl.get("auto_split_facing")))
        self.assertTrue(bool(saved_tpl.get("first_spread_inside_cover")))

        # 3. Test VisualTemplateEditorDialog loads the options
        dlg = VisualTemplateEditorDialog(template_data=saved_tpl)
        self.assertEqual(dlg.combo_pages_per_image.currentData(), 2)
        self.assertFalse(dlg.two_page_options_widget.isHidden())
        self.assertTrue(dlg.chk_auto_split_pages.isChecked())
        self.assertTrue(dlg.chk_first_spread_inside_cover.isChecked())

        # Switch to Single Page
        dlg.combo_pages_per_image.setCurrentIndex(0)
        self.assertEqual(dlg.combo_pages_per_image.currentData(), 1)
        self.assertTrue(dlg.two_page_options_widget.isHidden())
        dlg.close()

        # 4. Test OSMScannerView configuration controls
        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "layout_scans"))
        osm_view = OSMScannerView(dm)
        osm_view._apply_template_to_ui(saved_tpl)
        self.assertEqual(osm_view.combo_page_layout.currentData(), "facing_spread")
        self.assertFalse(osm_view.facing_options_container.isHidden())
        self.assertTrue(osm_view.chk_auto_split_facing.isChecked())
        self.assertTrue(osm_view.chk_first_spread_cover.isChecked())

        # Switch OSMScannerView to Single Page
        osm_view.combo_page_layout.setCurrentIndex(0)
        self.assertEqual(osm_view.combo_page_layout.currentData(), "single")
        self.assertTrue(osm_view.facing_options_container.isHidden())

        # 5. Test PageNumberValidator sequence evaluation in 2-pages-per-image mode
        # Create a synthetic 2-page spread with Left: 4, Right: 5
        spread_img = np.full((600, 1000, 3), 255, dtype=np.uint8)
        cv2.putText(spread_img, "4", (250, 500), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)
        cv2.putText(spread_img, "5", (750, 500), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)

        # In 2-pages-per-image mode with skip_pages=1, first_spread_cover=True:
        # Scan 1: Cover (skip)
        # Scan 2: Spread 1 (Cover, 1)
        # Scan 3: Spread 2 (2, 3)
        # Scan 4: Spread 3 (4, 5) -> must be valid, not a jump error!
        val_res = PageNumberValidator.validate_page_sequence_on_scan(
            image_input=spread_img,
            scan_idx=4,
            template_config=saved_tpl,
            previous_detected_pages=[]
        )
        self.assertTrue(val_res.get("is_seq_valid"), f"Spread scan #4 must be valid in 2-page mode: {val_res}")
        self.assertIn("Spread", val_res.get("status", ""))

    def test_sequence_ocr_on_and_off_option(self):
        """
        Verify:
        1. Sequence OCR checkbox enables and disables OCR checking in OSMScannerView.
        2. When Sequence OCR is OFF, on_live_scan_page_added immediately records the page as valid
           with '[Sequence OCR: OFF]' and never flags false sequence errors.
        3. MainWindow toggle button changes state and syncs with OSMScannerView.
        """
        from PyQt6.QtWidgets import QApplication
        from czur_app.document_manager import DocumentManager
        from czur_app.ui.osm_scanner_view import OSMScannerView
        from czur_app.ui.main_window import MainWindow

        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "ocr_toggle_scans"))
        osm_view = OSMScannerView(dm)

        # 1. Test checkbox initial state and toggling
        self.assertTrue(hasattr(osm_view, "chk_enable_ocr_val"))
        self.assertTrue(osm_view.chk_enable_ocr_val.isChecked())

        # Toggle OFF
        osm_view.chk_enable_ocr_val.setChecked(False)
        self.assertFalse(osm_view.chk_enable_ocr_val.isChecked())

        # 2. Test live scan handling with Sequence OCR OFF
        # Create a test dummy image
        test_img_path = os.path.join(self.test_dir, "test_ocr_off_scan.jpg")
        dummy_frame = np.full((600, 800, 3), 255, dtype=np.uint8)
        cv2.imwrite(test_img_path, dummy_frame)

        # Simulate active session with OCR OFF
        osm_view._live_session_active = True
        osm_view._live_session_pdf_path = os.path.join(self.test_dir, "draft_test_ocr_off.pdf")
        osm_view.live_booklet_images.clear()

        # Capture signal emitted
        analyzed_events = []
        osm_view.live_session_page_analyzed.connect(lambda data: analyzed_events.append(data))

        osm_view.on_live_scan_page_added(test_img_path)

        # Must record event immediately without waiting for OCR thread
        self.assertEqual(len(analyzed_events), 1)
        event = analyzed_events[0]
        self.assertTrue(event.get("is_seq_valid"))
        self.assertIsNone(event.get("seq_error_type"))
        self.assertEqual(event.get("raw_text"), "[Sequence OCR: OFF]")
        self.assertIn("OCR Off", event.get("status"))

        # 3. Verify global camera banner OCR toggle button was removed (moved strictly to template Page No settings)
        main_win = MainWindow()
        self.assertFalse(hasattr(main_win, "btn_banner_toggle_ocr"))

        main_win.close()
        osm_view.close()

    def test_optical_glare_and_illumination_telemetry(self):
        """Tests Audit 8: Optical Glare & Illumination Telemetry under varying lighting conditions."""
        # 1. Normal well-illuminated frame
        normal_img = np.full((600, 800, 3), 180, dtype=np.uint8)
        res_normal = CZURImageProcessor.detect_glare_and_telemetry(normal_img)
        self.assertEqual(res_normal["status"], "OPTIMAL")
        self.assertFalse(res_normal["has_low_light"])
        self.assertFalse(res_normal["has_excessive_glare"])
        self.assertGreaterEqual(res_normal["luminance_pct"], 50.0)

        # 2. Frame with specular glare hot-spot
        glare_img = np.full((600, 800, 3), 180, dtype=np.uint8)
        glare_img[100:400, 200:600] = 255  # Overexposed hotspot
        res_glare = CZURImageProcessor.detect_glare_and_telemetry(glare_img)
        self.assertTrue(res_glare["has_excessive_glare"])
        self.assertGreater(res_glare["glare_pct"], 0.0)

        # 3. Dark underexposed frame
        dark_img = np.full((600, 800, 3), 20, dtype=np.uint8)
        res_dark = CZURImageProcessor.detect_glare_and_telemetry(dark_img)
        self.assertTrue(res_dark["has_low_light"])
        self.assertNotEqual(res_dark["status"], "OPTIMAL")

    def test_barcode_syntax_and_checksum_verification(self):
        """Tests Audit 6: Barcode Syntax Regex Mask & Checksum Verification (Modulo-10 Luhn & Modulo-11)."""
        # Mask validation
        ok_valid, _ = BarcodeReader.validate_barcode_syntax("EXAM12345", r"^EXAM\d{5}$")
        self.assertTrue(ok_valid)
        ok_invalid, _ = BarcodeReader.validate_barcode_syntax("INVALID123", r"^EXAM\d{5}$")
        self.assertFalse(ok_invalid)

        # Luhn / Modulo-10 validation
        # Valid Luhn: 79927398713
        ok_luhn, _ = BarcodeReader.verify_checksum("79927398713", "modulo10")
        self.assertTrue(ok_luhn)
        bad_luhn, _ = BarcodeReader.verify_checksum("79927398714", "modulo10")
        self.assertFalse(bad_luhn)

        # Modulo-11 validation
        # Sample: 036532 with weights 7,6,5,4,3,2 -> 0*7 + 3*6 + 6*5 + 5*4 + 3*3 + 2*2 = 0 + 18 + 30 + 20 + 9 + 4 = 81. 81 % 11 = 4. 11 - 4 = 7.
        # String: "0365327"
        ok_mod11, _ = BarcodeReader.verify_checksum("0365327", "modulo11")
        self.assertTrue(ok_mod11)

        # Full audit barcode helper
        res = BarcodeReader.audit_barcode("EXAM12345", mask=r"^EXAM\d{5}$", checksum_algo="none", validate_roster=False)
        self.assertTrue(res["valid"])
        self.assertTrue(res["syntax_ok"])

    def test_missing_booklet_triangulation_and_candidate_roster(self):
        """Tests Audit 5: Missing Booklet Triangulation Audit & Candidate Roster Reconciliation."""
        proj_id = 999

        # Ensure clean state for test project
        try:
            conn = self.db.get_raw_connection()
            cur = conn.cursor()
            cur.execute("DELETE FROM candidate_roster WHERE project_id = %s", (proj_id,))
            conn.commit()
            cur.close()
            conn.close()
        except Exception:
            pass

        # Import 3 candidates: 2 Present, 1 Absent
        candidates = [
            {"project_id": proj_id, "roll_number": "TRIANG001", "candidate_name": "Student A", "exam_center_code": "CTR1", "subject_code": "CS101", "attendance_status": "Present"},
            {"project_id": proj_id, "roll_number": "TRIANG002", "candidate_name": "Student B", "exam_center_code": "CTR1", "subject_code": "CS101", "attendance_status": "Present"},
            {"project_id": proj_id, "roll_number": "TRIANG003", "candidate_name": "Student C", "exam_center_code": "CTR1", "subject_code": "CS101", "attendance_status": "Absent"}
        ]
        count = self.db.import_candidate_roster(candidates)
        self.assertEqual(count, 3)

        # Before any scanning: Missing = 2 (TRIANG001 & TRIANG002)
        metrics = self.db.get_triangulation_audit_metrics(project_id=proj_id)
        self.assertEqual(metrics["registered"], 3)
        self.assertEqual(metrics["present"], 2)
        self.assertEqual(metrics["absent"], 1)
        self.assertEqual(metrics["scanned"], 0)
        self.assertEqual(metrics["missing"], 2)

        missing = self.db.get_missing_booklets(project_id=proj_id)
        self.assertEqual(len(missing), 2)
        missing_rolls = [m["roll_number"] for m in missing]
        self.assertIn("TRIANG001", missing_rolls)
        self.assertIn("TRIANG002", missing_rolls)

        # Simulate scanning booklet for TRIANG001
        self.db.mark_candidate_scanned("TRIANG001", pdf_record_id=101, project_id=proj_id)

        # Metrics after 1 scan: Missing = 1 (TRIANG002), Scanned = 1
        metrics_after = self.db.get_triangulation_audit_metrics(project_id=proj_id)
        self.assertEqual(metrics_after["scanned"], 1)
        self.assertEqual(metrics_after["missing"], 1)

        missing_after = self.db.get_missing_booklets(project_id=proj_id)
        self.assertEqual(len(missing_after), 1)
        self.assertEqual(missing_after[0]["roll_number"], "TRIANG002")

        # Lookup candidate by barcode
        cand = self.db.lookup_candidate_by_barcode("TRIANG001", project_id=proj_id)
        self.assertIsNotNone(cand)
        self.assertEqual(cand["candidate_name"], "Student A")
        self.assertEqual(cand["is_scanned"], 1)

        # Clean up
        try:
            conn = self.db.get_raw_connection()
            cur = conn.cursor()
            cur.execute("DELETE FROM candidate_roster WHERE project_id = %s", (proj_id,))
            conn.commit()
            cur.close()
            conn.close()
        except Exception:
            pass

    def test_master_question_papers_and_cryptographic_pdf_binding(self):
        """Tests Master Question Papers registration & Dual-Pass SHA-256 cryptographic binding."""
        # 1. Master Question Paper registration
        qp_data = {
            "paper_id": 1,
            "paper_code": "CS101-2026",
            "max_marks": 100,
            "total_questions": 8,
            "question_paper_path": "C:/dummy/qp.pdf",
            "answer_key_path": "C:/dummy/key.pdf",
            "marking_scheme_path": "C:/dummy/scheme.pdf",
            "notes": "Model Marking Scheme v1.0"
        }
        qp_id = self.db.save_master_question_paper(qp_data)
        self.assertGreater(qp_id, 0)

        qps = self.db.get_master_question_papers(paper_id=1)
        self.assertGreater(len(qps), 0)
        found = any(p.get("paper_code") == "CS101-2026" for p in qps)
        self.assertTrue(found)

        # Clean up
        self.db.delete_master_question_paper(qp_id)

        # 2. Cryptographic SHA-256 hash calculation on PDF
        dummy_pdf_path = os.path.join(self.test_dir, "crypto_test.pdf")
        with open(dummy_pdf_path, "wb") as f:
            f.write(b"%PDF-1.4 dummy exam script binary content")

        with open(dummy_pdf_path, "rb") as f:
            sha256_hash = hashlib.sha256(f.read()).hexdigest()

        self.assertEqual(len(sha256_hash), 64)

        # Test insert_pdf_record with sha256_hash, glare_score, and roster_matched
        rec_id = self.db.insert_pdf_record(
            pdf_name="crypto_test.pdf",
            pdf_location=dummy_pdf_path,
            generated_barcode="EXAM99999",
            inbuilt_barcode="STUDENT999",
            total_pages=4,
            status="VALID",
            project_id=999,
            sha256_hash=sha256_hash,
            glare_score=0.015,
            roster_matched=1
        )
        self.assertGreater(rec_id, 0)

    def test_two_ocr_systems_on_scan_and_after_booklet(self):
        """
        Verify both OCR systems:
        1. 'on_scan': Per-scan real-time page sequence validation
        2. 'after_booklet': Fast continuous scanning with batch sequence verification on booklet completion
        3. Database persistence of ocr_validation_mode in template & project configuration
        """
        from PyQt6.QtWidgets import QApplication
        from czur_app.document_manager import DocumentManager
        from czur_app.ui.osm_scanner_view import OSMScannerView, BookletSequenceBatchWorker

        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        # 1. Test database schema & persistence of ocr_validation_mode
        tid = self.db.save_template({
            "template_name": "Test Booklet OCR Mode 4P",
            "total_pages": 4,
            "skip_pages": 1,
            "page_no_position": "100,100,200,100",
            "has_page_number": True,
            "ocr_validation_mode": "after_booklet"
        })
        saved_tpl = self.db.get_template_by_id(tid)
        self.assertEqual(saved_tpl.get("ocr_validation_mode"), "after_booklet")

        # 2. Test OSMScannerView mode selector and fast booklet verification
        dm = DocumentManager(workspace_dir=os.path.join(self.test_dir, "dm_two_ocr"))
        osm_view = OSMScannerView(dm)
        osm_view._sync_batch_mode = True
        osm_view._sync_pdf_mode = True

        # Mode switching
        osm_view.set_ocr_validation_mode("after_booklet")
        self.assertEqual(osm_view._get_ocr_validation_mode(), "after_booklet")
        self.assertTrue(osm_view.chk_enable_ocr_val.isChecked())

        # Create 4 test pages (Page 1 = cover skipped, Pages 2..4 numbered)
        test_pages = []
        for p in range(1, 5):
            img = np.full((1200, 1000, 3), 255, dtype=np.uint8)
            if p > 1:
                cv2.putText(img, str(p - 1), (150, 150), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (0, 0, 0), 4)
            p_path = os.path.join(self.test_dir, f"test_booklet_p{p}.jpg")
            cv2.imwrite(p_path, img)
            test_pages.append(p_path)

        # Start live session
        osm_view._live_session_active = True
        osm_view._live_session_pdf_path = os.path.join(self.test_dir, "draft_batch_verify.pdf")
        osm_view.live_booklet_images.clear()
        osm_view._booklet_batch_verified = False

        # Ingest page 1 in 'after_booklet' mode
        analyzed_events = []
        osm_view.live_session_page_analyzed.connect(lambda d: analyzed_events.append(d))
        osm_view.on_live_scan_page_added(test_pages[0])

        self.assertEqual(len(analyzed_events), 1)
        self.assertIn("Booklet Complete Verification", analyzed_events[0].get("raw_text", ""))
        self.assertIn("Batch", osm_view.table_live_pages.item(0, 4).text())

        # Ingest remaining pages
        for p_path in test_pages[1:]:
            osm_view.on_live_scan_page_added(p_path)

        self.assertEqual(len(osm_view.live_booklet_images), 4)

        # Trigger batch verification of the completed booklet
        osm_view.verify_completed_booklet_sequence(auto_finalize=False)
        app.processEvents()
        self.assertTrue(getattr(osm_view, "_booklet_batch_verified", False))

        # Check table updated with verified results
        self.assertGreater(osm_view.table_live_pages.rowCount(), 0)

        # Switch to on_scan
        osm_view.set_ocr_validation_mode("on_scan")
        self.assertEqual(osm_view._get_ocr_validation_mode(), "on_scan")

        # Switch to off
        osm_view.set_ocr_validation_mode("off")
        self.assertEqual(osm_view._get_ocr_validation_mode(), "off")
        self.assertFalse(osm_view.chk_enable_ocr_val.isChecked())

        osm_view.close()

    def test_optical_glare_and_illumination_telemetry(self):
        """Tests Audit 8: Optical Glare & Illumination Telemetry under varying lighting conditions."""
        # 1. Normal well-illuminated frame
        normal_img = np.full((600, 800, 3), 180, dtype=np.uint8)
        res_normal = CZURImageProcessor.detect_glare_and_telemetry(normal_img)
        self.assertEqual(res_normal["status"], "OPTIMAL")
        self.assertFalse(res_normal["has_low_light"])
        self.assertFalse(res_normal["has_excessive_glare"])
        self.assertGreaterEqual(res_normal["luminance_pct"], 50.0)

        # 2. Frame with specular glare hot-spot
        glare_img = np.full((600, 800, 3), 180, dtype=np.uint8)
        glare_img[100:400, 200:600] = 255  # Overexposed hotspot
        res_glare = CZURImageProcessor.detect_glare_and_telemetry(glare_img)
        self.assertTrue(res_glare["has_excessive_glare"])
        self.assertGreater(res_glare["glare_pct"], 0.0)

        # 3. Dark underexposed frame
        dark_img = np.full((600, 800, 3), 20, dtype=np.uint8)
        res_dark = CZURImageProcessor.detect_glare_and_telemetry(dark_img)
        self.assertTrue(res_dark["has_low_light"])
        self.assertNotEqual(res_dark["status"], "OPTIMAL")

    def test_barcode_syntax_and_checksum_verification(self):
        """Tests Audit 6: Barcode Syntax Regex Mask & Checksum Verification (Modulo-10 Luhn & Modulo-11)."""
        # Mask validation
        ok_valid, _ = BarcodeReader.validate_barcode_syntax("EXAM12345", r"^EXAM\d{5}$")
        self.assertTrue(ok_valid)
        ok_invalid, _ = BarcodeReader.validate_barcode_syntax("INVALID123", r"^EXAM\d{5}$")
        self.assertFalse(ok_invalid)

        # Luhn / Modulo-10 validation
        # Valid Luhn: 79927398713
        ok_luhn, _ = BarcodeReader.verify_checksum("79927398713", "modulo10")
        self.assertTrue(ok_luhn)
        bad_luhn, _ = BarcodeReader.verify_checksum("79927398714", "modulo10")
        self.assertFalse(bad_luhn)

        # Modulo-11 validation
        # Sample: 036532 with weights 7,6,5,4,3,2 -> 0*7 + 3*6 + 6*5 + 5*4 + 3*3 + 2*2 = 0 + 18 + 30 + 20 + 9 + 4 = 81. 81 % 11 = 4. 11 - 4 = 7.
        # String: "0365327"
        ok_mod11, _ = BarcodeReader.verify_checksum("0365327", "modulo11")
        self.assertTrue(ok_mod11)

        # Full audit barcode helper
        res = BarcodeReader.audit_barcode("EXAM12345", mask=r"^EXAM\d{5}$", checksum_algo="none", validate_roster=False)
        self.assertTrue(res["valid"])
        self.assertTrue(res["syntax_ok"])

    def test_missing_booklet_triangulation_and_candidate_roster(self):
        """Tests Audit 5: Missing Booklet Triangulation Audit & Candidate Roster Reconciliation."""
        proj_id = 999

        # Ensure clean state for test project
        try:
            conn = self.db.get_raw_connection()
            cur = conn.cursor()
            cur.execute("DELETE FROM candidate_roster WHERE project_id = %s", (proj_id,))
            conn.commit()
            cur.close()
            conn.close()
        except Exception:
            pass

        # Import 3 candidates: 2 Present, 1 Absent
        candidates = [
            {"project_id": proj_id, "roll_number": "TRIANG001", "candidate_name": "Student A", "exam_center_code": "CTR1", "subject_code": "CS101", "attendance_status": "Present"},
            {"project_id": proj_id, "roll_number": "TRIANG002", "candidate_name": "Student B", "exam_center_code": "CTR1", "subject_code": "CS101", "attendance_status": "Present"},
            {"project_id": proj_id, "roll_number": "TRIANG003", "candidate_name": "Student C", "exam_center_code": "CTR1", "subject_code": "CS101", "attendance_status": "Absent"}
        ]
        count = self.db.import_candidate_roster(candidates)
        self.assertEqual(count, 3)

        # Before any scanning: Missing = 2 (TRIANG001 & TRIANG002)
        metrics = self.db.get_triangulation_audit_metrics(project_id=proj_id)
        self.assertEqual(metrics["registered"], 3)
        self.assertEqual(metrics["present"], 2)
        self.assertEqual(metrics["absent"], 1)
        self.assertEqual(metrics["scanned"], 0)
        self.assertEqual(metrics["missing"], 2)

        missing = self.db.get_missing_booklets(project_id=proj_id)
        self.assertEqual(len(missing), 2)
        missing_rolls = [m["roll_number"] for m in missing]
        self.assertIn("TRIANG001", missing_rolls)
        self.assertIn("TRIANG002", missing_rolls)

        # Simulate scanning booklet for TRIANG001
        self.db.mark_candidate_scanned("TRIANG001", pdf_record_id=101, project_id=proj_id)

        # Metrics after 1 scan: Missing = 1 (TRIANG002), Scanned = 1
        metrics_after = self.db.get_triangulation_audit_metrics(project_id=proj_id)
        self.assertEqual(metrics_after["scanned"], 1)
        self.assertEqual(metrics_after["missing"], 1)

        missing_after = self.db.get_missing_booklets(project_id=proj_id)
        self.assertEqual(len(missing_after), 1)
        self.assertEqual(missing_after[0]["roll_number"], "TRIANG002")

        # Lookup candidate by barcode
        cand = self.db.lookup_candidate_by_barcode("TRIANG001", project_id=proj_id)
        self.assertIsNotNone(cand)
        self.assertEqual(cand["candidate_name"], "Student A")
        self.assertEqual(cand["is_scanned"], 1)

        # Clean up
        try:
            conn = self.db.get_raw_connection()
            cur = conn.cursor()
            cur.execute("DELETE FROM candidate_roster WHERE project_id = %s", (proj_id,))
            conn.commit()
            cur.close()
            conn.close()
        except Exception:
            pass

    def test_master_question_papers_and_cryptographic_pdf_binding(self):
        """Tests Master Question Papers registration & Dual-Pass SHA-256 cryptographic binding."""
        # 1. Master Question Paper registration
        qp_data = {
            "paper_id": 1,
            "paper_code": "CS101-2026",
            "max_marks": 100,
            "total_questions": 8,
            "question_paper_path": "C:/dummy/qp.pdf",
            "answer_key_path": "C:/dummy/key.pdf",
            "marking_scheme_path": "C:/dummy/scheme.pdf",
            "notes": "Model Marking Scheme v1.0"
        }
        qp_id = self.db.save_master_question_paper(qp_data)
        self.assertGreater(qp_id, 0)

        qps = self.db.get_master_question_papers(paper_id=1)
        self.assertGreater(len(qps), 0)
        found = any(p.get("paper_code") == "CS101-2026" for p in qps)
        self.assertTrue(found)

        # Clean up
        self.db.delete_master_question_paper(qp_id)

        # 2. Cryptographic SHA-256 hash calculation on PDF
        dummy_pdf_path = os.path.join(self.test_dir, "crypto_test.pdf")
        with open(dummy_pdf_path, "wb") as f:
            f.write(b"%PDF-1.4 dummy exam script binary content")

        with open(dummy_pdf_path, "rb") as f:
            sha256_hash = hashlib.sha256(f.read()).hexdigest()

        self.assertEqual(len(sha256_hash), 64)

        # Test insert_pdf_record with sha256_hash, glare_score, and roster_matched
        rec_id = self.db.insert_pdf_record(
            pdf_name="crypto_test.pdf",
            pdf_location=dummy_pdf_path,
            generated_barcode="EXAM99999",
            inbuilt_barcode="STUDENT999",
            total_pages=4,
            status="VALID",
            project_id=999,
            sha256_hash=sha256_hash,
            glare_score=0.015,
            roster_matched=1
        )
        self.assertGreater(rec_id, 0)


if __name__ == "__main__":
    unittest.main()
