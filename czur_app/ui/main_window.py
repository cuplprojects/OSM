"""
CZUR Scanner Controller - Main Application Window
Full-featured desktop software for controlling CZUR scanner devices via the CZUR Open SDK.
"""

import datetime
import importlib
import logging
import os
import sys
import time
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger("OSM_MAIN")

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QSize, QByteArray, QSettings, QPoint
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut, QPixmap, QImage, QColor, QPainter, QCursor
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QTabWidget, QGroupBox, QRadioButton, QCheckBox, QButtonGroup,
    QStatusBar, QFileDialog, QMessageBox, QSplitter, QProgressBar, QScrollArea, QFrame,
    QMenu, QSlider, QSizePolicy, QListWidget, QListWidgetItem, QDialog,
    QStackedWidget
)

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from ..app_icon import get_app_icon, set_windows_app_id
from ..theme import (
    theme_manager, CHEVRON_DOWN_DARK, CHEVRON_DOWN_DARK_HOVER, CHEVRON_DOWN_DARK_DISABLED,
    CHEVRON_DOWN_LIGHT, CHEVRON_DOWN_LIGHT_HOVER, CHEVRON_DOWN_LIGHT_DISABLED
)
from ..usb_button_service import USBButtonManager
from ..czur_sdk_client import CZURSDKClient
from ..czur_dll_bridge import CZURDLLBridge
from ..czur_image_processor import CZURImageProcessor, ColorMode, PageTurnDetector
from ..document_manager import DocumentManager
from .camera_view import CameraPreviewWidget
from .gallery_view import GalleryReviewWidget, PageViewerWidget
from .ocr_view import OCRInspectorWidget
from .rpc_console import RPCConsoleWidget
from .settings_dialog import SettingsDialog, SettingsWidget
from .osm_scanner_view import OSMScannerView
from .roles_permissions_dialog import RolesPermissionsDialog, RolesPermissionsWidget
from .database_sync_dialog import DatabaseSyncDialog, DatabaseSyncWidget
from .user_profile_view import UserProfilePageView
from services.auth_manager import auth_manager
from services.machine_service import machine_service
from ..device_utils import (
    classify_camera_devices,
    get_directshow_device_names,
    is_dummy_or_standby_frame,
)
from .icons import (
    get_svg_icon, SVG_DASHBOARD, SVG_FOLDER, SVG_PLAY_SCAN, SVG_AUDIT,
    SVG_SHIELD_CHECK, SVG_FILE_CODE, SVG_BARCODE, SVG_LAYOUT, SVG_KEY,
    SVG_BOOKLET, SVG_CAMERA, SVG_GALLERY, SVG_OCR, SVG_CONSOLE,
    SVG_USER_SHIELD, SVG_REFRESH, SVG_SETTINGS, SVG_DATABASE, SVG_SEARCH,
    SVG_PLUS, SVG_SAVE, SVG_CHEVRON_DOWN, SVG_CHEVRON_RIGHT, SVG_CHEVRON_LEFT,
    SVG_HAMBURGER_MENU, SVG_TRASH, SVG_USER, SVG_LOGOUT
)

SVG_DB_SYNC_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
  <ellipse cx="12" cy="5" rx="9" ry="3"></ellipse>
  <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path>
  <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path>
</svg>"""

SVG_REFRESH_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <path d="M21.5 2v6h-6M2.5 22v-6h6M2 11.5a10 10 0 0 1 18.8-4.3M22 12.5a10 10 0 0 1-18.8 4.3"/>
</svg>"""

SVG_SETTINGS_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
  <circle cx="12" cy="12" r="3"></circle>
  <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"></path>
</svg>"""

SVG_SIDEBAR_TOGGLE_LEFT = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <line x1="3.5" y1="6" x2="20.5" y2="6"></line>
  <line x1="3.5" y1="12" x2="20.5" y2="12"></line>
  <line x1="3.5" y1="18" x2="20.5" y2="18"></line>
</svg>"""

SVG_SIDEBAR_TOGGLE_RIGHT = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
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


class SidebarRescanDialog(QDialog):
    """Modal dialog for rescanning and replacing an individual page from the live camera or disk."""

    def __init__(self, main_window, page_num: int, parent=None):
        super().__init__(parent)
        self.main_window = main_window
        self.page_num = page_num
        self.captured_path: Optional[str] = None
        self.setWindowTitle(f"Rescan Page {page_num}")
        self.setMinimumSize(760, 560)
        self.resize(840, 620)
        self.setStyleSheet("QDialog { background-color: #f8fafc; }")

        self._setup_ui()

        self._feed_timer = QTimer(self)
        self._feed_timer.timeout.connect(self._poll_live_frame)
        self._feed_timer.start(60)
        self._poll_live_frame()

        self._space_sc = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        self._space_sc.activated.connect(self._on_capture_clicked)

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        hdr = QLabel(f"Rescan Page {self.page_num}")
        hdr.setStyleSheet("font-size: 16px; font-weight: 700; color: #0f172a;")
        sub = QLabel(f"Place Page {self.page_num} under the scanner and press Space (or click Capture).")
        sub.setWordWrap(True)
        sub.setStyleSheet("font-size: 12px; color: #64748b;")
        root.addWidget(hdr)
        root.addWidget(sub)

        self.preview = CameraPreviewWidget(self)
        self.preview.setMinimumSize(640, 380)
        self.preview.show_info_overlay = False
        self.preview._block_low_light = False
        self.preview.set_camera_offline(True, "Waiting for live camera feed...")
        root.addWidget(self.preview, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setMinimumHeight(36)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background-color: #ffffff; color: #334155; border: 1px solid #cbd5e1; "
            "font-weight: 600; padding: 6px 16px; border-radius: 6px; }"
            "QPushButton:hover { background-color: #f1f5f9; }"
        )
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_capture = QPushButton(f"Capture && Replace Page {self.page_num} (Space)")
        self.btn_capture.setIcon(get_svg_icon(SVG_CAMERA, "#ffffff", 15))
        self.btn_capture.setMinimumHeight(36)
        self.btn_capture.setStyleSheet(
            "QPushButton { background-color: #0f766e; color: #ffffff; border: none; "
            "font-weight: 700; padding: 6px 18px; border-radius: 6px; }"
            "QPushButton:hover { background-color: #0d655e; }"
        )
        self.btn_capture.clicked.connect(self._on_capture_clicked)

        btn_row.addStretch()
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_capture)
        root.addLayout(btn_row)

    def _poll_live_frame(self):
        if not self.main_window:
            return
        frame = getattr(self.main_window, "last_frame_raw", None)
        has_cam = hasattr(self.main_window, "has_active_camera") and self.main_window.has_active_camera()
        if has_cam and frame is not None and cv2 is not None:
            try:
                ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                if ok:
                    self.preview.set_camera_offline(False)
                    self.preview.update_frame(buf.tobytes(), {})
                    return
            except Exception:
                pass
        self.preview.set_camera_offline(True, "No Camera Connected")

    def _on_capture_clicked(self):
        if not self.main_window or not hasattr(self.main_window, "capture_frame_for_correction"):
            QMessageBox.warning(self, "Rescan", "Scanner capture is unavailable. Please check the scanner connection.")
            return
        proc_path, _raw, err_msg = self.main_window.capture_frame_for_correction(target_page_num=self.page_num)
        if proc_path and os.path.exists(proc_path):
            self.captured_path = proc_path
            self.accept()
        else:
            QMessageBox.warning(
                self,
                "Rescan Failed",
                f"{err_msg}\n\nPlease connect a camera and try again.",
            )

    def closeEvent(self, event):
        if hasattr(self, "_feed_timer") and self._feed_timer.isActive():
            self._feed_timer.stop()
        super().closeEvent(event)


class UserProfileWidget(QFrame):
    """
    Modern flat user profile dropdown trigger matching Web OSM Portal:
    - Circular teal avatar with white initials (e.g. 'AC', 'SA')
    - Stacked Name (bold dark slate) and Role (muted gray subtitle)
    - Chevron-down dropdown arrow
    - Transparent background with sleek hover state (no button borders)
    """
    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("userProfileHeader")
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("""
            #userProfileHeader {
                background: transparent;
                border: none;
                border-radius: 6px;
            }
            #userProfileHeader:hover {
                background-color: #f1f5f9;
            }
        """)
        self._setup_ui()

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 8, 2)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # 1. Circular Avatar (32x32)
        self.lbl_avatar = QLabel()
        self.lbl_avatar.setFixedSize(32, 32)
        self.lbl_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_avatar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_avatar.setStyleSheet("""
            background-color: #0f766e;
            color: #ffffff;
            font-size: 12px;
            font-weight: bold;
            border-radius: 16px;
        """)
        layout.addWidget(self.lbl_avatar)

        # 2. Text layout (stacked Name & Role)
        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)
        text_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        self.lbl_name = QLabel()
        self.lbl_name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_name.setStyleSheet("""
            font-size: 12.5px;
            font-weight: 600;
            color: #1e293b;
            background: transparent;
        """)
        text_layout.addWidget(self.lbl_name)

        self.lbl_role = QLabel()
        self.lbl_role.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_role.setStyleSheet("""
            font-size: 10.5px;
            font-weight: 400;
            color: #64748b;
            background: transparent;
        """)
        text_layout.addWidget(self.lbl_role)

        layout.addLayout(text_layout)

        # 3. Chevron Down Icon
        self.lbl_chevron = QLabel()
        self.lbl_chevron.setPixmap(get_svg_icon(SVG_CHEVRON_DOWN, "#64748b", 11).pixmap(11, 11))
        self.lbl_chevron.setStyleSheet("background: transparent;")
        self.lbl_chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.lbl_chevron)
        self.lbl_chevron.setStyleSheet("background: transparent;")
        self.lbl_chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.lbl_chevron)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def update_user_info(self, name: str, role: str):
        clean_name = (name or "User").strip()
        clean_role = (role or "Operator").strip()
        parts = [p for p in clean_name.split() if p]
        if len(parts) >= 2:
            initials = (parts[0][0] + parts[1][0]).upper()
        elif len(clean_name) >= 2:
            initials = clean_name[:2].upper()
        elif clean_name:
            initials = clean_name[0].upper()
        else:
            initials = "U"

        self.lbl_avatar.setText(initials)
        self.lbl_name.setText(clean_name)
        self.lbl_role.setText(clean_role)

    def set_responsive(self, is_compact: bool, is_narrow: bool):
        if is_compact:
            self.lbl_name.setVisible(False)
            self.lbl_role.setVisible(False)
            self.lbl_chevron.setVisible(False)
        elif is_narrow:
            self.lbl_name.setVisible(True)
            self.lbl_role.setVisible(False)
            self.lbl_chevron.setVisible(True)
        else:
            self.lbl_name.setVisible(True)
            self.lbl_role.setVisible(True)
            self.lbl_chevron.setVisible(True)

    # Backward compatibility stubs
    def setText(self, text: str):
        pass

    def setIcon(self, icon):
        pass


