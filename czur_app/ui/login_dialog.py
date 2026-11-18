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
from database.connection import get_db_connection
from ..app_icon import get_app_icon
from ..theme import theme_manager

SVG_EYE_ON = """<svg viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
  <circle cx="12" cy="12" r="3"></circle>
</svg>"""

SVG_EYE_OFF = """<svg viewBox="0 0 24 24" fill="none" stroke="#0284c7" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
  <line x1="1" y1="1" x2="23" y2="23"></line>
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
        self.setWindowTitle("Sign In - OSM Scanner Studio")
        self.setWindowIcon(get_app_icon())
        self.setFixedSize(480, 580)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowCloseButtonHint)

        self.settings = QSettings("OSMScannerStudio", "Auth")
        self._is_first_run = False
        try:
            db = get_db_connection()
            self._is_first_run = not db.has_users()
        except Exception:
            self._is_first_run = False

        self._setup_ui()
        self._load_remembered_credentials()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(14)

        # Container Card with Subtle Shadow
        card = QFrame()
        card.setObjectName("cardFrame")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 24, 24, 24)
        card_layout.setSpacing(16)

        # Branding Header
        header_box = QVBoxLayout()
        header_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_box.setSpacing(4)

        icon_lbl = QLabel("🛡️")
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("font-size: 40px; margin-bottom: 2px;")
        header_box.addWidget(icon_lbl)

        title_lbl = QLabel("<b>OSM</b> Scanner Studio")
        title_lbl.setObjectName("brandTitle")
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet("font-size: 22px; font-weight: 800; letter-spacing: 0.5px;")
        header_box.addWidget(title_lbl)

        subtitle_lbl = QLabel("Examination Digitization & Verification Suite")
        subtitle_lbl.setObjectName("subtleLabel")
        subtitle_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle_lbl.setStyleSheet("font-size: 12px; color: #94a3b8;")
        header_box.addWidget(subtitle_lbl)

        card_layout.addLayout(header_box)
        card_layout.addSpacing(6)

        if self._is_first_run:
            first_run_box = QVBoxLayout()
            first_run_box.setSpacing(4)
            fr_lbl = QLabel("👑 <b>First-Run Setup: Initial Administrator</b>")
            fr_lbl.setStyleSheet("font-size: 12px; color: #38bdf8; font-weight: bold; background: rgba(56, 189, 248, 0.12); padding: 6px 10px; border-radius: 6px;")
            fr_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            first_run_box.addWidget(fr_lbl)
            card_layout.addLayout(first_run_box)

        # Input Form
        form_layout = QVBoxLayout()
        form_layout.setSpacing(10)

        # Email / Username
        lbl_user = QLabel("Administrator Email:" if self._is_first_run else "Email or Username:")
        lbl_user.setStyleSheet("font-weight: 600; font-size: 12px;")
        form_layout.addWidget(lbl_user)

        self.txt_username = QLineEdit()
        self.txt_username.setPlaceholderText("e.g. admin@institution.edu" if self._is_first_run else "e.g. your_email@domain.com")
        self.txt_username.setMinimumHeight(38)
        form_layout.addWidget(self.txt_username)

        # Password
        lbl_pass = QLabel("Administrator Password (min 8 chars):" if self._is_first_run else "Password:")
        lbl_pass.setStyleSheet("font-weight: 600; font-size: 12px;")
        form_layout.addWidget(lbl_pass)

        self.txt_password = QLineEdit()
        self.txt_password.setPlaceholderText("Enter a strong password..." if self._is_first_run else "Enter your password...")
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_password.setMinimumHeight(38)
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
        self.chk_remember.setStyleSheet("font-size: 12px;")
        card_layout.addWidget(self.chk_remember)

        # Error Message Banner
        self.lbl_error = QLabel("")
        self.lbl_error.setStyleSheet("color: #ef4444; font-size: 12px; font-weight: bold; padding: 4px;")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_error.setVisible(False)
        card_layout.addWidget(self.lbl_error)

        # Login / Setup Action Button
        btn_text = "🛡️ Create Administrator & Sign In" if self._is_first_run else "🚀 Sign In to Studio"
        self.btn_login = QPushButton(btn_text)
        self.btn_login.setObjectName("primaryButton")
        self.btn_login.setFixedHeight(42)
        self.btn_login.setStyleSheet("font-size: 14px; font-weight: bold; border-radius: 6px;")
        self.btn_login.clicked.connect(self._do_login)
        card_layout.addWidget(self.btn_login)

        main_layout.addWidget(card)

    def _toggle_password_echo(self):
        if self.txt_password.echoMode() == QLineEdit.EchoMode.Password:
            self.txt_password.setEchoMode(QLineEdit.EchoMode.Normal)
            self.eye_action.setIcon(_make_svg_icon(SVG_EYE_OFF, 18))
        else:
            self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
            self.eye_action.setIcon(_make_svg_icon(SVG_EYE_ON, 18))

    def _toggle_theme(self):
        theme_manager.toggle_theme()
        self.btn_theme_toggle.setText("☀️ Light" if theme_manager.is_dark else "🌙 Dark")

    def _load_remembered_credentials(self):
        remember = self.settings.value("remember", False, type=bool)
        if remember and not self._is_first_run:
            saved_user = self.settings.value("username", "", type=str)
            self.txt_username.setText(saved_user)
            self.chk_remember.setChecked(True)
            if saved_user:
                self.txt_password.setFocus()

    def _do_login(self):
        username = self.txt_username.text().strip()
        password = self.txt_password.text()

        self.btn_login.setEnabled(False)
        self.btn_login.setText("⏳ Processing...")
        self.lbl_error.setVisible(False)

        # Handle first-run administrator account initialization
        if self._is_first_run:
            if not username or not password:
                self.btn_login.setEnabled(True)
                self.btn_login.setText("🛡️ Create Administrator & Sign In")
                self.lbl_error.setText("✖ Please provide an administrator email and password.")
                self.lbl_error.setVisible(True)
                return
            if len(password) < 8:
                self.btn_login.setEnabled(True)
                self.btn_login.setText("🛡️ Create Administrator & Sign In")
                self.lbl_error.setText("✖ Administrator password must be at least 8 characters.")
                self.lbl_error.setVisible(True)
                return
            try:
                db = get_db_connection()
                db.create_initial_admin(name="System Administrator", email=username, password=password)
                self._is_first_run = False
            except Exception as e:
                self.btn_login.setEnabled(True)
                self.btn_login.setText("🛡️ Create Administrator & Sign In")
                self.lbl_error.setText(f"✖ Setup error: {e}")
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
            self.btn_login.setText("🛡️ Create Administrator & Sign In" if self._is_first_run else "🚀 Sign In to Studio")
            self.lbl_error.setText(f"✖ {msg}")
            self.lbl_error.setVisible(True)
