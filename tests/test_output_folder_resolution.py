import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from czur_app.document_manager import DocumentManager
from czur_app.ui.osm_scanner_view import OSMScannerView
from database.connection import DatabaseManager


class TestOutputFolderResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.dm = DocumentManager(workspace_dir=os.path.join(self.tmpdir.name, "ws"))
        self.osm_view = OSMScannerView(self.dm)

    def tearDown(self):
        try:
            self.osm_view._reset_live_booklet(keep_session_active=False)
        except Exception:
            pass
        self.tmpdir.cleanup()

    def test_compute_and_resolve_preserve_unc_and_drive_paths_with_osm(self):
        self.assertEqual(
            self.osm_view._compute_default_output_folder(1, 27, current_text="//192.168.1.16/dev/OSM"),
            "//192.168.1.16/dev/OSM/1/27/copies",
        )
        self.assertEqual(
            self.osm_view._compute_default_output_folder(1, 27, current_text=r"\\192.168.1.16\dev\OSM\1\1\copies"),
            "//192.168.1.16/dev/OSM/1/27/copies",
        )
        self.assertEqual(
            self.osm_view._compute_default_output_folder(3, 5, current_text="D:\\Exams\\OSM"),
            "D:/Exams/OSM/3/5/copies",
        )
        self.assertEqual(
            self.osm_view._compute_default_output_folder(1, 1, current_text="OSM/1/1/copies"),
            "OSM/1/1/copies",
        )
        self.assertEqual(
            OSMScannerView._resolve_pdf_output_dir("//192.168.1.16/dev/OSM", 1, 27),
            "//192.168.1.16/dev/OSM/1/27/copies",
        )
        self.assertEqual(
            OSMScannerView._resolve_pdf_output_dir("//192.168.1.16/dev/MyShare", 1, 27),
            "//192.168.1.16/dev/MyShare/1/27/copies",
        )

    def test_format_relative_db_path_preserves_non_osm_unc_and_root_prefixes(self):
        self.assertEqual(
            DatabaseManager.format_relative_db_path("//192.168.1.16/dev/OSM/1/27/copies/EXAM.pdf"),
            "OSM/1/27/copies/EXAM.pdf",
        )
        self.assertEqual(
            DatabaseManager.format_relative_db_path("//192.168.1.16/dev/Custom/file.pdf"),
            "//192.168.1.16/dev/Custom/file.pdf",
        )
        self.assertEqual(
            DatabaseManager.format_relative_db_path("/var/data/Custom/file.pdf"),
            "/var/data/Custom/file.pdf",
        )

    def test_load_saved_configuration_preserves_unc_output_folder(self):
        proj_id = self.osm_view.combo_project_select.currentData() or 1
        fake_cfg = {
            "ProjectConfigId": 1,
            "ProjectId": proj_id,
            "TemplateId": self.osm_view.combo_template.currentData(),
            "BarcodeId": self.osm_view.combo_barcode.currentData(),
            "ProjectPaperId": 1,
            "PaperId": 1,
            "input_folder": os.path.join(self.tmpdir.name, "in"),
            "output_folder": "//192.168.1.16/dev/OSM",
            "ocr_validation_mode": "on_scan",
            "ProjectName": "Mid Exam",
        }
        with patch.object(self.osm_view.db, "get_project_configuration", return_value=fake_cfg), \
             patch("czur_app.ui.osm_scanner_view.get_output_drive", return_value="//192.168.1.16/dev/OSM"):
            self.osm_view._load_saved_project_configuration()

        paper_id = self.osm_view.combo_paper_code.currentData() or 1
        self.assertEqual(
            self.osm_view.txt_config_output_folder.text().strip(),
            f"//192.168.1.16/dev/OSM/{proj_id}/{paper_id}/copies",
        )

    def test_explicit_output_drive_overrides_stale_db_output_folder(self):
        proj_id = self.osm_view.combo_project_select.currentData() or 1
        fake_cfg = {
            "ProjectConfigId": 4,
            "ProjectId": proj_id,
            "TemplateId": self.osm_view.combo_template.currentData(),
            "UniqueCodeId": self.osm_view.combo_barcode.currentData(),
            "ProjectPaperId": 44,
            "PaperId": 44,
            "output_folder": "//192.168.1.24/e/hosted apps/OSM/OSM/10/44/copies",
            "ocr_validation_mode": "on_scan",
            "ProjectName": "December 2026",
        }
        new_drive = "//192.168.1.16/dev/OSM"
        with patch.object(self.osm_view.db, "get_project_configuration", return_value=fake_cfg), \
             patch("czur_app.ui.osm_scanner_view.get_output_drive", return_value=new_drive):
            self.osm_view._load_saved_project_configuration()
            self.assertEqual(self.osm_view._effective_output_base(), new_drive)

        paper_id = self.osm_view.combo_paper_code.currentData() or 1
        self.assertEqual(
            self.osm_view.txt_config_output_folder.text().strip(),
            f"{new_drive}/{proj_id}/{paper_id}/copies",
        )
        # Project Dashboard table must not include an Output Directory column
        headers = [
            self.osm_view.table_projects.horizontalHeaderItem(i).text().replace(" ⇅", "").strip()
            for i in range(self.osm_view.table_projects.columnCount())
        ]
        self.assertNotIn("Output Directory", headers)
        self.assertEqual(headers, ["S.No.", "Project Name", "Paper Code", "Template", "Unique Code Rule", "Status", "Actions"])

    def test_live_pdf_saves_inside_custom_folder_even_with_osm_in_path(self):
        custom_osm_root = os.path.join(self.tmpdir.name, "share_mock", "OSM").replace("\\", "/")
        os.makedirs(custom_osm_root, exist_ok=True)
        self.osm_view.txt_config_output_folder.setText(custom_osm_root)

        if self.osm_view.combo_template.count() > 0:
            self.osm_view.combo_template.setCurrentIndex(0)
        if self.osm_view.combo_barcode.count() > 0:
            self.osm_view.combo_barcode.setCurrentIndex(0)

        self.osm_view.set_ocr_validation_mode("off")
        self.osm_view.txt_live_bundle_no.setText("BND-101")
        with patch("czur_app.ui.osm_scanner_view.get_output_drive", return_value=custom_osm_root):
            self.osm_view._suppress_dialogs = True
            self.osm_view._start_live_scan_session()
            self.osm_view._suppress_dialogs = False
            self.assertTrue(self.osm_view._live_session_active)
            self.assertTrue(
                self.osm_view._live_session_pdf_path.startswith(custom_osm_root + "/"),
                f"Draft PDF path {self.osm_view._live_session_pdf_path} must stay inside {custom_osm_root}",
            )

            # Scan pages matching template minimum requirement (mock template validation strictly for fast test)
            img = np.full((300, 220, 3), 240, dtype=np.uint8)
            cv2.putText(img, "PAGE 1", (20, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 20), 2)
            p1 = os.path.join(self.tmpdir.name, "p1.jpg")
            cv2.imwrite(p1, img)
            self.osm_view.on_live_scan_page_added(p1)

            with patch("utils.pdf_generator.PDFGenerator.validate_template_configuration", return_value=(True, "")), \
                 patch.object(self.osm_view.db, "insert_pdf_record", return_value=999999) as mock_ins, \
                 patch.object(self.osm_view.db, "mark_candidate_scanned", return_value=True):
                self.osm_view._compile_live_booklet(show_dialog=False)
            self.assertTrue(mock_ins.called)

        proj_id = str(self.osm_view.combo_project_select.currentData() or "1")
        paper_id = str(self.osm_view.combo_paper_code.currentData() or "1")
        p_paper_id = self.osm_view.db._resolve_project_paper_id(paper_id, project_id=proj_id)
        expected_dir = os.path.join(custom_osm_root, str(proj_id), str(p_paper_id), "copies")
        created_pdfs = [f for f in os.listdir(expected_dir) if f.lower().endswith(".pdf") and "_LIVE_" not in f]
        self.assertGreaterEqual(len(created_pdfs), 1, f"Expected finalized PDF inside {expected_dir}, found: {os.listdir(expected_dir)}")
        ins_kwargs = mock_ins.call_args.kwargs
        self.assertTrue(
            os.path.normpath(ins_kwargs["pdf_location"]).startswith(os.path.normpath(custom_osm_root)),
            f"pdf_location must point to {custom_osm_root}, got {ins_kwargs['pdf_location']}",
        )

    def test_open_selected_pdf_shows_inline_in_right_half_pane_without_browser(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTableWidgetItem
        from reportlab.pdfgen import canvas

        os.makedirs("scratch", exist_ok=True)
        with tempfile.TemporaryDirectory(dir="scratch") as rel_root:
            rel_dir = os.path.join(rel_root, "OSM", "1", "1", "copies")
            os.makedirs(rel_dir, exist_ok=True)
            pdf_file = os.path.join(rel_dir, "SAMPLE.pdf")
            c = canvas.Canvas(pdf_file)
            for pnum in range(1, 7):
                c.drawString(72, 720, f"Page {pnum}")
                c.showPage()
            c.save()

            self.osm_view.table_records.setRowCount(1)
            item = QTableWidgetItem("SAMPLE.pdf")
            rel_fwd = os.path.relpath(pdf_file, os.getcwd()).replace("\\", "/")
            item.setData(Qt.ItemDataRole.UserRole, rel_fwd)
            self.osm_view.table_records.setItem(0, 1, item)
            self.osm_view.table_records.selectRow(0)

            self.osm_view.stack_pages.setCurrentWidget(self.osm_view.tab_records)
            self.osm_view.resize(1280, 800)
            self.osm_view.show()
            self.app.processEvents()

            self.assertTrue(self.osm_view.records_pdf_preview_panel.isHidden())
            with patch("os.startfile") as mock_start:
                self.osm_view._open_selected_pdf(from_double_click=True)
            mock_start.assert_not_called()
            self.app.processEvents()

            self.assertFalse(self.osm_view.records_pdf_preview_panel.isHidden())
            self.assertTrue(self.osm_view.table_records.isColumnHidden(3))
            self.assertLessEqual(
                self.osm_view.header_records.height(),
                85,
                f"Audit Records header should remain compact, got height={self.osm_view.header_records.height()}",
            )
            self.assertEqual(
                os.path.normpath(self.osm_view._records_pdf_path_loaded),
                os.path.abspath(pdf_file),
            )
            if self.osm_view._records_pdf_doc is not None:
                self.assertEqual(self.osm_view._records_pdf_doc.pageCount(), 6)
                self.assertEqual(self.osm_view.lbl_rec_pdf_page_info.text(), "1 / 6")
                self.osm_view._step_records_pdf_page(1)
                self.app.processEvents()
                self.assertEqual(self.osm_view.lbl_rec_pdf_page_info.text(), "2 / 6")

            self.osm_view.btn_close_rec_pdf_preview.click()
            self.assertTrue(self.osm_view.records_pdf_preview_panel.isHidden())
            self.assertFalse(self.osm_view.table_records.isColumnHidden(3))
            self.assertIsNone(self.osm_view._records_pdf_path_loaded)


if __name__ == "__main__":
    unittest.main()
