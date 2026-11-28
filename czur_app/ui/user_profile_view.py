"""
User Profile Workspace Page for OSM Scanner Studio.
Displays full user account profile, contact information, role hierarchy,
granted permissions matrix, and Change Password modal dialog.
"""

from typing import Optional, Dict, Any, List
from PyQt6.QtCore import Qt, QPoint, pyqtSignal
from PyQt6.QtGui import QFont, QColor, QCursor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTabWidget, QFrame, QGridLayout, QScrollArea,
    QSizePolicy, QMessageBox, QDialog
)

from services.auth_manager import auth_manager
from database.connection import get_db_connection
from czur_app.ui.icons import (
    get_svg_icon, SVG_USER_SHIELD, SVG_USER, SVG_SETTINGS,
    SVG_CHECK_CIRCLE, SVG_REFRESH, SVG_ALERT_TRIANGLE, SVG_SAVE,
    SVG_KEY, SVG_LOCK, SVG_EYE, SVG_EYE_OFF, SVG_CHECK
)


class PasswordFieldWithToggle(QWidget):
    """
    Standard password field with eye toggle to view / hide clear text.
    """
    def __init__(self, placeholder="Enter password...", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.txt = QLineEdit()
        self.txt.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt.setPlaceholderText(placeholder)
        self.txt.setFixedHeight(36)
        self.txt.setStyleSheet("""
            QLineEdit {
                background: #ffffff;
                border: 1.5px solid #cbd5e1;
                border-right: none;
                border-top-left-radius: 6px;
                border-bottom-left-radius: 6px;
                padding: 6px 12px;
                font-size: 13px;
                color: #0f172a;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)

        self.btn_eye = QPushButton()
        self.btn_eye.setFixedSize(38, 36)
        self.btn_eye.setIcon(get_svg_icon(SVG_EYE, "#64748b", 16))
        self.btn_eye.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_eye.setToolTip("Show / hide password")
        self.btn_eye.setStyleSheet("""
            QPushButton {
                background: #f8fafc;
                border: 1.5px solid #cbd5e1;
                border-left: none;
                border-top-right-radius: 6px;
                border-bottom-right-radius: 6px;
            }
            QPushButton:hover {
                background: #f1f5f9;
            }
        """)
        self.btn_eye.clicked.connect(self._toggle_echo)

        layout.addWidget(self.txt, 1)
        layout.addWidget(self.btn_eye)

    def _toggle_echo(self):
        if self.txt.echoMode() == QLineEdit.EchoMode.Password:
            self.txt.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_eye.setIcon(get_svg_icon(SVG_EYE_OFF, "#0f766e", 16))
        else:
            self.txt.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_eye.setIcon(get_svg_icon(SVG_EYE, "#64748b", 16))

    def text(self) -> str:
        return self.txt.text()

    def setText(self, text: str):
        self.txt.setText(text)

    def clear(self):
        self.txt.clear()
        self.txt.setEchoMode(QLineEdit.EchoMode.Password)
        self.btn_eye.setIcon(get_svg_icon(SVG_EYE, "#64748b", 16))


class ChangePasswordDialog(QDialog):
    """
    Modal dialog for changing user account password.
    Contains: Current Password, New Password, and Confirm Password with eye toggles.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle("Change Password")
        self.setFixedWidth(450)
        self.setStyleSheet("""
            QDialog {
                background-color: #ffffff;
                border-radius: 10px;
            }
        """)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        # 1. Header with Icon, Title and Subtitle
        header_layout = QHBoxLayout()
        header_layout.setSpacing(12)

        icon_frame = QFrame()
        icon_frame.setFixedSize(42, 42)
        icon_frame.setStyleSheet("""
            QFrame {
                background-color: #f0fdfa;
                border: 1px solid #ccfbf1;
                border-radius: 21px;
            }
        """)
        ifl = QVBoxLayout(icon_frame)
        ifl.setContentsMargins(0, 0, 0, 0)
        ifl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_ic = QLabel()
        lbl_ic.setPixmap(get_svg_icon(SVG_KEY, "#0f766e", 20).pixmap(20, 20))
        ifl.addWidget(lbl_ic)
        header_layout.addWidget(icon_frame)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        lbl_title = QLabel("Change Account Password")
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0f172a;")
        lbl_sub = QLabel("Enter your current password and choose a new password.")
        lbl_sub.setStyleSheet("font-size: 11.5px; color: #64748b;")
        title_box.addWidget(lbl_title)
        title_box.addWidget(lbl_sub)
        header_layout.addLayout(title_box, 1)

        layout.addLayout(header_layout)

        # Subtle separator
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        line.setStyleSheet("background-color: #e2e8f0; max-height: 1px;")
        layout.addWidget(line)

        # 2. Form fields
        form = QVBoxLayout()
        form.setSpacing(12)

        # Current password
        lbl_cur = QLabel("Current Password *")
        lbl_cur.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        form.addWidget(lbl_cur)
        self.field_current = PasswordFieldWithToggle("Enter current password...")
        form.addWidget(self.field_current)

        # New password
        lbl_new = QLabel("New Password *")
        lbl_new.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        form.addWidget(lbl_new)
        self.field_new = PasswordFieldWithToggle("Enter new password (min. 6 characters)...")
        form.addWidget(self.field_new)

        # Confirm password
        lbl_conf = QLabel("Confirm New Password *")
        lbl_conf.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        form.addWidget(lbl_conf)
        self.field_confirm = PasswordFieldWithToggle("Re-enter new password...")
        form.addWidget(self.field_confirm)

        layout.addLayout(form)

        # Feedback banner
        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setVisible(False)
        self.lbl_feedback.setWordWrap(True)
        layout.addWidget(self.lbl_feedback)

        # 3. Footer Action Buttons
        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addStretch(1)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setFixedSize(85, 34)
        self.btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background: #ffffff;
                border: 1.5px solid #cbd5e1;
                border-radius: 6px;
                color: #334155;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #f1f5f9;
            }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)

        self.btn_save = QPushButton(" Update Password")
        self.btn_save.setIcon(get_svg_icon(SVG_CHECK, "#ffffff", 14))
        self.btn_save.setFixedSize(145, 34)
        self.btn_save.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_save.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                border: none;
                border-radius: 6px;
                color: #ffffff;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
            QPushButton:pressed {
                background-color: #065f46;
            }
        """)
        self.btn_save.clicked.connect(self._handle_save)
        footer.addWidget(self.btn_save)

        layout.addLayout(footer)

    def _show_msg(self, msg: str, is_error: bool):
        color = "#e11d48" if is_error else "#059669"
        bg = "#fff1f2" if is_error else "#f0fdf4"
        border = "#fecdd3" if is_error else "#bbf7d0"
        self.lbl_feedback.setText(msg)
        self.lbl_feedback.setStyleSheet(f"""
            QLabel {{
                color: {color};
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 11.5px;
                font-weight: 600;
            }}
        """)
        self.lbl_feedback.setVisible(True)

    def _handle_save(self):
        cur_p = self.field_current.text().strip()
        new_p = self.field_new.text().strip()
        conf_p = self.field_confirm.text().strip()

        if not cur_p:
            self._show_msg("Please enter your current password.", is_error=True)
            return
        if not new_p:
            self._show_msg("Please enter a new password.", is_error=True)
            return
        if len(new_p) < 6:
            self._show_msg("New password must be at least 6 characters long.", is_error=True)
            return
        if new_p == cur_p:
            self._show_msg("New password cannot be the same as your current password.", is_error=True)
            return
        if new_p != conf_p:
            self._show_msg("New password and confirm password do not match.", is_error=True)
            return

        u = auth_manager.current_user or {}
        uid = u.get("Id")
        if not uid:
            self._show_msg("No active user session found.", is_error=True)
            return

        try:
            # Verify current password
            auth_ok, _, _ = auth_manager.login(u.get("Email") or u.get("Username"), cur_p)
            if not auth_ok:
                self._show_msg("Current password verification failed. Please try again.", is_error=True)
                return

            db = get_db_connection()
            ok = db.update_user(uid, {"Password": new_p})
            if ok:
                QMessageBox.information(self, "Success", "Your account password has been updated successfully!")
                self.accept()
            else:
                self._show_msg("Database update returned failure. Please check connection.", is_error=True)
        except Exception as e:
            self._show_msg(f"Failed to update password: {e}", is_error=True)


class UserProfilePageView(QWidget):
    """
    Dedicated standalone User Profile Workspace page.
    Matches Web OSM Profile.jsx styling with modern cards, role badges,
    contact grid, permission matrix, and Change Password modal trigger.
    """

    profile_updated = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("userProfilePage")
        self.db = get_db_connection()
        self._setup_ui()
        self.refresh_profile()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 12, 16, 14)
        main_layout.setSpacing(12)

        # 1. Top Header Bar
        top_bar = QFrame()
        top_bar.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 4px 10px;
            }
        """)
        tb_layout = QHBoxLayout(top_bar)
        tb_layout.setContentsMargins(8, 6, 8, 6)
        tb_layout.setSpacing(10)

        lbl_top = QLabel("User / <b>My Profile Workspace</b>")
        lbl_top.setStyleSheet("font-size: 13px; color: #475569;")
        tb_layout.addWidget(lbl_top)
        tb_layout.addStretch(1)

        self.btn_top_change_pw = QPushButton(" Change Password")
        self.btn_top_change_pw.setIcon(get_svg_icon(SVG_KEY, "#0f766e", 14))
        self.btn_top_change_pw.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_top_change_pw.setFixedHeight(30)
        self.btn_top_change_pw.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #0f766e;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
                border-color: #0f766e;
            }
        """)
        self.btn_top_change_pw.clicked.connect(self._open_change_password_dialog)
        tb_layout.addWidget(self.btn_top_change_pw)

        self.btn_refresh = QPushButton(" Refresh Profile")
        self.btn_refresh.setIcon(get_svg_icon(SVG_REFRESH, "#0f766e", 14))
        self.btn_refresh.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_refresh.setFixedHeight(30)
        self.btn_refresh.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #0f766e;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f0fdf4;
                border-color: #0f766e;
            }
        """)
        self.btn_refresh.clicked.connect(self.refresh_profile)
        tb_layout.addWidget(self.btn_refresh)

        main_layout.addWidget(top_bar)

        # 2. Hero Profile Card
        hero_card = QFrame()
        hero_card.setObjectName("heroCard")
        hero_card.setStyleSheet("""
            QFrame#heroCard {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 10px;
            }
        """)
        h_layout = QHBoxLayout(hero_card)
        h_layout.setContentsMargins(20, 16, 20, 16)
        h_layout.setSpacing(18)

        # Avatar Circle
        self.lbl_avatar = QLabel("SA")
        self.lbl_avatar.setFixedSize(60, 60)
        self.lbl_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_avatar.setStyleSheet("""
            QLabel {
                background-color: #0f766e;
                color: #ffffff;
                font-size: 20px;
                font-weight: 800;
                border-radius: 30px;
            }
        """)
        h_layout.addWidget(self.lbl_avatar)

        # User Primary Info
        u_info_box = QVBoxLayout()
        u_info_box.setSpacing(4)

        name_row = QHBoxLayout()
        name_row.setSpacing(10)
        self.lbl_name = QLabel("System Administrator")
        self.lbl_name.setStyleSheet("font-size: 18px; font-weight: 800; color: #0f172a;")
        name_row.addWidget(self.lbl_name)

        self.lbl_role_badge = QLabel("ADMIN")
        self.lbl_role_badge.setStyleSheet("""
            QLabel {
                background-color: #f0fdf4;
                color: #0f766e;
                border: 1px solid #ccfbf1;
                border-radius: 6px;
                font-size: 11px;
                font-weight: 700;
                padding: 2px 8px;
            }
        """)
        name_row.addWidget(self.lbl_role_badge)

        self.lbl_status_badge = QLabel("● Active")
        self.lbl_status_badge.setStyleSheet("""
            QLabel {
                background-color: #ecfdf5;
                color: #059669;
                border: 1px solid #a7f3d0;
                border-radius: 6px;
                font-size: 11px;
                font-weight: 700;
                padding: 2px 8px;
            }
        """)
        name_row.addWidget(self.lbl_status_badge)
        name_row.addStretch(1)
        u_info_box.addLayout(name_row)

        detail_row = QHBoxLayout()
        detail_row.setSpacing(18)
        self.lbl_email = QLabel("Email: admin@osm.com")
        self.lbl_email.setStyleSheet("font-size: 12px; color: #64748b; font-weight: 500;")
        detail_row.addWidget(self.lbl_email)

        self.lbl_phone = QLabel("Phone: Not set")
        self.lbl_phone.setStyleSheet("font-size: 12px; color: #64748b; font-weight: 500;")
        detail_row.addWidget(self.lbl_phone)

        self.lbl_hierarchy = QLabel("Hierarchy: Level 1")
        self.lbl_hierarchy.setStyleSheet("font-size: 12px; color: #64748b; font-weight: 500;")
        detail_row.addWidget(self.lbl_hierarchy)
        detail_row.addStretch(1)

        u_info_box.addLayout(detail_row)
        h_layout.addLayout(u_info_box, 1)

        # Action Button on Profile: Change Password
        self.btn_hero_change_pw = QPushButton(" Change Password")
        self.btn_hero_change_pw.setIcon(get_svg_icon(SVG_KEY, "#0f766e", 15))
        self.btn_hero_change_pw.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_hero_change_pw.setFixedHeight(36)
        self.btn_hero_change_pw.setStyleSheet("""
            QPushButton {
                background-color: #f0fdfa;
                color: #0f766e;
                border: 1.5px solid #0f766e;
                border-radius: 6px;
                padding: 6px 16px;
                font-size: 12.5px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #0f766e;
                color: #ffffff;
            }
        """)
        self.btn_hero_change_pw.clicked.connect(self._open_change_password_dialog)
        h_layout.addWidget(self.btn_hero_change_pw)

        main_layout.addWidget(hero_card)

        # 3. Main Tabs (Strictly Account Details & Granted Permissions — Security tab removed per request)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("profileTabs")
        self.tabs.setStyleSheet("""
            QTabWidget#profileTabs::pane {
                border: 1px solid #e2e8f0;
                background: #ffffff;
                border-radius: 8px;
            }
            QTabBar::tab {
                background: #f8fafc;
                color: #64748b;
                font-weight: 700;
                font-size: 12.5px;
                padding: 9px 20px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 4px;
                border: 1px solid #e2e8f0;
                border-bottom: none;
            }
            QTabBar::tab:selected {
                background: #0f766e;
                color: #ffffff;
                border-color: #0f766e;
            }
            QTabBar::tab:selected:hover {
                background: #0d655e;
                border-color: #0d655e;
            }
            QTabBar::tab:hover:!selected {
                background: #e2e8f0;
                color: #0f172a;
            }
        """)

        # Tab 1: Account Information & Details
        tab_overview = QWidget()
        self._setup_overview_tab(tab_overview)
        self.tabs.addTab(tab_overview, "Account Details")

        # Tab 2: Granted Permissions Matrix
        tab_perms = QWidget()
        self._setup_permissions_tab(tab_perms)
        self.tabs.addTab(tab_perms, "Granted Permissions")

        main_layout.addWidget(self.tabs, 1)

    # -------------------------------------------------------------
    # Tab 1: Account Details
    # -------------------------------------------------------------
    def _setup_overview_tab(self, tab: QWidget):
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # Card container
        grid_card = QFrame()
        grid_card.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 12px;
            }
        """)
        grid = QGridLayout(grid_card)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(14)

        # Row 1: Name & Username
        grid.addWidget(self._create_field_box("FULL NAME", "val_name", "System Administrator"), 0, 0)
        grid.addWidget(self._create_field_box("USERNAME / LOGIN ID", "val_username", "admin"), 0, 1)

        # Row 2: Email & Phone
        grid.addWidget(self._create_field_box("EMAIL ADDRESS", "val_email", "admin@osm.com"), 1, 0)
        grid.addWidget(self._create_field_box("PHONE NUMBER", "val_phone", "Not configured"), 1, 1)

        # Row 3: Role & Hierarchy
        grid.addWidget(self._create_field_box("SYSTEM ROLE", "val_role", "Admin"), 2, 0)
        grid.addWidget(self._create_field_box("SECURITY HIERARCHY LEVEL", "val_hierarchy", "Level 1 (Top Level)"), 2, 1)

        # Row 4: Institution & Account Status
        grid.addWidget(self._create_field_box("INSTITUTION / EVALUATION CENTRE ID", "val_college", "Central Center"), 3, 0)
        grid.addWidget(self._create_field_box("ACCOUNT STATUS", "val_status", "Active"), 3, 1)

        layout.addWidget(grid_card)
        layout.addStretch(1)

    def _create_field_box(self, label_text: str, attr_name: str, default_val: str) -> QFrame:
        box = QFrame()
        box.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 6px;
                padding: 8px 12px;
            }
        """)
        vbox = QVBoxLayout(box)
        vbox.setContentsMargins(4, 4, 4, 4)
        vbox.setSpacing(4)

        lbl_caption = QLabel(label_text)
        lbl_caption.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #475569; letter-spacing: 0.5px;")
        vbox.addWidget(lbl_caption)

        lbl_val = QLabel(default_val)
        lbl_val.setStyleSheet("font-size: 13px; font-weight: 600; color: #0f172a;")
        vbox.addWidget(lbl_val)

        setattr(self, attr_name, lbl_val)
        return box

    # -------------------------------------------------------------
    # Tab 2: Granted Permissions Matrix
    # -------------------------------------------------------------
    def _setup_permissions_tab(self, tab: QWidget):
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        lbl_desc = QLabel("Granted System & Operational Permissions (Discovered from Active Role Hierarchy):")
        lbl_desc.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        layout.addWidget(lbl_desc)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.perms_container = QWidget()
        self.perms_layout = QVBoxLayout(self.perms_container)
        self.perms_layout.setContentsMargins(4, 4, 4, 4)
        self.perms_layout.setSpacing(8)

        scroll.setWidget(self.perms_container)
        layout.addWidget(scroll, 1)

    def _open_change_password_dialog(self):
        """Opens the modal dialog for changing user account password."""
        dlg = ChangePasswordDialog(parent=self)
        dlg.exec()

    def refresh_profile(self):
        """Loads and updates active user details and permission pills."""
        u = auth_manager.current_user or {}
        name = u.get("Name", "System Administrator")
        email = u.get("Email", "admin@osm.com")
        phone = u.get("Phone", "Not provided")
        username = u.get("Username", "admin")
        role = u.get("RoleName", "Admin")
        hier = str(u.get("HierarchyLevel", 1))
        college = str(u.get("CollegeId", "Main Evaluation Centre"))
        active = u.get("IsActive", True)

        # Initials for avatar
        parts = name.split()
        initials = "".join(p[0].upper() for p in parts[:2]) if parts else "U"
        self.lbl_avatar.setText(initials)

        self.lbl_name.setText(name)
        self.lbl_role_badge.setText(role.upper())
        self.lbl_email.setText(f"Email: {email}")
        self.lbl_phone.setText(f"Phone: {phone}")
        self.lbl_hierarchy.setText(f"Hierarchy: Level {hier}")

        self.val_name.setText(name)
        self.val_username.setText(username)
        self.val_email.setText(email)
        self.val_phone.setText(phone)
        self.val_role.setText(role)
        self.val_hierarchy.setText(f"Level {hier} (Administrative)")
        self.val_college.setText(college)
        self.val_status.setText("Active (Authorized)" if active else "Disabled")

        # Refresh Permissions Tab
        while self.perms_layout.count() > 0:
            item = self.perms_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        perms = sorted(list(auth_manager.get_permissions() or []))
        if not perms:
            # Fallback default permissions for display
            perms = [
                "MANAGE_SETTINGS", "READ_ROLE", "CREATE_ROLE", "UPDATE_ROLE",
                "READ_USER", "CREATE_USER", "UPDATE_USER", "AUDIT_LOGS",
                "PRINT_BOOKLET", "RUN_OCR", "EXPORT_PDF", "DATABASE_SYNC"
            ]

        # Permission badges grid
        perms_card = QFrame()
        perms_card.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 12px;
            }
        """)
        p_grid = QGridLayout(perms_card)
        p_grid.setHorizontalSpacing(10)
        p_grid.setVerticalSpacing(8)

        for idx, perm in enumerate(perms):
            p_box = QFrame()
            p_box.setStyleSheet("""
                QFrame {
                    background-color: #f8fafc;
                    border: 1px solid #e2e8f0;
                    border-radius: 6px;
                    padding: 6px 10px;
                }
            """)
            pb_lay = QHBoxLayout(p_box)
            pb_lay.setContentsMargins(6, 4, 6, 4)
            pb_lay.setSpacing(6)

            icon_lbl = QLabel()
            icon_lbl.setPixmap(get_svg_icon(SVG_CHECK_CIRCLE, "#0f766e", 14).pixmap(14, 14))
            pb_lay.addWidget(icon_lbl)

            perm_name = QLabel(perm)
            perm_name.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #1e293b;")
            pb_lay.addWidget(perm_name)
            pb_lay.addStretch(1)

            r = idx // 3
            c = idx % 3
            p_grid.addWidget(p_box, r, c)

        self.perms_layout.addWidget(perms_card)
        self.perms_layout.addStretch(1)


# Backward compatibility alias
UserProfileWidget = UserProfilePageView
