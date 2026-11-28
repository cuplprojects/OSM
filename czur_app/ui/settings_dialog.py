"""
CZUR Settings & Configuration Dialog
Configures SDK daemon connection, API tokens, trigger modes, and export directories.
"""

from PyQt6.QtCore import Qt, pyqtSignal, QSettings
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QGroupBox, QSpinBox, QCheckBox, QComboBox,
    QFileDialog, QMessageBox, QTabWidget, QWidget, QApplication,
    QSlider, QScrollArea, QFrame, QSizePolicy
)

from ..theme import theme_manager
from ..czur_sdk_client import CZURSDKClient
from ..document_manager import DocumentManager
from ..usb_button_service import USBButtonManager
from services.machine_service import machine_service
from czur_app.ui.icons import (
    get_svg_icon, enable_adaptive_tab_icons, SVG_FOLDER, SVG_SETTINGS, SVG_LAYOUT, SVG_CONSOLE,
    SVG_CAMERA, SVG_DATABASE, SVG_CHECK, SVG_SAVE
)


def _make_scrollable_tab(content_widget: QWidget) -> QScrollArea:
    """Wraps tab content inside a transparent, resizable scroll area for responsive viewing."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    if scroll.viewport():
        scroll.viewport().setStyleSheet("background: transparent;")
    scroll.setWidget(content_widget)
    return scroll


class SettingsWidget(QWidget):
    """
    Settings and preferences configuration view.
    Usable as a dedicated standalone page in OSM Scanner Studio or embedded in a modal dialog.
    """
    settings_saved = pyqtSignal()
    cancelled = pyqtSignal()

    def __init__(self, sdk_client: CZURSDKClient = None, doc_manager: DocumentManager = None, parent=None):
        super().__init__(parent)
        self.sdk_client = sdk_client or CZURSDKClient()
        self.doc_manager = doc_manager or DocumentManager()
        self._settings = QSettings("OSM", "CZUR_Scanner")

        self._learn_usb_mgr = None
        self._is_learning_usb_btn = False
        self._pending_usb_device_id = ""
        self._pending_usb_hid_hex = ""

        self._setup_ui()
        self._apply_theme_styles()
        theme_manager.theme_changed.connect(lambda _: self._apply_theme_styles())

    def _apply_theme_styles(self):
        is_dark = theme_manager.is_dark
        bg_card = "#1e293b" if is_dark else "#ffffff"
        border_color = "#334155" if is_dark else "#e2e8f0"
        text_primary = "#f8fafc" if is_dark else "#0f172a"
        text_secondary = "#94a3b8" if is_dark else "#64748b"

        self.setStyleSheet(f"""
            #settingsHeaderCard {{
                background-color: {bg_card};
                border: 1px solid {border_color};
                border-radius: 10px;
            }}
            #settingsHeaderCard QLabel {{
                background-color: transparent;
                border: none;
            }}
            #settingsHeaderTitle {{
                font-size: 17px;
                font-weight: 800;
                color: {text_primary};
            }}
            #settingsHeaderSubtitle {{
                font-size: 12px;
                font-weight: 500;
                color: {text_secondary};
            }}
        """)

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(14)

        # Header Status Bar Card (matching Database Synchronization style)
        self.hdr_card = QFrame()
        self.hdr_card.setObjectName("settingsHeaderCard")
        h_card_layout = QHBoxLayout(self.hdr_card)
        h_card_layout.setContentsMargins(18, 14, 18, 14)
        h_card_layout.setSpacing(14)

        icon_lbl = QLabel()
        icon_lbl.setObjectName("transparentLabel")
        icon_lbl.setPixmap(get_svg_icon(SVG_SETTINGS, "#0f766e", 32).pixmap(32, 32))
        h_card_layout.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        lbl_title = QLabel("CZUR Scanner & Storage Settings")
        lbl_title.setObjectName("settingsHeaderTitle")
        lbl_subtitle = QLabel("Configure SDK daemon connection, optical resolution (DPI), hardware triggers, illumination, and storage paths")
        lbl_subtitle.setObjectName("settingsHeaderSubtitle")
        title_box.addWidget(lbl_title)
        title_box.addWidget(lbl_subtitle)
        h_card_layout.addLayout(title_box)
        h_card_layout.addStretch()

        main_layout.addWidget(self.hdr_card)

        tabs = QTabWidget()
        tabs.setObjectName("settingsTabs")
        self.tabs = tabs

        # Tab 1: Storage & Save Locations
        tab_storage = QWidget()
        storage_layout = QVBoxLayout(tab_storage)
        storage_layout.setSpacing(14)

        grp_save = QGroupBox("Scanned Images Save Directory")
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
        btn_browse_storage = QPushButton("Browse...")
        btn_browse_storage.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 16))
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
        tabs.addTab(_make_scrollable_tab(tab_storage), get_svg_icon(SVG_FOLDER, "#0f766e", 16), "Storage & Paths")

        # Tab: Appearance & Theme
        tab_appearance = QWidget()
        app_layout = QVBoxLayout(tab_appearance)
        app_layout.setSpacing(14)

        grp_theme = QGroupBox("Visual Theme & Appearance")
        theme_box_layout = QVBoxLayout(grp_theme)
        theme_box_layout.setSpacing(10)

        theme_hint = QLabel("Select your preferred interface look and feel:")
        theme_hint.setObjectName("subtleLabel")
        theme_box_layout.addWidget(theme_hint)

        h_theme = QHBoxLayout()
        h_theme.addWidget(QLabel("Application Theme:"))
        self.combo_theme = QComboBox()
        self.combo_theme.addItem("Slate Dark Mode (High-Contrast Sapphire)", theme_manager.THEME_DARK)
        self.combo_theme.addItem("Crisp Light Mode (Modern Clean Slate)", theme_manager.THEME_LIGHT)
        
        # Set active index
        curr_idx = 0 if theme_manager.is_dark else 1
        self.combo_theme.setCurrentIndex(curr_idx)
        self.combo_theme.currentIndexChanged.connect(self._on_theme_selection_changed)

        h_theme.addWidget(self.combo_theme, 1)
        theme_box_layout.addLayout(h_theme)

        theme_note = QLabel("Theme changes apply instantly and will be remembered across sessions.")
        theme_note.setObjectName("infoBanner")
        theme_box_layout.addWidget(theme_note)

        app_layout.addWidget(grp_theme)
        app_layout.addStretch()
        tabs.addTab(_make_scrollable_tab(tab_appearance), get_svg_icon(SVG_LAYOUT, "#0f766e", 16), "Appearance")

        # Tab: DPI, Quality & Brightness Settings
        tab_quality = QWidget()
        quality_layout = QVBoxLayout(tab_quality)
        quality_layout.setSpacing(14)

        # 1. DPI GroupBox
        grp_dpi = QGroupBox("Scan & Export Resolution (DPI)")
        dpi_layout = QVBoxLayout(grp_dpi)
        dpi_layout.setSpacing(8)

        dpi_hint = QLabel("Select optical scan resolution (Dots Per Inch) for image capture, PDF rendering, and OCR:")
        dpi_hint.setObjectName("subtleLabel")
        dpi_hint.setWordWrap(True)
        dpi_layout.addWidget(dpi_hint)

        h_dpi = QHBoxLayout()
        h_dpi.addWidget(QLabel("Target Resolution:"))
        self.combo_dpi = QComboBox()
        self.combo_dpi.addItem("150 DPI (Draft / Fast Scan)", 150)
        self.combo_dpi.addItem("200 DPI (Compact Document)", 200)
        self.combo_dpi.addItem("300 DPI (Standard Exam / OCR Recommended)", 300)
        self.combo_dpi.addItem("400 DPI (High Resolution)", 400)
        self.combo_dpi.addItem("600 DPI (Ultra Archival Quality)", 600)

        saved_dpi = int(self._settings.value("scan_dpi", 300))
        idx_dpi = self.combo_dpi.findData(saved_dpi)
        if idx_dpi != -1:
            self.combo_dpi.setCurrentIndex(idx_dpi)
        else:
            self.combo_dpi.setCurrentIndex(2)
        h_dpi.addWidget(self.combo_dpi, 1)
        dpi_layout.addLayout(h_dpi)

        quality_layout.addWidget(grp_dpi)

        # 2. Compression Quality GroupBox
        grp_qual = QGroupBox("Image & PDF Compression Quality")
        qual_layout = QVBoxLayout(grp_qual)
        qual_layout.setSpacing(8)

        qual_hint = QLabel("Adjust JPEG compression quality (higher quality preserves crisp strokes, lower reduces file size):")
        qual_hint.setObjectName("subtleLabel")
        qual_hint.setWordWrap(True)
        qual_layout.addWidget(qual_hint)

        h_qual = QHBoxLayout()
        h_qual.addWidget(QLabel("Quality:"))
        saved_qual = int(self._settings.value("image_quality", 90))
        self.slider_quality = QSlider(Qt.Orientation.Horizontal)
        self.slider_quality.setRange(50, 100)
        self.slider_quality.setValue(saved_qual)
        self.slider_quality.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider_quality.setTickInterval(10)

        self.spin_quality = QSpinBox()
        self.spin_quality.setRange(50, 100)
        self.spin_quality.setValue(saved_qual)
        self.spin_quality.setSuffix(" %")
        self.spin_quality.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_quality.setFixedSize(76, 32)

        self.slider_quality.valueChanged.connect(self.spin_quality.setValue)
        self.spin_quality.valueChanged.connect(self.slider_quality.setValue)

        self.lbl_qual_preset = QLabel(f"{saved_qual}%")
        self.lbl_qual_preset.setStyleSheet("font-weight: bold; color: #0f766e; min-width: 45px;")
        self.spin_quality.valueChanged.connect(lambda v: self.lbl_qual_preset.setText(f"{v}%"))

        h_qual.addWidget(self.slider_quality, 1)
        h_qual.addWidget(self.spin_quality)
        h_qual.addWidget(self.lbl_qual_preset)
        qual_layout.addLayout(h_qual)

        quality_layout.addWidget(grp_qual)

        # 3. Brightness Adjustment GroupBox
        grp_bright = QGroupBox("Image Brightness Adjustment & Compensation")
        bright_layout = QVBoxLayout(grp_bright)
        bright_layout.setSpacing(8)

        bright_hint = QLabel("Fine-tune scan brightness compensation (-100 to +100). Changes apply to live preview and captured scans:")
        bright_hint.setObjectName("subtleLabel")
        bright_hint.setWordWrap(True)
        bright_layout.addWidget(bright_hint)

        h_b = QHBoxLayout()
        h_b.addWidget(QLabel("Brightness:"))
        saved_bright = int(self._settings.value("image_brightness", 0))
        self.slider_brightness = QSlider(Qt.Orientation.Horizontal)
        self.slider_brightness.setRange(-100, 100)
        self.slider_brightness.setValue(saved_bright)
        self.slider_brightness.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider_brightness.setTickInterval(25)

        self.spin_brightness = QSpinBox()
        self.spin_brightness.setRange(-100, 100)
        self.spin_brightness.setValue(saved_bright)
        self.spin_brightness.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_brightness.setFixedSize(76, 32)

        self.slider_brightness.valueChanged.connect(self.spin_brightness.setValue)
        self.spin_brightness.valueChanged.connect(self.slider_brightness.setValue)

        self.btn_reset_brightness = QPushButton("Reset (0)")
        self.btn_reset_brightness.clicked.connect(lambda: self.slider_brightness.setValue(0))

        h_b.addWidget(self.slider_brightness, 1)
        h_b.addWidget(self.spin_brightness)
        h_b.addWidget(self.btn_reset_brightness)
        bright_layout.addLayout(h_b)

        quality_layout.addWidget(grp_bright)
        quality_layout.addStretch()

        tabs.addTab(_make_scrollable_tab(tab_quality), get_svg_icon(SVG_SETTINGS, "#0f766e", 16), "Quality & Brightness")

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
        h2.setSpacing(10)
        h2.addWidget(QLabel("Command WS Port:"))
        self.cmd_port_input = QSpinBox()
        self.cmd_port_input.setRange(1000, 65535)
        self.cmd_port_input.setValue(self.sdk_client.cmd_port)
        self.cmd_port_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cmd_port_input.setFixedSize(96, 32)
        h2.addWidget(self.cmd_port_input)

        h2.addSpacing(20)
        h2.addWidget(QLabel("Video WS Port:"))
        self.video_port_input = QSpinBox()
        self.video_port_input.setRange(1000, 65535)
        self.video_port_input.setValue(self.sdk_client.video_port)
        self.video_port_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video_port_input.setFixedSize(96, 32)
        h2.addWidget(self.video_port_input)
        h2.addStretch()
        conn_layout.addLayout(h2)

        sdk_layout.addWidget(grp_conn)

        grp_auth = QGroupBox("Authentication & API Credentials")
        auth_layout = QVBoxLayout(grp_auth)
        auth_layout.addWidget(QLabel("API Key / Session Token (if required by account):"))
        self.token_input = QLineEdit(self.sdk_client.api_token)
        self.token_input.setPlaceholderText("Paste CZUR token or offline API key here...")
        auth_layout.addWidget(self.token_input)

        btn_auth = QPushButton("Authenticate Now")
        btn_auth.clicked.connect(self._test_auth)
        auth_layout.addWidget(btn_auth)

        sdk_layout.addWidget(grp_auth)
        sdk_layout.addStretch()
        tabs.addTab(_make_scrollable_tab(tab_sdk), get_svg_icon(SVG_CONSOLE, "#0f766e", 16), "SDK & Connection")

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
        self.spin_interval.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_interval.setFixedSize(76, 32)
        h_timer.addWidget(self.chk_timer_scan)
        h_timer.addWidget(self.spin_interval)
        h_timer.addStretch()
        trig_layout.addLayout(h_timer)

        scan_layout.addWidget(grp_trigger)

        # USB Press-and-Scan Button / Foot Pedal Configuration
        grp_usb_btn = QGroupBox("USB Press-and-Scan Button / Foot Pedal")
        usb_btn_layout = QVBoxLayout(grp_usb_btn)
        usb_btn_layout.setSpacing(8)

        saved_usb_enabled = bool(int(self._settings.value("usb_button_enabled", 1)))
        self.chk_usb_btn_enabled = QCheckBox("Enable USB Press-and-Scan Button / Foot Pedal")
        self.chk_usb_btn_enabled.setChecked(saved_usb_enabled)
        usb_btn_layout.addWidget(self.chk_usb_btn_enabled)

        h_usb_key = QHBoxLayout()
        h_usb_key.addWidget(QLabel("Trigger Key / Signal:"))
        self.combo_usb_btn_key = QComboBox()
        self.combo_usb_btn_key.setEditable(True)
        for k in [
            "F12", "Space", "Return", "PgDown", "PgUp", "Print",
            "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11",
            "Volume Up", "Volume Down", "Media Play",
        ]:
            self.combo_usb_btn_key.addItem(k)
        saved_key = str(self._settings.value("usb_button_key", "F12") or "F12")
        if self.combo_usb_btn_key.findText(saved_key) == -1:
            self.combo_usb_btn_key.addItem(saved_key)
        self.combo_usb_btn_key.setCurrentText(saved_key)
        h_usb_key.addWidget(self.combo_usb_btn_key, 1)

        self.btn_detect_usb_btn = QPushButton("Press USB Button to Detect")
        self.btn_detect_usb_btn.setObjectName("infoButton")
        self.btn_detect_usb_btn.clicked.connect(self._toggle_usb_button_learn)
        h_usb_key.addWidget(self.btn_detect_usb_btn)
        usb_btn_layout.addLayout(h_usb_key)

        saved_dev_id = str(self._settings.value("usb_button_device_id", "") or "")
        saved_hid_hex = str(self._settings.value("usb_button_hid_hex", "") or "")
        self._pending_usb_device_id = saved_dev_id
        self._pending_usb_hid_hex = saved_hid_hex

        h_usb_dev = QHBoxLayout()
        self.lbl_usb_btn_status = QLabel(
            f"Bound USB Device: {saved_dev_id[:55]}..." if len(saved_dev_id) > 55
            else (f"Bound USB Device: {saved_dev_id}" if saved_dev_id else "Bound USB Device: Any matching USB button / CZUR hardware button")
        )
        self.lbl_usb_btn_status.setObjectName("subtleLabel")
        h_usb_dev.addWidget(self.lbl_usb_btn_status, 1)

        btn_clear_usb_dev = QPushButton("Reset Binding")
        btn_clear_usb_dev.clicked.connect(self._clear_usb_button_binding)
        h_usb_dev.addWidget(btn_clear_usb_dev)
        usb_btn_layout.addLayout(h_usb_dev)

        saved_def_keys = bool(int(self._settings.value("usb_button_default_keys", 1)))
        self.chk_usb_btn_default_keys = QCheckBox("Also allow standard scan keys (Space / Enter / F12 / Print)")
        self.chk_usb_btn_default_keys.setChecked(saved_def_keys)
        usb_btn_layout.addWidget(self.chk_usb_btn_default_keys)

        h_usb_opts = QHBoxLayout()
        saved_global = bool(int(self._settings.value("usb_button_global", 0)))
        self.chk_usb_btn_global = QCheckBox("Global Trigger (works even when app is in background)")
        self.chk_usb_btn_global.setChecked(saved_global)
        h_usb_opts.addWidget(self.chk_usb_btn_global, 1)

        h_usb_opts.addWidget(QLabel("Debounce (ms):"))
        self.spin_usb_btn_cooldown = QSpinBox()
        self.spin_usb_btn_cooldown.setRange(150, 3000)
        self.spin_usb_btn_cooldown.setSingleStep(50)
        self.spin_usb_btn_cooldown.setValue(int(self._settings.value("usb_button_cooldown_ms", 800)))
        self.spin_usb_btn_cooldown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_usb_btn_cooldown.setFixedSize(84, 32)
        h_usb_opts.addWidget(self.spin_usb_btn_cooldown)
        usb_btn_layout.addLayout(h_usb_opts)

        scan_layout.addWidget(grp_usb_btn)

        self._learn_usb_mgr = None
        self._is_learning_usb_btn = False

        grp_camera = QGroupBox("Camera Fallback & DirectShow")
        cam_layout = QVBoxLayout(grp_camera)
        h_cam = QHBoxLayout()
        h_cam.addWidget(QLabel("DirectShow Camera Index:"))
        self.spin_cam_idx = QSpinBox()
        self.spin_cam_idx.setRange(0, 10)
        self.spin_cam_idx.setValue(0)
        self.spin_cam_idx.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_cam_idx.setFixedSize(76, 32)
        h_cam.addWidget(self.spin_cam_idx)
        h_cam.addStretch()
        cam_layout.addLayout(h_cam)

        scan_layout.addWidget(grp_camera)

        # Tab: Illumination Quality & Template Orientation
        grp_illum = QGroupBox("Illumination Threshold & Template Auto-Rotation")
        illum_layout = QVBoxLayout(grp_illum)

        # 1. Block capture in low light
        saved_block = bool(int(self._settings.value("block_low_light", 1)))
        self.chk_block_low_light = QCheckBox("Block Picture Capture When Light is Insufficient")
        self.chk_block_low_light.setChecked(saved_block)
        self.chk_block_low_light.setToolTip("Prevents capture when light level is below safe visibility threshold")
        illum_layout.addWidget(self.chk_block_low_light)

        # 2. Minimum brightness percentage threshold
        saved_thresh = float(self._settings.value("min_brightness_threshold", 22.0))
        h_bright = QHBoxLayout()
        h_bright.addWidget(QLabel("Minimum Safe Brightness Level (%):"))
        self.spin_min_brightness = QSpinBox()
        self.spin_min_brightness.setRange(5, 75)
        self.spin_min_brightness.setValue(int(saved_thresh))
        self.spin_min_brightness.setSuffix(" %")
        self.spin_min_brightness.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_min_brightness.setFixedSize(76, 32)
        h_bright.addWidget(self.spin_min_brightness)
        h_bright.addStretch()
        illum_layout.addLayout(h_bright)

        # 3. Auto-rotation based on template positions
        saved_rot = bool(int(self._settings.value("auto_rotate_template", 0)))
        self.chk_auto_rotate_template = QCheckBox("Auto-Rotate Scans Based on Template Feature Positions")
        self.chk_auto_rotate_template.setChecked(saved_rot)
        self.chk_auto_rotate_template.setToolTip("Automatically brings scans upright (0°, 90°, 180°, 270°) by matching barcode and page number template positions")
        illum_layout.addWidget(self.chk_auto_rotate_template)

        # 4. Default document scan orientation (Auto / Portrait / Landscape)
        saved_orient = str(self._settings.value("scan_orientation", "auto")).lower()
        if saved_orient not in ("auto", "portrait", "landscape") or saved_orient == "landscape":
            saved_orient = "auto"
            self._settings.setValue("scan_orientation", "auto")
        h_orient = QHBoxLayout()
        h_orient.addWidget(QLabel("Default Document Scan Orientation:"))
        self.combo_orientation = QComboBox()
        self.combo_orientation.addItem("Auto (As Clicked / Original)", "auto")
        self.combo_orientation.addItem("Portrait (Vertical)", "portrait")
        self.combo_orientation.addItem("Landscape (Horizontal)", "landscape")
        idx_or = self.combo_orientation.findData(saved_orient)
        if idx_or != -1:
            self.combo_orientation.setCurrentIndex(idx_or)
        else:
            self.combo_orientation.setCurrentIndex(0)
        self.combo_orientation.setToolTip("Target document orientation applied before each scan: Auto preserves original orientation as clicked")
        h_orient.addWidget(self.combo_orientation)
        # 5. Audio Confirmation Beep
        saved_beep = bool(int(self._settings.value("play_scan_beep", 1)))
        self.chk_play_beep = QCheckBox("Play Audio Confirmation Beep on Every Scan")
        self.chk_play_beep.setChecked(saved_beep)
        self.chk_play_beep.setToolTip("Plays a crisp scanner confirmation beep sound whenever a scan is captured")
        illum_layout.addWidget(self.chk_play_beep)

        scan_layout.addWidget(grp_illum)
        scan_layout.addStretch()
        tabs.addTab(_make_scrollable_tab(tab_scan), get_svg_icon(SVG_CAMERA, "#0f766e", 16), "Scanning & Camera")

        # Tab 4: Machine Identity & Registration
        tab_machine = QWidget()
        mach_layout = QVBoxLayout(tab_machine)
        mach_layout.setSpacing(14)

        grp_mach = QGroupBox("Physical Scanning Machine Identity")
        grp_mach_layout = QVBoxLayout(grp_mach)
        grp_mach_layout.setSpacing(12)

        mach_intro = QLabel(
            "This device has been automatically assigned a permanent 36-character Machine ID upon installation. "
            "It is persistently stored in system storage and registered in the database for device tracking, "
            "scan provenance, and security."
        )
        mach_intro.setObjectName("subtleLabel")
        mach_intro.setWordWrap(True)
        grp_mach_layout.addWidget(mach_intro)

        # Machine ID Row
        h_mid = QHBoxLayout()
        h_mid.addWidget(QLabel("Machine ID:"))
        self.txt_machine_id = QLineEdit(machine_service.machine_id)
        self.txt_machine_id.setReadOnly(True)
        self.txt_machine_id.setStyleSheet("font-family: monospace; font-size: 12px; font-weight: bold;")
        btn_copy_mid = QPushButton("Copy ID")
        btn_copy_mid.setObjectName("infoButton")
        btn_copy_mid.clicked.connect(self._copy_machine_id)
        h_mid.addWidget(self.txt_machine_id, 1)
        h_mid.addWidget(btn_copy_mid)
        grp_mach_layout.addLayout(h_mid)

        # Hostname & IP Row
        h_net = QHBoxLayout()
        h_net.addWidget(QLabel("Machine Name:"))
        self.txt_mach_name = QLineEdit(machine_service.machine_name)
        self.txt_mach_name.setReadOnly(True)
        h_net.addWidget(self.txt_mach_name, 1)

        h_net.addWidget(QLabel("IP Address:"))
        self.txt_mach_ip = QLineEdit(machine_service.ip_address)
        self.txt_mach_ip.setReadOnly(True)
        h_net.addWidget(self.txt_mach_ip, 1)
        grp_mach_layout.addLayout(h_net)

        # Database Status Badge
        badge_lbl = QLabel("Status: Active & Registered in Central Database (ScanningMachines)")
        badge_lbl.setObjectName("infoBanner")
        badge_lbl.setStyleSheet("color: #22c55e; font-weight: 600; padding: 8px; border-radius: 6px;")
        grp_mach_layout.addWidget(badge_lbl)

        mach_layout.addWidget(grp_mach)
        mach_layout.addStretch()
        tabs.addTab(_make_scrollable_tab(tab_machine), get_svg_icon(SVG_DATABASE, "#0f766e", 16), "Machine Identity")

        main_layout.addWidget(tabs, 1)

        enable_adaptive_tab_icons(self.tabs, {
            0: (SVG_FOLDER, 16),
            1: (SVG_LAYOUT, 16),
            2: (SVG_SETTINGS, 16),
            3: (SVG_CONSOLE, 16),
            4: (SVG_CAMERA, 16),
            5: (SVG_DATABASE, 16)
        })

        # Dialog / Page Buttons
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)
        btn_box.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setFixedSize(110, 36)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._cancel_settings)
        btn_box.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("Save & Apply")
        self.btn_save.setObjectName("primaryButton")
        self.btn_save.setFixedSize(130, 36)
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save_settings)
        btn_box.addWidget(self.btn_save)

        main_layout.addLayout(btn_box)

    def _copy_machine_id(self):
        cb = QApplication.clipboard()
        if cb:
            cb.setText(self.txt_machine_id.text())
            QMessageBox.information(self, "Copied", f"Machine ID copied to clipboard:\n{self.txt_machine_id.text()}")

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

    def _toggle_usb_button_learn(self):
        if self._is_learning_usb_btn:
            self._stop_usb_button_learn()
            return

        self._is_learning_usb_btn = True
        self.btn_detect_usb_btn.setText("Press your USB button now...")
        self.lbl_usb_btn_status.setText("Listening for physical USB button / foot pedal press...")

        if self._learn_usb_mgr is None:
            self._learn_usb_mgr = USBButtonManager(self)
            self._learn_usb_mgr.button_learned.connect(self._on_usb_button_learned)
        self._learn_usb_mgr.start()
        self._learn_usb_mgr.start_learning()

    def _stop_usb_button_learn(self):
        self._is_learning_usb_btn = False
        self.btn_detect_usb_btn.setText("Press USB Button to Detect")
        if self._learn_usb_mgr is not None:
            self._learn_usb_mgr.stop_learning()
            self._learn_usb_mgr.stop()

    def _on_usb_button_learned(self, info: dict):
        key_name = info.get("key_name", "F12")
        dev_id = info.get("device_id", "") or ""
        hid_hex = info.get("hid_hex", "") or ""

        if self.combo_usb_btn_key.findText(key_name) == -1:
            self.combo_usb_btn_key.addItem(key_name)
        self.combo_usb_btn_key.setCurrentText(key_name)
        self._pending_usb_device_id = dev_id
        self._pending_usb_hid_hex = hid_hex

        dev_disp = dev_id[:55] + "..." if len(dev_id) > 55 else (dev_id or "Standard HID / Keyboard")
        self.lbl_usb_btn_status.setText(f"✓ Detected '{key_name}' on {dev_disp}")
        self._stop_usb_button_learn()

    def _clear_usb_button_binding(self):
        self._stop_usb_button_learn()
        self._pending_usb_device_id = ""
        self._pending_usb_hid_hex = ""
        self.combo_usb_btn_key.setCurrentText("F12")
        self.lbl_usb_btn_status.setText("Bound USB Device: Any matching USB button / CZUR hardware button")

    def _cancel_settings(self):
        self._stop_usb_button_learn()
        self._reload_settings()
        self.cancelled.emit()

    def hideEvent(self, event):
        self._stop_usb_button_learn()
        super().hideEvent(event)

    def closeEvent(self, event):
        self._stop_usb_button_learn()
        super().closeEvent(event)

    def _reload_settings(self):
        """Reloads form controls from current QSettings and runtime state."""
        current_dir = self.doc_manager.workspace_dir if self.doc_manager else ""
        self.txt_storage_path.setText(current_dir)

        curr_idx = 0 if theme_manager.is_dark else 1
        self.combo_theme.setCurrentIndex(curr_idx)

        saved_dpi = int(self._settings.value("scan_dpi", 300))
        idx_dpi = self.combo_dpi.findData(saved_dpi)
        self.combo_dpi.setCurrentIndex(idx_dpi if idx_dpi != -1 else 2)

        saved_qual = int(self._settings.value("image_quality", 90))
        self.slider_quality.setValue(saved_qual)
        self.spin_quality.setValue(saved_qual)

        saved_bright = int(self._settings.value("image_brightness", 0))
        self.slider_brightness.setValue(saved_bright)
        self.spin_brightness.setValue(saved_bright)

        if self.sdk_client:
            self.host_input.setText(self.sdk_client.host)
            self.cmd_port_input.setValue(self.sdk_client.cmd_port)
            self.video_port_input.setValue(self.sdk_client.video_port)
            self.token_input.setText(self.sdk_client.api_token or "")

        saved_usb_enabled = bool(int(self._settings.value("usb_button_enabled", 1)))
        self.chk_usb_btn_enabled.setChecked(saved_usb_enabled)

        saved_key = str(self._settings.value("usb_button_key", "F12") or "F12")
        if self.combo_usb_btn_key.findText(saved_key) == -1:
            self.combo_usb_btn_key.addItem(saved_key)
        self.combo_usb_btn_key.setCurrentText(saved_key)

        saved_dev_id = str(self._settings.value("usb_button_device_id", "") or "")
        saved_hid_hex = str(self._settings.value("usb_button_hid_hex", "") or "")
        self._pending_usb_device_id = saved_dev_id
        self._pending_usb_hid_hex = saved_hid_hex
        self.lbl_usb_btn_status.setText(
            f"Bound USB Device: {saved_dev_id[:55]}..." if len(saved_dev_id) > 55
            else (f"Bound USB Device: {saved_dev_id}" if saved_dev_id else "Bound USB Device: Any matching USB button / CZUR hardware button")
        )

        saved_def_keys = bool(int(self._settings.value("usb_button_default_keys", 1)))
        self.chk_usb_btn_default_keys.setChecked(saved_def_keys)

        saved_global = bool(int(self._settings.value("usb_button_global", 0)))
        self.chk_usb_btn_global.setChecked(saved_global)

        self.spin_usb_btn_cooldown.setValue(int(self._settings.value("usb_button_cooldown_ms", 800)))

        self.chk_block_low_light.setChecked(bool(int(self._settings.value("block_low_light", 1))))
        self.spin_min_brightness.setValue(int(float(self._settings.value("min_brightness_threshold", 22.0))))
        self.chk_auto_rotate_template.setChecked(bool(int(self._settings.value("auto_rotate_template", 0))))

        saved_orient = str(self._settings.value("scan_orientation", "landscape")).lower()
        idx_or = self.combo_orientation.findData(saved_orient)
        self.combo_orientation.setCurrentIndex(idx_or if idx_or != -1 else 0)

        self.chk_play_beep.setChecked(bool(int(self._settings.value("play_scan_beep", 1))))

    def _on_theme_selection_changed(self, index: int):
        theme_val = self.combo_theme.itemData(index)
        if theme_val:
            theme_manager.apply_theme(theme_val)

    def _save_settings(self):
        self._stop_usb_button_learn()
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

        # Save DPI, Quality, and Brightness
        dpi_val = int(self.combo_dpi.currentData() or 300)
        quality_val = int(self.spin_quality.value())
        brightness_val = int(self.spin_brightness.value())

        self._settings.setValue("scan_dpi", dpi_val)
        self._settings.setValue("image_quality", quality_val)
        self._settings.setValue("image_brightness", brightness_val)

        # Save illumination and auto-rotation settings
        self._settings.setValue("block_low_light", 1 if self.chk_block_low_light.isChecked() else 0)
        self._settings.setValue("min_brightness_threshold", float(self.spin_min_brightness.value()))
        self._settings.setValue("auto_rotate_template", 1 if self.chk_auto_rotate_template.isChecked() else 0)
        self._settings.setValue("scan_orientation", self.combo_orientation.currentData())
        self._settings.setValue("play_scan_beep", 1 if self.chk_play_beep.isChecked() else 0)

        # Save USB Press-and-Scan Button / Foot Pedal configuration
        self._settings.setValue("usb_button_enabled", 1 if self.chk_usb_btn_enabled.isChecked() else 0)
        self._settings.setValue("usb_button_key", self.combo_usb_btn_key.currentText().strip() or "F12")
        self._settings.setValue("usb_button_default_keys", 1 if self.chk_usb_btn_default_keys.isChecked() else 0)
        self._settings.setValue("usb_button_global", 1 if self.chk_usb_btn_global.isChecked() else 0)
        self._settings.setValue("usb_button_cooldown_ms", int(self.spin_usb_btn_cooldown.value()))
        self._settings.setValue("usb_button_device_id", self._pending_usb_device_id)
        self._settings.setValue("usb_button_hid_hex", self._pending_usb_hid_hex)
        self._settings.sync()

        # Update doc_manager with settings
        if self.doc_manager:
            self.doc_manager.dpi = dpi_val
            self.doc_manager.quality = quality_val
            self.doc_manager.brightness = brightness_val

        self.settings_saved.emit()
        QMessageBox.information(self, "Settings Saved", "Scanner and system settings have been successfully saved and applied.")


class SettingsDialog(QDialog):
    """Settings and preferences configuration modal (wrapper for backward compatibility)."""
    settings_saved = pyqtSignal()

    def __init__(self, sdk_client: CZURSDKClient = None, doc_manager: DocumentManager = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("CZUR Scanner & Storage Settings")
        self.setMinimumSize(700, 650)
        self.resize(780, 700)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(0)

        self.settings_widget = SettingsWidget(sdk_client, doc_manager, parent=self)
        self.settings_widget.settings_saved.connect(self._on_saved)
        self.settings_widget.cancelled.connect(self.reject)
        layout.addWidget(self.settings_widget, 1)

    def _on_saved(self):
        self.settings_saved.emit()
        self.accept()

    @property
    def sdk_client(self):
        return self.settings_widget.sdk_client

    @property
    def doc_manager(self):
        return self.settings_widget.doc_manager

    def reject(self):
        self.settings_widget._stop_usb_button_learn()
        super().reject()

