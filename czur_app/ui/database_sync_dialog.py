"""
OSM Scanner Studio - Database Status & Sync Dialog
Displays status of Desktop Database (pdf_records, projects, papers, projectpapers) and Server Database (scripts),
with live statistics and manual sync trigger.
"""

from PyQt6.QtCore import pyqtSignal, Qt, QTimer
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QGroupBox, QProgressBar, QMessageBox, QFrame
)
from database.db_config import DB_CONFIG, SERVER_DB_CONFIG
from database.sync_service import get_sync_service


class DatabaseSyncDialog(QDialog):
    sync_completed = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Database & Server Synchronization")
        self.setMinimumSize(560, 480)
        self.sync_service = get_sync_service()

        self._setup_ui()
        self._refresh_status()

        # Periodic refresh timer while dialog is open
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh_status)
        self.timer.start(3000)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Header
        header = QLabel(
            "<h3>🔄 Database Synchronization Manager</h3>"
            "<span style='color: #64748b;'>"
            "• <b>PULL:</b> Downloads <code>projects</code>, <code>papers</code>, and <code>projectpapers</code> from Server DB to Desktop DB.<br>"
            "• <b>PUSH:</b> Uploads scanned <code>pdf_records</code> from Desktop DB to Server DB <code>scripts</code> table."
            "</span>"
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        # 1. Databases Architecture Card
        grp_dbs = QGroupBox("🗄️ Database Architecture")
        db_layout = QVBoxLayout(grp_dbs)
        db_layout.setSpacing(8)

        lbl_desktop = QLabel(
            f"<b>💻 Desktop App (1st DB):</b> <code>{DB_CONFIG.get('database')}</code> ({DB_CONFIG.get('host')}:{DB_CONFIG.get('port')})<br>"
            f"&nbsp;&nbsp;&nbsp;&nbsp;<b>Tables:</b> <code>pdf_records</code>, <code>projects</code>, <code>papers</code>, <code>projectpapers</code>"
        )
        db_layout.addWidget(lbl_desktop)

        lbl_server = QLabel(
            f"<b>🌐 Central Evaluation (2nd DB):</b> <code>{SERVER_DB_CONFIG.get('database')}</code> ({SERVER_DB_CONFIG.get('host')}:{SERVER_DB_CONFIG.get('port')})<br>"
            f"&nbsp;&nbsp;&nbsp;&nbsp;<b>Target Tables:</b> <code>scripts</code> (receives scans), <code>projects</code>, <code>papers</code>, <code>projectpapers</code>"
        )
        db_layout.addWidget(lbl_server)
        layout.addWidget(grp_dbs)

        # 2. Sync Statistics Card
        grp_stats = QGroupBox("📊 Synchronization Status")
        stats_layout = QVBoxLayout(grp_stats)
        stats_layout.setSpacing(8)

        self.lbl_server_status = QLabel("Server DB Status: Checking...")
        stats_layout.addWidget(self.lbl_server_status)

        self.lbl_masters = QLabel("<b>📥 Local Master Data:</b> Projects: - | Papers: - | ProjectPapers: -")
        stats_layout.addWidget(self.lbl_masters)

        self.lbl_counts = QLabel("<b>📤 PDF Records to Server:</b> Pending: - | Synced: - | Failed: -")
        stats_layout.addWidget(self.lbl_counts)

        self.lbl_last_sync = QLabel("Last Sync: -")
        stats_layout.addWidget(self.lbl_last_sync)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        stats_layout.addWidget(self.progress_bar)

        layout.addWidget(grp_stats)

        # Action Buttons
        btn_layout = QHBoxLayout()

        self.btn_full_sync = QPushButton("🔄 Full Sync (Pull & Push)")
        self.btn_full_sync.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 8px 14px; border-radius: 4px;")
        self.btn_full_sync.clicked.connect(self._run_full_sync)
        btn_layout.addWidget(self.btn_full_sync)

        self.btn_pull_masters = QPushButton("📥 Pull Masters (projects/papers)")
        self.btn_pull_masters.setStyleSheet("background-color: #059669; color: white; font-weight: bold; padding: 8px 14px; border-radius: 4px;")
        self.btn_pull_masters.clicked.connect(self._run_pull_masters)
        btn_layout.addWidget(self.btn_pull_masters)

        btn_layout.addStretch()

        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        btn_layout.addWidget(btn_close)

        layout.addLayout(btn_layout)

    def _refresh_status(self):
        st = self.sync_service.get_sync_status()
        if st.get("server_online"):
            self.lbl_server_status.setText(f"<span style='color: #22c55e;'>● Server Database Online</span> ({st.get('server_database')} on {st.get('server_host')})")
        else:
            self.lbl_server_status.setText(f"<span style='color: #ef4444;'>● Server Database Offline</span> ({st.get('server_status_msg')})")

        p_cnt = st.get("projects_count", 0)
        pap_cnt = st.get("papers_count", 0)
        pp_cnt = st.get("projectpapers_count", 0)
        self.lbl_masters.setText(
            f"<b>📥 Local Masters:</b> "
            f"<b>Projects:</b> <span style='color: #0284c7;'>{p_cnt}</span> | "
            f"<b>Papers:</b> <span style='color: #0284c7;'>{pap_cnt}</span> | "
            f"<b>ProjectPapers:</b> <span style='color: #0284c7;'>{pp_cnt}</span>"
        )

        unsynced = st.get("total_unsynced", 0)
        synced = st.get("total_synced", 0)
        failed = st.get("total_failed", 0)
        self.lbl_counts.setText(
            f"<b>📤 PDF Records:</b> "
            f"<b>Pending:</b> <span style='color: #f59e0b;'>{unsynced}</span> | "
            f"<b>Synced to Server:</b> <span style='color: #22c55e;'>{synced}</span> | "
            f"<b>Failed:</b> <span style='color: #ef4444;'>{failed}</span>"
        )
        self.lbl_last_sync.setText(f"<b>Last Synchronized At:</b> {st.get('last_synced_at')}")

        if st.get("is_syncing"):
            self.progress_bar.setVisible(True)
            self.btn_full_sync.setEnabled(False)
            self.btn_pull_masters.setEnabled(False)
        else:
            self.progress_bar.setVisible(False)
            self.btn_full_sync.setEnabled(True)
            self.btn_pull_masters.setEnabled(True)

    def _run_full_sync(self):
        self.btn_full_sync.setEnabled(False)
        self.btn_pull_masters.setEnabled(False)
        self.progress_bar.setVisible(True)

        def _on_done(res):
            QTimer.singleShot(0, lambda: self._on_sync_finished(res))

        self.sync_service.trigger_async_sync(on_complete=_on_done)

    def _run_pull_masters(self):
        self.btn_full_sync.setEnabled(False)
        self.btn_pull_masters.setEnabled(False)
        self.progress_bar.setVisible(True)

        import threading
        def _worker():
            res = self.sync_service.pull_masters_from_server()
            QTimer.singleShot(0, lambda: self._on_sync_finished(res))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_sync_finished(self, res):
        self._refresh_status()
        self.sync_completed.emit(res)
        if res.success:
            QMessageBox.information(self, "Sync Complete", res.message)
        else:
            QMessageBox.warning(self, "Sync Warning", res.message)
