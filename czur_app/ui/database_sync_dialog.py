"""
OSM Scanner Studio - Database Synchronization Modal Dialog
Provides interactive, bidirectional synchronization management between
local SQLite (Primary Engine) and remote MySQL database.
"""

import os
import sys
import time
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QThread
from PyQt6.QtGui import QFont, QIcon, QColor
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QGroupBox, QFrame, QTableWidget, QTableWidgetItem,
    QHeaderView, QTextEdit, QCheckBox, QComboBox, QMessageBox,
    QScrollArea, QWidget
)

from database.sync_service import get_sync_service, SyncResult
from database.db_config import DB_CONFIG
from ..theme import theme_manager


class SyncWorkerThread(QThread):
    """Background worker thread for asynchronous synchronization without UI freezing."""
    progress_updated = pyqtSignal(str, int, int)
    sync_finished = pyqtSignal(object)

    def __init__(self, mode: str = "all", parent=None):
        super().__init__(parent)
        self.mode = mode  # "all", "pull", "push"

    def run(self):
        sync = get_sync_service()
        def _cb(msg, cur, total):
            self.progress_updated.emit(msg, cur, total)

        if self.mode == "pull":
            res = sync.pull_from_mysql(progress_callback=_cb)
        elif self.mode == "push":
            res = sync.push_to_mysql(progress_callback=_cb)
        else:
            res = sync.sync_all(progress_callback=_cb)

        self.sync_finished.emit(res)


