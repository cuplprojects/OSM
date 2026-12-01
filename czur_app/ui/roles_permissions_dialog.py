"""
OSM Scanner Studio - Dynamic Role Management & Module-Wise Permissions Interface
Replicates the modern OSM web portal design with expandable module permissions,
dynamic database-driven permission discovery, role creation/editing modals, and user access management.
"""

from typing import Dict, Any, List, Optional, Set, Tuple
from PyQt6.QtCore import Qt, pyqtSignal, QByteArray, QSize
from PyQt6.QtGui import QColor, QFont, QIcon, QCursor, QPixmap, QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTabWidget, QWidget, QGroupBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QCheckBox, QComboBox, QMessageBox,
    QFormLayout, QFrame, QScrollArea, QRadioButton, QButtonGroup, QGridLayout
)

from database.connection import get_db_connection
from services.auth_manager import auth_manager
from services.table_service import TableService
from .database_sync_dialog import DatabaseSyncWidget
from czur_app.ui.table_pagination import PaginatedTableContainer
from czur_app.theme import _CHECKBOX_CHECKED, _CHECKBOX_INDETERMINATE, _RADIO_CHECKED
from czur_app.ui.icons import (
    get_svg_icon, enable_adaptive_tab_icons, SVG_USER_SHIELD, SVG_REFRESH, SVG_DATABASE, SVG_PLUS, SVG_SAVE, SVG_CHECK
)

SVG_EDIT_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#059669" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <path d="M17 3a2.828 2.828 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3z"></path>
</svg>"""

SVG_DELETE_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#e11d48" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <path d="M3 6h18"></path>
  <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"></path>
  <path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
  <line x1="10" y1="11" x2="10" y2="17"></line>
  <line x1="14" y1="11" x2="14" y2="17"></line>
</svg>"""

SVG_DELETE_DISABLED_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#cbd5e1" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <path d="M3 6h18"></path>
  <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"></path>
  <path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
  <line x1="10" y1="11" x2="10" y2="17"></line>
  <line x1="14" y1="11" x2="14" y2="17"></line>
</svg>"""

SVG_CLOSE_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
  <line x1="18" y1="6" x2="6" y2="18"></line>
  <line x1="6" y1="6" x2="18" y2="18"></line>
</svg>"""

SVG_CHEVRON_RIGHT = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
  <polyline points="9 18 15 12 9 6"></polyline>
</svg>"""

SVG_CHEVRON_DOWN = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
  <polyline points="6 9 12 15 18 9"></polyline>
</svg>"""


