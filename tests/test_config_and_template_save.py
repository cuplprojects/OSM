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
        # 1. Default widget load & _apply_local_db_preset reads saved 'local_preset' from database_configurations
        preset_store = {
            "active": {
                "host": "10.0.0.5",
                "port": 3307,
                "user": "scanner_op",
                "password": "pw",
                "database": "work_db",
                "db_mode": "server",
                "output_drive": "//filesrv/OSM",
                "sync_target_database": "central_db",
                "sync_target_host": "10.0.0.9",
                "sync_target_port": 3308,
                "sync_target_user": "sync_op",
                "sync_target_password": "spw",
            },
            "local_preset": {
                "host": "127.0.0.1",
                "port": 3306,
                "user": "local_op",
                "password": "lpw",
                "database": "local_osm_db",
                "db_mode": "local",
            },
        }
        fake_db_handle = MagicMock()
        fake_db_handle.get_database_configuration.side_effect = lambda name="active": preset_store.get(name)
        fake_svc.db = fake_db_handle

        orig_file = db_config_mod.CONFIG_FILE
        orig_cfg = dict(db_config_mod.DB_CONFIG)
        with tempfile.TemporaryDirectory() as tmpdir:
            db_config_mod.CONFIG_FILE = os.path.join(tmpdir, "db_config.json")
            try:
                with patch("czur_app.ui.database_sync_dialog.get_sync_service", return_value=fake_svc), \
                     patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok):
                    w = DatabaseSyncWidget()
                    self.assertGreaterEqual(w.spin_port.width(), 100)
                    self.assertGreaterEqual(w.spin_sync_port.width(), 100)
                    self.assertEqual(w.btn_save_output_drive.objectName(), "btnSaveOutputDrive")
                    self.assertIn("#0f766e", w.btn_save_output_drive.styleSheet())
                    self.assertEqual(w.txt_host.text(), "10.0.0.5")
                    self.assertEqual(w.combo_database.currentText(), "work_db")
                    self.assertEqual(w.combo_sync_database.currentText(), "central_db")
                    self.assertEqual(w.combo_sync_peer_form.currentText(), "central_db")
                    self.assertEqual(w.txt_output_drive.text(), "//filesrv/OSM")

                    w.combo_sync_database.setCurrentText("peer_osm")
                    self.assertEqual(w.combo_sync_peer_form.currentText(), "peer_osm")
                    w._save_peer_config()
                    fake_svc.set_sync_peer_config.assert_called_with("10.0.0.9", 3308, "sync_op", "spw", "peer_osm")

                    w.txt_host.setText("192.168.1.27")
                    w.txt_sync_host.setText("")
                    w._apply_local_db_preset()
                    self.assertEqual(w.txt_host.text(), "127.0.0.1")
                    self.assertEqual(w.txt_user.text(), "local_op")
                    self.assertEqual(w.combo_database.currentText(), "local_osm_db")
                    self.assertEqual(w.combo_db_mode.currentData(), "local")
                    self.assertEqual(w.txt_sync_host.text(), "192.168.1.27")

                    emitted_drives = []
                    w.output_drive_changed.connect(emitted_drives.append)
                    w.txt_output_drive.setText(r"D:\CustomOutput\OSM")
                    w._save_output_drive_config()
                    self.assertEqual(emitted_drives, ["D:/CustomOutput/OSM"])
                    self.assertEqual(db_config_mod.get_output_drive(), "D:/CustomOutput/OSM")
                    fake_db_handle.save_database_configuration.assert_called()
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
        self.assertIn("generated_unique_code", sql)
        self.assertIn("inbuilt_unique_code", sql)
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
                "CustomFormat": "{PAPER_CODE}{BUNDLE_NO}{SERIAL}",
            },
        )
        self.assertEqual(code, "CS101BND05007")
        page_code = BarcodeReader.format_composite_barcode(
            paper_code="CS101",
            bundle_no="BND05",
            serial_no=7,
            barcode_config={"SerialDigits": 4, "CustomFormat": "{PAPER_CODE}_{BUNDLE_NO}_{SERIAL}"},
            page_num=2,
        )
        self.assertEqual(page_code, "CS101_BND05_0007-P02")

        # Unique composite code advances past existing generated_barcode rows in pdf_records (no hyphens)
        dm_u = object.__new__(DatabaseManager)
        dm_u.get_next_barcode_serial = MagicMock(return_value=1)
        dm_u.is_generated_barcode_unique = MagicMock(side_effect=[False, False, True])
        uniq_bc, uniq_ser = dm_u.generate_unique_composite_barcode(
            paper_code="CS101",
            bundle_no="05",
            barcode_config={"IncludePaperCode": 1, "IncludeBundleNo": 1, "SerialDigits": 3},
        )
        self.assertEqual(uniq_bc, "CS10105003")
        self.assertEqual(uniq_ser, 3)

        fake_db = MagicMock()
        fake_db.save_barcode.return_value = 88
        with patch("czur_app.ui.barcode_config_dialog.get_db_connection", return_value=fake_db), \
             patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok) as mock_info:
            # 1. Fresh new setup must NOT auto-fill any field or include symbology
            fresh_dlg = BarcodeConfigDialog()
            self.assertFalse(hasattr(fresh_dlg, "combo_type"))
            self.assertEqual(fresh_dlg.txt_identifier.text(), "")
            self.assertEqual(fresh_dlg.txt_format.text(), "")
            self.assertEqual(fresh_dlg.spin_serial_digits.value(), 0)
            self.assertEqual(fresh_dlg.spin_serial_start.value(), 0)
            self.assertIsNone(fresh_dlg.combo_project.currentData())
            self.assertIsNone(fresh_dlg.combo_paper_code.currentData())
            self.assertIsNone(fresh_dlg.combo_position.currentData())
            self.assertFalse(fresh_dlg.chk_use_paper_code.isChecked())
            self.assertFalse(fresh_dlg.chk_use_bundle_no.isChecked())

            # 2. Editing an existing configuration loads its saved values cleanly
            dlg = BarcodeConfigDialog(barcode_data={
                "BarcodeId": 12,
                "BarcodeText": "RULE_12",
                "Position": "BOTTOM_RIGHT",
                "IncludePaperCode": 1,
                "IncludeBundleNo": 1,
                "SerialStart": 5,
                "SerialDigits": 4,
                "CustomFormat": "{PAPER_CODE}{BUNDLE_NO}{SERIAL}",
            })
            self.assertIn("CS101010005", dlg.lbl_preview_text.text())
            self.assertNotIn("-P01", dlg.lbl_preview_text.text())
            dlg._save()

        self.assertEqual(dlg.saved_barcode_id, 88)
        info_msg = mock_info.call_args.args[2]
        self.assertNotIn("ID:", info_msg)
        self.assertIn("Unique Code Configuration", info_msg)
        save_kw = fake_db.save_barcode.call_args.kwargs
        self.assertFalse(hasattr(dlg, "txt_prefix"))
        self.assertFalse(hasattr(dlg, "combo_separator"))
        self.assertEqual(save_kw["barcode_type"], "UNIQUE_CODE")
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
            dlg.chk_use_paper_code.setChecked(True)
            dlg.chk_use_bundle_no.setChecked(True)
            dlg.spin_serial_digits.setValue(3)
            dlg.spin_serial_start.setValue(1)
            self.assertEqual(dlg.combo_project.currentData(), 20)
            self.assertEqual(dlg.combo_paper_code.currentText(), "MATH202 - Calculus")
            self.assertIn("MATH20201001", dlg.lbl_preview_text.text())

            # Switching project reloads Paper Codes for the chosen project
            idx_proj10 = dlg.combo_project.findData(10)
            dlg.combo_project.setCurrentIndex(idx_proj10)
            # Item 0 is '-- Select Paper Code --', index 1 is CS101
            self.assertEqual(dlg.combo_paper_code.count(), 2)
            dlg.combo_paper_code.setCurrentIndex(1)
            self.assertEqual(dlg.combo_paper_code.currentText(), "CS101 - Computer Science")
            self.assertIn("CS10101001", dlg.lbl_preview_text.text())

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

    def test_receive_copies_merges_quantity_for_same_project_and_paper_code(self):
        from database.connection import DatabaseManager

        dm = DatabaseManager.__new__(DatabaseManager)
        fake_conn = MagicMock()
        fake_cur = MagicMock()
        fake_conn.cursor.return_value = fake_cur
        # 1st fetchone: existing copy_receipts row id=5, copies_received=100, bundles_created=2
        # 2nd fetchone: MAX(bundle_sequence) = 2
        fake_cur.fetchone.side_effect = [
            (5, 100, 2, 50, "Challan 1"),
            (2,),
        ]
        dm.get_raw_connection = MagicMock(return_value=fake_conn)

        res = dm.receive_copies_and_create_bundles(
            project_id=10,
            paper_code="CS101",
            copies_received=130,
            create_bundles=True,
            bundle_quantity=50,
            projectpaperid=101,
            paper_id=1,
            paper_name="Computer Science",
            user_id=7,
            remarks="Challan 2",
        )

        self.assertTrue(res["merged"])
        self.assertEqual(res["receipt_id"], 5)
        self.assertEqual(res["added_copies"], 130)
        self.assertEqual(res["copies_received"], 230)
        self.assertEqual(res["bundle_count"], 3)
        self.assertEqual([b["copies_count"] for b in res["bundles"]], [50, 50, 30])
        self.assertEqual([b["bundle_no"] for b in res["bundles"]], ["3", "4", "5"])
        upd_calls = [c for c in fake_cur.execute.call_args_list if "UPDATE copy_receipts" in c.args[0]]
        self.assertEqual(len(upd_calls), 1)
        self.assertEqual(upd_calls[0].args[1][0], 230)
        self.assertEqual(upd_calls[0].args[1][3], 5)
        fake_conn.commit.assert_called_once()

    def test_receive_copies_page_ui_navigation_cascade_and_save(self):
        from czur_app.ui.osm_scanner_view import OSMScannerView
        from PyQt6.QtWidgets import QMessageBox
        from PyQt6.QtTest import QTest
        from PyQt6.QtCore import Qt, QPoint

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
        fake_db.get_copy_receipts.return_value = [
            {
                "id": 99,
                "project_id": 20,
                "ProjectName": "Jan 2027 Exams",
                "paper_code": "MATH202",
                "paper_name": "Calculus",
                "copies_received": 100,
                "bundle_quantity": 50,
                "bundles_created": 2,
                "received_at": "2026-12-06 17:10:00",
                "remarks": "",
            }
        ]
        fake_db.get_copy_bundles.return_value = []
        fake_db.get_project_configuration.return_value = None
        fake_db.get_paginated_pdf_records.return_value = {"items": [], "total_count": 0}
        fake_db.receive_copies_and_create_bundles.return_value = {
            "receipt_id": 12,
            "copies_received": 230,
            "added_copies": 230,
            "merged": False,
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
            self.assertFalse(hasattr(view, "txt_rc_remarks"))
            self.assertFalse(hasattr(view, "_delete_copy_receipt"))

            view.switch_to_page(view.tab_receive_copies)
            self.assertEqual(view.stack_pages.currentWidget(), view.tab_receive_copies)
            self.assertEqual(view.table_rc_bundles.columnCount(), 5)
            self.assertFalse(hasattr(view, "_use_bundle_for_scan"))

            # Nothing is selected/filled by default; Bundle Quantity is always enabled without checkbox
            self.assertIsNone(view.combo_rc_project.currentData())
            self.assertIsNone(view.combo_rc_paper.currentData())
            self.assertEqual(view.spin_rc_copies.value(), 0)
            self.assertEqual(view.spin_rc_copies.lineEdit().text(), "")
            self.assertFalse(hasattr(view, "chk_rc_create_bundles"))
            self.assertEqual(view.spin_rc_bundle_qty.value(), 0)
            self.assertEqual(view.spin_rc_bundle_qty.lineEdit().text(), "")
            self.assertTrue(view.spin_rc_bundle_qty.isEnabled())

            # Clicking left edge of Copies Received & typing '5' then '0' writes '50' (left-to-right, not '05')
            view.spin_rc_copies.lineEdit().setCursorPosition(0)
            QTest.keyClick(view.spin_rc_copies.lineEdit(), Qt.Key.Key_5)
            QTest.keyClick(view.spin_rc_copies.lineEdit(), Qt.Key.Key_0)
            self.assertEqual(view.spin_rc_copies.value(), 50)
            self.assertEqual(view.spin_rc_copies.lineEdit().text(), "50")
            view.spin_rc_copies.setValue(0)

            # Table displays serial S.No. '1' (not raw ID 99) and has no Actions column
            self.assertEqual(view.table_rc_receipts.columnCount(), 7)
            self.assertEqual(view.table_rc_receipts.horizontalHeaderItem(0).text(), "S.No.")
            self.assertEqual(view.table_rc_receipts.horizontalHeaderItem(6).text(), "Date")
            self.assertEqual(view.table_rc_receipts.item(0, 0).text(), "1")

            # Select Project 20, explicitly select MATH202, enter 230 copies + 50 bundle qty
            view.combo_rc_project.setCurrentIndex(view.combo_rc_project.findData(20))
            self.assertIsNone(view.combo_rc_paper.currentData())
            view.combo_rc_paper.setCurrentIndex(1)
            self.assertEqual(view.combo_rc_paper.currentText(), "MATH202 - Calculus")

            # Receipts Logged KPI card is removed
            self.assertFalse(hasattr(view, "card_rc_receipts"))

            # Equal copies_received == bundle_quantity (50 == 50) is allowed (1 bundle); less than (40 < 50) is blocked
            view.spin_rc_copies.setValue(40)
            self.assertTrue(view.spin_rc_bundle_qty.isEnabled())
            view.spin_rc_bundle_qty.setValue(50)
            self.assertIn("greater than or equal to Bundle Quantity", view.lbl_rc_split_preview.text())

            with patch.object(QMessageBox, "warning") as mock_warn:
                view._save_receive_copies()
            mock_warn.assert_called_once()
            self.assertIn("greater than or equal to Bundle Quantity", mock_warn.call_args.args[2])
            fake_db.receive_copies_and_create_bundles.assert_not_called()

            view.spin_rc_copies.setValue(50)
            view.spin_rc_bundle_qty.setValue(50)
            self.assertIn("1 bundle(s) x 50 copies = 1 total bundle(s) (50 copies)", view.lbl_rc_split_preview.text())

            view.spin_rc_copies.setValue(230)
            view.spin_rc_bundle_qty.setValue(50)
            self.assertIn("4 bundle(s) x 50 copies + 1 bundle x 30 copies = 5 total bundle(s)", view.lbl_rc_split_preview.text())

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

            # DB layer allows copies == bundle_quantity and rejects copies < bundle_quantity
            from database.connection import DatabaseManager
            dm_val = DatabaseManager.__new__(DatabaseManager)
            with self.assertRaises(ValueError):
                dm_val.receive_copies_and_create_bundles(
                    project_id=20,
                    paper_code="MATH202",
                    copies_received=40,
                    create_bundles=True,
                    bundle_quantity=50,
                )

    def test_bundle_number_blocked_in_same_project_different_paper_and_allowed_same_pair(self):
        from database.connection import DatabaseManager
        from czur_app.ui.osm_scanner_view import BundleNumberPromptDialog, OSMScannerView

        dm = DatabaseManager.__new__(DatabaseManager)
        dm._resolve_project_paper_id = MagicMock(side_effect=lambda cand, project_id=None: int(cand) if cand is not None else None)
        dm._trigger_background_sync = MagicMock()

        # 1. Per-paper-code bundle numbers: Bundle '1' is allowed on different paper codes in same project
        self.assertIsNone(dm.validate_bundle_number_for_project_paper("1", 10, 42))
        self.assertIsNone(dm.validate_bundle_number_for_project_paper("1", 10, 47))
        self.assertIsNone(dm.validate_bundle_number_for_project_paper("1", 1, 1))

        # Prompt dialog blocks if validator rejects (e.g. ungenerated/completed) and succeeds when valid
        dlg = BundleNumberPromptDialog(
            initial_bundle="99",
            validator=lambda b: "Bundle '99' is not generated for this Project and Paper Code." if b == "99" else None,
        )
        with patch.object(dlg, "accept") as mock_accept:
            dlg._on_confirm()
            mock_accept.assert_not_called()
            self.assertFalse(dlg.lbl_error.isHidden())
            self.assertIn("not generated", dlg.lbl_error.text())

            dlg.txt_bundle.setText("1")
            dlg._on_confirm()
            mock_accept.assert_called_once()

        # 2. Switching Paper Code on the same project in Scanner UI clears previous Bundle No
        fake_view = MagicMock()
        fake_view.combo_project_select.currentData.return_value = 10
        fake_view.combo_paper_code.currentData.side_effect = [42, 47]
        fake_view._loading_masters = False
        fake_view._live_session_active = False
        fake_view._last_bundle_context = ("10", "42")
        fake_view._compute_default_output_folder.return_value = "S:/osm/10/47/copies"
        fake_view._get_configured_output_drive.return_value = "S:/osm"
        OSMScannerView._on_paper_code_selection_changed(fake_view, 0)
        fake_view.txt_live_bundle_no.clear.assert_not_called()
        OSMScannerView._on_paper_code_selection_changed(fake_view, 1)
        fake_view.txt_live_bundle_no.clear.assert_called_once()

    def test_insert_bundles_for_receipt_resets_per_paper_code_and_continues_within_same_paper(self):
        from database.connection import DatabaseManager

        dm = DatabaseManager.__new__(DatabaseManager)
        fake_cur = MagicMock()
        # Same project & same paper_code (CS101) continues sequentially from MAX(5) and skips '6' -> 7, 8, 9
        fake_cur.fetchone.return_value = (5,)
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
        self.assertEqual([b["bundle_no"] for b in bundles], ["7", "8", "9"])
        self.assertEqual([b["copies_count"] for b in bundles], [50, 50, 20])
        first_sql = fake_cur.execute.call_args_list[0].args[0]
        self.assertIn("projectpaperid = %s", first_sql)
        self.assertIn("paper_code", first_sql)

        # Changing paper_code on the SAME project (project_id=10, TS102) resets bundle sequence back to 1, 2
        cur_new_paper = MagicMock()
        cur_new_paper.fetchone.return_value = (0,)
        cur_new_paper.fetchall.side_effect = [[], []]
        bundles_new_paper = dm._insert_bundles_for_receipt_cursor(
            cursor=cur_new_paper,
            receipt_id=10,
            project_id=10,
            projectpaperid=99,
            paper_code="TS102",
            copies_received=40,
            bundle_quantity=20,
            user_id=7,
        )
        self.assertEqual([b["bundle_no"] for b in bundles_new_paper], ["1", "2"])
        self.assertEqual([b["copies_count"] for b in bundles_new_paper], [20, 20])

    def test_sync_project_configuration_preserves_newer_local(self):
        from database.sync_service import DatabaseSyncService

        svc = DatabaseSyncService.__new__(DatabaseSyncService)
        svc.db = MagicMock()
        svc._peer_table_exists = MagicMock(return_value=True)
        loc_cols = {
            "ProjectConfigId", "ProjectId", "TemplateId", "UniqueCodeId",
            "ProjectPaperId", "input_folder", "output_folder", "ocr_validation_mode",
            "status", "created_at", "updated_at"
        }
        peer_cols = {
            "ProjectConfigId", "ProjectId", "TemplateId", "BarcodeId",
            "ProjectPaperId", "input_folder", "output_folder", "ocr_validation_mode",
            "status", "created_at", "updated_at"
        }
        svc._get_column_names = MagicMock(side_effect=lambda cur, tbl: peer_cols if cur is peer_cur else loc_cols)

        newer_local_row = {
            "ProjectConfigId": 4,
            "ProjectId": 10,
            "TemplateId": 698,
            "UniqueCodeId": 3,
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
        # Ensure peer insert mapped UniqueCodeId=3 into peer BarcodeId column
        peer_inserts = [c.args for c in peer_cur.execute.call_args_list if "INSERT INTO project_configuration" in c.args[0]]
        self.assertEqual(len(peer_inserts), 1)
        self.assertIn("BarcodeId", peer_inserts[0][0])
        self.assertEqual(peer_inserts[0][1][3], 3)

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

    def test_pdf_generator_stamps_unique_code_only_on_first_page(self):
        from PIL import Image
        from utils.pdf_generator import PDFGenerator

        with tempfile.TemporaryDirectory() as tmpdir:
            imgs = []
            for idx in range(3):
                p = os.path.join(tmpdir, f"p{idx + 1}.jpg")
                Image.new("RGB", (600, 800), color=(255, 255, 255)).save(p)
                imgs.append(p)
            out_pdf = os.path.join(tmpdir, "out.pdf")

            with patch.object(PDFGenerator, "_draw_barcode_stamp") as mock_stamp:
                ok = PDFGenerator.assemble_pdf_from_images(
                    imgs,
                    out_pdf,
                    barcode_value="CS1020500001",
                    stamp_barcode=True,
                    barcode_config={
                        "Position": "TOP_RIGHT",
                        "CustomFormat": "{PAPER_CODE}{BUNDLE_NO}{SERIAL}",
                        "SerialDigits": 5,
                    },
                    paper_code="CS102",
                    bundle_no="05",
                    serial_no=1,
                )
            self.assertTrue(ok)
            self.assertEqual(mock_stamp.call_count, 1)
            stamped_val = mock_stamp.call_args.args[1]
            self.assertEqual(stamped_val, "CS1020500001")
            self.assertNotIn("-P", stamped_val)

    def test_create_tables_migrates_legacy_barcode_schema_to_unique_code(self):
        dm = object.__new__(DatabaseManager)
        dm.mysql_config = {"database": "osm_desktop"}
        dm._seed_default_data = MagicMock()
        fake_conn = MagicMock()
        fake_conn.database = "osm_desktop"
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        dm.get_raw_connection = MagicMock(return_value=fake_conn)

        executed_sqls = []
        state = {"mode": None, "last_sql": ""}

        def fake_execute(sql, params=None):
            executed_sqls.append(sql)
            s_low = " ".join(sql.lower().split())
            state["last_sql"] = s_low
            state["params"] = params

        def fake_fetchone():
            s = state["last_sql"]
            if "show tables like 'barcode_configurations'" in s:
                return ("barcode_configurations",)
            if "show tables like 'unique_code_configurations'" in s:
                return None
            if "show columns from pdf_records like 'pdf_id'" in s:
                return ("pdf_id",)
            if "show columns from pdf_records like 'sha256_hash'" in s:
                return ("sha256_hash",)
            if "show columns from pdf_records like 'glare_score'" in s:
                return ("glare_score",)
            if "show columns from pdf_records like 'roster_matched'" in s:
                return ("roster_matched",)
            if "show columns from pdf_records like 'generated_barcode'" in s:
                return ("generated_barcode",)
            if "show columns from pdf_records like 'inbuilt_barcode'" in s:
                return ("inbuilt_barcode",)
            if "show columns from candidate_roster like 'scanned_barcode'" in s:
                return ("scanned_barcode",)
            if "show columns from project_configuration like 'barcodeid'" in s:
                return ("BarcodeId",)
            if "show columns from unique_code_configurations like 'rule_name'" in s:
                return ("rule_name",)
            if "show columns from unique_code_configurations like 'barcode_pattern'" in s:
                return ("barcode_pattern",)
            if "show columns from unique_code_configurations like 'barcode_symbology'" in s:
                return ("barcode_symbology",)
            if "information_schema.tables" in s:
                tbl = (state.get("params") or [""])[0]
                if tbl == "barcode_configurations":
                    return (1,)
                return None
            if "count(*) from unique_code_configurations" in s:
                return (0,)
            if "select count(*) from" in s:
                return (0,)
            return None

        def fake_fetchall():
            s = state["last_sql"]
            if "show columns from unique_code_configurations" in s:
                return [("id",), ("rule_name",), ("barcode_pattern",), ("barcode_symbology",), ("serial_digit",), ("serial_start",)]
            if "show columns from pdf_records" in s:
                return [("id",), ("generated_barcode",), ("inbuilt_barcode",), ("project_id",), ("projectpaperid",)]
            if "show columns from candidate_roster" in s:
                return [("id",), ("scanned_barcode",)]
            if "show columns from project_configuration" in s:
                return [("ProjectConfigId",), ("ProjectId",), ("BarcodeId",), ("updated_at",)]
            if "show index from" in s:
                return []
            return []

        fake_cursor.execute.side_effect = fake_execute
        fake_cursor.fetchone.side_effect = fake_fetchone
        fake_cursor.fetchall.side_effect = fake_fetchall

        dm._create_tables()

        joined = "\n".join(" ".join(s.split()) for s in executed_sqls)
        self.assertIn("CREATE TABLE IF NOT EXISTS database_configurations", joined)
        self.assertIn("CREATE TABLE IF NOT EXISTS unique_code_configurations", joined)
        self.assertIn("FROM barcode_configurations ORDER BY id ASC", joined)
        self.assertIn("DROP TABLE IF EXISTS barcode_configurations", joined)
        self.assertIn("CHANGE COLUMN generated_barcode generated_unique_code", joined)
        self.assertIn("CHANGE COLUMN inbuilt_barcode inbuilt_unique_code", joined)
        self.assertIn("CHANGE COLUMN scanned_barcode scanned_unique_code", joined)
        self.assertIn("CHANGE COLUMN BarcodeId UniqueCodeId", joined)
        for col in ("pdf_id", "sha256_hash", "glare_score", "roster_matched"):
            self.assertIn(f"ALTER TABLE pdf_records DROP COLUMN {col}", joined)
            self.assertNotIn(f"ADD COLUMN {col}", joined)

        modules = dm.get_modules_and_permissions()
        project_paper_codes = [code for code, _desc in modules.get("Project & Paper Masters", [])]
        for removed_code in ("READ_PROJECT", "CREATE_PROJECT", "CREATE_PAPER", "CREATE_SUBJECT"):
            self.assertNotIn(removed_code, project_paper_codes)
        self.assertEqual(project_paper_codes, ["UPDATE_PROJECT", "READ_PAPER"])

    def test_compile_live_booklet_popup_keeps_only_six_summary_fields(self):
        from types import SimpleNamespace
        from PIL import Image
        from czur_app.ui.osm_scanner_view import OSMScannerView

        with tempfile.TemporaryDirectory() as tmpdir:
            img_p = os.path.join(tmpdir, "p1.jpg")
            Image.new("RGB", (400, 600), color=(255, 255, 255)).save(img_p)

            view = SimpleNamespace()
            view._suppress_dialogs = False
            view._live_session_active = True
            view._live_session_pdf_path = None
            view.live_booklet_images = [img_p]
            view.live_candidate_barcode = ""
            view._collect_duplicate_images_for_live_scan = MagicMock(return_value=[])
            view._get_ocr_validation_mode = MagicMock(return_value="off")
            view._effective_output_base = MagicMock(return_value=tmpdir)
            view._resolve_pdf_output_dir = MagicMock(return_value=tmpdir)
            view.combo_project_select = MagicMock()
            view.combo_project_select.currentData.return_value = 10
            view.combo_paper_code = MagicMock()
            view.combo_paper_code.currentData.return_value = 44
            view._get_active_barcode_config = MagicMock(return_value={"SerialStart": 1})
            view._get_active_template_config = MagicMock(return_value={"total_pages": 1})
            view._get_active_paper_code = MagicMock(return_value="CS102")
            view._get_active_bundle_no = MagicMock(return_value="2")
            view._validate_bundle_number = MagicMock(return_value="")
            view._get_active_user_id = MagicMock(return_value=1)
            view._refresh_records = MagicMock()
            view._reset_live_booklet = MagicMock()
            view.lbl_live_pdf_status = MagicMock()
            view.live_pdf_status_bar = MagicMock()
            view.live_session_finalized = MagicMock()
            view.window = MagicMock(return_value=None)
            view.db = MagicMock()
            view.db._resolve_project_paper_id.return_value = 44
            view.db.generate_unique_composite_barcode.return_value = ("CS1022100001", 100001)
            view.db.lookup_candidate_by_barcode.return_value = None
            view.db.insert_pdf_record.return_value = 123

            with patch("utils.pdf_generator.PDFGenerator.validate_template_configuration", return_value=(True, "")), \
                 patch("utils.pdf_generator.PDFGenerator.assemble_pdf_from_images", return_value=True), \
                 patch("czur_app.ui.osm_scanner_view.StyledInfoDialog") as mock_dlg:
                OSMScannerView._compile_live_booklet(view, auto_finalize=True, show_dialog=True)

            mock_dlg.assert_called_once()
            details = mock_dlg.call_args.kwargs["details_html"]
            for expected in ("File:", "Pages:", "Unique Code:", "Paper Code:", "Bundle No:"):
                self.assertIn(expected, details)
            for removed in ("Serial No:", "Scanned By", "SHA-256 Binding", "Roster Reconciliation", "Sequence Status", "Triangulation Ledger"):
                self.assertNotIn(removed, details)

    def test_get_next_barcode_serial_strips_numeric_paper_code_and_bundle_prefix(self):
        dm = object.__new__(DatabaseManager)
        dm.is_generated_barcode_unique = MagicMock(return_value=True)

        # Case 1: CS10200001 (no separator, PaperCode ends with 102) -> next must be CS10200002 (serial=2)
        dm._fetch_all = MagicMock(return_value=[{"generated_unique_code": "CS10200001"}])
        cfg_no_bnd = {"IncludePaperCode": 1, "IncludeBundleNo": 0, "SerialDigits": 5, "SerialStart": 1}
        code2, ser2 = dm.generate_unique_composite_barcode(
            paper_code="CS102",
            bundle_no="2",
            barcode_config=cfg_no_bnd,
        )
        self.assertEqual((code2, ser2), ("CS10200002", 2))

        # Case 2: Recover cleanly even if historical corrupted codes exist in pdf_records
        dm._fetch_all = MagicMock(return_value=[
            {"generated_unique_code": "CS10200001"},
            {"generated_unique_code": "CS10210200002"},
        ])
        code3, ser3 = dm.generate_unique_composite_barcode(
            paper_code="CS102",
            bundle_no="2",
            barcode_config=cfg_no_bnd,
        )
        self.assertEqual((code3, ser3), ("CS10200003", 3))

        # Case 3: With bundle number included (CS102 + 2 + 00001) and prior repeated prefix
        dm._fetch_all = MagicMock(return_value=[
            {"generated_unique_code": "CS102210221022102200006"},
        ])
        cfg_with_bnd = {"IncludePaperCode": 1, "IncludeBundleNo": 1, "SerialDigits": 5, "SerialStart": 1}
        code7, ser7 = dm.generate_unique_composite_barcode(
            paper_code="CS102",
            bundle_no="2",
            barcode_config=cfg_with_bnd,
        )
        self.assertEqual((code7, ser7), ("CS102200007", 7))

    def test_barcode_config_duplicate_name_blocked_and_edit_preselects_project_paper(self):
        from PyQt6.QtWidgets import QMessageBox
        from czur_app.ui.barcode_config_dialog import BarcodeConfigDialog

        fake_db = MagicMock()
        fake_db.get_projects.return_value = [
            {"ProjectId": 20, "ProjectName": "December 2026"},
            {"ProjectId": 21, "ProjectName": "January 2027"},
        ]
        fake_db.get_project_papers.side_effect = lambda pid: (
            [{"ProjectPaperId": 44, "PaperId": 5, "PaperCode": "CS102", "PaperName": "OS"}]
            if pid == 20
            else [{"ProjectPaperId": 45, "PaperId": 6, "PaperCode": "CS103", "PaperName": "DBMS"}]
        )
        fake_db.get_barcodes.return_value = [
            {"BarcodeId": 1, "UniqueCodeId": 1, "BarcodeText": "Dec", "ProjectId": 20, "ProjectPaperId": 44},
            {"BarcodeId": 2, "UniqueCodeId": 2, "BarcodeText": "Jan", "ProjectId": 21, "ProjectPaperId": 45},
        ]
        fake_db.save_barcode.return_value = 1

        with patch("czur_app.ui.barcode_config_dialog.get_db_connection", return_value=fake_db), \
             patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok) as mock_warn, \
             patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok):
            # 1. Duplicate name on new creation (case-insensitive + trimmed) is blocked
            new_dlg = BarcodeConfigDialog()
            new_dlg.txt_identifier.setText("  dec ")
            new_dlg.spin_serial_digits.setValue(3)
            new_dlg.spin_serial_start.setValue(1)
            idx_pos = new_dlg.combo_position.findData("TOP_RIGHT")
            new_dlg.combo_position.setCurrentIndex(idx_pos)
            new_dlg._save()
            self.assertEqual(mock_warn.call_count, 1)
            self.assertIn("already exists", mock_warn.call_args.args[2])
            fake_db.save_barcode.assert_not_called()

            # 2. Renaming an existing rule (id=2) to another rule's name ('Dec') is blocked
            rename_dlg = BarcodeConfigDialog(barcode_data={
                "BarcodeId": 2,
                "BarcodeText": "Jan",
                "Position": "TOP_LEFT",
                "IncludePaperCode": 1,
                "IncludeBundleNo": 1,
                "SerialStart": 1,
                "SerialDigits": 3,
                "ProjectId": 21,
                "ProjectPaperId": 45,
            })
            self.assertEqual(rename_dlg.combo_project.currentData(), 21)
            self.assertEqual(rename_dlg.combo_paper_code.currentData()["project_paper_id"], 45)
            rename_dlg.txt_identifier.setText("Dec")
            rename_dlg._save()
            self.assertEqual(mock_warn.call_count, 2)
            fake_db.save_barcode.assert_not_called()

            # 3. Editing id=1 preselects saved Project & Paper Code and saves cleanly with same name
            edit_dlg = BarcodeConfigDialog(barcode_data={
                "BarcodeId": 1,
                "BarcodeText": "Dec",
                "Position": "TOP_RIGHT",
                "IncludePaperCode": 1,
                "IncludeBundleNo": 1,
                "SerialStart": 1,
                "SerialDigits": 5,
                "CustomFormat": "{PAPER_CODE}{BUNDLE_NO}{SERIAL}",
                "ProjectId": 20,
                "ProjectPaperId": 44,
            })
            self.assertEqual(edit_dlg.combo_project.currentData(), 20)
            self.assertIsNotNone(edit_dlg.combo_paper_code.currentData())
            self.assertEqual(edit_dlg.combo_paper_code.currentData()["project_paper_id"], 44)
            edit_dlg._save()
            self.assertEqual(mock_warn.call_count, 2)
            fake_db.save_barcode.assert_called_once()
            save_kw = fake_db.save_barcode.call_args.kwargs
            self.assertEqual(save_kw["project_id"], 20)
            self.assertEqual(save_kw["project_paper_id"], 44)

        # 4. DB-level duplicate protection raises ValueError directly
        dm = object.__new__(DatabaseManager)
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = (1,)
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        dm.get_raw_connection = MagicMock(return_value=mock_conn)
        with self.assertRaises(ValueError):
            dm.save_barcode(barcode_text="DEC")
        mock_conn.commit.assert_not_called()

    def test_login_dialog_db_settings_button_and_disconnected_sync_service(self):
        from czur_app.ui.login_dialog import LoginDialog
        from database.sync_service import DatabaseSyncService
        from services.auth_manager import auth_manager

        with patch("czur_app.ui.login_dialog.get_db_connection", side_effect=RuntimeError("No DB configured")), \
             patch("czur_app.ui.login_dialog.is_db_configured", return_value=False):
            dlg = LoginDialog()
            self.assertTrue(hasattr(dlg, "btn_db_settings"))
            self.assertFalse(dlg._db_ready)
            self.assertFalse(dlg.lbl_error.isHidden())
            self.assertIn("Database Settings", dlg.lbl_error.text())

        with patch("services.auth_manager.get_db_connection", side_effect=RuntimeError("No DB")), \
             patch("database.db_config.is_db_configured", return_value=False):
            ok, msg, user = auth_manager.login("admin@osm.com", "secret123")
            self.assertFalse(ok)
            self.assertIsNone(user)
            self.assertIn("Database Settings", msg)

        with patch("database.sync_service.get_db_connection", side_effect=RuntimeError("Offline")):
            svc = DatabaseSyncService()
            self.assertIsNone(svc.db)
            status = svc.get_sync_status()
            self.assertFalse(status["mysql_online"])

    def test_bundle_scan_requires_generated_bundle_and_enforces_quantity_limit(self):
        from database.connection import DatabaseManager
        from czur_app.ui.osm_scanner_view import OSMScannerView, BundleNumberPromptDialog
        from PyQt6.QtWidgets import QComboBox, QWidget

        dm = DatabaseManager.__new__(DatabaseManager)
        dm._resolve_project_paper_id = MagicMock(return_value=1)
        dm.get_paper_code_for_project_paper = MagicMock(return_value="CS101")
        dm.validate_bundle_number_for_project_paper = MagicMock(return_value=None)
        dm._trigger_background_sync = MagicMock()

        # 1. Not generated in copy_bundles -> blocked
        cur1 = MagicMock()
        cur1.fetchall.return_value = []
        conn1 = MagicMock()
        conn1.cursor.return_value = cur1
        dm.get_raw_connection = MagicMock(return_value=conn1)

        err1, info1 = dm.validate_bundle_for_scanning("999", 1, 1, paper_code="CS101")
        self.assertIsNotNone(err1)
        self.assertIn("not generated", err1)
        self.assertIsNone(info1)

        # 2. Generated under same project, different paper -> blocked
        cur2 = MagicMock()
        cur2.fetchall.return_value = [(10, 44, "CS102", 50, "PENDING")]
        conn2 = MagicMock()
        conn2.cursor.return_value = cur2
        dm.get_raw_connection = MagicMock(return_value=conn2)

        err2, _ = dm.validate_bundle_for_scanning("2", 1, 1, paper_code="CS101")
        self.assertIsNotNone(err2)
        self.assertIn("CS102", err2)

        # 3. Generated for (project=1, pp=1, copies=50), already 50 scanned -> blocked + marked COMPLETED
        cur3 = MagicMock()
        cur3.fetchall.return_value = [(7, 1, "CS101", 50, "PENDING")]
        cur3.fetchone.return_value = (50,)
        conn3 = MagicMock()
        conn3.cursor.return_value = cur3
        dm.get_raw_connection = MagicMock(return_value=conn3)

        err3, info3 = dm.validate_bundle_for_scanning("1", 1, 1, paper_code="CS101")
        self.assertIsNotNone(err3)
        self.assertIn("already completed", err3)
        self.assertIn("50/50", err3)
        self.assertEqual(info3["status"], "COMPLETED")
        self.assertTrue(any("UPDATE copy_bundles SET status = 'COMPLETED'" in c.args[0] for c in cur3.execute.call_args_list))

        # 4. Remaining capacity (49/50) -> allowed
        cur4 = MagicMock()
        cur4.fetchall.return_value = [(7, 1, "CS101", 50, "PENDING")]
        cur4.fetchone.return_value = (49,)
        conn4 = MagicMock()
        conn4.cursor.return_value = cur4
        dm.get_raw_connection = MagicMock(return_value=conn4)

        err4, info4 = dm.validate_bundle_for_scanning("1", 1, 1, paper_code="CS101")
        self.assertIsNone(err4)
        self.assertEqual(info4["remaining"], 1)

        # 5. insert_pdf_record blocks saving copy #51 and marks COMPLETED on copy #50
        cur_full = MagicMock()
        cur_full.fetchone.side_effect = [(7, 50, "PENDING"), (50,)]
        conn_full = MagicMock()
        conn_full.cursor.return_value = cur_full
        dm.get_raw_connection = MagicMock(return_value=conn_full)
        with self.assertRaises(ValueError):
            dm.insert_pdf_record(
                pdf_name="extra.pdf",
                pdf_location="OSM/1/1/copies/extra.pdf",
                generated_barcode="CS101100051",
                project_id=1,
                projectpaperid=1,
                bundle_no="1",
            )

        cur_last = MagicMock()
        cur_last.fetchone.side_effect = [(7, 50, "PENDING"), (49,)]
        cur_last.lastrowid = 800
        conn_last = MagicMock()
        conn_last.cursor.return_value = cur_last
        dm.get_raw_connection = MagicMock(return_value=conn_last)
        rec_id = dm.insert_pdf_record(
            pdf_name="last.pdf",
            pdf_location="OSM/1/1/copies/last.pdf",
            generated_barcode="CS101100050",
            project_id=1,
            projectpaperid=1,
            bundle_no="1",
        )
        self.assertEqual(rec_id, 800)
        self.assertTrue(any("UPDATE copy_bundles SET status = 'COMPLETED'" in c.args[0] for c in cur_last.execute.call_args_list))

        # 6. OSMScannerView._validate_bundle_number delegates to validate_bundle_for_scanning and blocks prompt
        view = OSMScannerView.__new__(OSMScannerView)
        QWidget.__init__(view)
        view.db = dm
        view.combo_project_select = QComboBox()
        view.combo_project_select.addItem("Mid Exam", 1)
        view.combo_paper_code = QComboBox()
        view.combo_paper_code.addItem("CS101", 1)
        view._get_active_paper_code = MagicMock(return_value="CS101")
        dm.get_raw_connection = MagicMock(return_value=conn1)

        dlg = BundleNumberPromptDialog(initial_bundle="999", validator=view._validate_bundle_number)
        with patch.object(dlg, "accept") as mock_accept:
            dlg._on_confirm()
            mock_accept.assert_not_called()
            self.assertIn("not generated", dlg.lbl_error.text())

    def test_receive_copies_export_selected_project_bundle_list_pdf_and_excel(self):
        from czur_app.ui.osm_scanner_view import OSMScannerView
        from PyQt6.QtWidgets import QFileDialog, QMessageBox
        from openpyxl import load_workbook

        fake_db = MagicMock()
        fake_db.get_projects.return_value = [
            {"ProjectId": 1, "ProjectName": "Mid Exam"},
            {"ProjectId": 10, "ProjectName": "December 2026"},
        ]
        fake_db.get_project_papers.return_value = []
        fake_db.get_subjects.return_value = []
        fake_db.get_templates.return_value = []
        fake_db.get_barcodes.return_value = []
        fake_db.get_copy_receipts.return_value = []

        mid_bundles = [
            {"id": 1, "project_id": 1, "ProjectName": "Mid Exam", "paper_code": "CS101", "bundle_no": "1", "copies_count": 50, "status": "PENDING", "created_at": "2026-12-07 14:25:00"},
            {"id": 2, "project_id": 1, "ProjectName": "Mid Exam", "paper_code": "CS101", "bundle_no": "3", "copies_count": 30, "status": "COMPLETED", "created_at": "2026-12-07 14:26:00"},
        ]
        all_bundles = mid_bundles + [
            {"id": 3, "project_id": 10, "ProjectName": "December 2026", "paper_code": "CS104", "bundle_no": "2", "copies_count": 40, "status": "PENDING", "created_at": "2026-12-07 14:30:00"},
        ]
        fake_db.get_copy_bundles.side_effect = (
            lambda receipt_id=None, project_id=None, paper_code="": (
                mid_bundles if project_id == 1 else all_bundles
            )
        )
        fake_db.get_project_configuration.return_value = None
        fake_db.get_paginated_pdf_records.return_value = {"items": [], "total_count": 0}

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
            view.switch_to_page(view.tab_receive_copies)

            self.assertTrue(hasattr(view, "btn_rc_export_pdf"))
            self.assertTrue(hasattr(view, "btn_rc_export_excel"))

            # Select Project filter 'Mid Exam' (ProjectId=1)
            idx_mid = view.combo_rc_filter_project.findData(1)
            view.combo_rc_filter_project.setCurrentIndex(idx_mid)
            self.assertEqual(view.table_rc_bundles.rowCount(), 2)
            self.assertIn("Mid Exam", view.lbl_rc_bundles_title.text())

            bundles, scope, slug = view._get_exportable_bundle_list()
            self.assertEqual(len(bundles), 2)
            self.assertEqual(scope, "Project: Mid Exam")
            self.assertEqual(slug, "Mid_Exam")

            with tempfile.TemporaryDirectory() as tmpdir:
                xlsx_path = os.path.join(tmpdir, "mid_exam_bundles.xlsx")
                pdf_path = os.path.join(tmpdir, "mid_exam_bundles.pdf")

                with patch.object(QFileDialog, "getSaveFileName", return_value=(xlsx_path, "")), \
                     patch.object(QMessageBox, "information") as mock_info_xl:
                    view._export_bundles_to_excel()
                mock_info_xl.assert_called_once()
                self.assertTrue(os.path.exists(xlsx_path))
                wb = load_workbook(xlsx_path)
                ws = wb.active
                self.assertEqual(ws.cell(row=5, column=2).value, "1")
                self.assertEqual(ws.cell(row=6, column=2).value, "3")
                self.assertEqual(ws.cell(row=7, column=5).value, 80)

                with patch.object(QFileDialog, "getSaveFileName", return_value=(pdf_path, "")), \
                     patch.object(QMessageBox, "information") as mock_info_pdf:
                    view._export_bundles_to_pdf()
                mock_info_pdf.assert_called_once()
                self.assertTrue(os.path.exists(pdf_path))
                with open(pdf_path, "rb") as pf:
                    self.assertTrue(pf.read(5).startswith(b"%PDF-"))

    def test_project_config_clean_ui_and_block_edit_after_work_started(self):
        from czur_app.ui.osm_scanner_view import OSMScannerView, ProjectDialog
        from database.connection import DatabaseManager
        from PyQt6.QtWidgets import QLabel, QMessageBox

        fake_db = MagicMock()
        fake_db.get_projects.return_value = [{"ProjectId": 10, "ProjectName": "December 2026"}]
        fake_db.get_all_projects_with_details.return_value = [{"ProjectId": 10, "ProjectName": "December 2026", "Status": 1}]
        fake_db.get_project_papers.return_value = []
        fake_db.get_subjects.return_value = []
        fake_db.get_templates.return_value = []
        fake_db.get_barcodes.return_value = []
        fake_db.get_copy_receipts.return_value = []
        fake_db.get_copy_bundles.return_value = []
        fake_db.get_project_configuration.return_value = None
        fake_db.get_paginated_pdf_records.return_value = {"items": [], "total_count": 0}
        fake_db.has_project_work_started.return_value = (True, "Work has already started on this project (created bundles exist).")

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

            # 1. '* Required fields', 'Start Scanning (PDF On-The-Go)', and 'Create PDF & Save' removed from config UI
            self.assertFalse(hasattr(view, "btn_start_project_scan"))
            self.assertTrue(view.btn_gen_pdf_direct.isHidden())
            req_labels = [lbl for lbl in view.tab_config.findChildren(QLabel) if "Required fields" in lbl.text()]
            self.assertEqual(req_labels, [])

            # Project Dashboard table has only the Configure Project icon (no Edit Project icon)
            from PyQt6.QtWidgets import QPushButton
            if view.table_projects.rowCount() > 0:
                act_w = view.table_projects.cellWidget(0, 6)
                btns = act_w.findChildren(QPushButton) if act_w else []
                self.assertEqual([b.toolTip() for b in btns], ["Configure Project"])

            # PDF Audit Records: no User ID column and no Preview PDF button
            headers_rec = [
                view.table_records.horizontalHeaderItem(i).text().replace(" ⇅", "")
                for i in range(view.table_records.columnCount())
            ]
            self.assertNotIn("User ID", headers_rec)
            self.assertEqual(headers_rec, ["S.No.", "PDF Name", "Unique Code", "Inbuilt Barcode", "Bundle No", "Pages", "Server Sync"])
            self.assertFalse(hasattr(view, "btn_preview_pdf"))

            # 2. Opening Edit Project dialog & saving Project Configuration are blocked once work starts
            with patch.object(ProjectDialog, "exec") as mock_pdlg, \
                 patch.object(QMessageBox, "warning") as mock_warn:
                view._open_edit_project_dialog({"ProjectId": 10, "ProjectName": "December 2026"})
            mock_pdlg.assert_not_called()
            self.assertIn("Project editing is not allowed", mock_warn.call_args.args[2])

            view.combo_project_select.setCurrentIndex(view.combo_project_select.findData(10))
            with patch.object(QMessageBox, "warning") as mock_warn_cfg:
                view._save_project_configuration()
            mock_warn_cfg.assert_called_once()
            fake_db.save_project_configuration.assert_not_called()

        # 3. DatabaseManager.has_project_work_started and update_project guard
        dm_db = DatabaseManager.__new__(DatabaseManager)
        cur_busy = MagicMock()
        cur_busy.fetchone.side_effect = [(0,), (1,), (0,), (0,)]
        conn_busy = MagicMock()
        conn_busy.cursor.return_value = cur_busy
        dm_db.get_raw_connection = MagicMock(return_value=conn_busy)
        started, reason = dm_db.has_project_work_started(10)
        self.assertTrue(started)
        self.assertIn("received copy logs", reason)

        cur_busy.fetchone.side_effect = [(0,), (1,), (0,), (0,)]
        with self.assertRaises(ValueError):
            dm_db.update_project(10, "Renamed Exam")

        cur_idle = MagicMock()
        cur_idle.fetchone.side_effect = [(0,), (0,), (0,), (0,)]
        conn_idle = MagicMock()
        conn_idle.cursor.return_value = cur_idle
        dm_db.get_raw_connection = MagicMock(return_value=conn_idle)
        self.assertTrue(dm_db.update_project(10, "Renamed Exam"))

    def _make_fake_db(self):
        fake_db = MagicMock()
        fake_db.get_projects.return_value = [{"ProjectId": 10, "ProjectName": "December 2026"}]
        fake_db.get_all_projects_with_details.return_value = [{"ProjectId": 10, "ProjectName": "December 2026", "Status": 1}]
        fake_db.get_project_papers.return_value = []
        fake_db.get_subjects.return_value = []
        fake_db.get_templates.return_value = []
        fake_db.get_barcodes.return_value = []
        fake_db.get_copy_receipts.return_value = []
        fake_db.get_copy_bundles.return_value = []
        fake_db.get_project_configuration.return_value = None
        fake_db.get_paginated_pdf_records.return_value = {"items": [], "total_count": 0}
        fake_db.get_roles.return_value = []
        fake_db.get_all_permissions.return_value = []
        fake_db.get_users.return_value = []
        return fake_db

    def test_sidebar_clear_all_button_clears_pages_and_session(self):
        import tempfile
        import numpy as np
        from czur_app.document_manager import DocumentManager
        from czur_app.ui.main_window import MainWindow

        fake_db = self._make_fake_db()
        with patch("database.connection.DatabaseManager.get_instance", return_value=fake_db), \
             patch("czur_app.ui.osm_scanner_view.get_db_connection", return_value=fake_db):
            win = MainWindow()
        try:
            with tempfile.TemporaryDirectory() as td:
                win.doc_manager = DocumentManager(workspace_dir=td)
                win.osm_view.doc_manager = win.doc_manager
                win.gallery_view.doc_manager = win.doc_manager

                self.assertTrue(hasattr(win, "btn_clear_all_pages"))
                self.assertEqual(win.btn_clear_all_pages.text(), "Discard All")
                self.assertFalse(win.btn_clear_all_pages.isEnabled())

                img = np.full((300, 220, 3), 240, dtype=np.uint8)
                pages = win.doc_manager.add_scanned_image(img.copy(), auto_deskew=False, auto_crop=False)
                pages += win.doc_manager.add_scanned_image(img.copy(), auto_deskew=False, auto_crop=False)
                saved_paths = []
                for p in pages:
                    win.osm_view.live_booklet_images.append(p.processed_path or p.raw_path)
                    for attr in ("raw_path", "processed_path", "thumbnail_path"):
                        val = getattr(p, attr, None)
                        if val:
                            saved_paths.append(val)
                            self.assertTrue(os.path.exists(val))
                win.refresh_sidebar_pages()

                self.assertEqual(win.lbl_sidebar_pages_title.text(), "Pages (2)")
                self.assertTrue(win.btn_clear_all_pages.isEnabled())
                self.assertTrue(win.btn_banner_finalize.isEnabled())

                win._on_clear_all_pages_clicked(skip_confirm=True)

                self.assertEqual(len(win.doc_manager.pages), 0)
                self.assertEqual(len(win.osm_view.live_booklet_images), 0)
                self.assertEqual(win.sidebar_page_list.count(), 0)
                self.assertEqual(win.lbl_sidebar_pages_title.text(), "Pages (0)")
                self.assertFalse(win.btn_clear_all_pages.isEnabled())
                self.assertFalse(win.btn_banner_finalize.isEnabled())
                for val in saved_paths:
                    self.assertFalse(os.path.exists(val), f"Expected deleted gallery file: {val}")
        finally:
            win.close()

    def test_pdf_creation_blocked_when_any_error_remains(self):
        import numpy as np
        import cv2
        import tempfile
        from PyQt6.QtWidgets import QMessageBox
        from czur_app.ui.main_window import MainWindow
        from czur_app.ui.booklet_completion_dialog import (
            BookletCompletionDialog,
            PostScanningCorrectionDialog,
        )

        fake_db = self._make_fake_db()
        with patch("database.connection.DatabaseManager.get_instance", return_value=fake_db), \
             patch("czur_app.ui.osm_scanner_view.get_db_connection", return_value=fake_db):
            win = MainWindow()
        try:
            with tempfile.TemporaryDirectory() as td:
                p1 = os.path.join(td, "p1.jpg")
                p2 = os.path.join(td, "p2.jpg")
                cv2.imwrite(p1, np.full((300, 220, 3), 240, dtype=np.uint8))
                cv2.imwrite(p2, np.full((300, 220, 3), 220, dtype=np.uint8))

                win.osm_view.live_booklet_images = [p1, p2]
                win.osm_view.live_detected_pages = [1, 5]
                win.osm_view.live_sequence_errors = [
                    {
                        "scan_idx": 2,
                        "exp_page": 2,
                        "det_page": 5,
                        "seq_error_type": "JUMP",
                        "is_seq_valid": False,
                        "status": "Mismatch: Expected 2, Detected 5",
                    }
                ]
                win.osm_view._sync_compile_button_state()
                self.assertFalse(win.osm_view.btn_compile_live.isEnabled())
                self.assertFalse(win.btn_banner_finalize.isEnabled())

                with patch("utils.pdf_generator.PDFGenerator.assemble_pdf_from_images") as mock_asm, \
                     patch.object(QMessageBox, "warning") as mock_warn:
                    win.osm_view._suppress_dialogs = False
                    res = win.osm_view._compile_live_booklet(auto_finalize=True, show_dialog=True)
                self.assertFalse(res)
                mock_asm.assert_not_called()
                mock_warn.assert_called_once()
                self.assertIn("Unresolved Errors", mock_warn.call_args.args[1])

                comp_err = BookletCompletionDialog(
                    booklet_id="B001",
                    total_pages=2,
                    scanned_pages=2,
                    sequence_errors=list(win.osm_view.live_sequence_errors),
                    parent=win,
                )
                self.assertFalse(comp_err.btn_confirm_continue.isEnabled())
                comp_err.close()

                comp_ok = BookletCompletionDialog(
                    booklet_id="B001",
                    total_pages=2,
                    scanned_pages=2,
                    sequence_errors=[],
                    parent=win,
                )
                self.assertTrue(comp_ok.btn_confirm_continue.isEnabled())
                comp_ok.close()

                post_dlg = PostScanningCorrectionDialog(
                    live_booklet_images=[p1, p2],
                    live_detected_pages=[1, 5],
                    live_sequence_errors=list(win.osm_view.live_sequence_errors),
                    template_config={"total_pages": 2, "skip_pages": 0, "has_page_number": True},
                    barcode_config={},
                    candidate_barcode="B001",
                    main_window=win,
                    parent=win,
                )
                self.assertFalse(hasattr(post_dlg, "btn_back_to_correction"))
                self.assertFalse(post_dlg.btn_confirm_generate.isEnabled())
                with patch.object(QMessageBox, "warning") as mock_post_warn:
                    post_dlg._on_confirm_generate_clicked()
                mock_post_warn.assert_called_once()
                self.assertNotEqual(post_dlg.chosen_action, "CONFIRM")
                post_dlg.close()

                # Booklet Completed popup must NOT appear while errors remain, only once PDF is clean & complete
                with patch.object(win.osm_view, "_show_booklet_ocr_completion_dialog") as mock_comp_popup:
                    win.osm_view._suppress_dialogs = False
                    win.osm_view._live_session_active = True
                    win.osm_view._get_active_template_config = lambda: {"total_pages": 2, "skip_pages": 0}
                    win.osm_view._maybe_prompt_booklet_completion_when_clean()
                    mock_comp_popup.assert_not_called()

                    win.osm_view.live_sequence_errors.clear()
                    win.osm_view.table_live_pages.setRowCount(2)
                    from PyQt6.QtWidgets import QTableWidgetItem
                    win.osm_view.table_live_pages.setItem(0, 4, QTableWidgetItem("[OK] Verified: Page 1"))
                    win.osm_view.table_live_pages.setItem(0, 5, QTableWidgetItem("Write failed"))
                    win.osm_view.table_live_pages.setItem(1, 4, QTableWidgetItem("[OK] Verified: Page 2"))
                    win.osm_view._sync_compile_button_state()
                    self.assertTrue(win.osm_view.btn_compile_live.isEnabled())
                    self.assertTrue(win.btn_banner_finalize.isEnabled())

                    win.osm_view._maybe_prompt_booklet_completion_when_clean()
                    mock_comp_popup.assert_called_once()
        finally:
            win.close()

    def test_unique_code_blocked_for_same_project_different_paper_and_forced_change(self):
        from PyQt6.QtWidgets import QMessageBox
        from database.connection import DatabaseManager
        from czur_app.ui.osm_scanner_view import OSMScannerView

        # 1. DatabaseManager blocks reusing same UniqueCodeId on same Project with different Paper Code
        dm = DatabaseManager.__new__(DatabaseManager)
        dm._trigger_background_sync = MagicMock()
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        # 1) SELECT ProjectConfigId -> (99,), 2) validate_unique_code_for_project_paper -> (1, "RULE_CS101", 20, 44)
        mock_cur.fetchone.side_effect = [
            (99,),
            (1, "RULE_CS101", 20, 44),
        ]
        mock_conn.cursor.return_value = mock_cur
        dm.get_raw_connection = MagicMock(return_value=mock_conn)

        with self.assertRaises(ValueError):
            dm.save_project_configuration({
                "project_id": 20,
                "template_id": 1,
                "barcode_id": 1,
                "project_paper_id": 45,
                "input_folder": "C:/in",
                "output_folder": "C:/out/20/45/copies",
            })
        mock_conn.commit.assert_not_called()

        # Allowed when saving with its matching paper_id=44
        mock_cur2 = MagicMock()
        mock_cur2.fetchone.side_effect = [
            (99,),
            (1, "RULE_CS101", 20, 44),
            None,
        ]
        mock_conn2 = MagicMock()
        mock_conn2.cursor.return_value = mock_cur2
        dm.get_raw_connection = MagicMock(return_value=mock_conn2)
        saved_cfg_id = dm.save_project_configuration({
            "project_id": 20,
            "template_id": 1,
            "barcode_id": 1,
            "project_paper_id": 44,
            "input_folder": "C:/in",
            "output_folder": "C:/out/20/44/copies",
        })
        self.assertEqual(saved_cfg_id, 99)
        mock_conn2.commit.assert_called_once()

        # 2. UI enforces changing Unique Code when switching Paper Code on the same Project
        fake_db = MagicMock()
        fake_db.get_projects.return_value = [{"ProjectId": 20, "ProjectName": "December 2026"}]
        fake_db.get_project_papers.return_value = [
            {"ProjectPaperId": 44, "PaperId": 5, "PaperCode": "CS101", "PaperName": "OS"},
            {"ProjectPaperId": 45, "PaperId": 6, "PaperCode": "CS102", "PaperName": "DBMS"},
            {"ProjectPaperId": 46, "PaperId": 7, "PaperCode": "CS103", "PaperName": "Networks"},
        ]
        fake_db.get_templates.return_value = [{
            "template_id": 7, "template_name": "Tpl", "total_pages": 4,
            "page_range": "1-4", "page_dimension": "A4",
            "page_no_position": "100,100,200,100", "barcode_dimensions": "100,100,200,100",
        }]
        fake_db.get_barcodes.return_value = [
            {"BarcodeId": 1, "UniqueCodeId": 1, "BarcodeText": "RULE_CS101", "Position": "TOP_RIGHT", "ProjectId": 20, "ProjectPaperId": 44},
            {"BarcodeId": 2, "UniqueCodeId": 2, "BarcodeText": "RULE_CS103", "Position": "TOP_RIGHT", "ProjectId": 20, "ProjectPaperId": 46},
            {"BarcodeId": 3, "UniqueCodeId": 3, "BarcodeText": "RULE_GENERAL", "Position": "TOP_LEFT", "ProjectId": None, "ProjectPaperId": None},
        ]
        fake_db.get_paper_codes.return_value = []
        fake_db.get_copy_receipts.return_value = []
        fake_db.get_copy_bundles.return_value = []
        fake_db.get_paginated_pdf_records.return_value = {"items": [], "total_count": 0}
        fake_db.has_project_work_started.return_value = (False, "")
        fake_db.validate_unique_code_for_project_paper.side_effect = lambda uc, pid, ppid: (
            "Unique Code 'RULE_CS101' is already assigned to another Paper Code in this Project."
            if (int(uc) == 1 and int(pid) == 20 and int(ppid) != 44)
            else None
        )
        fake_db.get_project_configuration.return_value = {
            "ProjectConfigId": 11,
            "ProjectId": 20,
            "ProjectName": "December 2026",
            "TemplateId": 7,
            "BarcodeId": 1,
            "UniqueCodeId": 1,
            "ProjectPaperId": 44,
            "input_folder": "C:/in",
            "output_folder": "C:/out/20/44/copies",
        }

        with patch("czur_app.ui.osm_scanner_view.get_db_connection", return_value=fake_db), \
             patch("czur_app.ui.osm_scanner_view.PDFGenerator.validate_template_configuration", return_value=(True, "")), \
             patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok) as mock_warn, \
             patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok):
            dm_mgr = MagicMock()
            dm_mgr.workspace_dir = ""
            view = OSMScannerView(dm_mgr)
            view.combo_project_select.setCurrentIndex(view.combo_project_select.findData(20))
            self.assertEqual(view.combo_paper_code.currentData(), 44)
            self.assertEqual(view.combo_barcode.currentData(), 1)

            # Switch to different Paper Code (45) without a dedicated rule -> forcefully clears old code & excludes it
            idx_45 = view.combo_paper_code.findData(45)
            view.combo_paper_code.setCurrentIndex(idx_45)
            self.assertGreaterEqual(mock_warn.call_count, 1)
            self.assertIsNone(view.combo_barcode.currentData())
            self.assertEqual(view.combo_barcode.findData(1), -1)

            ok_cfg, err_cfg = view.validate_active_configuration()
            self.assertFalse(ok_cfg)
            self.assertIn("unique code", err_cfg.lower())

            view._save_project_configuration()
            fake_db.save_project_configuration.assert_not_called()

            # Selecting non-conflicting RULE_GENERAL (id=3) allows configuration & saving
            view.combo_barcode.setCurrentIndex(view.combo_barcode.findData(3))
            ok_cfg2, err_cfg2 = view.validate_active_configuration()
            self.assertTrue(ok_cfg2, err_cfg2)
            view._save_project_configuration()
            fake_db.save_project_configuration.assert_called_once()

            # Switching to Paper Code 46 (which has dedicated RULE_CS103 id=2) auto-switches to id=2
            idx_46 = view.combo_paper_code.findData(46)
            view.combo_paper_code.setCurrentIndex(idx_46)
            self.assertEqual(view.combo_barcode.currentData(), 2)


if __name__ == "__main__":
    unittest.main()
