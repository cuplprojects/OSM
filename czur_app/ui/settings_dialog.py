"""
CZUR Settings & Configuration Dialog
Configures SDK daemon connection, API tokens, trigger modes, and export directories.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QGroupBox, QSpinBox, QCheckBox, QComboBox,
    QFileDialog, QMessageBox, QTabWidget, QWidget
)

from ..theme import theme_manager
from ..czur_sdk_client import CZURSDKClient
from ..document_manager import DocumentManager


class SettingsDialog(QDialog):
    """Settings and preferences configuration modal."""
    settings_saved = pyqtSignal()

    def __init__(self, sdk_client: CZURSDKClient, doc_manager: DocumentManager = None, parent=None):
        super().__init__(parent)
        self.sdk_client = sdk_client
        self.doc_manager = doc_manager
        self.setWindowTitle("CZUR Scanner & Storage Settings")
        self.setMinimumSize(580, 540)

        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(14)

        tabs = QTabWidget()

        # Tab 1: Storage & Save Locations
        tab_storage = QWidget()
        storage_layout = QVBoxLayout(tab_storage)
        storage_layout.setSpacing(14)

        grp_save = QGroupBox("📁 Scanned Images Save Directory")
        save_layout = QVBoxLayout(grp_save)
        save_layout.setSpacing(10)

        save_hint = QLabel("Select the folder on your computer where raw scans, enhanced images, and thumbnails are automatically saved:")
        save_hint.setObjectName("subtleLabel")
        save_hint.setWordWrap(True)
        save_layout.addWidget(save_hint)

        h_dir = QHBoxLayout()
        current_dir = self.doc_manager.workspace_dir if self.doc_manager else ""
        self.txt_storage_path = QLineEdit(current_dir)
        self.txt_storage_path.setMinimumHeight(32)
        btn_browse_storage = QPushButton("📁 Browse...")
        btn_browse_storage.setObjectName("infoButton")
        btn_browse_storage.clicked.connect(self._browse_storage_folder)

        h_dir.addWidget(self.txt_storage_path, 1)
        h_dir.addWidget(btn_browse_storage)
        save_layout.addLayout(h_dir)

        structure_info = QLabel("Subfolders automatically created:\n • /raw - Original uncompressed camera frames\n • /processed - Enhanced, cropped, and color-filtered pages\n • /thumbnails - Gallery preview thumbnails")
        structure_info.setObjectName("infoBanner")
        save_layout.addWidget(structure_info)

        storage_layout.addWidget(grp_save)
        storage_layout.addStretch()
        tabs.addTab(tab_storage, "📁 Storage & Paths")

        # Tab: Appearance & Theme
        tab_appearance = QWidget()
        app_layout = QVBoxLayout(tab_appearance)
        app_layout.setSpacing(14)

        grp_theme = QGroupBox("🎨 Visual Theme & Appearance")
        theme_box_layout = QVBoxLayout(grp_theme)
        theme_box_layout.setSpacing(10)

        theme_hint = QLabel("Select your preferred interface look and feel:")
        theme_hint.setObjectName("subtleLabel")
        theme_box_layout.addWidget(theme_hint)

        h_theme = QHBoxLayout()
        h_theme.addWidget(QLabel("Application Theme:"))
        self.combo_theme = QComboBox()
        self.combo_theme.addItem("🌙 Slate Dark Mode (High-Contrast Sapphire)", theme_manager.THEME_DARK)
        self.combo_theme.addItem("☀️ Crisp Light Mode (Modern Clean Slate)", theme_manager.THEME_LIGHT)
        
        # Set active index
        curr_idx = 0 if theme_manager.is_dark else 1
        self.combo_theme.setCurrentIndex(curr_idx)
        self.combo_theme.currentIndexChanged.connect(self._on_theme_selection_changed)

        h_theme.addWidget(self.combo_theme, 1)
        theme_box_layout.addLayout(h_theme)

        theme_note = QLabel("ℹ Theme changes apply instantly and will be remembered across sessions.")
        theme_note.setObjectName("infoBanner")
        theme_box_layout.addWidget(theme_note)

        app_layout.addWidget(grp_theme)
        app_layout.addStretch()
        tabs.addTab(tab_appearance, "🎨 Appearance")

        # Tab 2: SDK Daemon & Connection
        tab_sdk = QWidget()
        sdk_layout = QVBoxLayout(tab_sdk)

        grp_conn = QGroupBox("CZUR SDK Daemon (sdk_open_app.exe)")
        conn_layout = QVBoxLayout(grp_conn)

        h1 = QHBoxLayout()
        h1.addWidget(QLabel("Host Address:"))
        self.host_input = QLineEdit(self.sdk_client.host)
        h1.addWidget(self.host_input)
        conn_layout.addLayout(h1)

        h2 = QHBoxLayout()
        h2.addWidget(QLabel("Command WS Port:"))
        self.cmd_port_input = QSpinBox()
        self.cmd_port_input.setRange(1000, 65535)
        self.cmd_port_input.setValue(self.sdk_client.cmd_port)
        h2.addWidget(self.cmd_port_input)

        h2.addWidget(QLabel("Video WS Port:"))
        self.video_port_input = QSpinBox()
        self.video_port_input.setRange(1000, 65535)
        self.video_port_input.setValue(self.sdk_client.video_port)
        h2.addWidget(self.video_port_input)
        conn_layout.addLayout(h2)

        sdk_layout.addWidget(grp_conn)

        grp_auth = QGroupBox("Authentication & API Credentials")
        auth_layout = QVBoxLayout(grp_auth)
        auth_layout.addWidget(QLabel("API Key / Session Token (if required by account):"))
        self.token_input = QLineEdit(self.sdk_client.api_token)
        self.token_input.setPlaceholderText("Paste CZUR token or offline API key here...")
        auth_layout.addWidget(self.token_input)

        btn_auth = QPushButton("🔑 Authenticate Now")
        btn_auth.clicked.connect(self._test_auth)
        auth_layout.addWidget(btn_auth)

        sdk_layout.addWidget(grp_auth)
        sdk_layout.addStretch()
        tabs.addTab(tab_sdk, "SDK & Connection")

        # Tab 3: Scanning & Hardware Controls
        tab_scan = QWidget()
        scan_layout = QVBoxLayout(tab_scan)

        grp_trigger = QGroupBox("Scan Trigger Modes")
        trig_layout = QVBoxLayout(grp_trigger)

        self.chk_auto_page_turn = QCheckBox("Enable Automatic Page-Turn Detection (Hands-Free)")
        self.chk_auto_page_turn.setChecked(True)
        trig_layout.addWidget(self.chk_auto_page_turn)

        h_timer = QHBoxLayout()
        self.chk_timer_scan = QCheckBox("Enable Periodic Interval Scan (Every N sec):")
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(2, 30)
        self.spin_interval.setValue(4)
        h_timer.addWidget(self.chk_timer_scan)
        h_timer.addWidget(self.spin_interval)
        trig_layout.addLayout(h_timer)

        scan_layout.addWidget(grp_trigger)

        grp_camera = QGroupBox("Camera Fallback & DirectShow")
        cam_layout = QVBoxLayout(grp_camera)
        h_cam = QHBoxLayout()
        h_cam.addWidget(QLabel("DirectShow Camera Index:"))
        self.spin_cam_idx = QSpinBox()
        self.spin_cam_idx.setRange(0, 10)
        self.spin_cam_idx.setValue(0)
        h_cam.addWidget(self.spin_cam_idx)
        cam_layout.addLayout(h_cam)

        scan_layout.addWidget(grp_camera)
        scan_layout.addStretch()
        tabs.addTab(tab_scan, "Scanning & Camera")

        # Tab: Database & MySQL Sync
        from database.db_config import DB_CONFIG
        from database.sync_service import get_sync_service

        tab_db = QWidget()
        db_layout = QVBoxLayout(tab_db)
        db_layout.setSpacing(12)

        # Primary SQLite Card
        grp_sqlite = QGroupBox("⚡ Primary Application Engine (SQLite)")
        sq_box_layout = QVBoxLayout(grp_sqlite)
        sq_box_layout.setSpacing(8)

        sq_hint = QLabel("The application runs offline-first on SQLite for sub-millisecond local queries, fast scans, and instant startup.")
        sq_hint.setObjectName("subtleLabel")
        sq_hint.setWordWrap(True)
        sq_box_layout.addWidget(sq_hint)

        h_sq_path = QHBoxLayout()
        h_sq_path.addWidget(QLabel("Database File:"))
        self.txt_sqlite_path = QLineEdit(DB_CONFIG.get("sqlite_path", ""))
        self.txt_sqlite_path.setReadOnly(True)
        btn_open_sq_dir = QPushButton("📂 Open Directory")
        btn_open_sq_dir.clicked.connect(self._open_sqlite_dir)
        h_sq_path.addWidget(self.txt_sqlite_path, 1)
        h_sq_path.addWidget(btn_open_sq_dir)
        sq_box_layout.addLayout(h_sq_path)
        db_layout.addWidget(grp_sqlite)

        # Remote MySQL Sync Target Card
        grp_mysql = QGroupBox("🌐 Remote MySQL Synchronization Target")
        my_box_layout = QVBoxLayout(grp_mysql)
        my_box_layout.setSpacing(8)

        h_my_host = QHBoxLayout()
        h_my_host.addWidget(QLabel("Server Host:"))
        self.txt_mysql_host = QLineEdit(str(DB_CONFIG.get("host", "192.168.1.27")))
        h_my_host.addWidget(self.txt_mysql_host, 2)
        h_my_host.addWidget(QLabel("Port:"))
        self.spin_mysql_port = QSpinBox()
        self.spin_mysql_port.setRange(1, 65535)
        self.spin_mysql_port.setValue(int(DB_CONFIG.get("port", 3306)))
        h_my_host.addWidget(self.spin_mysql_port, 1)
        my_box_layout.addLayout(h_my_host)

        h_my_user = QHBoxLayout()
        h_my_user.addWidget(QLabel("Username:"))
        self.txt_mysql_user = QLineEdit(str(DB_CONFIG.get("user", "VM5")))
        h_my_user.addWidget(self.txt_mysql_user, 1)
        h_my_user.addWidget(QLabel("Password:"))
        self.txt_mysql_pass = QLineEdit(str(DB_CONFIG.get("password", "")))
        self.txt_mysql_pass.setEchoMode(QLineEdit.EchoMode.Password)
        h_my_user.addWidget(self.txt_mysql_pass, 1)
        my_box_layout.addLayout(h_my_user)

        h_my_db = QHBoxLayout()
        h_my_db.addWidget(QLabel("Database Name:"))
        self.txt_mysql_db = QLineEdit(str(DB_CONFIG.get("database", "osm")))
        h_my_db.addWidget(self.txt_mysql_db, 1)
        my_box_layout.addLayout(h_my_db)

        h_my_btns = QHBoxLayout()
        btn_test_mysql = QPushButton("⚡ Test MySQL Connection")
        btn_test_mysql.clicked.connect(self._test_mysql_connection)
        h_my_btns.addWidget(btn_test_mysql)

        btn_open_sync_mgr = QPushButton("🔄 Open Sync Manager...")
        btn_open_sync_mgr.setObjectName("primaryButton")
        btn_open_sync_mgr.clicked.connect(self._open_sync_dialog)
        h_my_btns.addWidget(btn_open_sync_mgr)
        my_box_layout.addLayout(h_my_btns)

        db_layout.addWidget(grp_mysql)

        # Sync Preferences Card
        grp_sync_prefs = QGroupBox("⏱ Synchronization Preferences")
        pref_layout = QVBoxLayout(grp_sync_prefs)
        pref_layout.setSpacing(6)

        self.chk_sync_enabled = QCheckBox("Enable background synchronization with MySQL")
        self.chk_sync_enabled.setChecked(DB_CONFIG.get("sync_enabled", True))
        pref_layout.addWidget(self.chk_sync_enabled)

        self.chk_sync_startup = QCheckBox("Pull latest master data from MySQL on startup")
        self.chk_sync_startup.setChecked(DB_CONFIG.get("sync_on_startup", True))
        pref_layout.addWidget(self.chk_sync_startup)

        db_layout.addWidget(grp_sync_prefs)
        db_layout.addStretch()
        tabs.addTab(tab_db, "🔄 Database & Sync")

        main_layout.addWidget(tabs)

        # Dialog Buttons
        btn_box = QHBoxLayout()
        btn_box.addStretch()

        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(btn_cancel)

        btn_save = QPushButton("Save & Apply")
        btn_save.setObjectName("primaryButton")
        btn_save.clicked.connect(self._save_settings)
        btn_box.addWidget(btn_save)

        main_layout.addLayout(btn_box)

    def _open_sqlite_dir(self):
        from database.db_config import DB_CONFIG
        p = os.path.dirname(os.path.abspath(DB_CONFIG.get("sqlite_path", "")))
        if os.path.exists(p):
            if sys.platform == "win32":
                os.startfile(p)
            else:
                import subprocess
                subprocess.call(["xdg-open", p])

    def _test_mysql_connection(self):
        from database.sync_service import get_sync_service
        sync = get_sync_service()
        # Temporarily use form values
        old_cfg = dict(sync.mysql_config)
        sync.mysql_config["host"] = self.txt_mysql_host.text().strip()
        sync.mysql_config["port"] = self.spin_mysql_port.value()
        sync.mysql_config["user"] = self.txt_mysql_user.text().strip()
        sync.mysql_config["password"] = self.txt_mysql_pass.text()
        sync.mysql_config["database"] = self.txt_mysql_db.text().strip()

        online, msg = sync.is_mysql_available(timeout=3)
        if online:
            QMessageBox.information(self, "MySQL Connected", f"Successfully connected to MySQL database:\n\n{msg}")
        else:
            sync.mysql_config = old_cfg
            QMessageBox.warning(self, "Connection Failed", f"Could not connect to MySQL server:\n\n{msg}")

    def _open_sync_dialog(self):
        from .database_sync_dialog import DatabaseSyncDialog
        dlg = DatabaseSyncDialog(self)
        dlg.exec()

    def _browse_storage_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Scanned Images Save Folder", self.txt_storage_path.text())
        if folder:
            self.txt_storage_path.setText(folder.replace("\\", "/"))

    def _test_auth(self):
        token = self.token_input.text().strip()
        if not token:
            QMessageBox.warning(self, "No Token", "Please enter a token to authenticate.")
            return

        def _on_auth(success, msg):
            if success:
                QMessageBox.information(self, "Success", "CZUR SDK Authentication Successful!")
            else:
                QMessageBox.warning(self, "Auth Failed", f"Authentication failed:\n{msg}")

        self.sdk_client.authenticate(token, _on_auth)

    def _on_theme_selection_changed(self, index: int):
        theme_val = self.combo_theme.itemData(index)
        if theme_val:
            theme_manager.apply_theme(theme_val)

    def _save_settings(self):
        self.sdk_client.host = self.host_input.text().strip()
        self.sdk_client.cmd_port = self.cmd_port_input.value()
        self.sdk_client.video_port = self.video_port_input.value()
        self.sdk_client.api_token = self.token_input.text().strip()

        # Update theme setting
        theme_val = self.combo_theme.currentData()
        if theme_val:
            theme_manager.apply_theme(theme_val)

        # Update storage directory if changed
        if self.doc_manager:
            new_storage = self.txt_storage_path.text().strip()
            if new_storage:
                self.doc_manager.set_workspace_dir(new_storage)

        # Update Database & MySQL configuration
        if hasattr(self, "txt_mysql_host"):
            from database.db_config import DB_CONFIG
            from database.sync_service import get_sync_service

            DB_CONFIG["host"] = self.txt_mysql_host.text().strip()
            DB_CONFIG["port"] = self.spin_mysql_port.value()
            DB_CONFIG["user"] = self.txt_mysql_user.text().strip()
            DB_CONFIG["password"] = self.txt_mysql_pass.text()
            DB_CONFIG["database"] = self.txt_mysql_db.text().strip()
            DB_CONFIG["sync_enabled"] = self.chk_sync_enabled.isChecked()
            DB_CONFIG["sync_on_startup"] = self.chk_sync_startup.isChecked()

            sync = get_sync_service()
            sync.mysql_config["host"] = DB_CONFIG["host"]
            sync.mysql_config["port"] = DB_CONFIG["port"]
            sync.mysql_config["user"] = DB_CONFIG["user"]
            sync.mysql_config["password"] = DB_CONFIG["password"]
            sync.mysql_config["database"] = DB_CONFIG["database"]

        self.settings_saved.emit()
        self.accept()