def get_svg_icon(svg_str: str, color: Any = "#0f766e", size: int = 16) -> QIcon:
    if isinstance(color, int):
        size = color
        color = "#0f766e"
    formatted_svg = svg_str.replace("currentColor", color) if "currentColor" in svg_str else svg_str
    renderer = QSvgRenderer(QByteArray(formatted_svg.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


# =============================================================================
# Collapsible Dynamic Module Permission Item Widget
# =============================================================================
class ModulePermissionWidget(QWidget):
    """
    Renders an expandable module item with:
    [▶ / ▼] [☐] Module Name                            [count pill]
       ├── [☐] Action Name (PERMISSION_CODE)
       └── [☐] Action Name (PERMISSION_CODE)
    """
    permission_toggled = pyqtSignal()

    def __init__(self, module_name: str, permissions: List[Tuple[str, str]], parent=None):
        super().__init__(parent)
        self.module_name = module_name
        self.permissions = permissions
        self.is_expanded = False
        self.child_checkboxes: Dict[str, QCheckBox] = {}

        self._setup_ui()

    def _setup_ui(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 2, 0, 4)
        self.main_layout.setSpacing(3)

        # Header Row Container
        self.header_card = QFrame()
        self.header_card.setObjectName("moduleHeaderCard")
        self.header_card.setStyleSheet("""
            #moduleHeaderCard {
                background-color: #f8fafc;
                border: 1px solid #e2e8f0;
                border-radius: 6px;
                padding: 2px 6px;
            }
        """)

        header_layout = QHBoxLayout(self.header_card)
        header_layout.setContentsMargins(10, 6, 8, 6)
        header_layout.setSpacing(8)

        # 1. Parent Module Checkbox (Left side)
        display_name = self.module_name.replace("&", "&&")
        self.chk_module = QCheckBox(display_name)
        self.chk_module.setStyleSheet(f"""
            QCheckBox {{
                font-weight: 700;
                font-size: 13px;
                color: #0f172a;
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 17px;
                height: 17px;
                border-radius: 4px;
                border: 1.5px solid #94a3b8;
                background: #ffffff;
            }}
            QCheckBox::indicator:hover {{
                border-color: #0f766e;
            }}
            QCheckBox::indicator:checked {{
                background-color: #0f766e;
                border-color: #0f766e;
                image: url("{_CHECKBOX_CHECKED}");
            }}
            QCheckBox::indicator:indeterminate {{
                background-color: #0f766e;
                border-color: #0f766e;
                image: url("{_CHECKBOX_INDETERMINATE}");
            }}
        """)
        self.chk_module.clicked.connect(self._on_parent_checkbox_clicked)
        header_layout.addWidget(self.chk_module, 1)

        # 2. Count Badge (Clean static badge display)
        self.lbl_count = QLabel(f"{len(self.permissions)}")
        self.lbl_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_count.setStyleSheet("""
            QLabel {
                background-color: #e2e8f0;
                color: #475569;
                font-size: 11px;
                font-weight: 700;
                padding: 2px 8px;
                border: none;
                border-radius: 8px;
                min-width: 20px;
            }
        """)
        header_layout.addWidget(self.lbl_count)

        # 3. Expand Chevron Button (Borderless icon only to expand/collapse)
        self.btn_expand = QPushButton()
        self.btn_expand.setIcon(get_svg_icon(SVG_CHEVRON_RIGHT, "#0f766e", 14))
        self.btn_expand.setIconSize(QSize(14, 14))
        self.btn_expand.setFixedSize(24, 24)
        self.btn_expand.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_expand.setToolTip("Click to expand/collapse permissions")
        self.btn_expand.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                padding: 0px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #f0fdf4;
            }
        """)
        self.btn_expand.clicked.connect(self.toggle_expand)
        header_layout.addWidget(self.btn_expand)

        self.main_layout.addWidget(self.header_card)

        # Children Container (Vertical list where every permission gets its own full row)
        self.children_container = QFrame()
        self.children_container.setObjectName("childrenContainer")
        self.children_container.setStyleSheet("""
            #childrenContainer {
                background-color: #f8fafc;
                border: 1px solid #e2e8f0;
                border-left: 3px solid #0f766e;
                border-radius: 6px;
                padding: 4px;
                margin-left: 12px;
                margin-right: 2px;
                margin-top: 2px;
            }
        """)
        self.children_layout = QVBoxLayout(self.children_container)
        self.children_layout.setContentsMargins(8, 6, 8, 6)
        self.children_layout.setSpacing(4)

        for code, desc in self.permissions:
            item_card = QFrame()
            item_card.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            item_card.setStyleSheet("""
                QFrame {
                    background: transparent;
                    border: none;
                    border-radius: 4px;
                    padding: 2px 4px;
                }
                QFrame:hover {
                    background-color: #f0fdf4;
                }
            """)
            item_layout = QHBoxLayout(item_card)
            item_layout.setContentsMargins(6, 4, 6, 4)
            item_layout.setSpacing(8)

            chk_child = QCheckBox()
            chk_child.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            chk_child.setStyleSheet(f"""
                QCheckBox {{
                    spacing: 0px;
                }}
                QCheckBox::indicator {{
                    width: 15px;
                    height: 15px;
                    border-radius: 3px;
                    border: 1.2px solid #cbd5e1;
                    background: #ffffff;
                }}
                QCheckBox::indicator:hover {{
                    border-color: #0f766e;
                }}
                QCheckBox::indicator:checked {{
                    background-color: #0f766e;
                    border-color: #0f766e;
                    image: url("{_CHECKBOX_CHECKED}");
                }}
            """)
            chk_child.clicked.connect(self._on_child_checkbox_clicked)
            self.child_checkboxes[code] = chk_child
            item_layout.addWidget(chk_child)

            lbl_child = QLabel(f"<span style='font-size: 12px; font-weight: 600; color: #1e293b;'>{desc}</span> <span style='color: #64748b; font-size: 11px;'>({code})</span>")
            lbl_child.setTextFormat(Qt.TextFormat.RichText)
            lbl_child.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            item_layout.addWidget(lbl_child, 1)

            # Clicking anywhere on the row toggles the checkbox
            item_card.mousePressEvent = lambda ev, c=chk_child: (c.toggle(), self._on_child_checkbox_clicked())

            self.children_layout.addWidget(item_card)

        self.children_container.setVisible(False)
        self.main_layout.addWidget(self.children_container)

    def toggle_expand(self, *args):
        self.is_expanded = not self.is_expanded
        self._apply_expansion_state()

    def set_expanded(self, expand: bool):
        self.is_expanded = expand
        self._apply_expansion_state()

    def _apply_expansion_state(self):
        self.children_container.setVisible(self.is_expanded)
        self.btn_expand.setIcon(get_svg_icon(SVG_CHEVRON_DOWN if self.is_expanded else SVG_CHEVRON_RIGHT, "#0f766e", 14))
        if self.is_expanded:
            self.header_card.setStyleSheet("""
                #moduleHeaderCard {
                    background-color: #f0fdfa;
                    border: 1px solid #ccfbf1;
                    border-radius: 6px;
                    padding: 2px 6px;
                }
            """)
        else:
            self.header_card.setStyleSheet("""
                #moduleHeaderCard {
                    background-color: #f8fafc;
                    border: 1px solid #e2e8f0;
                    border-radius: 6px;
                    padding: 2px 6px;
                }
                #moduleHeaderCard:hover {
                    background-color: #f1f5f9;
                    border-color: #cbd5e1;
                }
            """)

    def _on_parent_checkbox_clicked(self, checked: bool):
        for chk in self.child_checkboxes.values():
            chk.setChecked(checked)
        self._update_badge()
        self.permission_toggled.emit()

    def _on_child_checkbox_clicked(self):
        total = len(self.child_checkboxes)
        checked_count = sum(1 for chk in self.child_checkboxes.values() if chk.isChecked())
        if checked_count == total and total > 0:
            self.chk_module.setCheckState(Qt.CheckState.Checked)
        elif checked_count == 0:
            self.chk_module.setCheckState(Qt.CheckState.Unchecked)
        else:
            self.chk_module.setCheckState(Qt.CheckState.PartiallyChecked)
        self._update_badge()
        self.permission_toggled.emit()

    def _update_badge(self):
        total = len(self.child_checkboxes)
        checked_count = sum(1 for chk in self.child_checkboxes.values() if chk.isChecked())
        if checked_count == total and total > 0:
            self.lbl_count.setText(f"{checked_count}/{total}")
            self.lbl_count.setStyleSheet("""
                QLabel {
                    background-color: #dcfce7;
                    color: #15803d;
                    font-size: 11px;
                    font-weight: 700;
                    padding: 2px 8px;
                    border: none;
                    border-radius: 8px;
                    min-width: 24px;
                }
            """)
        elif checked_count > 0:
            self.lbl_count.setText(f"{checked_count}/{total}")
            self.lbl_count.setStyleSheet("""
                QLabel {
                    background-color: #f0fdf4;
                    color: #0f766e;
                    font-size: 11px;
                    font-weight: 700;
                    padding: 2px 8px;
                    border: 1px solid #bbf7d0;
                    border-radius: 8px;
                    min-width: 24px;
                }
            """)
        else:
            self.lbl_count.setText(f"{total}")
            self.lbl_count.setStyleSheet("""
                QLabel {
                    background-color: #e2e8f0;
                    color: #475569;
                    font-size: 11px;
                    font-weight: 700;
                    padding: 2px 8px;
                    border: none;
                    border-radius: 8px;
                    min-width: 24px;
                }
            """)

    def set_permissions_state(self, active_perms: Set[str], locked_all: bool = False):
        total = len(self.child_checkboxes)
        checked_count = 0
        for code, chk in self.child_checkboxes.items():
            chk.blockSignals(True)
            is_active = locked_all or (code in active_perms)
            chk.setChecked(is_active)
            chk.setEnabled(not locked_all)
            if is_active:
                checked_count += 1
            chk.blockSignals(False)

        self.chk_module.blockSignals(True)
        self.chk_module.setEnabled(not locked_all)
        if checked_count == total and total > 0:
            self.chk_module.setCheckState(Qt.CheckState.Checked)
        elif checked_count == 0:
            self.chk_module.setCheckState(Qt.CheckState.Unchecked)
        else:
            self.chk_module.setCheckState(Qt.CheckState.PartiallyChecked)
        self.chk_module.blockSignals(False)
        self._update_badge()

    def set_all_selected(self, select: bool):
        self.chk_module.blockSignals(True)
        self.chk_module.setChecked(select)
        self.chk_module.blockSignals(False)
        for chk in self.child_checkboxes.values():
            chk.blockSignals(True)
            chk.setChecked(select)
            chk.blockSignals(False)
        self._update_badge()
        self.permission_toggled.emit()

    def get_selected_permissions(self) -> List[str]:
        return [code for code, chk in self.child_checkboxes.items() if chk.isChecked()]


# =============================================================================
# Inline Expandable Accordion Panel for Add / Edit Role
# =============================================================================
class RoleAccordionWidget(QFrame):
    """
    Inline expandable accordion for creating or editing roles directly on the page.
    Shifts the roles table below when opened; collapses cleanly when closed.
    """
    role_saved = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = get_db_connection()
        self.role_data: Dict[str, Any] = {}
        self.is_edit = False
        self.module_widgets: List[ModulePermissionWidget] = []

        self._setup_ui()

    def _setup_ui(self):
        self.setObjectName("roleAccordionCard")
        self.setStyleSheet("""
            #roleAccordionCard {
                background-color: #ffffff;
                border: 1.5px solid #0f766e;
                border-radius: 8px;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 12, 16, 12)
        main_layout.setSpacing(10)

        # Header: Title + Subtitle + Close '✕' button
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 2)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)

        self.lbl_title = QLabel("Add New Role")
        self.lbl_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0f172a;")
        title_box.addWidget(self.lbl_title)

        self.lbl_sub = QLabel("Configure role identification, active status, and granular permissions")
        self.lbl_sub.setStyleSheet("font-size: 11.5px; color: #64748b;")
        title_box.addWidget(self.lbl_sub)
        header.addLayout(title_box)
        header.addStretch()

        main_layout.addLayout(header)

        # Row 1: Role Name (Left) + Status Radios (Right)
        row1 = QHBoxLayout()
        row1.setSpacing(16)

        # Role Name Box
        v_name = QVBoxLayout()
        v_name.setSpacing(4)
        lbl_rname = QLabel("ROLE NAME *")
        lbl_rname.setStyleSheet("font-weight: 800; font-size: 11px; color: #475569; letter-spacing: 0.5px;")
        v_name.addWidget(lbl_rname)

        self.txt_role_name = QLineEdit()
        self.txt_role_name.setPlaceholderText("e.g. Administrator, Senior Evaluator...")
        self.txt_role_name.setFixedHeight(34)
        self.txt_role_name.setStyleSheet("""
            QLineEdit {
                border: 1.5px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12.5px;
                background-color: #ffffff;
                color: #0f172a;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        v_name.addWidget(self.txt_role_name)
        row1.addLayout(v_name, 3)

        # Status Box
        v_status = QVBoxLayout()
        v_status.setSpacing(4)
        lbl_status = QLabel("STATUS *")
        lbl_status.setStyleSheet("font-weight: 800; font-size: 11px; color: #475569; letter-spacing: 0.5px;")
        v_status.addWidget(lbl_status)

        status_card = QFrame()
        status_card.setFixedHeight(34)
        status_card.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border: 1.5px solid #e2e8f0;
                border-radius: 6px;
            }
        """)
        status_layout = QHBoxLayout(status_card)
        status_layout.setContentsMargins(14, 0, 14, 0)
        status_layout.setSpacing(24)

        self.radio_enable = QRadioButton("Enable")
        self.radio_enable.setChecked(True)
        self.radio_enable.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.radio_enable.setStyleSheet(f"""
            QRadioButton {{
                font-weight: 600;
                font-size: 12.5px;
                color: #0f172a;
                spacing: 6px;
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 8px;
                border: 1.5px solid #94a3b8;
                background: #ffffff;
            }}
            QRadioButton::indicator:checked {{
                background: #0f766e;
                border-color: #0f766e;
                image: url("{_RADIO_CHECKED}");
            }}
        """)

        self.radio_disable = QRadioButton("Disable")
        self.radio_disable.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.radio_disable.setStyleSheet(f"""
            QRadioButton {{
                font-weight: 600;
                font-size: 12.5px;
                color: #0f172a;
                spacing: 6px;
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 8px;
                border: 1.5px solid #94a3b8;
                background: #ffffff;
            }}
            QRadioButton::indicator:checked {{
                background: #dc2626;
                border-color: #dc2626;
                image: url("{_RADIO_CHECKED}");
            }}
        """)

        self.status_group = QButtonGroup(self)
        self.status_group.addButton(self.radio_enable)
        self.status_group.addButton(self.radio_disable)

        status_layout.addWidget(self.radio_enable)
        status_layout.addWidget(self.radio_disable)
        status_layout.addStretch()
        v_status.addWidget(status_card)
        row1.addLayout(v_status, 2)

        main_layout.addLayout(row1)

        # Permissions Bar
        perms_header_row = QHBoxLayout()
        perms_header_row.setContentsMargins(0, 2, 0, 0)

        lbl_perms = QLabel("PERMISSIONS MATRIX")
        lbl_perms.setStyleSheet("font-weight: 800; font-size: 11px; color: #475569; letter-spacing: 0.5px;")
        perms_header_row.addWidget(lbl_perms)

        self.lbl_selected_summary = QLabel("(0 selected)")
        self.lbl_selected_summary.setStyleSheet("font-size: 11.5px; color: #0f766e; font-weight: 700; margin-left: 6px;")
        perms_header_row.addWidget(self.lbl_selected_summary)

        perms_header_row.addStretch()

        btn_select_all = QPushButton("Select All")
        btn_select_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_select_all.setStyleSheet("background: transparent; border: none; color: #0f766e; font-size: 11px; font-weight: 700;")
        btn_select_all.clicked.connect(lambda: self._set_all_selected(True))
        perms_header_row.addWidget(btn_select_all)

        perms_header_row.addWidget(QLabel("<span style='color:#cbd5e1;'>|</span>"))

        btn_deselect_all = QPushButton("Deselect All")
        btn_deselect_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_deselect_all.setStyleSheet("background: transparent; border: none; color: #64748b; font-size: 11px; font-weight: 700;")
        btn_deselect_all.clicked.connect(lambda: self._set_all_selected(False))
        perms_header_row.addWidget(btn_deselect_all)

        perms_header_row.addWidget(QLabel("<span style='color:#cbd5e1;'>|</span>"))

        btn_expand_all = QPushButton("Expand All")
        btn_expand_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_expand_all.setStyleSheet("background: transparent; border: none; color: #0f766e; font-size: 11px; font-weight: 700;")
        btn_expand_all.clicked.connect(lambda: self._set_all_expanded(True))
        perms_header_row.addWidget(btn_expand_all)

        perms_header_row.addWidget(QLabel("<span style='color:#cbd5e1;'>|</span>"))

        btn_collapse_all = QPushButton("Collapse All")
        btn_collapse_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_collapse_all.setStyleSheet("background: transparent; border: none; color: #64748b; font-size: 11px; font-weight: 700;")
        btn_collapse_all.clicked.connect(lambda: self._set_all_expanded(False))
        perms_header_row.addWidget(btn_collapse_all)

        main_layout.addLayout(perms_header_row)

        # Permissions Modules Container (Shows all modules directly without internal scroll)
        perms_frame = QFrame()
        perms_frame.setObjectName("permsFrame")
        perms_frame.setStyleSheet("""
            #permsFrame {
                background-color: #ffffff;
                border: 1.5px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        perms_layout = QVBoxLayout(perms_frame)
        perms_layout.setContentsMargins(8, 8, 8, 8)
        perms_layout.setSpacing(6)

        modules_data = self.db.get_modules_and_permissions()
        for mod_name, perms in modules_data.items():
            mod_widget = ModulePermissionWidget(mod_name, perms, parent=perms_frame)
            mod_widget.permission_toggled.connect(self._update_selected_summary)
            self.module_widgets.append(mod_widget)
            perms_layout.addWidget(mod_widget)

        main_layout.addWidget(perms_frame)

        # Footer Actions
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 2, 0, 0)
        footer.setSpacing(10)

        lbl_hint = QLabel("• Changes take effect immediately after saving.")
        lbl_hint.setStyleSheet("font-size: 11.5px; color: #64748b; font-style: italic;")
        footer.addWidget(lbl_hint)

        footer.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setFixedHeight(32)
        self.btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                color: #475569;
                font-weight: 600;
                font-size: 12px;
                padding: 4px 16px;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                border-color: #94a3b8;
                color: #0f172a;
            }
        """)
        self.btn_cancel.clicked.connect(self.close_accordion)
        footer.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("Save Role")
        self.btn_save.setIcon(get_svg_icon(SVG_SAVE, "#ffffff", 13))
        self.btn_save.setFixedHeight(32)
        self.btn_save.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_save.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                border: none;
                border-radius: 6px;
                color: #ffffff;
                font-weight: 700;
                font-size: 12px;
                padding: 4px 18px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
        """)
        self.btn_save.clicked.connect(self._save_role)
        footer.addWidget(self.btn_save)

        main_layout.addLayout(footer)

    def _update_selected_summary(self):
        total = sum(len(m.child_checkboxes) for m in self.module_widgets)
        selected = sum(len(m.get_selected_permissions()) for m in self.module_widgets)
        self.lbl_selected_summary.setText(f"({selected} of {total} selected)")

    def _set_all_expanded(self, expand: bool):
        for mod in self.module_widgets:
            mod.set_expanded(expand)

    def _set_all_selected(self, select: bool):
        for mod in self.module_widgets:
            mod.set_all_selected(select)
        self._update_selected_summary()

    def open_new_role(self):
        self.is_edit = False
        self.role_data = {}
        self.lbl_title.setText("Add New Role")
        self.lbl_sub.setText("Create a new system role and assign specific permissions")
        self.txt_role_name.clear()
        self.txt_role_name.setEnabled(True)
        self.radio_enable.setChecked(True)
        self.radio_enable.setEnabled(True)
        self.radio_disable.setEnabled(True)
        for mod in self.module_widgets:
            mod.set_permissions_state(set(), locked_all=False)
            mod.set_expanded(False)
        self._update_selected_summary()
        self.setVisible(True)

    def open_edit_role(self, role: Dict[str, Any]):
        self.is_edit = True
        self.role_data = role
        r_name = role.get("RoleName", "")
        self.lbl_title.setText(f"Edit Role: {r_name}")
        self.lbl_sub.setText(f"Modify role parameters and permissions for role #{role.get('RoleId', '')}")
        self.txt_role_name.setText(r_name)
        is_active = bool(role.get("IsActive", 1))
        self.radio_enable.setChecked(is_active)
        self.radio_disable.setChecked(not is_active)

        is_admin = r_name.lower() == "admin"
        self.txt_role_name.setEnabled(not is_admin)
        self.radio_disable.setEnabled(not is_admin)

        perms_raw = role.get("Permissions", [])
        active_perms = set(p.upper() for p in perms_raw)
        for mod in self.module_widgets:
            mod.set_permissions_state(active_perms, locked_all=is_admin)
            has_active = any(c in active_perms for c in mod.child_checkboxes)
            mod.set_expanded(has_active)

        self._update_selected_summary()
        self.setVisible(True)

    def close_accordion(self):
        self.setVisible(False)
        self.closed.emit()

    def _save_role(self):
        role_name = self.txt_role_name.text().strip()
        if not role_name:
            QMessageBox.warning(self, "Validation Error", "Role Name is required.")
            return

        is_active = 1 if self.radio_enable.isChecked() else 0

        selected_perms: List[str] = []
        for mod in self.module_widgets:
            selected_perms.extend(mod.get_selected_permissions())

        try:
            if self.is_edit:
                role_id = self.role_data["RoleId"]
                self.db.update_role(
                    role_id=role_id,
                    role_name=role_name,
                    is_active=is_active,
                    permissions=selected_perms
                )
                QMessageBox.information(self, "Success", f"Role '{role_name}' updated successfully ({len(selected_perms)} permissions).")
            else:
                self.db.create_role(
                    role_name=role_name,
                    description=f"{role_name} system role",
                    hierarchy_level=3,
                    permissions=selected_perms,
                    is_active=is_active
                )
                QMessageBox.information(self, "Success", f"New role '{role_name}' created successfully ({len(selected_perms)} permissions).")
            self.close_accordion()
            self.role_saved.emit()
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Failed to save role:\n{e}")


# =============================================================================
# Add / Edit Role Modal Dialog (Replicates Web OSM Portal RoleManagement Modal)
# =============================================================================
class RoleEditDialog(QDialog):
    """
    Role Creation / Edit Modal Dialog.
    Matches Web OSM Portal (RoleManagement.jsx / CreateRoleModal.jsx / EditRoleModal.jsx):
    - Clean Modal Header (Title + Subtitle + Close 'X' button)
    - Role Details (ID, Hierarchy Level, Status if Edit)
    - Role Name * field
    - Status * (Enable / Disable radio buttons)
    - Permissions Matrix (Select All, Deselect All, Expand/Collapse, Granular Checklists)
    - Footer with Cancel and Save / Update Role buttons
    """
    def __init__(self, role_data: Optional[Dict[str, Any]] = None, parent=None):
        super().__init__(parent)
        self.role_data = role_data or {}
        self.is_edit = bool(role_data and role_data.get("RoleId"))
        self.setWindowTitle("Edit Role" if self.is_edit else "Add New Role")
        self.setFixedSize(640, 720)
        self.setWindowFlags(
            Qt.WindowType.Dialog |
            Qt.WindowType.CustomizeWindowHint |
            Qt.WindowType.WindowTitleHint |
            Qt.WindowType.WindowCloseButtonHint
        )
        self.setStyleSheet("""
            QDialog {
                background-color: #ffffff;
                border-radius: 12px;
            }
        """)
        self.db = get_db_connection()
        self.module_widgets: List[ModulePermissionWidget] = []

        self._setup_ui()
        self._populate_data()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ---------------------------------------------------------
        # 1. Header Bar (Matching Web Modal Header)
        # ---------------------------------------------------------
        header_bar = QFrame()
        header_bar.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border-bottom: 1px solid #e2e8f0;
                padding: 4px 6px;
            }
        """)
        h_layout = QHBoxLayout(header_bar)
        h_layout.setContentsMargins(20, 14, 20, 14)
        h_layout.setSpacing(12)

        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        self.lbl_title = QLabel("Edit Role" if self.is_edit else "Add New Role")
        self.lbl_title.setStyleSheet("font-size: 17px; font-weight: 800; color: #0f172a;")
        title_box.addWidget(self.lbl_title)

        self.lbl_sub = QLabel("Configure role identification, active status, and granular permissions")
        self.lbl_sub.setStyleSheet("font-size: 11.5px; color: #64748b;")
        title_box.addWidget(self.lbl_sub)
        h_layout.addLayout(title_box, 1)

        main_layout.addWidget(header_bar)

        # ---------------------------------------------------------
        # 2. Form Body
        # ---------------------------------------------------------
        body_widget = QWidget()
        body_layout = QVBoxLayout(body_widget)
        body_layout.setContentsMargins(22, 16, 22, 16)
        body_layout.setSpacing(12)

        # Optional Edit Info Card (Matching Web EditRoleModal)
        if self.is_edit:
            info_frame = QFrame()
            info_frame.setStyleSheet("""
                QFrame {
                    background-color: #f8fafc;
                    border: 1px solid #e2e8f0;
                    border-radius: 6px;
                    padding: 4px 8px;
                }
            """)
            ifl = QHBoxLayout(info_frame)
            ifl.setContentsMargins(10, 6, 10, 6)
            ifl.setSpacing(20)

            role_id = self.role_data.get("RoleId", "—")
            h_level = self.role_data.get("HierarchyLevel", 3)
            is_act = bool(self.role_data.get("IsActive", 1))

            ifl.addWidget(QLabel(f"<span style='color:#64748b; font-size:11.5px;'>Role ID:</span> <b style='color:#0f172a;'>#{role_id}</b>"))
            ifl.addWidget(QLabel(f"<span style='color:#64748b; font-size:11.5px;'>Hierarchy Level:</span> <b style='color:#0f172a;'>Level {h_level}</b>"))
            status_html = "<span style='color:#059669; font-weight:700;'>Active</span>" if is_act else "<span style='color:#dc2626; font-weight:700;'>Disabled</span>"
            ifl.addWidget(QLabel(f"<span style='color:#64748b; font-size:11.5px;'>Status:</span> {status_html}"))
            ifl.addStretch(1)
            body_layout.addWidget(info_frame)

        # Role Name
        lbl_rname = QLabel("ROLE NAME *")
        lbl_rname.setStyleSheet("font-weight: 800; font-size: 11px; color: #475569; letter-spacing: 0.5px;")
        body_layout.addWidget(lbl_rname)

        self.txt_role_name = QLineEdit()
        self.txt_role_name.setPlaceholderText("e.g. Administrator, Coordinator, Examiner")
        self.txt_role_name.setFixedHeight(36)
        self.txt_role_name.setStyleSheet("""
            QLineEdit {
                border: 1.5px solid #cbd5e1;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 13px;
                background-color: #ffffff;
                color: #0f172a;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        body_layout.addWidget(self.txt_role_name)

        # Status Radios
        lbl_status = QLabel("STATUS *")
        lbl_status.setStyleSheet("font-weight: 800; font-size: 11px; color: #475569; letter-spacing: 0.5px;")
        body_layout.addWidget(lbl_status)

        status_card = QFrame()
        status_card.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border: 1.5px solid #e2e8f0;
                border-radius: 6px;
            }
        """)
        status_layout = QHBoxLayout(status_card)
        status_layout.setContentsMargins(14, 6, 14, 6)
        status_layout.setSpacing(28)

        self.radio_enable = QRadioButton("Enable")
        self.radio_enable.setChecked(True)
        self.radio_enable.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.radio_enable.setStyleSheet(f"""
            QRadioButton {{
                font-weight: 600;
                font-size: 12.5px;
                color: #0f172a;
                spacing: 6px;
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 8px;
                border: 1.5px solid #94a3b8;
                background: #ffffff;
            }}
            QRadioButton::indicator:checked {{
                background: #0f766e;
                border-color: #0f766e;
                image: url("{_RADIO_CHECKED}");
            }}
        """)

        self.radio_disable = QRadioButton("Disable")
        self.radio_disable.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.radio_disable.setStyleSheet(f"""
            QRadioButton {{
                font-weight: 600;
                font-size: 12.5px;
                color: #0f172a;
                spacing: 6px;
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 8px;
                border: 1.5px solid #94a3b8;
                background: #ffffff;
            }}
            QRadioButton::indicator:checked {{
                background: #dc2626;
                border-color: #dc2626;
                image: url("{_RADIO_CHECKED}");
            }}
        """)

        self.status_group = QButtonGroup(self)
        self.status_group.addButton(self.radio_enable)
        self.status_group.addButton(self.radio_disable)

        status_layout.addWidget(self.radio_enable)
        status_layout.addWidget(self.radio_disable)
        status_layout.addStretch()
        body_layout.addWidget(status_card)

        # Permissions Header & Quick Actions
        perms_header_row = QHBoxLayout()
        perms_header_row.setSpacing(6)

        lbl_perms = QLabel("PERMISSIONS *")
        lbl_perms.setStyleSheet("font-weight: 800; font-size: 11px; color: #475569; letter-spacing: 0.5px;")
        perms_header_row.addWidget(lbl_perms)

        self.lbl_selected_summary = QLabel("(0 selected)")
        self.lbl_selected_summary.setStyleSheet("font-size: 11.5px; color: #0f766e; font-weight: 700;")
        perms_header_row.addWidget(self.lbl_selected_summary)

        perms_header_row.addStretch()

        btn_select_all = QPushButton("Select All")
        btn_select_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_select_all.setStyleSheet("background: transparent; border: none; color: #0f766e; font-size: 11px; font-weight: 700;")
        btn_select_all.clicked.connect(lambda: self._set_all_selected(True))
        perms_header_row.addWidget(btn_select_all)

        perms_header_row.addWidget(QLabel("<span style='color:#cbd5e1;'>|</span>"))

        btn_deselect_all = QPushButton("Deselect All")
        btn_deselect_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_deselect_all.setStyleSheet("background: transparent; border: none; color: #64748b; font-size: 11px; font-weight: 700;")
        btn_deselect_all.clicked.connect(lambda: self._set_all_selected(False))
        perms_header_row.addWidget(btn_deselect_all)

        perms_header_row.addWidget(QLabel("<span style='color:#cbd5e1;'>|</span>"))

        btn_expand_all = QPushButton("Expand All")
        btn_expand_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_expand_all.setStyleSheet("background: transparent; border: none; color: #0f766e; font-size: 11px; font-weight: 700;")
        btn_expand_all.clicked.connect(lambda: self._set_all_expanded(True))
        perms_header_row.addWidget(btn_expand_all)

        perms_header_row.addWidget(QLabel("<span style='color:#cbd5e1;'>|</span>"))

        btn_collapse_all = QPushButton("Collapse All")
        btn_collapse_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_collapse_all.setStyleSheet("background: transparent; border: none; color: #64748b; font-size: 11px; font-weight: 700;")
        btn_collapse_all.clicked.connect(lambda: self._set_all_expanded(False))
        perms_header_row.addWidget(btn_collapse_all)

        body_layout.addLayout(perms_header_row)

        # Permissions Scroll Area Frame
        scroll_frame = QFrame()
        scroll_frame.setObjectName("permsScrollFrame")
        scroll_frame.setStyleSheet("""
            #permsScrollFrame {
                background-color: #ffffff;
                border: 1.5px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        scroll_layout = QVBoxLayout(scroll_frame)
        scroll_layout.setContentsMargins(6, 6, 6, 6)

        scroll_area = QScrollArea()
        scroll_area.setObjectName("permsScrollArea")
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setStyleSheet("""
            #permsScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                border: none;
                background: #f1f5f9;
                width: 8px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical {
                background: #cbd5e1;
                min-height: 20px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical:hover {
                background: #94a3b8;
            }
        """)

        container = QWidget()
        container.setObjectName("permsInnerContainer")
        container.setStyleSheet("#permsInnerContainer { background: transparent; }")
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(4, 4, 4, 4)
        container_layout.setSpacing(4)

        # Dynamically load modules and permissions from database
        modules_data = self.db.get_modules_and_permissions()
        for mod_name, perms in modules_data.items():
            mod_widget = ModulePermissionWidget(mod_name, perms, parent=container)
            mod_widget.permission_toggled.connect(self._update_selected_summary)
            self.module_widgets.append(mod_widget)
            container_layout.addWidget(mod_widget)

        container_layout.addStretch()
        scroll_area.setWidget(container)
        scroll_layout.addWidget(scroll_area)
        body_layout.addWidget(scroll_frame, 1)

        main_layout.addWidget(body_widget, 1)

        # ---------------------------------------------------------
        # 3. Footer Bar
        # ---------------------------------------------------------
        footer_bar = QFrame()
        footer_bar.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border-top: 1px solid #e2e8f0;
                padding: 4px 6px;
            }
        """)
        f_layout = QHBoxLayout(footer_bar)
        f_layout.setContentsMargins(20, 12, 20, 12)
        f_layout.setSpacing(12)
        f_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setFixedSize(95, 34)
        self.btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                border: 1.5px solid #cbd5e1;
                border-radius: 6px;
                color: #334155;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                border-color: #94a3b8;
            }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        f_layout.addWidget(self.btn_cancel)

        save_btn_text = "Update Role" if self.is_edit else "Create Role"
        self.btn_save = QPushButton(f" {save_btn_text}")
        self.btn_save.setIcon(get_svg_icon(SVG_CHECK, "#ffffff", 14))
        self.btn_save.setObjectName("primaryButton")
        self.btn_save.setFixedSize(125, 34)
        self.btn_save.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_save.clicked.connect(self._save_role)
        f_layout.addWidget(self.btn_save)

        main_layout.addWidget(footer_bar)

    def _set_all_expanded(self, expand: bool):
        for mod in self.module_widgets:
            mod.set_expanded(expand)

    def _set_all_selected(self, select: bool):
        for mod in self.module_widgets:
            mod.set_all_selected(select)
        self._update_selected_summary()

    def _update_selected_summary(self):
        total = sum(len(mod.get_selected_permissions()) for mod in self.module_widgets)
        if hasattr(self, "lbl_selected_summary"):
            self.lbl_selected_summary.setText(f"({total} selected)")

    def _populate_data(self):
        if not self.is_edit:
            self._update_selected_summary()
            return

        r_name = self.role_data.get("RoleName", "")
        self.txt_role_name.setText(r_name)
        is_active = bool(self.role_data.get("IsActive", 1))
        self.radio_enable.setChecked(is_active)
        self.radio_disable.setChecked(not is_active)

        is_admin = r_name.lower() == "admin"
        if is_admin:
            self.txt_role_name.setEnabled(False)
            self.radio_disable.setEnabled(False)

        perms_raw = self.role_data.get("Permissions", [])
        active_perms: Set[str] = set(p.upper() for p in perms_raw)

        for mod in self.module_widgets:
            mod.set_permissions_state(active_perms, locked_all=is_admin)

        self._update_selected_summary()

    def _save_role(self):
        role_name = self.txt_role_name.text().strip()
        if not role_name:
            QMessageBox.warning(self, "Validation Error", "Role Name is required.")
            return

        is_active = 1 if self.radio_enable.isChecked() else 0

        # Collect all selected permissions from all module widgets
        selected_perms: List[str] = []
        for mod in self.module_widgets:
            selected_perms.extend(mod.get_selected_permissions())

        if not selected_perms:
            QMessageBox.warning(self, "Validation Error", "At least one permission must be selected.")
            return

        try:
            if self.is_edit:
                role_id = self.role_data["RoleId"]
                self.db.update_role(
                    role_id=role_id,
                    role_name=role_name,
                    is_active=is_active,
                    permissions=selected_perms
                )
                QMessageBox.information(self, "Success", f"Role '{role_name}' updated successfully ({len(selected_perms)} permissions).")
            else:
                self.db.create_role(
                    role_name=role_name,
                    description=f"{role_name} system role",
                    hierarchy_level=3,
                    permissions=selected_perms,
                    is_active=is_active
                )
                QMessageBox.information(self, "Success", f"New role '{role_name}' created successfully ({len(selected_perms)} permissions).")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Failed to save role:\n{e}")


