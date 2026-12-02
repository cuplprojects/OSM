"""
OSM Scanner Studio - Web Page Header & Sub-Tab Toolbar Component
Replicates the exact web portal ProjectConfigHeader and toolbar from PapersManagement.jsx.
"""

from typing import List, Dict, Any, Optional
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QColor, QFont, QCursor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QFrame, QProgressBar, QMenu, QToolButton,
    QSizePolicy
)

from czur_app.ui.icons import (
    get_svg_icon, SVG_PLUS, SVG_SEARCH, SVG_REFRESH, SVG_CHEVRON_DOWN,
    SVG_FILE_TEXT, SVG_DASHBOARD, SVG_FOLDER
)

# Briefcase vector icon matching web
SVG_BRIEFCASE = """<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <rect x="2" y="7" width="20" height="14" rx="2" ry="2"></rect>
  <path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"></path>
</svg>"""

SVG_COLUMNS = """<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect>
  <line x1="12" y1="3" x2="12" y2="21"></line>
</svg>"""

SVG_IMPORT = """<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
  <polyline points="7 10 12 15 17 10"></polyline>
  <line x1="12" y1="15" x2="12" y2="3"></line>
</svg>"""

SVG_UPLOAD = """<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
  <polyline points="17 8 12 3 7 8"></polyline>
  <line x1="12" y1="3" x2="12" y2="15"></line>
</svg>"""

SVG_USER = """<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
  <circle cx="12" cy="7" r="4"></circle>
</svg>"""


