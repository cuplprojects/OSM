import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

import database.db_config as db_config_mod
from database.connection import DatabaseManager
from database.sync_service import DatabaseSyncService


class TestTemplateSaveAndConfig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def test_visual_template_editor_with_sample_images_does_not_overwrite_with_defaults(self):
        from czur_app.ui.visual_template_editor import VisualTemplateEditorDialog

        with tempfile.TemporaryDirectory() as tmpdir:
            s1 = os.path.join(tmpdir, "p1.jpg")
            s2 = os.path.join(tmpdir, "p2.jpg")
            # Minimal valid image bytes
            import cv2
            import numpy as np
            blank = np.full((120, 90, 3), 255, dtype=np.uint8)
            cv2.imwrite(s1, blank)
            cv2.imwrite(s2, blank)

            saved_store = {}

            def fake_save_template(payload):
                tid = 901
                row = dict(payload)
                row["template_id"] = tid
                saved_store[tid] = row
                return tid

            def fake_update_template(tid, payload):
                row = dict(saved_store.get(tid, {}))
                row.update(payload)
                saved_store[tid] = row
                return True

            fake_db = MagicMock()
            fake_db.save_template.side_effect = fake_save_template
            fake_db.update_template.side_effect = fake_update_template
            fake_db.get_templates.return_value = []

            old_cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                with patch("czur_app.ui.visual_template_editor.get_db_connection", return_value=fake_db), \
                     patch.object(VisualTemplateEditorDialog, "_confirm_save_summary", return_value=True), \
                     patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok):
                    dlg = VisualTemplateEditorDialog(template_data=None)
                    dlg.txt_tpl_name.setText("dec")
                    dlg.spin_total_pages.setValue(5)
                    dlg.spin_skip_pages.setValue(2)
                    dlg.spin_range_start.setValue(1)
                    dlg.spin_range_end.setValue(3)
                    dlg.chk_has_barcode.setChecked(False)
                    dlg.chk_has_page_no.setChecked(True)
                    dlg.txt_page_no_pos.setText("337,1013,135,55")
                    dlg.txt_blur_pos.setText("148,4,848,1076")
                    dlg.spin_blur_pages.setValue(1)
                    dlg.sample_page_files = [s1, s2]

                    dlg._save_template(as_new=False)

                self.assertEqual(dlg.saved_template_id, 901)
                final_row = saved_store[901]
                self.assertEqual(final_row["template_name"], "dec")
                self.assertEqual(final_row["total_pages"], 5)
                self.assertEqual(final_row["skip_pages"], 2)
                self.assertEqual(final_row["page_range"], "1-3")
                self.assertFalse(final_row["has_barcode"])
                self.assertEqual(final_row["page_no_position"], "337,1013,135,55")
                self.assertEqual(final_row["blur_area"], "148,4,848,1076")
                self.assertIn("tpl_901", final_row.get("sample_images", ""))
            finally:
                os.chdir(old_cwd)

    def test_update_template_preserves_existing_fields_on_partial_payload(self):
        dm = object.__new__(DatabaseManager)
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        fake_cursor.rowcount = 1
        dm.get_raw_connection = MagicMock(return_value=fake_conn)
        dm.get_template_by_id = MagicMock(return_value={
            "template_id": 77,
            "template_name": "dec",
            "total_pages": 5,
            "skip_pages": 2,
            "page_range": "1-3",
            "page_dimension": "A4:146,4,843,1073",
            "page_no_position": "337,1013,135,55",
            "has_barcode": 0,
            "has_page_number": 1,
            "barcode_dimensions": "",
            "barcode_position": "None",
            "blur_area": "148,4,848,1076",
            "blur_pages_count": 1,
            "dpi": 300,
            "quality": 90,
            "brightness": 0,
            "brightness_pages": "ALL",
            "pages_per_image": 1,
            "page_layout": "single",
            "auto_split_facing": 0,
            "first_spread_inside_cover": 0,
            "ocr_validation_mode": "on_scan",
            "right_page_no_position": None,
            "sample_images": None,
        })

        ok = dm.update_template(77, {"sample_images": '["a.jpg"]'})
        self.assertTrue(ok)
        executed_vals = fake_cursor.execute.call_args[0][1]
        self.assertEqual(executed_vals[0], "dec")
        self.assertEqual(executed_vals[5], 5)
        self.assertEqual(executed_vals[6], "1-3")
        self.assertEqual(executed_vals[9], 2)
        self.assertEqual(executed_vals[22], '["a.jpg"]')

    def test_sync_template_configuration_preserves_newer_local_and_syncs_extended_cols(self):
        svc = object.__new__(DatabaseSyncService)
        loc_cur = MagicMock()
        peer_cur = MagicMock()
        svc._peer_table_exists = MagicMock(return_value=True)
        full_cols = {
            "template_id", "template_name", "barcode_dimensions", "page_dimension",
            "page_no_position", "barcode_position", "total_pages", "page_range",
            "has_barcode", "has_page_number", "skip_pages", "blur_area", "blur_pages_count",
            "dpi", "quality", "brightness", "brightness_pages", "pages_per_image",
            "page_layout", "auto_split_facing", "first_spread_inside_cover",
            "ocr_validation_mode", "right_page_no_position", "sample_images",
            "status", "created_at", "updated_at",
        }
        svc._get_column_names = MagicMock(return_value=full_cols)

        now = datetime(2026, 12, 6, 12, 35, 0)
        older = now - timedelta(minutes=5)
        loc_row = {
            "template_id": 690, "template_name": "dec", "total_pages": 5, "skip_pages": 2,
            "page_range": "1-3", "pages_per_image": 1, "page_layout": "single",
            "ocr_validation_mode": "on_scan", "sample_images": '["a.jpg"]',
            "created_at": now, "updated_at": now, "status": 1,
        }
        stale_peer_row = {
            "template_id": 690, "template_name": "Untitled Template", "total_pages": 32,
            "skip_pages": 0, "page_range": "1-32", "created_at": older, "updated_at": older, "status": 1,
        }

        peer_cur.fetchone.return_value = ("brightness_pages",)
        loc_cur.fetchone.return_value = ("brightness_pages",)
        peer_cur.fetchall.return_value = [stale_peer_row]
        loc_cur.fetchall.return_value = [loc_row]
        peer_cur.rowcount = 1
        loc_cur.rowcount = 1

        pulled, pushed = svc._sync_template_configuration(loc_cur, peer_cur)
        self.assertEqual(pulled, 0, "Stale peer row must not overwrite newer local template")
        self.assertEqual(pushed, 1, "Newer local template must be pushed to peer")
        push_sql = peer_cur.execute.call_args[0][0]
        self.assertIn("pages_per_image", push_sql)
        self.assertIn("ocr_validation_mode", push_sql)

    def test_db_config_output_drive_and_local_desktop_mode_persistence(self):
        orig_file = db_config_mod.CONFIG_FILE
        orig_cfg = dict(db_config_mod.DB_CONFIG)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_cfg_path = os.path.join(tmpdir, "db_config.json")
            db_config_mod.CONFIG_FILE = tmp_cfg_path
            try:
                ok = db_config_mod.save_db_config({
                    "host": "127.0.0.1",
                    "port": 3306,
                    "user": "root",
                    "password": "",
                    "database": "osm_desktop",
                    "sync_target_host": "192.168.1.27",
                    "sync_target_port": 3306,
                    "sync_target_user": "VM5",
                    "sync_target_password": "secret",
                    "sync_target_database": "osm",
                    "output_drive": r"\\192.168.1.16\dev\OSM\\",
                })
                self.assertTrue(ok)
                self.assertEqual(db_config_mod.get_output_drive(), "//192.168.1.16/dev/OSM")
                with open(tmp_cfg_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                self.assertEqual(raw["db_mode"], "local")
                self.assertEqual(raw["sync_target_host"], "192.168.1.27")
                self.assertEqual(raw["output_drive"], "//192.168.1.16/dev/OSM")

                loaded = db_config_mod.load_db_config()
                self.assertEqual(loaded["host"], "127.0.0.1")
                self.assertEqual(loaded["db_mode"], "local")
                self.assertEqual(loaded["output_drive"], "//192.168.1.16/dev/OSM")
            finally:
                db_config_mod.CONFIG_FILE = orig_file
                db_config_mod.DB_CONFIG.clear()
                db_config_mod.DB_CONFIG.update(orig_cfg)

    def test_database_sync_widget_local_preset_and_output_drive_ui(self):
        from czur_app.ui.database_sync_dialog import DatabaseSyncWidget

        fake_svc = MagicMock()
        fake_svc.peer_database_name = "osm"
        fake_svc.is_auto_sync_active = False
        fake_svc.get_sync_status.return_value = {
            "mysql_online": True,
            "mysql_database": "osm_desktop",
            "peer_database": "osm",
            "mysql_host": "192.168.1.27",
            "mysql_port": 3306,
            "auto_sync_running": False,
            "auto_sync_interval": 60,
            "last_synced_at": "Now",
            "table_counts": {},
        }
        orig_file = db_config_mod.CONFIG_FILE
        orig_cfg = dict(db_config_mod.DB_CONFIG)
        with tempfile.TemporaryDirectory() as tmpdir:
            db_config_mod.CONFIG_FILE = os.path.join(tmpdir, "db_config.json")
            try:
                with patch("czur_app.ui.database_sync_dialog.get_sync_service", return_value=fake_svc), \
                     patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok):
                    w = DatabaseSyncWidget()
                    w.txt_host.setText("192.168.1.27")
                    w.txt_sync_host.setText("")
                    w._apply_local_db_preset()
                    self.assertEqual(w.txt_host.text(), "127.0.0.1")
                    self.assertEqual(w.combo_db_mode.currentData(), "local")
                    self.assertEqual(w.txt_sync_host.text(), "192.168.1.27")

                    emitted_drives = []
                    w.output_drive_changed.connect(emitted_drives.append)
                    w.txt_output_drive.setText(r"D:\CustomOutput\OSM")
                    w._save_output_drive_config()
                    self.assertEqual(emitted_drives, ["D:/CustomOutput/OSM"])
                    self.assertEqual(db_config_mod.get_output_drive(), "D:/CustomOutput/OSM")
            finally:
                db_config_mod.CONFIG_FILE = orig_file
                db_config_mod.DB_CONFIG.clear()
                db_config_mod.DB_CONFIG.update(orig_cfg)

    def test_insert_pdf_record_stores_bundle_no_and_active_user_id(self):
        dm = object.__new__(DatabaseManager)
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        fake_cursor.lastrowid = 505
        dm.get_raw_connection = MagicMock(return_value=fake_conn)
        dm._resolve_project_paper_id = MagicMock(return_value=12)
        dm._trigger_background_sync = MagicMock()

        with patch("services.auth_manager.auth_manager") as mock_auth:
            mock_auth.current_user = {"Id": 42, "Name": "ScannerOp"}
            rec_id = dm.insert_pdf_record(
                pdf_name="CS101-BND-09-001.pdf",
                pdf_location="OSM/1/12/copies/CS101-BND-09-001.pdf",
                generated_barcode="CS101-BND-09-001",
                total_pages=10,
                project_id=1,
                projectpaperid=12,
                bundle_no="  BND-09  ",
            )

        self.assertEqual(rec_id, 505)
        sql, vals = fake_cursor.execute.call_args[0]
        self.assertNotIn("paper_code", sql)
        self.assertNotIn("serial_no", sql)
        self.assertIn("bundle_no", sql)
        self.assertIn("user_id", sql)
        self.assertEqual(vals[4], "CS101-BND-09-001")
        self.assertEqual(vals[6], "BND-09")
        self.assertEqual(vals[7], 42)

    def test_barcode_config_dialog_and_paper_bundle_serial_formatting(self):
        from services.barcode_reader import BarcodeReader
        from czur_app.ui.barcode_config_dialog import BarcodeConfigDialog

        code = BarcodeReader.format_composite_barcode(
            paper_code="CS101",
            bundle_no="BND05",
            serial_no=7,
            barcode_config={
                "IncludePaperCode": 1,
                "IncludeBundleNo": 1,
                "SerialDigits": 3,
                "CustomFormat": "{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}",
            },
        )
        self.assertEqual(code, "CS101-BND05-007")
        page_code = BarcodeReader.format_composite_barcode(
            paper_code="CS101",
            bundle_no="BND05",
            serial_no=7,
            barcode_config={"SerialDigits": 4, "CustomFormat": "{PAPER_CODE}_{BUNDLE_NO}_{SERIAL}_P{PAGE:02d}"},
            page_num=2,
        )
        self.assertEqual(page_code, "CS101_BND05_0007-P02")

        # Unique composite barcode advances past existing generated_barcode rows in pdf_records
        dm_u = object.__new__(DatabaseManager)
        dm_u.get_next_barcode_serial = MagicMock(return_value=1)
        dm_u.is_generated_barcode_unique = MagicMock(side_effect=[False, False, True])
        uniq_bc, uniq_ser = dm_u.generate_unique_composite_barcode(
            paper_code="CS101",
            bundle_no="BND05",
            barcode_config={"IncludePaperCode": 1, "IncludeBundleNo": 1, "SerialDigits": 3},
        )
        self.assertEqual(uniq_bc, "CS101-BND05-003")
        self.assertEqual(uniq_ser, 3)

        fake_db = MagicMock()
        fake_db.save_barcode.return_value = 88
        with patch("czur_app.ui.barcode_config_dialog.get_db_connection", return_value=fake_db), \
             patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok):
            dlg = BarcodeConfigDialog(barcode_data={
                "BarcodeId": 12,
                "BarcodeText": "RULE_12",
                "BarcodeType": "Code 128",
                "Position": "BOTTOM_RIGHT",
                "IncludePaperCode": 1,
                "IncludeBundleNo": 1,
                "SerialStart": 5,
                "SerialDigits": 4,
                "CustomFormat": "{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}",
            })
            self.assertIn("CS101-BND01-0005-P01", dlg.lbl_preview_text.text())
            dlg._save()

        self.assertEqual(dlg.saved_barcode_id, 88)
        save_kw = fake_db.save_barcode.call_args.kwargs
        self.assertFalse(hasattr(dlg, "txt_prefix"))
        self.assertFalse(hasattr(dlg, "combo_separator"))
        self.assertGreaterEqual(dlg.spin_serial_digits.minimumWidth(), 85)
        self.assertEqual(save_kw["barcode_id"], 12)
        self.assertTrue(save_kw["include_paper_code"])
        self.assertTrue(save_kw["include_bundle_no"])
        self.assertEqual(save_kw["serial_digits"], 4)
        self.assertEqual(save_kw["serial_start"], 5)
        self.assertEqual(save_kw["position"], "BOTTOM_RIGHT")

    def test_bundle_number_compulsory_before_start_scanning(self):
        from czur_app.ui.osm_scanner_view import OSMScannerView, BundleNumberPromptDialog
        from PyQt6.QtWidgets import QLineEdit, QComboBox, QWidget

        view = OSMScannerView.__new__(OSMScannerView)
        QWidget.__init__(view)
        view._suppress_dialogs = False
        view._live_session_active = False
        view.txt_live_bundle_no = QLineEdit("")
        view.combo_project_select = QComboBox()
        view.combo_project_select.addItem("Mid Exam", 1)
        view.combo_paper_code = QComboBox()
        view.combo_paper_code.addItem("CS101", 1)
        view.combo_template = QComboBox()
        view.combo_barcode = QComboBox()
        view.txt_config_output_folder = QLineEdit("OSM/1/1/copies")
        view._check_scan_configuration = MagicMock(return_value=True)
        view._update_live_config_banner = MagicMock()

        # 1. Cancelled prompt -> scanning must NOT start
        with patch.object(BundleNumberPromptDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            view._start_live_scan_session()
        self.assertFalse(view._live_session_active)
        self.assertEqual(view.txt_live_bundle_no.text(), "")

        # 2. Prompt validation rejects empty input and accepts non-empty Bundle No
        prompt = BundleNumberPromptDialog(initial_bundle="")
        prompt._on_confirm()
        self.assertFalse(prompt.lbl_error.isHidden())
        prompt.txt_bundle.setText("  BND-2026-A  ")
        prompt._on_confirm()
        self.assertEqual(prompt.bundle_no, "BND-2026-A")

        # 3. Accepted prompt populates txt_live_bundle_no and returns it
        with patch.object(BundleNumberPromptDialog, "exec", return_value=QDialog.DialogCode.Accepted), \
             patch.object(BundleNumberPromptDialog, "bundle_no", new="BND-2026-A"):
            res = view._ensure_bundle_number_before_scan(always_prompt=True)
        self.assertEqual(res, "BND-2026-A")
        self.assertEqual(view.txt_live_bundle_no.text(), "BND-2026-A")

        # 4. Even when a previous bundle number exists, starting a new scan STILL prompts every time
        with patch.object(BundleNumberPromptDialog, "exec", return_value=QDialog.DialogCode.Rejected) as mock_exec:
            view._start_live_scan_session()
        self.assertEqual(mock_exec.call_count, 1)
        self.assertFalse(view._live_session_active)

    def test_main_window_update_banner_ui_active_renders_bundle_no(self):
        from czur_app.ui.main_window import MainWindow
        from PyQt6.QtWidgets import QFrame, QLabel, QComboBox, QPushButton, QWidget

        win = MainWindow.__new__(MainWindow)
        QWidget.__init__(win)
        win.project_scan_banner = QFrame()
        win.lbl_banner_dot = QLabel()
        win.lbl_banner_title = QLabel()
        win.lbl_banner_detail = QLabel()
        win.btn_banner_config_project = QPushButton()
        win.lbl_banner_proj = QLabel()
        win.combo_banner_project = QComboBox()
        win.lbl_banner_paper = QLabel()
        win.combo_banner_paper = QComboBox()
        win.btn_banner_finalize = QPushButton()
        win.btn_banner_view_table = QPushButton()
        win.btn_banner_stop_session = QPushButton()
        win.osm_view = MagicMock()
        win.osm_view.live_booklet_images = []
        win.osm_view._get_ocr_validation_mode.return_value = "on_scan"
        win.osm_view._get_active_template_config.return_value = {"pages_per_image": 1}
        win._update_ocr_toggle_ui = MagicMock()
        win._update_scan_mode_buttons = MagicMock()
        win._sync_banner_projects = MagicMock()
        win._sync_banner_papers = MagicMock()

        win._update_banner_ui_active({
            "project_name": "December 2026",
            "paper_name": "CS101",
            "total_pages": 32,
            "pdf_filename": "draft.pdf",
            "bundle_no": "BND-77",
        })
        self.assertIn("BND-77", win.lbl_banner_title.text())

    def test_barcode_config_dialog_project_to_paper_code_cascade(self):
        from czur_app.ui.barcode_config_dialog import BarcodeConfigDialog

        fake_db = MagicMock()
        fake_db.get_projects.return_value = [
            {"ProjectId": 10, "ProjectName": "Dec 2026 Exams"},
            {"ProjectId": 20, "ProjectName": "Jan 2027 Exams"},
        ]

        def _papers_for_project(project_id=None):
            if project_id == 10:
                return [{"ProjectPaperId": 101, "PaperId": 1, "PaperCode": "CS101", "PaperName": "Computer Science"}]
            if project_id == 20:
                return [{"ProjectPaperId": 202, "PaperId": 2, "PaperCode": "MATH202", "PaperName": "Calculus"}]
            return []

        fake_db.get_project_papers.side_effect = _papers_for_project
        fake_db.save_barcode.return_value = 9

        with patch("czur_app.ui.barcode_config_dialog.get_db_connection", return_value=fake_db):
            dlg = BarcodeConfigDialog(project_id=20, paper_id=202)
            self.assertEqual(dlg.combo_project.currentData(), 20)
            self.assertEqual(dlg.combo_paper_code.currentText(), "MATH202 - Calculus")
            self.assertIn("MATH202-BND01-001-P01", dlg.lbl_preview_text.text())

            # Switching project reloads Paper Codes for the chosen project
            idx_proj10 = dlg.combo_project.findData(10)
            dlg.combo_project.setCurrentIndex(idx_proj10)
            self.assertEqual(dlg.combo_paper_code.count(), 1)
            self.assertEqual(dlg.combo_paper_code.currentText(), "CS101 - Computer Science")
            self.assertIn("CS101-BND01-001-P01", dlg.lbl_preview_text.text())

    def test_calculate_bundle_split_230_by_50_and_edge_cases(self):
        from database.connection import DatabaseManager

        self.assertEqual(DatabaseManager.calculate_bundle_split(230, 50), [50, 50, 50, 50, 30])
        self.assertEqual(DatabaseManager.calculate_bundle_split(200, 50), [50, 50, 50, 50])
        self.assertEqual(DatabaseManager.calculate_bundle_split(30, 50), [30])
        with self.assertRaises(ValueError):
            DatabaseManager.calculate_bundle_split(0, 50)
        with self.assertRaises(ValueError):
            DatabaseManager.calculate_bundle_split(100, 0)

    def test_receive_copies_and_create_bundles_inserts_receipt_and_five_bundles(self):
        from database.connection import DatabaseManager

        dm = DatabaseManager.__new__(DatabaseManager)
        fake_conn = MagicMock()
        fake_cur = MagicMock()
        fake_conn.cursor.return_value = fake_cur
        # Sequence after _ensure... + INSERT receipt -> fetchone() returns existing max sequence = 2
        fake_cur.fetchone.return_value = (2,)
        # Track lastrowid across receipt insert and 5 bundle inserts
        type(fake_cur).lastrowid = property(lambda s: 99 if s.execute.call_count <= 4 else 200 + s.execute.call_count)
        dm.get_raw_connection = MagicMock(return_value=fake_conn)

        res = dm.receive_copies_and_create_bundles(
            project_id=10,
            paper_code="CS101",
            copies_received=230,
            create_bundles=True,
            bundle_quantity=50,
            projectpaperid=101,
            paper_id=1,
            paper_name="Computer Science",
            user_id=7,
            remarks="Challan #45",
        )

        self.assertEqual(res["bundle_count"], 5)
        self.assertEqual([b["copies_count"] for b in res["bundles"]], [50, 50, 50, 50, 30])
        self.assertEqual(
            [b["bundle_no"] for b in res["bundles"]],
            ["3", "4", "5", "6", "7"],
        )
        fake_conn.commit.assert_called_once()

    def test_receive_copies_page_ui_navigation_cascade_and_save(self):
        from czur_app.ui.osm_scanner_view import OSMScannerView
        from PyQt6.QtWidgets import QMessageBox

        fake_db = MagicMock()
        fake_db.get_projects.return_value = [
            {"ProjectId": 10, "ProjectName": "Dec 2026 Exams"},
            {"ProjectId": 20, "ProjectName": "Jan 2027 Exams"},
        ]

        def _papers_for_project(project_id=None):
            if project_id == 10:
                return [{"ProjectPaperId": 101, "PaperId": 1, "PaperCode": "CS101", "PaperName": "Computer Science"}]
            if project_id == 20:
                return [{"ProjectPaperId": 202, "PaperId": 2, "PaperCode": "MATH202", "PaperName": "Calculus"}]
            return []

        fake_db.get_project_papers.side_effect = _papers_for_project
        fake_db.get_subjects.return_value = []
        fake_db.get_templates.return_value = []
        fake_db.get_barcodes.return_value = []
        fake_db.get_copy_receipts.return_value = []
        fake_db.get_copy_bundles.return_value = []
        fake_db.get_project_configuration.return_value = None
        fake_db.get_paginated_pdf_records.return_value = {"items": [], "total_count": 0}
        fake_db.receive_copies_and_create_bundles.return_value = {
            "receipt_id": 12,
            "copies_received": 230,
            "bundle_count": 5,
            "bundles": [],
        }

        with patch("czur_app.ui.osm_scanner_view.get_db_connection", return_value=fake_db), \
             patch("czur_app.ui.osm_scanner_view.auth_manager") as mock_auth:
            mock_auth.is_authenticated = True
            mock_auth.is_admin.return_value = True
            mock_auth.current_user = {"Id": 7, "Name": "Operator"}
            mock_auth.has_any_permission.return_value = True
            mock_auth.has_permission.return_value = True
            dm = MagicMock()
            dm.workspace_dir = ""
            view = OSMScannerView(dm)
            self.assertIn(view.btn_nav_receive_copies, view._nav_btn_map)
            self.assertEqual(view._nav_btn_map[view.btn_nav_receive_copies], view.tab_receive_copies)
            self.assertFalse(hasattr(view, "txt_rc_bundle_prefix"))

            view.switch_to_page(view.tab_receive_copies)
            self.assertEqual(view.stack_pages.currentWidget(), view.tab_receive_copies)
            self.assertEqual(view.table_rc_bundles.columnCount(), 5)
            self.assertFalse(hasattr(view, "_use_bundle_for_scan"))

            # Check live bundle split preview for default 230 copies & 50 bundle quantity
            self.assertIn("4 bundle(s) x 50 copies + 1 bundle x 30 copies = 5 total bundle(s)", view.lbl_rc_split_preview.text())

            # Toggle create bundles off updates preview and disables bundle quantity spinbox
            view.chk_rc_create_bundles.setChecked(False)
            self.assertFalse(view.spin_rc_bundle_qty.isEnabled())
            self.assertIn("without auto-creating bundles", view.lbl_rc_split_preview.text())

            view.chk_rc_create_bundles.setChecked(True)
            self.assertTrue(view.spin_rc_bundle_qty.isEnabled())

            # Select Project 20 and verify Paper Code cascades to MATH202
            view.combo_rc_project.setCurrentIndex(view.combo_rc_project.findData(20))
            self.assertEqual(view.combo_rc_paper.currentText(), "MATH202 - Calculus")

            with patch.object(QMessageBox, "information"):
                view._save_receive_copies()

            fake_db.receive_copies_and_create_bundles.assert_called_once()
            kwargs = fake_db.receive_copies_and_create_bundles.call_args.kwargs
            self.assertEqual(kwargs["project_id"], 20)
            self.assertEqual(kwargs["paper_code"], "MATH202")
            self.assertEqual(kwargs["copies_received"], 230)
            self.assertTrue(kwargs["create_bundles"])
            self.assertEqual(kwargs["bundle_quantity"], 50)
            self.assertEqual(kwargs["user_id"], 7)

    def test_bundle_number_blocked_in_same_project_different_paper_and_allowed_same_pair(self):
        from database.connection import DatabaseManager
        from czur_app.ui.osm_scanner_view import BundleNumberPromptDialog

        dm = DatabaseManager.__new__(DatabaseManager)
        dm._resolve_project_paper_id = MagicMock(side_effect=lambda cand, project_id=None: int(cand) if cand is not None else None)
        dm._trigger_background_sync = MagicMock()

        # 1. Conflict in same project_id=10 with different projectpaperid=42 (bundle '1' owned by pp=47)
        conflict_cur = MagicMock()
        conflict_cur.fetchone.return_value = (47, "CS104")
        conflict_conn = MagicMock()
        conflict_conn.cursor.return_value = conflict_cur
        dm.get_raw_connection = MagicMock(return_value=conflict_conn)

        err = dm.validate_bundle_number_for_project_paper("1", 10, 42)
        self.assertEqual(err, "Bundle number already used")

        # insert_pdf_record enforces the same rule at DB layer
        with self.assertRaises(ValueError):
            dm.insert_pdf_record(
                pdf_name="test.pdf",
                pdf_location="S:/osm/test.pdf",
                generated_barcode="CS101-1-001",
                project_id=10,
                projectpaperid=42,
                bundle_no="1",
            )

        # Prompt dialog keeps itself open and shows error when validator rejects bundle number
        dlg = BundleNumberPromptDialog(
            initial_bundle="1",
            validator=lambda b: err if b == "1" else None,
        )
        with patch.object(dlg, "accept") as mock_accept:
            dlg._on_confirm()
            mock_accept.assert_not_called()
            self.assertFalse(dlg.lbl_error.isHidden())
            self.assertIn("already used", dlg.lbl_error.text())

            # Different unused bundle number succeeds
            dlg.txt_bundle.setText("2")
            dlg._on_confirm()
            mock_accept.assert_called_once()

        # 2. Same (project_id=10, projectpaperid=47) or different project_id=1 -> no conflicting rows -> allowed
        ok_cur = MagicMock()
        ok_cur.fetchone.return_value = None
        ok_conn = MagicMock()
        ok_conn.cursor.return_value = ok_cur
        dm.get_raw_connection = MagicMock(return_value=ok_conn)
        self.assertIsNone(dm.validate_bundle_number_for_project_paper("1", 10, 47))
        self.assertIsNone(dm.validate_bundle_number_for_project_paper("1", 1, 1))

    def test_insert_bundles_for_receipt_skips_project_wide_existing_bundle_numbers(self):
        from database.connection import DatabaseManager

        dm = DatabaseManager.__new__(DatabaseManager)
        fake_cur = MagicMock()
        # First fetchone() = MAX(bundle_sequence) in copy_bundles for project_id -> 5
        fake_cur.fetchone.return_value = (5,)
        # fetchall() calls: 1) copy_bundles in project_id, 2) pdf_records in project_id (say '6' was manually used!)
        fake_cur.fetchall.side_effect = [
            [("1",), ("2",), ("3",), ("4",), ("5",)],
            [("6",)],
        ]

        bundles = dm._insert_bundles_for_receipt_cursor(
            cursor=fake_cur,
            receipt_id=9,
            project_id=10,
            projectpaperid=42,
            paper_code="CS101",
            copies_received=120,
            bundle_quantity=50,
            user_id=7,
        )
        # Skips 1..5 from copy_bundles and 6 from pdf_records -> creates 7, 8, 9
        self.assertEqual([b["bundle_no"] for b in bundles], ["7", "8", "9"])
        self.assertEqual([b["copies_count"] for b in bundles], [50, 50, 20])

    def test_sync_project_configuration_preserves_newer_local(self):
        from database.sync_service import DatabaseSyncService

        svc = DatabaseSyncService.__new__(DatabaseSyncService)
        svc.db = MagicMock()
        svc._peer_table_exists = MagicMock(return_value=True)
        svc._get_column_names = MagicMock(return_value={
            "ProjectConfigId", "ProjectId", "TemplateId", "BarcodeId",
            "ProjectPaperId", "input_folder", "output_folder", "ocr_validation_mode",
            "status", "created_at", "updated_at"
        })

        newer_local_row = {
            "ProjectConfigId": 4,
            "ProjectId": 10,
            "TemplateId": 698,
            "BarcodeId": 3,
            "ProjectPaperId": 47,
            "input_folder": "C:/scans",
            "output_folder": "//192.168.1.16/dev/OSM/10/47/copies",
            "ocr_validation_mode": "on_scan",
            "status": 1,
            "created_at": "2026-12-05 13:12:53",
            "updated_at": "2026-12-06 16:25:00",
        }
        stale_peer_row = {
            "ProjectConfigId": 4,
            "ProjectId": 10,
            "TemplateId": 4,
            "BarcodeId": 1,
            "ProjectPaperId": 42,
            "input_folder": "C:/old",
            "output_folder": "//192.168.1.16/dev/OSM/10/42/copies",
            "ocr_validation_mode": "on_scan",
            "status": 1,
            "created_at": "2026-12-05 13:12:53",
            "updated_at": "2026-12-05 13:12:53",
        }

        loc_cur = MagicMock()
        loc_cur.fetchall.side_effect = [[newer_local_row], [newer_local_row]]
        peer_cur = MagicMock()
        peer_cur.fetchall.return_value = [stale_peer_row]
        peer_cur.rowcount = 1

        pulled, pushed = svc._sync_project_configuration(loc_cur, peer_cur)
        self.assertEqual(pulled, 0)
        self.assertEqual(pushed, 1)
        # Ensure local cursor never executed an INSERT/UPDATE overwrite from peer
        loc_exec_sqls = [c.args[0] for c in loc_cur.execute.call_args_list]
        self.assertFalse(any("INSERT INTO project_configuration" in s for s in loc_exec_sqls))

    def test_load_masters_data_preserves_active_selections_and_last_project(self):
        from czur_app.ui.osm_scanner_view import OSMScannerView

        fake_db = MagicMock()
        fake_db.get_projects.return_value = [
            {"ProjectId": 7, "ProjectName": "Old Default Project"},
            {"ProjectId": 10, "ProjectName": "December 2026"},
        ]
        fake_db.get_project_papers.return_value = [
            {"ProjectPaperId": 42, "PaperId": 1, "PaperCode": "0180101", "PaperName": "Operating System"},
            {"ProjectPaperId": 47, "PaperId": 2, "PaperCode": "CS104", "PaperName": "Computer Arch"},
        ]
        fake_db.get_subjects.return_value = []
        fake_db.get_templates.return_value = [
            {"template_id": 715, "template_name": "Default Tpl", "total_pages": 32},
            {"template_id": 698, "template_name": "Dec Tpl", "total_pages": 24},
        ]
        fake_db.get_barcodes.return_value = [
            {"BarcodeId": 1, "BarcodeText": "RULE_OLD", "BarcodeType": "Code 128", "Position": "TOP_RIGHT"},
            {"BarcodeId": 3, "BarcodeText": "RULE_NEW", "BarcodeType": "Code 128", "Position": "TOP_RIGHT"},
        ]
        fake_db.get_paper_codes.return_value = []
        fake_db.get_copy_receipts.return_value = []
        fake_db.get_copy_bundles.return_value = []
        fake_db.get_paginated_pdf_records.return_value = {"items": [], "total_count": 0}
        fake_db.get_project_configuration.return_value = {
            "ProjectConfigId": 4,
            "ProjectId": 10,
            "ProjectName": "December 2026",
            "TemplateId": 698,
            "BarcodeId": 3,
            "ProjectPaperId": 47,
            "input_folder": "C:/scans",
            "output_folder": "//192.168.1.16/dev/OSM/10/47/copies",
        }

        with patch("czur_app.ui.osm_scanner_view.get_db_connection", return_value=fake_db):
            dm = MagicMock()
            dm.workspace_dir = ""
            view = OSMScannerView(dm)
            view.combo_project_select.setCurrentIndex(view.combo_project_select.findData(10))
            view.combo_template.setCurrentIndex(view.combo_template.findData(698))
            view.combo_barcode.setCurrentIndex(view.combo_barcode.findData(3))
            view.combo_paper_code.setCurrentIndex(view.combo_paper_code.findData(47))

            # Simulate auto-sync triggering _load_masters_data()
            view._load_masters_data()

            self.assertEqual(view.combo_project_select.currentData(), 10)
            self.assertEqual(view.combo_template.currentData(), 698)
            self.assertEqual(view.combo_barcode.currentData(), 3)
            self.assertEqual(view.combo_paper_code.currentData(), 47)


if __name__ == "__main__":
    unittest.main()