class CollapsibleSection(QWidget):
    """
    A sleek, modern collapsible accordion section card with an expandable body.
    """
    def __init__(self, title: str, parent=None, is_expanded: bool = False):
        super().__init__(parent)
        self.is_expanded = is_expanded
        self._title = title
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header Toggle Button
        self.toggle_btn = QPushButton(f"  {self._title}")
        self.toggle_btn.setIcon(get_svg_icon(SVG_CHEVRON_DOWN if self.is_expanded else SVG_CHEVRON_RIGHT, "#0f766e", 12))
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
        self.toggle_btn.setIcon(get_svg_icon(SVG_CHEVRON_DOWN if self.is_expanded else SVG_CHEVRON_RIGHT, "#0f766e", 12))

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
        self.setWindowTitle("OSM Portal - Scanner Studio")
        self.setWindowIcon(get_app_icon())
        self.setMinimumSize(900, 600)
        self.resize(1200, 800)

        self._sidebar_user_expanded = False


        # Core Engines
        self.sdk_client = CZURSDKClient()
        self.dll_bridge = CZURDLLBridge()
        self.doc_manager = DocumentManager()

        # Settings & Illumination / Template Auto-Rotation Preferences
        self._settings = QSettings("OSM", "CZUR_Scanner")
        self.min_brightness_threshold = float(self._settings.value("min_brightness_threshold", 22.0))
        self.block_low_light = bool(int(self._settings.value("block_low_light", 1)))
        self.auto_rotate_template = bool(int(self._settings.value("auto_rotate_template", 0)))
        saved_orient = str(self._settings.value("scan_orientation", "auto")).lower()
        if saved_orient not in ("auto", "portrait", "landscape") or saved_orient == "landscape":
            saved_orient = "auto"
            self._settings.setValue("scan_orientation", "auto")
        self.scan_orientation = saved_orient
        saved_color = ColorMode.COLOR_ENHANCED
        self._settings.setValue("output_color_mode", ColorMode.COLOR_ENHANCED)
        self.default_color_mode = saved_color

        saved_preset = "auto"
        self._settings.setValue("enhancement_preset", "auto")
        self.default_enh_preset = saved_preset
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
        self._is_last_frame_dummy = False
        self._object_or_hand_detected = False
        self._object_detected_desc = ""
        self._last_obj_check_ts = 0.0
        self._last_scanned_frame_fingerprint = None
        self._pending_rescan_insert_idx: Optional[int] = None
        self._pending_rescan_page_num: Optional[int] = None

        # Page-turn auto detector (Strict Zero-Movement Stillness & Clarity Detector, OFF by default)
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
        self._interval_timer.timeout.connect(lambda: self.trigger_capture(show_popup=False))

        self._setup_ui()
        self._bind_signals()
        self._setup_shortcuts()
        self._apply_permissions()
        self._on_auto_turn_toggled(self.auto_page_turn_enabled)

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

        # Prewarm EasyOCR in low-priority background thread so scanning is instant
        try:
            from services.page_number_validator import PageNumberValidator
            PageNumberValidator.prewarm_in_background()
        except Exception as e:
            logger.debug(f"OCR background prewarm trigger: {e}")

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
        main_layout.setContentsMargins(12, 6, 12, 8)
        main_layout.setSpacing(6)

        # -------------------------------------------------------------
        # TOP HEADER BAR (Clean, Modern & Responsive)
        # -------------------------------------------------------------
        self.header_container = QWidget()
        self.header_container.setFixedHeight(48)
        self.header_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        header_bar = QHBoxLayout(self.header_container)
        header_bar.setContentsMargins(0, 0, 0, 0)
        header_bar.setSpacing(8)
        header_bar.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # 1. Hamburger Navigation Drawer Toggle (Web OSM Portal Drawer)
        self.btn_hamburger = QPushButton()
        self.btn_hamburger.setIcon(get_svg_icon(SVG_HAMBURGER_MENU, "#0f766e", 15))
        self.btn_hamburger.setIconSize(QSize(15, 15))
        self.btn_hamburger.setFixedSize(30, 30)
        self.btn_hamburger.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_hamburger.setToolTip("Toggle OSM Navigation Drawer")
        self.btn_hamburger.setStyleSheet("""
            QPushButton {
                border: 1px solid #e2e8f0;
                background-color: #ffffff;
                border-radius: 6px;
                padding: 0px;
                margin: 0px;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                border-color: #0f766e;
            }
        """)
        self.btn_hamburger.clicked.connect(self._on_hamburger_clicked)
        header_bar.addWidget(self.btn_hamburger)

        # Brand Logo & App Title (Clean standalone container)
        brand_box = QHBoxLayout()
        brand_box.setSpacing(6)
        brand_box.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        brand_icon_btn = QLabel()
        brand_icon_btn.setFixedSize(26, 26)
        brand_icon_btn.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_icon_btn.setStyleSheet("background-color: #0f766e; border-radius: 6px;")
        brand_icon_btn.setPixmap(get_svg_icon(SVG_BOOKLET, "#ffffff", 14).pixmap(14, 14))
        self.brand_lbl = QLabel("<b>OSM Portal</b> <span style='font-size: 11px; color: #6b7280; font-weight: normal;'>| Scanner Studio</span>")
        self.brand_lbl.setObjectName("brandTitle")
        self.brand_lbl.setStyleSheet("font-size: 13px; font-weight: bold; color: #111827;")
        brand_box.addWidget(brand_icon_btn)
        brand_box.addWidget(self.brand_lbl)
        header_bar.addLayout(brand_box)
        header_bar.addSpacing(2)

        # Hidden Sidebar Toggle Button kept for backward compatibility & shortcuts (Not in header navbar)
        self.btn_sidebar_toggle = QPushButton(self)
        self.btn_sidebar_toggle.setObjectName("sidebarToggleBtn")
        self.btn_sidebar_toggle.setVisible(False)
        self.btn_sidebar_toggle.clicked.connect(self._toggle_sidebar)

        # App Status Indicator Pill (retained with self parent so backend scanning logic stays intact)
        self.status_pill = QFrame(self)
        self.status_pill.setObjectName("statusPill")
        pill_layout = QHBoxLayout(self.status_pill)
        pill_layout.setContentsMargins(6, 2, 8, 2)
        pill_layout.setSpacing(5)

        self.status_dot = QLabel(self.status_pill)
        self.status_dot.setStyleSheet("color: #10b981; font-size: 12px;")
        pill_layout.addWidget(self.status_dot)

        self.conn_label = QLabel("Connecting...", self.status_pill)
        self.conn_label.setObjectName("subtleLabel")
        self.conn_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #065f46;")
        pill_layout.addWidget(self.conn_label)

        self.status_pill.setVisible(False)   # Hidden from header

        # Device Selector Group (hidden with self parent for camera backend)
        self.device_combo = QComboBox(self)
        self.device_combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.device_combo.setMinimumWidth(240)
        self.device_combo.setMaximumWidth(360)
        self.device_combo.setFixedHeight(34)
        self.device_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.device_combo.view().setMinimumWidth(320)
        self.device_combo.addItem("Scanning for CZUR devices...", None)
        self.device_combo.currentIndexChanged.connect(self._on_device_selection_changed)
        self.device_combo.setVisible(False)   # Hidden from header

        self.btn_refresh_dev = QPushButton(self)
        self.btn_refresh_dev.setIcon(_make_svg_icon(SVG_REFRESH_ICON, size=16))
        self.btn_refresh_dev.setIconSize(QSize(16, 16))
        self.btn_refresh_dev.setFixedSize(34, 34)
        self.btn_refresh_dev.setToolTip("Refresh Connected Devices")
        self.btn_refresh_dev.clicked.connect(self._probe_devices)
        self.btn_refresh_dev.setVisible(False)   # Hidden from header

        self.btn_toggle_device = QPushButton("Open Camera", self)
        self.btn_toggle_device.setFixedHeight(34)
        self.btn_toggle_device.setStyleSheet("padding: 4px 10px; font-size: 11px; font-weight: 600;")
        self.btn_toggle_device.clicked.connect(self._toggle_device_connection)
        self.btn_toggle_device.setVisible(False)   # Hidden from header

        header_bar.addStretch(1)

        # Orientation Selector (Prominent option before Scan, shown only on camera view)
        self.lbl_orient_hdr = QLabel("Orientation:")
        self.lbl_orient_hdr.setStyleSheet("color: #94a3b8; font-weight: 600; font-size: 11px;")
        self.lbl_orient_hdr.setVisible(False)
        header_bar.addWidget(self.lbl_orient_hdr)

        self.combo_orientation_header = QComboBox()
        self.combo_orientation_header.addItem("Auto (As Clicked)", "auto")
        self.combo_orientation_header.addItem("Portrait", "portrait")
        self.combo_orientation_header.addItem("Landscape", "landscape")
        self.combo_orientation_header.setFixedHeight(34)
        self.combo_orientation_header.setMinimumWidth(130)
        self.combo_orientation_header.setToolTip("Document scan orientation: Auto preserves original orientation as clicked")
        idx_hdr = self.combo_orientation_header.findData(self.scan_orientation)
        if idx_hdr != -1:
            self.combo_orientation_header.setCurrentIndex(idx_hdr)
        else:
            self.combo_orientation_header.setCurrentIndex(0)
        self.combo_orientation_header.currentIndexChanged.connect(self._on_orientation_changed)
        self.combo_orientation_header.setVisible(False)
        header_bar.addWidget(self.combo_orientation_header)

        # Quick Preview Rotation Tool (shown only on camera view)
        self.btn_rotate_preview = QPushButton()
        self.btn_rotate_preview.setIcon(get_svg_icon(SVG_REFRESH, "#0f766e", 16))
        self.btn_rotate_preview.setFixedSize(34, 34)
        self.btn_rotate_preview.setToolTip("Rotate live camera preview by 90° clockwise")
        self.btn_rotate_preview.clicked.connect(lambda: self.camera_view.rotate_view(90))
        self.btn_rotate_preview.setVisible(False)
        header_bar.addWidget(self.btn_rotate_preview)

        # Auto Scan Toggle (hidden/commented out for now)
        # self.btn_trig_auto = QPushButton("Auto Scan: OFF")
        # self.btn_trig_auto.setCheckable(True)
        # self.btn_trig_auto.setChecked(False)
        # self.btn_trig_auto.setFixedHeight(34)
        # self.btn_trig_auto.setToolTip("Toggle Auto Page-Turn Scan (Spacebar & SCAN button work anytime)")
        # self.btn_trig_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        # self.btn_trig_auto.toggled.connect(self._on_auto_turn_toggled)
        # self.btn_trig_auto.setVisible(False)
        # header_bar.addWidget(self.btn_trig_auto)

        self.chk_auto_turn = QCheckBox("Auto Page-Turn Trigger", self)
        self.chk_auto_turn.setChecked(False)
        self.chk_auto_turn.setVisible(False)
        self.chk_auto_turn.toggled.connect(self._on_auto_turn_toggled)

        # Capture Button (Prominent CTA, shown only on camera view)
        self.btn_scan = QPushButton("SCAN")
        self.btn_scan.setIcon(get_svg_icon(SVG_CAMERA, "#ffffff", 16))
        self.btn_scan.setObjectName("primaryButton")
        self.btn_scan.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.btn_scan.setMinimumWidth(95)
        self.btn_scan.setFixedHeight(34)
        self.btn_scan.setStyleSheet("""
            QPushButton#primaryButton {
                padding: 4px 14px;
                font-weight: bold;
                font-size: 12px;
            }
            QPushButton#primaryButton:disabled {
                background-color: #cbd5e1;
                color: #94a3b8;
                border: 1px solid #cbd5e1;
            }
        """)
        self.btn_scan.setToolTip("No camera connected. Connect a camera to scan.")
        self.btn_scan.clicked.connect(self.trigger_capture)
        self.btn_scan.setVisible(False)
        self.btn_scan.setEnabled(False)
        header_bar.addWidget(self.btn_scan)

        # Settings & DB Sync shortcuts preserved as internal attributes (accessible via left sidebar)
        self.btn_settings = QPushButton(self)
        self.btn_settings.setVisible(False)
        self.btn_db_sync = QPushButton(self)
        self.btn_db_sync.setVisible(False)

        # User Profile Header Component (Modern flat user profile dropdown)
        self.user_profile_widget = UserProfileWidget(self)
        self.user_profile_widget.setToolTip("Click to view user profile, permissions & accounts")
        self.user_profile_widget.clicked.connect(self._open_user_menu)
        header_bar.addWidget(self.user_profile_widget)
        self.btn_user_profile = self.user_profile_widget  # Maintain attribute compatibility

        main_layout.addWidget(self.header_container)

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
        self.sidebar_scroll.setFixedWidth(210)
        self.sidebar_scroll.setStyleSheet("QScrollArea#sidebarScrollArea { background-color: #ffffff; border: none; }")

        sidebar = QWidget()
        sidebar.setObjectName("sidebarContent")
        sidebar.setStyleSheet("QWidget#sidebarContent { background-color: #ffffff; }")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(6, 6, 6, 8)
        sidebar_layout.setSpacing(8)

        # ---------------------------------------------------------
        # Section 1: Capture Mode & Image Processing
        # ---------------------------------------------------------
        sec_mode = CollapsibleSection("Scan Mode", parent=sidebar, is_expanded=False)
        self.sec_scan_mode = sec_mode
        
        # Underlying hidden QComboBox for backward compatibility & tests (Auto Split ON by default)
        self.combo_scan_mode = QComboBox()
        self.combo_scan_mode.addItem("Single Page (Flat)", "single")
        self.combo_scan_mode.addItem("Facing Pages (Book)", "book")
        self.combo_scan_mode.setCurrentIndex(1)
        self.combo_scan_mode.setVisible(False)
        self.combo_scan_mode.currentIndexChanged.connect(self._on_scan_mode_changed)

        # Segmented / Toggle Control for Split Mode (blue center line always remains visible)
        mode_btn_row = QHBoxLayout()
        mode_btn_row.setContentsMargins(0, 2, 0, 2)
        mode_btn_row.setSpacing(4)

        self.btn_split_mode = QPushButton("Split: ON")
        self.btn_split_mode.setCheckable(True)
        self.btn_split_mode.setChecked(True)
        self.btn_split_mode.setIcon(get_svg_icon(SVG_BOOKLET, "#ffffff", 14))
        self.btn_split_mode.setToolTip(
            "Center blue guide line is always shown.\n"
            "• Split ON: Divides along the blue line into 2 halves and crops each populated page "
            "(ignores empty side when scanning 1 flat/cover page).\n"
            "• Split OFF: Captures as 1 single page without dividing into 2 halves."
        )
        self.btn_split_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_split_mode.clicked.connect(
            lambda checked: self._set_scan_mode_by_key("book" if checked else "single")
        )

        mode_btn_row.addWidget(self.btn_split_mode, 1)
        sec_mode.addLayout(mode_btn_row)

        # Expandable Fine-Tuning Drawer for Checkboxes
        self.btn_toggle_adv = QPushButton("Filters")
        self.btn_toggle_adv.setIcon(get_svg_icon(SVG_SETTINGS, "#0f766e", 14))
        self.btn_toggle_adv.setObjectName("advOptionsBtn")
        self.btn_toggle_adv.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_adv.clicked.connect(self._toggle_adv_enh_drawer)
        sec_mode.addWidget(self.btn_toggle_adv)

        self.adv_drawer = QWidget()
        adv_layout = QVBoxLayout(self.adv_drawer)
        adv_layout.setContentsMargins(2, 2, 2, 2)
        adv_layout.setSpacing(4)
        
        # Raw feed defaults: all artificial filter corrections disabled
        self.chk_auto_deskew = QCheckBox("Auto Deskew")
        self.chk_auto_deskew.setChecked(True)
        self.chk_auto_rotate_template = QCheckBox("Auto-Rotate")
        self.chk_auto_rotate_template.setChecked(self.auto_rotate_template)
        self.chk_auto_rotate_template.setToolTip("Automatically rotates page upright based on template Barcode & Page Number positions")
        self.chk_auto_rotate_template.toggled.connect(self._on_auto_rotate_toggled)
        self.chk_block_low_light = QCheckBox("Low Light Block")
        self.chk_block_low_light.setChecked(self.block_low_light)
        self.chk_block_low_light.setToolTip("Blocks camera and foot pedal capture when lighting is insufficient")
        self.chk_block_low_light.toggled.connect(self._on_block_low_light_toggled)
        self.chk_auto_crop = QCheckBox("Auto Crop")
        self.chk_auto_crop.setChecked(True)
        self.chk_flatten = QCheckBox("Flatten Curve")
        self.chk_flatten.setChecked(False)

        adv_layout.addWidget(self.chk_auto_deskew)
        adv_layout.addWidget(self.chk_auto_rotate_template)
        adv_layout.addWidget(self.chk_block_low_light)
        adv_layout.addWidget(self.chk_auto_crop)
        adv_layout.addWidget(self.chk_flatten)
        self.adv_drawer.setVisible(False)
        sec_mode.addWidget(self.adv_drawer)

        sidebar_layout.addWidget(sec_mode)

        # ---------------------------------------------------------
        # Section 2: All Scanned Pages List in Sidebar
        # ---------------------------------------------------------
        self.sidebar_pages_card = QFrame()
        self.sidebar_pages_card.setObjectName("sidebarPagesCard")
        self.sidebar_pages_card.setStyleSheet("""
            QFrame#sidebarPagesCard {
                background: #ffffff;
                border: 1px solid #e2e8e6;
                border-radius: 10px;
            }
        """)
        pages_card_layout = QVBoxLayout(self.sidebar_pages_card)
        pages_card_layout.setContentsMargins(6, 8, 6, 8)
        pages_card_layout.setSpacing(6)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(4, 2, 4, 2)
        self.lbl_sidebar_pages_title = QLabel("Pages (0)")
        self.lbl_sidebar_pages_title.setStyleSheet("color: #0f766e; font-size: 12px; font-weight: bold; background: transparent;")
        header_row.addWidget(self.lbl_sidebar_pages_title)
        header_row.addStretch()
        self.btn_clear_all_pages = QPushButton("Discard All")
        self.btn_clear_all_pages.setObjectName("btnClearAllPages")
        self.btn_clear_all_pages.setFixedHeight(22)
        self.btn_clear_all_pages.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_all_pages.setToolTip("Discard all scanned images in the gallery and reset the current booklet")
        self.btn_clear_all_pages.setStyleSheet("""
            QPushButton#btnClearAllPages {
                background-color: #fef2f2;
                color: #dc2626;
                border: 1px solid #fecaca;
                border-radius: 5px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton#btnClearAllPages:hover {
                background-color: #fee2e2;
                border-color: #f87171;
            }
            QPushButton#btnClearAllPages:disabled {
                background-color: #f8fafc;
                color: #94a3b8;
                border-color: #e2e8f0;
            }
        """)
        self.btn_clear_all_pages.setEnabled(False)
        self.btn_clear_all_pages.clicked.connect(self._on_clear_all_pages_clicked)
        header_row.addWidget(self.btn_clear_all_pages)
        pages_card_layout.addLayout(header_row)

        self.sidebar_page_list = QListWidget()
        self.sidebar_page_list.setObjectName("sidebarPageList")
        self.sidebar_page_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.sidebar_page_list.setFlow(QListWidget.Flow.TopToBottom)
        self.sidebar_page_list.setWrapping(False)
        self.sidebar_page_list.setMovement(QListWidget.Movement.Static)
        self.sidebar_page_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.sidebar_page_list.setIconSize(QSize(130, 160))
        self.sidebar_page_list.setGridSize(QSize(155, 195))
        self.sidebar_page_list.setSpacing(6)
        self.sidebar_page_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sidebar_page_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.sidebar_page_list.setMinimumHeight(420)
        self.sidebar_page_list.setStyleSheet("""
            QListWidget#sidebarPageList {
                background: #ffffff;
                border: 1px solid #e2e8e6;
                border-radius: 8px;
                outline: none;
            }
            QListWidget#sidebarPageList::item {
                background: #ffffff;
                border: 1.5px solid #e2e8e6;
                border-radius: 8px;
                color: #111827;
                font-size: 11px;
                font-weight: 600;
                padding: 4px;
                margin-bottom: 4px;
            }
            QListWidget#sidebarPageList::item:hover {
                border: 1.5px solid #0d9488;
                background: #f0fdf4;
            }
            QListWidget#sidebarPageList::item:selected {
                background: #0f766e;
                border: 1.5px solid #0d9488;
                color: #ffffff;
            }
        """)
        self.sidebar_page_list.itemClicked.connect(self._on_sidebar_page_clicked)
        self.sidebar_page_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.sidebar_page_list.customContextMenuRequested.connect(self._on_sidebar_context_menu)
        pages_card_layout.addWidget(self.sidebar_page_list, 1)

        # Compatibility attributes
        self.last_scan_card = self.sidebar_pages_card
        self.lbl_last_scan_title = self.lbl_sidebar_pages_title
        self.lbl_last_scan_img = QLabel()
        self.lbl_last_scan_img.setVisible(False)

        sidebar_layout.addWidget(self.sidebar_pages_card, 1)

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

        sidebar_layout.addStretch()

        self.sidebar_scroll.setWidget(sidebar)

        # -------------------------------------------------------------
        # -------------------------------------------------------------
        # Central Main Tabs (Preview / Gallery / OCR / Console)
        # -------------------------------------------------------------
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._on_main_tab_changed)

        # Tab Page Components (Dynamically populated based on granted permissions)
        # Camera Tab with Camera Controls Sidebar, Project Scan & On-The-Go PDF Banner
        self.camera_tab_wrapper = QWidget()
        self.camera_tab_wrapper.setObjectName("cameraTabWrapper")
        self.camera_tab_wrapper.setStyleSheet("QWidget#cameraTabWrapper { background-color: #f8fafc; }")
        cam_tab_layout = QHBoxLayout(self.camera_tab_wrapper)
        cam_tab_layout.setContentsMargins(0, 0, 0, 0)
        cam_tab_layout.setSpacing(0)

        # 1. Expanded Camera Controls Sidebar Panel
        self.sidebar_expanded_panel = QFrame()
        self.sidebar_expanded_panel.setObjectName("camSidebarExpanded")
        self.sidebar_expanded_panel.setFixedWidth(210)
        self.sidebar_expanded_panel.setStyleSheet("""
            QFrame#camSidebarExpanded {
                background-color: #ffffff;
                border-right: 1px solid #e2e8f0;
            }
        """)
        exp_layout = QVBoxLayout(self.sidebar_expanded_panel)
        exp_layout.setContentsMargins(0, 0, 0, 0)
        exp_layout.setSpacing(0)

        # Sidebar Header with Title and Collapse Button
        cam_sb_header = QFrame()
        cam_sb_header.setFixedHeight(38)
        cam_sb_header.setStyleSheet("background-color: #f8fafc; border-bottom: 1px solid #e2e8f0;")
        cam_sb_header_layout = QHBoxLayout(cam_sb_header)
        cam_sb_header_layout.setContentsMargins(8, 4, 8, 4)
        cam_sb_header_layout.setSpacing(6)

        cam_icon_lbl = QLabel()
        cam_icon_lbl.setPixmap(get_svg_icon(SVG_CAMERA, "#0f766e", 14).pixmap(14, 14))
        cam_sb_header_layout.addWidget(cam_icon_lbl)

        lbl_cam_title = QLabel("CAMERA CONTROLS")
        lbl_cam_title.setStyleSheet("font-size: 11px; font-weight: 700; color: #475569; letter-spacing: 0.5px;")
        cam_sb_header_layout.addWidget(lbl_cam_title)
        cam_sb_header_layout.addStretch()

        self.btn_cam_collapse = QPushButton()
        self.btn_cam_collapse.setObjectName("btnCamCollapse")
        self.btn_cam_collapse.setFixedSize(24, 24)
        self.btn_cam_collapse.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_cam_collapse.setToolTip("Collapse Camera Controls (Ctrl+B)")
        self.btn_cam_collapse.setIcon(get_svg_icon(SVG_CHEVRON_LEFT, "#64748b", 14))
        self.btn_cam_collapse.setIconSize(QSize(14, 14))
        self.btn_cam_collapse.setStyleSheet("""
            QPushButton#btnCamCollapse {
                border: 1px solid #cbd5e1;
                background-color: #ffffff;
                border-radius: 4px;
                padding: 0px;
            }
            QPushButton#btnCamCollapse:hover {
                background-color: #f1f5f9;
                border-color: #0f766e;
            }
        """)
        self.btn_cam_collapse.clicked.connect(self.close_sidebar)
        cam_sb_header_layout.addWidget(self.btn_cam_collapse)

        exp_layout.addWidget(cam_sb_header)
        exp_layout.addWidget(self.sidebar_scroll, 1)

        # 2. Collapsed Camera Controls Rail
        self.sidebar_collapsed_panel = QFrame()
        self.sidebar_collapsed_panel.setObjectName("camSidebarCollapsed")
        self.sidebar_collapsed_panel.setFixedWidth(34)
        self.sidebar_collapsed_panel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.sidebar_collapsed_panel.setToolTip("Click to expand Camera Controls (Ctrl+B)")
        self.sidebar_collapsed_panel.setStyleSheet("""
            QFrame#camSidebarCollapsed {
                background-color: #f8fafc;
                border-right: 1px solid #e2e8f0;
            }
            QFrame#camSidebarCollapsed:hover {
                background-color: #f1f5f9;
            }
        """)
        self.sidebar_collapsed_panel.mousePressEvent = lambda e: self.open_sidebar()

        coll_layout = QVBoxLayout(self.sidebar_collapsed_panel)
        coll_layout.setContentsMargins(4, 8, 4, 8)
        coll_layout.setSpacing(10)
        coll_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self.btn_cam_expand = QPushButton()
        self.btn_cam_expand.setObjectName("btnCamExpand")
        self.btn_cam_expand.setFixedSize(26, 26)
        self.btn_cam_expand.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_cam_expand.setToolTip("Expand Camera Controls (Ctrl+B)")
        self.btn_cam_expand.setIcon(get_svg_icon(SVG_CHEVRON_RIGHT, "#0f766e", 14))
        self.btn_cam_expand.setIconSize(QSize(14, 14))
        self.btn_cam_expand.setStyleSheet("""
            QPushButton#btnCamExpand {
                border: 1px solid #cbd5e1;
                background-color: #ffffff;
                border-radius: 4px;
                padding: 0px;
            }
            QPushButton#btnCamExpand:hover {
                background-color: #f1f5f9;
                border-color: #0f766e;
            }
        """)
        self.btn_cam_expand.clicked.connect(self.open_sidebar)
        coll_layout.addWidget(self.btn_cam_expand)

        coll_icon_lbl = QLabel()
        coll_icon_lbl.setPixmap(get_svg_icon(SVG_CAMERA, "#94a3b8", 14).pixmap(14, 14))
        coll_icon_lbl.setToolTip("Camera Controls (Click to expand)")
        coll_layout.addWidget(coll_icon_lbl)
        coll_layout.addStretch()

        # 3. Main Camera Preview & Project Scan Banner Area
        cam_main_area = QWidget()
        cam_main_area.setObjectName("camMainArea")
        cam_main_layout = QVBoxLayout(cam_main_area)
        cam_main_layout.setContentsMargins(8, 8, 8, 8)
        cam_main_layout.setSpacing(6)

        self.project_scan_banner = QFrame()
        self.project_scan_banner.setObjectName("projectScanBanner")
        self._setup_project_scan_banner()
        cam_main_layout.addWidget(self.project_scan_banner)

        self.camera_preview_stack = QStackedWidget()
        self.camera_preview_stack.setObjectName("cameraPreviewStack")

        self.camera_view = CameraPreviewWidget()
        self.camera_view.set_orientation(self.scan_orientation)
        self.camera_view.set_brightness_adjustment(self.image_brightness)
        self.camera_preview_stack.addWidget(self.camera_view)

        # Inline scanned page preview overlay/view on the same Live Camera Preview page
        self._inline_preview_idx: int = -1
        self.inline_page_preview_panel = self._build_inline_page_preview_panel()
        self.camera_preview_stack.addWidget(self.inline_page_preview_panel)
        self.camera_preview_stack.setCurrentWidget(self.camera_view)

        cam_main_layout.addWidget(self.camera_preview_stack, 1)

        cam_tab_layout.addWidget(self.sidebar_expanded_panel)
        cam_tab_layout.addWidget(self.sidebar_collapsed_panel)
        cam_tab_layout.addWidget(cam_main_area, 1)

        self.gallery_view = GalleryReviewWidget(self.doc_manager)
        self.gallery_view.export_requested.connect(self._export_pdf)
        self.ocr_view = None
        self.osm_view = OSMScannerView(self.doc_manager, parent=self)
        self.rpc_view = RPCConsoleWidget(self.sdk_client)

        # Register studio views into OSM navigation sidebar & stacked pages (Gallery & OCR pages omitted)
        cam_widget = getattr(self, "camera_tab_wrapper", None) or self.camera_view
        self.osm_view.register_studio_pages(cam_widget, None, None, self.rpc_view)

        # Register system views (Roles, Settings, DB Sync, User Profile) as dedicated standalone pages
        self.roles_view = RolesPermissionsWidget(parent=self)

        self.settings_view = SettingsWidget(self.sdk_client, self.doc_manager, parent=self)
        self.settings_view.settings_saved.connect(self._sync_settings_from_dialog)

        self.db_sync_view = DatabaseSyncWidget(parent=self)
        self.db_sync_view.sync_completed.connect(self._on_database_synced)
        self.db_sync_view.connection_changed.connect(self._on_database_synced)
        self.db_sync_view.output_drive_changed.connect(lambda _drv: self.osm_view.refresh_output_drive_from_config())

        self.profile_view = UserProfilePageView(parent=self)

        self.osm_view.register_system_pages(
            settings_widget=self.settings_view,
            db_sync_widget=self.db_sync_view,
            roles_widget=self.roles_view,
            profile_widget=self.profile_view
        )

        # Hide horizontal tab bar — navigation is handled exclusively via the left sidebar
        self.tabs.tabBar().setVisible(False)
        self.tabs.addTab(self.osm_view, "OSM Portal")
        self.tabs.setCurrentWidget(self.osm_view)

        # Initialize camera controls sidebar state (expanded inside camera tab)
        self._sidebar_user_expanded = True
        self._update_sidebar_visibility()

        self._update_scan_mode_buttons()
        self._update_auto_scan_button()
        self.refresh_sidebar_pages(select_last=True)

        main_layout.addWidget(self.tabs, 1)

        # Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready. CZUR SDK Daemon probing on 127.0.0.1:17090...")

        # Machine Identity Permanent Widget
        self.lbl_machine_id = QLabel(f"Machine: {machine_service.machine_name} [{machine_service.machine_id[:8]}...]")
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
            if hasattr(self.osm_view, "combo_paper_code"):
                self.osm_view.combo_paper_code.currentIndexChanged.connect(lambda _idx: self._sync_banner_papers())
            self._sync_banner_projects()
            self._sync_banner_papers()

        # Automatically open sidebar when camera image or gallery page image is clicked
        if hasattr(self, "camera_view") and hasattr(self.camera_view, "image_clicked"):
            self.camera_view.image_clicked.connect(self.open_sidebar)
        if hasattr(self, "gallery_view") and hasattr(self.gallery_view, "image_clicked"):
            self.gallery_view.image_clicked.connect(self.open_sidebar)

        # Synchronize gallery changes to sidebar page list and live booklet session state
        if hasattr(self, "gallery_view") and self.gallery_view:
            if hasattr(self.gallery_view, "pages_cleared"):
                self.gallery_view.pages_cleared.connect(self._on_gallery_pages_cleared)
            if hasattr(self.gallery_view, "page_deleted"):
                self.gallery_view.page_deleted.connect(self._on_gallery_page_deleted)
            if hasattr(self.gallery_view, "page_rotated"):
                self.gallery_view.page_rotated.connect(lambda: self.refresh_sidebar_pages(select_last=False))

    def _setup_project_scan_banner(self):
        """Constructs the Project Scanning & PDF On-The-Go control banner in Camera View."""
        self.project_scan_banner.setStyleSheet("""
            QFrame#projectScanBanner {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)

        banner_layout = QHBoxLayout(self.project_scan_banner)
        banner_layout.setContentsMargins(14, 8, 14, 8)
        banner_layout.setSpacing(10)

        # Status indicator dot
        self.lbl_banner_dot = QLabel("●")
        self.lbl_banner_dot.setStyleSheet("color: #0f766e; font-size: 14px; background: transparent;")
        banner_layout.addWidget(self.lbl_banner_dot)

        # Info text column
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.lbl_banner_title = QLabel("Mode: Standard Scanning (Scan first, then generate PDF)")
        self.lbl_banner_title.setStyleSheet("font-weight: 700; font-size: 12.5px; color: #0f172a; background: transparent;")
        self.lbl_banner_detail = QLabel("Pages are scanned into the gallery. Export PDF anytime from gallery or sidebar.")
        self.lbl_banner_detail.setStyleSheet("font-size: 11px; color: #64748b; background: transparent;")
        info_col.addWidget(self.lbl_banner_title)
        info_col.addWidget(self.lbl_banner_detail)
        banner_layout.addLayout(info_col, 1)

        banner_combo_style = f"""
            QComboBox#comboBannerProject, QComboBox#comboBannerPaper {{
                background-color: #ffffff;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 28px 4px 10px;
                font-size: 12px;
                font-weight: 500;
                min-height: 32px;
                max-height: 32px;
            }}
            QComboBox#comboBannerProject:hover, QComboBox#comboBannerPaper:hover {{
                border-color: #0f766e;
                background-color: #f8fafc;
            }}
            QComboBox#comboBannerProject:focus, QComboBox#comboBannerPaper:focus {{
                border: 1.5px solid #0f766e;
                background-color: #ffffff;
            }}
            QComboBox#comboBannerProject:disabled, QComboBox#comboBannerPaper:disabled {{
                background-color: #f8fafc;
                color: #64748b;
                border: 1px solid #e2e8f0;
            }}
            QComboBox#comboBannerProject::drop-down, QComboBox#comboBannerPaper::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border: none;
                background: transparent;
            }}
            QComboBox#comboBannerProject::down-arrow, QComboBox#comboBannerPaper::down-arrow {{
                image: url({CHEVRON_DOWN_LIGHT});
                width: 13px;
                height: 13px;
            }}
            QComboBox#comboBannerProject::down-arrow:hover, QComboBox#comboBannerPaper::down-arrow:hover {{
                image: url({CHEVRON_DOWN_LIGHT_HOVER});
            }}
            QComboBox#comboBannerProject::down-arrow:disabled, QComboBox#comboBannerPaper::down-arrow:disabled {{
                image: url({CHEVRON_DOWN_LIGHT_DISABLED});
            }}
            QComboBox#comboBannerProject QAbstractItemView, QComboBox#comboBannerPaper QAbstractItemView {{
                background-color: #ffffff;
                color: #0f172a;
                border: 1px solid #e2e8e6;
                border-radius: 6px;
                selection-background-color: #f0fdf4;
                selection-color: #0f766e;
                padding: 4px;
                outline: none;
            }}
        """

        # Quick Project Selector right in Camera Preview banner
        self.lbl_banner_proj = QLabel("Project:")
        self.lbl_banner_proj.setStyleSheet("font-weight: 700; font-size: 11px; color: #475569; letter-spacing: 0.3px; background: transparent; margin-left: 4px;")
        banner_layout.addWidget(self.lbl_banner_proj)

        self.combo_banner_project = QComboBox()
        self.combo_banner_project.setObjectName("comboBannerProject")
        self.combo_banner_project.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.combo_banner_project.setMinimumWidth(110)
        self.combo_banner_project.setMaximumWidth(190)
        self.combo_banner_project.setToolTip("Select active examination project")
        self.combo_banner_project.setStyleSheet(banner_combo_style)
        self.combo_banner_project.currentIndexChanged.connect(self._on_banner_project_changed)
        banner_layout.addWidget(self.combo_banner_project)

        # Quick Paper Code Selector right in Camera Preview banner
        self.lbl_banner_paper = QLabel("Paper Code:")
        self.lbl_banner_paper.setStyleSheet("font-weight: 700; font-size: 11px; color: #475569; letter-spacing: 0.3px; background: transparent; margin-left: 4px;")
        banner_layout.addWidget(self.lbl_banner_paper)

        self.combo_banner_paper = QComboBox()
        self.combo_banner_paper.setObjectName("comboBannerPaper")
        self.combo_banner_paper.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.combo_banner_paper.setMinimumWidth(130)
        self.combo_banner_paper.setMaximumWidth(220)
        self.combo_banner_paper.setToolTip("Select active paper code for scanning")
        self.combo_banner_paper.setStyleSheet(banner_combo_style)
        self.combo_banner_paper.currentIndexChanged.connect(self._on_banner_paper_changed)
        banner_layout.addWidget(self.combo_banner_paper)

        if hasattr(self, "osm_view") and hasattr(self.osm_view, "combo_project_select"):
            self.osm_view.combo_project_select.currentIndexChanged.connect(lambda _idx: self._sync_banner_projects())
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "combo_paper_code"):
            self.osm_view.combo_paper_code.currentIndexChanged.connect(lambda _idx: self._sync_banner_papers())

        # Standard Mode Action Button
        self.btn_banner_config_project = QPushButton("Start Project Scan")
        self.btn_banner_config_project.setIcon(get_svg_icon(SVG_PLAY_SCAN, "#ffffff", 14))
        self.btn_banner_config_project.setObjectName("btnBannerConfigProject")
        self.btn_banner_config_project.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_config_project.setToolTip("Configure template & start continuous PDF on-the-go scanning")
        self.btn_banner_config_project.setStyleSheet("""
            QPushButton#btnBannerConfigProject {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 600;
                font-size: 12px;
                padding: 0 16px;
                border: none;
                border-radius: 6px;
                min-height: 32px;
                max-height: 32px;
            }
            QPushButton#btnBannerConfigProject:hover {
                background-color: #0d655e;
            }
            QPushButton#btnBannerConfigProject:pressed {
                background-color: #065f46;
            }
        """)
        self.btn_banner_config_project.clicked.connect(self._on_banner_configure_or_start_project)
        banner_layout.addWidget(self.btn_banner_config_project)

        # Active Session Action Buttons (initially hidden)
        self.btn_banner_correct = QPushButton("Correct Page")
        self.btn_banner_correct.setObjectName("btnBannerCorrect")
        self.btn_banner_correct.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_correct.setStyleSheet("""
            QPushButton#btnBannerCorrect {
                background-color: #dc2626;
                color: #ffffff;
                font-weight: 600;
                font-size: 12px;
                padding: 0 14px;
                border: none;
                border-radius: 6px;
                min-height: 32px;
                max-height: 32px;
            }
            QPushButton#btnBannerCorrect:hover {
                background-color: #b91c1c;
            }
            QPushButton#btnBannerCorrect:pressed {
                background-color: #991b1b;
            }
        """)
        self.btn_banner_correct.setVisible(False)
        self.btn_banner_correct.clicked.connect(self._on_banner_correct_clicked)
        banner_layout.addWidget(self.btn_banner_correct)

        self.btn_banner_finalize = QPushButton("Finalize Save PDF")
        self.btn_banner_finalize.setIcon(get_svg_icon(SVG_SAVE, "#ffffff", 14))
        self.btn_banner_finalize.setObjectName("btnBannerFinalize")
        self.btn_banner_finalize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_finalize.setStyleSheet("""
            QPushButton#btnBannerFinalize {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 600;
                font-size: 12px;
                padding: 0 16px;
                border: none;
                border-radius: 6px;
                min-height: 32px;
                max-height: 32px;
            }
            QPushButton#btnBannerFinalize:hover {
                background-color: #0d655e;
            }
            QPushButton#btnBannerFinalize:pressed {
                background-color: #065f46;
            }
            QPushButton#btnBannerFinalize:disabled {
                background-color: #cbd5e1;
                color: #64748b;
            }
        """)
        self.btn_banner_finalize.clicked.connect(self._on_banner_finalize_clicked)
        self.btn_banner_finalize.setEnabled(False)
        self.btn_banner_finalize.setVisible(False)
        banner_layout.addWidget(self.btn_banner_finalize)

        self.btn_banner_view_table = QPushButton("Live Table")
        self.btn_banner_view_table.setIcon(get_svg_icon(SVG_AUDIT, "#0f766e", 14))
        self.btn_banner_view_table.setObjectName("btnBannerViewTable")
        self.btn_banner_view_table.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_view_table.setStyleSheet("""
            QPushButton#btnBannerViewTable {
                background-color: #ffffff;
                color: #334155;
                font-weight: 600;
                font-size: 12px;
                padding: 0 14px;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                min-height: 32px;
                max-height: 32px;
            }
            QPushButton#btnBannerViewTable:hover {
                background-color: #f8fafc;
                border-color: #0f766e;
                color: #0f766e;
            }
            QPushButton#btnBannerViewTable:pressed {
                background-color: #f1f5f9;
            }
        """)
        self.btn_banner_view_table.clicked.connect(self._on_banner_view_table)
        self.btn_banner_view_table.setVisible(False)
        banner_layout.addWidget(self.btn_banner_view_table)

        self.btn_banner_stop_session = QPushButton("Stop Session")
        self.btn_banner_stop_session.setObjectName("btnBannerStopSession")
        self.btn_banner_stop_session.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_stop_session.setStyleSheet("""
            QPushButton#btnBannerStopSession {
                background-color: #dc2626;
                color: #ffffff;
                font-weight: 600;
                font-size: 12px;
                padding: 0 16px;
                border: none;
                border-radius: 6px;
                min-height: 32px;
                max-height: 32px;
            }
            QPushButton#btnBannerStopSession:hover {
                background-color: #b91c1c;
            }
            QPushButton#btnBannerStopSession:pressed {
                background-color: #991b1b;
            }
        """)
        self.btn_banner_stop_session.clicked.connect(lambda: self.osm_view._stop_live_scan_session())
        self.btn_banner_stop_session.setVisible(False)
        banner_layout.addWidget(self.btn_banner_stop_session)

        self._sync_banner_projects()
        self._sync_banner_papers()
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
        self._sync_banner_papers()

    def _sync_banner_papers(self):
        """Syncs the Camera View paper code selector with OSMScannerView's paper code list."""
        if not hasattr(self, "combo_banner_paper") or not hasattr(self, "osm_view"):
            return
        src_combo = getattr(self.osm_view, "combo_paper_code", None)
        if src_combo is None:
            return
        self.combo_banner_paper.blockSignals(True)
        self.combo_banner_paper.clear()
        for i in range(src_combo.count()):
            self.combo_banner_paper.addItem(src_combo.itemText(i), src_combo.itemData(i))
        curr_data = src_combo.currentData()
        if curr_data is not None:
            idx = self.combo_banner_paper.findData(curr_data)
            if idx != -1:
                self.combo_banner_paper.setCurrentIndex(idx)
        elif src_combo.currentIndex() >= 0:
            self.combo_banner_paper.setCurrentIndex(src_combo.currentIndex())
        self.combo_banner_paper.blockSignals(False)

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
        self._sync_banner_papers()
        self.status_bar.showMessage(f"Selected project: {self.combo_banner_project.currentText()}", 3000)

    def _on_banner_paper_changed(self, index: int):
        """Propagates paper code selection from Camera View banner to OSMScannerView."""
        if index < 0 or not hasattr(self, "osm_view"):
            return
        src_combo = getattr(self.osm_view, "combo_paper_code", None)
        if src_combo is None:
            return
        paper_id = self.combo_banner_paper.itemData(index)
        idx = src_combo.findData(paper_id) if paper_id is not None else index
        if idx != -1 and src_combo.currentIndex() != idx:
            src_combo.setCurrentIndex(idx)
        self.status_bar.showMessage(f"Selected paper: {self.combo_banner_paper.currentText()}", 3000)

    def _update_ocr_toggle_ui(self, mode_or_val):
        """Updates the banner Sequence OCR toggle button styling and text for all 3 modes."""
        if not hasattr(self, "btn_banner_toggle_ocr"):
            return

        if isinstance(mode_or_val, bool):
            mode = "on_scan" if mode_or_val else "off"
        else:
            mode = str(mode_or_val).lower().strip()

        base_style = """
            font-weight: 600;
            font-size: 12px;
            padding: 0 14px;
            border-radius: 6px;
            min-height: 32px;
            max-height: 32px;
        """

        if mode == "on_scan":
            self.btn_banner_toggle_ocr.setText("OCR: On Every Scan")
            self.btn_banner_toggle_ocr.setIcon(get_svg_icon(SVG_OCR, "#ffffff", 14))
            self.btn_banner_toggle_ocr.setToolTip("Mode: On Sequence (Real-time page check after every scan). Click to switch to 'On Booklet Complete'.")
            self.btn_banner_toggle_ocr.setStyleSheet(f"""
                QPushButton {{
                    background-color: #0f766e;
                    color: #ffffff;
                    border: none;
                    {base_style}
                }}
                QPushButton:hover {{
                    background-color: #0d655e;
                }}
                QPushButton:pressed {{
                    background-color: #065f46;
                }}
            """)
        elif mode == "after_booklet":
            self.btn_banner_toggle_ocr.setText("OCR: On Booklet Complete")
            self.btn_banner_toggle_ocr.setIcon(get_svg_icon(SVG_AUDIT, "#ffffff", 14))
            self.btn_banner_toggle_ocr.setToolTip("Mode: Batch Verification (Fast continuous scanning; sequence verified on completion). Click to turn OFF.")
            self.btn_banner_toggle_ocr.setStyleSheet(f"""
                QPushButton {{
                    background-color: #2563eb;
                    color: #ffffff;
                    border: none;
                    {base_style}
                }}
                QPushButton:hover {{
                    background-color: #1d4ed8;
                }}
                QPushButton:pressed {{
                    background-color: #1e40af;
                }}
            """)
        else:
            self.btn_banner_toggle_ocr.setText("OCR: OFF (Disabled)")
            self.btn_banner_toggle_ocr.setIcon(QIcon())
            self.btn_banner_toggle_ocr.setToolTip("Mode: Sequence OCR Disabled (OFF). Click to switch to 'On Every Scan'.")
            self.btn_banner_toggle_ocr.setStyleSheet(f"""
                QPushButton {{
                    background-color: #ffffff;
                    color: #475569;
                    border: 1px solid #cbd5e1;
                    {base_style}
                }}
                QPushButton:hover {{
                    background-color: #f8fafc;
                    border-color: #0f766e;
                    color: #0f766e;
                }}
                QPushButton:pressed {{
                    background-color: #f1f5f9;
                }}
            """)

    def _on_banner_toggle_ocr_clicked(self):
        """Cycles Sequence OCR mode: on_scan -> after_booklet -> off -> on_scan."""
        curr_mode = "on_scan"
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_ocr_validation_mode"):
            curr_mode = self.osm_view._get_ocr_validation_mode()
        elif hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_ocr_val"):
            curr_mode = "on_scan" if self.osm_view.chk_enable_ocr_val.isChecked() else "off"

        # Cycle to next mode
        if curr_mode == "on_scan":
            new_mode = "after_booklet"
            msg = "Sequence OCR mode set to: After Booklet Completed (Fast continuous scanning; sequence verified on completion)"
        elif curr_mode == "after_booklet":
            new_mode = "off"
            msg = "Sequence OCR is now OFF (Continuous fast scanning without sequence verification)"
        else:
            new_mode = "on_scan"
            msg = "Sequence OCR mode set to: On Every Scan (Real-time page number check)"

        if hasattr(self, "osm_view") and hasattr(self.osm_view, "set_ocr_validation_mode"):
            self.osm_view.set_ocr_validation_mode(new_mode)
        elif hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_ocr_val"):
            self.osm_view.chk_enable_ocr_val.setChecked(new_mode != "off")

        self._update_ocr_toggle_ui(new_mode)
        self.status_bar.showMessage(msg, 4500)

    def _update_banner_ui_standard(self):
        """Renders banner in standard scan mode (first scan, then generate PDF)."""
        self.project_scan_banner.setStyleSheet("""
            QFrame#projectScanBanner {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        self.lbl_banner_dot.setStyleSheet("color: #0f766e; font-size: 14px; background: transparent;")
        self.lbl_banner_title.setText("<span style='font-size: 12.5px; font-weight: 700; color: #0f172a;'>Mode: Standard Scanning</span> <span style='font-size: 11px; color: #64748b;'>(Scan first, then generate PDF)</span>")
        self.lbl_banner_detail.setText("<span style='font-size: 11px; color: #64748b;'>Pages are scanned into the gallery. Export PDF anytime from gallery or sidebar.</span>")
        self.btn_banner_config_project.setVisible(True)
        if hasattr(self, "lbl_banner_proj"):
            self.lbl_banner_proj.setVisible(True)
        if hasattr(self, "combo_banner_project"):
            self.combo_banner_project.setVisible(True)
            self.combo_banner_project.setEnabled(True)
        if hasattr(self, "lbl_banner_paper"):
            self.lbl_banner_paper.setVisible(True)
        if hasattr(self, "combo_banner_paper"):
            self.combo_banner_paper.setVisible(True)
            self.combo_banner_paper.setEnabled(True)
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_ocr_validation_mode"):
            self._update_ocr_toggle_ui(self.osm_view._get_ocr_validation_mode())
        elif hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_ocr_val"):
            self._update_ocr_toggle_ui(self.osm_view.chk_enable_ocr_val.isChecked())
        self._update_scan_button_state()
        self.btn_banner_finalize.setEnabled(False)
        self.btn_banner_finalize.setVisible(False)
        self.btn_banner_correct.setVisible(False)
        self.btn_banner_view_table.setVisible(False)
        self.btn_banner_stop_session.setVisible(False)

    def _update_banner_ui_active(self, session_data: dict):
        """Renders banner in active project scan mode (create PDF on the go) matching software standards."""
        proj_name = session_data.get("project_name", "Project")
        paper_name = session_data.get("paper_name", "")
        tot = session_data.get("total_pages", 32)
        pdf_fn = session_data.get("pdf_filename", "draft.pdf")

        # Standard pure white card with subtle teal active accent indicator
        self.project_scan_banner.setStyleSheet("""
            QFrame#projectScanBanner {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-left: 4px solid #0f766e;
                border-radius: 8px;
            }
        """)
        self.lbl_banner_dot.setStyleSheet("color: #16a34a; font-size: 14px; background: transparent;")
        paper_info = f" <span style='color: #64748b; font-weight: normal;'>| Paper:</span> <b style='color: #0f172a;'>{paper_name}</b>" if paper_name else ""
        bundle_val = (session_data.get("bundle_no") if isinstance(session_data, dict) else None) or (self.osm_view._get_active_bundle_no() if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_bundle_no") else None)
        bundle_info = f" <span style='color: #64748b; font-weight: normal;'>| Bundle:</span> <b style='color: #0f766e;'>{bundle_val}</b>" if bundle_val else ""
        self.lbl_banner_title.setText(
            f"<span style='color: #0f766e; font-weight: 700; font-size: 12.5px;'>Project Scan Active:</span> "
            f"<b style='color: #0f172a; font-size: 12.5px;'>{proj_name}</b>{paper_info}{bundle_info}"
        )
        scanned_cnt = len(getattr(getattr(self, "osm_view", None), "live_booklet_images", []))
        self.lbl_banner_detail.setText(
            f"<span style='color: #64748b;'><b>PDF On-The-Go:</b> <b style='color: #0f766e;'>{scanned_cnt} / {tot}</b> pages scanned  •  "
            f"Draft: <span style='color: #334155; font-weight: 600;'>{pdf_fn}</span></span>"
        )

        self.btn_banner_config_project.setVisible(False)
        if hasattr(self, "lbl_banner_proj"):
            self.lbl_banner_proj.setVisible(False)
        if hasattr(self, "combo_banner_project"):
            if hasattr(self, "_sync_banner_projects"):
                self._sync_banner_projects()
            self.combo_banner_project.setEnabled(False)
            self.combo_banner_project.setVisible(False)
        if hasattr(self, "lbl_banner_paper"):
            self.lbl_banner_paper.setVisible(False)
        if hasattr(self, "combo_banner_paper"):
            if hasattr(self, "_sync_banner_papers"):
                self._sync_banner_papers()
            self.combo_banner_paper.setEnabled(False)
            self.combo_banner_paper.setVisible(False)
        self.btn_banner_finalize.setVisible(True)
        self._update_finalize_button_state()
        self.btn_banner_view_table.setVisible(False)
        self.btn_banner_stop_session.setVisible(True)
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_ocr_validation_mode"):
            self._update_ocr_toggle_ui(self.osm_view._get_ocr_validation_mode())
        elif hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_ocr_val"):
            self._update_ocr_toggle_ui(self.osm_view.chk_enable_ocr_val.isChecked())
        self._update_scan_button_state()

        # Ensure facing-spread templates enable Split ON without forcing Split OFF on other templates
        if hasattr(self, "combo_scan_mode") and hasattr(self, "osm_view"):
            tpl = self.osm_view._get_active_template_config() if hasattr(self.osm_view, "_get_active_template_config") else {}
            is_two = (tpl.get("pages_per_image") == 2 or tpl.get("page_layout") == "facing_spread" or tpl.get("auto_split_facing"))
            if is_two:
                idx_m = self.combo_scan_mode.findData("book")
                if idx_m >= 0 and self.combo_scan_mode.currentIndex() != idx_m:
                    self.combo_scan_mode.blockSignals(True)
                    self.combo_scan_mode.setCurrentIndex(idx_m)
                    self.combo_scan_mode.blockSignals(False)
            self._update_scan_mode_buttons()

    def _on_banner_configure_or_start_project(self):
        """Triggered from banner: verifies configuration and starts on-the-go scanning session."""
        if not hasattr(self, "osm_view"):
            return
        is_valid, err_msg = self.osm_view.validate_active_configuration()
        if not is_valid:
            QMessageBox.information(
                self, "Project Configuration Required",
                f"Please configure the project before starting on-the-go scanning:\n\n{err_msg}\n\nNavigating to Project Configuration now..."
            )
            self.tabs.setCurrentWidget(self.osm_view)
            self.osm_view.switch_to_page(self.osm_view.tab_config)
            if hasattr(self.osm_view, "project_stack"):
                self.osm_view.project_stack.setCurrentIndex(1)
        else:
            self.osm_view._start_live_scan_session()

    def _on_banner_view_table(self):
        """Navigates to PDF Audit Records when invoked."""
        if hasattr(self, "osm_view"):
            self.tabs.setCurrentWidget(self.osm_view)
            self.osm_view.switch_to_page(self.osm_view.tab_records)

    def _update_finalize_button_state(self):
        """Enables Finalize Save PDF only when pages exist and zero unresolved booklet errors remain."""
        if not hasattr(self, "btn_banner_finalize"):
            return
        gallery_cnt = len(getattr(getattr(self, "doc_manager", None), "pages", []) or [])
        live_cnt = len(getattr(getattr(self, "osm_view", None), "live_booklet_images", []) or [])
        has_pages = (gallery_cnt > 0) or (live_cnt > 0)
        unresolved = []
        err_fn = getattr(getattr(self, "osm_view", None), "_get_unresolved_pdf_creation_errors", None)
        if callable(err_fn):
            try:
                res = err_fn(include_visual_duplicates=False)
                if isinstance(res, list):
                    unresolved = res
            except Exception:
                unresolved = []
        can_finalize = has_pages and (len(unresolved) == 0)
        self.btn_banner_finalize.setEnabled(can_finalize)
        self.btn_banner_finalize.setCursor(
            Qt.CursorShape.PointingHandCursor if can_finalize else Qt.CursorShape.ForbiddenCursor
        )
        if not has_pages:
            tip = "No pages in gallery. Scan at least one page to finalize PDF."
        elif unresolved:
            tip = (
                f"Cannot create PDF while {len(unresolved)} error(s) remain: "
                f"{'; '.join(unresolved[:3])}"
            )
        else:
            tip = "Finalize and save booklet PDF"
        self.btn_banner_finalize.setToolTip(tip)

    def _on_banner_finalize_clicked(self):
        self._update_finalize_button_state()
        if not self.btn_banner_finalize.isEnabled():
            err_fn = getattr(getattr(self, "osm_view", None), "_get_unresolved_pdf_creation_errors", None)
            unresolved = err_fn(include_visual_duplicates=False) if callable(err_fn) else []
            if isinstance(unresolved, list) and unresolved:
                QMessageBox.warning(
                    self,
                    "Cannot Create PDF — Unresolved Errors",
                    "Please resolve all remaining error(s) before creating the PDF:\n\n• "
                    + "\n• ".join(unresolved[:5]),
                )
            return
        if hasattr(self, "osm_view"):
            self.osm_view._compile_live_booklet()

    def _on_banner_correct_clicked(self):
        """Opens sequence correction dialog for the active sequence error or booklet correction."""
        if hasattr(self, "_last_sequence_error_data") and self._last_sequence_error_data:
            if hasattr(self, "osm_view"):
                self.osm_view.show_sequence_correction_dialog(self._last_sequence_error_data, parent=self)
        elif hasattr(self, "osm_view"):
            self.osm_view.open_page_correction_workflow()

    def _on_osm_session_started(self, data: dict):
        self._clear_last_scan_fingerprint()
        self._update_banner_ui_active(data)
        if hasattr(self, "camera_tab_wrapper"):
            self.switch_main_tab_widget(self.camera_tab_wrapper)
        self.status_bar.showMessage(f"Project Scan Active: {data.get('project_name')} — Scan pages to build PDF on the go!", 5000)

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
        ocr_txt = "<i style='color: #0f766e;'>Checking sequence...</i>" if ocr_on else "<span style='color: #64748b;'><b>Sequence OCR: OFF</b></span>"
        self.lbl_banner_detail.setText(
            f"<span style='color: #64748b;'><b>PDF On-The-Go:</b> <b style='color: #0f766e;'>{p_idx} / {tot}</b> pages scanned  •  "
            f"Page {p_idx} written to PDF  •  {ocr_txt}</span>"
        )
        self.status_bar.showMessage(f"Page {p_idx}/{tot} scanned & written to PDF on the go! {'Checking sequence...' if ocr_on else 'Sequence OCR: OFF'}")
        self._update_finalize_button_state()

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
                f"<span style='color: #dc2626; font-weight: bold;'>[!] Page {scan_idx} Sequence Alert:</span> "
                f"<span style='color: #b91c1c; font-weight: 600;'>{status}</span>  •  Draft PDF On-The-Go Active"
            )
            self.status_bar.showMessage(f"[!] SEQUENCE WARNING on Page {scan_idx}: {status}", 9000)
            if hasattr(self, "btn_banner_correct"):
                self.btn_banner_correct.setVisible(True)
            try:
                import winsound
                winsound.Beep(850, 250)
            except Exception:
                pass

            # Automatic Popup with Image for Sequence Correction (skip partial spread alerts until batch finishes)
            enable_corr = True
            if hasattr(self, "osm_view") and hasattr(self.osm_view, "chk_enable_manual_correction"):
                enable_corr = self.osm_view.chk_enable_manual_correction.isChecked()
            if data.get("force_popup") or seq_error_type == "DUPLICATE":
                enable_corr = True
            if (
                enable_corr
                and not data.get("batch_pending")
                and not data.get("suppress_popup")
                and hasattr(self, "osm_view")
            ):
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(100, lambda d=data: self.osm_view.show_sequence_correction_dialog(d, parent=self))
        elif det_page is not None and is_seq_valid:
            if hasattr(self, "btn_banner_correct"):
                self.btn_banner_correct.setVisible(False)
            self.lbl_banner_detail.setText(
                f"<span style='color: #64748b;'><b>PDF On-The-Go:</b> <b style='color: #0f766e;'>{scan_idx} / {tot}</b> pages scanned  •  "
                f"<span style='color: #15803d; font-weight: 600;'>[OK] Page {det_page} in sequence</span></span>"
            )
            self.status_bar.showMessage(f"✓ Scan {scan_idx} verified (Page {det_page} in sequence). Ready for next page.")
        elif is_skipped or "COVER_PAGE" in status:
            self.lbl_banner_detail.setText(
                f"<span style='color: #64748b;'><b>PDF On-The-Go:</b> <b style='color: #0f766e;'>{scan_idx} / {tot}</b> pages scanned  •  "
                f"<span style='color: #0f766e; font-weight: 600;'>Cover Page (Skipped per configuration)</span></span>"
            )
        self._update_finalize_button_state()

    def _on_osm_session_finalized(self, data: dict):
        self._clear_last_scan_fingerprint()
        if hasattr(self, "btn_banner_correct"):
            self.btn_banner_correct.setVisible(False)
        # Ensure gallery, sidebar page list, and OCR preview reflect cleared post-PDF state
        self._close_inline_page_preview()
        if hasattr(self, "doc_manager") and self.doc_manager and len(self.doc_manager.pages) > 0:
            self.doc_manager.clear_project()
        if hasattr(self, "gallery_view") and self.gallery_view:
            self.gallery_view.refresh_gallery()
        if hasattr(self, "refresh_sidebar_pages"):
            self.refresh_sidebar_pages(select_last=False)
        if hasattr(self, "ocr_view") and self.ocr_view:
            self.ocr_view.load_page(0)
        # Keep the On-The-Go PDF session open for the next booklet
        pdf_path = data.get("pdf_path", "")
        pdf_name = os.path.basename(pdf_path) if pdf_path else "booklet.pdf"
        tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") else {}
        tot = int(tpl.get("total_pages", 32))
        self.lbl_banner_detail.setText(
            f"<span style='color: #64748b;'><b>PDF On-The-Go:</b> <b style='color: #0f766e;'>0 / {tot}</b> pages scanned  •  Saved <span style='color: #334155; font-weight: 600;'>{pdf_name}</span>  •  Ready for next booklet</span>"
        )
        self.status_bar.showMessage(f"[OK] Booklet finalized ({pdf_name})! On-The-Go session remains open for next booklet.", 6000)
        self._update_finalize_button_state()

    def _on_devices_updated(self, devices: List[Dict[str, Any]]):
        if devices and not (self.sdk_client.is_video_running or self.sdk_client._cv_running):
            self._probe_devices()

    def _setup_shortcuts(self):
        # Toggle Left Control Sidebar Shortcut (Ctrl+B)
        shortcut_side = QShortcut(QKeySequence("Ctrl+B"), self)
        shortcut_side.activated.connect(self._toggle_sidebar)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if (
                hasattr(self, "camera_preview_stack")
                and hasattr(self, "inline_page_preview_panel")
                and self.camera_preview_stack.currentWidget() is self.inline_page_preview_panel
            ):
                self._close_inline_page_preview()
                return
        if event.key() == Qt.Key.Key_Space:
            if not self.has_active_camera():
                self.status_bar.showMessage("[!] Cannot scan: No active camera connected to this PC.")
                return
            self.trigger_capture()
            return
        super().keyPressEvent(event)

    def _set_conn_status(self, text: str, color: str = "#22c55e"):
        """Safely updates connection status pill without throwing if UI elements are hidden or recreated."""
        try:
            if hasattr(self, "conn_label") and self.conn_label:
                self.conn_label.setText(text)
        except (RuntimeError, Exception):
            pass
        try:
            if hasattr(self, "status_dot") and self.status_dot:
                self.status_dot.setStyleSheet(f"color: {color}; font-size: 14px;")
        except (RuntimeError, Exception):
            pass

    def _on_sdk_connected(self, connected: bool, message: str):
        if connected:
            self._set_conn_status("Online (SDK)", "#22c55e")
            self.status_bar.showMessage("Connected to CZUR SDK Daemon. Hardware button ready.")
            self._probe_devices()
        else:
            # Resilient check: Do not mark Offline if USB camera is streaming or ready
            if self.sdk_client._cv_running or self.sdk_client.is_video_running:
                self._set_conn_status("Online", "#22c55e")
            elif hasattr(self, "device_combo") and self.device_combo.count() > 0 and self.device_combo.currentData() is not None:
                self._set_conn_status("Ready (USB)", "#22c55e")
            else:
                self._set_conn_status("Offline", "#ef4444")
                self.status_bar.showMessage(f"Device status: {message}")

    def _on_ping_updated(self, latency_ms: float):
        self.camera_view.set_latency(latency_ms)

    def _on_device_selection_changed(self, index: int):
        if index < 0:
            return
        self.device_combo.setToolTip(self.device_combo.itemText(index))
        data = self.device_combo.itemData(index)
        if not data:
            # Selected "No Camera Detected"
            if self.sdk_client._cv_running or self.sdk_client.is_video_running:
                self.sdk_client.stop_cv_camera()
                self.sdk_client.stop_video_stream()
            self.last_frame_raw = None
            self._set_conn_status("Offline", "#ef4444")
            if hasattr(self, "camera_view"):
                self.camera_view.set_camera_offline(True, "No Camera Connected\nPlease connect a CZUR scanner or webcam.")
            self._update_scan_button_state()
        else:
            # Switch to newly selected camera
            if self.sdk_client._cv_running or self.sdk_client.is_video_running:
                self.sdk_client.stop_cv_camera()
                self.sdk_client.stop_video_stream()
                QTimer.singleShot(250, self._auto_start_stream)
            else:
                self._update_scan_button_state()

    def _probe_devices(self):
        # Prevent wiping combo box if camera is actively streaming or already probing
        if self._is_probing or self.sdk_client._cv_running or self.sdk_client.is_video_running:
            return
        self._is_probing = True
        try:
            self.device_combo.blockSignals(True)
            self.device_combo.clear()

            dev_info = classify_camera_devices()
            czur_devices = dev_info["czur_devices"]
            physical_webcams = dev_info["physical_webcams"]
            virtual_cameras = dev_info["virtual_cameras"]
            has_physical = dev_info["has_physical_camera"]

            cam_icon_primary = get_svg_icon(SVG_CAMERA, "#0f766e", 16)
            cam_icon_sec = get_svg_icon(SVG_CAMERA, "#64748b", 16)
            cam_icon_offline = get_svg_icon(SVG_CAMERA, "#94a3b8", 16)

            if has_physical:
                # Add CZUR hardware scanners first (Primary)
                for dev in czur_devices:
                    name = dev["name"]
                    idx = dev["index"]
                    self.device_combo.addItem(
                        cam_icon_primary,
                        f"{name} - Camera {idx} (CZUR Scanner)",
                        {"type": "direct_cv", "index": idx, "width": 1920, "height": 1080, "is_czur": True, "is_virtual": False}
                    )
                # Add real physical webcams (Secondary)
                for dev in physical_webcams:
                    name = dev["name"]
                    idx = dev["index"]
                    self.device_combo.addItem(
                        cam_icon_sec,
                        f"{name} (Camera {idx})",
                        {"type": "direct_cv", "index": idx, "width": 1280, "height": 720, "is_czur": False, "is_virtual": False}
                    )
                # Add virtual cameras if any as auxiliary options at the end
                for dev in virtual_cameras:
                    name = dev["name"]
                    idx = dev["index"]
                    self.device_combo.addItem(
                        cam_icon_offline,
                        f"[Virtual] {name} (Camera {idx})",
                        {"type": "direct_cv", "index": idx, "width": 1280, "height": 720, "is_czur": False, "is_virtual": True}
                    )
                self.device_combo.setCurrentIndex(0)
                selected_text = self.device_combo.currentText()
                self._set_conn_status("Ready (USB)", "#22c55e")
                self.status_bar.showMessage(f"Scanner ready: {selected_text}")
                QTimer.singleShot(200, self._auto_start_stream)
            else:
                # No physical camera or CZUR scanner detected on this computer!
                self.device_combo.addItem(cam_icon_offline, "No Camera Detected", None)
                for dev in virtual_cameras:
                    name = dev["name"]
                    idx = dev["index"]
                    self.device_combo.addItem(
                        cam_icon_offline,
                        f"[Virtual - Standby] {name} (Camera {idx})",
                        {"type": "direct_cv", "index": idx, "width": 1280, "height": 720, "is_czur": False, "is_virtual": True}
                    )
                self.device_combo.setCurrentIndex(0)
                self._set_conn_status("Offline", "#ef4444")
                self.status_bar.showMessage("No camera detected on this PC. Please connect a CZUR scanner or webcam.")
                if hasattr(self, "camera_view"):
                    self.camera_view.set_camera_offline(True, "No Camera Connected\nPlease connect a CZUR scanner or webcam to enable scanning.")
                self._update_scan_button_state()

            self.device_combo.blockSignals(False)
            self.device_combo.setToolTip(self.device_combo.currentText())
        finally:
            self._is_probing = False

    def _auto_start_stream(self):
        data = self.device_combo.currentData() if hasattr(self, "device_combo") else None
        if not data or data.get("is_virtual"):
            # Do NOT auto-start streaming if no camera or only virtual camera (e.g. DroidCam standby)
            if hasattr(self, "camera_view"):
                self.camera_view.set_camera_offline(True, "No Camera Connected\nPlease connect a CZUR scanner or webcam to enable scanning.")
            self._update_scan_button_state()
            return
        if not (self.sdk_client.is_video_running or self.sdk_client._cv_running):
            self._toggle_device_connection()

    def _toggle_device_connection(self):
        data = self.device_combo.currentData()
        if not data:
            if self.sdk_client.is_video_running or self.sdk_client._cv_running:
                self.sdk_client.stop_video_stream()
                self.sdk_client.stop_cv_camera()
            self.last_frame_raw = None
            if hasattr(self, "btn_toggle_device"):
                self.btn_toggle_device.setText("Open Device")
            self._set_conn_status("Offline", "#ef4444")
            if hasattr(self, "camera_view"):
                self.camera_view.set_camera_offline(True, "No Camera Connected\nPlease connect a CZUR scanner or webcam.")
            self._update_scan_button_state()
            return

        if self.sdk_client.is_video_running or self.sdk_client._cv_running:
            self.sdk_client.stop_video_stream()
            self.sdk_client.stop_cv_camera()
            if self.sdk_client.opened_device_id:
                self.sdk_client.close_device()
            if hasattr(self, "btn_toggle_device"):
                self.btn_toggle_device.setText("Open Camera")
            self._set_conn_status("Ready (USB)", "#22c55e")
            self.status_bar.showMessage("Camera stream stopped.")
            if hasattr(self, "camera_view"):
                self.camera_view.set_camera_offline(True, "Camera Standby\nClick 'Open Device' to start stream.")
            self._update_scan_button_state()
            return

        dev_type = data.get("type")
        if dev_type == "direct_cv":
            cam_idx = data.get("index", 1)
            w = data.get("width", 1920)
            h = data.get("height", 1080)
            self.sdk_client.start_cv_camera(cam_idx, width=w, height=h)
            self.btn_toggle_device.setText("Close Camera")
            self._set_conn_status("Online", "#22c55e")
            self.status_bar.showMessage(f"Streaming from CZUR Scanner (Camera {cam_idx} @ {w}x{h})...")

        elif dev_type == "czur_dll":
            dev_id = data.get("id")
            cam_idx = data.get("cam_idx", 1)
            # Start stream on CZUR hardware camera
            self.sdk_client.start_cv_camera(cam_idx, width=1920, height=1080)
            self.sdk_client.opened_device_id = dev_id
            self.btn_toggle_device.setText("Close Camera")
            self._set_conn_status("Online", "#22c55e")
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

        # Check for dummy / standby frame (e.g. DroidCam standby screen or flat uniform pattern)
        is_dummy = bool(meta.get("is_dummy", False)) if meta else False
        if not is_dummy and self.last_frame_raw is not None:
            is_dummy = is_dummy_or_standby_frame(self.last_frame_raw)
        self._is_last_frame_dummy = is_dummy

        if is_dummy:
            self.camera_view.set_camera_offline(
                True, "Camera Standby (No Video Feed)\nSelected device is in standby or disconnected."
            )
            self._update_scan_button_state()
            return

        # Real-time frame illumination, optical glare, and object/hand obstruction telemetry
        if self.last_frame_raw is not None:
            telemetry = CZURImageProcessor.detect_glare_and_telemetry(self.last_frame_raw[::4, ::4])
            self.current_brightness = telemetry["luminance_pct"]
            if self.current_brightness >= 1.0:
                self.last_valid_frame_raw = self.last_frame_raw
                self.last_valid_frame_time = time.time()
            if meta is None:
                meta = {}
            meta["brightness"] = self.current_brightness
            meta["glare_pct"] = telemetry["glare_pct"]
            meta["has_excessive_glare"] = telemetry["has_excessive_glare"]
            meta["illumination_status"] = telemetry["status"]

            # Periodically evaluate hand / foreign object obstruction (~5-6 Hz) for responsive blocking without overhead
            now_ts = time.monotonic()
            if (now_ts - getattr(self, "_last_obj_check_ts", 0.0)) >= 0.16:
                self._last_obj_check_ts = now_ts
                has_obj, _kind, obj_desc, _area = CZURImageProcessor.detect_object_or_hand(self.last_frame_raw)
                self._object_or_hand_detected = bool(has_obj)
                self._object_detected_desc = obj_desc if has_obj else ""
                self.camera_view.set_hand_detected(bool(has_obj))

        # Synchronize threshold rules to preview
        self.camera_view._min_brightness_threshold = self.min_brightness_threshold
        self.camera_view._block_low_light = self.block_low_light

        self.camera_view.update_frame(frame_bytes, meta)
        
        # Ensure status is marked online when receiving active video frames
        if hasattr(self, "conn_label") and self.conn_label and self.conn_label.text() != "Online":
            self._set_conn_status("Online", "#22c55e")
        self._update_scan_button_state()

    def has_active_camera(self) -> bool:
        """
        Returns True only if a genuine camera is connected, actively streaming,
        and producing valid non-dummy video frames.
        """
        if not (self.sdk_client.is_video_running or self.sdk_client._cv_running):
            return False
        if self.last_frame_raw is None:
            return False
        if getattr(self, "_is_last_frame_dummy", False):
            return False
        if hasattr(self, "device_combo"):
            data = self.device_combo.currentData()
            if not data:
                return False
        return True

    def is_low_light_blocked(self) -> bool:
        """Returns True when low-light protection is active and current camera brightness is below threshold."""
        if not self.block_low_light:
            return False
        if not self.has_active_camera():
            return False
        return float(getattr(self, "current_brightness", 0.0)) < float(getattr(self, "min_brightness_threshold", 22.0))

    def is_object_or_hand_blocked(self) -> bool:
        """Returns True when a hand or foreign object is detected on the active camera document bed."""
        if not self.has_active_camera():
            return False
        return bool(getattr(self, "_object_or_hand_detected", False))

    def _is_correction_window_open(self) -> bool:
        """Returns True when any modal or page-correction/review dialog is open."""
        try:
            if QApplication.activeModalWidget() is not None:
                return True
        except Exception:
            pass
        for host in (self, getattr(self, "osm_view", None)):
            if host is None:
                continue
            try:
                for dlg in host.findChildren(QDialog):
                    if dlg.isVisible():
                        cls_name = type(dlg).__name__
                        if any(k in cls_name for k in ("Correction", "Completion", "Review")):
                            return True
            except Exception:
                pass
        return False

    def _update_scan_button_state(self):
        """Updates the enabled state and tooltip of the SCAN button based on camera presence, active project scan, correction dialogs, low light, object detection, and permissions."""
        if not hasattr(self, "btn_scan"):
            return
        can_scan_perm = auth_manager.has_permission("SCANNER_CONTROL")
        cam_active = self.has_active_camera()
        project_scan_active = bool(
            hasattr(self, "osm_view") and getattr(self.osm_view, "_live_session_active", False)
        )
        correction_open = self._is_correction_window_open()
        low_light = self.is_low_light_blocked()
        obj_blocked = self.is_object_or_hand_blocked()
        is_enabled = can_scan_perm and cam_active and project_scan_active and not correction_open and not low_light and not obj_blocked
        self.btn_scan.setEnabled(is_enabled)

        prev_low_light = getattr(self, "_was_low_light_blocked", False)
        prev_obj_blocked = getattr(self, "_was_object_blocked", False)
        self._was_low_light_blocked = low_light
        self._was_object_blocked = obj_blocked

        if not cam_active:
            self.btn_scan.setToolTip("No camera connected or camera is offline. Connect a camera to scan.")
        elif not project_scan_active:
            self.btn_scan.setToolTip("Click 'Start Project Scan' first before scanning.")
        elif correction_open:
            self.btn_scan.setToolTip("Close the correction window before scanning.")
        elif low_light:
            msg = (
                f"Low Light Error ({self.current_brightness:.1f}% < {self.min_brightness_threshold:.0f}%): "
                "Cannot scan in low light. Please turn on scanner lights."
            )
            self.btn_scan.setToolTip(msg)
            if not prev_low_light and hasattr(self, "status_bar") and self.status_bar:
                self.status_bar.showMessage(f"[!] {msg}")
        elif obj_blocked:
            msg = "Object Detected: Hand or foreign object detected on document. Remove it before scanning."
            self.btn_scan.setToolTip(msg)
            if not prev_obj_blocked and hasattr(self, "status_bar") and self.status_bar:
                self.status_bar.showMessage(f"[!] {msg}")
        else:
            self.btn_scan.setToolTip("Capture document scan (Space)")
            if (prev_low_light or prev_obj_blocked) and hasattr(self, "status_bar") and self.status_bar:
                self.status_bar.showMessage("Ready to scan.", 3000)

    def _toggle_adv_enh_drawer(self):
        is_vis = not self.adv_drawer.isVisible()
        self.adv_drawer.setVisible(is_vis)
        self.btn_toggle_adv.setText("▴ Fine-Tune AI Filters" if is_vis else "▾ Fine-Tune AI Filters")

    @staticmethod
    def _is_split_mode_enabled_for_host(host, active_tpl: Optional[Dict[str, Any]] = None) -> bool:
        """Resolves Split ON/OFF from a MainWindow instance or test stub."""
        if hasattr(host, "combo_scan_mode") and getattr(host, "combo_scan_mode", None) is not None:
            return host.combo_scan_mode.currentData() == "book"
        if hasattr(host, "btn_split_mode") and getattr(host, "btn_split_mode", None) is not None:
            return bool(host.btn_split_mode.isChecked())
        if active_tpl and (active_tpl.get("pages_per_image") == 2 or active_tpl.get("page_layout") == "facing_spread" or active_tpl.get("auto_split_facing")):
            return True
        return False

    def _is_split_mode_enabled(self, active_tpl: Optional[Dict[str, Any]] = None) -> bool:
        """Returns whether Split ON mode is active; user's Split toggle controls splitting."""
        return MainWindow._is_split_mode_enabled_for_host(self, active_tpl)

    def _set_scan_mode_by_key(self, key: str):
        idx = 1 if key == "book" else 0
        if hasattr(self, "combo_scan_mode"):
            if self.combo_scan_mode.currentIndex() != idx:
                self.combo_scan_mode.setCurrentIndex(idx)
            else:
                self._update_scan_mode_buttons()

    def _update_scan_mode_buttons(self):
        curr_key = self.combo_scan_mode.currentData() if hasattr(self, "combo_scan_mode") else "single"
        is_split = (curr_key == "book")
        active_style = """
            QPushButton {
                background: #0f766e;
                color: white;
                font-weight: 600;
                font-size: 11px;
                border: 1px solid #065f46;
                border-radius: 5px;
                padding: 5px 8px;
            }
            QPushButton:hover { background: #065f46; }
        """
        inactive_style = """
            QPushButton {
                background: #f1f5f9;
                color: #334155;
                font-weight: 600;
                font-size: 11px;
                border: 1px solid #cbd5e1;
                border-radius: 5px;
                padding: 5px 8px;
            }
            QPushButton:hover { background: #e2e8f0; }
        """
        if hasattr(self, "btn_split_mode"):
            self.btn_split_mode.blockSignals(True)
            self.btn_split_mode.setChecked(is_split)
            self.btn_split_mode.setText("Split: ON" if is_split else "Split: OFF")
            self.btn_split_mode.setIcon(get_svg_icon(SVG_BOOKLET, "#ffffff" if is_split else "#334155", 14))
            self.btn_split_mode.setStyleSheet(active_style if is_split else inactive_style)
            self.btn_split_mode.blockSignals(False)
        if hasattr(self, "camera_view") and self.camera_view is not None:
            # Always keep blue center divider visible in both Split ON and Split OFF modes
            self.camera_view.show_center_line = True
            self.camera_view.update()

    def _update_auto_scan_button(self):
        is_auto = bool(getattr(self, "auto_page_turn_enabled", False))
        active_style = """
            QPushButton {
                background: #0f766e;
                color: white;
                font-weight: 600;
                font-size: 11.5px;
                border: 1px solid #065f46;
                border-radius: 6px;
                padding: 4px 12px;
            }
            QPushButton:hover { background: #065f46; }
            QPushButton:disabled {
                background-color: #cbd5e1;
                color: #94a3b8;
                border-color: #cbd5e1;
            }
        """
        inactive_style = """
            QPushButton {
                background: #f1f5f9;
                color: #334155;
                font-weight: 600;
                font-size: 11.5px;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 12px;
            }
            QPushButton:hover { background: #e2e8f0; }
            QPushButton:disabled {
                background-color: #f8fafc;
                color: #94a3b8;
                border-color: #e2e8f0;
            }
        """
        if hasattr(self, "btn_trig_auto"):
            self.btn_trig_auto.blockSignals(True)
            self.btn_trig_auto.setChecked(is_auto)
            self.btn_trig_auto.setText("Auto Scan: ON" if is_auto else "Auto Scan: OFF")
            self.btn_trig_auto.setStyleSheet(active_style if is_auto else inactive_style)
            self.btn_trig_auto.blockSignals(False)

    def _on_scan_mode_changed(self, index: int):
        self._update_scan_mode_buttons()
        mode = self.combo_scan_mode.currentData()
        if mode == "book":
            self.chk_flatten.setChecked(True)

    def _build_inline_page_preview_panel(self) -> QFrame:
        """Builds the inline scanned-page viewer panel displayed on the Live Camera Preview page."""
        panel = QFrame()
        panel.setObjectName("inlinePagePreviewPanel")
        panel.setStyleSheet("""
            QFrame#inlinePagePreviewPanel {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 10px;
            }
        """)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(8)

        # Toolbar header with page title, prev/next, zoom controls, and prominent Close button
        toolbar = QFrame()
        toolbar.setObjectName("inlinePreviewToolbar")
        toolbar.setStyleSheet("""
            QFrame#inlinePreviewToolbar {
                background-color: #f8fafc;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(12, 6, 10, 6)
        tb_layout.setSpacing(8)

        self.lbl_inline_preview_title = QLabel("Page 1")
        self.lbl_inline_preview_title.setStyleSheet(
            "color: #0f172a; font-size: 13px; font-weight: 700; background: transparent;"
        )
        tb_layout.addWidget(self.lbl_inline_preview_title)

        self.lbl_inline_preview_meta = QLabel("")
        self.lbl_inline_preview_meta.setStyleSheet(
            "color: #64748b; font-size: 11.5px; background: transparent;"
        )
        tb_layout.addWidget(self.lbl_inline_preview_meta)
        tb_layout.addStretch()

        nav_btn_style = """
            QPushButton {
                background-color: #ffffff;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                border-color: #94a3b8;
            }
            QPushButton:disabled {
                color: #94a3b8;
                background-color: #f8fafc;
            }
        """

        self.btn_inline_prev = QPushButton("‹ Prev")
        self.btn_inline_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_prev.setStyleSheet(nav_btn_style)
        self.btn_inline_prev.clicked.connect(
            lambda: self._show_sidebar_page_inline(self._inline_preview_idx - 1)
        )
        tb_layout.addWidget(self.btn_inline_prev)

        self.btn_inline_next = QPushButton("Next ›")
        self.btn_inline_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_next.setStyleSheet(nav_btn_style)
        self.btn_inline_next.clicked.connect(
            lambda: self._show_sidebar_page_inline(self._inline_preview_idx + 1)
        )
        tb_layout.addWidget(self.btn_inline_next)

        self.btn_inline_zoom_out = QPushButton("-")
        self.btn_inline_zoom_out.setToolTip("Zoom Out")
        self.btn_inline_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_zoom_out.setStyleSheet(nav_btn_style)
        tb_layout.addWidget(self.btn_inline_zoom_out)

        self.btn_inline_zoom_fit = QPushButton("Fit")
        self.btn_inline_zoom_fit.setToolTip("Reset Zoom (Fit Page)")
        self.btn_inline_zoom_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_zoom_fit.setStyleSheet(nav_btn_style)
        tb_layout.addWidget(self.btn_inline_zoom_fit)

        self.btn_inline_zoom_in = QPushButton("+")
        self.btn_inline_zoom_in.setToolTip("Zoom In")
        self.btn_inline_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_zoom_in.setStyleSheet(nav_btn_style)
        tb_layout.addWidget(self.btn_inline_zoom_in)

        self.btn_close_inline_preview = QPushButton("✕ Close Preview")
        self.btn_close_inline_preview.setObjectName("btnCloseInlinePreview")
        self.btn_close_inline_preview.setToolTip("Close image preview and return to live camera (Esc)")
        self.btn_close_inline_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close_inline_preview.setStyleSheet("""
            QPushButton#btnCloseInlinePreview {
                background-color: #ef4444;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 5px 14px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#btnCloseInlinePreview:hover {
                background-color: #dc2626;
            }
            QPushButton#btnCloseInlinePreview:pressed {
                background-color: #b91c1c;
            }
        """)
        self.btn_close_inline_preview.clicked.connect(self._close_inline_page_preview)
        tb_layout.addWidget(self.btn_close_inline_preview)

        layout.addWidget(toolbar)

        # Dual Canvas Splitter: Left = Current Page Image | Right = Live Camera Feed / Staged Replacement Preview
        self.inline_view_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.inline_view_splitter.setStyleSheet("QSplitter::handle { background-color: #e2e8f0; width: 4px; }")

        box_cur = QFrame()
        self.inline_box_current = box_cur
        box_cur.setObjectName("inlineCurrentCard")
        box_cur.setStyleSheet(
            "QFrame#inlineCurrentCard { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; }"
        )
        cur_lay = QVBoxLayout(box_cur)
        cur_lay.setContentsMargins(8, 8, 8, 8)
        cur_lay.setSpacing(6)
        cur_hdr = QHBoxLayout()
        cur_icon = QLabel()
        cur_icon.setPixmap(get_svg_icon(SVG_AUDIT, "#64748b", 14).pixmap(14, 14))
        cur_hdr.addWidget(cur_icon)
        lbl_cur = QLabel("CURRENT PAGE IMAGE")
        lbl_cur.setStyleSheet("font-size: 11px; font-weight: 700; color: #475569; letter-spacing: 0.5px;")
        cur_hdr.addWidget(lbl_cur)
        cur_hdr.addStretch()
        cur_lay.addLayout(cur_hdr)

        self.inline_page_viewer = PageViewerWidget()
        self.inline_page_viewer.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.inline_page_viewer.customContextMenuRequested.connect(self._on_inline_preview_context_menu)
        cur_lay.addWidget(self.inline_page_viewer, 1)
        self.inline_view_splitter.addWidget(box_cur)

        box_live = QFrame()
        self.inline_box_live = box_live
        box_live.setObjectName("inlineLiveCard")
        box_live.setStyleSheet(
            "QFrame#inlineLiveCard { background-color: #ffffff; border: 1px solid #ccfbf1; border-radius: 8px; }"
        )
        live_lay = QVBoxLayout(box_live)
        live_lay.setContentsMargins(8, 8, 8, 8)
        live_lay.setSpacing(6)
        live_hdr = QHBoxLayout()
        live_icon = QLabel()
        live_icon.setPixmap(get_svg_icon(SVG_CAMERA, "#0f766e", 14).pixmap(14, 14))
        live_hdr.addWidget(live_icon)
        self.lbl_inline_live_hdr = QLabel("LIVE CAMERA FEED")
        self.lbl_inline_live_hdr.setStyleSheet("font-size: 11px; font-weight: 700; color: #0f766e; letter-spacing: 0.5px;")
        live_hdr.addWidget(self.lbl_inline_live_hdr)
        live_hdr.addStretch()
        live_lay.addLayout(live_hdr)

        self.inline_preview_stack = QStackedWidget()
        self.inline_preview_stack.setStyleSheet("background: transparent; border: none;")

        self.inline_live_camera = CameraPreviewWidget(self)
        self.inline_live_camera.setMinimumSize(220, 260)
        self.inline_live_camera.show_grid = False
        self.inline_live_camera.show_info_overlay = False
        self.inline_live_camera.show_detected_bounds = False
        self.inline_live_camera._block_low_light = False
        self.inline_live_camera.set_camera_offline(True, "Connecting to live camera...")
        self.inline_preview_stack.addWidget(self.inline_live_camera)

        self.inline_staged_viewer = PageViewerWidget()
        self.inline_preview_stack.addWidget(self.inline_staged_viewer)
        self.inline_preview_stack.setCurrentIndex(0)
        live_lay.addWidget(self.inline_preview_stack, 1)
        self.inline_view_splitter.addWidget(box_live)
        self.inline_view_splitter.setSizes([520, 520])
        layout.addWidget(self.inline_view_splitter, 1)

        # Bottom Action Bar for Inline Recapture & Replace (mirrors PostScanningCorrectionDialog)
        inline_action_bar = QFrame()
        inline_action_bar.setObjectName("inlineActionBar")
        inline_action_bar.setStyleSheet(
            "QFrame#inlineActionBar { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; }"
        )
        iab_lay = QHBoxLayout(inline_action_bar)
        iab_lay.setContentsMargins(10, 6, 10, 6)
        iab_lay.setSpacing(8)

        self.btn_inline_start_retake = QPushButton("Retake Picture")
        self.btn_inline_start_retake.setIcon(get_svg_icon(SVG_CAMERA, "#ffffff", 14))
        self.btn_inline_start_retake.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_start_retake.setToolTip("Open live camera preview to retake and replace this page")
        self.btn_inline_start_retake.setStyleSheet(
            "QPushButton { background-color: #0f766e; color: #ffffff; font-weight: 600; font-size: 12px; "
            "padding: 0 14px; border-radius: 6px; border: none; min-height: 32px; }"
            "QPushButton:hover { background-color: #0d9488; }"
            "QPushButton:pressed { background-color: #115e59; }"
        )
        self.btn_inline_start_retake.clicked.connect(self._enter_inline_retake_mode)
        iab_lay.addWidget(self.btn_inline_start_retake)

        self.btn_inline_recapture = QPushButton("Recapture Page from Scanner")
        self.btn_inline_recapture.setIcon(get_svg_icon(SVG_CAMERA, "#ffffff", 14))
        self.btn_inline_recapture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_recapture.setToolTip("Capture live frame from the connected scanner to replace this page")
        self.btn_inline_recapture.setStyleSheet(
            "QPushButton { background-color: #0f766e; color: #ffffff; font-weight: 600; font-size: 12px; "
            "padding: 0 14px; border-radius: 6px; border: none; min-height: 32px; }"
            "QPushButton:hover { background-color: #0d9488; }"
            "QPushButton:pressed { background-color: #115e59; }"
        )
        self.btn_inline_recapture.clicked.connect(self._on_inline_recapture_clicked)
        iab_lay.addWidget(self.btn_inline_recapture)

        self.inline_combo_recapture_side = QComboBox()
        self.inline_combo_recapture_side.addItem("Side: Auto", "auto")
        self.inline_combo_recapture_side.addItem("Left Half (Book)", "left")
        self.inline_combo_recapture_side.addItem("Right Half (Book)", "right")
        self.inline_combo_recapture_side.addItem("Flat (Single Page)", "flat")
        self.inline_combo_recapture_side.currentIndexChanged.connect(lambda _i: self._update_inline_live_camera_overlay())
        self.inline_combo_recapture_side.setStyleSheet(
            "QComboBox { background-color: #ffffff; color: #334155; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 4px 10px; font-size: 11.5px; font-weight: 600; min-height: 24px; }"
        )
        iab_lay.addWidget(self.inline_combo_recapture_side)

        iab_lay.addStretch(1)

        self.btn_inline_retake = QPushButton("Retake")
        self.btn_inline_retake.setIcon(get_svg_icon(SVG_REFRESH, "#64748b", 14))
        self.btn_inline_retake.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_retake.setEnabled(False)
        self.btn_inline_retake.setStyleSheet(
            "QPushButton { background-color: #ffffff; color: #334155; border: 1px solid #cbd5e1; "
            "font-size: 12px; font-weight: 600; padding: 0 12px; border-radius: 6px; min-height: 32px; }"
            "QPushButton:disabled { background-color: #f1f5f9; color: #94a3b8; border-color: #e2e8f0; }"
        )
        self.btn_inline_retake.clicked.connect(self._clear_inline_staged_preview)
        iab_lay.addWidget(self.btn_inline_retake)

        self.btn_inline_replace = QPushButton("Replace Page")
        self.btn_inline_replace.setIcon(get_svg_icon(SVG_SHIELD_CHECK, "#ffffff", 14))
        self.btn_inline_replace.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_replace.setEnabled(False)
        self.btn_inline_replace.setStyleSheet(
            "QPushButton { background-color: #10b981; color: #ffffff; border: none; font-size: 12px; "
            "font-weight: 700; padding: 0 14px; border-radius: 6px; min-height: 32px; }"
            "QPushButton:hover { background-color: #059669; }"
            "QPushButton:disabled { background-color: #cbd5e1; color: #f8fafc; }"
        )
        self.btn_inline_replace.clicked.connect(self._on_inline_replace_clicked)
        iab_lay.addWidget(self.btn_inline_replace)

        self.btn_inline_delete = QPushButton("Delete Image")
        self.btn_inline_delete.setIcon(get_svg_icon(SVG_TRASH, "#dc2626", 14))
        self.btn_inline_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inline_delete.setStyleSheet(
            "QPushButton { background-color: #fef2f2; color: #dc2626; border: 1px solid #fecaca; "
            "font-size: 12px; font-weight: 600; padding: 0 12px; border-radius: 6px; min-height: 32px; }"
            "QPushButton:hover { background-color: #fee2e2; }"
        )
        self.btn_inline_delete.clicked.connect(
            lambda: self.discard_sidebar_page(self._inline_preview_idx) if getattr(self, "_inline_preview_idx", -1) >= 0 else None
        )
        iab_lay.addWidget(self.btn_inline_delete)

        layout.addWidget(inline_action_bar)

        self._inline_staged_path: Optional[str] = None
        self._inline_last_frame_key = None
        self._inline_live_cam_timer = QTimer(self)
        self._inline_live_cam_timer.setInterval(60)
        self._inline_live_cam_timer.timeout.connect(self._poll_inline_live_camera_frame)

        self.btn_inline_zoom_out.clicked.connect(lambda: self.inline_page_viewer.zoom_out())
        self.btn_inline_zoom_fit.clicked.connect(lambda: self.inline_page_viewer.reset_zoom())
        self.btn_inline_zoom_in.clicked.connect(lambda: self.inline_page_viewer.zoom_in())

        return panel

    def _show_sidebar_page_inline(self, idx: int):
        """Displays the clicked sidebar scanned image on the same Live Camera Preview page with a Close option."""
        pages = self.doc_manager.pages if hasattr(self, "doc_manager") and self.doc_manager else []
        if not (0 <= idx < len(pages)):
            return

        page = pages[idx]
        self._inline_preview_idx = idx
        img_bgr = page.get_display_image()
        if img_bgr is not None:
            h, w, ch = img_bgr.shape
            qimg = QImage(img_bgr.data, w, h, ch * w, QImage.Format.Format_BGR888).copy()
            self.inline_page_viewer.reset_zoom()
            self.inline_page_viewer.set_image(QPixmap.fromImage(qimg))
            dim_txt = f"{w} × {h} px"
        else:
            self.inline_page_viewer.set_image(None)
            dim_txt = ""

        fname = os.path.basename(page.processed_path or page.raw_path or "")
        self.lbl_inline_preview_title.setText(f"Page {page.page_num} of {len(pages)}")
        self.lbl_inline_preview_meta.setText(f"•  {fname}  {f'({dim_txt})' if dim_txt else ''}".strip())

        if hasattr(self, "btn_inline_prev"):
            self.btn_inline_prev.setEnabled(idx > 0)
        if hasattr(self, "btn_inline_next"):
            self.btn_inline_next.setEnabled(idx < len(pages) - 1)

        if hasattr(self, "sidebar_page_list") and 0 <= idx < self.sidebar_page_list.count():
            self.sidebar_page_list.setCurrentRow(idx)

        if hasattr(self, "camera_preview_stack") and hasattr(self, "inline_page_preview_panel"):
            self.camera_preview_stack.setCurrentWidget(self.inline_page_preview_panel)
        self._inline_retake_active = False
        self._clear_inline_staged_preview()
        self._set_inline_retake_mode(False)

    def _set_inline_retake_mode(self, active: bool):
        """Shows single-page preview when active=False, or dual live camera + capture options when active=True."""
        self._inline_retake_active = bool(active)
        if hasattr(self, "inline_box_live"):
            self.inline_box_live.setVisible(self._inline_retake_active)
        if hasattr(self, "btn_inline_start_retake"):
            self.btn_inline_start_retake.setVisible(not self._inline_retake_active)
        for ctrl in (
            getattr(self, "btn_inline_recapture", None),
            getattr(self, "inline_combo_recapture_side", None),
            getattr(self, "btn_inline_retake", None),
            getattr(self, "btn_inline_replace", None),
        ):
            if ctrl is not None:
                ctrl.setVisible(self._inline_retake_active)
        if self._inline_retake_active:
            self._sync_inline_live_camera_preview()
        elif hasattr(self, "_inline_live_cam_timer") and self._inline_live_cam_timer.isActive():
            self._inline_live_cam_timer.stop()

    def _enter_inline_retake_mode(self):
        self._set_inline_retake_mode(True)

    def _get_effective_inline_recapture_side(self, page_idx: int) -> Optional[str]:
        sel_mode = self.inline_combo_recapture_side.currentData() if hasattr(self, "inline_combo_recapture_side") else "auto"
        if sel_mode in ("left", "right", "flat"):
            return sel_mode
        if self._is_split_mode_enabled():
            return "left" if ((page_idx + 1) % 2 == 1) else "right"
        return None

    def _update_inline_live_camera_overlay(self):
        if not hasattr(self, "inline_live_camera"):
            return
        eff_side = self._get_effective_inline_recapture_side(max(0, getattr(self, "_inline_preview_idx", 0)))
        self.inline_live_camera.show_center_line = (eff_side in ("left", "right")) or self._is_split_mode_enabled()
        self.inline_live_camera.update()

    def _sync_inline_live_camera_preview(self):
        if not hasattr(self, "inline_preview_stack"):
            return
        if not getattr(self, "_inline_retake_active", False):
            if hasattr(self, "_inline_live_cam_timer") and self._inline_live_cam_timer.isActive():
                self._inline_live_cam_timer.stop()
            return
        self._update_inline_live_camera_overlay()
        if getattr(self, "_inline_staged_path", None):
            if hasattr(self, "_inline_live_cam_timer") and self._inline_live_cam_timer.isActive():
                self._inline_live_cam_timer.stop()
            self.inline_preview_stack.setCurrentIndex(1)
            self.lbl_inline_live_hdr.setText("NEWLY CAPTURED PAGE (PREVIEW)")
        else:
            self.inline_preview_stack.setCurrentIndex(0)
            self.lbl_inline_live_hdr.setText("LIVE CAMERA FEED")
            self._inline_last_frame_key = None
            self._poll_inline_live_camera_frame()
            if (
                hasattr(self, "_inline_live_cam_timer")
                and hasattr(self, "camera_preview_stack")
                and hasattr(self, "inline_page_preview_panel")
                and self.camera_preview_stack.currentWidget() is self.inline_page_preview_panel
                and not self._inline_live_cam_timer.isActive()
            ):
                self._inline_live_cam_timer.start()

    def _poll_inline_live_camera_frame(self):
        if not hasattr(self, "inline_preview_stack") or self.inline_preview_stack.currentIndex() != 0:
            return
        frame = getattr(self, "last_frame_raw", None)
        if self.has_active_camera() and frame is not None and cv2 is not None:
            frame_time = getattr(self, "last_frame_time", None)
            frame_key = (id(frame), frame_time, getattr(frame, "shape", None)) if frame_time is not None else None
            if frame_key is not None and frame_key == getattr(self, "_inline_last_frame_key", None):
                return
            try:
                h, w = frame.shape[:2]
                preview_frame = frame
                if max(h, w) > 1280:
                    scale = 1280.0 / float(max(h, w))
                    preview_frame = cv2.resize(
                        frame,
                        (max(1, int(w * scale)), max(1, int(h * scale))),
                        interpolation=cv2.INTER_AREA,
                    )
                ok, buf = cv2.imencode(".jpg", preview_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                if ok:
                    self._inline_last_frame_key = frame_key
                    self.inline_live_camera.set_camera_offline(False)
                    self.inline_live_camera.update_frame(buf.tobytes(), {})
                    return
            except Exception:
                pass
        self._inline_last_frame_key = None
        self.inline_live_camera.set_camera_offline(True, "No Camera Connected")

    def _clear_inline_staged_preview(self):
        self._inline_staged_path = None
        if hasattr(self, "inline_staged_viewer"):
            self.inline_staged_viewer.set_image(None)
        if hasattr(self, "btn_inline_replace"):
            self.btn_inline_replace.setEnabled(False)
        if hasattr(self, "btn_inline_retake"):
            self.btn_inline_retake.setEnabled(False)
        self._sync_inline_live_camera_preview()

    def _display_inline_staged_preview(self, image_path: str):
        if not image_path or not os.path.exists(image_path):
            return
        pix = QPixmap(image_path)
        if pix.isNull():
            return
        self._inline_staged_path = image_path
        if not getattr(self, "_inline_retake_active", False):
            self._set_inline_retake_mode(True)
        if hasattr(self, "inline_staged_viewer"):
            self.inline_staged_viewer.reset_zoom()
            self.inline_staged_viewer.set_image(pix)
        if hasattr(self, "btn_inline_replace"):
            self.btn_inline_replace.setEnabled(True)
        if hasattr(self, "btn_inline_retake"):
            self.btn_inline_retake.setEnabled(True)
        self._sync_inline_live_camera_preview()

    def _on_inline_recapture_clicked(self):
        idx = getattr(self, "_inline_preview_idx", -1)
        if not (0 <= idx < len(self.doc_manager.pages)):
            return
        page_num = self.doc_manager.pages[idx].page_num
        eff_side = self._get_effective_inline_recapture_side(idx)
        proc_path, _raw, err_msg = self.capture_frame_for_correction(
            target_page_num=page_num,
            target_side=eff_side,
        )
        if proc_path and os.path.exists(proc_path):
            self._display_inline_staged_preview(proc_path)
        else:
            QMessageBox.warning(
                self,
                "Scanner Recapture",
                f"Scanner capture failed:\n\n{err_msg}\n\nPlease ensure the scanner camera is connected.",
            )

    def _on_inline_replace_clicked(self):
        idx = getattr(self, "_inline_preview_idx", -1)
        new_path = getattr(self, "_inline_staged_path", None)
        if not (0 <= idx < len(self.doc_manager.pages)) or not new_path or not os.path.exists(new_path):
            return
        page_num = self.doc_manager.pages[idx].page_num
        self.doc_manager.replace_page(idx, new_raw_path=new_path, new_processed_path=new_path)
        if hasattr(self, "osm_view") and 0 <= idx < len(getattr(self.osm_view, "live_booklet_images", [])):
            if hasattr(self.osm_view, "replace_booklet_page"):
                self.osm_view.replace_booklet_page(idx + 1, new_path)
        self.refresh_sidebar_pages(select_last=False, incremental=False)
        if hasattr(self, "gallery_view") and self.gallery_view:
            self.gallery_view.refresh_gallery(select_last=False)
        self._clear_last_scan_fingerprint()
        self._show_sidebar_page_inline(idx)
        self.status_bar.showMessage(f"Page {page_num} replaced from live camera preview.", 4000)

    def _close_inline_page_preview(self):
        """Closes the inline scanned-page preview and restores the live camera feed on the same page."""
        self._inline_preview_idx = -1
        self._inline_staged_path = None
        if hasattr(self, "_inline_live_cam_timer") and self._inline_live_cam_timer.isActive():
            self._inline_live_cam_timer.stop()
        if hasattr(self, "inline_page_viewer"):
            self.inline_page_viewer.set_image(None)
        if hasattr(self, "inline_staged_viewer"):
            self.inline_staged_viewer.set_image(None)
        if hasattr(self, "camera_preview_stack") and hasattr(self, "camera_view"):
            self.camera_preview_stack.setCurrentWidget(self.camera_view)

    def _sync_inline_preview_after_pages_changed(self):
        """Updates or closes the inline page preview if underlying pages changed."""
        if (
            hasattr(self, "camera_preview_stack")
            and hasattr(self, "inline_page_preview_panel")
            and self.camera_preview_stack.currentWidget() is self.inline_page_preview_panel
        ):
            if len(self.doc_manager.pages) == 0:
                self._close_inline_page_preview()
            else:
                next_idx = min(max(0, getattr(self, "_inline_preview_idx", 0)), len(self.doc_manager.pages) - 1)
                self._show_sidebar_page_inline(next_idx)

    def _on_sidebar_page_clicked(self, item: QListWidgetItem):
        self.open_sidebar()
        idx = self.sidebar_page_list.row(item)
        if idx < 0:
            idx = item.data(Qt.ItemDataRole.UserRole)
        if idx is not None and 0 <= idx < len(self.doc_manager.pages):
            self._show_sidebar_page_inline(idx)

    def _on_sidebar_context_menu(self, pos: QPoint):
        """Displays right-click context menu on sidebar page thumbnail with all page actions."""
        item = self.sidebar_page_list.itemAt(pos)
        if item is None:
            item = self.sidebar_page_list.currentItem()
        if not item:
            return

        idx = self.sidebar_page_list.row(item)
        if idx < 0 or idx >= len(self.doc_manager.pages):
            idx_data = item.data(Qt.ItemDataRole.UserRole)
            idx = idx_data if idx_data is not None else -1
        if not (0 <= idx < len(self.doc_manager.pages)):
            return

        self.sidebar_page_list.setCurrentRow(idx)
        self._show_page_context_menu(idx, self.sidebar_page_list.mapToGlobal(pos), from_preview=False)

    def _on_inline_preview_context_menu(self, pos: QPoint):
        """Displays right-click context menu on the opened inline page preview."""
        idx = getattr(self, "_inline_preview_idx", -1)
        if not (0 <= idx < len(self.doc_manager.pages)):
            return
        self._show_page_context_menu(idx, self.inline_page_viewer.mapToGlobal(pos), from_preview=True)

    def _show_page_context_menu(self, idx: int, global_pos: QPoint, from_preview: bool = False):
        """Shared context menu showing preview, rotate, discard & rescan, and discard options."""
        if not (0 <= idx < len(self.doc_manager.pages)):
            return

        page_num = self.doc_manager.pages[idx].page_num if idx < len(self.doc_manager.pages) else (idx + 1)

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                color: #111827;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                padding: 4px;
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 20px 6px 10px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #f0fdf4;
                color: #0f766e;
                font-weight: 600;
            }
            QMenu::separator {
                height: 1px;
                background-color: #e5e7eb;
                margin: 4px 6px;
            }
        """)

        if not from_preview:
            act_view = menu.addAction(f"Preview Page {page_num}")
            act_view.setIcon(get_svg_icon(SVG_CAMERA, "#0f766e", 14))
            act_view.triggered.connect(lambda _chk=False, i=idx: self._show_sidebar_page_inline(i))
            menu.addSeparator()

        act_rot_l = menu.addAction("Rotate Left 90°")
        act_rot_l.setIcon(get_svg_icon(SVG_REFRESH, "#0f766e", 14))
        act_rot_l.triggered.connect(lambda _chk=False, i=idx: self._rotate_sidebar_page(i, -90))

        act_rot_r = menu.addAction("Rotate Right 90°")
        act_rot_r.setIcon(get_svg_icon(SVG_REFRESH, "#0f766e", 14))
        act_rot_r.triggered.connect(lambda _chk=False, i=idx: self._rotate_sidebar_page(i, 90))

        menu.addSeparator()

        act_replace_live = menu.addAction(f"Replace Image (Live Preview) — Page {page_num}")
        act_replace_live.setIcon(get_svg_icon(SVG_CAMERA, "#0f766e", 14))
        act_replace_live.triggered.connect(lambda _chk=False, i=idx: (self._show_sidebar_page_inline(i), self._enter_inline_retake_mode()))

        act_discard_rescan = menu.addAction(f"Discard && Rescan Page {page_num}")
        act_discard_rescan.setIcon(get_svg_icon(SVG_CAMERA, "#0f766e", 14))
        act_discard_rescan.triggered.connect(lambda _chk=False, i=idx: self.discard_and_rescan_sidebar_page(i))

        act_discard = menu.addAction(f"Delete Image (Page {page_num})")
        act_discard.setIcon(get_svg_icon(SVG_TRASH, "#dc2626", 14))
        act_discard.triggered.connect(lambda _chk=False, i=idx: self.discard_sidebar_page(i))

        menu.exec(global_pos)

    def _view_sidebar_page_in_gallery(self, idx: int):
        """Compatibility wrapper that shows the page inline on the Live Camera Preview page."""
        self._show_sidebar_page_inline(idx)

    def _rotate_sidebar_page(self, idx: int, delta: int):
        if 0 <= idx < len(self.doc_manager.pages):
            self.doc_manager.rotate_page(idx, delta)
            self.refresh_sidebar_pages(select_last=False, incremental=False)
            if 0 <= idx < self.sidebar_page_list.count():
                self.sidebar_page_list.setCurrentRow(idx)
            if hasattr(self, "gallery_view") and self.gallery_view:
                self.gallery_view.refresh_gallery(select_last=False)
            if (
                hasattr(self, "camera_preview_stack")
                and hasattr(self, "inline_page_preview_panel")
                and self.camera_preview_stack.currentWidget() is self.inline_page_preview_panel
                and getattr(self, "_inline_preview_idx", -1) == idx
            ):
                self._show_sidebar_page_inline(idx)

    def rescan_sidebar_page(self, page_idx: int):
        """Opens a live recapture dialog to rescan and replace a specific page in-place."""
        if not (0 <= page_idx < len(self.doc_manager.pages)):
            return

        page_num = self.doc_manager.pages[page_idx].page_num
        dlg = SidebarRescanDialog(main_window=self, page_num=page_num, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.captured_path:
            return

        new_path = dlg.captured_path
        self.doc_manager.replace_page(page_idx, new_raw_path=new_path, new_processed_path=new_path)

        # Keep active OSM live booklet & draft on-the-go PDF synchronized
        if hasattr(self, "osm_view") and 0 <= page_idx < len(getattr(self.osm_view, "live_booklet_images", [])):
            if hasattr(self.osm_view, "replace_booklet_page"):
                self.osm_view.replace_booklet_page(page_idx + 1, new_path)

        self.refresh_sidebar_pages(select_last=False, incremental=False)
        if 0 <= page_idx < self.sidebar_page_list.count():
            self.sidebar_page_list.setCurrentRow(page_idx)
        if hasattr(self, "gallery_view") and self.gallery_view:
            self.gallery_view.refresh_gallery(select_last=False)

        self._clear_last_scan_fingerprint()
        self._show_sidebar_page_inline(page_idx)
        self.status_bar.showMessage(f"Page {page_num} rescanned & replaced.", 5000)

    def discard_and_rescan_sidebar_page(self, page_idx: int):
        """Discards the selected page and queues the next scan to take its exact position."""
        if not (0 <= page_idx < len(self.doc_manager.pages)):
            return

        page_num = self.doc_manager.pages[page_idx].page_num

        from .osm_scanner_view import StyledConfirmDialog
        dlg = StyledConfirmDialog(
            title="Discard & Rescan",
            headline=f"Discard Page {page_num} and rescan?",
            description=(
                f"Page #{page_num} will be discarded now. "
                f"When you scan the replacement page next, it will be placed at Page #{page_num}."
            ),
            confirm_text="Discard & Rescan",
            cancel_text="Cancel",
            is_danger=True,
            parent=self.window() or self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        if hasattr(self, "osm_view") and 0 <= page_idx < len(getattr(self.osm_view, "live_booklet_images", [])):
            if hasattr(self.osm_view, "discard_and_rescan_page"):
                self.osm_view.discard_and_rescan_page(page_idx + 1, sync_doc_manager=True)
            else:
                self.doc_manager.delete_page(page_idx)
        else:
            self.doc_manager.delete_page(page_idx)

        self._pending_rescan_insert_idx = min(page_idx, len(self.doc_manager.pages))
        self._pending_rescan_page_num = page_num

        self.refresh_sidebar_pages(select_last=False, incremental=False)
        if len(self.doc_manager.pages) > 0:
            sel_idx = min(page_idx, len(self.doc_manager.pages) - 1)
            self.sidebar_page_list.setCurrentRow(sel_idx)
        if hasattr(self, "gallery_view") and self.gallery_view:
            self.gallery_view.refresh_gallery(select_last=False, incremental=False)
        if hasattr(self, "ocr_view") and self.ocr_view:
            self.ocr_view.load_page(min(page_idx, max(0, len(self.doc_manager.pages) - 1)))

        self._close_inline_page_preview()
        self._clear_last_scan_fingerprint()
        self.status_bar.showMessage(
            f"Page {page_num} discarded. Place the replacement page under the scanner and press SCAN (Space) to save as Page {page_num}.",
            7000,
        )

    def discard_sidebar_page(self, page_idx: int):
        """Discards a scanned page selected from the sidebar with confirmation."""
        if not (0 <= page_idx < len(self.doc_manager.pages)):
            return

        page_num = self.doc_manager.pages[page_idx].page_num

        from .osm_scanner_view import StyledConfirmDialog
        dlg = StyledConfirmDialog(
            title="Confirm Discard",
            headline=f"Discard Page {page_num}?",
            description=f"This will discard page #{page_num} and remove it from the current session and draft PDF.",
            confirm_text="Discard Page",
            cancel_text="Cancel",
            is_danger=True,
            parent=self.window() or self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            # Synchronize deletion across doc_manager and live booklet state
            if hasattr(self, "osm_view") and 0 <= page_idx < len(getattr(self.osm_view, "live_booklet_images", [])):
                if hasattr(self.osm_view, "discard_page"):
                    self.osm_view.discard_page(page_idx + 1, sync_doc_manager=True)
                else:
                    self.doc_manager.delete_page(page_idx)
            else:
                self.doc_manager.delete_page(page_idx)

            # Refresh sidebar, gallery, and OCR inspector views (rebuild cleanly without stale items)
            self.refresh_sidebar_pages(select_last=False, incremental=False)
            if len(self.doc_manager.pages) > 0:
                next_sel = min(page_idx, len(self.doc_manager.pages) - 1)
                self.sidebar_page_list.setCurrentRow(next_sel)
                if getattr(self, "_inline_preview_idx", -1) >= 0:
                    self._inline_preview_idx = next_sel
            if hasattr(self, "gallery_view") and self.gallery_view:
                self.gallery_view.refresh_gallery(select_last=False, incremental=False)
            if hasattr(self, "ocr_view") and self.ocr_view:
                self.ocr_view.load_page(min(page_idx, max(0, len(self.doc_manager.pages) - 1)))
            self._sync_inline_preview_after_pages_changed()
            self._clear_last_scan_fingerprint()
            self.status_bar.showMessage(f"Page {page_num} discarded.", 4000)

    def delete_sidebar_page(self, page_idx: int):
        """Compatibility alias for discarding a sidebar page."""
        self.discard_sidebar_page(page_idx)

    def _on_gallery_page_deleted(self, page_idx: int):
        """Synchronizes single-page deletion from Gallery across live booklet state, sidebar, and OCR inspector."""
        if hasattr(self, "osm_view") and 0 <= page_idx < len(getattr(self.osm_view, "live_booklet_images", [])):
            if hasattr(self.osm_view, "discard_page"):
                self.osm_view.discard_page(page_idx + 1, sync_doc_manager=False)
        self.refresh_sidebar_pages(select_last=False, incremental=False)
        if hasattr(self, "ocr_view") and self.ocr_view:
            self.ocr_view.load_page(min(page_idx, max(0, len(self.doc_manager.pages) - 1)))
        self._sync_inline_preview_after_pages_changed()
        self._clear_last_scan_fingerprint()
        self.status_bar.showMessage(f"Page {page_idx + 1} deleted.", 4000)

    def _on_clear_all_pages_clicked(self, checked: bool = False, skip_confirm: bool = False):
        """Discards and deletes all scanned images across doc_manager, gallery, sidebar, and active OSM session."""
        dm_pages = list(getattr(getattr(self, "doc_manager", None), "pages", []) or [])
        live_pages = list(getattr(getattr(self, "osm_view", None), "live_booklet_images", []) or [])
        total = max(len(dm_pages), len(live_pages))
        if total <= 0:
            return

        suppress = bool(getattr(getattr(self, "osm_view", None), "_suppress_dialogs", False))
        if not skip_confirm and not suppress:
            from .osm_scanner_view import StyledConfirmDialog
            dlg = StyledConfirmDialog(
                title="Confirm Discard All",
                headline="Discard All Scanned Images?",
                description=f"This will delete all {total} scanned image(s) from the gallery and reset the current booklet session.",
                confirm_text="Discard All",
                cancel_text="Cancel",
                is_danger=True,
                parent=self,
            )
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return

        paths_to_delete = set()
        for page in dm_pages:
            for attr in ("raw_path", "processed_path", "thumbnail_path"):
                p = getattr(page, attr, None)
                if p:
                    paths_to_delete.add(p)
        for p in live_pages:
            if p:
                paths_to_delete.add(p)

        if getattr(self, "doc_manager", None) is not None:
            self.doc_manager.clear_project()
        if hasattr(self, "gallery_view") and self.gallery_view:
            self.gallery_view.refresh_gallery(select_last=False, incremental=False)
        self._on_gallery_pages_cleared()

        for img_path in paths_to_delete:
            try:
                if os.path.isfile(img_path):
                    os.remove(img_path)
            except Exception:
                pass
        self.status_bar.showMessage("All gallery images discarded.", 4000)

    def _on_gallery_pages_cleared(self):
        """Clears all scanned pages and resets booklet/sequence/OCR/banner state across the entire app."""
        self._pending_rescan_insert_idx = None
        self._pending_rescan_page_num = None
        self._close_inline_page_preview()
        self._clear_last_scan_fingerprint()
        self.refresh_sidebar_pages(select_last=False, incremental=False)
        if hasattr(self, "ocr_view") and self.ocr_view:
            self.ocr_view.load_page(0)
        if hasattr(self, "page_turn_detector"):
            self.page_turn_detector.reset()
        self._last_sequence_error_data = None
        if hasattr(self, "btn_banner_correct"):
            self.btn_banner_correct.setVisible(False)
        if hasattr(self, "osm_view") and self.osm_view:
            keep_active = getattr(self.osm_view, "_live_session_active", False)
            if hasattr(self.osm_view, "clear_all_session_pages"):
                self.osm_view.clear_all_session_pages(keep_session_active=keep_active, sync_doc_manager=False)
            if keep_active and hasattr(self, "lbl_banner_detail"):
                tpl = self.osm_view._get_active_template_config()
                tot = int(tpl.get("total_pages", 32))
                self.lbl_banner_detail.setText(
                    f"<span style='color: #64748b;'><b>PDF On-The-Go:</b> <b style='color: #0f766e;'>0 / {tot}</b> pages scanned  •  Cleared — Ready to scan from Page 1</span>"
                )
            else:
                self._update_banner_ui_standard()
        self.refresh_sidebar_pages(select_last=False, incremental=False)
        self.status_bar.showMessage("All scanned pages cleared.", 4000)

    def _create_sidebar_page_item(self, idx: int, page) -> QListWidgetItem:
        """Helper to create a configured thumbnail list widget item for a scanned page."""
        item = QListWidgetItem()
        item.setText(f"Page {page.page_num}")
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setData(Qt.ItemDataRole.UserRole, idx)

        thumb_p = page.thumbnail_path or page.processed_path or page.raw_path
        if thumb_p and os.path.exists(thumb_p):
            pix = QPixmap(thumb_p)
            if not pix.isNull():
                scaled_pix = pix.scaled(
                    130, 160,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
                item.setIcon(QIcon(scaled_pix))
        return item

    def refresh_sidebar_pages(self, select_last: bool = True, incremental: bool = True):
        """Refreshes the sidebar page list to display every scanned page with fast incremental append."""
        if not hasattr(self, "sidebar_page_list"):
            return
        pages = self.doc_manager.pages
        total = len(pages)
        live_total = len(getattr(getattr(self, "osm_view", None), "live_booklet_images", []) or [])
        if hasattr(self, "lbl_sidebar_pages_title"):
            self.lbl_sidebar_pages_title.setText(f"Pages ({total})")
        if hasattr(self, "btn_clear_all_pages"):
            self.btn_clear_all_pages.setEnabled((total > 0) or (live_total > 0))

        curr_count = self.sidebar_page_list.count()
        self._update_finalize_button_state()
        if incremental and 0 < curr_count <= total:
            for idx in range(curr_count, total):
                item = self._create_sidebar_page_item(idx, pages[idx])
                self.sidebar_page_list.addItem(item)
            if total > 0 and select_last:
                target_idx = total - 1
                self.sidebar_page_list.setCurrentRow(target_idx)
                it = self.sidebar_page_list.item(target_idx)
                if it:
                    self.sidebar_page_list.scrollToItem(it)
            return

        self.sidebar_page_list.clear()
        for idx, page in enumerate(pages):
            item = self._create_sidebar_page_item(idx, page)
            self.sidebar_page_list.addItem(item)

        if total > 0:
            target_idx = (total - 1) if select_last else 0
            self.sidebar_page_list.setCurrentRow(target_idx)
            it = self.sidebar_page_list.item(target_idx)
            if it:
                self.sidebar_page_list.scrollToItem(it)

    def _update_last_scan_preview(self, img_or_path=None, page_num: int = 1):
        """Compatibility wrapper that refreshes all pages in the sidebar."""
        self.refresh_sidebar_pages(select_last=True)

    def _execute_quick_export(self):
        if not hasattr(self, "combo_export_format"):
            return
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
        self.auto_page_turn_enabled = bool(checked)
        if hasattr(self, "chk_auto_turn") and self.chk_auto_turn.isChecked() != self.auto_page_turn_enabled:
            self.chk_auto_turn.blockSignals(True)
            self.chk_auto_turn.setChecked(self.auto_page_turn_enabled)
            self.chk_auto_turn.blockSignals(False)
        self._update_auto_scan_button()
        if checked:
            if hasattr(self, "page_turn_detector"):
                self.page_turn_detector.reset()
                if self.last_frame_raw is not None:
                    self.page_turn_detector.set_last_captured_frame(self.last_frame_raw)
            self._turn_detect_timer.start()
            if hasattr(self, "status_bar") and self.status_bar:
                self.status_bar.showMessage("⚡ Auto Scan active: Zero-movement required before auto-capture (Spacebar/SCAN always available).")
        else:
            self._turn_detect_timer.stop()
            if hasattr(self, "page_turn_detector"):
                self.page_turn_detector.reset()
            if hasattr(self, "camera_view"):
                self.camera_view.set_hand_detected(False)
            if hasattr(self, "status_bar") and self.status_bar:
                self.status_bar.showMessage("Auto Scan paused (use Spacebar or SCAN button).")

    def _check_page_turn(self):
        """Monitors camera feed and triggers scan ONLY after page has finished turning and settled steady & clear."""
        if not self.auto_page_turn_enabled or not self.has_active_camera() or self.last_frame_raw is None or self.is_capturing:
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
            self.status_bar.showMessage("Document 100% steady & clear! Capturing...")
            self.trigger_capture(show_popup=False)

    def _clear_last_scan_fingerprint(self):
        """Resets cached immediate frame fingerprint and prunes dead page entries."""
        self._last_scanned_frame_fingerprint = None
        pages = list(getattr(self.doc_manager, "pages", []) or [])
        if not pages:
            self._full_frame_history = []
        elif hasattr(self, "_full_frame_history"):
            active_set = set(pages)
            self._full_frame_history = [
                entry for entry in self._full_frame_history
                if any(pg in active_set for pg in entry.get("pages", []))
            ]

    def _find_matching_full_frame_entries(self, frame) -> List[Dict[str, Any]]:
        """Returns earlier active capture batches whose raw frame visually matches frame."""
        if frame is None:
            return []
        pages = list(getattr(self.doc_manager, "pages", []) or [])
        has_live = hasattr(self, "osm_view") and bool(getattr(self.osm_view, "live_booklet_images", []))
        if not pages and not has_live:
            self._last_scanned_frame_fingerprint = None
            self._full_frame_history = []
            return []

        active_set = set(pages)
        history = list(getattr(self, "_full_frame_history", []) or [])
        kept_history = []
        matches = []
        curr_fp = CZURImageProcessor.compute_frame_fingerprint(frame)
        if curr_fp is None:
            return []
        for entry in history:
            entry_pages = [pg for pg in entry.get("pages", []) if pg in active_set]
            if not entry_pages:
                continue
            cleaned = {"fp": entry.get("fp"), "pages": entry_pages}
            kept_history.append(cleaned)
            fp = cleaned.get("fp")
            if fp is not None:
                is_match, _ = CZURImageProcessor.are_fingerprints_duplicate(curr_fp, fp)
                if is_match:
                    matches.append(cleaned)
        self._full_frame_history = kept_history
        return matches

    def _is_duplicate_scan(self, frame) -> bool:
        """
        Strictly checks whether frame visually matches ANY previously scanned active page
        (adjacent or earlier in the session/booklet).
        """
        if frame is None:
            return False

        has_existing = bool(getattr(self.doc_manager, "pages", [])) or (
            hasattr(self, "osm_view") and bool(getattr(self.osm_view, "live_booklet_images", []))
        )
        if not has_existing:
            self._last_scanned_frame_fingerprint = None
            self._full_frame_history = []
            return False

        prev_fp = getattr(self, "_last_scanned_frame_fingerprint", None)
        if prev_fp is not None:
            is_dup, _ = CZURImageProcessor.is_duplicate_scan_frame(frame, prev_fp)
            if is_dup:
                return True

        if self._find_matching_full_frame_entries(frame):
            return True

        checked_ids = set()
        for pg in getattr(self.doc_manager, "pages", []) or []:
            raw_fp = getattr(pg, "_raw_capture_fp", None)
            if raw_fp is not None and id(raw_fp) not in checked_ids:
                checked_ids.add(id(raw_fp))
                is_hist_dup, _ = CZURImageProcessor.is_duplicate_scan_frame(frame, raw_fp, change_threshold=0.015)
                if is_hist_dup:
                    return True
        return False

    def _check_and_record_capture_duplicates(
        self,
        new_pages: List[Any],
        capture_frame=None,
        pre_full_matches: Optional[List[Dict[str, Any]]] = None,
        is_pre_dup: bool = False,
    ) -> Tuple[bool, List[Tuple[Any, Any]], set]:
        """
        Records fingerprints for newly captured single or split pages and strictly checks
        for visual duplicates across ALL existing pages in the document/booklet.
        Returns (is_any_dup, matched_page_pairs, dup_page_set).
        """
        if not new_pages:
            return bool(is_pre_dup), [], set()

        all_pages = list(getattr(self.doc_manager, "pages", []) or [])
        new_set = set(new_pages)
        prior_pages = [pg for pg in all_pages if pg not in new_set]

        # Tag facing-spread side and shared spread stem on newly added pages
        batch_stem = f"batch_{id(new_pages)}_{time.time_ns()}" if len(new_pages) == 2 else None
        for idx_p, pg in enumerate(new_pages):
            p_path = getattr(pg, "processed_path", None) or getattr(pg, "raw_path", "")
            inf_side, inf_stem = CZURImageProcessor._infer_side_and_stem(p_path)
            if len(new_pages) == 2:
                pg._page_side = inf_side or ("left" if idx_p == 0 else "right")
                pg._spread_stem = inf_stem or batch_stem
            else:
                pg._page_side = getattr(pg, "_page_side", None) or inf_side
                pg._spread_stem = getattr(pg, "_spread_stem", None) or inf_stem

        def _pg_side_stem(pg_obj):
            s = getattr(pg_obj, "_page_side", None)
            st = getattr(pg_obj, "_spread_stem", None)
            if s is None or st is None:
                pp = getattr(pg_obj, "processed_path", None) or getattr(pg_obj, "raw_path", "")
                inf_s, inf_st = CZURImageProcessor._infer_side_and_stem(pp, explicit_side=s)
                s = s or inf_s
                st = st or inf_st
            return s, st

        def _can_pair(pg_a, pg_b):
            sa, sta = _pg_side_stem(pg_a)
            sb, stb = _pg_side_stem(pg_b)
            if sta and stb and sta == stb:
                return False
            if sa and sb and sa != sb:
                return False
            return True

        # Record full raw capture frame mapped to its generated page(s)
        if capture_frame is not None:
            full_fp = CZURImageProcessor.compute_frame_fingerprint(capture_frame)
            if full_fp is not None:
                if not hasattr(self, "_full_frame_history"):
                    self._full_frame_history = []
                self._full_frame_history.append({"fp": full_fp, "pages": list(new_pages)})

        # Pair split/single pages from any matching prior full-frame captures (e.g., Book mode Page 2 & 3)
        matched_pairs: List[Tuple[Any, Any]] = []
        dup_pages_found = set()
        for entry in (pre_full_matches or []):
            orig_pages = [pg for pg in entry.get("pages", []) if pg in prior_pages]
            if len(orig_pages) == len(new_pages):
                for orig_pg, new_pg in zip(orig_pages, new_pages):
                    if _can_pair(orig_pg, new_pg):
                        matched_pairs.append((orig_pg, new_pg))
                        dup_pages_found.add(new_pg)

        # Ensure per-page visual fingerprints are cached on every page & compare all new pages vs compatible prior pages
        for pg in all_pages:
            if getattr(pg, "_dup_fingerprint", None) is None:
                p_src = getattr(pg, "processed_path", None) or getattr(pg, "raw_path", "")
                p_img = CZURImageProcessor._load_image_for_fingerprint(p_src)
                if p_img is not None:
                    pg._dup_fingerprint = CZURImageProcessor.compute_frame_fingerprint(p_img)

        for new_pg in new_pages:
            fp_new = getattr(new_pg, "_dup_fingerprint", None)
            if fp_new is None:
                continue
            for prior_pg in prior_pages:
                if not _can_pair(prior_pg, new_pg):
                    continue
                fp_prior = getattr(prior_pg, "_dup_fingerprint", None)
                if fp_prior is None:
                    continue
                is_match, _ = CZURImageProcessor.are_fingerprints_duplicate(fp_new, fp_prior)
                if is_match:
                    matched_pairs.append((prior_pg, new_pg))
                    dup_pages_found.add(new_pg)

        # Fallback link if pre-scan guard fired on immediate predecessor without pair match
        if is_pre_dup and not matched_pairs and prior_pages:
            if len(prior_pages) >= len(new_pages):
                tail_prior = prior_pages[-len(new_pages):]
                for orig_pg, new_pg in zip(tail_prior, new_pages):
                    if _can_pair(orig_pg, new_pg):
                        matched_pairs.append((orig_pg, new_pg))
                        dup_pages_found.add(new_pg)
            else:
                matched_pairs.append((prior_pages[-1], new_pages[0]))
                dup_pages_found.add(new_pages[0])

        is_any_dup = bool(is_pre_dup or dup_pages_found)
        return is_any_dup, matched_pairs, dup_pages_found

    def _notify_duplicate_detected(self):
        """Updates status bar and plays audible warning alert when a duplicate scan occurs."""
        self.status_bar.showMessage(
            "[!] Duplicate Scan Alert: Same page scanned twice! Opening correction popup...", 8000
        )
        try:
            import winsound
            winsound.Beep(850, 220)
        except Exception:
            pass

    def _collect_duplicate_images(
        self,
        added_pages: List[Any],
        matched_page_pairs: Optional[List[Tuple[Any, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """Collects ALL original & duplicate occurrences across ALL duplicated pages."""
        all_pages = list(getattr(self.doc_manager, "pages", []) or [])
        if not all_pages:
            return []

        added_set = set(added_pages or [])
        page_to_idx = {pg: idx for idx, pg in enumerate(all_pages)}

        live_det = []
        skip_count = 0
        if hasattr(self, "osm_view") and self.osm_view is not None:
            live_det = list(getattr(self.osm_view, "live_detected_pages", []) or [])
            try:
                tpl = self.osm_view._get_active_template_config()
                skip_count = int((tpl or {}).get("skip_pages", 0) or 0)
            except Exception:
                skip_count = 0

        records = []
        for idx, pg in enumerate(all_pages):
            p_path = getattr(pg, "processed_path", None) or getattr(pg, "raw_path", "")
            fp = getattr(pg, "_dup_fingerprint", None)
            det_p = live_det[idx] if idx < len(live_det) else None
            records.append({
                "scan_idx": idx + 1,
                "image_path": p_path,
                "fingerprint": fp,
                "detected_page": det_p,
                "is_cover": ((idx + 1) <= skip_count),
                "is_current": (pg in added_set),
                "page_side": getattr(pg, "_page_side", None),
                "spread_stem": getattr(pg, "_spread_stem", None),
            })

        force_links: List[Tuple[int, int]] = []
        for orig_pg, curr_pg in (matched_page_pairs or []):
            ia = page_to_idx.get(orig_pg)
            ib = page_to_idx.get(curr_pg)
            if ia is not None and ib is not None and ia != ib:
                force_links.append((ia, ib))

        spread_pairs: List[Tuple[int, int]] = []
        seen_sp = set()
        for pg in all_pages:
            gp = getattr(pg, "_spread_group_pages", None) or []
            if len(gp) == 2 and gp[0] in page_to_idx and gp[1] in page_to_idx:
                i0, i1 = page_to_idx[gp[0]], page_to_idx[gp[1]]
                if i0 != i1 and (i0, i1) not in seen_sp:
                    seen_sp.add((i0, i1))
                    spread_pairs.append((i0, i1))

        entries = CZURImageProcessor.collect_all_duplicate_entries(
            records,
            force_link_pairs=force_links,
            spread_pairs=spread_pairs,
        )
        for pg, rec in zip(all_pages, records):
            if rec.get("fingerprint") is not None:
                pg._dup_fingerprint = rec["fingerprint"]
        return entries

    def _delete_standard_preview_from_dialog(self, entry: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
        """Removes one exact preview card chosen by right-click delete in Standard Scanning mode."""
        s_idx = entry.get("scan_idx")
        target_path = str(entry.get("image_path") or "").strip()
        del_idx = None
        if isinstance(s_idx, int) and 1 <= s_idx <= len(self.doc_manager.pages):
            del_idx = s_idx - 1
        elif target_path:
            norm_t = os.path.normcase(os.path.abspath(target_path))
            for i, pg in enumerate(self.doc_manager.pages):
                p_path = getattr(pg, "processed_path", None) or getattr(pg, "raw_path", "")
                if p_path and os.path.normcase(os.path.abspath(p_path)) == norm_t:
                    del_idx = i
                    break
        if del_idx is not None and 0 <= del_idx < len(self.doc_manager.pages):
            self.doc_manager.delete_page(del_idx)
            self._clear_last_scan_fingerprint()
            if hasattr(self, "gallery_view") and self.gallery_view:
                self.gallery_view.refresh_gallery(select_last=True, incremental=False)
            self.refresh_sidebar_pages(select_last=True, incremental=False)
            self._sync_inline_preview_after_pages_changed()
        return self._collect_duplicate_images([])

    def _open_duplicate_correction_dialog(
        self,
        added_pages: List[Any],
        matched_page_pairs: Optional[List[Tuple[Any, Any]]] = None,
    ):
        """Opens SequenceCorrectionDialog in Standard Scanning with all duplicate occurrences across all pages."""
        all_pages = list(getattr(self.doc_manager, "pages", []) or [])
        if not added_pages and not all_pages:
            return
        from .sequence_correction_dialog import SequenceCorrectionDialog

        dup_images = self._collect_duplicate_images(added_pages, matched_page_pairs=matched_page_pairs)
        if not added_pages and len(dup_images) < 2:
            return

        ref_page = added_pages[0] if added_pages else all_pages[-1]
        img_path = getattr(ref_page, "processed_path", None) or getattr(ref_page, "raw_path", "")
        scan_idx = len(all_pages)
        tpl = (
            self.osm_view._get_active_template_config()
            if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_template_config")
            else {}
        )
        dup_groups = len({d.get("dup_group_id") for d in dup_images if d.get("dup_group_id") is not None})
        status_text = (
            f"✖ Duplicate Scan: {dup_groups} Page(s) Duplicated ({len(dup_images)} Matching Images)"
            if dup_groups > 1 else
            "✖ Duplicate Scan: Same page scanned twice! (Identical to previous scan)"
        )
        dlg = SequenceCorrectionDialog(
            image_path=img_path,
            scan_idx=scan_idx,
            total_exp=max(scan_idx, 1),
            expected_page=None,
            detected_page=None,
            raw_text="[Visual Duplicate Detected]",
            confidence=1.0,
            status=status_text,
            seq_error_type="DUPLICATE",
            page_no_roi=tpl.get("page_no_position") if tpl else None,
            right_page_no_roi=tpl.get("right_page_no_position") if tpl else None,
            template_config=tpl,
            parent=self,
            duplicate_images=dup_images,
            on_delete_preview_callback=self._delete_standard_preview_from_dialog,
        )
        res = dlg.exec()
        if res == QDialog.DialogCode.Accepted and dlg.result_action in ("DISCARD", "RESCAN", "RECAPTURE"):
            # Discard ALL duplicate instances across every duplicated page
            discard_indices = dlg.get_discard_duplicate_indices() if dlg.is_duplicate_comparison else []
            removed_any = False
            lowest_removed_idx = None
            for s_idx in discard_indices:
                row_del = s_idx - 1
                if 0 <= row_del < len(self.doc_manager.pages):
                    self.doc_manager.delete_page(row_del)
                    removed_any = True
                    lowest_removed_idx = row_del if lowest_removed_idx is None else min(lowest_removed_idx, row_del)
            # Also ensure any remaining ungrouped added_pages are cleaned up if nothing was marked via metadata
            if not removed_any:
                for pg in reversed(added_pages or []):
                    if pg in self.doc_manager.pages:
                        idx = self.doc_manager.pages.index(pg)
                        self.doc_manager.delete_page(idx)
                        lowest_removed_idx = idx if lowest_removed_idx is None else min(lowest_removed_idx, idx)

            self._clear_last_scan_fingerprint()
            if dlg.result_action in ("RESCAN", "RECAPTURE") and lowest_removed_idx is not None:
                self._pending_rescan_insert_idx = max(0, min(lowest_removed_idx, len(self.doc_manager.pages)))
            if hasattr(self, "gallery_view") and self.gallery_view:
                self.gallery_view.refresh_gallery(select_last=True, incremental=False)
            self.refresh_sidebar_pages(select_last=True, incremental=False)
            self._sync_inline_preview_after_pages_changed()
            if dlg.result_action == "DISCARD":
                self.status_bar.showMessage("All duplicate scan instances discarded.", 5000)
            else:
                self.status_bar.showMessage("All duplicate scan instances discarded. Place the correct page and press SCAN (Space).", 6000)
        elif res == QDialog.DialogCode.Accepted and dlg.result_action == "RESOLVED_BY_DELETE":
            self.status_bar.showMessage("Duplicate preview deleted — zero duplicate pages remaining.", 5000)

    def _dispatch_captured_pages(
        self,
        new_pages: List[Any],
        is_dup: bool,
        show_popup: bool = True,
        single_page_override_path: Optional[str] = None,
        matched_page_pairs: Optional[List[Tuple[Any, Any]]] = None,
        dup_page_set: Optional[set] = None,
    ):
        """Routes newly captured pages to OSM live session or Standard Scanning and opens correction popup on duplicates."""
        if is_dup:
            self._notify_duplicate_detected()

        # If a previous "Discard & Rescan" armed a target slot, place the new scan(s) at that exact position
        pending_insert_idx = getattr(self, "_pending_rescan_insert_idx", None)
        if pending_insert_idx is not None and new_pages:
            self._pending_rescan_insert_idx = None
            self._pending_rescan_page_num = None
            pending_insert_idx = max(0, min(pending_insert_idx, max(0, len(self.doc_manager.pages) - len(new_pages))))
            for offset, pg in enumerate(new_pages):
                if pg in self.doc_manager.pages:
                    cur_i = self.doc_manager.pages.index(pg)
                    target_i = min(pending_insert_idx + offset, len(self.doc_manager.pages) - 1)
                    if cur_i != target_i:
                        self.doc_manager.move_page(cur_i, target_i)

        live_active = hasattr(self, "osm_view") and getattr(self.osm_view, "_live_session_active", False)
        if live_active:
            cfg_ok, cfg_err = self.osm_view.validate_active_configuration()
            if not cfg_ok:
                self.status_bar.showMessage(f"[!] Scan Blocked: Configuration error: {cfg_err}")
                if show_popup:
                    QMessageBox.warning(
                        self, "Configuration Check Failed",
                        f"Configuration check failed during scan:\n{cfg_err}\n\nPlease check project configuration."
                    )
            else:
                existing_live = list(getattr(self.osm_view, "live_booklet_images", []) or [])
                live_path_to_row = {
                    os.path.normcase(os.path.abspath(lp)): lidx
                    for lidx, lp in enumerate(existing_live)
                    if lp
                }
                base_new_row = len(existing_live)
                new_page_to_row = {
                    pg: ((pending_insert_idx + idx_np) if pending_insert_idx is not None else (base_new_row + idx_np))
                    for idx_np, pg in enumerate(new_pages)
                }
                live_links: List[Tuple[int, int]] = []
                for orig_pg, curr_pg in (matched_page_pairs or []):
                    orig_p = getattr(orig_pg, "processed_path", None) or getattr(orig_pg, "raw_path", "")
                    ra = live_path_to_row.get(os.path.normcase(os.path.abspath(orig_p))) if orig_p else None
                    rb = new_page_to_row.get(curr_pg)
                    if ra is not None and rb is not None and ra != rb:
                        live_links.append((ra, rb))

                if single_page_override_path and len(new_pages) <= 1:
                    first_pg = new_pages[0] if new_pages else None
                    self.osm_view.on_live_scan_page_added(
                        single_page_override_path,
                        is_visual_duplicate=is_dup,
                        suppress_popup=not show_popup,
                        insert_at_idx=pending_insert_idx,
                        force_link_pairs=live_links,
                        page_side=getattr(first_pg, "_page_side", None) if first_pg else None,
                        spread_stem=getattr(first_pg, "_spread_stem", None) if first_pg else None,
                    )
                else:
                    already_split = len(new_pages) > 1
                    spread_paths = [p.processed_path or p.raw_path for p in new_pages] if already_split else None
                    batch_id = f"cap_{time.time_ns()}" if already_split else None
                    batch_total = len(new_pages) if already_split else 1
                    for idx_p, p in enumerate(new_pages):
                        p_is_dup = bool((dup_page_set and p in dup_page_set) or is_dup)
                        self.osm_view.on_live_scan_page_added(
                            p.processed_path or p.raw_path,
                            is_visual_duplicate=p_is_dup,
                            suppress_popup=not show_popup,
                            defer_pdf=(idx_p < len(new_pages) - 1),
                            skip_auto_split=True,
                            insert_at_idx=(pending_insert_idx + idx_p) if pending_insert_idx is not None else None,
                            batch_id=batch_id,
                            batch_total=batch_total,
                            force_link_pairs=live_links,
                            page_side=getattr(p, "_page_side", None),
                            spread_stem=getattr(p, "_spread_stem", None),
                            companion_paths=spread_paths,
                        )

        use_incremental = (pending_insert_idx is None)
        if hasattr(self, "gallery_view") and self.gallery_view:
            self.gallery_view.refresh_gallery(select_last=(pending_insert_idx is None), incremental=use_incremental)
        if new_pages:
            self.open_sidebar()
            self.refresh_sidebar_pages(select_last=(pending_insert_idx is None), incremental=use_incremental)
            if pending_insert_idx is not None and 0 <= pending_insert_idx < self.sidebar_page_list.count():
                self.sidebar_page_list.setCurrentRow(pending_insert_idx)
                it = self.sidebar_page_list.item(pending_insert_idx)
                if it:
                    self.sidebar_page_list.scrollToItem(it)

        if is_dup and show_popup and not live_active and new_pages:
            self._open_duplicate_correction_dialog(new_pages, matched_page_pairs=matched_page_pairs)

    def trigger_capture(self, _checked: bool = False, show_popup: bool = True):
        """Execute capture of current document frame with illumination checking and template auto-rotation."""
        if self.is_capturing:
            return

        if self._is_correction_window_open():
            self.status_bar.showMessage("[!] Cannot scan while the correction window is open.")
            return

        if not (hasattr(self, "osm_view") and getattr(self.osm_view, "_live_session_active", False)):
            self.status_bar.showMessage("[!] Cannot scan: Click 'Start Project Scan' first.")
            if show_popup:
                QMessageBox.warning(
                    self,
                    "Project Scan Not Started",
                    "Please click 'Start Project Scan' before scanning.",
                )
            return

        if not self.has_active_camera():
            self.status_bar.showMessage("[!] Cannot scan: No active camera or CZUR scanner connected to this PC.")
            if show_popup:
                QMessageBox.warning(
                    self,
                    "No Camera Detected",
                    "Cannot scan or capture images because no camera is currently connected or turned on.\n\n"
                    "Please connect a CZUR scanner or webcam to this PC and ensure the camera is active before scanning."
                )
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

        # Check illumination level before capturing (block click/capture if too dark)
        if self.block_low_light:
            if curr_brightness < self.min_brightness_threshold:
                self.current_brightness = curr_brightness
                self._update_scan_button_state()
                err_msg = (
                    f"Low Light Error: Illumination is too low ({curr_brightness:.1f}% < {self.min_brightness_threshold:.0f}%).\n\n"
                    "Capture is blocked in low light. Please turn on the scanner lights or improve lighting before scanning."
                )
                self.status_bar.showMessage(
                    f"[!] Capture Blocked — Low Light ({curr_brightness:.1f}% < {self.min_brightness_threshold:.0f}%). Turn on scanner lights."
                )
                self.camera_view.update()
                if show_popup:
                    QMessageBox.critical(self, "Low Light — Capture Blocked", err_msg)
                return

        # Check for hand or foreign object on document before capturing (block manual Spacebar / button capture)
        has_obj, obj_kind, obj_desc, _ = CZURImageProcessor.detect_object_or_hand(capture_frame)
        self._object_or_hand_detected = bool(has_obj)
        self._object_detected_desc = obj_desc if has_obj else ""
        if hasattr(self, "camera_view"):
            self.camera_view.set_hand_detected(bool(has_obj))
        self._update_scan_button_state()
        if has_obj:
            label = "Hand / Finger" if obj_kind == "hand" else "Object"
            self.status_bar.showMessage(
                f"[!] Object Detected ({obj_desc}): Cannot scan while a hand or object is on the document."
            )
            if show_popup:
                QMessageBox.warning(
                    self,
                    "Object Detected",
                    f"Object Detected! ({label})\n\n"
                    f"{obj_desc}.\n\n"
                    "Please remove your hand or any object from the document before capturing the image."
                )
            return

        # Check if scanning a previously captured page/spread (adjacent or earlier)
        pre_full_matches = self._find_matching_full_frame_entries(capture_frame)
        is_dup = self._is_duplicate_scan(capture_frame)

        self.is_capturing = True
        try:
            # Camera shutter flash animation
            self.camera_view.trigger_flash()

            # Active Template Configuration
            active_tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_template_config") else None

            # Capture Options (Professional Scan Pages Quality)
            color_mode = getattr(self, "default_color_mode", ColorMode.COLOR_ENHANCED)
            if active_tpl and active_tpl.get("color_mode"):
                color_mode = active_tpl.get("color_mode")
            remove_fingers = False
            auto_deskew = self.chk_auto_deskew.isChecked()
            auto_crop = self.chk_auto_crop.isChecked()
            flatten_curve = self.chk_flatten.isChecked()
            is_book_mode = self._is_split_mode_enabled(active_tpl)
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

            # Audio confirmation beep AFTER photo is clicked & saved
            self.play_scan_beep()

            # Update detector with last captured frame & record fingerprint for duplicate guard
            if self.last_frame_raw is not None:
                if hasattr(self, "page_turn_detector"):
                    self.page_turn_detector.set_last_captured_frame(self.last_frame_raw)
            cur_raw_fp = CZURImageProcessor.compute_frame_fingerprint(capture_frame)
            self._last_scanned_frame_fingerprint = cur_raw_fp
            for pg in new_pages or []:
                pg._raw_capture_fp = cur_raw_fp
                pg._spread_group_pages = list(new_pages)
            is_dup, matched_pairs, dup_page_set = self._check_and_record_capture_duplicates(
                new_pages,
                capture_frame=capture_frame,
                pre_full_matches=pre_full_matches,
                is_pre_dup=is_dup,
            )

            self._dispatch_captured_pages(
                new_pages,
                is_dup=is_dup,
                show_popup=show_popup,
                matched_page_pairs=matched_pairs,
                dup_page_set=dup_page_set,
            )
            total_pages = len(self.doc_manager.pages)
            if not is_dup and not getattr(self.osm_view, "_live_session_active", False):
                self.status_bar.showMessage(
                    f"✓ Page {total_pages} scanned! Ready for Page {total_pages + 1} (Turn page / Space / Pedal)"
                )
        except Exception as e:
            self.status_bar.showMessage(f"Capture error: {e}")
        finally:
            self.is_capturing = False

    def capture_frame_for_correction(
        self,
        target_page_num: Optional[int] = None,
        target_side: Optional[str] = None,
    ) -> Tuple[Optional[str], Optional[Any], str]:
        """
        Captures and processes a single frame from the live scanner for page replacement.
        Matches the active scan mode (splitting Book/Facing Spread left or right half when needed)
        and template quality settings so the preview clarity & dimensions match the original scan.
        Returns (saved_processed_image_path, raw_frame_ndarray, status_message).
        """
        if not self.has_active_camera() or self.last_frame_raw is None:
            return None, None, "No active camera or CZUR scanner is connected to this PC."

        self.open_sidebar()
        capture_frame = self.last_frame_raw.copy()
        try:
            active_tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_template_config") else None
            auto_rotate = self.chk_auto_rotate_template.isChecked() if hasattr(self, "chk_auto_rotate_template") else self.auto_rotate_template

            is_book_mode = MainWindow._is_split_mode_enabled_for_host(self, active_tpl)

            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
            target_pg = target_page_num or 1

            eff_side = str(target_side or "").strip().lower()
            if eff_side not in ("left", "right", "flat"):
                eff_side = ("left" if (target_pg % 2 == 1) else "right") if is_book_mode else "flat"

            is_landscape_frame = bool(
                capture_frame is not None and len(capture_frame.shape) >= 2 and capture_frame.shape[1] > 1.15 * capture_frame.shape[0]
            )
            page_raw = capture_frame
            side_suffix = ""
            if eff_side in ("left", "right") and (is_landscape_frame or is_book_mode):
                left_raw, right_raw = CZURImageProcessor.split_facing_pages(capture_frame)
                page_raw = right_raw if eff_side == "right" else left_raw
                side_suffix = f"_{eff_side}"

            raw_filename = f"correction_raw_p{target_pg}{side_suffix}_{ts}.jpg"
            proc_filename = f"correction_proc_p{target_pg}{side_suffix}_{ts}.jpg"

            save_dir = getattr(self.doc_manager, "raw_dir", "scratch")
            proc_dir = getattr(self.doc_manager, "proc_dir", getattr(self.doc_manager, "processed_dir", "scratch"))
            os.makedirs(save_dir, exist_ok=True)
            os.makedirs(proc_dir, exist_ok=True)

            raw_path = os.path.join(save_dir, raw_filename).replace("\\", "/")
            proc_path = os.path.join(proc_dir, proc_filename).replace("\\", "/")

            color_mode = getattr(self, "default_color_mode", ColorMode.COLOR_ENHANCED)
            if active_tpl and active_tpl.get("color_mode"):
                color_mode = active_tpl.get("color_mode")
            remove_fingers = False
            auto_deskew = self.chk_auto_deskew.isChecked() if hasattr(self, "chk_auto_deskew") else True
            auto_crop = self.chk_auto_crop.isChecked() if hasattr(self, "chk_auto_crop") else True
            flatten_curve = self.chk_flatten.isChecked() if hasattr(self, "chk_flatten") else False
            orientation = getattr(self, "scan_orientation", "auto")

            eff_brightness = getattr(self, "image_brightness", 0)
            eff_dpi = getattr(self, "scan_dpi", 300)
            eff_quality = getattr(self, "image_quality", 90)
            if active_tpl:
                if eff_dpi == 300 and active_tpl.get("dpi"):
                    try:
                        eff_dpi = int(active_tpl.get("dpi") or eff_dpi)
                    except (ValueError, TypeError):
                        pass
                if eff_quality == 90 and active_tpl.get("quality"):
                    try:
                        eff_quality = int(active_tpl.get("quality") or eff_quality)
                    except (ValueError, TypeError):
                        pass
                tpl_bright = int(active_tpl.get("brightness", 0) or 0)
                tpl_bpages = str(active_tpl.get("brightness_pages") or "ALL")
                if eff_brightness == 0 and tpl_bright != 0:
                    from utils.pdf_generator import PDFGenerator
                    if PDFGenerator.is_page_in_target_range(target_pg, tpl_bpages):
                        eff_brightness = tpl_bright

            if orientation and orientation != "auto":
                page_raw = CZURImageProcessor.enforce_orientation(page_raw, orientation)

            if cv2 is not None:
                _, raw_buf = cv2.imencode(".jpg", page_raw, [int(cv2.IMWRITE_JPEG_QUALITY), eff_quality])
                raw_buf.tofile(raw_path)

            processed = CZURImageProcessor.process_document_image(
                page_raw,
                color_mode=color_mode,
                remove_fingers=remove_fingers,
                auto_deskew=auto_deskew,
                auto_crop=auto_crop,
                flatten_curve=flatten_curve,
                template_config=active_tpl,
                auto_rotate_template=bool(auto_rotate and active_tpl),
                orientation=orientation,
                brightness=eff_brightness,
                target_dpi=eff_dpi,
            )

            if cv2 is not None:
                out_img = processed if processed is not None else page_raw
                _, proc_buf = cv2.imencode(".jpg", out_img, [int(cv2.IMWRITE_JPEG_QUALITY), eff_quality])
                proc_buf.tofile(proc_path)

            if hasattr(self, "camera_view"):
                self.camera_view.trigger_flash()
            self.play_scan_beep()

            return proc_path, page_raw, "OK"
        except Exception as e:
            return None, None, f"Capture error: {e}"

    def _on_usb_button_triggered(self, payload: Dict[str, Any]):
        """Unified handler for configured USB press-and-scan button, foot pedal, or CZUR hardware button."""
        if not self.has_active_camera():
            self.status_bar.showMessage("[!] Scan trigger ignored: No active camera connected to this PC.")
            return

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
        if not self.has_active_camera():
            self.status_bar.showMessage("[!] Hardware scan button ignored: No active camera connected to this PC.")
            return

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
                chk_img = cv2.imdecode(np.fromfile(file_path, dtype=np.uint8), cv2.IMREAD_COLOR)
                if chk_img is not None:
                    # Validate lighting on file if block_low_light is enabled
                    if self.block_low_light:
                        hw_brightness = CZURImageProcessor.calculate_brightness(chk_img)
                        if hw_brightness < self.min_brightness_threshold:
                            self.current_brightness = hw_brightness
                            self._update_scan_button_state()
                            self.status_bar.showMessage(
                                f"[!] Capture Blocked — Low Light ({hw_brightness:.1f}% < {self.min_brightness_threshold:.0f}%). Turn on scanner lights."
                            )
                            QMessageBox.critical(
                                self,
                                "Low Light — Capture Blocked",
                                f"Low Light Error: Illumination is too low ({hw_brightness:.1f}% < {self.min_brightness_threshold:.0f}%).\n\n"
                                "Capture is blocked in low light. Please turn on the scanner lights or improve lighting before scanning."
                            )
                            return

                    # Validate no hand or foreign object on file
                    hw_obj, hw_kind, hw_desc, _ = CZURImageProcessor.detect_object_or_hand(chk_img)
                    if hw_obj:
                        self._object_or_hand_detected = True
                        self._object_detected_desc = hw_desc
                        self.camera_view.set_hand_detected(True)
                        self._update_scan_button_state()
                        self.status_bar.showMessage(
                            f"[!] Object Detected ({hw_desc}): Cannot capture while a hand or object is on the document."
                        )
                        QMessageBox.warning(
                            self,
                            "Object Detected",
                            f"Object Detected! ({'Hand / Finger' if hw_kind == 'hand' else 'Object'})\n\n"
                            f"{hw_desc}.\n\n"
                            "Please remove your hand or any object from the document before capturing."
                        )
                        return

                    # Check if scanning a previously captured page via hardware button
                    pre_hw_matches = self._find_matching_full_frame_entries(chk_img)
                    is_hw_dup = self._is_duplicate_scan(chk_img)
                else:
                    pre_hw_matches = []
                    is_hw_dup = False

                self.camera_view.trigger_flash()
                color_mode = ColorMode.COLOR_ENHANCED
                remove_fingers = False
                auto_deskew = self.chk_auto_deskew.isChecked()
                auto_crop = self.chk_auto_crop.isChecked()
                flatten_curve = self.chk_flatten.isChecked()
                active_tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_template_config") else None
                is_book_mode = self._is_split_mode_enabled(active_tpl)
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
                fp_src = chk_img if ("chk_img" in locals() and chk_img is not None) else self.last_frame_raw
                self._last_scanned_frame_fingerprint = CZURImageProcessor.compute_frame_fingerprint(fp_src)
                is_hw_dup, hw_pairs, hw_dup_set = self._check_and_record_capture_duplicates(
                    new_hw_pages,
                    capture_frame=fp_src,
                    pre_full_matches=locals().get("pre_hw_matches", []),
                    is_pre_dup=bool(locals().get("is_hw_dup", False)),
                )

                self._dispatch_captured_pages(
                    new_hw_pages,
                    is_dup=is_hw_dup,
                    show_popup=True,
                    matched_page_pairs=hw_pairs,
                    dup_page_set=hw_dup_set,
                )
                total_pages = len(self.doc_manager.pages)
                if new_hw_pages and hasattr(self, "camera_view"):
                    self.camera_view.trigger_flash()
                if not locals().get("is_hw_dup", False):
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
            sdk_img = cv2.imdecode(np.fromfile(out_path, dtype=np.uint8), cv2.IMREAD_COLOR) if cv2 is not None and np is not None else None
            pre_sdk_matches = self._find_matching_full_frame_entries(sdk_img) if sdk_img is not None else []
            is_sdk_dup = self._is_duplicate_scan(sdk_img) if sdk_img is not None else False
            active_tpl = self.osm_view._get_active_template_config() if hasattr(self, "osm_view") and hasattr(self.osm_view, "_get_active_template_config") else None
            auto_rotate = self.chk_auto_rotate_template.isChecked() if hasattr(self, "chk_auto_rotate_template") else self.auto_rotate_template
            is_book_mode = self._is_split_mode_enabled(active_tpl)
            new_sdk_pages = self.doc_manager.add_scanned_image(
                out_path,
                template_config=active_tpl,
                auto_rotate_template=auto_rotate,
                orientation=self.scan_orientation,
                split_double_pages=is_book_mode
            )
            if hasattr(self, "page_turn_detector") and self.last_frame_raw is not None:
                self.page_turn_detector.set_last_captured_frame(self.last_frame_raw)
            fp_src = sdk_img if sdk_img is not None else self.last_frame_raw
            self._last_scanned_frame_fingerprint = CZURImageProcessor.compute_frame_fingerprint(fp_src)
            is_sdk_dup, sdk_pairs, sdk_dup_set = self._check_and_record_capture_duplicates(
                new_sdk_pages,
                capture_frame=fp_src,
                pre_full_matches=pre_sdk_matches,
                is_pre_dup=is_sdk_dup,
            )

            self._dispatch_captured_pages(
                new_sdk_pages,
                is_dup=is_sdk_dup,
                show_popup=True,
                single_page_override_path=(None if (is_book_mode and len(new_sdk_pages) > 1) else out_path),
                matched_page_pairs=sdk_pairs,
                dup_page_set=sdk_dup_set,
            )
            total_pages = len(self.doc_manager.pages)
            if new_sdk_pages and hasattr(self, "camera_view"):
                self.camera_view.trigger_flash()
            if not is_sdk_dup:
                self.status_bar.showMessage(f"Page {total_pages} captured from SDK!")
            # Audio confirmation beep AFTER scan processing & saving is complete
            self.play_scan_beep()
        elif self.last_frame_raw is not None and not self.is_capturing:
            self.trigger_capture()

    def _open_ocr_for_page(self, page_index: int):
        self.switch_main_tab_widget(self.ocr_view)
        self.ocr_view.load_page(page_index)

    def _open_settings(self):
        can_settings = auth_manager.is_admin() or auth_manager.has_permission("MANAGE_SETTINGS")
        if not can_settings:
            QMessageBox.warning(self, "Access Denied", "You do not have permission to access System Settings.")
            return
        if hasattr(self, "osm_view") and getattr(self, "settings_view", None):
            self.osm_view.switch_to_page(self.settings_view)
        else:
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
        self.auto_rotate_template = bool(int(self._settings.value("auto_rotate_template", 0)))
        self.play_beep_enabled = bool(int(self._settings.value("play_scan_beep", 1)))
        self.scan_orientation = str(self._settings.value("scan_orientation", "auto")).lower()
        if self.scan_orientation not in ("portrait", "landscape", "auto"):
            self.scan_orientation = "auto"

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

        if hasattr(self, "camera_view"):
            self.camera_view._min_brightness_threshold = self.min_brightness_threshold
            self.camera_view._block_low_light = self.block_low_light
            self.camera_view.set_orientation(self.scan_orientation)
            self.camera_view.set_brightness_adjustment(self.image_brightness)
            self.camera_view.update()
        self._update_scan_button_state()

        if self.doc_manager:
            self.doc_manager.dpi = self.scan_dpi
            self.doc_manager.quality = self.image_quality
            self.doc_manager.brightness = self.image_brightness

    def _on_dpi_changed(self, index: int):
        if not hasattr(self, "sidebar_combo_dpi"):
            return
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
        """Handler when user selects Landscape / Portrait / Auto orientation before scanning."""
        sender = self.sender()
        new_orient = sender.currentData() if sender else "auto"
        self.scan_orientation = new_orient
        self._settings.setValue("scan_orientation", new_orient)

        # Synchronize header combo if triggered programmatically
        if hasattr(self, "combo_orientation_header") and sender != self.combo_orientation_header:
            idx = self.combo_orientation_header.findData(new_orient)
            if idx != -1:
                self.combo_orientation_header.blockSignals(True)
                self.combo_orientation_header.setCurrentIndex(idx)
                self.combo_orientation_header.blockSignals(False)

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
        self._update_scan_button_state()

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
        if hasattr(self, "txt_save_folder"):
            self.txt_save_folder.setText(curr_path)
            self.txt_save_folder.setToolTip(curr_path)

    # -------------------------------------------------------------
    # Document Export Handlers
    # -------------------------------------------------------------
    def _get_explicit_selected_template_config(self) -> Optional[Dict[str, Any]]:
        """Returns the selected OSM template config when one is chosen in the UI, or None."""
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "combo_template"):
            tpl_id = self.osm_view.combo_template.currentData()
            if tpl_id:
                return self.osm_view._get_active_template_config()
        return None

    def _export_pdf(self):
        if not self.doc_manager.pages:
            QMessageBox.warning(self, "No Pages", "No scanned pages to export.")
            return

        path, _ = QFileDialog.getSaveFileName(self, "Export Multi-Page PDF", "CZUR_Scan.pdf", "PDF Files (*.pdf)")
        if path:
            success = self.doc_manager.export_pdf(
                path, include_ocr=False,
                dpi=self.scan_dpi, quality=self.image_quality, brightness=self.image_brightness,
                template_config=self._get_explicit_selected_template_config(),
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
                dpi=self.scan_dpi, quality=self.image_quality, brightness=self.image_brightness,
                template_config=self._get_explicit_selected_template_config(),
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
        self.osm_view.switch_to_page(self.osm_view.tab_records)

    def _switch_to_osm_batch(self):
        self.tabs.setCurrentWidget(self.osm_view)
        self.osm_view.switch_to_page(self.osm_view.tab_config)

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
        name = auth_manager.get_display_name()
        role_raw = auth_manager.get_role_name() or "Operator"

        if hasattr(self, "user_profile_widget"):
            self.user_profile_widget.update_user_info(name, role_raw)

        # Hardware & Settings permissions
        can_settings = auth_manager.has_permission("MANAGE_SETTINGS")
        can_scan = auth_manager.has_permission("SCANNER_CONTROL")
        can_preview = auth_manager.has_any_permission("SCAN_PREVIEW", "SCANNER_CONTROL")
        can_gallery = auth_manager.has_any_permission("READ_SCRIPT", "UPDATE_SCRIPT", "EXPORT_PDF")
        can_ocr = auth_manager.has_any_permission("OCR_INSPECTION", "MANAGE_SECTIONS", "EXPORT_PDF")
        can_osm = auth_manager.has_any_permission("CREATE_SCRIPT", "HOTFOLDER_AUTOMATION", "LIVE_ASSISTANT", "UPDATE_PROJECT", "READ_PROJECT", "READ_PAPER", "MANAGE_TEMPLATES")
        can_console = auth_manager.has_any_permission("MANAGE_SETTINGS", "VIEW_LOGS")

        is_admin_user = auth_manager.is_admin() or auth_manager.has_permission("MANAGE_SETTINGS")
        if hasattr(self, "btn_settings"):
            self.btn_settings.setVisible(False)
        if hasattr(self, "btn_db_sync"):
            self.btn_db_sync.setVisible(False)
        cam_widgets = (getattr(self, "camera_tab_wrapper", None), getattr(self, "camera_view", None))
        cur_w = None
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "stack_pages"):
            cur_w = self.osm_view.stack_pages.currentWidget()
        show_scan_ctrls = (cur_w in cam_widgets) and can_scan

        self.btn_scan.setVisible(show_scan_ctrls)
        self._update_scan_button_state()
        if hasattr(self, "combo_orientation_header"):
            self.combo_orientation_header.setVisible(show_scan_ctrls)
        if hasattr(self, "lbl_orient_hdr"):
            self.lbl_orient_hdr.setVisible(show_scan_ctrls and self.width() >= 1180)
        if hasattr(self, "btn_rotate_preview"):
            self.btn_rotate_preview.setVisible(show_scan_ctrls)
        # if hasattr(self, "btn_trig_auto"):
        #     self.btn_trig_auto.setVisible(show_scan_ctrls)

        # Top tab bar is permanently hidden — all navigation is unified in the left sidebar
        if hasattr(self, "tabs"):
            self.tabs.tabBar().setVisible(False)
            if hasattr(self, "osm_view"):
                if self.tabs.indexOf(self.osm_view) == -1:
                    self.tabs.addTab(self.osm_view, "OSM Portal")
                self.tabs.setCurrentWidget(self.osm_view)

            # Enforce permissions on the sidebar studio buttons
            if hasattr(self, "osm_view"):
                can_camera = can_preview or can_scan
                if hasattr(self.osm_view, "btn_nav_camera"):
                    self.osm_view.btn_nav_camera.setVisible(can_camera)
                if hasattr(self.osm_view, "btn_nav_console"):
                    self.osm_view.btn_nav_console.setVisible(can_console)
                can_manage_roles = auth_manager.has_any_permission("READ_ROLE", "READ_USER", "CREATE_USER") or is_admin_user
                if hasattr(self.osm_view, "btn_nav_roles"):
                    self.osm_view.btn_nav_roles.setVisible(can_manage_roles)
                if hasattr(self.osm_view, "btn_nav_settings"):
                    self.osm_view.btn_nav_settings.setVisible(can_settings)
                if hasattr(self.osm_view, "btn_nav_db_sync"):
                    self.osm_view.btn_nav_db_sync.setVisible(is_admin_user)
                if hasattr(self.osm_view, "sec_system"):
                    self.osm_view.sec_system.setVisible(can_settings or is_admin_user or can_manage_roles)

        # Sidebar Controls Permission Enforcement
        can_export = auth_manager.has_permission("EXPORT_PDF") or can_gallery
        if hasattr(self, "combo_scan_mode"):
            self.combo_scan_mode.setEnabled(can_scan)
        # if hasattr(self, "btn_trig_auto"):
        #     self.btn_trig_auto.setEnabled(can_scan)
        if hasattr(self, "combo_export_format"):
            self.combo_export_format.setEnabled(can_export)
        if hasattr(self, "btn_do_export"):
            self.btn_do_export.setEnabled(can_export)

        if hasattr(self, "chk_flatten"):
            self.chk_flatten.setEnabled(can_scan)
            self.chk_auto_deskew.setEnabled(can_scan)
            self.chk_auto_crop.setEnabled(can_scan)
            self.chk_auto_turn.setEnabled(can_scan)
            if hasattr(self, "btn_change_storage"):
                self.btn_change_storage.setEnabled(can_settings)
            self.btn_exp_pdf.setEnabled(auth_manager.has_permission("EXPORT_PDF"))
            self.btn_exp_ocr_pdf.setEnabled(can_ocr and auth_manager.has_permission("EXPORT_PDF"))
            self.btn_exp_docx.setEnabled(can_ocr and auth_manager.has_permission("EXPORT_PDF"))
            self.btn_exp_imgs.setEnabled(can_gallery)

        # Forward to OSM scanner view
        if hasattr(self, "osm_view"):
            self.osm_view.apply_permissions()

    def _on_hamburger_clicked(self):
        """Toggles the navigation drawer in OSMScannerView (main OSM Navigation)."""
        if hasattr(self, "osm_view") and hasattr(self.osm_view, "toggle_navigation_drawer"):
            self.osm_view.toggle_navigation_drawer()

    def open_sidebar(self):
        """Expands and displays the camera controls sidebar."""
        self._sidebar_user_expanded = True
        self._update_sidebar_visibility()

    def close_sidebar(self):
        """Collapses the camera controls sidebar."""
        self._sidebar_user_expanded = False
        self._update_sidebar_visibility()

    def _toggle_sidebar(self):
        """Toggle camera controls sidebar between expanded and collapsed state."""
        self._sidebar_user_expanded = not getattr(self, "_sidebar_user_expanded", True)
        self._update_sidebar_visibility()

    def _update_sidebar_visibility(self):
        """Updates camera controls sidebar visibility and panels based on user preference."""
        expanded = getattr(self, "_sidebar_user_expanded", True)
        if hasattr(self, "sidebar_expanded_panel"):
            self.sidebar_expanded_panel.setVisible(expanded)
        if hasattr(self, "sidebar_collapsed_panel"):
            self.sidebar_collapsed_panel.setVisible(not expanded)
        if hasattr(self, "sidebar_scroll"):
            self.sidebar_scroll.setVisible(expanded)
        if hasattr(self, "btn_sidebar_toggle"):
            self.btn_sidebar_toggle.setVisible(False)

    def switch_main_tab_widget(self, target_widget):
        """Switches to the requested view inside the unified OSM stacked pages."""
        if not hasattr(self, "osm_view") or not hasattr(self.osm_view, "switch_to_page"):
            return
        cam_widget = getattr(self, "camera_tab_wrapper", None) or getattr(self, "camera_view", None)
        if target_widget in (self.camera_tab_wrapper, getattr(self, "camera_view", None)):
            self.osm_view.switch_to_page(cam_widget)
        elif target_widget == getattr(self, "gallery_view", None):
            self.osm_view.switch_to_page(cam_widget)
        elif target_widget == getattr(self, "ocr_view", None):
            self.osm_view.switch_to_page(self.ocr_view)
        elif target_widget == getattr(self, "rpc_view", None):
            self.osm_view.switch_to_page(self.rpc_view)
        elif target_widget == getattr(self, "osm_view", None):
            self.osm_view.switch_to_page(self.osm_view.tab_config)
        else:
            self.osm_view.switch_to_page(target_widget)

    def _on_active_view_changed(self, widget):
        """Updates header scan controls when the active view changes."""
        cam_widgets = (getattr(self, "camera_tab_wrapper", None), getattr(self, "camera_view", None))
        is_camera = (widget in cam_widgets)
        can_scan = auth_manager.has_permission("SCANNER_CONTROL")
        show_scan_ctrls = is_camera and can_scan
        if hasattr(self, "btn_scan"):
            self.btn_scan.setVisible(show_scan_ctrls)
        self._update_scan_button_state()
        if hasattr(self, "combo_orientation_header"):
            self.combo_orientation_header.setVisible(show_scan_ctrls)
        if hasattr(self, "lbl_orient_hdr"):
            self.lbl_orient_hdr.setVisible(show_scan_ctrls and self.width() >= 1180)
        if hasattr(self, "btn_rotate_preview"):
            self.btn_rotate_preview.setVisible(show_scan_ctrls)
        # if hasattr(self, "btn_trig_auto"):
        #     self.btn_trig_auto.setVisible(show_scan_ctrls)

    def _on_main_tab_changed(self, index: int):
        cur_w = self.tabs.widget(index) if hasattr(self, "tabs") and index >= 0 else None
        if cur_w:
            self._on_active_view_changed(cur_w)


    def _open_user_menu(self):
        """Displays user profile & sign out dropdown menu (Strict 2 Options)."""
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 6px 0px;
                font-size: 13px;
                color: #1e293b;
            }
            QMenu::item {
                padding: 8px 24px 8px 14px;
                border-radius: 6px;
                margin: 2px 6px;
            }
            QMenu::item:selected {
                background-color: #f0fdfa;
                color: #0f766e;
                font-weight: 600;
            }
            QMenu::separator {
                height: 1px;
                background-color: #f1f5f9;
                margin: 4px 6px;
            }
        """)

        # Option 1: User Profile
        action_profile = menu.addAction("User Profile")
        action_profile.setIcon(get_svg_icon(SVG_USER, "#0f766e", 15))
        action_profile.triggered.connect(self._open_user_profile)

        menu.addSeparator()

        # Option 2: Sign Out / Switch User...
        action_logout = menu.addAction("Sign Out / Switch User...")
        action_logout.setIcon(get_svg_icon(SVG_LOGOUT, "#dc2626", 15))
        action_logout.triggered.connect(self._logout)

        profile_w = getattr(self, "user_profile_widget", getattr(self, "btn_user_profile", self))
        menu_pos = profile_w.mapToGlobal(QPoint(0, profile_w.height() + 4))
        menu_width = menu.sizeHint().width()
        right_x = profile_w.mapToGlobal(QPoint(profile_w.width(), 0)).x()
        menu_pos.setX(right_x - menu_width)
        menu.exec(menu_pos)

    def _open_user_profile(self):
        """Navigates to the User Profile standalone page."""
        if hasattr(self, "profile_view") and hasattr(self, "osm_view"):
            if hasattr(self.profile_view, "refresh_profile"):
                self.profile_view.refresh_profile()
            self.osm_view.switch_to_page(self.profile_view)

    def _open_roles_permissions(self):
        """Navigates to the Roles & Permissions standalone page."""
        can_roles = auth_manager.is_admin() or auth_manager.has_any_permission("READ_ROLE", "READ_USER", "CREATE_USER")
        if not can_roles:
            QMessageBox.warning(self, "Access Denied", "You do not have permission to view or manage Roles & Permissions.")
            return
        if hasattr(self, "roles_view") and hasattr(self, "osm_view"):
            self.osm_view.switch_to_page(self.roles_view)
        else:
            dlg = RolesPermissionsDialog(parent=self)
            dlg.exec()
            auth_manager.refresh_session()
            self._apply_permissions()

    def _open_database_sync(self):
        if not auth_manager.is_admin():
            QMessageBox.warning(self, "Access Denied", "You do not have administrator permissions to access Database Synchronization.")
            return
        if hasattr(self, "osm_view") and getattr(self, "db_sync_view", None):
            self.osm_view.switch_to_page(self.db_sync_view)
        else:
            dlg = DatabaseSyncDialog(parent=self)
            dlg.sync_completed.connect(self._on_database_synced)
            dlg.connection_changed.connect(self._on_database_synced)
            dlg.output_drive_changed.connect(lambda _drv: self.osm_view.refresh_output_drive_from_config())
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
                if hasattr(self.osm_view, "refresh_output_drive_from_config") and isinstance(data, dict) and "output_drive" in data:
                    self.osm_view.refresh_output_drive_from_config()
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
        from .osm_scanner_view import StyledConfirmDialog
        dlg = StyledConfirmDialog(
            title="Sign Out",
            headline="Sign Out of Session?",
            description="Are you sure you want to sign out of your user account?<br>Active hardware streams will be stopped cleanly.",
            confirm_text="Sign Out",
            cancel_text="Cancel",
            is_danger=True,
            parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            # Stop streaming and release camera capture cleanly
            if self.sdk_client.is_video_running or self.sdk_client._cv_running:
                self.sdk_client.stop_video_stream()
                self.sdk_client.stop_cv_camera()
                if self.sdk_client.opened_device_id:
                    self.sdk_client.close_device()
            
            self.camera_view.clear_frame()
            self.btn_toggle_device.setText("Open Camera")
            self.status_bar.showMessage("Signed out. Session closed.")
            
            # Reset active view before logout so user never remains on a sensitive/restricted screen
            if hasattr(self, "osm_view") and hasattr(self.osm_view, "tab_config"):
                self.osm_view.switch_to_page(self.osm_view.tab_config)

            auth_manager.logout()
            self.hide()
            from .login_dialog import LoginDialog
            login_dlg = LoginDialog(self)
            login_dlg.showMaximized()
            if login_dlg.exec():
                self.showMaximized()
                self._apply_permissions()
                # Re-probe and auto start stream cleanly
                self._probe_devices()
            else:
                self.close()

    def _on_error(self, category: str, msg: str):
        self.status_bar.showMessage(f"[{category}] {msg}")

    def _is_cam_tab_active(self) -> bool:
        if not hasattr(self, "tabs"):
            return True
        cur_w = self.tabs.currentWidget()
        cam_widgets = (getattr(self, "camera_tab_wrapper", None), getattr(self, "camera_view", None))
        can_scan = auth_manager.has_permission("SCANNER_CONTROL")
        return (cur_w in cam_widgets and can_scan)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        w = event.size().width()
        is_narrow = (w < 1180)
        is_compact = (w < 1050)

        # 1. Responsive Header Bar
        if hasattr(self, "brand_lbl"):
            self.brand_lbl.setText("<b>OSM</b>" if is_compact else ("<b>OSM</b> Scanner" if is_narrow else "<b>OSM</b> Scanner Studio"))
        if hasattr(self, "device_combo"):
            self.device_combo.setMaximumWidth(280 if is_narrow else 380)
        if hasattr(self, "lbl_orient_hdr"):
            self.lbl_orient_hdr.setVisible(not is_narrow and self._is_cam_tab_active())
        if hasattr(self, "btn_scan"):
            self.btn_scan.setText("SCAN" if is_narrow else "SCAN (Space)")
        if hasattr(self, "user_profile_widget"):
            self.user_profile_widget.set_responsive(is_compact, is_narrow)

        # 2. Responsive Project Scan Banner
        if hasattr(self, "lbl_banner_detail"):
            self.lbl_banner_detail.setVisible(not is_compact)
        if hasattr(self, "btn_banner_config_project"):
            self.btn_banner_config_project.setText("Start Scan" if is_narrow else "Start Project Scan")

    def closeEvent(self, event):
        if hasattr(self, "_inline_live_cam_timer") and self._inline_live_cam_timer.isActive():
            self._inline_live_cam_timer.stop()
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