# =============================================================================
# Main Role Management Dialog (Replicates Image 2)
# =============================================================================
class RolesPermissionsWidget(QWidget):
    """
    Role Management Interface matching reference Image 2:
    - Top title & subtitle: 'Role Management'
    - Search bar & 'NEW ROLE' action button
    - Clean table with fixed column widths: ID (#1), NAME, STATUS (● ENABLE / ● DISABLE pill), ACTIONS (✏️, 🗑️)
    - Tab navigation for Roles Management & Users Directory
    """
    closed = pyqtSignal()
    cancelled = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = get_db_connection()
        self.all_roles: List[Dict[str, Any]] = []

        # Exact Web Table Services for Roles and Users
        self.service_roles = TableService(parent=self)
        self.service_roles.set_column_mappings({
            0: "RoleId", 1: "RoleName", 2: "IsActive"
        })
        self.service_roles.data_changed.connect(self._render_roles_table)

        self.service_users = TableService(parent=self)
        self.service_users.set_column_mappings({
            0: "Id", 1: "Name", 2: "Email", 3: "RoleName", 4: "IsActive"
        })
        self.service_users.data_changed.connect(self._render_users_table)

        self._setup_ui()
        self._load_roles()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 10, 14, 10)
        main_layout.setSpacing(8)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #e2e8f0;
                background: #ffffff;
                border-radius: 8px;
            }
            QTabBar::tab {
                background: #f1f5f9;
                color: #475569;
                font-weight: 700;
                font-size: 13px;
                padding: 8px 18px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background: #0f766e;
                color: #ffffff;
            }
            QTabBar::tab:selected:hover {
                background: #0d655e;
            }
            QTabBar::tab:hover:!selected {
                background: #e2e8f0;
                color: #0f172a;
            }
        """)

        # -------------------------------------------------------------
        # Tab 1: Role Management (Compact Single-Row Header)
        # -------------------------------------------------------------
        tab_roles = QWidget()
        r_layout = QVBoxLayout(tab_roles)
        r_layout.setContentsMargins(12, 10, 12, 10)
        r_layout.setSpacing(8)

        # Header Row: Compact Single Row
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 2)
        header_row.setSpacing(10)

        lbl_title = QLabel("Role Management")
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0f172a;")
        header_row.addWidget(lbl_title)

        lbl_sub = QLabel("— Manage system roles & access permissions")
        lbl_sub.setStyleSheet("font-size: 12px; color: #64748b;")
        header_row.addWidget(lbl_sub)

        header_row.addStretch()

        # Search Bar
        self.txt_search_roles = QLineEdit()
        self.txt_search_roles.setPlaceholderText("Search roles...")
        self.txt_search_roles.setFixedWidth(220)
        self.txt_search_roles.setFixedHeight(32)
        self.txt_search_roles.setStyleSheet("""
            QLineEdit {
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12.5px;
                background-color: #ffffff;
                color: #0f172a;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_roles.textChanged.connect(self.service_roles.set_search)
        header_row.addWidget(self.txt_search_roles)

        # NEW ROLE Button
        self.btn_new_role = QPushButton("+ NEW ROLE")
        self.btn_new_role.setIcon(get_svg_icon(SVG_PLUS, "#ffffff", 13))
        self.btn_new_role.setObjectName("primaryButton")
        self.btn_new_role.setFixedHeight(32)
        self.btn_new_role.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_new_role.clicked.connect(self._open_new_role_modal)
        header_row.addWidget(self.btn_new_role)

        r_layout.addLayout(header_row)

        # Retain hidden instance for backward compatibility
        self.role_accordion = RoleAccordionWidget(parent=tab_roles)
        self.role_accordion.setVisible(False)

        # Roles Table (Image 2) with fixed column widths for Status and Actions
        self.table_roles = QTableWidget()
        self.table_roles.setColumnCount(4)
        self.table_roles.setHorizontalHeaderLabels(["S.No.", "NAME", "STATUS", "ACTIONS"])
        self.table_roles.verticalHeader().setVisible(False)
        
        self.table_roles.setColumnWidth(0, 80)
        self.table_roles.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_roles.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_roles.setColumnWidth(2, 140)
        self.table_roles.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_roles.setColumnWidth(3, 120)
        self.table_roles.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        
        self.table_roles.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_roles.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_roles.verticalHeader().setDefaultSectionSize(48)
        self.table_roles.setShowGrid(False)
        self.table_roles.setStyleSheet("""
            QTableWidget {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
            QHeaderView::section {
                background-color: #f8fafc;
                color: #475569;
                font-weight: 800;
                font-size: 11px;
                letter-spacing: 0.5px;
                padding: 8px 14px;
                border: none;
                border-bottom: 1.5px solid #e2e8f0;
            }
            QTableWidget::item {
                padding: 0px 12px;
                color: #0f172a;
                font-size: 13px;
                border-bottom: 1px solid #f1f5f9;
            }
            QTableWidget::item:selected {
                background-color: #f0fdf4;
                color: #0f172a;
            }
        """)

        # Container with Top and Bottom Web-style Pagination
        self.container_roles = PaginatedTableContainer(self.table_roles, self.service_roles)
        r_layout.addWidget(self.container_roles)
        r_layout.addStretch(1)

        # Make Tab 1 cleanly scrollable on whole page level so when accordion expands, page scrolls naturally
        scroll_tab_roles = QScrollArea()
        scroll_tab_roles.setWidgetResizable(True)
        scroll_tab_roles.setFrameShape(QFrame.Shape.NoFrame)
        scroll_tab_roles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_tab_roles.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                border: none;
                background: #f1f5f9;
                width: 10px;
                border-radius: 5px;
            }
            QScrollBar::handle:vertical {
                background: #cbd5e1;
                min-height: 30px;
                border-radius: 5px;
            }
            QScrollBar::handle:vertical:hover {
                background: #0f766e;
            }
        """)
        scroll_tab_roles.setWidget(tab_roles)

        self.tabs.addTab(scroll_tab_roles, get_svg_icon(SVG_USER_SHIELD, "#0f766e", 16), "Role Management")

        # -------------------------------------------------------------
        # Tab 2: User Accounts Directory (Compact Single-Row Header)
        # -------------------------------------------------------------
        tab_users = QWidget()
        u_layout = QVBoxLayout(tab_users)
        u_layout.setContentsMargins(12, 10, 12, 10)
        u_layout.setSpacing(8)

        u_bar = QHBoxLayout()
        u_bar.setContentsMargins(0, 0, 0, 2)
        u_bar.setSpacing(10)

        lbl_u_title = QLabel("Users Directory")
        lbl_u_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0f172a;")
        u_bar.addWidget(lbl_u_title)

        lbl_u_sub = QLabel("— Manage user accounts & role assignments")
        lbl_u_sub.setStyleSheet("font-size: 12px; color: #64748b;")
        u_bar.addWidget(lbl_u_sub)

        u_bar.addStretch()

        self.txt_search_users = QLineEdit()
        self.txt_search_users.setPlaceholderText("Search users by name, email, role...")
        self.txt_search_users.setFixedWidth(240)
        self.txt_search_users.setFixedHeight(32)
        self.txt_search_users.setStyleSheet("""
            QLineEdit {
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12.5px;
                background-color: #ffffff;
                color: #0f172a;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_users.textChanged.connect(self.service_users.set_search)
        u_bar.addWidget(self.txt_search_users)

        btn_add_u = QPushButton("+ Add User")
        btn_add_u.setIcon(get_svg_icon(SVG_PLUS, "#ffffff", 13))
        btn_add_u.setFixedHeight(32)
        btn_add_u.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_add_u.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 700;
                font-size: 12px;
                padding: 4px 14px;
                border: none;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
        """)
        btn_add_u.clicked.connect(self._open_new_user_dialog)
        u_bar.addWidget(btn_add_u)

        btn_ref_u = QPushButton("Refresh")
        btn_ref_u.setIcon(get_svg_icon(SVG_REFRESH, "#0f766e", 13))
        btn_ref_u.setFixedHeight(32)
        btn_ref_u.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_ref_u.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #0f766e;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f0fdf4;
                border-color: #0f766e;
            }
        """)
        btn_ref_u.clicked.connect(self._load_users)
        u_bar.addWidget(btn_ref_u)

        u_layout.addLayout(u_bar)

        self.table_users = QTableWidget()
        self.table_users.setColumnCount(6)
        self.table_users.setHorizontalHeaderLabels(["S.No.", "NAME", "EMAIL", "ASSIGNED ROLE", "STATUS", "ACTIONS"])
        self.table_users.verticalHeader().setVisible(False)
        self.table_users.setColumnWidth(0, 70)
        self.table_users.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table_users.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_users.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table_users.setColumnWidth(3, 140)
        self.table_users.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table_users.setColumnWidth(4, 110)
        self.table_users.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.table_users.setColumnWidth(5, 100)
        self.table_users.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table_users.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_users.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_users.verticalHeader().setDefaultSectionSize(48)
        self.table_users.setShowGrid(False)
        self.table_users.setStyleSheet("""
            QTableWidget {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
            QHeaderView::section {
                background-color: #f8fafc;
                color: #475569;
                font-weight: 800;
                font-size: 11px;
                padding: 8px 14px;
                border: none;
                border-bottom: 1.5px solid #e2e8f0;
            }
            QTableWidget::item {
                padding: 0px 12px;
                color: #0f172a;
                font-size: 13px;
                border-bottom: 1px solid #f1f5f9;
            }
        """)

        # Container with Top and Bottom Web-style Pagination
        self.container_users = PaginatedTableContainer(self.table_users, self.service_users)
        u_layout.addWidget(self.container_users)
        u_layout.addStretch(1)

        self.tabs.addTab(tab_users, get_svg_icon(SVG_USER_SHIELD, "#0f766e", 16), "Users Directory")

        main_layout.addWidget(self.tabs, 1)

        enable_adaptive_tab_icons(self.tabs, {
            0: (SVG_USER_SHIELD, 16),
            1: (SVG_USER_SHIELD, 16)
        })

    def accept(self):
        self._on_close()

    def reject(self):
        self._on_close()

    def _on_close(self):
        self.closed.emit()
        self.cancelled.emit()
        p = self.window()
        if p and p != self and hasattr(p, "accept") and hasattr(p, "reject"):
            p.accept()
        elif p and hasattr(p, "osm_view"):
            prev = getattr(p.osm_view, "_previous_page", None) or getattr(p.osm_view, "tab_config", None)
            if prev:
                p.osm_view.switch_to_page(prev)
        p = self.window()
        if p and p != self and hasattr(p, "accept") and hasattr(p, "reject"):
            p.accept()
        elif p and hasattr(p, "osm_view"):
            prev = getattr(p.osm_view, "_previous_page", None) or getattr(p.osm_view, "tab_config", None)
            if prev:
                p.osm_view.switch_to_page(prev)

    # -------------------------------------------------------------
    # Role Management Logic
    # -------------------------------------------------------------
    def _on_db_connection_changed(self, new_cfg):
        self._load_roles()

    def _load_roles(self):
        self.all_roles = self.db.get_roles()
        self.service_roles.set_items(self.all_roles)
        self._load_users()

    def _render_roles_table(self):
        roles = self.service_roles.items
        self.table_roles.setRowCount(0)

        start_idx = (self.service_roles.page - 1) * self.service_roles.page_size + 1
        for i, r in enumerate(roles):
            row = self.table_roles.rowCount()
            self.table_roles.insertRow(row)

            # 1. S.No. Column
            r_id = r.get("RoleId")
            s_no = start_idx + i
            id_item = QTableWidgetItem(str(s_no))
            id_item.setData(Qt.ItemDataRole.UserRole, r_id)
            id_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            id_item.setForeground(QColor("#64748b"))
            self.table_roles.setItem(row, 0, id_item)

            # 2. NAME Column
            r_name = r.get("RoleName", "Role")
            name_item = QTableWidgetItem(r_name)
            name_font = QFont()
            name_font.setBold(True)
            name_item.setFont(name_font)
            self.table_roles.setItem(row, 1, name_item)

            # 3. STATUS Column (● ENABLE / ● DISABLE Pill)
            is_active = bool(r.get("IsActive", 1))
            status_container = QWidget()
            status_container.setStyleSheet("background: transparent;")
            s_layout = QHBoxLayout(status_container)
            s_layout.setContentsMargins(4, 4, 4, 4)
            s_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            pill = QLabel("● ENABLE" if is_active else "● DISABLE")
            if is_active:
                pill.setStyleSheet("""
                    background-color: #dcfce7;
                    color: #15803d;
                    font-weight: 800;
                    font-size: 11px;
                    padding: 4px 12px;
                    border-radius: 12px;
                """)
            else:
                pill.setStyleSheet("""
                    background-color: #fee2e2;
                    color: #dc2626;
                    font-weight: 800;
                    font-size: 11px;
                    padding: 4px 12px;
                    border-radius: 12px;
                """)
            s_layout.addWidget(pill)
            self.table_roles.setCellWidget(row, 2, status_container)

            # 4. ACTIONS Column (✏️ Edit, 🗑️ Delete)
            actions_container = QWidget()
            actions_container.setStyleSheet("background: transparent; border: none;")
            a_layout = QHBoxLayout(actions_container)
            a_layout.setContentsMargins(0, 0, 0, 0)
            a_layout.setSpacing(6)
            a_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            # Edit Button (Green outline + Vector Icon)
            btn_edit = QPushButton()
            btn_edit.setIcon(get_svg_icon(SVG_EDIT_ICON, 14))
            btn_edit.setIconSize(QSize(14, 14))
            btn_edit.setFixedSize(28, 28)
            btn_edit.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn_edit.setToolTip(f"Edit Role: {r_name}")
            btn_edit.setStyleSheet("""
                QPushButton {
                    border: 1px solid #bbf7d0;
                    background-color: #f0fdf4;
                    border-radius: 6px;
                    margin: 0px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #dcfce7;
                    border-color: #22c55e;
                }
            """)
            r_copy = dict(r)
            btn_edit.clicked.connect(lambda _, role=r_copy: self._open_edit_role_modal(role))
            a_layout.addWidget(btn_edit)

            # Delete Button (Red outline + Vector Icon)
            btn_del = QPushButton()
            btn_del.setFixedSize(28, 28)
            btn_del.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn_del.setToolTip(f"Delete Role: {r_name}")
            if r_id == 1:
                btn_del.setIcon(get_svg_icon(SVG_DELETE_DISABLED_ICON, 14))
                btn_del.setIconSize(QSize(14, 14))
                btn_del.setEnabled(False)
                btn_del.setStyleSheet("""
                    QPushButton {
                        border: 1px solid #e2e8f0;
                        background-color: #f8fafc;
                        border-radius: 6px;
                        margin: 0px;
                        padding: 0px;
                    }
                """)
            else:
                btn_del.setIcon(get_svg_icon(SVG_DELETE_ICON, 14))
                btn_del.setIconSize(QSize(14, 14))
                btn_del.setStyleSheet("""
                    QPushButton {
                        border: 1px solid #fecdd3;
                        background-color: #fff1f2;
                        border-radius: 6px;
                        margin: 0px;
                        padding: 0px;
                    }
                    QPushButton:hover {
                        background-color: #fee2e2;
                        border-color: #ef4444;
                    }
                """)
                btn_del.clicked.connect(lambda _, rid=r_id, rname=r_name: self._confirm_delete_role(rid, rname))
            a_layout.addWidget(btn_del)

            self.table_roles.setCellWidget(row, 3, actions_container)

    def _filter_roles(self, query: str):
        query = query.strip().lower()
        if not query:
            self._render_roles_table(self.all_roles)
            return
        filtered = [r for r in self.all_roles if query in r.get("RoleName", "").lower() or query in str(r.get("RoleId", ""))]
        self._render_roles_table(filtered)

    def _open_new_role_modal(self):
        dlg = RoleEditDialog(role_data=None, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_roles()

    def _open_edit_role_modal(self, role: Dict[str, Any]):
        dlg = RoleEditDialog(role_data=role, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_roles()

    def _on_role_accordion_closed(self):
        pass

    def _confirm_delete_role(self, role_id: int, role_name: str):
        confirm = QMessageBox.question(
            self,
            "Confirm Delete Role",
            f"Are you sure you want to delete role '{role_name}' (#{role_id})?\nUsers with this role will revert to default permissions.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.db.delete_role(role_id)
            self._load_roles()
            QMessageBox.information(self, "Deleted", f"Role '{role_name}' has been deleted.")

    # -------------------------------------------------------------
    # User Directory Logic
    # -------------------------------------------------------------
    def _load_users(self):
        users = self.db.get_users()
        self.service_users.set_items(users)

    def _render_users_table(self):
        self.table_users.setRowCount(0)
        users = self.service_users.items
        start_idx = (self.service_users.page - 1) * self.service_users.page_size + 1
        for i, u in enumerate(users):
            row = self.table_users.rowCount()
            self.table_users.insertRow(row)

            u_id = u.get("Id", "")
            u_name = str(u.get("Name", ""))
            s_no = start_idx + i
            item_sno = QTableWidgetItem(str(s_no))
            item_sno.setData(Qt.ItemDataRole.UserRole, u_id)
            item_sno.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_users.setItem(row, 0, item_sno)
            self.table_users.setItem(row, 1, QTableWidgetItem(u_name))
            self.table_users.setItem(row, 2, QTableWidgetItem(str(u.get("Email", ""))))
            self.table_users.setItem(row, 3, QTableWidgetItem(str(u.get("RoleName", u.get("UserType", "Operator")))))

            is_active = bool(u.get("IsActive", 1))
            status_container = QWidget()
            status_container.setStyleSheet("background: transparent; border: none;")
            s_layout = QHBoxLayout(status_container)
            s_layout.setContentsMargins(0, 0, 0, 0)
            s_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            pill = QLabel("● ACTIVE" if is_active else "● INACTIVE")
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pill.setStyleSheet(f"""
                QLabel {{
                    background-color: {'#ecfdf5' if is_active else '#fef2f2'};
                    color: {'#059669' if is_active else '#dc2626'};
                    border: 1px solid {'#a7f3d0' if is_active else '#fecaca'};
                    border-radius: 4px;
                    padding: 2px 8px;
                    font-size: 11px;
                    font-weight: 800;
                }}
            """)
            s_layout.addWidget(pill)
            self.table_users.setCellWidget(row, 4, status_container)

            # 5. ACTIONS Column (✏️ Edit, 🗑️ Delete)
            actions_container = QWidget()
            actions_container.setStyleSheet("background: transparent; border: none;")
            a_layout = QHBoxLayout(actions_container)
            a_layout.setContentsMargins(0, 0, 0, 0)
            a_layout.setSpacing(6)
            a_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            # Edit Button (Green outline + Vector Icon)
            btn_edit = QPushButton()
            btn_edit.setIcon(get_svg_icon(SVG_EDIT_ICON, 14))
            btn_edit.setIconSize(QSize(14, 14))
            btn_edit.setFixedSize(28, 28)
            btn_edit.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn_edit.setToolTip(f"Edit User: {u_name}")
            btn_edit.setStyleSheet("""
                QPushButton {
                    border: 1px solid #bbf7d0;
                    background-color: #f0fdf4;
                    border-radius: 6px;
                    margin: 0px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #dcfce7;
                    border-color: #22c55e;
                }
            """)
            u_copy = dict(u)
            btn_edit.clicked.connect(lambda _, user=u_copy: self._open_edit_user_modal(user))
            a_layout.addWidget(btn_edit)

            # Delete Button (Red outline + Vector Icon)
            btn_del = QPushButton()
            btn_del.setFixedSize(28, 28)
            btn_del.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn_del.setToolTip(f"Delete User: {u_name}")
            if u_id == 1 or str(u.get("RoleName", "")).lower() == "admin":
                btn_del.setIcon(get_svg_icon(SVG_DELETE_DISABLED_ICON, 14))
                btn_del.setIconSize(QSize(14, 14))
                btn_del.setEnabled(False)
                btn_del.setStyleSheet("""
                    QPushButton {
                        border: 1px solid #e2e8f0;
                        background-color: #f8fafc;
                        border-radius: 6px;
                        margin: 0px;
                        padding: 0px;
                    }
                """)
            else:
                btn_del.setIcon(get_svg_icon(SVG_DELETE_ICON, 14))
                btn_del.setIconSize(QSize(14, 14))
                btn_del.setStyleSheet("""
                    QPushButton {
                        border: 1px solid #fecdd3;
                        background-color: #fff1f2;
                        border-radius: 6px;
                        margin: 0px;
                        padding: 0px;
                    }
                    QPushButton:hover {
                        background-color: #fee2e2;
                        border-color: #ef4444;
                    }
                """)
                btn_del.clicked.connect(lambda _, uid=u_id, uname=u_name: self._confirm_delete_user(uid, uname))
            a_layout.addWidget(btn_del)
            self.table_users.setCellWidget(row, 5, actions_container)

    def _open_edit_user_modal(self, user_data: dict):
        dlg = UserEditDialog(user_data=user_data, parent=self)
        if dlg.exec():
            self._load_users()

    def _confirm_delete_user(self, user_id: int, user_name: str):
        reply = QMessageBox.question(
            self,
            "Confirm Delete",
            f"Are you sure you want to permanently delete user '{user_name}' (#{user_id})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                self.db.delete_user(user_id)
                self._load_users()
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Could not delete user: {e}")

    def _open_new_user_dialog(self):
        dlg = UserEditDialog(parent=self)
        if dlg.exec():
            self._load_users()


class UserEditDialog(QDialog):
    """Sub-modal for creating or updating user credentials & roles."""
    def __init__(self, user_data: Optional[Dict[str, Any]] = None, parent=None):
        super().__init__(parent)
        self.user_data = user_data or {}
        self.is_edit = bool(user_data and user_data.get("Id"))
        self.setWindowTitle("Edit User Account" if self.is_edit else "Create New User")
        self.setFixedSize(440, 480)
        self.db = get_db_connection()
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        card = QGroupBox("User Profile & Security Tier")
        form = QFormLayout(card)
        form.setSpacing(10)

        self.txt_name = QLineEdit(self.user_data.get("Name", ""))
        self.txt_name.setPlaceholderText("Full Name")
        form.addRow("Full Name:*", self.txt_name)

        self.txt_email = QLineEdit(self.user_data.get("Email", ""))
        self.txt_email.setPlaceholderText("user@osm.com")
        form.addRow("Email Address:*", self.txt_email)

        self.txt_password = QLineEdit()
        self.txt_password.setPlaceholderText("Leave blank to keep current" if self.is_edit else "Enter temporary password")
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Password:" if self.is_edit else "Password:*", self.txt_password)

        self.combo_role = QComboBox()
        roles = self.db.get_roles()
        for r in roles:
            self.combo_role.addItem(f"{r['RoleName']}", r["RoleName"])
        
        # Set current role
        current_ut = str(self.user_data.get("UserType", "Operator")).lower()
        for idx in range(self.combo_role.count()):
            if self.combo_role.itemData(idx).lower() == current_ut:
                self.combo_role.setCurrentIndex(idx)
                break
        form.addRow("Assigned Role:*", self.combo_role)

        self.txt_phone = QLineEdit(self.user_data.get("Phone", ""))
        self.txt_phone.setPlaceholderText("+91-9876543210")
        form.addRow("Phone:", self.txt_phone)

        self.chk_active = QCheckBox("Account Active & Enabled")
        self.chk_active.setChecked(bool(self.user_data.get("IsActive", 1)))
        form.addRow("", self.chk_active)

        layout.addWidget(card)

        # Buttons
        btn_bar = QHBoxLayout()
        btn_bar.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_bar.addWidget(btn_cancel)

        btn_save = QPushButton("Save User" if self.is_edit else "Create User")
        btn_save.setIcon(get_svg_icon(SVG_SAVE, "#ffffff", 14) if self.is_edit else get_svg_icon(SVG_PLUS, "#ffffff", 14))
        btn_save.setObjectName("primaryButton")
        btn_save.clicked.connect(self._save_user)
        btn_bar.addWidget(btn_save)

        layout.addLayout(btn_bar)

    def _save_user(self):
        name = self.txt_name.text().strip()
        email = self.txt_email.text().strip()
        password = self.txt_password.text()
        role = self.combo_role.currentData()
        phone = self.txt_phone.text().strip()
        is_active = 1 if self.chk_active.isChecked() else 0

        if not name or not email:
            QMessageBox.warning(self, "Missing Fields", "Please enter both Full Name and Email Address.")
            return

        if not self.is_edit and not password:
            QMessageBox.warning(self, "Password Required", "Please enter a password for the new user account.")
            return

        try:
            if self.is_edit:
                update_data = {
                    "Name": name,
                    "Email": email,
                    "UserType": role,
                    "Phone": phone,
                    "IsActive": is_active
                }
                if password:
                    update_data["Password"] = password
                self.db.update_user(self.user_data["Id"], update_data)
                QMessageBox.information(self, "Saved", f"User '{name}' updated successfully.")
            else:
                self.db.create_user(
                    name=name,
                    email=email,
                    password=password,
                    user_type=role,
                    phone=phone,
                    is_active=is_active
                )
                QMessageBox.information(self, "Created", f"User '{name}' created successfully.")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Failed to save user:\n{e}")


class RolesPermissionsDialog(QDialog):
    """Modal wrapper around RolesPermissionsWidget for backwards-compatibility."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Role Management - OSM Scanner Studio")
        self.setMinimumSize(980, 640)
        self.resize(1050, 700)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.widget = RolesPermissionsWidget(parent=self)
        layout.addWidget(self.widget)
