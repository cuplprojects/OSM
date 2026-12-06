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


if __name__ == "__main__":
    unittest.main()
