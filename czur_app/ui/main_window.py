"""
CZUR Scanner Controller - Main Application Window
Full-featured desktop software for controlling CZUR scanner devices via the CZUR Open SDK.
"""

import logging
import os
import sys
import time
from typing import Dict, Any, List, Optional

logger = logging.getLogger("OSM_MAIN")

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QSize, QByteArray, QSettings
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut, QPixmap, QImage, QColor, QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QTabWidget, QGroupBox, QRadioButton, QCheckBox, QButtonGroup,
    QStatusBar, QFileDialog, QMessageBox, QSplitter, QProgressBar, QScrollArea, QFrame,
    QMenu, QSlider
)

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from ..app_icon import get_app_icon, set_windows_app_id
from ..theme import theme_manager
from ..usb_button_service import USBButtonManager
from ..czur_sdk_client import CZURSDKClient
from ..czur_dll_bridge import CZURDLLBridge
from ..czur_image_processor import CZURImageProcessor, ColorMode, PageTurnDetector
from ..document_manager import DocumentManager
from .camera_view import CameraPreviewWidget
from .gallery_view import GalleryReviewWidget
from .ocr_view import OCRInspectorWidget
from .rpc_console import RPCConsoleWidget
from .settings_dialog import SettingsDialog
from .osm_scanner_view import OSMScannerView
from .roles_permissions_dialog import RolesPermissionsDialog
from .database_sync_dialog import DatabaseSyncDialog
from services.auth_manager import auth_manager
from services.machine_service import machine_service

SVG_DB_SYNC_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#0ea5e9" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
  <ellipse cx="12" cy="5" rx="9" ry="3"></ellipse>
  <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path>
  <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path>
</svg>"""

SVG_REFRESH_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#0284c7" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <path d="M21.5 2v6h-6M2.5 22v-6h6M2 11.5a10 10 0 0 1 18.8-4.3M22 12.5a10 10 0 0 1-18.8 4.3"/>
</svg>"""

SVG_SETTINGS_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
  <circle cx="12" cy="12" r="3"></circle>
  <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"></path>
</svg>"""

SVG_SIDEBAR_TOGGLE_LEFT = """<svg viewBox="0 0 24 24" fill="none" stroke="#0284c7" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <line x1="3.5" y1="6" x2="20.5" y2="6"></line>
  <line x1="3.5" y1="12" x2="20.5" y2="12"></line>
  <line x1="3.5" y1="18" x2="20.5" y2="18"></line>
</svg>"""

SVG_SIDEBAR_TOGGLE_RIGHT = """<svg viewBox="0 0 24 24" fill="none" stroke="#0284c7" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <line x1="3.5" y1="6" x2="20.5" y2="6"></line>
  <line x1="3.5" y1="12" x2="20.5" y2="12"></line>
  <line x1="3.5" y1="18" x2="20.5" y2="18"></line>
