"""
CZUR Scanner Controller - Main Application Window
Full-featured desktop software for controlling CZUR scanner devices via the CZUR Open SDK.
"""

import os
import sys
import time
from typing import Dict, Any, List, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QSize
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut, QPixmap, QImage, QColor
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QTabWidget, QGroupBox, QRadioButton, QCheckBox, QButtonGroup,
    QStatusBar, QFileDialog, QMessageBox, QSplitter, QProgressBar, QScrollArea, QFrame
)

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from ..czur_sdk_client import CZURSDKClient
from ..czur_dll_bridge import CZURDLLBridge
from ..czur_image_processor import CZURImageProcessor, ColorMode
from ..document_manager import DocumentManager
from .camera_view import CameraPreviewWidget
from .gallery_view import GalleryReviewWidget
from .ocr_view import OCRInspectorWidget
from .rpc_console import RPCConsoleWidget
from .settings_dialog import SettingsDialog
from .osm_scanner_view import OSMScannerView


class MainWindow(QMainWindow):
    """
    Main Application Window for the CZUR Scanner Controller Suite.
    """
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CZUR Scanner Controller & Processing Suite")
        self.setMinimumSize(1200, 800)

        # Core Engines
        self.sdk_client = CZURSDKClient()
        self.dll_bridge = CZURDLLBridge()
        self.doc_manager = DocumentManager()

        # State
        self.last_frame_raw = None
        self.last_frame_time = 0
        self.is_capturing = False

        # Page-turn auto detector
        self.auto_page_turn_enabled = False
        self._prev_preview_frame = None
        self._turn_detect_timer = QTimer(self)
        self._turn_detect_timer.setInterval(600)  # Check every 600ms
        self._turn_detect_timer.timeout.connect(self._check_page_turn)

        # Interval Scan Timer
        self._interval_timer = QTimer(self)
        self._interval_timer.timeout.connect(self.trigger_capture)

        self._setup_ui()
        self._bind_signals()
        self._setup_shortcuts()

        # Start SDK client and initial probe
        self.sdk_client.start()

        # Periodic Ping & Heartbeat
        self._ping_timer = QTimer(self)
        self._ping_timer.setInterval(3000)
        self._ping_timer.timeout.connect(self.sdk_client.ping)
        self._ping_timer.start()

        # Also probe native DLL devices
        QTimer.singleShot(1000, self._probe_devices)

    def _setup_ui(self):
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # -------------------------------------------------------------
        # TOP HEADER BAR
        # -------------------------------------------------------------
        header_bar = QHBoxLayout()
        header_bar.setSpacing(12)

        # App Brand & Status Dot
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #eab308; font-size: 18px;")
        header_bar.addWidget(self.status_dot)

        brand_lbl = QLabel("<b>OSM</b> Scanner Studio")
        brand_lbl.setStyleSheet("font-size: 16px; color: #38bdf8; font-weight: bold;")
        header_bar.addWidget(brand_lbl)

        self.conn_label = QLabel("Connecting...")
        self.conn_label.setStyleSheet("color: #94a3b8; font-size: 12px;")
        header_bar.addWidget(self.conn_label)

        header_bar.addSpacing(16)

        # Device Selector
        header_bar.addWidget(QLabel("Device:"))
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(220)
        self.device_combo.addItem("Scanning for CZUR devices...", None)
        header_bar.addWidget(self.device_combo)

        self.btn_refresh_dev = QPushButton("🔄")
        self.btn_refresh_dev.setToolTip("Refresh Connected Devices")
        self.btn_refresh_dev.clicked.connect(self._probe_devices)
        header_bar.addWidget(self.btn_refresh_dev)

        self.btn_toggle_device = QPushButton("Open Device")
        self.btn_toggle_device.clicked.connect(self._toggle_device_connection)
        header_bar.addWidget(self.btn_toggle_device)

        header_bar.addStretch()

        # Quick Switch to OSM Engine
        self.btn_header_osm = QPushButton("📚 OSM Booklet Engine")
        self.btn_header_osm.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 6px 14px;")
        self.btn_header_osm.clicked.connect(lambda: self.tabs.setCurrentWidget(self.osm_view))
        header_bar.addWidget(self.btn_header_osm)

        # Big Capture Button
        self.btn_scan = QPushButton("📸 SCAN (Space)")
        self.btn_scan.setObjectName("primaryButton")
        self.btn_scan.setMinimumWidth(180)
        self.btn_scan.setFixedHeight(40)
        self.btn_scan.clicked.connect(self.trigger_capture)
        header_bar.addWidget(self.btn_scan)

        header_bar.addSpacing(10)

        # Settings & Help
        self.btn_settings = QPushButton("⚙ Settings")
        self.btn_settings.clicked.connect(self._open_settings)
        header_bar.addWidget(self.btn_settings)

        main_layout.addLayout(header_bar)

        # -------------------------------------------------------------
        # BODY: Splitter with Left Sidebar + Central Views
        # -------------------------------------------------------------
        body_splitter = QSplitter(Qt.Orientation.Horizontal)
        body_splitter.setChildrenCollapsible(False)

        # Left Sidebar (Scan & Enhancement Controls)
        sidebar_scroll = QScrollArea()
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sidebar_scroll.setFixedWidth(290)

        sidebar = QWidget()
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 8, 0)
        sidebar_layout.setSpacing(12)

        # Mode Box
        mode_group = QGroupBox("Scan Mode")
        mode_layout = QVBoxLayout(mode_group)
        self.radio_single = QRadioButton("Single Page (Flat)")
        self.radio_single.setChecked(True)
        self.radio_book = QRadioButton("Facing Pages (Book Split)")
        
        self.mode_btn_group = QButtonGroup(self)
        self.mode_btn_group.addButton(self.radio_single)
        self.mode_btn_group.addButton(self.radio_book)
        
        mode_layout.addWidget(self.radio_single)
        mode_layout.addWidget(self.radio_book)
        sidebar_layout.addWidget(mode_group)

        # Enhancement Pipeline Presets
        enh_group = QGroupBox("CZUR AI Image Enhancement")
        enh_layout = QVBoxLayout(enh_group)

        self.chk_flatten = QCheckBox("Book Curve Flattening")
        self.chk_flatten.setChecked(False)
        enh_layout.addWidget(self.chk_flatten)

        self.chk_finger_removal = QCheckBox("Finger / Thumb Cot Erase")
        self.chk_finger_removal.setChecked(True)
        enh_layout.addWidget(self.chk_finger_removal)

        self.chk_auto_deskew = QCheckBox("Auto Deskew & Alignment")
        self.chk_auto_deskew.setChecked(True)
        enh_layout.addWidget(self.chk_auto_deskew)

        self.chk_auto_crop = QCheckBox("Auto Edge Crop")
        self.chk_auto_crop.setChecked(True)
        enh_layout.addWidget(self.chk_auto_crop)

        enh_layout.addSpacing(6)
        enh_layout.addWidget(QLabel("Output Color Filter:"))
        self.sidebar_color_combo = QComboBox()
        self.sidebar_color_combo.addItem("Color Enhanced (Vibrant)", ColorMode.COLOR_ENHANCED)
        self.sidebar_color_combo.addItem("Original Colors", ColorMode.ORIGINAL)
        self.sidebar_color_combo.addItem("Document B&W (Clean Text)", ColorMode.DOCUMENT_BW)
        self.sidebar_color_combo.addItem("Grayscale", ColorMode.GRAYSCALE)
        self.sidebar_color_combo.addItem("Stamp Preserve (Red Seal)", ColorMode.STAMP_PRESERVE)
        enh_layout.addWidget(self.sidebar_color_combo)

        sidebar_layout.addWidget(enh_group)

        # Trigger Options
        trig_group = QGroupBox("Automation Triggers")
        trig_layout = QVBoxLayout(trig_group)
        self.chk_auto_turn = QCheckBox("Auto Page-Turn Trigger")
        self.chk_auto_turn.toggled.connect(self._on_auto_turn_toggled)
        trig_layout.addWidget(self.chk_auto_turn)
        sidebar_layout.addWidget(trig_group)

        # Scan Storage Folder Configuration
        storage_group = QGroupBox("📁 Scan Save Location")
        storage_layout = QVBoxLayout(storage_group)
        storage_layout.setSpacing(6)

        self.txt_save_folder = QLineEdit(self.doc_manager.workspace_dir)
        self.txt_save_folder.setReadOnly(True)
        self.txt_save_folder.setStyleSheet("font-size: 11px; background-color: #0f172a; color: #38bdf8; padding: 4px;")
        self.txt_save_folder.setToolTip(self.doc_manager.workspace_dir)
        storage_layout.addWidget(self.txt_save_folder)

        btn_storage_row = QHBoxLayout()
        self.btn_change_storage = QPushButton("📁 Change")
        self.btn_change_storage.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 5px 8px;")
        self.btn_change_storage.setToolTip("Select custom folder to save scanned images")
        self.btn_change_storage.clicked.connect(self._choose_scan_save_folder)

        self.btn_open_storage = QPushButton("📂 Open")
        self.btn_open_storage.setStyleSheet("background-color: #334155; color: white; font-weight: bold; padding: 5px 8px;")
        self.btn_open_storage.setToolTip("Open current scan storage folder in File Explorer")
        self.btn_open_storage.clicked.connect(self._open_scan_save_folder)

        btn_storage_row.addWidget(self.btn_change_storage, 1)
        btn_storage_row.addWidget(self.btn_open_storage)
        storage_layout.addLayout(btn_storage_row)

        sidebar_layout.addWidget(storage_group)

        # OSM Examination Quick Panel
        osm_group = QGroupBox("📚 OSM Examination Desk")
        osm_layout = QVBoxLayout(osm_group)

        self.btn_side_osm_live = QPushButton("📸 Live Booklet Mode")
        self.btn_side_osm_live.setStyleSheet("background-color: #0369a1; color: white; font-weight: bold;")
        self.btn_side_osm_live.clicked.connect(self._switch_to_osm_live)
        osm_layout.addWidget(self.btn_side_osm_live)

        self.btn_side_osm_batch = QPushButton("📂 Batch PDF Digitizer")
        self.btn_side_osm_batch.setStyleSheet("background-color: #047857; color: white; font-weight: bold;")
        self.btn_side_osm_batch.clicked.connect(self._switch_to_osm_batch)
        osm_layout.addWidget(self.btn_side_osm_batch)

        self.btn_side_osm_records = QPushButton("📊 PDF Records Log")
        self.btn_side_osm_records.setStyleSheet("background-color: #64748b; color: white; font-weight: bold;")
        self.btn_side_osm_records.clicked.connect(self._switch_to_osm_records)
        osm_layout.addWidget(self.btn_side_osm_records)

        self.btn_side_osm_templates = QPushButton("🎨 Visual Template Editor")
        self.btn_side_osm_templates.setStyleSheet("background-color: #7c3aed; color: white; font-weight: bold;")
        self.btn_side_osm_templates.clicked.connect(self._switch_to_osm_templates)
        osm_layout.addWidget(self.btn_side_osm_templates)

        sidebar_layout.addWidget(osm_group)

        # Fast Export Panel
        export_group = QGroupBox("Quick Export")
        exp_layout = QVBoxLayout(export_group)

        self.btn_exp_pdf = QPushButton("📑 Export Multi-Page PDF")
        self.btn_exp_pdf.clicked.connect(self._export_pdf)
        exp_layout.addWidget(self.btn_exp_pdf)

        self.btn_exp_ocr_pdf = QPushButton("🔍 Searchable PDF (OCR)")
        self.btn_exp_ocr_pdf.clicked.connect(self._export_searchable_pdf)
        exp_layout.addWidget(self.btn_exp_ocr_pdf)

        self.btn_exp_docx = QPushButton("📝 Export Word (DOCX)")
        self.btn_exp_docx.clicked.connect(self._export_docx)
        exp_layout.addWidget(self.btn_exp_docx)

        self.btn_exp_imgs = QPushButton("🖼 Export All Images")
        self.btn_exp_imgs.clicked.connect(self._export_images)
        exp_layout.addWidget(self.btn_exp_imgs)

        sidebar_layout.addWidget(export_group)
        sidebar_layout.addStretch()

        sidebar_scroll.setWidget(sidebar)
        body_splitter.addWidget(sidebar_scroll)

        # -------------------------------------------------------------
        # Central Main Tabs (Preview / Gallery / OCR / Console)
        # -------------------------------------------------------------
        self.tabs = QTabWidget()

        # Tab 1: Live Camera Viewport
        self.camera_view = CameraPreviewWidget()
        self.tabs.addTab(self.camera_view, "📹 Live Camera Preview")

        # Tab 2: Gallery Review
        self.gallery_view = GalleryReviewWidget(self.doc_manager)
        self.gallery_view.ocr_requested.connect(self._open_ocr_for_page)
        self.gallery_view.export_requested.connect(self._export_pdf)
        self.tabs.addTab(self.gallery_view, "🖼 Scanned Pages & Gallery")

        # Tab 3: OCR Inspector
        self.ocr_view = OCRInspectorWidget(self.doc_manager)
        self.tabs.addTab(self.ocr_view, "🔍 OCR Text Extractor")

        # Tab 4: OSM Booklet Digitization & Verification Engine
        self.osm_view = OSMScannerView(self.doc_manager)
        self.tabs.addTab(self.osm_view, "📚 OSM Booklet Engine")

        # Tab 5: Developer RPC Diagnostic Console
        self.rpc_view = RPCConsoleWidget(self.sdk_client)
        self.tabs.addTab(self.rpc_view, "🛠 SDK Console")

        body_splitter.addWidget(self.tabs)
        body_splitter.setStretchFactor(1, 1)

        main_layout.addWidget(body_splitter)

        # Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready. CZUR SDK Daemon probing on 127.0.0.1:17090...")

    def _bind_signals(self):
        self.sdk_client.connected.connect(self._on_sdk_connected)
        self.sdk_client.devices_updated.connect(self._on_devices_updated)
        self.sdk_client.frame_received.connect(self._on_frame_received)
        self.sdk_client.ping_updated.connect(self._on_ping_updated)
        self.sdk_client.hardware_button_pressed.connect(self._on_hardware_button_pressed)
        self.sdk_client.capture_completed.connect(self._on_capture_completed)
        self.sdk_client.error_occurred.connect(self._on_error)

    def _on_devices_updated(self, devices: List[Dict[str, Any]]):
        if devices and not (self.sdk_client.is_video_running or self.sdk_client._cv_running):
            self._probe_devices()

    def _setup_shortcuts(self):
        # Global Application-level shortcuts for continuous fast multi-page scanning
        for key in [Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F12]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            shortcut.activated.connect(self.trigger_capture)

    def keyPressEvent(self, event):
        # Intercept hardware pedal/button and keyboard capture keys
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F12, Qt.Key.Key_Print):
            self.trigger_capture()
            event.accept()
        else:
            super().keyPressEvent(event)

    def _on_sdk_connected(self, connected: bool, message: str):
        if connected:
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 18px;")  # Green
            self.conn_label.setText("CZUR SDK Online")
            self.status_bar.showMessage("Connected to CZUR SDK Daemon. Hardware button ready.")
            self._probe_devices()
        else:
            self.status_dot.setStyleSheet("color: #ef4444; font-size: 18px;")  # Red
            self.conn_label.setText("SDK Disconnected")
            self.status_bar.showMessage(f"Connection notice: {message}")

    def _on_ping_updated(self, latency_ms: float):
        self.camera_view.set_latency(latency_ms)

    def _probe_devices(self):
        # Prevent wiping combo box if camera is actively streaming
        if self.sdk_client._cv_running or self.sdk_client.is_video_running:
            return

        self.device_combo.clear()
        
        # 1. Inspect Native CZUR DLL devices to dynamically determine scanner camera index
        czur_cam_idx = 2  # Default index for external USB DirectShow CZUR scanners
        czur_dev_info = None
        other_devices = []
        
        if self.dll_bridge.is_loaded:
            dll_devices = self.dll_bridge.list_devices()
            for i, dev in enumerate(dll_devices):
                dev_id = dev.get("device_id", "")
                name = dev.get("display_name") or dev.get("model") or "CZUR Device"
                status = dev.get("status", "online")
                vid = dev.get("vid", 0)
                
                is_czur = ("ET" in name or "CZUR" in name or "Aura" in name or "Shine" in name or vid == 1276)
                if is_czur:
                    czur_cam_idx = i  # Map DirectShow index from DLL enumeration
                    czur_dev_info = (f"⭐ CZUR {name} (Native SDK & Camera {i})", {"type": "czur_dll", "id": dev_id, "cam_idx": i, "width": 1920, "height": 1080})
                else:
                    other_devices.append((f"{name} (Camera {i})", {"type": "direct_cv", "index": i, "width": 1280, "height": 720}))

        # Prioritize CZUR Scanner as the top items
        if czur_dev_info:
            self.device_combo.addItem(czur_dev_info[0], czur_dev_info[1])
        
        self.device_combo.addItem(f"⭐ CZUR Scanner - Camera {czur_cam_idx} (HD 1080p)", {"type": "direct_cv", "index": czur_cam_idx, "width": 1920, "height": 1080})
        
        # Add other potential devices
        for text, data in other_devices:
            self.device_combo.addItem(text, data)
            
        for idx in [0, 1, 2]:
            if idx != czur_cam_idx:
                label = f"Webcam / Device (Camera {idx})"
                self.device_combo.addItem(label, {"type": "direct_cv", "index": idx, "width": 1280, "height": 720})

        # Auto-select CZUR device (first item)
        self.device_combo.setCurrentIndex(0)
        self.status_bar.showMessage(f"CZUR ET18 Pro Scanner detected on Camera {czur_cam_idx}!")
        
        # Auto-start preview stream for instant readiness
        QTimer.singleShot(200, self._auto_start_stream)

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
            self.btn_toggle_device.setText("Open Device")
            self.status_bar.showMessage("Camera stream stopped.")
            return

        dev_type = data.get("type")
        if dev_type == "direct_cv":
            cam_idx = data.get("index", 2)
            w = data.get("width", 1920)
            h = data.get("height", 1080)
            self.sdk_client.start_cv_camera(cam_idx, width=w, height=h)
            self.btn_toggle_device.setText("Close Camera")
            self.status_bar.showMessage(f"Streaming from CZUR Camera (Index {cam_idx} @ {w}x{h})...")

        elif dev_type == "czur_dll":
            dev_id = data.get("id")
            cam_idx = data.get("cam_idx", 2)
            # Start stream on CZUR hardware camera
            self.sdk_client.start_cv_camera(cam_idx, width=1920, height=1080)
            self.sdk_client.opened_device_id = dev_id
            self.btn_toggle_device.setText("Close Device")
            self.status_bar.showMessage(f"Connected to CZUR Scanner: {self.device_combo.currentText()}")

    def _on_frame_received(self, frame_bytes: bytes, meta: Dict[str, Any]):
        self.camera_view.update_frame(frame_bytes, meta)
        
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

    def _on_auto_turn_toggled(self, checked: bool):
        self.auto_page_turn_enabled = checked
        if checked:
            self._turn_detect_timer.start()
            self.status_bar.showMessage("Auto Page-Turn detection activated.")
        else:
            self._turn_detect_timer.stop()
            self.status_bar.showMessage("Auto Page-Turn detection disabled.")

    def _check_page_turn(self):
        if not self.auto_page_turn_enabled or self.last_frame_raw is None or self.is_capturing:
            return

        if self._prev_preview_frame is not None:
            is_turned = CZURImageProcessor.detect_page_turn_event(self._prev_preview_frame, self.last_frame_raw)
            if is_turned:
                self.status_bar.showMessage("Page-turn detected! Triggering scan...")
                self.trigger_capture()
                self._prev_preview_frame = None
                return

        self._prev_preview_frame = self.last_frame_raw.copy()

    def trigger_capture(self):
        """Execute capture of current document frame."""
        if self.is_capturing:
            return

        if self.last_frame_raw is None:
            self.status_bar.showMessage("No active camera frame to scan. Please click 'Open Device'.")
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
            is_book_mode = self.radio_book.isChecked()

            # Save & Process
            new_pages = self.doc_manager.add_scanned_image(
                self.last_frame_raw.copy(),
                color_mode=color_mode,
                remove_fingers=remove_fingers,
                auto_deskew=auto_deskew,
                auto_crop=auto_crop,
                flatten_curve=flatten_curve,
                split_double_pages=is_book_mode
            )

            for p in new_pages:
                self.osm_view.on_live_scan_page_added(p.processed_path or p.raw_path)

            self.gallery_view.refresh_gallery(select_last=True)
            total_pages = len(self.doc_manager.pages)
            self.status_bar.showMessage(
                f"✓ Page {total_pages} scanned! Ready for Page {total_pages + 1} (Press Space / Hand Button / Foot Pedal)"
            )
        except Exception as e:
            self.status_bar.showMessage(f"Capture error: {e}")
        finally:
            self.is_capturing = False

    def _on_hardware_button_pressed(self, payload: Dict[str, Any]):
        """Handler for physical manual button / foot pedal events."""
        self.status_bar.showMessage("Manual Button / Foot Pedal event received! Scanning...")
        
        # Check if SDK daemon wrote a file
        file_path = (
            payload.get("output_path") or
            payload.get("original_path") or
            payload.get("capture", {}).get("original_path") or
            payload.get("capture", {}).get("output_path")
        )
        if file_path and os.path.exists(file_path):
            try:
                self.camera_view.trigger_flash()
                color_mode = self.sidebar_color_combo.currentData()
                remove_fingers = self.chk_finger_removal.isChecked()
                auto_deskew = self.chk_auto_deskew.isChecked()
                auto_crop = self.chk_auto_crop.isChecked()
                flatten_curve = self.chk_flatten.isChecked()
                is_book_mode = self.radio_book.isChecked()
                
                new_hw_pages = self.doc_manager.add_scanned_image(
                    file_path,
                    color_mode=color_mode,
                    remove_fingers=remove_fingers,
                    auto_deskew=auto_deskew,
                    auto_crop=auto_crop,
                    flatten_curve=flatten_curve,
                    split_double_pages=is_book_mode
                )
                for p in new_hw_pages:
                    self.osm_view.on_live_scan_page_added(p.processed_path or p.raw_path)
                self.gallery_view.refresh_gallery(select_last=True)
                total_pages = len(self.doc_manager.pages)
                self.status_bar.showMessage(
                    f"✓ Hardware Button: Page {total_pages} saved! Ready for Page {total_pages + 1}."
                )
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
            self.doc_manager.add_scanned_image(out_path)
            self.gallery_view.refresh_gallery(select_last=True)
            self.status_bar.showMessage(f"Page {len(self.doc_manager.pages)} captured from SDK!")
        elif self.last_frame_raw is not None and not self.is_capturing:
            self.trigger_capture()

    def _open_ocr_for_page(self, page_index: int):
        self.tabs.setCurrentWidget(self.ocr_view)
        self.ocr_view.load_page(page_index)

    def _open_settings(self):
        dlg = SettingsDialog(self.sdk_client, self.doc_manager, self)
        dlg.settings_saved.connect(self._sync_storage_ui)
        dlg.exec()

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
            success = self.doc_manager.export_pdf(path, include_ocr=False)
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
            success = self.doc_manager.export_pdf(path, include_ocr=True)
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
            count = self.doc_manager.export_images(folder, "jpg")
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
        self.osm_view.sub_tabs.setCurrentWidget(self.osm_view.tab_masters)
        # Switch to templates master tab if available
        self.osm_view._open_visual_template_dialog()

    def _on_error(self, category: str, msg: str):
        self.status_bar.showMessage(f"[{category}] {msg}")

    def closeEvent(self, event):
        self.sdk_client.stop()
        event.accept()
