"""
OSM Scanner Studio - Premium Authentication & Login Module
Provides secure authentication, role & permission verification, and instant theme support.
"""

from PyQt6.QtCore import Qt, QSettings, pyqtSignal, QTimer, QByteArray
from PyQt6.QtGui import QFont, QIcon, QColor, QPixmap, QPainter, QAction
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QCheckBox, QFrame, QMessageBox, QGraphicsDropShadowEffect,
    QWidget, QSpacerItem, QSizePolicy
)

from services.auth_manager import auth_manager
from database.connection import DatabaseManager, get_db_connection
from database.db_config import is_db_configured, load_db_config
from ..app_icon import get_app_icon
from ..theme import theme_manager

SVG_EYE_ON = """<svg viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
  <circle cx="12" cy="12" r="3"></circle>
</svg>"""

SVG_EYE_OFF = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
  <line x1="1" y1="1" x2="23" y2="23"></line>
</svg>"""

SVG_BOOK_OPEN = """<svg viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"></path>
  <path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"></path>
</svg>"""

def _make_svg_icon(svg_str: str, size: int = 18) -> QIcon:
    renderer = QSvgRenderer(QByteArray(svg_str.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


class LoginDialog(QDialog):
    """
    Modern, high-contrast Login Dialog with Glassmorphism & Role selector.
    """
    login_successful = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("OSM Portal - Sign In")
        self.setWindowIcon(get_app_icon())
        self.setMinimumSize(480, 620)
        self.setStyleSheet("""
            QDialog {
                background-color: #0f766e;
            }
        """)
        self.setWindowFlags(
            Qt.WindowType.Window |
            Qt.WindowType.WindowTitleHint |
            Qt.WindowType.WindowCloseButtonHint |
            Qt.WindowType.WindowMinimizeButtonHint |
            Qt.WindowType.WindowMaximizeButtonHint
        )
        self.setWindowState(Qt.WindowState.WindowMaximized)
        self._initial_maximized = False

        self.settings = QSettings("OSMScannerStudio", "Auth")
        self._is_first_run = False
        self._db_ready = False
        self._db_init_msg = ""
        try:
            db = get_db_connection()
            self._is_first_run = not db.has_users()
            self._db_ready = True
        except Exception as e:
            self._is_first_run = False
            self._db_ready = False
            if not is_db_configured():
                self._db_init_msg = "Database is not configured. Click 'Database Settings...' below to connect to MySQL."
            else:
                self._db_init_msg = f"Cannot reach database ({e}). Click 'Database Settings...' to verify connection."

        self._setup_ui()
        self._load_remembered_credentials()
        if not self._db_ready and self._db_init_msg:
            self.lbl_error.setText(self._db_init_msg)
            self.lbl_error.setVisible(True)

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(28, 28, 28, 28)
        main_layout.setSpacing(0)

        main_layout.addStretch(1)
        center_row = QHBoxLayout()
        center_row.addStretch(1)

        # Container Card with Subtle Shadow
        card = QFrame()
        card.setObjectName("cardFrame")
        card.setFixedWidth(460)
        card.setStyleSheet("""
            QFrame#cardFrame {
                background-color: #ffffff;
                border: 1px solid #e2e8e6;
                border-radius: 16px;
            }
        """)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(30)
        shadow.setColor(QColor(0, 0, 0, 45))
        shadow.setOffset(0, 10)
        card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 26, 28, 26)
        card_layout.setSpacing(14)

        # Branding Header (Matching OSM Web Portal Login)
        header_box = QVBoxLayout()
        header_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_box.setSpacing(6)

        # Rounded Logo Badge with White Book Icon
        logo_badge = QLabel()
        logo_badge.setFixedSize(58, 58)
        logo_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_badge.setStyleSheet("""
            background-color: #0f766e;
            border-radius: 14px;
        """)
        logo_badge.setPixmap(_make_svg_icon(SVG_BOOK_OPEN, 28).pixmap(28, 28))
        header_box.addWidget(logo_badge, alignment=Qt.AlignmentFlag.AlignCenter)

        title_lbl = QLabel("OSM Portal")
        title_lbl.setObjectName("brandTitle")
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet("font-size: 24px; font-weight: 800; color: #111827; letter-spacing: -0.5px;")
        header_box.addWidget(title_lbl)

        subtitle_lbl = QLabel("On-Screen Marking System")
        subtitle_lbl.setObjectName("subtleLabel")
        subtitle_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle_lbl.setStyleSheet("font-size: 13px; color: #4b5563; font-weight: 500;")
        header_box.addWidget(subtitle_lbl)

        card_layout.addLayout(header_box)
        card_layout.addSpacing(4)

        if self._is_first_run:
            first_run_box = QVBoxLayout()
            first_run_box.setSpacing(4)
            fr_lbl = QLabel("<b>First-Run Setup: Initial Administrator</b>")
            fr_lbl.setStyleSheet("font-size: 12px; color: #065f46; font-weight: bold; background: #ecfdf5; border: 1px solid #a7f3d0; padding: 6px 10px; border-radius: 6px;")
            fr_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            first_run_box.addWidget(fr_lbl)
            card_layout.addLayout(first_run_box)

        # Input Form
        form_layout = QVBoxLayout()
        form_layout.setSpacing(10)

        # Email / Username
        lbl_user = QLabel("Administrator Email:" if self._is_first_run else "Email Address:")
        lbl_user.setStyleSheet("font-weight: 600; font-size: 12px; color: #374151;")
        form_layout.addWidget(lbl_user)

        self.txt_username = QLineEdit()
        self.txt_username.setPlaceholderText("e.g. admin@cbse.gov.in" if self._is_first_run else "examiner@cbse.gov.in")
        self.txt_username.setMinimumHeight(40)
        self.txt_username.setStyleSheet("""
            QLineEdit {
                background: #ffffff;
                border: 1px solid #d1d5db;
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 13px;
                color: #111827;
            }
            QLineEdit:focus {
                border: 2px solid #0f766e;
            }
        """)
        form_layout.addWidget(self.txt_username)

        # Password
        lbl_pass = QLabel("Administrator Password (min 8 chars):" if self._is_first_run else "Password:")
        lbl_pass.setStyleSheet("font-weight: 600; font-size: 12px; color: #374151;")
        form_layout.addWidget(lbl_pass)

        self.txt_password = QLineEdit()
        self.txt_password.setPlaceholderText("Enter your password...")
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_password.setMinimumHeight(40)
        self.txt_password.setStyleSheet("""
            QLineEdit {
                background: #ffffff;
                border: 1px solid #d1d5db;
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 13px;
                color: #111827;
            }
            QLineEdit:focus {
                border: 2px solid #0f766e;
            }
        """)
        self.txt_password.returnPressed.connect(self._do_login)

        # Embed eye action seamlessly inside the QLineEdit without an external button
        self.eye_action = self.txt_password.addAction(
            _make_svg_icon(SVG_EYE_ON, 18),
            QLineEdit.ActionPosition.TrailingPosition
        )
        self.eye_action.setToolTip("Show / Hide Password")
        self.eye_action.triggered.connect(self._toggle_password_echo)

        form_layout.addWidget(self.txt_password)

        card_layout.addLayout(form_layout)

        # Remember Me Checkbox
        self.chk_remember = QCheckBox("Remember my credentials on this PC")
        self.chk_remember.setChecked(False if self._is_first_run else True)
        self.chk_remember.setStyleSheet("font-size: 12px; color: #4b5563; font-weight: 500;")
        card_layout.addWidget(self.chk_remember)

        # Error Message Banner
        self.lbl_error = QLabel("")
        self.lbl_error.setStyleSheet("""
            background-color: #fef2f2;
            border: 1px solid #fecaca;
            color: #dc2626;
            font-size: 12px;
            font-weight: 600;
            padding: 8px 12px;
            border-radius: 8px;
        """)
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_error.setVisible(False)
        card_layout.addWidget(self.lbl_error)

        # Login / Setup Action Button
        btn_text = "Create Administrator & Sign In" if self._is_first_run else "Sign In"
        self.btn_login = QPushButton(btn_text)
        self.btn_login.setObjectName("primaryButton")
        self.btn_login.setFixedHeight(44)
        self.btn_login.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_login.setStyleSheet("""
            QPushButton#primaryButton {
                background-color: #0f766e;
                color: #ffffff;
                font-size: 14px;
                font-weight: bold;
                border: none;
                border-radius: 8px;
            }
            QPushButton#primaryButton:hover {
                background-color: #0d655e;
            }
            QPushButton#primaryButton:pressed {
                background-color: #0b534d;
            }
            QPushButton#primaryButton:disabled {
                background-color: #9ca3af;
                color: #f3f4f6;
            }
        """)
        self.btn_login.clicked.connect(self._do_login)
        card_layout.addWidget(self.btn_login)

        self.btn_db_settings = QPushButton("Database Settings...")
        self.btn_db_settings.setFixedHeight(36)
        self.btn_db_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_db_settings.setStyleSheet("""
            QPushButton {
                background-color: #f8fafc;
                color: #334155;
                font-size: 12.5px;
                font-weight: 600;
                border: 1.5px solid #cbd5e1;
                border-radius: 8px;
            }
            QPushButton:hover {
                border-color: #0f766e;
                color: #0f766e;
                background-color: #f0fdfa;
            }
        """)
        self.btn_db_settings.clicked.connect(self._open_database_settings)
        card_layout.addWidget(self.btn_db_settings)

        # Footer divider and portal connection label
        footer_frame = QFrame()
        footer_frame.setStyleSheet("border-top: 1px solid #e5e7eb; margin-top: 4px; padding-top: 8px;")
        footer_layout = QVBoxLayout(footer_frame)
        footer_layout.setContentsMargins(0, 4, 0, 0)
        footer_layout.setSpacing(2)

        lbl_footer = QLabel("On-Screen Marking System • Scanner Studio")
        lbl_footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_footer.setStyleSheet("font-size: 11px; color: #6b7280; font-weight: 500; border: none;")
        footer_layout.addWidget(lbl_footer)
        card_layout.addWidget(footer_frame)

        center_row.addWidget(card)
        center_row.addStretch(1)
        main_layout.addLayout(center_row)
        main_layout.addStretch(1)

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_initial_maximized", False):
            self._initial_maximized = True
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def _toggle_password_echo(self):
        if self.txt_password.echoMode() == QLineEdit.EchoMode.Password:
            self.txt_password.setEchoMode(QLineEdit.EchoMode.Normal)
            self.eye_action.setIcon(_make_svg_icon(SVG_EYE_OFF, 18))
        else:
            self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
            self.eye_action.setIcon(_make_svg_icon(SVG_EYE_ON, 18))

    def _toggle_theme(self):
        theme_manager.toggle_theme()
        self.btn_theme_toggle.setText("Light" if theme_manager.is_dark else "Dark")

    def _load_remembered_credentials(self):
        remember = self.settings.value("remember", True, type=bool)
        saved_user = self.settings.value("username", "", type=str)
        if not saved_user and not self._is_first_run:
            saved_user = "admin@osm.com"
        self.txt_username.setText(saved_user)
        self.chk_remember.setChecked(remember)
        if saved_user:
            self.txt_password.setFocus()

    def _do_login(self):
        username = self.txt_username.text().strip()
        password = self.txt_password.text()

        self.btn_login.setEnabled(False)
        self.btn_login.setText("Processing...")
        self.lbl_error.setVisible(False)

        # Handle first-run administrator account initialization
        if self._is_first_run:
            if not username or not password:
                self.btn_login.setEnabled(True)
                self.btn_login.setText("Create Administrator & Sign In")
                self.lbl_error.setText("Please provide an administrator email and password.")
                self.lbl_error.setVisible(True)
                return
            if len(password) < 8:
                self.btn_login.setEnabled(True)
                self.btn_login.setText("Create Administrator & Sign In")
                self.lbl_error.setText("Administrator password must be at least 8 characters.")
                self.lbl_error.setVisible(True)
                return
            try:
                db = get_db_connection()
                db.create_initial_admin(name="System Administrator", email=username, password=password)
                self._is_first_run = False
            except Exception as e:
                self.btn_login.setEnabled(True)
                self.btn_login.setText("Create Administrator & Sign In")
                self.lbl_error.setText(f"Setup error: {e}")
                self.lbl_error.setVisible(True)
                return

        # Process authentication
        success, msg, user = auth_manager.login(username, password)
        if success and user:
            # Save settings if remember is checked
            if self.chk_remember.isChecked():
                self.settings.setValue("remember", True)
                self.settings.setValue("username", username)
            else:
                self.settings.remove("remember")
                self.settings.remove("username")

            self.login_successful.emit(user)
            self.accept()
        else:
            self.btn_login.setEnabled(True)
            self.btn_login.setText("Create Administrator & Sign In" if self._is_first_run else "Sign In")
            self.lbl_error.setText(msg)
            self.lbl_error.setVisible(True)

    def _open_database_settings(self):
        from .database_sync_dialog import DatabaseSyncDialog
        dlg = DatabaseSyncDialog(self)
        if not self._db_ready and hasattr(dlg, "sync_widget") and hasattr(dlg.sync_widget, "tabs"):
            if dlg.sync_widget.tabs.count() > 1:
                dlg.sync_widget.tabs.setCurrentIndex(1)
        dlg.connection_changed.connect(lambda _cfg: self._recheck_db_connection())
        dlg.exec()
        self._recheck_db_connection()

    def _recheck_db_connection(self):
        load_db_config()
        DatabaseManager.reset_instance()
        try:
            db = get_db_connection()
            self._is_first_run = not db.has_users()
            self._db_ready = True
            self.btn_login.setText("Create Administrator & Sign In" if self._is_first_run else "Sign In")
            self.lbl_error.setVisible(False)
        except Exception as e:
            self._db_ready = False
            self._is_first_run = False
            self.btn_login.setText("Sign In")
            if not is_db_configured():
                self.lbl_error.setText("Database is not configured. Click 'Database Settings...' below to connect to MySQL.")
            else:
                self.lbl_error.setText(f"Cannot reach database ({e}). Click 'Database Settings...' to verify connection.")
            self.lbl_error.setVisible(True)