class DatabaseSyncDialog(QDialog):
    """
    Modern high-contrast Database Synchronization & Offline Management Dialog.
    """
    sync_completed = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Database Synchronization (SQLite ⇄ MySQL)")
        self.setMinimumSize(780, 640)
        self.resize(820, 680)

        self.sync_service = get_sync_service()
        self.worker: Optional[SyncWorkerThread] = None

        self._setup_ui()
        self._refresh_status()

        # Auto refresh timer for metrics
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._refresh_status)
        self.refresh_timer.start(10000)  # Refresh status every 10s

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(14)

        # -------------------------------------------------------------
        # Header Row: Title & Connectivity Badge
        # -------------------------------------------------------------
        header_row = QHBoxLayout()
        header_text = QVBoxLayout()
        header_title = QLabel("🔄 Database Synchronization Engine")
        header_title.setObjectName("sectionTitle")
        header_title.setStyleSheet("font-size: 18px; font-weight: 700;")
        header_sub = QLabel("Primary Engine: Local SQLite (Offline-First) ⇄ Cloud Sync: MySQL (Remote)")
        header_sub.setObjectName("subtleLabel")
        header_text.addWidget(header_title)
        header_text.addWidget(header_sub)
        header_row.addLayout(header_text)
        header_row.addStretch()

        self.status_pill = QLabel("● Checking...")
        self.status_pill.setStyleSheet("padding: 6px 14px; border-radius: 14px; font-weight: 600; font-size: 12px; background-color: #334155; color: #f8fafc;")
        header_row.addWidget(self.status_pill)
        main_layout.addLayout(header_row)

        # -------------------------------------------------------------
        # Metrics Cards Grid
        # -------------------------------------------------------------
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)

        # Card 1: Primary Database
        card_local = QFrame()
        card_local.setObjectName("cardFrame")
        card_local.setStyleSheet("background-color: rgba(30, 41, 59, 0.7); border: 1px solid #334155; border-radius: 8px; padding: 10px;")
        l_layout = QVBoxLayout(card_local)
        l_layout.setContentsMargins(8, 8, 8, 8)
        l_title = QLabel("⚡ Local Primary Engine")
        l_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #94a3b8;")
        self.lbl_local_engine = QLabel("SQLite 3 (Active)")
        self.lbl_local_engine.setStyleSheet("font-size: 15px; font-weight: 700; color: #38bdf8;")
        self.lbl_local_file = QLabel("osm_scanner.db")
        self.lbl_local_file.setStyleSheet("font-size: 11px; color: #cbd5e1;")
        self.lbl_local_file.setToolTip(self.sync_service.sqlite_path)
        l_layout.addWidget(l_title)
        l_layout.addWidget(self.lbl_local_engine)
        l_layout.addWidget(self.lbl_local_file)
        cards_row.addWidget(card_local, 1)

        # Card 2: Remote Target
        card_remote = QFrame()
        card_remote.setObjectName("cardFrame")
        card_remote.setStyleSheet("background-color: rgba(30, 41, 59, 0.7); border: 1px solid #334155; border-radius: 8px; padding: 10px;")
        r_layout = QVBoxLayout(card_remote)
        r_layout.setContentsMargins(8, 8, 8, 8)
        r_title = QLabel("🌐 Cloud Sync Database")
        r_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #94a3b8;")
        self.lbl_remote_engine = QLabel("MySQL 8.0+")
        self.lbl_remote_engine.setStyleSheet("font-size: 15px; font-weight: 700; color: #4ade80;")
        self.lbl_remote_endpoint = QLabel(f"{self.sync_service.mysql_config['host']}:{self.sync_service.mysql_config['port']}/{self.sync_service.mysql_config['database']}")
        self.lbl_remote_endpoint.setStyleSheet("font-size: 11px; color: #cbd5e1;")
        r_layout.addWidget(r_title)
        r_layout.addWidget(self.lbl_remote_engine)
        r_layout.addWidget(self.lbl_remote_endpoint)
        cards_row.addWidget(card_remote, 1)

        # Card 3: Sync Metrics
        card_sync = QFrame()
        card_sync.setObjectName("cardFrame")
        card_sync.setStyleSheet("background-color: rgba(30, 41, 59, 0.7); border: 1px solid #334155; border-radius: 8px; padding: 10px;")
        s_layout = QVBoxLayout(card_sync)
        s_layout.setContentsMargins(8, 8, 8, 8)
        s_title = QLabel("⏱ Last Synchronized")
        s_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #94a3b8;")
        self.lbl_last_sync = QLabel("Never")
        self.lbl_last_sync.setStyleSheet("font-size: 15px; font-weight: 700; color: #f59e0b;")
        self.lbl_unsynced_badge = QLabel("0 pending changes")
        self.lbl_unsynced_badge.setStyleSheet("font-size: 11px; color: #94a3b8;")
        s_layout.addWidget(s_title)
        s_layout.addWidget(self.lbl_last_sync)
        s_layout.addWidget(self.lbl_unsynced_badge)
        cards_row.addWidget(card_sync, 1)

        main_layout.addLayout(cards_row)

        # -------------------------------------------------------------
        # Action Triggers Row
        # -------------------------------------------------------------
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self.btn_sync_all = QPushButton("🔄 Sync All (Bidirectional)")
        self.btn_sync_all.setObjectName("primaryButton")
        self.btn_sync_all.setFixedHeight(38)
        self.btn_sync_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sync_all.setToolTip("Uploads pending local scans/records and downloads newest templates/configs from MySQL")
        self.btn_sync_all.clicked.connect(lambda: self._start_sync("all"))
        action_row.addWidget(self.btn_sync_all, 2)

        self.btn_pull = QPushButton("⬇️ Pull from MySQL")
        self.btn_pull.setObjectName("accentButton")
        self.btn_pull.setFixedHeight(38)
        self.btn_pull.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pull.setToolTip("Refresh local SQLite master tables (templates, subjects, papers, users) from MySQL")
        self.btn_pull.clicked.connect(lambda: self._start_sync("pull"))
        action_row.addWidget(self.btn_pull, 1)

        self.btn_push = QPushButton("⬆️ Push to MySQL")
        self.btn_push.setFixedHeight(38)
        self.btn_push.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_push.setToolTip("Upload all unsynced local PDF scan records, booklets, and scripts to MySQL")
        self.btn_push.clicked.connect(lambda: self._start_sync("push"))
        action_row.addWidget(self.btn_push, 1)

        self.btn_ping = QPushButton("⚡ Test Connection")
        self.btn_ping.setFixedHeight(38)
        self.btn_ping.clicked.connect(self._test_connection)
        action_row.addWidget(self.btn_ping, 1)

        main_layout.addLayout(action_row)

        # -------------------------------------------------------------
        # Progress Bar
        # -------------------------------------------------------------
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(10)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        main_layout.addWidget(self.progress_bar)

        self.lbl_progress_status = QLabel("")
        self.lbl_progress_status.setStyleSheet("font-size: 11px; color: #38bdf8; font-weight: 600;")
        self.lbl_progress_status.setVisible(False)
        main_layout.addWidget(self.lbl_progress_status)

        # -------------------------------------------------------------
        # Table Breakdown & Activity Log Split
        # -------------------------------------------------------------
        split_layout = QHBoxLayout()
        split_layout.setSpacing(12)

        # Table Breakdown
        table_box = QGroupBox("📊 Synchronized Entities Breakdown")
        tbl_layout = QVBoxLayout(table_box)
        tbl_layout.setContentsMargins(8, 12, 8, 8)

        self.table_stats = QTableWidget(0, 3)
        self.table_stats.setHorizontalHeaderLabels(["Entity Table", "SQLite Count", "Last Status"])
        self.table_stats.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table_stats.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_stats.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_stats.verticalHeader().setVisible(False)
        self.table_stats.setAlternatingRowColors(True)
        tbl_layout.addWidget(self.table_stats)
        split_layout.addWidget(table_box, 1)

        # Live Activity Log
        log_box = QGroupBox("📜 Sync Activity & Audit Log")
        log_layout = QVBoxLayout(log_box)
        log_layout.setContentsMargins(8, 12, 8, 8)

        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setStyleSheet("font-family: Consolas, monospace; font-size: 11px; background-color: #0f172a; color: #cbd5e1; border: 1px solid #334155;")
        log_layout.addWidget(self.txt_log)
        split_layout.addWidget(log_box, 1)

        main_layout.addLayout(split_layout, 1)

        # -------------------------------------------------------------
        # Footer: Auto-Sync Settings & Close
        # -------------------------------------------------------------
        footer_row = QHBoxLayout()
        footer_row.setSpacing(10)

        self.chk_auto_sync = QCheckBox("Background Auto-Sync Enabled")
        self.chk_auto_sync.setChecked(DB_CONFIG.get("sync_enabled", True))
        footer_row.addWidget(self.chk_auto_sync)

        btn_open_sqlite_folder = QPushButton("📁 Open SQLite Folder")
        btn_open_sqlite_folder.clicked.connect(self._open_sqlite_folder)
        footer_row.addWidget(btn_open_sqlite_folder)

        footer_row.addStretch()

        btn_close = QPushButton("Close")
        btn_close.setFixedWidth(100)
        btn_close.clicked.connect(self.accept)
        footer_row.addWidget(btn_close)

        main_layout.addLayout(footer_row)

        self._log_message("Database Synchronization Manager ready. SQLite is active.")

    # -------------------------------------------------------------
    # Logic & Event Handlers
    # -------------------------------------------------------------
    def _log_message(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self.txt_log.append(f"[{ts}] {msg}")
        self.txt_log.verticalScrollBar().setValue(self.txt_log.verticalScrollBar().maximum())

    def _refresh_status(self):
        status = self.sync_service.get_sync_status()
        online = status["mysql_online"]
        if online:
            self.status_pill.setText("● MySQL Online (192.168.1.27)")
            self.status_pill.setStyleSheet("padding: 6px 14px; border-radius: 14px; font-weight: 600; font-size: 12px; background-color: #065f46; color: #34d399;")
        else:
            self.status_pill.setText("● MySQL Offline (Local Mode)")
            self.status_pill.setStyleSheet("padding: 6px 14px; border-radius: 14px; font-weight: 600; font-size: 12px; background-color: #7f1d1d; color: #f87171;")

        self.lbl_last_sync.setText(status["last_synced_at"])
        pending = status["total_unsynced"]
        if pending > 0:
            self.lbl_unsynced_badge.setText(f"⚠️ {pending} local change(s) pending sync")
            self.lbl_unsynced_badge.setStyleSheet("font-size: 11px; color: #f59e0b; font-weight: 600;")
        else:
            self.lbl_unsynced_badge.setText("✓ All local records in sync with MySQL")
            self.lbl_unsynced_badge.setStyleSheet("font-size: 11px; color: #4ade80;")

        self._populate_table_stats()

    def _populate_table_stats(self):
        tables = [
            ("template_configuration", "Templates (Layouts & OCR)"),
            ("subjects", "Subjects Master"),
            ("paper_codes", "Paper Codes & Papers"),
            ("barcode_configurations", "Barcode Rules"),
            ("projects", "Projects Directory"),
            ("project_configuration", "Project Configurations"),
            ("roles", "Roles & Permissions"),
            ("users", "User Directory"),
            ("pdf_records", "Scanned PDF Records"),
            ("Scripts", "Booklet Exam Scripts"),
        ]

        self.table_stats.setRowCount(len(tables))
        try:
            conn = self.sync_service.get_sqlite_connection()
            cur = conn.cursor()
            for row_idx, (tbl, label) in enumerate(tables):
                count_str = "0"
                status_str = "Synced"
                try:
                    cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                    cnt = cur.fetchone()[0]
                    count_str = str(cnt)

                    # Check unsynced in this table
                    try:
                        cur.execute(f"SELECT COUNT(*) FROM {tbl} WHERE sync_status = 0")
                        unsynced = cur.fetchone()[0]
                        if unsynced > 0:
                            status_str = f"⚠️ {unsynced} Pending"
                        else:
                            status_str = "✓ Synced"
                    except Exception:
                        status_str = "✓ Synced"
                except Exception:
                    count_str = "—"
                    status_str = "Pending"

                self.table_stats.setItem(row_idx, 0, QTableWidgetItem(f"{label} ({tbl})"))
                self.table_stats.setItem(row_idx, 1, QTableWidgetItem(count_str))
                self.table_stats.setItem(row_idx, 2, QTableWidgetItem(status_str))
            cur.close()
            conn.close()
        except Exception as e:
            logger.debug(f"Table stats error: {e}")

    def _test_connection(self):
        self.btn_ping.setEnabled(False)
        self.btn_ping.setText("⏳ Testing...")
        self._log_message(f"Testing MySQL connection to {self.sync_service.mysql_config['host']}:{self.sync_service.mysql_config['port']}...")

        def _do_ping():
            online, msg = self.sync_service.is_mysql_available(timeout=3)
            self.btn_ping.setEnabled(True)
            self.btn_ping.setText("⚡ Test Connection")
            self._refresh_status()
            if online:
                self._log_message(f"✓ MySQL Server reachable: {msg}")
                QMessageBox.information(self, "Connection Successful", f"Successfully connected to MySQL database:\n\nHost: {self.sync_service.mysql_config['host']}\nPort: {self.sync_service.mysql_config['port']}\nDatabase: {self.sync_service.mysql_config['database']}")
            else:
                self._log_message(f"✖ MySQL Connection failed: {msg}")
                QMessageBox.warning(self, "Connection Failed", f"Could not connect to MySQL server:\n\n{msg}\n\nThe application will continue operating seamlessly on local SQLite.")

        QTimer.singleShot(100, _do_ping)

    def _start_sync(self, mode: str):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Sync in Progress", "Synchronization is already actively running.")
            return

        self._set_ui_syncing(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.lbl_progress_status.setVisible(True)
        self.lbl_progress_status.setText(f"Initializing {mode} synchronization...")
        self._log_message(f"Starting {mode.upper()} synchronization between SQLite and MySQL...")

        self.worker = SyncWorkerThread(mode=mode, parent=self)
        self.worker.progress_updated.connect(self._on_sync_progress)
        self.worker.sync_finished.connect(self._on_sync_finished)
        self.worker.start()

    def _on_sync_progress(self, msg: str, cur: int, total: int):
        self.lbl_progress_status.setText(msg)
        pct = int((cur / max(total, 1)) * 100)
        self.progress_bar.setValue(pct)
        self._log_message(f"[{cur}/{total}] {msg}")

    def _on_sync_finished(self, result: SyncResult):
        self._set_ui_syncing(False)
        self.progress_bar.setVisible(False)
        self.lbl_progress_status.setVisible(False)

        self._refresh_status()
        self.sync_completed.emit(result)

        if result.success:
            self._log_message(f"✓ {result.message}")
            p_total = sum(result.pulled_counts.values())
            u_total = sum(result.pushed_counts.values())
            QMessageBox.information(
                self,
                "Synchronization Completed",
                f"Synchronization finished successfully!\n\n"
                f"• Pulled from MySQL: {p_total} records\n"
                f"• Pushed to MySQL: {u_total} records\n"
                f"• Time Taken: {round(result.duration_seconds, 2)} seconds\n\n"
                f"All local SQLite tables are now completely up-to-date."
            )
        else:
            self._log_message(f"✖ Sync Error: {result.message}")
            for err in result.errors:
                self._log_message(f"  - {err}")
            QMessageBox.warning(
                self,
                "Sync Warning / Issues",
                f"Synchronization encountered issues:\n\n{result.message}\n\n"
                f"Local SQLite remains fully operational in offline mode."
            )

    def _set_ui_syncing(self, is_syncing: bool):
        self.btn_sync_all.setEnabled(not is_syncing)
        self.btn_pull.setEnabled(not is_syncing)
        self.btn_push.setEnabled(not is_syncing)
        self.btn_ping.setEnabled(not is_syncing)
        if is_syncing:
            self.btn_sync_all.setText("⏳ Syncing...")
        else:
            self.btn_sync_all.setText("🔄 Sync All (Bidirectional)")

    def _open_sqlite_folder(self):
        f = os.path.dirname(os.path.abspath(self.sync_service.sqlite_path))
        if os.path.exists(f):
            if sys.platform == "win32":
                os.startfile(f)
            else:
                import subprocess
                subprocess.call(["xdg-open", f])