class WebPageHeaderWidget(QFrame):
    """
    Standardized Page Header matching Web OSM Portal (ProjectConfigHeader.jsx).
    Displays:
    - Left: Teal Project Pill (briefcase icon, Project Name dropdown, progress bar)
    - Center: Vertical Divider + Page Title (icon, title, subtitle)
    - Right: Modern Tab Switcher Pill Group (Dashboard, Papers & Sections, Script Allocations)
    """
    project_changed = pyqtSignal(int)
    tab_clicked = pyqtSignal(str)

    def __init__(
        self,
        title: str = "Examination Papers",
        subtitle: str = "View Registered Paper Details",
        title_icon: str = SVG_FILE_TEXT,
        active_tab_id: str = "papers",
        show_nav_tabs: bool = False,
        allow_all_projects: bool = False,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.title_text = title
        self.subtitle_text = subtitle
        self.title_icon = title_icon
        self.active_tab_id = active_tab_id
        self.show_nav_tabs = show_nav_tabs
        self.allow_all_projects = allow_all_projects
        self._project_list: List[Dict[str, Any]] = []
        self._current_project_id: Optional[int] = None
        self._current_project_name: str = "End Semester Examination Nov 2026"

        self._setup_ui()

    def _setup_ui(self):
        self.setObjectName("webPageHeaderCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet("""
            #webPageHeaderCard {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 12px;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(16)

        # -------------------------------------------------------------
        # Left: Project Context Card
        # -------------------------------------------------------------
        proj_container = QHBoxLayout()
        proj_container.setSpacing(10)

        # Briefcase icon box
        icon_box = QLabel()
        icon_box.setFixedSize(38, 38)
        icon_box.setPixmap(get_svg_icon(SVG_BRIEFCASE, "#ffffff", 20).pixmap(20, 20))
        icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_box.setStyleSheet("""
            background-color: #0f766e;
            border-radius: 10px;
        """)
        proj_container.addWidget(icon_box)

        # Project Name + Progress
        proj_text_box = QVBoxLayout()
        proj_text_box.setSpacing(2)

        self.btn_proj_select = QToolButton()
        self.btn_proj_select.setText(self._current_project_name)
        self.btn_proj_select.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_proj_select.setStyleSheet("""
            QToolButton {
                border: none;
                background: transparent;
                color: #0f172a;
                font-weight: 800;
                font-size: 13px;
                padding: 0px 18px 0px 0px;
                text-align: left;
            }
            QToolButton:hover {
                color: #0f766e;
            }
        """)
        self.proj_menu = QMenu(self)
        self.proj_menu.setStyleSheet("""
            QMenu {
                background: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 6px;
            }
            QMenu::item {
                padding: 6px 14px;
                border-radius: 6px;
                font-size: 12px;
                color: #334155;
            }
            QMenu::item:selected {
                background-color: #f0fdf4;
                color: #0f766e;
            }
        """)
        self.btn_proj_select.setMenu(self.proj_menu)
        self.btn_proj_select.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        proj_text_box.addWidget(self.btn_proj_select)

        # Progress bar row
        prog_row = QHBoxLayout()
        prog_row.setSpacing(6)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedSize(96, 5)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: #e2e8f0;
                border: none;
                border-radius: 2px;
            }
            QProgressBar::chunk {
                background-color: #0d9488;
                border-radius: 2px;
            }
        """)
        prog_row.addWidget(self.progress_bar)

        self.lbl_progress = QLabel("0% Complete")
        self.lbl_progress.setStyleSheet("font-size: 10px; font-weight: 700; color: #64748b;")
        prog_row.addWidget(self.lbl_progress)
        prog_row.addStretch()

        proj_text_box.addLayout(prog_row)
        proj_container.addLayout(proj_text_box)
        layout.addLayout(proj_container)

        # -------------------------------------------------------------
        # Vertical Divider
        # -------------------------------------------------------------
        v_sep = QFrame()
        v_sep.setFrameShape(QFrame.Shape.VLine)
        v_sep.setFrameShadow(QFrame.Shadow.Plain)
        v_sep.setStyleSheet("color: #e2e8f0;")
        v_sep.setFixedHeight(36)
        layout.addWidget(v_sep)

        # -------------------------------------------------------------
        # Center: Page Title & Icon
        # -------------------------------------------------------------
        title_box = QHBoxLayout()
        title_box.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_svg_icon(self.title_icon, "#0f766e", 22).pixmap(22, 22))
        title_box.addWidget(icon_lbl)

        title_inner = QVBoxLayout()
        title_inner.setSpacing(1)
        self.lbl_page_title = QLabel(self.title_text)
        self.lbl_page_title.setStyleSheet("font-size: 16px; font-weight: 900; color: #0f172a; letter-spacing: -0.3px;")
        title_inner.addWidget(self.lbl_page_title)

        if self.subtitle_text:
            lbl_sub = QLabel(self.subtitle_text)
            lbl_sub.setStyleSheet("font-size: 11px; color: #64748b;")
            title_inner.addWidget(lbl_sub)

        title_box.addLayout(title_inner)
        layout.addLayout(title_box)

        layout.addStretch()

        # -------------------------------------------------------------
        # Right: Modern Tab Switcher Pill Group (or Read-Only Pill if show_nav_tabs is False)
        # -------------------------------------------------------------
        if self.show_nav_tabs:
            tab_group_frame = QFrame()
            tab_group_frame.setStyleSheet("""
                background-color: #ffffff;
                border: 1px solid #e2e8e6;
                border-radius: 10px;
                padding: 2px;
            """)
            tab_group_layout = QHBoxLayout(tab_group_frame)
            tab_group_layout.setContentsMargins(4, 3, 4, 3)
            tab_group_layout.setSpacing(4)

            tabs_spec = [
                ("dashboard", "DASHBOARD", SVG_DASHBOARD),
                ("papers", "PAPERS && SECTIONS", SVG_FILE_TEXT),
                ("allocations", "SCRIPT ALLOCATIONS", SVG_FOLDER)
            ]

            self.tab_buttons: Dict[str, QPushButton] = {}
            for tab_id, tab_label, tab_svg in tabs_spec:
                btn = QPushButton(f"  {tab_label}")
                btn.setIcon(get_svg_icon(tab_svg, "#0f766e" if tab_id == self.active_tab_id else "#64748b", 13))
                btn.setFixedHeight(28)
                btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                is_active = (tab_id == self.active_tab_id)
                if is_active:
                    btn.setStyleSheet("""
                        QPushButton {
                            background-color: #0f766e;
                            color: #ffffff;
                            font-weight: 900;
                            font-size: 10px;
                            padding: 4px 12px;
                            border: none;
                            border-radius: 6px;
                            letter-spacing: 0.5px;
                        }
                    """)
                else:
                    btn.setStyleSheet("""
                        QPushButton {
                            background-color: transparent;
                            color: #64748b;
                            font-weight: 800;
                            font-size: 10px;
                            padding: 4px 12px;
                            border: none;
                            border-radius: 6px;
                            letter-spacing: 0.5px;
                        }
                        QPushButton:hover {
                            background-color: #e2e8f0;
                            color: #0f172a;
                        }
                    """)
                btn.clicked.connect(lambda _, tid=tab_id: self.tab_clicked.emit(tid))
                self.tab_buttons[tab_id] = btn
                tab_group_layout.addWidget(btn)

            layout.addWidget(tab_group_frame)
        else:
            # Clean header with no badges or read-only text
            pass

    def set_projects(self, projects: List[Dict[str, Any]], active_id: Optional[int] = None):
        """Populates the project dropdown selector with active projects only."""
        self._project_list = [p for p in (projects or []) if bool(p.get("IsActive", p.get("Status", 1)))]
        self.proj_menu.clear()
        if self.allow_all_projects:
            all_action = self.proj_menu.addAction("All Projects")
            all_action.triggered.connect(lambda _: self._on_select_project(0, "All Projects"))
            if self._project_list:
                self.proj_menu.addSeparator()
        for p in self._project_list:
            pid = p.get("ProjectId")
            pname = p.get("ProjectName", f"Project #{pid}")
            action = self.proj_menu.addAction(pname)
            action.triggered.connect(lambda _, prid=pid, prname=pname: self._on_select_project(prid, prname))

        if active_id == 0 and self.allow_all_projects:
            self._on_select_project(0, "All Projects", emit=False)
        elif active_id:
            matched = False
            for p in self._project_list:
                if p.get("ProjectId") == active_id:
                    self._on_select_project(active_id, p.get("ProjectName", f"Project #{active_id}"), emit=False)
                    matched = True
                    break
            if not matched:
                if self.allow_all_projects:
                    self._on_select_project(0, "All Projects", emit=False)
                elif self._project_list:
                    first = self._project_list[0]
                    self._on_select_project(first.get("ProjectId"), first.get("ProjectName", "Active Project"), emit=False)
        elif self.allow_all_projects:
            self._on_select_project(0, "All Projects", emit=False)
        elif self._project_list:
            first = self._project_list[0]
            self._on_select_project(first.get("ProjectId"), first.get("ProjectName", "Active Project"), emit=False)

    def select_project(self, project_id: Optional[int], emit: bool = False):
        """Selects a project in the header dropdown without rebuilding the menu."""
        if project_id == 0 and self.allow_all_projects:
            self._on_select_project(0, "All Projects", emit=emit)
            return
        for p in self._project_list:
            if p.get("ProjectId") == project_id:
                self._on_select_project(int(project_id), p.get("ProjectName", f"Project #{project_id}"), emit=emit)
                return

    def _on_select_project(self, project_id: int, project_name: str, emit: bool = True):
        self._current_project_id = project_id
        self._current_project_name = project_name
        self.btn_proj_select.setText(project_name)
        if emit:
            self.project_changed.emit(project_id)

    def set_progress(self, percent: int):
        percent = max(0, min(100, int(percent)))
        self.progress_bar.setValue(percent)
        self.lbl_progress.setText(f"{percent}% Complete")


class WebSubTabToolbar(QWidget):
    """
    Sub-Tabs and Action Toolbar matching the web version:
    - Left: Sub-tabs with teal active indicator or Read-Only specification label
    - Right: Search input, Column Selector dropdown, and Action button or Refresh button
    """
    sub_tab_changed = pyqtSignal(str)
    search_changed = pyqtSignal(str)
    action_clicked = pyqtSignal()
    refresh_clicked = pyqtSignal()

    def __init__(
        self,
        sub_tabs: Optional[List[tuple]] = None,
        search_placeholder: str = "Search papers...",
        action_button_text: str = "+ ADD PAPER",
        read_only: bool = True,
        show_refresh: bool = False,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.read_only = read_only
        self.show_refresh = show_refresh
        self.sub_tabs = sub_tabs or [
            ("papers_sections", "Papers && Sections", SVG_FILE_TEXT),
            ("import_project", "Import from Project", SVG_IMPORT),
            ("bulk_qp", "Bulk QP Import", SVG_UPLOAD),
            ("bulk_assign", "Bulk Assign Examiner", SVG_USER)
        ]
        self.active_sub_tab = self.sub_tabs[0][0] if self.sub_tabs else ""
        self.search_placeholder = search_placeholder
        self.action_button_text = action_button_text
        self.sub_tab_buttons: Dict[str, QPushButton] = {}

        self._setup_ui()

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(12)

        if self.read_only:
            # ---------------------------------------------------------
            # Left: Clean Section Title
            # ---------------------------------------------------------
            left_layout = QHBoxLayout()
            left_layout.setSpacing(10)

            lbl_title = QLabel("Examination Paper Details")
            lbl_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0f172a;")
            left_layout.addWidget(lbl_title)

            layout.addLayout(left_layout)
            layout.addStretch()

            # ---------------------------------------------------------
            # Right: Search Box + Refresh Button
            # ---------------------------------------------------------
            tools_layout = QHBoxLayout()
            tools_layout.setSpacing(8)

            # Search Input
            self.txt_search = QLineEdit()
            self.txt_search.setPlaceholderText("Search papers by code, subject, name...")
            self.txt_search.setFixedWidth(280)
            self.txt_search.setFixedHeight(34)
            self.txt_search.setStyleSheet("""
                QLineEdit {
                    background-color: #ffffff;
                    border: 1px solid #e2e8f0;
                    border-radius: 8px;
                    padding: 4px 10px 4px 28px;
                    font-size: 12px;
                    color: #0f172a;
                }
                QLineEdit:focus {
                    background-color: #ffffff;
                    border-color: #0f766e;
                }
            """)
            self.lbl_search_icon = QLabel(self.txt_search)
            self.lbl_search_icon.setPixmap(get_svg_icon(SVG_SEARCH, "#94a3b8", 14).pixmap(14, 14))
            self.lbl_search_icon.move(8, 9)
            self.txt_search.textChanged.connect(self.search_changed.emit)
            tools_layout.addWidget(self.txt_search)

            if self.show_refresh:
                # Refresh Button
                self.btn_refresh = QPushButton(" Refresh")
                self.btn_refresh.setIcon(get_svg_icon(SVG_REFRESH, "#0f766e", 13))
                self.btn_refresh.setFixedHeight(34)
                self.btn_refresh.setFixedWidth(96)
                self.btn_refresh.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                self.btn_refresh.setStyleSheet("""
                    QPushButton {
                        background-color: #ffffff;
                        border: 1px solid #e2e8f0;
                        border-radius: 8px;
                        padding: 4px 14px;
                        font-weight: 700;
                        font-size: 11.5px;
                        color: #0f766e;
                    }
                    QPushButton:hover {
                        background-color: #f0fdf4;
                        border-color: #0f766e;
                    }
                """)
                self.btn_refresh.clicked.connect(self.refresh_clicked.emit)
                tools_layout.addWidget(self.btn_refresh)

            layout.addLayout(tools_layout)
            return

        # -------------------------------------------------------------
        # Left: Horizontal Sub-Tabs
        # -------------------------------------------------------------
        tabs_layout = QHBoxLayout()
        tabs_layout.setSpacing(16)

        for tab_id, label, icon_svg in self.sub_tabs:
            btn = QPushButton(f"  {label}")
            btn.setIcon(get_svg_icon(icon_svg, "#0f766e" if tab_id == self.active_sub_tab else "#64748b", 14))
            btn.setFixedHeight(34)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.sub_tab_buttons[tab_id] = btn
            btn.clicked.connect(lambda _, tid=tab_id: self._on_sub_tab_click(tid))
            tabs_layout.addWidget(btn)

        self._update_tab_styles()
        layout.addLayout(tabs_layout)

        layout.addStretch()

        # -------------------------------------------------------------
        # Right: Search Box, Columns Dropdown, Action Button
        # -------------------------------------------------------------
        tools_layout = QHBoxLayout()
        tools_layout.setSpacing(8)

        # Search Input
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText(self.search_placeholder)
        self.txt_search.setFixedWidth(230)
        self.txt_search.setFixedHeight(34)
        self.txt_search.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 4px 10px 4px 28px;
                font-size: 12px;
                color: #0f172a;
            }
            QLineEdit:focus {
                background-color: #ffffff;
                border-color: #0f766e;
            }
        """)
        # Magnifying glass indicator
        self.lbl_search_icon = QLabel(self.txt_search)
        self.lbl_search_icon.setPixmap(get_svg_icon(SVG_SEARCH, "#94a3b8", 14).pixmap(14, 14))
        self.lbl_search_icon.move(8, 9)
        self.txt_search.textChanged.connect(self.search_changed.emit)
        tools_layout.addWidget(self.txt_search)

        # Columns Toggle Button
        self.btn_columns = QPushButton(" Columns  9/9 ▾")
        self.btn_columns.setIcon(get_svg_icon(SVG_COLUMNS, "#475569", 13))
        self.btn_columns.setFixedHeight(34)
        self.btn_columns.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_columns.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 4px 12px;
                font-weight: 700;
                font-size: 11px;
                color: #475569;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                border-color: #cbd5e1;
            }
        """)
        tools_layout.addWidget(self.btn_columns)

        # Action Button (Primary CTA)
        self.btn_action = QPushButton(f"  {self.action_button_text}")
        self.btn_action.setIcon(get_svg_icon(SVG_PLUS, "#ffffff", 14))
        self.btn_action.setFixedHeight(34)
        self.btn_action.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_action.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 800;
                font-size: 11px;
                padding: 4px 16px;
                border: none;
                border-radius: 8px;
                letter-spacing: 0.5px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
        """)
        self.btn_action.clicked.connect(self.action_clicked.emit)
        tools_layout.addWidget(self.btn_action)

        layout.addLayout(tools_layout)

    def _on_sub_tab_click(self, tab_id: str):
        self.active_sub_tab = tab_id
        self._update_tab_styles()
        self.sub_tab_changed.emit(tab_id)

    def _update_tab_styles(self):
        for tab_id, btn in self.sub_tab_buttons.items():
            is_active = (tab_id == self.active_sub_tab)
            if is_active:
                btn.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        border: none;
                        border-bottom: 2.5px solid #0f766e;
                        color: #0f766e;
                        font-weight: 800;
                        font-size: 13px;
                        padding: 6px 4px;
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        border: none;
                        border-bottom: 2.5px solid transparent;
                        color: #64748b;
                        font-weight: 700;
                        font-size: 13px;
                        padding: 6px 4px;
                    }
                    QPushButton:hover {
                        color: #0f172a;
                    }
                """)
