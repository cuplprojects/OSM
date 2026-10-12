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

        self.settings_saved.emit()
        self.accept()