</svg>"""

def _make_svg_icon(svg_str: str, size: int = 18) -> QIcon:
    renderer = QSvgRenderer(QByteArray(svg_str.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


class CollapsibleSection(QWidget):
    """
    A sleek, modern collapsible accordion section card with an expandable body.
    """
    def __init__(self, title: str, parent=None, is_expanded: bool = True):
        super().__init__(parent)
        self.is_expanded = is_expanded
        self._title = title
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header Toggle Button
        self.toggle_btn = QPushButton(f"{'▼' if self.is_expanded else '▶'}  {self._title}")
        self.toggle_btn.setObjectName("collapsibleSectionBtn")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.clicked.connect(self.toggle)
        layout.addWidget(self.toggle_btn)

        # Content Card
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(8, 8, 8, 10)
        self.content_layout.setSpacing(6)
        self.content_widget.setVisible(self.is_expanded)
        self.content_widget.setObjectName("collapsibleContentCard")
        layout.addWidget(self.content_widget)

    def toggle(self):
        self.is_expanded = not self.is_expanded
        self.content_widget.setVisible(self.is_expanded)
        self.toggle_btn.setText(f"{'▼' if self.is_expanded else '▶'}  {self._title}")

    def addWidget(self, widget: QWidget):
        self.content_layout.addWidget(widget)

    def addLayout(self, l):
        self.content_layout.addLayout(l)


class MainWindow(QMainWindow):
    """
    Main Application Window for the CZUR Scanner Controller Suite.
    """
    _dll_action_signal = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        set_windows_app_id()
        self.setWindowTitle("CZUR Scanner Controller & Processing Suite")
        self.setWindowIcon(get_app_icon())
        self.setMinimumSize(1200, 800)

        self._sidebar_user_expanded = False


        # Core Engines
        self.sdk_client = CZURSDKClient()
        self.dll_bridge = CZURDLLBridge()
        self.doc_manager = DocumentManager()

        # Settings & Illumination / Template Auto-Rotation Preferences
        self._settings = QSettings("OSM", "CZUR_Scanner")
        self.min_brightness_threshold = float(self._settings.value("min_brightness_threshold", 22.0))
        self.block_low_light = bool(int(self._settings.value("block_low_light", 1)))
        self.auto_rotate_template = bool(int(self._settings.value("auto_rotate_template", 1)))
        self.scan_orientation = str(self._settings.value("scan_orientation", "landscape")).lower()
        if self.scan_orientation not in ("portrait", "landscape", "auto"):
            self.scan_orientation = "landscape"
        self.default_color_mode = str(self._settings.value("output_color_mode", ColorMode.ORIGINAL))
        self.default_enh_preset = str(self._settings.value("enhancement_preset", "raw"))
        self.play_beep_enabled = bool(int(self._settings.value("play_scan_beep", 1)))
        self.current_brightness = 0.0

        # Scan Resolution (DPI), Quality, and Brightness Settings
        self.scan_dpi = int(self._settings.value("scan_dpi", 300))
        self.image_quality = int(self._settings.value("image_quality", 90))
        self.image_brightness = int(self._settings.value("image_brightness", 0))

        if self.doc_manager:
            self.doc_manager.dpi = self.scan_dpi
            self.doc_manager.quality = self.image_quality
            self.doc_manager.brightness = self.image_brightness

        # State
        self.last_frame_raw = None
        self.last_frame_time = 0
        self.last_valid_frame_raw = None
        self.last_valid_frame_time = 0.0
        self.is_capturing = False
        self._is_probing = False

        # Page-turn auto detector (Strict Zero-Movement Stillness & Clarity Detector)
        self.auto_page_turn_enabled = False
        self.page_turn_detector = PageTurnDetector(
            motion_threshold=0.025,
            still_threshold=0.008,
            min_still_cycles=3,      # ~750ms-1s continuous verified zero-movement
            change_threshold=0.02,
            min_clarity=20.0,
            cooldown_seconds=1.0,
            diff_threshold=12
        )
        self._prev_preview_frame = None
        self._turn_detect_timer = QTimer(self)
        self._turn_detect_timer.setInterval(250)  # Check every 250ms for responsive, reliable detection
        self._turn_detect_timer.timeout.connect(self._check_page_turn)

        # Interval Scan Timer
        self._interval_timer = QTimer(self)
        self._interval_timer.timeout.connect(self.trigger_capture)

        self._setup_ui()
        self._bind_signals()
        self._setup_shortcuts()
        self._apply_permissions()

        # USB Press-and-Scan Button / Foot Pedal & CZUR Hardware Action Listener
        self.usb_button_manager = USBButtonManager(self)
        self.usb_button_manager.scan_triggered.connect(self._on_usb_button_triggered)
        self._dll_action_signal.connect(self.usb_button_manager.handle_czur_event)
        if self.dll_bridge.is_loaded:
            self.dll_bridge.register_action_event_callback(
                lambda payload: self._dll_action_signal.emit(payload)
            )
        self.usb_button_manager.start()

        # Start SDK client and initial probe
        self.sdk_client.start()

        # Periodic Ping & Heartbeat
        self._ping_timer = QTimer(self)
        self._ping_timer.setInterval(3000)
        self._ping_timer.timeout.connect(self.sdk_client.ping)
        self._ping_timer.start()


        # Also probe native DLL devices
        QTimer.singleShot(1000, self._probe_devices)

        # Scanning Machine Auto-Registration & Heartbeat
        self.machine_info = machine_service.register_on_startup()
        self._machine_heartbeat_timer = QTimer(self)
        self._machine_heartbeat_timer.setInterval(60000)  # Heartbeat every 60s
        self._machine_heartbeat_timer.timeout.connect(machine_service.send_heartbeat)
        self._machine_heartbeat_timer.start()

        # Automatic Duplex Database Sync Daemon (Auto-syncs changes in background)
        try:
            from database.sync_service import get_sync_service
            self.sync_service = get_sync_service()
            self.sync_service.add_sync_listener(self._on_auto_sync_completed)
            self.sync_service.start_auto_sync()
        except Exception as e_sync:
            logger.warning(f"Could not start auto-sync daemon: {e_sync}")

    def _setup_ui(self):
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # -------------------------------------------------------------
        # TOP HEADER BAR (Clean & Organized)
        # -------------------------------------------------------------
        header_bar = QHBoxLayout()
        header_bar.setSpacing(8)

        # Brand Logo & App Title (Clean standalone container)
        brand_box = QHBoxLayout()
        brand_box.setSpacing(6)
        brand_icon = QLabel("🛡️")
        brand_icon.setStyleSheet("font-size: 18px;")
        brand_lbl = QLabel("<b>OSM</b> Scanner Studio")
        brand_lbl.setObjectName("brandTitle")
        brand_lbl.setStyleSheet("font-size: 14px; font-weight: bold;")
        brand_box.addWidget(brand_icon)
        brand_box.addWidget(brand_lbl)
        header_bar.addLayout(brand_box)
        header_bar.addSpacing(2)

        # Single, Clean Sidebar Toggle Button in Top Header
        self.btn_sidebar_toggle = QPushButton()
        self.btn_sidebar_toggle.setObjectName("sidebarToggleBtn")
        self.btn_sidebar_toggle.setIcon(_make_svg_icon(SVG_SIDEBAR_TOGGLE_RIGHT, size=20))
        self.btn_sidebar_toggle.setIconSize(QSize(20, 20))
        self.btn_sidebar_toggle.setFixedSize(36, 36)
        self.btn_sidebar_toggle.setToolTip("Expand Control Sidebar (Ctrl+B)")
        self.btn_sidebar_toggle.clicked.connect(self._toggle_sidebar)
        header_bar.addWidget(self.btn_sidebar_toggle)
        header_bar.addSpacing(4)

        # App Status Indicator Pill
        status_pill = QFrame()
        status_pill.setObjectName("statusPill")
        pill_layout = QHBoxLayout(status_pill)
        pill_layout.setContentsMargins(8, 3, 10, 3)
        pill_layout.setSpacing(6)

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #eab308; font-size: 14px;")
        pill_layout.addWidget(self.status_dot)

        self.conn_label = QLabel("Connecting...")
        self.conn_label.setObjectName("subtleLabel")
        self.conn_label.setStyleSheet("font-size: 11px; font-weight: 600;")
        pill_layout.addWidget(self.conn_label)

        header_bar.addWidget(status_pill)
        header_bar.addSpacing(6)

        # Device Selector Group
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(200)
        self.device_combo.setMaximumWidth(280)
        self.device_combo.addItem("Scanning for CZUR devices...", None)
        self.device_combo.currentIndexChanged.connect(self._on_device_selection_changed)
        header_bar.addWidget(self.device_combo)

        self.btn_refresh_dev = QPushButton()
        self.btn_refresh_dev.setIcon(_make_svg_icon(SVG_REFRESH_ICON, size=18))
        self.btn_refresh_dev.setIconSize(QSize(18, 18))
        self.btn_refresh_dev.setFixedSize(36, 36)
        self.btn_refresh_dev.setToolTip("Refresh Connected Devices")
        self.btn_refresh_dev.clicked.connect(self._probe_devices)
        header_bar.addWidget(self.btn_refresh_dev)

        self.btn_toggle_device = QPushButton("Open Camera")
        self.btn_toggle_device.setFixedHeight(36)
        self.btn_toggle_device.clicked.connect(self._toggle_device_connection)
        header_bar.addWidget(self.btn_toggle_device)

        header_bar.addStretch()

        # Orientation Selector (Prominent option before Scan)
        self.lbl_orient_hdr = QLabel("Orientation:")
        self.lbl_orient_hdr.setStyleSheet("color: #94a3b8; font-weight: 600; font-size: 11px;")
        header_bar.addWidget(self.lbl_orient_hdr)

        self.combo_orientation_header = QComboBox()
        self.combo_orientation_header.addItem("📱 Portrait", "portrait")
        self.combo_orientation_header.addItem("💻 Landscape", "landscape")
        self.combo_orientation_header.addItem("🔄 Auto", "auto")
        self.combo_orientation_header.setFixedHeight(36)
        self.combo_orientation_header.setMinimumWidth(125)
        self.combo_orientation_header.setToolTip("Target document scan orientation: Portrait (Vertical) or Landscape (Horizontal)")
        idx_hdr = self.combo_orientation_header.findData(self.scan_orientation)
        if idx_hdr != -1:
            self.combo_orientation_header.setCurrentIndex(idx_hdr)
        self.combo_orientation_header.currentIndexChanged.connect(self._on_orientation_changed)
        header_bar.addWidget(self.combo_orientation_header)

        # Quick Preview Rotation Tool
        self.btn_rotate_preview = QPushButton("⟳ Rotate")
        self.btn_rotate_preview.setFixedHeight(36)
        self.btn_rotate_preview.setToolTip("Rotate live camera preview by 90° clockwise")
        self.btn_rotate_preview.clicked.connect(lambda: self.camera_view.rotate_view(90))
        header_bar.addWidget(self.btn_rotate_preview)

        header_bar.addSpacing(6)

        # Capture Button (Prominent CTA, automatically shown on camera tab)
        self.btn_scan = QPushButton("📸 SCAN (Space)")
        self.btn_scan.setObjectName("primaryButton")
        self.btn_scan.setMinimumWidth(160)
        self.btn_scan.setFixedHeight(38)
        self.btn_scan.clicked.connect(self.trigger_capture)
        header_bar.addWidget(self.btn_scan)

        header_bar.addSpacing(6)

        # Settings Button with SVG Icon
        self.btn_settings = QPushButton()
        self.btn_settings.setIcon(_make_svg_icon(SVG_SETTINGS_ICON, size=18))
        self.btn_settings.setIconSize(QSize(18, 18))
        self.btn_settings.setFixedSize(36, 36)
        self.btn_settings.setToolTip("Scanner & System Settings")
        self.btn_settings.clicked.connect(self._open_settings)
        header_bar.addWidget(self.btn_settings)

        # Database Sync & Connection Button (Admin Level)
        self.btn_db_sync = QPushButton()
        self.btn_db_sync.setIcon(_make_svg_icon(SVG_DB_SYNC_ICON, size=18))
        self.btn_db_sync.setIconSize(QSize(18, 18))
        self.btn_db_sync.setFixedSize(36, 36)
        self.btn_db_sync.setToolTip("Database Synchronization & Connection (Admin)")
        self.btn_db_sync.clicked.connect(self._open_database_sync)
        header_bar.addWidget(self.btn_db_sync)

        header_bar.addSpacing(4)

        # User Profile Pill Button
        self.btn_user_profile = QPushButton(f"{auth_manager.get_role_badge()} {auth_manager.get_display_name()}")
        self.btn_user_profile.setObjectName("accentButton")
        self.btn_user_profile.setFixedHeight(36)
        self.btn_user_profile.setToolTip("Click to view user profile, permissions & accounts")
        self.btn_user_profile.clicked.connect(self._open_user_menu)
        header_bar.addWidget(self.btn_user_profile)

        main_layout.addLayout(header_bar)

        # -------------------------------------------------------------
        # BODY: Splitter with Left Sidebar + Central Views
        # -------------------------------------------------------------
        self.body_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.body_splitter.setChildrenCollapsible(False)

        # Left Control Sidebar (Modern Dropdown & Collapsible Sections)
        self.sidebar_scroll = QScrollArea()
        self.sidebar_scroll.setObjectName("sidebarScrollArea")
        self.sidebar_scroll.setWidgetResizable(True)
        self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sidebar_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.sidebar_scroll.setFixedWidth(310)

        sidebar = QWidget()
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(6, 6, 6, 8)
        sidebar_layout.setSpacing(8)

        # ---------------------------------------------------------
        # Section 1: Capture Mode & Image Processing
        # ---------------------------------------------------------
        sec_mode = CollapsibleSection("⚙️ Mode & Image Processing", parent=sidebar, is_expanded=True)
        
        lbl_mode = QLabel("Scan Mode:")
        lbl_mode.setStyleSheet("font-weight: 600; font-size: 11px; color: #94a3b8;")
        self.combo_scan_mode = QComboBox()
        self.combo_scan_mode.addItem("📄 Single Page (Flat)", "single")
        self.combo_scan_mode.addItem("📖 Facing Pages (Book)", "book")
        self.combo_scan_mode.currentIndexChanged.connect(self._on_scan_mode_changed)
        sec_mode.addWidget(lbl_mode)
        sec_mode.addWidget(self.combo_scan_mode)

        lbl_orient_side = QLabel("Page Orientation:")
        lbl_orient_side.setStyleSheet("font-weight: 600; font-size: 11px; color: #94a3b8;")
        self.combo_orientation_sidebar = QComboBox()
        self.combo_orientation_sidebar.addItem("📱 Portrait (Vertical)", "portrait")
        self.combo_orientation_sidebar.addItem("💻 Landscape (Horizontal)", "landscape")
        self.combo_orientation_sidebar.addItem("🔄 Auto / Sensor Default", "auto")
        idx_side = self.combo_orientation_sidebar.findData(self.scan_orientation)
        if idx_side != -1:
            self.combo_orientation_sidebar.setCurrentIndex(idx_side)
        self.combo_orientation_sidebar.currentIndexChanged.connect(self._on_orientation_changed)
        sec_mode.addWidget(lbl_orient_side)
        sec_mode.addWidget(self.combo_orientation_sidebar)

        lbl_color = QLabel("Output Color Filter:")
        lbl_color.setStyleSheet("font-weight: 600; font-size: 11px; color: #94a3b8;")
        self.sidebar_color_combo = QComboBox()
        self.sidebar_color_combo.addItem("🎨 Original Colors (Raw Feed)", ColorMode.ORIGINAL)
        self.sidebar_color_combo.addItem("✨ Color Enhanced (Scanner Quality)", ColorMode.COLOR_ENHANCED)
        self.sidebar_color_combo.addItem("📄 Document B&W", ColorMode.DOCUMENT_BW)
        self.sidebar_color_combo.addItem("🌓 Grayscale", ColorMode.GRAYSCALE)
        self.sidebar_color_combo.addItem("🔴 Stamp Preserve", ColorMode.STAMP_PRESERVE)
        idx_color = self.sidebar_color_combo.findData(self.default_color_mode)
        if idx_color != -1:
            self.sidebar_color_combo.setCurrentIndex(idx_color)
        else:
            self.sidebar_color_combo.setCurrentIndex(0)
        self.sidebar_color_combo.currentIndexChanged.connect(self._on_sidebar_color_changed)
        sec_mode.addWidget(lbl_color)
        sec_mode.addWidget(self.sidebar_color_combo)

        lbl_enh = QLabel("AI Enhancement Preset:")
        lbl_enh.setStyleSheet("font-weight: 600; font-size: 11px; color: #94a3b8;")
        self.combo_enh_preset = QComboBox()
        self.combo_enh_preset.addItem("🚫 Raw Feed (No Corrections)", "raw")
        self.combo_enh_preset.addItem("✨ Auto (Deskew & Clean Scan)", "auto")
        self.combo_enh_preset.addItem("📖 Book (Flatten & Erase)", "book")
        self.combo_enh_preset.addItem("📄 Clean Document (B&W)", "clean_bw")
        self.combo_enh_preset.addItem("🛠 Custom Filters...", "custom")
        idx_enh = self.combo_enh_preset.findData(self.default_enh_preset)
        if idx_enh != -1:
            self.combo_enh_preset.setCurrentIndex(idx_enh)
        else:
            self.combo_enh_preset.setCurrentIndex(0)
        self.combo_enh_preset.currentIndexChanged.connect(self._on_enh_preset_changed)
        sec_mode.addWidget(lbl_enh)
        sec_mode.addWidget(self.combo_enh_preset)

        # Expandable Fine-Tuning Drawer for Checkboxes
        self.btn_toggle_adv = QPushButton("▾ Fine-Tune AI Filters")
        self.btn_toggle_adv.setObjectName("advOptionsBtn")
        self.btn_toggle_adv.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_adv.clicked.connect(self._toggle_adv_enh_drawer)
        sec_mode.addWidget(self.btn_toggle_adv)

        self.adv_drawer = QWidget()
        adv_layout = QVBoxLayout(self.adv_drawer)
        adv_layout.setContentsMargins(4, 4, 4, 4)
        adv_layout.setSpacing(4)
        
        # Checkboxes default to False when preset is "raw"
        is_raw_default = (self.default_enh_preset == "raw")
        self.chk_finger_removal = QCheckBox("Finger / Thumb Cot Erase")
        self.chk_finger_removal.setChecked(not is_raw_default)
        self.chk_auto_deskew = QCheckBox("Auto Deskew & Alignment")
        self.chk_auto_deskew.setChecked(not is_raw_default)
        self.chk_auto_rotate_template = QCheckBox("Auto-Rotate by Template")
        self.chk_auto_rotate_template.setChecked(self.auto_rotate_template)
        self.chk_auto_rotate_template.setToolTip("Automatically rotates page upright based on template Barcode & Page Number positions")
        self.chk_auto_rotate_template.toggled.connect(self._on_auto_rotate_toggled)
        self.chk_block_low_light = QCheckBox("Block Capture in Low Light")
        self.chk_block_low_light.setChecked(self.block_low_light)
        self.chk_block_low_light.setToolTip("Blocks camera and foot pedal capture when lighting is insufficient")
        self.chk_block_low_light.toggled.connect(self._on_block_low_light_toggled)
        self.chk_auto_crop = QCheckBox("Auto Edge Crop")
        self.chk_auto_crop.setChecked(not is_raw_default)
        self.chk_flatten = QCheckBox("Book Curve Flattening")
        self.chk_flatten.setChecked(False)

        adv_layout.addWidget(self.chk_finger_removal)
        adv_layout.addWidget(self.chk_auto_deskew)
        adv_layout.addWidget(self.chk_auto_rotate_template)
        adv_layout.addWidget(self.chk_block_low_light)
        adv_layout.addWidget(self.chk_auto_crop)
        adv_layout.addWidget(self.chk_flatten)
        self.adv_drawer.setVisible(False)
        sec_mode.addWidget(self.adv_drawer)

        sidebar_layout.addWidget(sec_mode)

        # ---------------------------------------------------------
        # Section 1b: Resolution, Quality & Brightness Controls
        # ---------------------------------------------------------
        sec_quality = CollapsibleSection("🎯 Resolution, Quality & Brightness", parent=sidebar, is_expanded=True)

        lbl_dpi = QLabel("Scan & PDF Resolution (DPI):")
        lbl_dpi.setObjectName("sidebarFieldLabel")
        self.sidebar_combo_dpi = QComboBox()
        self.sidebar_combo_dpi.addItem("150 DPI (Draft / Fast)", 150)
        self.sidebar_combo_dpi.addItem("200 DPI (Compact Document)", 200)
        self.sidebar_combo_dpi.addItem("300 DPI (Standard Exam / OCR)", 300)
        self.sidebar_combo_dpi.addItem("400 DPI (High Detail)", 400)
        self.sidebar_combo_dpi.addItem("600 DPI (Ultra Archival)", 600)
        idx_dpi = self.sidebar_combo_dpi.findData(self.scan_dpi)
        if idx_dpi != -1:
            self.sidebar_combo_dpi.setCurrentIndex(idx_dpi)
        else:
            self.sidebar_combo_dpi.setCurrentIndex(2)
        self.sidebar_combo_dpi.currentIndexChanged.connect(self._on_dpi_changed)
        sec_quality.addWidget(lbl_dpi)
        sec_quality.addWidget(self.sidebar_combo_dpi)

        # Quality Control: Header Row (Title + Badge) + Full-Width Slider
        h_qual_hdr = QHBoxLayout()
        h_qual_hdr.setContentsMargins(0, 4, 0, 0)
        lbl_qual = QLabel("Compression Quality:")
        lbl_qual.setObjectName("sidebarFieldLabel")
        self.sidebar_lbl_quality = QLabel(f"{self.image_quality}%")
        self.sidebar_lbl_quality.setObjectName("sidebarValueBadge")
        self.sidebar_lbl_quality.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_qual_hdr.addWidget(lbl_qual)
        h_qual_hdr.addStretch()
        h_qual_hdr.addWidget(self.sidebar_lbl_quality)

        self.sidebar_slider_quality = QSlider(Qt.Orientation.Horizontal)
        self.sidebar_slider_quality.setRange(50, 100)
        self.sidebar_slider_quality.setValue(self.image_quality)
        self.sidebar_slider_quality.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.sidebar_slider_quality.setTickInterval(10)
        self.sidebar_slider_quality.valueChanged.connect(self._on_quality_changed)
        sec_quality.addLayout(h_qual_hdr)
        sec_quality.addWidget(self.sidebar_slider_quality)

        # Brightness Control: Header Row (Title + Badge + Reset Button) + Full-Width Slider
        h_bright_hdr = QHBoxLayout()
        h_bright_hdr.setContentsMargins(0, 4, 0, 0)
        h_bright_hdr.setSpacing(6)
        lbl_bright = QLabel("Brightness Compensation:")
        lbl_bright.setObjectName("sidebarFieldLabel")
        bright_txt = f"{self.image_brightness:+d}" if self.image_brightness != 0 else "0"
        self.sidebar_lbl_brightness = QLabel(bright_txt)
        self.sidebar_lbl_brightness.setObjectName("sidebarValueBadge")
        self.sidebar_lbl_brightness.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.sidebar_btn_reset_bright = QPushButton()
        self.sidebar_btn_reset_bright.setObjectName("miniResetBtn")
        self.sidebar_btn_reset_bright.setIcon(_make_svg_icon(SVG_REFRESH_ICON, size=13))
        self.sidebar_btn_reset_bright.setIconSize(QSize(13, 13))
        self.sidebar_btn_reset_bright.setFixedSize(22, 22)
        self.sidebar_btn_reset_bright.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_btn_reset_bright.setToolTip("Reset brightness compensation to 0")
        self.sidebar_btn_reset_bright.clicked.connect(self.reset_brightness)

        h_bright_hdr.addWidget(lbl_bright)
        h_bright_hdr.addStretch()
        h_bright_hdr.addWidget(self.sidebar_lbl_brightness)
        h_bright_hdr.addWidget(self.sidebar_btn_reset_bright)

        self.sidebar_slider_brightness = QSlider(Qt.Orientation.Horizontal)
        self.sidebar_slider_brightness.setRange(-100, 100)
        self.sidebar_slider_brightness.setValue(self.image_brightness)
        self.sidebar_slider_brightness.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.sidebar_slider_brightness.setTickInterval(25)
        self.sidebar_slider_brightness.valueChanged.connect(self._on_brightness_changed)

        sec_quality.addLayout(h_bright_hdr)
        sec_quality.addWidget(self.sidebar_slider_brightness)

        sidebar_layout.addWidget(sec_quality)

        # ---------------------------------------------------------
        # Section 2: Automation Trigger
        # ---------------------------------------------------------
        sec_trigger = CollapsibleSection("⚡ Automation Triggers", parent=sidebar, is_expanded=True)
        lbl_trig = QLabel("Scan Trigger Method:")
        lbl_trig.setStyleSheet("font-weight: 600; font-size: 11px; color: #94a3b8;")
        self.combo_trigger_mode = QComboBox()
        self.combo_trigger_mode.addItem("🔘 Manual (Pedal / Key / Click)", "manual")
        self.combo_trigger_mode.addItem("⚡ Auto Page-Turn Trigger", "auto_turn")
        self.combo_trigger_mode.currentIndexChanged.connect(self._on_trigger_mode_changed)
        sec_trigger.addWidget(lbl_trig)
        sec_trigger.addWidget(self.combo_trigger_mode)

        self.chk_auto_turn = QCheckBox("Auto Page-Turn Trigger")
        self.chk_auto_turn.setVisible(False)
        self.chk_auto_turn.toggled.connect(self._on_auto_turn_toggled)
        sec_trigger.addWidget(self.chk_auto_turn)

        sidebar_layout.addWidget(sec_trigger)

        # ---------------------------------------------------------
        # Section 3: Scan Storage Folder
        # ---------------------------------------------------------
        sec_storage = CollapsibleSection("📁 Scan Save Location", parent=sidebar, is_expanded=True)
        self.txt_save_folder = QLineEdit(self.doc_manager.workspace_dir)
        self.txt_save_folder.setReadOnly(True)
        self.txt_save_folder.setToolTip(self.doc_manager.workspace_dir)
        sec_storage.addWidget(self.txt_save_folder)

        btn_storage_row = QHBoxLayout()
        btn_storage_row.setSpacing(6)
        self.btn_change_storage = QPushButton("📁 Change")
        self.btn_change_storage.setObjectName("infoButton")
        self.btn_change_storage.setToolTip("Select custom folder to save scanned images")
        self.btn_change_storage.clicked.connect(self._choose_scan_save_folder)

        self.btn_open_storage = QPushButton("📂 Open")
        self.btn_open_storage.setToolTip("Open current scan storage folder in File Explorer")
        self.btn_open_storage.clicked.connect(self._open_scan_save_folder)

        btn_storage_row.addWidget(self.btn_change_storage, 1)
        btn_storage_row.addWidget(self.btn_open_storage, 1)
        sec_storage.addLayout(btn_storage_row)

        sidebar_layout.addWidget(sec_storage)

        # ---------------------------------------------------------
        # Section 4: Quick Export (Dropdown + Action Button)
        # ---------------------------------------------------------
        sec_export = CollapsibleSection("🚀 Quick Export", parent=sidebar, is_expanded=True)
        lbl_exp = QLabel("Export Format:")
        lbl_exp.setStyleSheet("font-weight: 600; font-size: 11px; color: #94a3b8;")
        self.combo_export_format = QComboBox()
        self.combo_export_format.addItem("📑 Multi-Page PDF", "pdf")
        self.combo_export_format.addItem("🔍 Searchable PDF (OCR)", "ocr_pdf")
        self.combo_export_format.addItem("📝 Microsoft Word (.docx)", "docx")
        self.combo_export_format.addItem("🖼 Scanned Images (Folder)", "images")
        sec_export.addWidget(lbl_exp)
        sec_export.addWidget(self.combo_export_format)

        self.btn_do_export = QPushButton("🚀 Export Document")
        self.btn_do_export.setObjectName("exportActionBtn")
        self.btn_do_export.clicked.connect(self._execute_quick_export)
        sec_export.addWidget(self.btn_do_export)

        # Hidden buttons kept for backward-compatibility & permissions
        self.btn_exp_pdf = QPushButton()
        self.btn_exp_pdf.setVisible(False)
        self.btn_exp_pdf.clicked.connect(self._export_pdf)
        self.btn_exp_ocr_pdf = QPushButton()
        self.btn_exp_ocr_pdf.setVisible(False)
        self.btn_exp_ocr_pdf.clicked.connect(self._export_searchable_pdf)
        self.btn_exp_docx = QPushButton()
        self.btn_exp_docx.setVisible(False)
        self.btn_exp_docx.clicked.connect(self._export_docx)
        self.btn_exp_imgs = QPushButton()
        self.btn_exp_imgs.setVisible(False)
        self.btn_exp_imgs.clicked.connect(self._export_images)

        sidebar_layout.addWidget(sec_export)
        sidebar_layout.addStretch()

        self.sidebar_scroll.setWidget(sidebar)
        self.body_splitter.addWidget(self.sidebar_scroll)

        # -------------------------------------------------------------
        # -------------------------------------------------------------
        # Central Main Tabs (Preview / Gallery / OCR / Console)
        # -------------------------------------------------------------
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._on_main_tab_changed)

        # Tab Page Components (Dynamically populated based on granted permissions)
        # Camera Tab with Project Scan & On-The-Go PDF Banner
        self.camera_tab_wrapper = QWidget()
        cam_tab_layout = QVBoxLayout(self.camera_tab_wrapper)
        cam_tab_layout.setContentsMargins(6, 6, 6, 6)
        cam_tab_layout.setSpacing(6)

        self.project_scan_banner = QFrame()
        self.project_scan_banner.setObjectName("projectScanBanner")
        self._setup_project_scan_banner()
        cam_tab_layout.addWidget(self.project_scan_banner)

        self.camera_view = CameraPreviewWidget()
        self.camera_view.set_orientation(self.scan_orientation)
        self.camera_view.set_brightness_adjustment(self.image_brightness)
        cam_tab_layout.addWidget(self.camera_view, 1)

        self.gallery_view = GalleryReviewWidget(self.doc_manager)
        self.gallery_view.ocr_requested.connect(self._open_ocr_for_page)
        self.gallery_view.export_requested.connect(self._export_pdf)
        self.ocr_view = OCRInspectorWidget(self.doc_manager)
        self.osm_view = OSMScannerView(self.doc_manager, parent=self)
        self.rpc_view = RPCConsoleWidget(self.sdk_client)

        self.body_splitter.addWidget(self.tabs)
        self.body_splitter.setStretchFactor(0, 0)
        self.body_splitter.setStretchFactor(1, 1)
        self.body_splitter.setSizes([330, 870])

        main_layout.addWidget(self.body_splitter)

        # Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready. CZUR SDK Daemon probing on 127.0.0.1:17090...")

        # Machine Identity Permanent Widget
        self.lbl_machine_id = QLabel(f"🖥️ Machine: {machine_service.machine_name} [{machine_service.machine_id[:8]}...]")
        self.lbl_machine_id.setStyleSheet("color: #64748b; font-size: 11px; padding-right: 8px;")
        self.lbl_machine_id.setToolTip(
            f"Machine ID: {machine_service.machine_id}\n"
            f"Host: {machine_service.machine_name}\n"
            f"IP: {machine_service.ip_address}\n"
            f"Persisted uniquely for this installation"
        )
        self.status_bar.addPermanentWidget(self.lbl_machine_id)

    def _bind_signals(self):
        self.sdk_client.connected.connect(self._on_sdk_connected)
        self.sdk_client.devices_updated.connect(self._on_devices_updated)
        self.sdk_client.frame_received.connect(self._on_frame_received)
        self.sdk_client.ping_updated.connect(self._on_ping_updated)
        self.sdk_client.hardware_button_pressed.connect(self._on_hardware_button_pressed)
        self.sdk_client.capture_completed.connect(self._on_capture_completed)
        self.sdk_client.error_occurred.connect(self._on_error)

        # OSM Scanner View Live Session Signals
        if hasattr(self, "osm_view") and self.osm_view:
            self.osm_view.live_session_started.connect(self._on_osm_session_started)
            self.osm_view.live_session_stopped.connect(self._on_osm_session_stopped)
            self.osm_view.live_session_page_added.connect(self._on_osm_page_added)
            self.osm_view.live_session_page_analyzed.connect(self._on_osm_page_analyzed)
            self.osm_view.live_session_finalized.connect(self._on_osm_session_finalized)
            if hasattr(self.osm_view, "combo_project_select"):
                self.osm_view.combo_project_select.currentIndexChanged.connect(lambda _idx: self._sync_banner_projects())
            self._sync_banner_projects()

    def _setup_project_scan_banner(self):
        """Constructs the Project Scanning & PDF On-The-Go control banner in Camera View."""
        banner_layout = QHBoxLayout(self.project_scan_banner)
        banner_layout.setContentsMargins(12, 6, 12, 6)
        banner_layout.setSpacing(10)

        # Status indicator dot
        self.lbl_banner_dot = QLabel("●")
        self.lbl_banner_dot.setStyleSheet("color: #38bdf8; font-size: 14px; background: transparent;")
        banner_layout.addWidget(self.lbl_banner_dot)

        # Info text column
        info_col = QVBoxLayout()
        info_col.setSpacing(1)
        self.lbl_banner_title = QLabel("Mode: 📄 Standard Scanning (Scan first, then generate PDF)")
        self.lbl_banner_title.setStyleSheet("font-weight: 600; font-size: 12px; color: #f1f5f9; background: transparent;")
        self.lbl_banner_detail = QLabel("Pages are scanned into the gallery. Export PDF anytime from gallery or sidebar.")
        self.lbl_banner_detail.setStyleSheet("font-size: 11px; color: #94a3b8; background: transparent;")
        info_col.addWidget(self.lbl_banner_title)
        info_col.addWidget(self.lbl_banner_detail)
        banner_layout.addLayout(info_col, 1)

        # Quick Project Selector right in Camera Preview banner
        lbl_banner_proj = QLabel("Project:")
        lbl_banner_proj.setStyleSheet("font-weight: 600; font-size: 12px; color: #cbd5e1; background: transparent;")
        banner_layout.addWidget(lbl_banner_proj)

        self.combo_banner_project = QComboBox()
        self.combo_banner_project.setMinimumWidth(190)
        self.combo_banner_project.setToolTip("Select the project you want to work on")
        self.combo_banner_project.currentIndexChanged.connect(self._on_banner_project_changed)
        banner_layout.addWidget(self.combo_banner_project)

        if hasattr(self, "osm_view") and hasattr(self.osm_view, "combo_project_select"):
            self.osm_view.combo_project_select.currentIndexChanged.connect(lambda _idx: self._sync_banner_projects())

        # Standard Mode Action Button
        self.btn_banner_config_project = QPushButton("⚡ Configure Project & Scan On-The-Go")
        self.btn_banner_config_project.setObjectName("infoButton")
        self.btn_banner_config_project.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_config_project.clicked.connect(self._on_banner_configure_or_start_project)
        banner_layout.addWidget(self.btn_banner_config_project)

        # Sequence OCR ON / OFF Toggle Button (always visible for instant 1-click toggle)
        self.btn_banner_toggle_ocr = QPushButton("🔍 Sequence OCR: ON")
        self.btn_banner_toggle_ocr.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_toggle_ocr.setToolTip("Click to toggle Page Number Sequence OCR validation ON or OFF anytime")
        self.btn_banner_toggle_ocr.clicked.connect(self._on_banner_toggle_ocr_clicked)
        self._update_ocr_toggle_ui(True)
        banner_layout.addWidget(self.btn_banner_toggle_ocr)

        # Active Session Action Buttons (initially hidden)
        self.btn_banner_correct = QPushButton("✏ Correct Page")
        self.btn_banner_correct.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_correct.setStyleSheet("""
            QPushButton {
                background-color: #991b1b;
                color: #fecaca;
                font-weight: bold;
                font-size: 12px;
                padding: 4px 12px;
                border: 1px solid #ef4444;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #b91c1c;
                color: white;
            }
        """)
        self.btn_banner_correct.setVisible(False)
        self.btn_banner_correct.clicked.connect(self._on_banner_correct_clicked)
        banner_layout.addWidget(self.btn_banner_correct)

        self.btn_banner_finalize = QPushButton("📑 Finalize & Save PDF")
        self.btn_banner_finalize.setObjectName("accentButton")
        self.btn_banner_finalize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_finalize.clicked.connect(lambda: self.osm_view._compile_live_booklet())
        self.btn_banner_finalize.setVisible(False)
        banner_layout.addWidget(self.btn_banner_finalize)

        self.btn_banner_view_table = QPushButton("📊 Live Table")
        self.btn_banner_view_table.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_view_table.clicked.connect(self._on_banner_view_table)
        self.btn_banner_view_table.setVisible(False)
        banner_layout.addWidget(self.btn_banner_view_table)

        self.btn_banner_stop_session = QPushButton("⏹ Stop Session")
        self.btn_banner_stop_session.setObjectName("dangerButton")
        self.btn_banner_stop_session.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_stop_session.clicked.connect(lambda: self.osm_view._stop_live_scan_session())
        self.btn_banner_stop_session.setVisible(False)
        banner_layout.addWidget(self.btn_banner_stop_session)

        self._sync_banner_projects()
        self._update_banner_ui_standard()

    def _sync_banner_projects(self):
        """Syncs the Camera View project selector with OSMScannerView's project list."""
        if not hasattr(self, "combo_banner_project") or not hasattr(self, "osm_view"):
            return
        src_combo = getattr(self.osm_view, "combo_project_select", None)
        if src_combo is None:
            return
        self.combo_banner_project.blockSignals(True)
        self.combo_banner_project.clear()
        for i in range(src_combo.count()):
            self.combo_banner_project.addItem(src_combo.itemText(i), src_combo.itemData(i))
        curr_data = src_combo.currentData()
        if curr_data is not None:
            idx = self.combo_banner_project.findData(curr_data)
            if idx != -1:
                self.combo_banner_project.setCurrentIndex(idx)
        elif src_combo.currentIndex() >= 0:
            self.combo_banner_project.setCurrentIndex(src_combo.currentIndex())
        self.combo_banner_project.blockSignals(False)

    def _on_banner_project_changed(self, index: int):
        """Propagates project selection from Camera View banner to OSMScannerView."""
        if index < 0 or not hasattr(self, "osm_view"):
            return
        src_combo = getattr(self.osm_view, "combo_project_select", None)
        if src_combo is None:
            return
        proj_id = self.combo_banner_project.itemData(index)
        idx = src_combo.findData(proj_id) if proj_id is not None else index
        if idx != -1 and src_combo.currentIndex() != idx:
            src_combo.setCurrentIndex(idx)
        self.status_bar.showMessage(f"Selected project: {self.combo_banner_project.currentText()}", 3000)

    def _update_ocr_toggle_ui(self, is_enabled: bool):
        """Updates the banner Sequence OCR toggle button styling and text."""
        if not hasattr(self, "btn_banner_toggle_ocr"):
            return
        if is_enabled:
            self.btn_banner_toggle_ocr.setText("🔍 Sequence OCR: ON")
            self.btn_banner_toggle_ocr.setToolTip("Sequence OCR is ON (validating page numbers on every scan). Click to turn OFF.")
            self.btn_banner_toggle_ocr.setStyleSheet("""
                QPushButton {
                    background-color: #14532d;
                    color: #86efac;
                    font-weight: bold;
                    font-size: 11px;
                    padding: 4px 11px;
                    border: 1.5px solid #22c55e;
                    border-radius: 4px;
                }
                QPushButton:hover {
                    background-color: #166534;
                    color: white;
                }
            """)
        else:
            self.btn_banner_toggle_ocr.setText("⚪ Sequence OCR: OFF")
            self.btn_banner_toggle_ocr.setToolTip("Sequence OCR is OFF (continuous fast scan without sequence checking). Click to turn ON.")
            self.btn_banner_toggle_ocr.setStyleSheet("""
                QPushButton {
                    background-color: #334155;
                    color: #cbd5e1;
                    font-weight: bold;
                    font-size: 11px;
                    padding: 4px 11px;
                    border: 1.5px solid #64748b;
                    border-radius: 4px;
                }
                QPushButton:hover {
                    background-color: #475569;
                    color: #f8fafc;
                }
            """)

    def _on_banner_toggle_ocr_clicked(self):
        """Toggles Sequence OCR validation ON or OFF with immediate visual feedback."""
        curr_state = True
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_ocr_val"):
            curr_state = self.osm_view.chk_enable_ocr_val.isChecked()
        new_state = not curr_state
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_ocr_val"):
            self.osm_view.chk_enable_ocr_val.setChecked(new_state)
        self._update_ocr_toggle_ui(new_state)
        msg = "🔍 Sequence OCR is now ON (Validating page numbers on every scan)" if new_state else "⚪ Sequence OCR is now OFF (Continuous fast scanning without sequence verification)"
        self.status_bar.showMessage(msg, 4500)

    def _update_banner_ui_standard(self):
        """Renders banner in standard scan mode (first scan, then generate PDF)."""
        self.project_scan_banner.setStyleSheet("""
            QFrame#projectScanBanner {
                background-color: #0f172a;
                border: 1px solid #334155;
                border-radius: 6px;
            }
        """)
        self.lbl_banner_dot.setStyleSheet("color: #38bdf8; font-size: 14px; background: transparent;")
        self.lbl_banner_title.setText("Mode: 📄 Standard Scanning (Scan first, then generate PDF)")
        self.lbl_banner_detail.setText("Pages are scanned into the gallery. Export PDF anytime from gallery or sidebar.")
        self.btn_banner_config_project.setVisible(True)
        if hasattr(self, "combo_banner_project"):
            self.combo_banner_project.setEnabled(True)
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_ocr_val"):
            self._update_ocr_toggle_ui(self.osm_view.chk_enable_ocr_val.isChecked())
        self.btn_banner_finalize.setVisible(False)
        self.btn_banner_correct.setVisible(False)
        self.btn_banner_view_table.setVisible(False)
        self.btn_banner_stop_session.setVisible(False)

    def _update_banner_ui_active(self, session_data: dict):
        """Renders banner in active project scan mode (create PDF on the go)."""
        proj_name = session_data.get("project_name", "Project")
        paper_name = session_data.get("paper_name", "")
        tot = session_data.get("total_pages", 32)
        pdf_fn = session_data.get("pdf_filename", "draft.pdf")

        self.project_scan_banner.setStyleSheet("""
            QFrame#projectScanBanner {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #052e16, stop:1 #14532d);
                border: 1.5px solid #16a34a;
                border-radius: 6px;
            }
        """)
        self.lbl_banner_dot.setStyleSheet("color: #22c55e; font-size: 14px; background: transparent;")
        paper_info = f" | Paper: {paper_name}" if paper_name else ""
        self.lbl_banner_title.setText(f"🟢 Project Scan Active: <b>{proj_name}</b>{paper_info}")
        scanned_cnt = len(getattr(self.osm_view, "live_booklet_images", []))
        self.lbl_banner_detail.setText(f"<b>PDF On-The-Go:</b> {scanned_cnt} / {tot} pages scanned  •  Draft: {pdf_fn}")

        self.btn_banner_config_project.setVisible(False)
        if hasattr(self, "combo_banner_project"):
            self._sync_banner_projects()
            self.combo_banner_project.setEnabled(False)
        self.btn_banner_finalize.setVisible(True)
        self.btn_banner_view_table.setVisible(True)
        self.btn_banner_stop_session.setVisible(True)
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_ocr_val"):
            self._update_ocr_toggle_ui(self.osm_view.chk_enable_ocr_val.isChecked())

        # Synchronize combo_scan_mode to match template layout (single vs facing spread)
        if hasattr(self, "combo_scan_mode") and hasattr(self, "osm_view"):
            tpl = self.osm_view._get_active_template_config() if hasattr(self.osm_view, "_get_active_template_config") else {}
            is_two = (tpl.get("pages_per_image") == 2 or tpl.get("page_layout") == "facing_spread" or tpl.get("auto_split_facing"))
            target_mode = "book" if is_two else "single"
            idx_m = self.combo_scan_mode.findData(target_mode)
            if idx_m >= 0 and self.combo_scan_mode.currentIndex() != idx_m:
                self.combo_scan_mode.blockSignals(True)
                self.combo_scan_mode.setCurrentIndex(idx_m)
                self.combo_scan_mode.blockSignals(False)

    def _on_banner_configure_or_start_project(self):
        """Triggered from banner: verifies configuration and starts on-the-go scanning session."""
        if not hasattr(self, "osm_view"):
            return
        is_valid, err_msg = self.osm_view.validate_active_configuration()
        if not is_valid:
            QMessageBox.information(
                self, "Project Configuration Required",
                f"⚙️ Please configure the project before starting on-the-go scanning:\n\n{err_msg}\n\nNavigating to Project Configuration now..."
            )
            self.tabs.setCurrentWidget(self.osm_view)
            self.osm_view.switch_to_page(self.osm_view.tab_config)
            if hasattr(self.osm_view, "project_stack"):
                self.osm_view.project_stack.setCurrentIndex(1)
        else:
            self.osm_view._start_live_scan_session()

    def _on_banner_view_table(self):
        """Switches to the OSM Live Booklet Scan table to view live page analysis."""
        if hasattr(self, "osm_view"):
            self.tabs.setCurrentWidget(self.osm_view)
            self.osm_view.switch_to_page(self.osm_view.tab_live)

    def _on_banner_correct_clicked(self):
        """Opens sequence correction dialog for the active sequence error."""
        if hasattr(self, "_last_sequence_error_data") and self._last_sequence_error_data:
            if hasattr(self, "osm_view"):
                self.osm_view.show_sequence_correction_dialog(self._last_sequence_error_data, parent=self)

    def _on_osm_session_started(self, data: dict):
        self._update_banner_ui_active(data)
        if hasattr(self, "tabs") and hasattr(self, "camera_tab_wrapper"):
            self.tabs.setCurrentWidget(self.camera_tab_wrapper)
        self.status_bar.showMessage(f"🟢 Project Scan Active: {data.get('project_name')} — Scan pages to build PDF on the go!", 5000)

    def _on_osm_session_stopped(self):
        if hasattr(self, "btn_banner_correct"):
            self.btn_banner_correct.setVisible(False)
        self._update_banner_ui_standard()
        self.status_bar.showMessage("Project scanning session stopped. Returned to standard scanning.", 4000)

    def _on_osm_page_added(self, data: dict):
        p_idx = data.get("page_idx", 1)
        tot = data.get("total_pages", 32)
        proj_name = getattr(self.osm_view, "combo_project_select", None)
        p_name = proj_name.currentText() if proj_name else "Project"
        ocr_on = getattr(self.osm_view, "chk_enable_ocr_val", None) and self.osm_view.chk_enable_ocr_val.isChecked()
        ocr_txt = "<i>Checking sequence...</i>" if ocr_on else "<span style='color: #94a3b8;'><b>Sequence OCR: OFF</b></span>"
        self.lbl_banner_detail.setText(f"<b>PDF On-The-Go:</b> {p_idx} / {tot} pages scanned  •  Page {p_idx} written to PDF  •  {ocr_txt}")
        self.status_bar.showMessage(f"🟢 Page {p_idx}/{tot} scanned & written to PDF on the go! {'Checking sequence...' if ocr_on else 'Sequence OCR: OFF'}")

    def _on_osm_page_analyzed(self, data: dict):
        scan_idx = data.get("scan_idx", 1)
        tot = data.get("total_exp", 32)
        det_page = data.get("det_page")
        exp_page = data.get("exp_page")
        status = data.get("status", "")
        is_seq_valid = data.get("is_seq_valid", True)
        seq_error_type = data.get("seq_error_type")
        is_skipped = data.get("is_skipped", False)

        if not is_seq_valid and seq_error_type in ("MISMATCH", "DUPLICATE", "JUMP", "OUT_OF_RANGE", "UNDETECTED"):
            self._last_sequence_error_data = data
            self.lbl_banner_detail.setText(
                f"<span style='color: #ef4444; font-weight: bold;'>⚠️ Page {scan_idx} Sequence Alert:</span> "
                f"<span style='color: #fca5a5;'>{status}</span>  •  Draft PDF On-The-Go Active"
            )
            self.status_bar.showMessage(f"⚠️ SEQUENCE WARNING on Page {scan_idx}: {status}", 9000)
            if hasattr(self, "btn_banner_correct"):
                self.btn_banner_correct.setVisible(True)
            try:
                import winsound
                winsound.Beep(850, 250)
            except Exception:
                pass

            # Automatic Popup with Image for Sequence Correction
            enable_corr = True
            if hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_manual_correction"):
                enable_corr = self.osm_view.chk_enable_manual_correction.isChecked()
            if enable_corr and hasattr(self, "osm_view"):
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(100, lambda d=data: self.osm_view.show_sequence_correction_dialog(d, parent=self))
        elif det_page is not None and is_seq_valid:
            if hasattr(self, "btn_banner_correct"):
                self.btn_banner_correct.setVisible(False)
            self.lbl_banner_detail.setText(
                f"<b>PDF On-The-Go:</b> {scan_idx} / {tot} pages scanned  •  "
                f"<span style='color: #4ade80; font-weight: 600;'>✔ Page {det_page} in sequence</span>"
            )
            self.status_bar.showMessage(f"✓ Scan {scan_idx} verified (Page {det_page} in sequence). Ready for next page.")
        elif is_skipped or "COVER_PAGE" in status:
            self.lbl_banner_detail.setText(
                f"<b>PDF On-The-Go:</b> {scan_idx} / {tot} pages scanned  •  "
                f"<span style='color: #38bdf8;'>Cover Page (Skipped per configuration)</span>"
            )

    def _on_osm_session_finalized(self, data: dict):
        if hasattr(self, "btn_banner_correct"):
            self.btn_banner_correct.setVisible(False)
        # Keep the On-The-Go PDF session open for the next booklet
        pdf_path = data.get("pdf_path", "")
        pdf_name = os.path.basename(pdf_path) if pdf_path else "booklet.pdf"
        tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") else {}
        tot = int(tpl.get("total_pages", 32))
        self.lbl_banner_detail.setText(
            f"<b>PDF On-The-Go:</b> 0 / {tot} pages scanned  •  Saved {pdf_name}  •  Ready for next booklet"
        )
        self.status_bar.showMessage(f"✅ Booklet finalized ({pdf_name})! On-The-Go session remains open for next booklet.", 6000)

    def _on_devices_updated(self, devices: List[Dict[str, Any]]):
        if devices and not (self.sdk_client.is_video_running or self.sdk_client._cv_running):
            self._probe_devices()

    def _setup_shortcuts(self):
        # Toggle Left Control Sidebar Shortcut (Ctrl+B)
        shortcut_side = QShortcut(QKeySequence("Ctrl+B"), self)
        shortcut_side.activated.connect(self._toggle_sidebar)

    def keyPressEvent(self, event):
        super().keyPressEvent(event)

    def _on_sdk_connected(self, connected: bool, message: str):
        if connected:
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")  # Green
            self.conn_label.setText("Online (SDK)")
            self.status_bar.showMessage("Connected to CZUR SDK Daemon. Hardware button ready.")
            self._probe_devices()
        else:
            # Resilient check: Do not mark Offline if USB camera is streaming or ready
            if self.sdk_client._cv_running or self.sdk_client.is_video_running:
                self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")
                self.conn_label.setText("Online")
            elif hasattr(self, "device_combo") and self.device_combo.count() > 0 and self.device_combo.currentData() is not None:
                self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")
                self.conn_label.setText("Ready (USB)")
            else:
                self.status_dot.setStyleSheet("color: #ef4444; font-size: 14px;")  # Red
                self.conn_label.setText("Offline")
                self.status_bar.showMessage(f"Device status: {message}")

    def _on_ping_updated(self, latency_ms: float):
        self.camera_view.set_latency(latency_ms)

    def _on_device_selection_changed(self, index: int):
        if index < 0:
            return
        # If camera is currently streaming, cleanly switch to the new device
        if self.sdk_client._cv_running or self.sdk_client.is_video_running:
            self.sdk_client.stop_cv_camera()
            self.sdk_client.stop_video_stream()
            QTimer.singleShot(250, self._auto_start_stream)

    def _probe_devices(self):
        # Prevent wiping combo box if camera is actively streaming or already probing
        if self._is_probing or self.sdk_client._cv_running or self.sdk_client.is_video_running:
            return
        self._is_probing = True
        try:
            self.device_combo.blockSignals(True)
            self.device_combo.clear()

            czur_cam_idx = None
            other_devices = []

            # 1. Fast DirectShow enumeration via pygrabber (avoids 60s DLL KsProperty hangs)
            dshow_names: List[str] = []
            if sys.platform == "win32":
                try:
                    from pygrabber.dshow_graph import FilterGraph
                    dshow_names = FilterGraph().get_input_devices()
                except Exception as e:
                    logger.debug(f"pygrabber device enum fallback: {e}")

            if dshow_names:
                for idx, name in enumerate(dshow_names):
                    uname = name.upper()
                    if any(k in uname for k in ("CZUR", "ET18", "ET16", "ET24", "AURA", "SHINE")):
                        if czur_cam_idx is None:
                            czur_cam_idx = idx
                    else:
                        other_devices.append((f"{name} (Camera {idx})", {"type": "direct_cv", "index": idx, "width": 1280, "height": 720}))
            elif cv2 is not None:
                # Fallback OpenCV index probe if pygrabber enumeration wasn't available
                detected_cams = []
                for idx in range(4):
                    try:
                        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
                        if cap.isOpened():
                            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 4000)
                            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 3000)
                            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                            detected_cams.append((idx, w, h))
                            cap.release()
                    except Exception:
                        pass
                for idx, w, h in detected_cams:
                    if w >= 3000 or h >= 2000:
                        czur_cam_idx = idx
                        break
                if czur_cam_idx is None and detected_cams:
                    czur_cam_idx = detected_cams[-1][0]
                for idx, w, h in detected_cams:
                    if idx != czur_cam_idx:
                        other_devices.append((f"Webcam / Auxiliary Camera (Index {idx} - {w}x{h})", {"type": "direct_cv", "index": idx, "width": 1280, "height": 720}))

            if czur_cam_idx is not None:
                dev_label = dshow_names[czur_cam_idx] if czur_cam_idx < len(dshow_names) else "CZUR Scanner"
                self.device_combo.addItem(
                    f"⭐ {dev_label} - Camera {czur_cam_idx} (1080p HD + Still Button)",
                    {"type": "direct_cv", "index": czur_cam_idx, "width": 1920, "height": 1080}
                )

            for text, data in other_devices:
                self.device_combo.addItem(text, data)

            self.device_combo.blockSignals(False)

            if self.device_combo.count() == 0:
                self.device_combo.addItem("No Camera Detected", None)
                self.status_dot.setStyleSheet("color: #ef4444; font-size: 14px;")
                self.conn_label.setText("Offline")
                self.status_bar.showMessage("No scanner or camera detected. Check USB connection.")
                return

            self.device_combo.setCurrentIndex(0)
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")
            self.conn_label.setText("Ready (USB)")
            self.status_bar.showMessage(f"CZUR Scanner detected on Camera {czur_cam_idx} (Ready)!")

            QTimer.singleShot(200, self._auto_start_stream)
        finally:
            self._is_probing = False

    def _auto_start_stream(self):
        if not (self.sdk_client.is_video_running or self.sdk_client._cv_running):
            self._toggle_device_connection()

    def _toggle_device_connection(self):
        data = self.device_combo.currentData()
        if not data:
            return

        if self.sdk_client.is_video_running or self.sdk_client._cv_running:
            self.sdk_client.stop_video_stream()
            self.sdk_client.stop_cv_camera()
            if self.sdk_client.opened_device_id:
                self.sdk_client.close_device()
            self.btn_toggle_device.setText("Open Camera")
            self.conn_label.setText("Ready (USB)")
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")
            self.status_bar.showMessage("Camera stream stopped.")
            return

        dev_type = data.get("type")
        if dev_type == "direct_cv":
            cam_idx = data.get("index", 1)
            w = data.get("width", 1920)
            h = data.get("height", 1080)
            self.sdk_client.start_cv_camera(cam_idx, width=w, height=h)
            self.btn_toggle_device.setText("Close Camera")
            self.conn_label.setText("Online")
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")
            self.status_bar.showMessage(f"Streaming from CZUR Scanner (Camera {cam_idx} @ {w}x{h})...")

        elif dev_type == "czur_dll":
            dev_id = data.get("id")
            cam_idx = data.get("cam_idx", 1)
            # Start stream on CZUR hardware camera
            self.sdk_client.start_cv_camera(cam_idx, width=1920, height=1080)
            self.sdk_client.opened_device_id = dev_id
            self.btn_toggle_device.setText("Close Camera")
            self.conn_label.setText("Online")
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")
            self.status_bar.showMessage(f"Connected to CZUR Scanner: {self.device_combo.currentText()}")

    def _on_frame_received(self, frame_bytes: bytes, meta: Dict[str, Any]):
        # Save last frame for instant capture & page turn detection
        raw_f = meta.get("raw_frame") if meta else None
        if raw_f is not None:
            self.last_frame_raw = raw_f
            self.last_frame_time = time.time()
        elif cv2 is not None and np is not None:
            nparr = np.frombuffer(frame_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if img is not None:
                self.last_frame_raw = img
                self.last_frame_time = time.time()

        # Real-time frame illumination level calculation (subsampled for zero UI lag)
        if self.last_frame_raw is not None:
            self.current_brightness = CZURImageProcessor.calculate_brightness(self.last_frame_raw[::8, ::8])
            if self.current_brightness >= 1.0:
                self.last_valid_frame_raw = self.last_frame_raw
                self.last_valid_frame_time = time.time()
            if meta is None:
                meta = {}
            meta["brightness"] = self.current_brightness

        # Synchronize threshold rules to preview
        self.camera_view._min_brightness_threshold = self.min_brightness_threshold
        self.camera_view._block_low_light = self.block_low_light

        self.camera_view.update_frame(frame_bytes, meta)
        
        # Ensure status is marked online when receiving active video frames
        if self.conn_label.text() != "Online":
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")
            self.conn_label.setText("Online")

    def _toggle_adv_enh_drawer(self):
        is_vis = not self.adv_drawer.isVisible()
        self.adv_drawer.setVisible(is_vis)
        self.btn_toggle_adv.setText("▴ Fine-Tune AI Filters" if is_vis else "▾ Fine-Tune AI Filters")

    def _on_scan_mode_changed(self, index: int):
        mode = self.combo_scan_mode.currentData()
        if mode == "book":
            self.chk_flatten.setChecked(True)

    def _on_sidebar_color_changed(self, index: int):
        mode = self.sidebar_color_combo.currentData()
        if mode:
            self._settings.setValue("output_color_mode", str(mode))

    def _on_enh_preset_changed(self, index: int):
        preset = self.combo_enh_preset.currentData()
        if preset:
            self._settings.setValue("enhancement_preset", str(preset))
        if preset == "auto":
            self.chk_finger_removal.setChecked(True)
            self.chk_auto_deskew.setChecked(True)
            self.chk_auto_crop.setChecked(True)
            self.chk_flatten.setChecked(False)
            idx = self.sidebar_color_combo.findData(ColorMode.COLOR_ENHANCED)
            if idx != -1:
                self.sidebar_color_combo.setCurrentIndex(idx)
        elif preset == "book":
            self.chk_finger_removal.setChecked(True)
            self.chk_auto_deskew.setChecked(True)
            self.chk_auto_crop.setChecked(True)
            self.chk_flatten.setChecked(True)
            idx = self.combo_scan_mode.findData("book")
            if idx != -1:
                self.combo_scan_mode.setCurrentIndex(idx)
        elif preset == "clean_bw":
            self.chk_finger_removal.setChecked(True)
            self.chk_auto_deskew.setChecked(True)
            self.chk_auto_crop.setChecked(True)
            self.chk_flatten.setChecked(False)
            idx = self.sidebar_color_combo.findData(ColorMode.DOCUMENT_BW)
            if idx != -1:
                self.sidebar_color_combo.setCurrentIndex(idx)
        elif preset == "raw":
            self.chk_finger_removal.setChecked(False)
            self.chk_auto_deskew.setChecked(False)
            self.chk_auto_crop.setChecked(False)
            self.chk_flatten.setChecked(False)
            idx = self.sidebar_color_combo.findData(ColorMode.ORIGINAL)
            if idx != -1:
                self.sidebar_color_combo.setCurrentIndex(idx)

    def _on_trigger_mode_changed(self, index: int):
        is_auto = (self.combo_trigger_mode.currentData() == "auto_turn")
        self.chk_auto_turn.setChecked(is_auto)

    def _execute_quick_export(self):
        fmt = self.combo_export_format.currentData()
        if fmt == "pdf":
            self._export_pdf()
        elif fmt == "ocr_pdf":
            self._export_searchable_pdf()
        elif fmt == "docx":
            self._export_docx()
        elif fmt == "images":
            self._export_images()

    def _on_auto_turn_toggled(self, checked: bool):
        self.auto_page_turn_enabled = checked
        if hasattr(self, "combo_trigger_mode"):
            idx = 1 if checked else 0
            if self.combo_trigger_mode.currentIndex() != idx:
                self.combo_trigger_mode.blockSignals(True)
                self.combo_trigger_mode.setCurrentIndex(idx)
                self.combo_trigger_mode.blockSignals(False)
        if checked:
            if hasattr(self, "page_turn_detector"):
                self.page_turn_detector.reset()
                if self.last_frame_raw is not None:
                    self.page_turn_detector.set_last_captured_frame(self.last_frame_raw)
            self._turn_detect_timer.start()
            self.status_bar.showMessage("⚡ Auto Page-Turn active: Zero-movement required before capture.")
        else:
            self._turn_detect_timer.stop()
            if hasattr(self, "page_turn_detector"):
                self.page_turn_detector.reset()
            if hasattr(self, "camera_view"):
                self.camera_view.set_hand_detected(False)
            self.status_bar.showMessage("Auto Page-Turn detection disabled.")

    def _check_page_turn(self):
        """Monitors camera feed and triggers scan ONLY after page has finished turning and settled steady & clear."""
        if not self.auto_page_turn_enabled or self.last_frame_raw is None or self.is_capturing:
            if hasattr(self, "camera_view"):
                self.camera_view.set_hand_detected(False)
            return

        # Pause auto-capture while sequence correction dialog is open
        if hasattr(self, "osm_view") and getattr(self.osm_view, "_correction_dialog_active", False):
            return

        should_capture, status_desc = self.page_turn_detector.process_frame(self.last_frame_raw)
        has_hand = getattr(self.page_turn_detector, "last_hand_detected", False)
        if hasattr(self, "camera_view"):
            self.camera_view.set_hand_detected(has_hand)

        if status_desc and not self.is_capturing:
            self.status_bar.showMessage(f"[Auto-Trigger] {status_desc}")

        if should_capture:
            if hasattr(self, "camera_view"):
                self.camera_view.set_hand_detected(False)
            self.status_bar.showMessage("📸 Document 100% steady & clear! Capturing...")
            self.trigger_capture()

    def trigger_capture(self):
        """Execute capture of current document frame with illumination checking and template auto-rotation."""
        if self.is_capturing:
            return

        if self.last_frame_raw is None:
            self.status_bar.showMessage("No active camera frame to scan. Please click 'Open Device'.")
            return

        capture_frame = self.last_frame_raw
        curr_brightness = CZURImageProcessor.calculate_brightness(capture_frame)
        # If the live frame is momentarily black (e.g., USB hardware button pulse), fall back to recent valid frame
        if (
            curr_brightness < 1.0
            and self.last_valid_frame_raw is not None
            and (time.time() - self.last_valid_frame_time) <= 5.0
        ):
            capture_frame = self.last_valid_frame_raw
            curr_brightness = CZURImageProcessor.calculate_brightness(capture_frame)

        # Check illumination level before capturing (block click if too dark)
        if self.block_low_light:
            if curr_brightness < self.min_brightness_threshold:
                self.status_bar.showMessage(
                    f"⚠️ Capture Blocked: Insufficient light ({curr_brightness:.1f}% < {self.min_brightness_threshold:.0f}%). Please turn on scanner lights."
                )
                self.camera_view.update()
                return

        self.is_capturing = True
        try:
            # Flash animation
            self.camera_view.trigger_flash()

            # Capture Options
            color_mode = self.sidebar_color_combo.currentData()
            remove_fingers = self.chk_finger_removal.isChecked()
            auto_deskew = self.chk_auto_deskew.isChecked()
            auto_crop = self.chk_auto_crop.isChecked()
            flatten_curve = self.chk_flatten.isChecked()
            # Active Template Configuration
            active_tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_template_config") else None
            is_book_mode = (self.combo_scan_mode.currentData() == "book") if hasattr(self, "combo_scan_mode") else False
            if active_tpl and (active_tpl.get("pages_per_image") == 2 or active_tpl.get("page_layout") == "facing_spread" or active_tpl.get("auto_split_facing")):
                is_book_mode = True
            auto_rotate = self.chk_auto_rotate_template.isChecked() if hasattr(self, "chk_auto_rotate_template") else self.auto_rotate_template
            orientation = self.scan_orientation
            live_active = hasattr(self, "osm_view") and getattr(self.osm_view, "_live_session_active", False)
            target_pg = (len(self.osm_view.live_booklet_images) + 1) if live_active else None

            # Let active template's DPI, Quality, and per-page Brightness take precedence when app settings are at defaults
            eff_b = None if (active_tpl and self.image_brightness == 0) else self.image_brightness
            eff_d = None if (active_tpl and self.scan_dpi == 300) else self.scan_dpi
            eff_q = None if (active_tpl and self.image_quality == 90) else self.image_quality

            # Save & Process with DPI, Quality, and Brightness
            new_pages = self.doc_manager.add_scanned_image(
                capture_frame.copy(),
                color_mode=color_mode,
                remove_fingers=remove_fingers,
                auto_deskew=auto_deskew,
                auto_crop=auto_crop,
                flatten_curve=flatten_curve,
                split_double_pages=is_book_mode,
                template_config=active_tpl,
                auto_rotate_template=auto_rotate,
                orientation=orientation,
                brightness=eff_b,
                dpi=eff_d,
                quality=eff_q,
                target_page_num=target_pg
            )

            # Update detector with last captured frame
            if hasattr(self, "page_turn_detector") and self.last_frame_raw is not None:
                self.page_turn_detector.set_last_captured_frame(self.last_frame_raw)

            # If an on-the-go project session is active, check configuration on scan and append to live PDF
            if hasattr(self, "osm_view") and getattr(self.osm_view, "_live_session_active", False):
                cfg_ok, cfg_err = self.osm_view.validate_active_configuration()
                if not cfg_ok:
                    self.status_bar.showMessage(f"⚠️ Scan Blocked: Configuration error: {cfg_err}")
                    QMessageBox.warning(
                        self, "Configuration Check Failed",
                        f"Configuration check failed during scan:\n{cfg_err}\n\nPlease check project configuration."
                    )
                else:
                    for p in new_pages:
                        self.osm_view.on_live_scan_page_added(p.processed_path or p.raw_path)

            self.gallery_view.refresh_gallery(select_last=True)
            total_pages = len(self.doc_manager.pages)
            if not getattr(self.osm_view, "_live_session_active", False):
                self.status_bar.showMessage(
                    f"✓ Page {total_pages} scanned! Ready for Page {total_pages + 1} (Turn page / Space / Pedal)"
                )

            # Audio confirmation beep AFTER scan processing & saving is complete
            self.play_scan_beep()
        except Exception as e:
            self.status_bar.showMessage(f"Capture error: {e}")
        finally:
            self.is_capturing = False

    def _on_usb_button_triggered(self, payload: Dict[str, Any]):
        """Unified handler for configured USB press-and-scan button, foot pedal, or CZUR hardware button."""
        if (
            payload.get("output_path")
            or payload.get("original_path")
            or (isinstance(payload.get("capture"), dict) and (payload["capture"].get("original_path") or payload["capture"].get("output_path")))
        ):
            self._on_hardware_button_pressed(payload)
            return

        label = payload.get("key") or payload.get("source") or "USB Button"
        self.status_bar.showMessage(f"🔘 {label} pressed! Scanning...")
        self.trigger_capture()

    def _on_hardware_button_pressed(self, payload: Dict[str, Any]):
        """Handler for physical manual button / foot pedal / Still-Pin events with lighting validation."""
        if hasattr(self, "usb_button_manager") and self.usb_button_manager:
            if not self.usb_button_manager.enabled:
                return
            now = time.monotonic()
            if (now - self.usb_button_manager._last_trigger_ts) * 1000.0 < self.usb_button_manager.cooldown_ms:
                return
            self.usb_button_manager._last_trigger_ts = now

        self.status_bar.showMessage("🔘 Hardware Button pressed! Scanning...")

        # If DirectShow Still Pin provided a fresh high-res frame, prefer it if non-black
        still_frame = payload.get("raw_frame")
        if still_frame is not None and np is not None:
            try:
                if float(np.mean(still_frame[::8, ::8])) >= 1.0:
                    self.last_frame_raw = still_frame
                    self.last_valid_frame_raw = still_frame
                    self.last_valid_frame_time = time.time()
            except Exception:
                pass
        
        # Check if SDK daemon wrote a file
        file_path = (
            payload.get("output_path") or
            payload.get("original_path") or
            payload.get("capture", {}).get("original_path") or
            payload.get("capture", {}).get("output_path")
        )
        if file_path and os.path.exists(file_path):
            try:
                # Validate lighting on file if block_low_light is enabled
                if self.block_low_light:
                    chk_img = cv2.imdecode(np.fromfile(file_path, dtype=np.uint8), cv2.IMREAD_COLOR)
                    if chk_img is not None:
                        hw_brightness = CZURImageProcessor.calculate_brightness(chk_img)
                        if hw_brightness < self.min_brightness_threshold:
                            self.status_bar.showMessage(
                                f"⚠️ Foot Pedal / Button Ignored: Insufficient light ({hw_brightness:.1f}% < {self.min_brightness_threshold:.0f}%)."
                            )
                            return

                self.camera_view.trigger_flash()
                color_mode = self.sidebar_color_combo.currentData()
                remove_fingers = self.chk_finger_removal.isChecked()
                auto_deskew = self.chk_auto_deskew.isChecked()
                auto_crop = self.chk_auto_crop.isChecked()
                flatten_curve = self.chk_flatten.isChecked()
                active_tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_template_config") else None
                is_book_mode = (self.combo_scan_mode.currentData() == "book") if hasattr(self, "combo_scan_mode") else False
                if active_tpl and (active_tpl.get("pages_per_image") == 2 or active_tpl.get("page_layout") == "facing_spread" or active_tpl.get("auto_split_facing")):
                    is_book_mode = True
                auto_rotate = self.chk_auto_rotate_template.isChecked() if hasattr(self, "chk_auto_rotate_template") else self.auto_rotate_template
                live_active = hasattr(self, "osm_view") and getattr(self.osm_view, "_live_session_active", False)
                target_pg = (len(self.osm_view.live_booklet_images) + 1) if live_active else None
                eff_b = None if (active_tpl and self.image_brightness == 0) else self.image_brightness
                eff_d = None if (active_tpl and self.scan_dpi == 300) else self.scan_dpi
                eff_q = None if (active_tpl and self.image_quality == 90) else self.image_quality

                new_hw_pages = self.doc_manager.add_scanned_image(
                    file_path,
                    color_mode=color_mode,
                    remove_fingers=remove_fingers,
                    auto_deskew=auto_deskew,
                    auto_crop=auto_crop,
                    flatten_curve=flatten_curve,
                    split_double_pages=is_book_mode,
                    template_config=active_tpl,
                    auto_rotate_template=auto_rotate,
                    orientation=self.scan_orientation,
                    brightness=eff_b,
                    dpi=eff_d,
                    quality=eff_q,
                    target_page_num=target_pg
                )
                if hasattr(self, "page_turn_detector") and self.last_frame_raw is not None:
                    self.page_turn_detector.set_last_captured_frame(self.last_frame_raw)

                if hasattr(self, "osm_view") and getattr(self.osm_view, "_live_session_active", False):
                    cfg_ok, _ = self.osm_view.validate_active_configuration()
                    if cfg_ok:
                        for p in new_hw_pages:
                            self.osm_view.on_live_scan_page_added(p.processed_path or p.raw_path)

                self.gallery_view.refresh_gallery(select_last=True)
                total_pages = len(self.doc_manager.pages)
                self.status_bar.showMessage(
                    f"✓ Hardware Button: Page {total_pages} saved! Ready for Page {total_pages + 1}."
                )
                # Audio confirmation beep AFTER scan processing & saving is complete
                self.play_scan_beep()
                return
            except Exception as e:
                pass

        # Fallback to current live camera frame
        self.trigger_capture()

    def _on_capture_completed(self, result: Dict[str, Any]):
        out_path = (
            result.get("output_path") or
            result.get("original_path") or
            result.get("capture", {}).get("original_path") or
            result.get("capture", {}).get("output_path")
        )
        if out_path and os.path.exists(out_path):
            active_tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_template_config") else None
            auto_rotate = self.chk_auto_rotate_template.isChecked() if hasattr(self, "chk_auto_rotate_template") else self.auto_rotate_template
            is_book_mode = (self.combo_scan_mode.currentData() == "book") if hasattr(self, "combo_scan_mode") else False
            if active_tpl and (active_tpl.get("pages_per_image") == 2 or active_tpl.get("page_layout") == "facing_spread" or active_tpl.get("auto_split_facing")):
                is_book_mode = True
            new_sdk_pages = self.doc_manager.add_scanned_image(
                out_path,
                template_config=active_tpl,
                auto_rotate_template=auto_rotate,
                orientation=self.scan_orientation,
                split_double_pages=is_book_mode
            )
            if hasattr(self, "page_turn_detector") and self.last_frame_raw is not None:
                self.page_turn_detector.set_last_captured_frame(self.last_frame_raw)

            if hasattr(self, "osm_view") and getattr(self.osm_view, "_live_session_active", False):
                cfg_ok, _ = self.osm_view.validate_active_configuration()
                if cfg_ok:
                    if is_book_mode and len(new_sdk_pages) > 1:
                        for p in new_sdk_pages:
                            self.osm_view.on_live_scan_page_added(p.processed_path or p.raw_path)
                    else:
                        self.osm_view.on_live_scan_page_added(out_path)

            self.gallery_view.refresh_gallery(select_last=True)
            total_pages = len(self.doc_manager.pages)
            self.status_bar.showMessage(f"Page {total_pages} captured from SDK!")
            # Audio confirmation beep AFTER scan processing & saving is complete
            self.play_scan_beep()
        elif self.last_frame_raw is not None and not self.is_capturing:
            self.trigger_capture()

    def _open_ocr_for_page(self, page_index: int):
        self.tabs.setCurrentWidget(self.ocr_view)
        self.ocr_view.load_page(page_index)

    def _open_settings(self):
        dlg = SettingsDialog(self.sdk_client, self.doc_manager, self)
        dlg.settings_saved.connect(self._sync_settings_from_dialog)
        dlg.exec()

    def play_scan_beep(self):
        """Plays scanner audio confirmation beep if enabled in settings."""
        if getattr(self, "play_beep_enabled", True):
            CZURImageProcessor.play_scan_beep()

    def _sync_settings_from_dialog(self):
        self._sync_storage_ui()
        self.min_brightness_threshold = float(self._settings.value("min_brightness_threshold", 22.0))
        self.block_low_light = bool(int(self._settings.value("block_low_light", 1)))
        self.auto_rotate_template = bool(int(self._settings.value("auto_rotate_template", 1)))
        self.play_beep_enabled = bool(int(self._settings.value("play_scan_beep", 1)))
        self.scan_orientation = str(self._settings.value("scan_orientation", "landscape")).lower()
        if self.scan_orientation not in ("portrait", "landscape", "auto"):
            self.scan_orientation = "landscape"

        self.scan_dpi = int(self._settings.value("scan_dpi", 300))
        self.image_quality = int(self._settings.value("image_quality", 90))
        self.image_brightness = int(self._settings.value("image_brightness", 0))

        if hasattr(self, "usb_button_manager") and self.usb_button_manager:
            self.usb_button_manager.reload_settings()

        if hasattr(self, "combo_orientation_header"):
            idx = self.combo_orientation_header.findData(self.scan_orientation)
            if idx != -1:
                self.combo_orientation_header.blockSignals(True)
                self.combo_orientation_header.setCurrentIndex(idx)
                self.combo_orientation_header.blockSignals(False)

        if hasattr(self, "combo_orientation_sidebar"):
            idx = self.combo_orientation_sidebar.findData(self.scan_orientation)
            if idx != -1:
                self.combo_orientation_sidebar.blockSignals(True)
                self.combo_orientation_sidebar.setCurrentIndex(idx)
                self.combo_orientation_sidebar.blockSignals(False)

        if hasattr(self, "sidebar_combo_dpi"):
            idx_d = self.sidebar_combo_dpi.findData(self.scan_dpi)
            if idx_d != -1:
                self.sidebar_combo_dpi.blockSignals(True)
                self.sidebar_combo_dpi.setCurrentIndex(idx_d)
                self.sidebar_combo_dpi.blockSignals(False)

        if hasattr(self, "sidebar_slider_quality"):
            self.sidebar_slider_quality.blockSignals(True)
            self.sidebar_slider_quality.setValue(self.image_quality)
            self.sidebar_slider_quality.blockSignals(False)
            if hasattr(self, "sidebar_lbl_quality"):
                self.sidebar_lbl_quality.setText(f"{self.image_quality}%")

        if hasattr(self, "sidebar_slider_brightness"):
            self.sidebar_slider_brightness.blockSignals(True)
            self.sidebar_slider_brightness.setValue(self.image_brightness)
            self.sidebar_slider_brightness.blockSignals(False)
            if hasattr(self, "sidebar_lbl_brightness"):
                txt = f"{self.image_brightness:+d}" if self.image_brightness != 0 else "0"
                self.sidebar_lbl_brightness.setText(txt)

        if hasattr(self, "chk_block_low_light"):
            self.chk_block_low_light.blockSignals(True)
            self.chk_block_low_light.setChecked(self.block_low_light)
            self.chk_block_low_light.blockSignals(False)

        if hasattr(self, "chk_auto_rotate_template"):
            self.chk_auto_rotate_template.blockSignals(True)
            self.chk_auto_rotate_template.setChecked(self.auto_rotate_template)
            self.chk_auto_rotate_template.blockSignals(False)

        if hasattr(self, "sidebar_color_combo"):
            idx_c = self.sidebar_color_combo.findData(self.default_color_mode)
            if idx_c != -1:
                self.sidebar_color_combo.blockSignals(True)
                self.sidebar_color_combo.setCurrentIndex(idx_c)
                self.sidebar_color_combo.blockSignals(False)

        if hasattr(self, "combo_enh_preset"):
            idx_e = self.combo_enh_preset.findData(self.default_enh_preset)
            if idx_e != -1:
                self.combo_enh_preset.blockSignals(True)
                self.combo_enh_preset.setCurrentIndex(idx_e)
                self.combo_enh_preset.blockSignals(False)

        if hasattr(self, "camera_view"):
            self.camera_view._min_brightness_threshold = self.min_brightness_threshold
            self.camera_view._block_low_light = self.block_low_light
            self.camera_view.set_orientation(self.scan_orientation)
            self.camera_view.set_brightness_adjustment(self.image_brightness)
            self.camera_view.update()

        if self.doc_manager:
            self.doc_manager.dpi = self.scan_dpi
            self.doc_manager.quality = self.image_quality
            self.doc_manager.brightness = self.image_brightness

    def _on_dpi_changed(self, index: int):
        val = self.sidebar_combo_dpi.itemData(index)
        if val is not None:
            self.scan_dpi = int(val)
            self._settings.setValue("scan_dpi", self.scan_dpi)
            if self.doc_manager:
                self.doc_manager.dpi = self.scan_dpi

    def _on_quality_changed(self, val: int):
        self.image_quality = int(val)
        if hasattr(self, "sidebar_lbl_quality"):
            self.sidebar_lbl_quality.setText(f"{val}%")
        self._settings.setValue("image_quality", self.image_quality)
        if self.doc_manager:
            self.doc_manager.quality = self.image_quality

    def _on_brightness_changed(self, val: int):
        self.image_brightness = int(val)
        if hasattr(self, "sidebar_lbl_brightness"):
            txt = f"{val:+d}" if val != 0 else "0"
            self.sidebar_lbl_brightness.setText(txt)
        self._settings.setValue("image_brightness", self.image_brightness)
        if hasattr(self, "camera_view") and self.camera_view:
            self.camera_view.set_brightness_adjustment(self.image_brightness)
        if self.doc_manager:
            self.doc_manager.brightness = self.image_brightness

    def reset_brightness(self):
        if hasattr(self, "sidebar_slider_brightness"):
            self.sidebar_slider_brightness.setValue(0)
        self._on_brightness_changed(0)

    def _on_orientation_changed(self, index: int):
        """Handler when user selects Portrait / Landscape / Auto orientation before scanning."""
        sender = self.sender()
        new_orient = sender.currentData() if sender else "portrait"
        self.scan_orientation = new_orient
        self._settings.setValue("scan_orientation", new_orient)

        # Synchronize header and sidebar combos
        if hasattr(self, "combo_orientation_header") and sender != self.combo_orientation_header:
            idx = self.combo_orientation_header.findData(new_orient)
            if idx != -1:
                self.combo_orientation_header.blockSignals(True)
                self.combo_orientation_header.setCurrentIndex(idx)
                self.combo_orientation_header.blockSignals(False)

        if hasattr(self, "combo_orientation_sidebar") and sender != self.combo_orientation_sidebar:
            idx = self.combo_orientation_sidebar.findData(new_orient)
            if idx != -1:
                self.combo_orientation_sidebar.blockSignals(True)
                self.combo_orientation_sidebar.setCurrentIndex(idx)
                self.combo_orientation_sidebar.blockSignals(False)

        if hasattr(self, "camera_view"):
            self.camera_view.set_orientation(new_orient)

        self.status_bar.showMessage(f"Document scan orientation set to: {new_orient.upper()}", 3000)

    def _on_auto_rotate_toggled(self, checked: bool):
        self.auto_rotate_template = checked
        self._settings.setValue("auto_rotate_template", 1 if checked else 0)

    def _on_block_low_light_toggled(self, checked: bool):
        self.block_low_light = checked
        self._settings.setValue("block_low_light", 1 if checked else 0)
        if hasattr(self, "camera_view"):
            self.camera_view._block_low_light = checked
            self.camera_view.update()

    def _choose_scan_save_folder(self):
        new_dir = QFileDialog.getExistingDirectory(self, "Select Folder to Save Scanned Images", self.doc_manager.workspace_dir)
        if new_dir:
            self.doc_manager.set_workspace_dir(new_dir)
            self._sync_storage_ui()
            self.status_bar.showMessage(f"Scan storage updated: {self.doc_manager.workspace_dir}", 5000)
            QMessageBox.information(self, "Save Location Updated", f"Scanned images will now be saved in:\n{self.doc_manager.workspace_dir}")

    def _open_scan_save_folder(self):
        folder = self.doc_manager.workspace_dir
        if os.path.exists(folder):
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                import subprocess
                subprocess.call(["open", folder])
            else:
                import subprocess
                subprocess.call(["xdg-open", folder])
        else:
            QMessageBox.warning(self, "Folder Not Found", f"Directory does not exist on disk:\n{folder}")

    def _sync_storage_ui(self):
        curr_path = self.doc_manager.workspace_dir
        self.txt_save_folder.setText(curr_path)
        self.txt_save_folder.setToolTip(curr_path)

    # -------------------------------------------------------------
    # Document Export Handlers
    # -------------------------------------------------------------
    def _export_pdf(self):
        if not self.doc_manager.pages:
            QMessageBox.warning(self, "No Pages", "No scanned pages to export.")
            return

        path, _ = QFileDialog.getSaveFileName(self, "Export Multi-Page PDF", "CZUR_Scan.pdf", "PDF Files (*.pdf)")
        if path:
            success = self.doc_manager.export_pdf(
                path, include_ocr=False,
                dpi=self.scan_dpi, quality=self.image_quality, brightness=self.image_brightness
            )
            if success:
                QMessageBox.information(self, "Export Complete", f"PDF exported successfully:\n{path}")
            else:
                QMessageBox.critical(self, "Export Failed", "Failed to generate PDF document.")

    def _export_searchable_pdf(self):
        if not self.doc_manager.pages:
            QMessageBox.warning(self, "No Pages", "No scanned pages to export.")
            return

        path, _ = QFileDialog.getSaveFileName(self, "Export Searchable PDF", "CZUR_Searchable_Scan.pdf", "PDF Files (*.pdf)")
        if path:
            success = self.doc_manager.export_pdf(
                path, include_ocr=True,
                dpi=self.scan_dpi, quality=self.image_quality, brightness=self.image_brightness
            )
            if success:
                QMessageBox.information(self, "Export Complete", f"Searchable PDF exported successfully:\n{path}")
            else:
                QMessageBox.critical(self, "Export Failed", "Failed to generate Searchable PDF.")

    def _export_docx(self):
        if not self.doc_manager.pages:
            QMessageBox.warning(self, "No Pages", "No scanned pages to export.")
            return

        path, _ = QFileDialog.getSaveFileName(self, "Export Word Document", "CZUR_Scan.docx", "Word Documents (*.docx)")
        if path:
            success = self.doc_manager.export_docx(path)
            if success:
                QMessageBox.information(self, "Export Complete", f"Word Document exported successfully:\n{path}")
            else:
                QMessageBox.critical(self, "Export Failed", "Failed to generate Word document.")

    def _export_images(self):
        if not self.doc_manager.pages:
            QMessageBox.warning(self, "No Pages", "No scanned pages to export.")
            return

        folder = QFileDialog.getExistingDirectory(self, "Select Folder for Exported Images")
        if folder:
            count = self.doc_manager.export_images(
                folder, "jpg",
                dpi=self.scan_dpi, quality=self.image_quality, brightness=self.image_brightness
            )
            QMessageBox.information(self, "Export Complete", f"Exported {count} high-resolution images to:\n{folder}")

    def _switch_to_osm_live(self):
        self.tabs.setCurrentWidget(self.osm_view)
        self.osm_view.sub_tabs.setCurrentWidget(self.osm_view.tab_live)

    def _switch_to_osm_batch(self):
        self.tabs.setCurrentWidget(self.osm_view)
        self.osm_view.sub_tabs.setCurrentWidget(self.osm_view.tab_batch)

    def _switch_to_osm_records(self):
        self.tabs.setCurrentWidget(self.osm_view)
        self.osm_view.sub_tabs.setCurrentWidget(self.osm_view.tab_records)
        self.osm_view._refresh_records()

    def _switch_to_osm_templates(self):
        self.tabs.setCurrentWidget(self.osm_view)
        self.osm_view.sub_tabs.setCurrentWidget(self.osm_view.tab_tpl)
        # Switch to templates master tab if available
        self.osm_view._open_visual_template_dialog()

    def _toggle_theme(self):
        theme_manager.toggle_theme()

    def _update_theme_button(self):
        pass

    # -------------------------------------------------------------
    # Roles, Permissions & User Session Management
    # -------------------------------------------------------------
    def _apply_permissions(self):
        """Enforces role & granular permissions across MainWindow & OSM scanner components."""
        badge = auth_manager.get_role_badge()
        name = auth_manager.get_display_name()
        role = (auth_manager.get_role_name() or "").lower()

        if "admin" in role:
            bg = "#059669"  # Emerald
        elif "operator" in role:
            bg = "#0284c7"  # Sky
        elif "coord" in role:
            bg = "#d97706"  # Amber
        else:
            bg = "#475569"  # Slate

        self.btn_user_profile.setText(f"{badge} {name}")
        self.btn_user_profile.setStyleSheet(f"background-color: {bg}; color: white; padding: 6px 14px; font-weight: bold; font-size: 12px; border-radius: 6px; border: none;")

        # Hardware & Settings permissions
        can_settings = auth_manager.has_permission("MANAGE_SETTINGS")
        can_scan = auth_manager.has_permission("SCANNER_CONTROL")
        can_preview = auth_manager.has_any_permission("SCAN_PREVIEW", "SCANNER_CONTROL")
        can_gallery = auth_manager.has_any_permission("READ_SCRIPT", "UPDATE_SCRIPT", "EXPORT_PDF")
        can_ocr = auth_manager.has_any_permission("OCR_INSPECTION", "MANAGE_SECTIONS")
        can_osm = auth_manager.has_any_permission("CREATE_SCRIPT", "HOTFOLDER_AUTOMATION", "LIVE_ASSISTANT", "READ_PROJECT", "MANAGE_TEMPLATES")
        can_console = auth_manager.has_any_permission("MANAGE_SETTINGS", "VIEW_LOGS")

        self.btn_settings.setVisible(can_settings)
        is_admin_user = auth_manager.is_admin() or auth_manager.has_permission("MANAGE_SETTINGS")
        if hasattr(self, "btn_db_sync"):
            self.btn_db_sync.setVisible(is_admin_user)
        self.btn_scan.setVisible(can_scan)
        if hasattr(self, "combo_orientation_header"):
            self.combo_orientation_header.setVisible(can_scan)
        if hasattr(self, "lbl_orient_hdr"):
            self.lbl_orient_hdr.setVisible(can_scan)
        if hasattr(self, "btn_rotate_preview"):
            self.btn_rotate_preview.setVisible(can_scan)

        # Tab permissions (Strict Dynamic Tabs: Only show tabs user has permission for)
        if hasattr(self, "tabs"):
            cam_widget = getattr(self, "camera_tab_wrapper", None) or self.camera_view
            tab_definitions = [
                (cam_widget, "📹 Live Camera Preview", can_preview or can_scan),
                (self.gallery_view, "🖼 Scanned Pages & Gallery", can_gallery),
                (self.ocr_view, "🔍 OCR Text Extractor", can_ocr),
                (self.osm_view, "📚 OSM Booklet Engine", can_osm),
                (self.rpc_view, "🛠 SDK Console", can_console),
            ]

            current_widget = self.tabs.currentWidget()
            self.tabs.blockSignals(True)
            self.tabs.clear()
            for widget, label, is_allowed in tab_definitions:
                if is_allowed:
                    self.tabs.addTab(widget, label)
            self.tabs.blockSignals(False)

            if current_widget and self.tabs.indexOf(current_widget) != -1:
                self.tabs.setCurrentWidget(current_widget)
            elif self.tabs.count() > 0:
                self.tabs.setCurrentIndex(0)

            self._on_main_tab_changed(self.tabs.currentIndex())

        # Sidebar Controls Permission Enforcement
        can_export = auth_manager.has_permission("EXPORT_PDF") or can_gallery
        if hasattr(self, "combo_scan_mode"):
            self.combo_scan_mode.setEnabled(can_scan)
        if hasattr(self, "combo_enh_preset"):
            self.combo_enh_preset.setEnabled(can_scan)
        if hasattr(self, "combo_trigger_mode"):
            self.combo_trigger_mode.setEnabled(can_scan)
        if hasattr(self, "combo_export_format"):
            self.combo_export_format.setEnabled(can_export)
        if hasattr(self, "btn_do_export"):
            self.btn_do_export.setEnabled(can_export)

        if hasattr(self, "chk_flatten"):
            self.chk_flatten.setEnabled(can_scan)
            self.chk_finger_removal.setEnabled(can_scan)
            self.chk_auto_deskew.setEnabled(can_scan)
            self.chk_auto_crop.setEnabled(can_scan)
            self.sidebar_color_combo.setEnabled(can_scan)
            self.chk_auto_turn.setEnabled(can_scan)
            self.btn_change_storage.setEnabled(can_settings)
            self.btn_exp_pdf.setEnabled(auth_manager.has_permission("EXPORT_PDF"))
            self.btn_exp_ocr_pdf.setEnabled(can_ocr and auth_manager.has_permission("EXPORT_PDF"))
            self.btn_exp_docx.setEnabled(can_ocr and auth_manager.has_permission("EXPORT_PDF"))
            self.btn_exp_imgs.setEnabled(can_gallery)

        # Forward to OSM scanner view
        if hasattr(self, "osm_view"):
            self.osm_view.apply_permissions()

    def _toggle_sidebar(self):
        """Toggle left hardware control sidebar between expanded and collapsed state."""
        self._sidebar_user_expanded = not self._sidebar_user_expanded
        self._update_sidebar_visibility()

    def _update_sidebar_visibility(self):
        """Updates sidebar scroll area and toggle button state based on active tab and user preference."""
        cur_w = self.tabs.currentWidget() if hasattr(self, "tabs") else None
        cam_widgets = (getattr(self, "camera_tab_wrapper", None), self.camera_view, self.gallery_view)
        is_camera_or_gallery = (cur_w in cam_widgets) if hasattr(self, "camera_view") else True
        show_sidebar = is_camera_or_gallery and self._sidebar_user_expanded

        if hasattr(self, "sidebar_scroll"):
            self.sidebar_scroll.setVisible(show_sidebar)

        if hasattr(self, "btn_sidebar_toggle"):
            icon_svg = SVG_SIDEBAR_TOGGLE_LEFT if self._sidebar_user_expanded else SVG_SIDEBAR_TOGGLE_RIGHT
            self.btn_sidebar_toggle.setIcon(_make_svg_icon(icon_svg, size=20))
            self.btn_sidebar_toggle.setToolTip("Collapse Left Sidebar (Ctrl+B)" if self._sidebar_user_expanded else "Expand Left Sidebar (Ctrl+B)")
            self.btn_sidebar_toggle.setVisible(is_camera_or_gallery)

    def _on_main_tab_changed(self, index: int):
        self._update_sidebar_visibility()
        if hasattr(self, "btn_scan"):
            cur_w = self.tabs.currentWidget() if hasattr(self, "tabs") else None
            can_scan = auth_manager.has_permission("SCANNER_CONTROL")
            cam_widgets = (getattr(self, "camera_tab_wrapper", None), self.camera_view)
            show_scan_ctrls = (cur_w in cam_widgets and can_scan)
            self.btn_scan.setVisible(show_scan_ctrls)
            if hasattr(self, "combo_orientation_header"):
                self.combo_orientation_header.setVisible(show_scan_ctrls)
            if hasattr(self, "lbl_orient_hdr"):
                self.lbl_orient_hdr.setVisible(show_scan_ctrls)
            if hasattr(self, "btn_rotate_preview"):
                self.btn_rotate_preview.setVisible(show_scan_ctrls)


    def _open_user_menu(self):
        """Displays user profile & role management dropdown menu (Strict Permission Filtering)."""
        menu = QMenu(self)

        # User Info Header Action
        u = auth_manager.current_user or {}
        u_name = u.get("Name", "User")
        u_email = u.get("Email", "")
        u_role = u.get("RoleName", "Operator")

        action_info = menu.addAction(f"👤 {u_name} ({u_role})")
        action_info.setEnabled(False)
        if u_email:
            action_email = menu.addAction(f"✉ {u_email}")
            action_email.setEnabled(False)
        menu.addSeparator()

        # Roles & Permissions Control Panel - ONLY show if permitted in DB
        can_manage_roles = auth_manager.has_any_permission("READ_ROLE", "READ_USER", "CREATE_USER")
        if can_manage_roles:
            action_roles = menu.addAction("🛡️ Roles & Permissions Manager...")
            action_roles.triggered.connect(self._open_roles_permissions)

        # Settings - ONLY show if permitted in DB
        can_settings = auth_manager.has_permission("MANAGE_SETTINGS")
        if can_settings:
            action_settings = menu.addAction("⚙ Scanner & Storage Settings...")
            action_settings.triggered.connect(self._open_settings)

        # Database Sync & Connection - ONLY show if Admin / Permitted
        is_admin_user = auth_manager.is_admin() or auth_manager.has_permission("MANAGE_SETTINGS")
        if is_admin_user:
            action_db = menu.addAction("🔄 Database Sync & Connection...")
            action_db.triggered.connect(self._open_database_sync)

        menu.addSeparator()

        # Logout Action
        action_logout = menu.addAction("🚪 Sign Out / Switch User...")
        action_logout.triggered.connect(self._logout)

        menu.exec(self.btn_user_profile.mapToGlobal(self.btn_user_profile.rect().bottomLeft()))


    def _open_roles_permissions(self):
        dlg = RolesPermissionsDialog(parent=self)
        dlg.exec()
        auth_manager.refresh_session()
        self._apply_permissions()

    def _open_database_sync(self):
        dlg = DatabaseSyncDialog(parent=self)
        dlg.sync_completed.connect(self._on_database_synced)
        dlg.connection_changed.connect(self._on_database_synced)
        dlg.exec()

    def _on_auto_sync_completed(self, result):
        """Invoked asynchronously by background auto-sync daemon when sync completes."""
        if result and getattr(result, "total_changes", 0) > 0:
            logger.info(f"Auto-sync completed with new changes: {result.message}")
            # Safely schedule UI refresh on main GUI thread
            QTimer.singleShot(0, lambda: self._on_database_synced(result))

    def _on_database_synced(self, data=None):
        auth_manager.refresh_session()
        self._apply_permissions()
        if hasattr(self, "osm_view") and self.osm_view:
            try:
                # Reload all projects, subjects, papers, templates, barcode configs
                if hasattr(self.osm_view, "_load_masters_data"):
                    self.osm_view._load_masters_data()
                elif hasattr(self.osm_view, "_load_projects"):
                    self.osm_view._load_projects()
                if hasattr(self.osm_view, "_refresh_records"):
                    self.osm_view._refresh_records()
                self._sync_banner_projects()
            except Exception as e:
                logger.debug(f"OSM view refresh after db sync: {e}")

        msg = "Database synchronized successfully."
        if data and hasattr(data, "message"):
            msg = data.message
        self.status_bar.showMessage(msg, 6000)

    def _logout(self):
        confirm = QMessageBox.question(
            self,
            "Sign Out",
            "Are you sure you want to sign out of the current session?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if confirm == QMessageBox.StandardButton.Yes:
            # Stop streaming and release camera capture cleanly
            if self.sdk_client.is_video_running or self.sdk_client._cv_running:
                self.sdk_client.stop_video_stream()
                self.sdk_client.stop_cv_camera()
                if self.sdk_client.opened_device_id:
                    self.sdk_client.close_device()
            
            self.camera_view.clear_frame()
            self.btn_toggle_device.setText("Open Camera")
            self.status_bar.showMessage("Signed out. Session closed.")
            
            auth_manager.logout()
            self.hide()
            from .login_dialog import LoginDialog
            login_dlg = LoginDialog(self)
            if login_dlg.exec():
                self._apply_permissions()
                self.show()
                # Re-probe and auto start stream cleanly
                self._probe_devices()
            else:
                self.close()

    def _on_error(self, category: str, msg: str):
        self.status_bar.showMessage(f"[{category}] {msg}")

    def closeEvent(self, event):
        if hasattr(self, "usb_button_manager") and self.usb_button_manager:
            self.usb_button_manager.stop()
        if hasattr(self, "dll_bridge") and self.dll_bridge:
            self.dll_bridge.clear_action_event_callback()
        self.sdk_client.stop()
        try:
            from database.sync_service import get_sync_service
            get_sync_service().stop_auto_sync()
        except Exception:
            pass
        event.accept()
