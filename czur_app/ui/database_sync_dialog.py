"""
OSM Scanner Studio - Database Synchronization & Connection Management Interface
Provides comprehensive tools to:
1. View database connection status & verify table entities
2. Trigger full schema verification and record synchronization
3. Change MySQL database connection (Host, Port, User, Password, Target Database)
4. Discover and switch between available databases on the MySQL server
"""

import datetime
import logging
import os
import time
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QSize, QByteArray, QThread, QRect, QPoint
from PyQt6.QtGui import QColor, QFont, QIcon, QCursor, QPixmap, QPainter, QPalette
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QBoxLayout, QLayout,
    QLabel, QLineEdit,
    QPushButton, QTabWidget, QGroupBox, QTableWidget, QTableWidgetItem,
    QHeaderView, QMessageBox, QFrame, QScrollArea, QProgressBar,
    QTextEdit, QSpinBox, QComboBox, QFormLayout, QApplication, QSizePolicy,
    QFileDialog
)

from database.sync_service import get_sync_service, SyncResult
from database.db_config import (
    get_db_config, save_db_config, get_output_drive, save_output_drive,
    normalize_output_drive, infer_db_mode, DEFAULT_DB_CONFIG
)
from czur_app.ui.icons import get_svg_icon, enable_adaptive_tab_icons, SVG_REFRESH as SVG_ICONS_REFRESH, SVG_DATABASE as SVG_ICONS_DATABASE
from ..theme import theme_manager

logger = logging.getLogger("OSM_DB")

# SVG Icons
SVG_DATABASE = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
  <ellipse cx="12" cy="5" rx="9" ry="3"></ellipse>
  <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path>
  <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path>
</svg>"""

SVG_SYNC = """<svg viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
  <path d="M21.5 2v6h-6M21.34 15.57a10 10 0 1 1-.57-8.38l5.67-5.67"></path>
</svg>"""

SVG_REFRESH = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
  <polyline points="23 4 23 10 17 10"></polyline>
  <polyline points="1 20 1 14 7 14"></polyline>
  <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path>
</svg>"""

SVG_SAVE = """<svg viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"></path>
  <polyline points="17 21 17 13 7 13 7 21"></polyline>
  <polyline points="7 3 7 8 15 8"></polyline>
</svg>"""

SVG_EYE_ON = """<svg viewBox="0 0 24 24" fill="none" stroke="#94a3b8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
  <circle cx="12" cy="12" r="3"></circle>
</svg>"""

SVG_EYE_OFF = """<svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
  <line x1="1" y1="23" x2="23" y2="1"></line>
</svg>"""


def _svg_icon(svg_str: str, size: int = 16) -> QIcon:
    renderer = QSvgRenderer(QByteArray(svg_str.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


# =============================================================================
# Background Synchronization Worker
# =============================================================================
class SyncWorker(QThread):
    progress_step = pyqtSignal(str, int, int)
    sync_done = pyqtSignal(object)

    def __init__(self, parent=None, peer_database: Optional[str] = None):
        super().__init__(parent)
        self.peer_database = peer_database

    def run(self):
        svc = get_sync_service()
        result = svc.sync_all(
            peer_database=self.peer_database,
            on_progress=lambda msg, cur, tot: self.progress_step.emit(msg, cur, tot)
        )
        self.sync_done.emit(result)


# =============================================================================
# Responsive Compact Wrapping Layout (Fits Content & Reflows Cleanly)
# =============================================================================
class _FlowLayout(QLayout):
    """Compact wrapping flow layout that sizes items to their content and wraps on narrow widths."""

    def __init__(self, parent=None, margin: int = 0, h_spacing: int = 10, v_spacing: int = 8):
        super().__init__(parent)
        self._items = []
        self._h_spacing = max(0, int(h_spacing))
        self._v_spacing = max(0, int(v_spacing))
        self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self):
        item = self.takeAt(0)
        while item is not None:
            item = self.takeAt(0)

    def addItem(self, item):
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, max(1, width), 0), test_only=True)

    def setGeometry(self, rect: QRect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize(0, 0)
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        left, top, right, bottom = self.getContentsMargins()
        size += QSize(left + right, top + bottom)
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        left, top, right, bottom = self.getContentsMargins()
        effective = rect.adjusted(left, top, -right, -bottom)
        avail_w = max(1, effective.width())

        rows = []
        current_row = []
        x = effective.x()
        row_height = 0

        for item in self._items:
            w_hint = item.sizeHint().width()
            h_hint = item.sizeHint().height()
            item_w = min(max(1, w_hint), avail_w)
            next_x = x + item_w
            if current_row and (next_x > effective.right() + 1):
                rows.append((current_row, row_height))
                current_row = []
                x = effective.x()
                row_height = 0
                next_x = x + item_w

            current_row.append((item, x, item_w, h_hint))
            x = next_x + self._h_spacing
            row_height = max(row_height, h_hint)

        if current_row:
            rows.append((current_row, row_height))

        y = effective.y()
        for row_idx, (row_items, rh) in enumerate(rows):
            if not test_only:
                for item, ix, iw, ih in row_items:
                    iy = y + max(0, (rh - ih) // 2)
                    item.setGeometry(QRect(QPoint(ix, iy), QSize(iw, ih)))
            y += rh
            if row_idx < len(rows) - 1:
                y += self._v_spacing

        return (y - rect.y()) + bottom


class _DbTextLineEdit(QLineEdit):
    """Plain single-line input (no dropdown popup) preserving QComboBox-compatible text API."""
    currentTextChanged = pyqtSignal(str)

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.textChanged.connect(self.currentTextChanged.emit)

    def currentText(self) -> str:
        return self.text()

    def setCurrentText(self, text: str) -> None:
        self.setText(str(text or ""))
        self.setCursorPosition(0)

    def addItem(self, *_args, **_kwargs) -> None:
        pass

    def findText(self, _text: str) -> int:
        return -1

    def setCurrentIndex(self, _idx: int) -> None:
        pass


# =============================================================================
# Reusable Database Synchronization & Connection Widget
# =============================================================================
class DatabaseSyncWidget(QWidget):
    """
    Reusable administrative widget with full Dark Mode and Light Mode support.
    Provides complete two-way (duplex) synchronization and automatic background sync.
    """
    sync_completed = pyqtSignal(object)
    connection_changed = pyqtSignal(dict)
    output_drive_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sync_service = get_sync_service()
        self.worker: Optional[SyncWorker] = None
        self._discovered_databases: List[str] = []

        self._setup_ui()
        self._apply_theme_styles()
        self._apply_responsive_layout()
        self._refresh_status()

        # Listen to auto-sync events
        self.sync_service.add_sync_listener(self._on_auto_sync_received)

        # Listen to global theme changes
        theme_manager.theme_changed.connect(self._on_theme_changed)

    def closeEvent(self, event):
        try:
            self.sync_service.remove_sync_listener(self._on_auto_sync_received)
        except Exception:
            pass
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_responsive_layout()

    @staticmethod
    def _reflow_grid_items(grid: QGridLayout, widgets: List[QWidget], cols: int) -> None:
        """Reflows a list of field container widgets cleanly across `cols` columns."""
        if grid is None or not widgets:
            return
        cols = max(1, int(cols))
        while grid.count():
            grid.takeAt(0)
        for c in range(6):
            grid.setColumnStretch(c, 1 if c < cols else 0)
        for idx, w in enumerate(widgets):
            r = idx // cols
            c = idx % cols
            grid.addWidget(w, r, c)

    def _apply_responsive_layout(self) -> None:
        """Adapts sync cards, toolbars, storage row, and split panes for small laptop viewports."""
        w = max(self.width(), 0)
        if w <= 0:
            w = 1040

        if hasattr(self, "_output_drive_box_layout"):
            drive_dir = QBoxLayout.Direction.TopToBottom if w < 580 else QBoxLayout.Direction.LeftToRight
            if self._output_drive_box_layout.direction() != drive_dir:
                self._output_drive_box_layout.setDirection(drive_dir)

        if hasattr(self, "_sync_cards_grid") and hasattr(self, "_sync_card_widgets"):
            card_cols = 1 if w < 680 else 3
            self._reflow_grid_items(self._sync_cards_grid, self._sync_card_widgets, card_cols)

        if hasattr(self, "_sync_action_grid") and hasattr(self, "_sync_action_items"):
            while self._sync_action_grid.count():
                self._sync_action_grid.takeAt(0)
            if w < 780:
                self._sync_action_grid.setColumnStretch(0, 1)
                self._sync_action_grid.setColumnStretch(1, 1)
                self._sync_action_grid.addWidget(self._sync_action_items[0], 0, 0)
                self._sync_action_grid.addWidget(self._sync_action_items[1], 0, 1)
                self._sync_action_grid.addWidget(self._sync_action_items[2], 1, 0)
                self._sync_action_grid.addWidget(self._sync_action_items[3], 1, 1)
            else:
                for i_col, item_w in enumerate(self._sync_action_items):
                    self._sync_action_grid.setColumnStretch(i_col, 0)
                    self._sync_action_grid.addWidget(item_w, 0, i_col)
                self._sync_action_grid.setColumnStretch(len(self._sync_action_items), 1)

        if hasattr(self, "_sync_split_layout"):
            target_dir = QBoxLayout.Direction.TopToBottom if w < 860 else QBoxLayout.Direction.LeftToRight
            if self._sync_split_layout.direction() != target_dir:
                self._sync_split_layout.setDirection(target_dir)

    def _on_theme_changed(self, theme_name: str):
        self._apply_theme_styles()
        self._refresh_status()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(14)

        # -------------------------------------------------------------
        # Header Status Bar Card
        # -------------------------------------------------------------
        self.hdr_card = QFrame()
        self.hdr_card.setObjectName("dbHeaderCard")
        h_layout = QHBoxLayout(self.hdr_card)
        h_layout.setContentsMargins(18, 14, 18, 14)
        h_layout.setSpacing(14)

        self.icon_lbl = QLabel()
        self.icon_lbl.setObjectName("transparentLabel")
        self.icon_lbl.setPixmap(_svg_icon(SVG_DATABASE, 32).pixmap(32, 32))
        h_layout.addWidget(self.icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.lbl_title = QLabel("Database Duplex Synchronization & Multi-Database Manager")
        self.lbl_title.setObjectName("dbHeaderTitle")
        self.lbl_title.setWordWrap(True)
        self.lbl_subtitle = QLabel("Bidirectional Synchronization Between Local Working Database and Central Server Database")
        self.lbl_subtitle.setObjectName("dbHeaderSubtitle")
        self.lbl_subtitle.setWordWrap(True)
        title_box.addWidget(self.lbl_title)
        title_box.addWidget(self.lbl_subtitle)
        h_layout.addLayout(title_box, 1)

        # Status Pill Badge
        self.lbl_status_pill = QLabel("● Connecting...")
        self.lbl_status_pill.setObjectName("dbStatusPill")
        self.lbl_status_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        h_layout.addWidget(self.lbl_status_pill)

        main_layout.addWidget(self.hdr_card)

        # -------------------------------------------------------------
        # Main Tab Widget
        # -------------------------------------------------------------
        self.tabs = QTabWidget()
        self.tabs.setObjectName("dbSyncTabs")

        def _make_scrollable_tab(w: QWidget) -> QScrollArea:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
            if sa.viewport():
                sa.viewport().setStyleSheet("background: transparent;")
            sa.setWidget(w)
            return sa

        # Tab 1: Database Synchronization
        self.tabs.addTab(_make_scrollable_tab(self._build_sync_tab()), _svg_icon(SVG_REFRESH, 16), "Duplex Synchronization")

        # Tab 2: Change Database & Storage Configuration
        self.tabs.addTab(_make_scrollable_tab(self._build_connection_tab()), _svg_icon(SVG_DATABASE, 16), "Database & Storage Config")

        main_layout.addWidget(self.tabs, 1)

        enable_adaptive_tab_icons(self.tabs, {
            0: (SVG_ICONS_REFRESH, 16),
            1: (SVG_ICONS_DATABASE, 16)
        })

    # -------------------------------------------------------------
    # Tab 1: Synchronization Layout
    # -------------------------------------------------------------
    def _build_sync_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("syncTabRoot")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(14)

        # Overview Stats Cards (responsive 3-col -> 1-col grid)
        self._sync_cards_grid = QGridLayout()
        self._sync_cards_grid.setSpacing(12)

        # Card 1: Active ⇄ Peer DB
        self.c1 = QFrame()
        self.c1.setObjectName("statCard")
        l1 = QVBoxLayout(self.c1)
        l1.setContentsMargins(16, 12, 16, 12)
        l1.setSpacing(3)
        self.lbl_c1_t = QLabel("ACTIVE ⇄ PEER DATABASE")
        self.lbl_c1_t.setObjectName("cardHeaderLabel")
        self.lbl_active_db_name = QLabel("-")
        self.lbl_active_db_name.setObjectName("cardValuePrimary")
        self.lbl_active_db_name.setWordWrap(True)
        self.lbl_active_db_host = QLabel("-")
        self.lbl_active_db_host.setObjectName("cardValueSub")
        self.lbl_active_db_host.setWordWrap(True)
        l1.addWidget(self.lbl_c1_t)
        l1.addWidget(self.lbl_active_db_name)
        l1.addWidget(self.lbl_active_db_host)

        # Card 2: Last Duplex Sync Stats
        self.c2 = QFrame()
        self.c2.setObjectName("statCard")
        l2 = QVBoxLayout(self.c2)
        l2.setContentsMargins(16, 12, 16, 12)
        l2.setSpacing(3)
        self.lbl_c2_t = QLabel("LAST DUPLEX SYNC STATS")
        self.lbl_c2_t.setObjectName("cardHeaderLabel")
        self.lbl_total_records = QLabel("↓ 0 Pulled | ↑ 0 Pushed")
        self.lbl_total_records.setObjectName("cardValueSuccess")
        self.lbl_total_records.setWordWrap(True)
        self.lbl_verified_status = QLabel("✓ Schemas in sync")
        self.lbl_verified_status.setObjectName("cardValueSubSuccess")
        self.lbl_verified_status.setWordWrap(True)
        l2.addWidget(self.lbl_c2_t)
        l2.addWidget(self.lbl_total_records)
        l2.addWidget(self.lbl_verified_status)

        # Card 3: Automatic Background Sync
        self.c3 = QFrame()
        self.c3.setObjectName("statCard")
        l3 = QVBoxLayout(self.c3)
        l3.setContentsMargins(16, 12, 16, 12)
        l3.setSpacing(3)
        self.lbl_c3_t = QLabel("AUTOMATIC BACKGROUND SYNC")
        self.lbl_c3_t.setObjectName("cardHeaderLabel")
        self.lbl_last_sync_time = QLabel("Active (Every 60s)")
        self.lbl_last_sync_time.setObjectName("cardValueAccent")
        self.lbl_last_sync_time.setWordWrap(True)
        self.lbl_last_sync_mode = QLabel("Last sync: Just now")
        self.lbl_last_sync_mode.setObjectName("cardValueSub")
        self.lbl_last_sync_mode.setWordWrap(True)
        l3.addWidget(self.lbl_c3_t)
        l3.addWidget(self.lbl_last_sync_time)
        l3.addWidget(self.lbl_last_sync_mode)

        self._sync_card_widgets = [self.c1, self.c2, self.c3]
        self._reflow_grid_items(self._sync_cards_grid, self._sync_card_widgets, 3)
        layout.addLayout(self._sync_cards_grid)

        # Action Toolbar (responsive 4-col -> 2x2 grid)
        self._sync_action_grid = QGridLayout()
        self._sync_action_grid.setSpacing(10)

        self.btn_sync_now = QPushButton("Duplex Sync Now (Bidirectional)")
        self.btn_sync_now.setIcon(_svg_icon(SVG_SYNC, 16))
        self.btn_sync_now.setObjectName("btnPrimarySync")
        self.btn_sync_now.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_sync_now.setFixedHeight(38)
        self.btn_sync_now.clicked.connect(self._start_sync)

        # Peer Database Selector
        peer_sel_box = QWidget()
        peer_sel_l = QHBoxLayout(peer_sel_box)
        peer_sel_l.setContentsMargins(0, 0, 0, 0)
        peer_sel_l.setSpacing(8)
        lbl_peer = QLabel("Sync Peer:")
        lbl_peer.setObjectName("formFieldLabel")
        lbl_peer.setStyleSheet("font-weight: 700; font-size: 12px;")
        peer_sel_l.addWidget(lbl_peer)

        curr_peer = str(self.sync_service.peer_database_name or "")
        self.combo_peer_db = _DbTextLineEdit(curr_peer)
        self.combo_peer_db.setFixedHeight(38)
        self.combo_peer_db.setFixedWidth(120)
        self.combo_peer_db.setPlaceholderText("Peer DB")
        self.combo_peer_db.setCursorPosition(0)
        self.combo_peer_db.setToolTip("Target peer database to sync with")
        self.combo_peer_db.editingFinished.connect(
            lambda: self._on_peer_database_changed(self.combo_peer_db.text())
        )
        peer_sel_l.addWidget(self.combo_peer_db)

        # Auto-Sync Toggle Button
        is_running = self.sync_service.is_auto_sync_active
        self.btn_toggle_auto_sync = QPushButton("Pause Auto-Sync" if is_running else "Resume Auto-Sync")
        self.btn_toggle_auto_sync.setObjectName("btnSecondary")
        self.btn_toggle_auto_sync.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_toggle_auto_sync.setFixedHeight(38)
        self.btn_toggle_auto_sync.clicked.connect(self._toggle_auto_sync)

        self.btn_test_active = QPushButton("Test Connection")
        self.btn_test_active.setObjectName("btnSecondary")
        self.btn_test_active.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_test_active.setFixedHeight(38)
        self.btn_test_active.clicked.connect(self._test_active_connection)

        self._sync_action_items = [self.btn_sync_now, peer_sel_box, self.btn_toggle_auto_sync, self.btn_test_active]
        layout.addLayout(self._sync_action_grid)

        # Progress Indicator (Animated during sync)
        self.progress_container = QWidget()
        self.progress_container.setVisible(False)
        p_layout = QVBoxLayout(self.progress_container)
        p_layout.setContentsMargins(0, 0, 0, 0)
        p_layout.setSpacing(4)
        self.lbl_progress_msg = QLabel("Synchronizing database entities...")
        self.lbl_progress_msg.setObjectName("lblProgressMsg")
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setObjectName("dbProgressBar")
        p_layout.addWidget(self.lbl_progress_msg)
        p_layout.addWidget(self.progress_bar)
        layout.addWidget(self.progress_container)

        # Split: Table Entities Stats + Sync Log (reflows LeftToRight -> TopToBottom on small laptops)
        self._sync_split_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._sync_split_layout.setSpacing(12)

        # Table Stats Group (Literal && so & is visibly rendered)
        self.stats_group = QGroupBox("Database Entity Verification && Record Counts")
        self.stats_group.setObjectName("dbGroupBox")
        sg_layout = QVBoxLayout(self.stats_group)
        sg_layout.setContentsMargins(10, 16, 10, 10)

        self.table_stats = QTableWidget()
        self.table_stats.setObjectName("dbStatsTable")
        self.table_stats.setColumnCount(5)
        self.table_stats.setHorizontalHeaderLabels(["Entity Description", "Table Name", "Local Records", "Peer Records", "Duplex Status"])
        self.table_stats.verticalHeader().setVisible(False)
        
        # Ensure column headers never clip on small screens
        header = self.table_stats.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)

        self.table_stats.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_stats.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_stats.verticalHeader().setDefaultSectionSize(32)
        self.table_stats.setMinimumHeight(240)
        self.table_stats.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        sg_layout.addWidget(self.table_stats)
        self._sync_split_layout.addWidget(self.stats_group, 10)

        # Activity Log Group (Literal && so & is visibly rendered)
        self.log_group = QGroupBox("Activity && Synchronization Log")
        self.log_group.setObjectName("dbGroupBox")
        lg_layout = QVBoxLayout(self.log_group)
        lg_layout.setContentsMargins(10, 16, 10, 10)

        self.txt_log = QTextEdit()
        self.txt_log.setObjectName("dbLogView")
        self.txt_log.setReadOnly(True)
        self.txt_log.setMinimumHeight(200)
        self.txt_log.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        lg_layout.addWidget(self.txt_log)
        self._sync_split_layout.addWidget(self.log_group, 5)

        # Stretch factor 1 allows table and log to expand vertically
        layout.addLayout(self._sync_split_layout, 1)
        return w

    # -------------------------------------------------------------
    # Tab 2: Change Database Connection Layout
    # -------------------------------------------------------------
    def _build_connection_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("connTabRoot")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Informational Note Card
        self.info_card = QFrame()
        self.info_card.setObjectName("dbInfoBanner")
        ic_layout = QHBoxLayout(self.info_card)
        ic_layout.setContentsMargins(12, 8, 12, 8)
        ic_layout.setSpacing(10)

        self.ic_text = QLabel(
            "<b>Desktop Database, Peer Sync &amp; Output Drive Configuration:</b> Run the desktop app against a "
            "<b>Local Desktop DB</b> or a <b>Network MySQL Server</b>, configure the "
            "<b>Remote Peer Sync Server</b> independently, and set the global <b>Output Drive</b> "
            "for generated booklet PDFs (persisted in <code>database_configurations</code>)."
        )
        self.ic_text.setWordWrap(True)
        self.ic_text.setObjectName("dbInfoText")
        ic_layout.addWidget(self.ic_text, 1)
        layout.addWidget(self.info_card)

        curr_cfg = self._load_effective_db_config("active")

        def _field_inline(lbl_txt: str, ctrl, is_layout: bool = False) -> QWidget:
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 2, 0, 2)
            h.setSpacing(6)
            lbl = QLabel(lbl_txt)
            lbl.setObjectName("formFieldLabel")
            lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            h.addWidget(lbl)
            if is_layout:
                h.addLayout(ctrl)
            else:
                ctrl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                h.addWidget(ctrl)
            box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            box.setFixedHeight(40)
            return box

        # Connection Form Card (Active Desktop Database)
        self.grp_form = QGroupBox("Desktop Application Database (Active Working DB)")
        self.grp_form.setObjectName("dbGroupBox")
        grp_layout = QVBoxLayout(self.grp_form)
        grp_layout.setContentsMargins(12, 14, 12, 10)
        grp_layout.setSpacing(10)

        # Mode Selector & Presets Row (compact, wraps cleanly on narrow screens)
        self._mode_flow = _FlowLayout(margin=0, h_spacing=8, v_spacing=8)
        self.combo_db_mode = QComboBox()
        self.combo_db_mode.setFixedHeight(34)
        self.combo_db_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.combo_db_mode.setMaximumWidth(285)
        self.combo_db_mode.addItem("Server / Network MySQL (Remote)", "server")
        self.combo_db_mode.addItem("Local Desktop DB (localhost / 127.0.0.1)", "local")
        active_mode = infer_db_mode(curr_cfg.get("host", ""), curr_cfg.get("db_mode", ""))
        mode_idx = self.combo_db_mode.findData(active_mode)
        if mode_idx >= 0:
            self.combo_db_mode.setCurrentIndex(mode_idx)
        self._mode_flow.addWidget(_field_inline("Database Mode:", self.combo_db_mode))

        self.btn_preset_local = QPushButton("Use Local Desktop DB")
        self.btn_preset_local.setObjectName("btnSecondary")
        self.btn_preset_local.setFixedHeight(34)
        self.btn_preset_local.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_preset_local.setToolTip("Load saved local desktop preset from database_configurations")
        self.btn_preset_local.clicked.connect(self._apply_local_db_preset)
        self._mode_flow.addWidget(self.btn_preset_local)

        self.btn_preset_server = QPushButton("Use Server DB")
        self.btn_preset_server.setObjectName("btnSecondary")
        self.btn_preset_server.setFixedHeight(34)
        self.btn_preset_server.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_preset_server.setToolTip("Load saved server preset or Peer Sync target settings from database_configurations")
        self.btn_preset_server.clicked.connect(self._apply_server_db_preset)
        self._mode_flow.addWidget(self.btn_preset_server)
        grp_layout.addLayout(self._mode_flow)

        # Connection Parameters Flow Row (content-fitted boxes, wraps cleanly on narrow screens)
        self._conn_fields_flow = _FlowLayout(margin=0, h_spacing=10, v_spacing=10)

        # 1. Server Host / IP
        self.txt_host = QLineEdit(str(curr_cfg.get("host") or ""))
        self.txt_host.setFixedHeight(34)
        self.txt_host.setFixedWidth(120)
        self.txt_host.setPlaceholderText("Host / IP")

        # 2. Port
        self.spin_port = QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(int(curr_cfg.get("port", 3306)))
        self.spin_port.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_port.setFixedHeight(34)
        self.spin_port.setFixedWidth(105)

        # 3. Username
        self.txt_user = QLineEdit(str(curr_cfg.get("user", "")))
        self.txt_user.setFixedHeight(34)
        self.txt_user.setFixedWidth(88)
        self.txt_user.setPlaceholderText("Username")

        # 4. Password with toggle
        pw_box = QHBoxLayout()
        pw_box.setContentsMargins(0, 0, 0, 0)
        pw_box.setSpacing(4)
        self.txt_password = QLineEdit(str(curr_cfg.get("password", "")))
        self.txt_password.setFixedHeight(34)
        self.txt_password.setFixedWidth(98)
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_password.setPlaceholderText("Password")
        self.txt_password.setCursorPosition(0)
        self.btn_toggle_pw = QPushButton()
        self.btn_toggle_pw.setIcon(_svg_icon(SVG_EYE_ON, 15))
        self.btn_toggle_pw.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_toggle_pw.setToolTip("Show / Hide Password")
        self.btn_toggle_pw.setObjectName("btnTogglePw")
        self.btn_toggle_pw.clicked.connect(self._toggle_password_visibility)
        pw_box.addWidget(self.txt_password)
        pw_box.addWidget(self.btn_toggle_pw)

        # 5. Target Database (plain compact text input, no dropdown)
        curr_db = str(curr_cfg.get("database") or "")
        self.combo_database = _DbTextLineEdit(curr_db)
        self.combo_database.setFixedHeight(34)
        self.combo_database.setFixedWidth(118)
        self.combo_database.setPlaceholderText("Database name")
        self.combo_database.setCursorPosition(0)
        self.combo_database.setToolTip("Target database schema name")

        # 6. Peer Sync DB (plain compact text input, no dropdown)
        curr_peer = str(curr_cfg.get("sync_target_database") or "")
        self.combo_sync_peer_form = _DbTextLineEdit(curr_peer)
        self.combo_sync_peer_form.setFixedHeight(34)
        self.combo_sync_peer_form.setFixedWidth(96)
        self.combo_sync_peer_form.setPlaceholderText("Peer DB")
        self.combo_sync_peer_form.setCursorPosition(0)
        self.combo_sync_peer_form.setToolTip("Target peer database for duplex synchronization")

        for w_item in (
            _field_inline("Server Host / IP:", self.txt_host),
            _field_inline("Port:", self.spin_port),
            _field_inline("Username:", self.txt_user),
            _field_inline("Password:", pw_box, is_layout=True),
            _field_inline("Target Database:", self.combo_database),
            _field_inline("Peer Sync DB:", self.combo_sync_peer_form),
        ):
            self._conn_fields_flow.addWidget(w_item)
        grp_layout.addLayout(self._conn_fields_flow)

        # Bottom Action Buttons for Active Desktop DB (wrapping flow layout)
        btn_box = _FlowLayout(margin=0, h_spacing=8, v_spacing=6)

        self.btn_test_form = QPushButton("Test Connection")
        self.btn_test_form.setObjectName("btnSecondary")
        self.btn_test_form.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_test_form.setFixedHeight(34)
        self.btn_test_form.clicked.connect(self._test_form_connection)
        btn_box.addWidget(self.btn_test_form)

        self.btn_apply_connection = QPushButton("Save && Switch Database")
        self.btn_apply_connection.setIcon(_svg_icon(SVG_SAVE, 15))
        self.btn_apply_connection.setObjectName("btnApplyConnection")
        self.btn_apply_connection.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_apply_connection.setFixedHeight(34)
        self.btn_apply_connection.clicked.connect(self._apply_connection_change)
        btn_box.addWidget(self.btn_apply_connection)

        self.btn_reset = QPushButton("↺ Reset to Active")
        self.btn_reset.setObjectName("btnReset")
        self.btn_reset.setFixedHeight(34)
        self.btn_reset.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_reset.clicked.connect(self._reset_form_to_active)
        btn_box.addWidget(self.btn_reset)
        grp_layout.addLayout(btn_box)

        layout.addWidget(self.grp_form)

        # Remote / Peer Sync Server Card (content-fitted wrapping flow row)
        self.grp_peer = QGroupBox("Peer Sync Server Connection (Duplex Sync Target)")
        self.grp_peer.setObjectName("dbGroupBox")
        peer_layout = QVBoxLayout(self.grp_peer)
        peer_layout.setContentsMargins(12, 14, 12, 10)
        peer_layout.setSpacing(10)

        self._peer_fields_flow = _FlowLayout(margin=0, h_spacing=10, v_spacing=10)

        peer_host_val = str(curr_cfg.get("sync_target_host") or curr_cfg.get("host", ""))
        peer_port_val = int(curr_cfg.get("sync_target_port") or curr_cfg.get("port", 3306) or 3306)
        peer_user_val = str(curr_cfg.get("sync_target_user") or curr_cfg.get("user", ""))
        peer_pw_val = str(curr_cfg.get("sync_target_password") or curr_cfg.get("password", ""))

        self.txt_sync_host = QLineEdit(peer_host_val)
        self.txt_sync_host.setFixedHeight(34)
        self.txt_sync_host.setFixedWidth(120)
        self.txt_sync_host.setPlaceholderText("Sync Server Host / IP")

        self.spin_sync_port = QSpinBox()
        self.spin_sync_port.setRange(1, 65535)
        self.spin_sync_port.setValue(peer_port_val)
        self.spin_sync_port.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_sync_port.setFixedHeight(34)
        self.spin_sync_port.setFixedWidth(105)

        self.txt_sync_user = QLineEdit(peer_user_val)
        self.txt_sync_user.setFixedHeight(34)
        self.txt_sync_user.setFixedWidth(88)
        self.txt_sync_user.setPlaceholderText("Sync Username")

        sync_pw_box = QHBoxLayout()
        sync_pw_box.setContentsMargins(0, 0, 0, 0)
        sync_pw_box.setSpacing(4)
        self.txt_sync_password = QLineEdit(peer_pw_val)
        self.txt_sync_password.setFixedHeight(34)
        self.txt_sync_password.setFixedWidth(98)
        self.txt_sync_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_sync_password.setPlaceholderText("Sync Password")
        self.txt_sync_password.setCursorPosition(0)
        self.btn_toggle_sync_pw = QPushButton()
        self.btn_toggle_sync_pw.setIcon(_svg_icon(SVG_EYE_ON, 15))
        self.btn_toggle_sync_pw.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_toggle_sync_pw.setToolTip("Show / Hide Sync Password")
        self.btn_toggle_sync_pw.setObjectName("btnToggleSyncPw")
        self.btn_toggle_sync_pw.clicked.connect(self._toggle_sync_password_visibility)
        sync_pw_box.addWidget(self.txt_sync_password)
        sync_pw_box.addWidget(self.btn_toggle_sync_pw)

        self.combo_sync_database = _DbTextLineEdit(curr_peer)
        self.combo_sync_database.setFixedHeight(34)
        self.combo_sync_database.setFixedWidth(106)
        self.combo_sync_database.setPlaceholderText("Database name")
        self.combo_sync_database.setCursorPosition(0)
        self.combo_sync_database.setToolTip("Target database name on the peer sync MySQL server")

        # Keep Peer Sync DB field in active card and Database Name in Peer Sync card synchronized
        def _sync_peer_combo_from_card1(text: str):
            self.combo_sync_database.blockSignals(True)
            self.combo_sync_database.setCurrentText(text)
            self.combo_sync_database.blockSignals(False)

        def _sync_peer_combo_from_card2(text: str):
            self.combo_sync_peer_form.blockSignals(True)
            self.combo_sync_peer_form.setCurrentText(text)
            self.combo_sync_peer_form.blockSignals(False)

        self.combo_sync_peer_form.currentTextChanged.connect(_sync_peer_combo_from_card1)
        self.combo_sync_database.currentTextChanged.connect(_sync_peer_combo_from_card2)

        for w_item in (
            _field_inline("Sync Host / IP:", self.txt_sync_host),
            _field_inline("Port:", self.spin_sync_port),
            _field_inline("Username:", self.txt_sync_user),
            _field_inline("Password:", sync_pw_box, is_layout=True),
            _field_inline("Database Name:", self.combo_sync_database),
        ):
            self._peer_fields_flow.addWidget(w_item)
        peer_layout.addLayout(self._peer_fields_flow)

        row_peer_btns = _FlowLayout(margin=0, h_spacing=8, v_spacing=6)
        self.btn_test_peer = QPushButton("Test Peer")
        self.btn_test_peer.setObjectName("btnSecondary")
        self.btn_test_peer.setFixedHeight(34)
        self.btn_test_peer.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_test_peer.clicked.connect(self._test_peer_connection)
        row_peer_btns.addWidget(self.btn_test_peer)

        self.btn_save_peer = QPushButton("Save Peer Config")
        self.btn_save_peer.setObjectName("btnSecondary")
        self.btn_save_peer.setFixedHeight(34)
        self.btn_save_peer.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_save_peer.clicked.connect(self._save_peer_config)
        row_peer_btns.addWidget(self.btn_save_peer)
        peer_layout.addLayout(row_peer_btns)
        layout.addWidget(self.grp_peer)

        # Output Drive & Storage Configuration Card
        self.grp_storage = QGroupBox("Output Drive && Storage Configuration (PDF Save Root)")
        self.grp_storage.setObjectName("dbGroupBox")
        storage_layout = QVBoxLayout(self.grp_storage)
        storage_layout.setContentsMargins(12, 14, 12, 10)
        storage_layout.setSpacing(10)

        self._output_drive_box_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._output_drive_box_layout.setContentsMargins(0, 2, 0, 2)
        self._output_drive_box_layout.setSpacing(8)
        lbl_output_drive = QLabel("Output Drive / Root Path:")
        lbl_output_drive.setObjectName("formFieldLabel")
        self.txt_output_drive = QLineEdit(str(curr_cfg.get("output_drive") or get_output_drive() or ""))
        self.txt_output_drive.setFixedHeight(34)
        self.txt_output_drive.setMinimumWidth(200)
        self.txt_output_drive.setPlaceholderText("Enter shared drive or local root path (e.g. //server/share/OSM or D:/OSM)")
        self.txt_output_drive.setToolTip("Base drive or network share root used for saving scanned booklet PDFs ({Output Drive}/{ProjectId}/{PaperId}/copies)")
        self._output_drive_box_layout.addWidget(lbl_output_drive)
        self._output_drive_box_layout.addWidget(self.txt_output_drive, 1)
        storage_layout.addLayout(self._output_drive_box_layout)

        row_storage_btns = _FlowLayout(margin=0, h_spacing=8, v_spacing=6)

        self.btn_browse_output_drive = QPushButton("Browse...")
        self.btn_browse_output_drive.setObjectName("btnSecondary")
        self.btn_browse_output_drive.setFixedHeight(34)
        self.btn_browse_output_drive.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_browse_output_drive.clicked.connect(self._browse_output_drive)
        row_storage_btns.addWidget(self.btn_browse_output_drive)

        self.btn_test_output_drive = QPushButton("Test Drive")
        self.btn_test_output_drive.setObjectName("btnSecondary")
        self.btn_test_output_drive.setFixedHeight(34)
        self.btn_test_output_drive.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_test_output_drive.clicked.connect(self._test_output_drive)
        row_storage_btns.addWidget(self.btn_test_output_drive)

        self.btn_save_output_drive = QPushButton("Save Output Drive")
        self.btn_save_output_drive.setObjectName("btnSaveOutputDrive")
        self.btn_save_output_drive.setFixedHeight(34)
        self.btn_save_output_drive.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_save_output_drive.setStyleSheet("""
            QPushButton#btnSaveOutputDrive {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 700;
                font-size: 12.5px;
                padding: 6px 18px;
                border-radius: 6px;
                border: none;
            }
            QPushButton#btnSaveOutputDrive:hover {
                background-color: #0d655e;
            }
            QPushButton#btnSaveOutputDrive:pressed {
                background-color: #065f46;
            }
        """)
        self.btn_save_output_drive.clicked.connect(self._save_output_drive_config)
        row_storage_btns.addWidget(self.btn_save_output_drive)

        storage_layout.addLayout(row_storage_btns)
        layout.addWidget(self.grp_storage)

        # Connection Feedback Banner
        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setWordWrap(True)
        self.lbl_feedback.setVisible(False)
        self.lbl_feedback.setObjectName("dbFeedbackBanner")
        layout.addWidget(self.lbl_feedback)

        layout.addStretch()

        return w

    def _make_field_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("formFieldLabel")
        return lbl

    # -------------------------------------------------------------
    # Dynamic Theme Adaptation
    # -------------------------------------------------------------
    def _apply_theme_styles(self):
        is_dark = theme_manager.is_dark

        if is_dark:
            # DARK THEME PALETTE
            bg_panel = "#0f172a"
            bg_card = "#141e33"
            bg_card_inner = "#0b1220"
            border_color = "#1e293b"
            border_input = "#334155"
            border_focus = "#0f766e"
            text_primary = "#f8fafc"
            text_secondary = "#94a3b8"
            accent_blue = "#0f766e"
            accent_green = "#34d399"
            btn_sec_bg = "#1e293b"
            btn_sec_hover = "#334155"
            tab_hover_bg = "#334155"
            log_bg = "#080c14"
            tbl_hdr_bg = "#0b1220"
            info_bg = "rgba(15, 23, 42, 0.75)"
            info_border = "#2563eb"
            info_text = "#bfdbfe"
        else:
            # LIGHT THEME PALETTE
            bg_panel = "#ffffff"
            bg_card = "#f8fafc"
            bg_card_inner = "#ffffff"
            border_color = "#e2e8f0"
            border_input = "#cbd5e1"
            border_focus = "#0f766e"
            text_primary = "#0f172a"
            text_secondary = "#64748b"
            accent_blue = "#0f766e"
            accent_green = "#059669"
            btn_sec_bg = "#ffffff"
            btn_sec_hover = "#f1f5f9"
            tab_hover_bg = "#e2e8f0"
            log_bg = "#0f172a"
            tbl_hdr_bg = "#f1f5f9"
            info_bg = "#eff6ff"
            info_border = "#bfdbfe"
            info_text = "#1e40af"

        # Apply Comprehensive Adaptive Stylesheet
        self.setStyleSheet(f"""
            /* Top Header Card */
            #dbHeaderCard {{
                background-color: {bg_card};
                border: 1px solid {border_color};
                border-radius: 10px;
            }}
            #dbHeaderCard QLabel {{
                background-color: transparent;
                border: none;
            }}
            #dbHeaderTitle {{
                font-size: 17px;
                font-weight: 800;
                color: {text_primary};
            }}
            #dbHeaderSubtitle {{
                font-size: 12px;
                color: {text_secondary};
            }}

            /* Tab Widget */
            QTabWidget#dbSyncTabs::pane {{
                border: 1px solid {border_color};
                background: {bg_panel};
                border-radius: 8px;
            }}
            QTabBar::tab {{
                background: {bg_card};
                color: {text_secondary};
                font-weight: 700;
                font-size: 13px;
                padding: 10px 22px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 4px;
                border: 1px solid {border_color};
                border-bottom: none;
            }}
            QTabBar::tab:selected {{
                background: #0f766e;
                color: #ffffff;
                border-color: #0f766e;
            }}
            QTabBar::tab:selected:hover {{
                background: #0d655e;
                border-color: #0d655e;
            }}
            QTabBar::tab:hover:!selected {{
                background: {tab_hover_bg};
                color: {text_primary};
            }}

            /* Overview Cards */
            QFrame#statCard {{
                background-color: {bg_card};
                border: 1px solid {border_color};
                border-radius: 8px;
            }}
            QFrame#statCard QLabel {{
                background-color: transparent;
                border: none;
            }}
            #cardHeaderLabel {{
                font-size: 11px;
                font-weight: 800;
                color: {text_secondary};
                letter-spacing: 0.5px;
            }}
            #cardValuePrimary {{
                font-size: 16px;
                font-weight: 800;
                color: {text_primary};
                min-height: 22px;
            }}
            #cardValueSub {{
                font-size: 11px;
                color: {text_secondary};
                font-weight: 600;
            }}
            #cardValueSuccess {{
                font-size: 16px;
                font-weight: 800;
                color: {accent_green};
                min-height: 22px;
            }}
            #cardValueSubSuccess {{
                font-size: 11px;
                color: {accent_green};
                font-weight: 600;
            }}
            #cardValueAccent {{
                font-size: 15px;
                font-weight: 800;
                color: {accent_blue};
                min-height: 22px;
            }}

            /* Action Buttons */
            #btnPrimarySync {{
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 800;
                font-size: 13px;
                padding: 6px 22px;
                border-radius: 6px;
                border: none;
            }}
            #btnPrimarySync:hover {{
                background-color: #0d655e;
            }}
            #btnPrimarySync:disabled {{
                background-color: #64748b;
            }}

            #btnSecondary {{
                background-color: {btn_sec_bg};
                color: {text_primary};
                font-weight: 700;
                font-size: 12px;
                padding: 4px 14px;
                min-height: 0px;
                border-radius: 6px;
                border: 1px solid {border_input};
            }}
            #btnSecondary:hover {{
                background-color: {btn_sec_hover};
                border-color: {border_focus};
            }}

            #btnRefresh, #btnReset {{
                background-color: {btn_sec_bg};
                color: {text_secondary};
                font-weight: 600;
                font-size: 12px;
                padding: 4px 14px;
                min-height: 0px;
                border-radius: 6px;
                border: 1px solid {border_input};
            }}
            #btnRefresh:hover, #btnReset:hover {{
                background-color: {btn_sec_hover};
                color: {text_primary};
            }}

            QPushButton#btnDiscover, #btnDiscover,
            QPushButton#btnApplyConnection, #btnApplyConnection,
            QPushButton#btnSaveOutputDrive, #btnSaveOutputDrive {{
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 700;
                font-size: 12.5px;
                padding: 4px 16px;
                min-height: 0px;
                border-radius: 6px;
                border: none;
            }}
            QPushButton#btnDiscover:hover, #btnDiscover:hover,
            QPushButton#btnApplyConnection:hover, #btnApplyConnection:hover,
            QPushButton#btnSaveOutputDrive:hover, #btnSaveOutputDrive:hover {{
                background-color: #0d655e;
            }}
            QPushButton#btnDiscover:pressed, #btnDiscover:pressed,
            QPushButton#btnApplyConnection:pressed, #btnApplyConnection:pressed,
            QPushButton#btnSaveOutputDrive:pressed, #btnSaveOutputDrive:pressed {{
                background-color: #065f46;
            }}

            #btnTogglePw, #btnToggleSyncPw {{
                background-color: {btn_sec_bg};
                border: 1.5px solid {border_input};
                border-radius: 6px;
                padding: 0px;
                margin: 0px;
                min-height: 31px;
                max-height: 31px;
                min-width: 29px;
                max-width: 29px;
            }}
            #btnTogglePw:hover, #btnToggleSyncPw:hover {{
                background-color: {btn_sec_hover};
                border-color: {border_focus};
            }}

            /* Group Box */
            #dbGroupBox {{
                font-weight: 800;
                font-size: 13px;
                color: {text_primary};
                border: 1px solid {border_color};
                border-radius: 8px;
                margin-top: 14px;
                padding-top: 16px;
                background: {bg_panel};
            }}
            #dbGroupBox::title {{
                subcontrol-origin: margin;
                left: 14px;
                padding: 0 8px;
                color: {text_primary};
            }}

            /* Table Stats */
            #dbStatsTable {{
                background-color: {bg_card};
                color: {text_primary};
                border: 1px solid {border_color};
                border-radius: 6px;
                gridline-color: {border_color};
            }}
            #dbStatsTable QHeaderView::section {{
                background-color: {tbl_hdr_bg};
                color: {text_secondary};
                font-weight: 800;
                font-size: 11px;
                letter-spacing: 0.5px;
                padding: 8px 10px;
                border: none;
                border-bottom: 1.5px solid {border_color};
            }}
            #dbStatsTable::item {{
                padding: 4px 10px;
                color: {text_primary};
                font-size: 12px;
                border-bottom: 1px solid {border_color};
            }}
            #dbStatsTable::item:selected {{
                background-color: #0f766e;
                color: #ffffff;
            }}

            /* Activity Log */
            #dbLogView {{
                background-color: {log_bg};
                color: #f8fafc;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px;
                border: 1px solid {border_color};
                border-radius: 6px;
                padding: 10px;
                line-height: 1.5;
            }}

            /* Form Fields */
            #formFieldLabel {{
                font-size: 11.5px;
                font-weight: 700;
                color: {text_primary};
                background: transparent;
            }}
            QLineEdit, QComboBox, QSpinBox {{
                background-color: {bg_card_inner};
                color: {text_primary};
                border: 1.5px solid {border_input};
                border-radius: 6px;
                padding: 3px 8px;
                min-height: 24px;
                font-size: 12px;
            }}
            QComboBox {{
                padding: 3px 22px 3px 6px;
                min-height: 24px;
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 20px;
                border: none;
                background: transparent;
            }}
            QComboBox QLineEdit {{
                border: none;
                padding: 0px;
                margin: 0px;
                background: transparent;
                min-height: 20px;
            }}
            QSpinBox {{
                padding: 3px 22px 3px 8px;
            }}
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
                border-color: {border_focus};
            }}
            QComboBox QAbstractItemView {{
                background-color: {bg_card_inner};
                color: {text_primary};
                selection-background-color: #0f766e;
                selection-color: #ffffff;
                border: 1px solid {border_input};
                border-radius: 0px;
                padding: 2px;
                outline: none;
            }}
            QComboBox QAbstractItemView::item {{
                background-color: {bg_card_inner};
                color: {text_primary};
                padding: 5px 10px;
                min-height: 24px;
            }}
            QComboBox QAbstractItemView::item:selected,
            QComboBox QAbstractItemView::item:hover {{
                background-color: #0f766e;
                color: #ffffff;
            }}

            /* Info Banner */
            #dbInfoBanner {{
                background-color: {info_bg};
                border: 1px solid {info_border};
                border-radius: 8px;
            }}
            #dbInfoBanner QLabel#transparentLabel {{
                background: transparent;
                border: none;
            }}
            #dbInfoText {{
                color: {info_text};
                font-size: 12px;
                line-height: 1.4;
                background: transparent;
                border: none;
            }}
            #lblProgressMsg {{
                font-size: 11px;
                font-weight: 700;
                color: #0f766e;
            }}
            #dbProgressBar {{
                background-color: {border_color};
                border-radius: 4px;
            }}
            #dbProgressBar::chunk {{
                background-color: #0f766e;
                border-radius: 4px;
            }}
        """)

        # Explicit button styling to guarantee solid brand backgrounds inside scroll areas & across themes
        for combo_name in ("combo_db_mode",):
            combo = getattr(self, combo_name, None)
            if not isinstance(combo, QComboBox):
                continue
            view = combo.view()
            if view is not None:
                pal = view.palette()
                pal.setColor(QPalette.ColorRole.Base, QColor(bg_card_inner))
                pal.setColor(QPalette.ColorRole.Window, QColor(bg_card_inner))
                pal.setColor(QPalette.ColorRole.Text, QColor(text_primary))
                pal.setColor(QPalette.ColorRole.WindowText, QColor(text_primary))
                pal.setColor(QPalette.ColorRole.Highlight, QColor("#0f766e"))
                pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
                view.setPalette(pal)
                view.setAutoFillBackground(True)
                if view.viewport():
                    view.viewport().setPalette(pal)
                    view.viewport().setAutoFillBackground(True)
                container = view.parentWidget()
                if container is not None and container is not combo:
                    container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
                    container.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
                    container.setPalette(pal)
                    container.setAutoFillBackground(True)
                    container.setStyleSheet(
                        f"background-color: {bg_card_inner}; border: 1px solid {border_input}; border-radius: 0px;"
                    )
            if combo.isEditable() and combo.lineEdit() is not None:
                combo.lineEdit().setStyleSheet(
                    f"border: none; padding: 0px 2px; margin: 0px; background: transparent; color: {text_primary}; min-height: 0px;"
                )
                combo.lineEdit().setCursorPosition(0)

        self.btn_sync_now.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 800;
                font-size: 13px;
                padding: 6px 22px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
            QPushButton:disabled {
                background-color: #64748b;
            }
        """)

        self.btn_toggle_auto_sync.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_sec_bg};
                color: {text_primary};
                font-weight: 700;
                font-size: 12px;
                padding: 6px 18px;
                border-radius: 6px;
                border: 1px solid {border_input};
            }}
            QPushButton:hover {{
                background-color: {btn_sec_hover};
                border-color: {border_focus};
            }}
        """)

        self.btn_test_active.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_sec_bg};
                color: {text_primary};
                font-weight: 700;
                font-size: 12px;
                padding: 6px 18px;
                border-radius: 6px;
                border: 1px solid {border_input};
            }}
            QPushButton:hover {{
                background-color: {btn_sec_hover};
                border-color: {border_focus};
            }}
        """)

        self.btn_test_form.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_sec_bg};
                color: {text_primary};
                font-weight: 700;
                font-size: 12px;
                padding: 6px 18px;
                border-radius: 6px;
                border: 1px solid {border_input};
            }}
            QPushButton:hover {{
                background-color: {btn_sec_hover};
                border-color: {border_focus};
            }}
        """)

        btn_primary_action_qss = """
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 700;
                font-size: 12.5px;
                border-radius: 6px;
                border: none;
                padding: 6px 18px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
            QPushButton:pressed {
                background-color: #065f46;
            }
        """

        self.btn_apply_connection.setStyleSheet(btn_primary_action_qss)

        self.btn_reset.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_sec_bg};
                color: {text_secondary};
                font-weight: 600;
                font-size: 12px;
                padding: 6px 16px;
                border-radius: 6px;
                border: 1px solid {border_input};
            }}
            QPushButton:hover {{
                background-color: {btn_sec_hover};
                color: {text_primary};
            }}
        """)

        self.spin_port.setStyleSheet(f"""
            QSpinBox {{
                background-color: {bg_card_inner};
                color: {text_primary};
                border: 1.5px solid {border_input};
                border-radius: 6px;
                padding-right: 18px;
                font-size: 12px;
                font-weight: 600;
            }}
            QSpinBox:focus {{
                border-color: {border_focus};
            }}
            QSpinBox::up-button, QSpinBox::down-button {{
                width: 16px;
            }}
        """)

    # -------------------------------------------------------------
    # Logic & Event Handlers
    # -------------------------------------------------------------
    def _log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self.txt_log.append(f"[{ts}] {msg}")
        self.txt_log.verticalScrollBar().setValue(self.txt_log.verticalScrollBar().maximum())

    def _on_peer_database_changed(self, new_peer: str):
        clean_peer = new_peer.strip()
        if clean_peer and clean_peer != self.sync_service.peer_database_name:
            self.sync_service.set_peer_database(clean_peer)
            self._log(f"Target sync peer database set to '{clean_peer}'.")
            self._refresh_status()

    def _toggle_auto_sync(self):
        if self.sync_service.is_auto_sync_active:
            self.sync_service.stop_auto_sync()
            self.btn_toggle_auto_sync.setText("▶ Resume Auto-Sync")
            self._log("Automatic duplex synchronization paused.")
        else:
            self.sync_service.start_auto_sync()
            self.btn_toggle_auto_sync.setText("⏸ Pause Auto-Sync")
            self._log("Automatic duplex synchronization resumed.")
        self._refresh_status()

    def _on_auto_sync_received(self, result):
        if result and getattr(result, "total_changes", 0) > 0:
            QTimer.singleShot(0, lambda: self._refresh_status())
            QTimer.singleShot(0, lambda: self._log(f"Auto-Sync: {result.message}"))

    def _refresh_status(self):
        status = self.sync_service.get_sync_status()
        online = status.get("mysql_online", False)
        db_name = status.get("mysql_database", "")
        peer_name = status.get("peer_database", "")
        host = status.get("mysql_host", "")
        port = status.get("mysql_port", 3306)
        is_dark = theme_manager.is_dark
        is_auto_running = status.get("auto_sync_running", False)
        interval = status.get("auto_sync_interval", 60)
        last_res = status.get("last_result")

        if online:
            self.lbl_status_pill.setText(f"● Connected: {db_name} ⇄ {peer_name} ({host}:{port})")
            if is_dark:
                self.lbl_status_pill.setStyleSheet("""
                    background-color: #064e3b;
                    color: #34d399;
                    font-size: 12px;
                    font-weight: 700;
                    padding: 6px 14px;
                    border-radius: 14px;
                    border: 1px solid #059669;
                """)
            else:
                self.lbl_status_pill.setStyleSheet("""
                    background-color: #dcfce7;
                    color: #15803d;
                    font-size: 12px;
                    font-weight: 700;
                    padding: 6px 14px;
                    border-radius: 14px;
                    border: 1px solid #86efac;
                """)
        else:
            self.lbl_status_pill.setText(f"● Offline / Error: {host}:{port}")
            if is_dark:
                self.lbl_status_pill.setStyleSheet("""
                    background-color: #7f1d1d;
                    color: #fca5a5;
                    font-size: 12px;
                    font-weight: 700;
                    padding: 6px 14px;
                    border-radius: 14px;
                    border: 1px solid #dc2626;
                """)
            else:
                self.lbl_status_pill.setStyleSheet("""
                    background-color: #fee2e2;
                    color: #b91c1c;
                    font-size: 12px;
                    font-weight: 700;
                    padding: 6px 14px;
                    border-radius: 14px;
                    border: 1px solid #fca5a5;
                """)

        curr_cfg = get_db_config()
        mode_tag = "Local Desktop" if curr_cfg.get("db_mode") == "local" else "Network Server"
        out_drive = get_output_drive()
        self.lbl_active_db_name.setText(f"{db_name} ⇄ {peer_name}")
        self.lbl_active_db_host.setText(f"{host}:{port} ({mode_tag}) • Drive: {out_drive}")

        counts = status.get("table_counts", {})
        total_rec = sum(counts.values())

        # Update Card 2: Stats
        if last_res:
            self.lbl_total_records.setText(f"↓ {last_res.total_pulled} Pulled | ↑ {last_res.total_pushed} Pushed")
            self.lbl_verified_status.setText(f"{total_rec} local records in sync")
        else:
            self.lbl_total_records.setText(f"{total_rec} Records")
            self.lbl_verified_status.setText("✓ Schema & tables active")

        # Update Card 3: Auto-sync
        if is_auto_running:
            self.lbl_last_sync_time.setText(f"Active (Every {interval}s)")
            self.btn_toggle_auto_sync.setText("Pause Auto-Sync")
        else:
            self.lbl_last_sync_time.setText("Auto-Sync Paused")
            self.btn_toggle_auto_sync.setText("Resume Auto-Sync")

        self.lbl_last_sync_mode.setText(f"Last sync: {status.get('last_synced_at', 'Just now')}")

        # Update peer field if needed
        cur_peer_text = self.combo_peer_db.currentText()
        if not cur_peer_text or cur_peer_text != peer_name:
            self.combo_peer_db.blockSignals(True)
            self.combo_peer_db.setCurrentText(peer_name)
            self.combo_peer_db.blockSignals(False)

        peer_counts = last_res.peer_counts if last_res else {}
        self._populate_table_stats(counts, peer_counts)
        self._log(f"Status refreshed: {db_name} ⇄ {peer_name} on {host}:{port} ({total_rec} local records).")

    def _populate_table_stats(self, counts: Dict[str, int], peer_counts: Optional[Dict[str, int]] = None):
        table_meta = [
            ("Layouts & OCR Models", "template_configuration"),
            ("Subject Master", "subjects"),
            ("Question Papers & Codes", "papers"),
            ("Unique Code Rules", "barcode_configuration"),
            ("Projects Directory", "projects"),
            ("Project Configurations", "project_configuration"),
            ("Roles & Security Permissions", "roles"),
            ("System Users Directory", "users"),
            ("Scanned Booklet Records (Scripts)", "pdf_records"),
            ("Physical Scanning Machines", "ScanningMachines"),
        ]

        is_dark = theme_manager.is_dark
        text_color = QColor("#f8fafc" if is_dark else "#0f172a")
        tbl_color = QColor("#94a3b8" if is_dark else "#64748b")
        count_color = QColor("#0f766e" if is_dark else "#0f766e")
        peer_color = QColor("#a78bfa" if is_dark else "#7c3aed")
        verified_color = QColor("#34d399" if is_dark else "#059669")
        sync_color = QColor("#fbbf24" if is_dark else "#d97706")

        self.table_stats.setRowCount(len(table_meta))
        for row, (desc, tbl) in enumerate(table_meta):
            loc_cnt = counts.get("unique_code_configurations", counts.get(tbl, 0)) if tbl == "barcode_configuration" else counts.get(tbl, 0)
            peer_cnt = (peer_counts or {}).get(tbl, loc_cnt)

            if loc_cnt == peer_cnt:
                status_text = "In-Sync"
                status_fg = verified_color
            else:
                status_text = "Synced"
                status_fg = sync_color

            item_desc = QTableWidgetItem(desc)
            item_desc.setForeground(text_color)
            item_desc.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))

            tbl_display = f"{tbl} ➔ scripts" if tbl == "pdf_records" else tbl
            item_tbl = QTableWidgetItem(tbl_display)
            item_tbl.setForeground(tbl_color)
            item_tbl.setFont(QFont("Consolas", 9))

            item_loc = QTableWidgetItem(f"{loc_cnt}")
            item_loc.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_loc.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            item_loc.setForeground(count_color)

            item_peer = QTableWidgetItem(f"{peer_cnt}")
            item_peer.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_peer.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            item_peer.setForeground(peer_color)

            item_status = QTableWidgetItem(status_text)
            item_status.setForeground(status_fg)
            item_status.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            item_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            self.table_stats.setItem(row, 0, item_desc)
            self.table_stats.setItem(row, 1, item_tbl)
            self.table_stats.setItem(row, 2, item_loc)
            self.table_stats.setItem(row, 3, item_peer)
            self.table_stats.setItem(row, 4, item_status)

    def _start_sync(self):
        if self.worker and self.worker.isRunning():
            return

        target_peer = self.combo_peer_db.currentText().strip() or self.sync_service.peer_database_name
        self.btn_sync_now.setEnabled(False)
        self.btn_sync_now.setText("Duplex Syncing...")
        self.progress_container.setVisible(True)
        self.progress_bar.setValue(0)
        self.lbl_progress_msg.setText(f"Synchronizing bidirectionally with '{target_peer}'...")
        self._log(f"Initiating duplex synchronization with peer database '{target_peer}'...")

        self.worker = SyncWorker(self, peer_database=target_peer)
        self.worker.progress_step.connect(self._on_sync_progress)
        self.worker.sync_done.connect(self._on_sync_finished)
        self.worker.start()

    def _on_sync_progress(self, msg: str, cur: int, total: int):
        self.lbl_progress_msg.setText(msg)
        pct = int((cur / max(total, 1)) * 100)
        self.progress_bar.setValue(pct)
        self._log(f"[{cur}/{total}] {msg}")

    def _on_sync_finished(self, result: SyncResult):
        self.btn_sync_now.setEnabled(True)
        self.btn_sync_now.setText("Duplex Sync Now (Bidirectional)")
        self.progress_container.setVisible(False)

        self._refresh_status()
        self.sync_completed.emit(result)

        if result.success:
            self._log(f"✓ {result.message} (Time: {result.duration_seconds}s)")
            QMessageBox.information(
                self,
                "Duplex Synchronization Succeeded",
                f"Duplex Synchronization Completed Successfully!\n\n"
                f"• Active Database: {result.database}\n"
                f"• Peer Database: {result.peer_database}\n"
                f"• Pulled from Peer: {result.total_pulled} record(s)\n"
                f"• Pushed to Peer: {result.total_pushed} record(s)\n"
                f"• Total Verified Local Records: {sum(result.table_counts.values())}\n"
                f"• Duration: {result.duration_seconds}s\n\n"
                f"All projects, templates, configurations, and records are in sync."
            )
        else:
            self._log(f"[FAIL] Duplex Sync Error: {result.message}")
            details_str = ""
            if result.errors:
                details_str = "\n\nWarning Details:\n" + "\n".join(f"• {e}" for e in result.errors[:5])
                if len(result.errors) > 5:
                    details_str += f"\n• ... and {len(result.errors) - 5} more."
            QMessageBox.warning(
                self,
                "Synchronization Warning",
                f"Duplex synchronization encountered an issue:\n\n{result.message}{details_str}"
            )

    def _test_active_connection(self):
        self.btn_test_active.setEnabled(False)
        self.btn_test_active.setText("Testing...")
        self._log("Testing current database connection...")

        def _do_test():
            ok, msg = self.sync_service.is_mysql_available()
            self.btn_test_active.setEnabled(True)
            self.btn_test_active.setText("Test Connection")
            self._refresh_status()
            if ok:
                self._log(f"✓ Connection test passed: {msg}")
                QMessageBox.information(self, "Connection Active", f"MySQL database is reachable and active:\n\n{msg}")
            else:
                self._log(f"[FAIL] Connection test failed: {msg}")
                QMessageBox.critical(self, "Connection Error", f"Unable to reach MySQL database:\n\n{msg}")

        QTimer.singleShot(150, _do_test)

    def _toggle_password_visibility(self):
        if self.txt_password.echoMode() == QLineEdit.EchoMode.Password:
            self.txt_password.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_toggle_pw.setIcon(_svg_icon(SVG_EYE_OFF, 16))
        else:
            self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_toggle_pw.setIcon(_svg_icon(SVG_EYE_ON, 16))

    def _toggle_sync_password_visibility(self):
        if self.txt_sync_password.echoMode() == QLineEdit.EchoMode.Password:
            self.txt_sync_password.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_toggle_sync_pw.setIcon(_svg_icon(SVG_EYE_OFF, 16))
        else:
            self.txt_sync_password.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_toggle_sync_pw.setIcon(_svg_icon(SVG_EYE_ON, 16))

    def _show_feedback(self, message: str, success: bool = True):
        is_dark = theme_manager.is_dark
        self.lbl_feedback.setVisible(True)
        self.lbl_feedback.setText(message)
        if success:
            if is_dark:
                self.lbl_feedback.setStyleSheet("background-color: #064e3b; color: #34d399; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #059669;")
            else:
                self.lbl_feedback.setStyleSheet("background-color: #ecfdf5; color: #047857; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #86efac;")
        else:
            if is_dark:
                self.lbl_feedback.setStyleSheet("background-color: #7f1d1d; color: #fca5a5; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #dc2626;")
            else:
                self.lbl_feedback.setStyleSheet("background-color: #fef2f2; color: #b91c1c; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #fca5a5;")

    def _load_effective_db_config(self, config_name: str = "active") -> Dict[str, Any]:
        """Loads stored config from database_configurations table when available, falling back to DB_CONFIG."""
        db_row = None
        try:
            db = getattr(getattr(self, "sync_service", None), "db", None)
            getter = getattr(db, "get_database_configuration", None) if db else None
            if callable(getter):
                res = getter(config_name)
                if isinstance(res, dict) and res:
                    db_row = res
        except Exception:
            db_row = None
        if db_row:
            return db_row
        return get_db_config() if config_name == "active" else {}

    def _apply_local_db_preset(self):
        """Populates active DB fields from saved local_preset in database_configurations while preserving Peer Sync."""
        curr_host = self.txt_host.text().strip()
        if curr_host and curr_host not in ("127.0.0.1", "localhost", "::1") and not self.txt_sync_host.text().strip():
            self.txt_sync_host.setText(curr_host)
            self.spin_sync_port.setValue(self.spin_port.value())
            self.txt_sync_user.setText(self.txt_user.text().strip())
            self.txt_sync_password.setText(self.txt_password.text())

        idx = self.combo_db_mode.findData("local")
        if idx >= 0:
            self.combo_db_mode.setCurrentIndex(idx)

        local_cfg = self._load_effective_db_config("local_preset")
        if isinstance(local_cfg, dict) and local_cfg:
            if local_cfg.get("host"):
                self.txt_host.setText(str(local_cfg.get("host")))
            if local_cfg.get("port"):
                self.spin_port.setValue(int(local_cfg.get("port")))
            if local_cfg.get("user") is not None:
                self.txt_user.setText(str(local_cfg.get("user") or ""))
            if local_cfg.get("password") is not None:
                self.txt_password.setText(str(local_cfg.get("password") or ""))
            if local_cfg.get("database"):
                self.combo_database.setCurrentText(str(local_cfg.get("database")))
        else:
            self.txt_host.setText("127.0.0.1")
            if not self.spin_port.value():
                self.spin_port.setValue(3306)

        self._show_feedback(
            "Local Desktop DB settings loaded. Verify credentials, click 'Test Connection', then 'Save & Switch Database'.",
            success=True,
        )

    def _apply_server_db_preset(self):
        """Populates active DB fields from server_preset in database_configurations or Peer Sync settings."""
        idx = self.combo_db_mode.findData("server")
        if idx >= 0:
            self.combo_db_mode.setCurrentIndex(idx)
        srv_cfg = self._load_effective_db_config("server_preset")
        srv_host = (
            str(srv_cfg.get("host") or "").strip()
            or self.txt_sync_host.text().strip()
            or str(DEFAULT_DB_CONFIG.get("sync_target_host") or DEFAULT_DB_CONFIG.get("host") or "")
        )
        srv_port = (
            int(srv_cfg.get("port") or 0)
            or self.spin_sync_port.value()
            or int(DEFAULT_DB_CONFIG.get("sync_target_port") or DEFAULT_DB_CONFIG.get("port") or 3306)
        )
        srv_user = (
            str(srv_cfg.get("user") or "").strip()
            or self.txt_sync_user.text().strip()
            or str(DEFAULT_DB_CONFIG.get("sync_target_user") or DEFAULT_DB_CONFIG.get("user") or "")
        )
        srv_pw = (
            srv_cfg.get("password")
            if srv_cfg.get("password") not in (None, "")
            else (self.txt_sync_password.text() or str(DEFAULT_DB_CONFIG.get("sync_target_password") or DEFAULT_DB_CONFIG.get("password") or ""))
        )
        srv_db = str(srv_cfg.get("database") or "").strip()
        if srv_host:
            self.txt_host.setText(srv_host)
        self.spin_port.setValue(srv_port)
        if srv_user:
            self.txt_user.setText(srv_user)
        if srv_pw is not None:
            self.txt_password.setText(str(srv_pw))
        if srv_db:
            self.combo_database.setCurrentText(srv_db)
        self._show_feedback(
            f"Server DB settings loaded ({self.txt_host.text().strip()}:{self.spin_port.value()}). Click 'Test Connection' or 'Save & Switch Database'.",
            success=True,
        )

    def _test_peer_connection(self):
        host = self.txt_sync_host.text().strip() or self.txt_host.text().strip()
        port = self.spin_sync_port.value()
        user = self.txt_sync_user.text().strip() or self.txt_user.text().strip()
        pw = self.txt_sync_password.text() or self.txt_password.text()
        peer_db = (
            self.combo_sync_database.currentText().strip()
            if hasattr(self, "combo_sync_database")
            else ""
        ) or self.combo_sync_peer_form.currentText().strip()

        self.btn_test_peer.setEnabled(False)
        self.btn_test_peer.setText("Testing...")

        def _do_test():
            ok, msg, dbs = self.sync_service.test_connection(host, port, user, pw, database=peer_db)
            self.btn_test_peer.setEnabled(True)
            self.btn_test_peer.setText("Test Peer")
            if ok and dbs:
                cur_peer = (
                    self.combo_sync_database.currentText().strip()
                    if hasattr(self, "combo_sync_database")
                    else ""
                ) or self.combo_sync_peer_form.currentText()
                for combo in (self.combo_sync_peer_form, getattr(self, "combo_sync_database", None)):
                    if not isinstance(combo, QComboBox):
                        continue
                    combo.blockSignals(True)
                    combo.clear()
                    for d in dbs:
                        combo.addItem(d)
                    combo.setCurrentText(cur_peer)
                    combo.blockSignals(False)
            self._show_feedback(("✓ Peer: " if ok else "[FAIL] Peer: ") + msg, success=ok)
            self._log(("✓ Peer test passed: " if ok else "[FAIL] Peer test failed: ") + msg)
            if ok:
                QMessageBox.information(self, "Peer Connection Successful", msg)
            else:
                QMessageBox.warning(self, "Peer Connection Failed", msg)

        QTimer.singleShot(100, _do_test)

    def _save_peer_config(self):
        host = self.txt_sync_host.text().strip()
        port = self.spin_sync_port.value()
        user = self.txt_sync_user.text().strip()
        pw = self.txt_sync_password.text()
        peer_db = (
            self.combo_sync_database.currentText().strip()
            if hasattr(self, "combo_sync_database")
            else ""
        ) or self.combo_sync_peer_form.currentText().strip()
        if not host or not user or not peer_db:
            QMessageBox.warning(self, "Input Error", "Sync Host, Username, and Database Name are required.")
            return
        ok = self.sync_service.set_sync_peer_config(host, port, user, pw, peer_db)
        if ok:
            try:
                db = getattr(getattr(self, "sync_service", None), "db", None)
                saver = getattr(db, "save_database_configuration", None) if db else None
                if callable(saver):
                    saver(get_db_config(), config_name="active")
            except Exception:
                pass
            self._refresh_status()
            self._show_feedback(f"✓ Peer sync server saved: '{peer_db}' on {host}:{port}", success=True)
            self._log(f"✓ Saved peer sync config: {peer_db}@{host}:{port}")
            self.connection_changed.emit(get_db_config())
            QMessageBox.information(self, "Peer Config Saved", f"Peer sync server updated to '{peer_db}' ({host}:{port}).")
        else:
            QMessageBox.warning(self, "Save Error", "Failed to save peer sync configuration.")

    def _browse_output_drive(self):
        current = self.txt_output_drive.text().strip() or get_output_drive()
        start_dir = current if os.path.exists(current) else os.getcwd()
        chosen = QFileDialog.getExistingDirectory(self, "Select Output Drive / Storage Root", start_dir)
        if chosen:
            self.txt_output_drive.setText(normalize_output_drive(chosen))

    def _test_output_drive(self):
        drive = normalize_output_drive(self.txt_output_drive.text().strip())
        if not drive:
            QMessageBox.warning(self, "Input Error", "Please enter or browse an Output Drive path.")
            return
        self.txt_output_drive.setText(drive)
        exists = os.path.exists(drive)
        writable = os.access(drive, os.W_OK) if exists else False
        unsaved_hint = " Click 'Save Output Drive' to apply this path." if drive != get_output_drive() else ""
        if exists and writable:
            msg = f"Output Drive '{drive}' is reachable and writable.{unsaved_hint}"
            self._show_feedback(f"✓ {msg}", success=True)
            QMessageBox.information(self, "Drive Reachable", msg)
        elif exists:
            msg = f"Output Drive '{drive}' exists, but write permission could not be verified.{unsaved_hint}"
            self._show_feedback(f"⚠ {msg}", success=True)
            QMessageBox.information(self, "Drive Reachable", msg)
        else:
            msg = f"Path '{drive}' is not currently accessible from this machine. You can still save it if it will be mounted later."
            self._show_feedback(f"[WARN] {msg}", success=False)
            QMessageBox.warning(self, "Drive Not Accessible", msg)

    def _save_output_drive_config(self):
        drive = normalize_output_drive(self.txt_output_drive.text().strip())
        if not drive:
            QMessageBox.warning(self, "Input Error", "Output Drive path cannot be empty.")
            return
        self.txt_output_drive.setText(drive)
        if save_output_drive(drive):
            try:
                db = getattr(getattr(self, "sync_service", None), "db", None)
                if db and hasattr(db, "save_database_configuration"):
                    db.save_database_configuration(get_db_config(), config_name="active")
                if db and hasattr(db, "update_all_project_output_folders"):
                    db.update_all_project_output_folders(drive)
            except Exception:
                pass
            self._refresh_status()
            self._show_feedback(f"✓ Output Drive configured: {drive}", success=True)
            self._log(f"✓ Saved configurable Output Drive: {drive}")
            self.output_drive_changed.emit(drive)
            self.connection_changed.emit({"output_drive": drive})
            QMessageBox.information(
                self,
                "Output Drive Saved",
                f"Output Drive updated successfully!\n\n"
                f"• Configured Output Drive: {drive}\n"
                f"• Booklet PDFs Path Pattern: {drive}/{{ProjectId}}/{{PaperId}}/copies"
            )
        else:
            QMessageBox.warning(self, "Save Error", "Failed to save Output Drive configuration.")

    def _test_form_connection(self):
        host = self.txt_host.text().strip()
        port = self.spin_port.value()
        user = self.txt_user.text().strip()
        pw = self.txt_password.text()
        db = self.combo_database.currentText().strip()

        self.btn_test_form.setEnabled(False)
        self.btn_test_form.setText("Testing...")
        is_dark = theme_manager.is_dark

        def _do_test():
            ok, msg, dbs = self.sync_service.test_connection(host, port, user, pw, database=db)
            self.btn_test_form.setEnabled(True)
            self.btn_test_form.setText("Test Connection")
            self.lbl_feedback.setVisible(True)

            if ok:
                if dbs and isinstance(self.combo_database, QComboBox):
                    self._discovered_databases = dbs
                    cur_text = self.combo_database.currentText()
                    self.combo_database.blockSignals(True)
                    self.combo_database.clear()
                    for d in dbs:
                        self.combo_database.addItem(d)
                    idx = self.combo_database.findText(cur_text)
                    if idx != -1:
                        self.combo_database.setCurrentIndex(idx)
                    else:
                        self.combo_database.setCurrentText(cur_text)
                    self.combo_database.blockSignals(False)

                self.lbl_feedback.setText(f"✓ {msg}")
                if is_dark:
                    self.lbl_feedback.setStyleSheet("background-color: #064e3b; color: #34d399; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #059669;")
                else:
                    self.lbl_feedback.setStyleSheet("background-color: #ecfdf5; color: #047857; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #86efac;")
                self._log(f"✓ Test connection successful: {msg}")
                QMessageBox.information(self, "Connection Successful", msg)
            else:
                self.lbl_feedback.setText(f"[FAIL] {msg}")
                if is_dark:
                    self.lbl_feedback.setStyleSheet("background-color: #7f1d1d; color: #fca5a5; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #dc2626;")
                else:
                    self.lbl_feedback.setStyleSheet("background-color: #fef2f2; color: #b91c1c; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #fca5a5;")
                self._log(f"[FAIL] Test connection failed: {msg}")
                QMessageBox.warning(self, "Connection Test Failed", msg)

        QTimer.singleShot(100, _do_test)

    def _apply_connection_change(self):
        host = self.txt_host.text().strip()
        port = self.spin_port.value()
        user = self.txt_user.text().strip()
        pw = self.txt_password.text()
        target_db = self.combo_database.currentText().strip()
        is_dark = theme_manager.is_dark

        if not host or not user or not target_db:
            QMessageBox.warning(self, "Input Error", "Host, Username, and Target Database are required.")
            return

        confirm = QMessageBox.question(
            self,
            "Switch Database",
            f"Are you sure you want to switch the active database to:\n\n"
            f"• Database: {target_db}\n"
            f"• Host: {host}:{port}\n"
            f"• User: {user}\n\n"
            f"The application will connect to '{target_db}' and ensure all required schemas exist.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        self.btn_apply_connection.setEnabled(False)
        self.btn_apply_connection.setText("Switching Database...")
        QApplication.processEvents()

        ok, msg = self.sync_service.change_database_connection(host, port, user, pw, target_db)
        self.btn_apply_connection.setEnabled(True)
        self.btn_apply_connection.setText("Save && Switch Database")

        if ok:
            # Save selected mode, peer sync server settings, and output drive alongside active DB
            target_peer = (
                self.combo_sync_database.currentText().strip()
                if hasattr(self, "combo_sync_database")
                else ""
            ) or self.combo_sync_peer_form.currentText().strip()
            sync_host = self.txt_sync_host.text().strip()
            sync_port = self.spin_sync_port.value()
            sync_user = self.txt_sync_user.text().strip()
            sync_pw = self.txt_sync_password.text()
            if sync_host and sync_user:
                self.sync_service.set_sync_peer_config(sync_host, sync_port, sync_user, sync_pw, target_peer)
            elif target_peer and target_peer != target_db:
                self.sync_service.set_peer_database(target_peer)

            out_drive = normalize_output_drive(self.txt_output_drive.text().strip()) if hasattr(self, "txt_output_drive") else ""
            cfg_patch = {"db_mode": self.combo_db_mode.currentData() or infer_db_mode(host)}
            if out_drive:
                cfg_patch["output_drive"] = out_drive
            save_db_config(cfg_patch)
            if out_drive:
                try:
                    db = getattr(getattr(self, "sync_service", None), "db", None)
                    if db and hasattr(db, "update_all_project_output_folders"):
                        db.update_all_project_output_folders(out_drive)
                except Exception:
                    pass

            self._log(f"✓ Database switched to '{target_db}' on {host}:{port}")
            self._refresh_status()
            self._show_feedback(f"✓ Active database switched to '{target_db}' ({host}:{port})", success=True)

            new_cfg = get_db_config()
            if out_drive:
                self.output_drive_changed.emit(out_drive)
            self.connection_changed.emit(new_cfg)

            QMessageBox.information(
                self,
                "Database Switched",
                f"Successfully switched database connection!\n\n"
                f"• Active Database: {target_db}\n"
                f"• Peer Sync Database: {target_peer or self.sync_service.peer_database_name}\n"
                f"• Server: {host}:{port}\n"
                f"• Schema: Verified & Ready\n\n"
                f"The application is now actively operating on '{target_db}'."
            )
            # Switch back to sync tab
            self.tabs.setCurrentIndex(0)
        else:
            self._log(f"[FAIL] Failed to switch database: {msg}")
            self.lbl_feedback.setVisible(True)
            self.lbl_feedback.setText(f"[FAIL] Failed to switch database: {msg}")
            if is_dark:
                self.lbl_feedback.setStyleSheet("background-color: #7f1d1d; color: #fca5a5; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #dc2626;")
            else:
                self.lbl_feedback.setStyleSheet("background-color: #fef2f2; color: #b91c1c; padding: 10px; border-radius: 6px; font-weight: 700; border: 1px solid #fca5a5;")
            QMessageBox.critical(self, "Database Switch Failed", f"Could not switch database:\n\n{msg}")

    def _reset_form_to_active(self):
        curr_cfg = self._load_effective_db_config("active")
        self.txt_host.setText(str(curr_cfg.get("host") or ""))
        self.spin_port.setValue(int(curr_cfg.get("port", 3306) or 3306))
        self.txt_user.setText(str(curr_cfg.get("user") or ""))
        self.txt_password.setText(str(curr_cfg.get("password") or ""))
        curr_db = str(curr_cfg.get("database") or "")
        self.combo_database.setCurrentText(curr_db)
        curr_peer = str(curr_cfg.get("sync_target_database") or "")
        self.combo_sync_peer_form.setCurrentText(curr_peer)
        if hasattr(self, "combo_sync_database"):
            self.combo_sync_database.setCurrentText(curr_peer)
        if hasattr(self, "combo_db_mode"):
            mode_idx = self.combo_db_mode.findData(infer_db_mode(curr_cfg.get("host", ""), curr_cfg.get("db_mode", "")))
            if mode_idx >= 0:
                self.combo_db_mode.setCurrentIndex(mode_idx)
        if hasattr(self, "txt_sync_host"):
            self.txt_sync_host.setText(str(curr_cfg.get("sync_target_host") or curr_cfg.get("host") or ""))
            self.spin_sync_port.setValue(int(curr_cfg.get("sync_target_port") or curr_cfg.get("port", 3306) or 3306))
            self.txt_sync_user.setText(str(curr_cfg.get("sync_target_user") or curr_cfg.get("user") or ""))
            self.txt_sync_password.setText(str(curr_cfg.get("sync_target_password") or curr_cfg.get("password") or ""))
        if hasattr(self, "txt_output_drive"):
            self.txt_output_drive.setText(str(curr_cfg.get("output_drive") or get_output_drive() or ""))
        self.lbl_feedback.setVisible(False)


# =============================================================================
# Standalone Modal Dialog Wrapper
# =============================================================================
class DatabaseSyncDialog(QDialog):
    """Modal dialog wrapper for DatabaseSyncWidget."""
    sync_completed = pyqtSignal(object)
    connection_changed = pyqtSignal(dict)
    output_drive_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Database Synchronization & Connection - OSM Scanner Studio")
        self.setMinimumSize(640, 480)
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None
        target_w = min(1040, avail.width() - 40) if avail else 1040
        target_h = min(720, avail.height() - 40) if avail else 720
        self.resize(max(640, target_w), max(480, target_h))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.sync_widget = DatabaseSyncWidget(self)
        self.sync_widget.sync_completed.connect(self.sync_completed.emit)
        self.sync_widget.connection_changed.connect(self.connection_changed.emit)
        self.sync_widget.output_drive_changed.connect(self.output_drive_changed.emit)
        layout.addWidget(self.sync_widget, 1)

        # Footer close button
        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_close = QPushButton("Close")
        self.btn_close.setFixedSize(110, 38)
        self.btn_close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_close.clicked.connect(self.accept)
        btn_box.addWidget(self.btn_close)
        layout.addLayout(btn_box)

        self._style_dialog()

    def _style_dialog(self):
        is_dark = theme_manager.is_dark
        if is_dark:
            self.setStyleSheet("""
                QDialog {
                    background-color: #0b1120;
                }
            """)
            self.btn_close.setStyleSheet("""
                QPushButton {
                    background-color: #1e293b;
                    border: 1px solid #475569;
                    border-radius: 6px;
                    font-weight: 700;
                    color: #f8fafc;
                    font-size: 13px;
                }
                QPushButton:hover {
                    background-color: #334155;
                    border-color: #0f766e;
                }
            """)
        else:
            self.setStyleSheet("""
                QDialog {
                    background-color: #f1f5f9;
                }
            """)
            self.btn_close.setStyleSheet("""
                QPushButton {
                    background-color: #ffffff;
                    border: 1.5px solid #cbd5e1;
                    border-radius: 6px;
                    font-weight: 700;
                    color: #334155;
                    font-size: 13px;
                }
                QPushButton:hover {
                    background-color: #f8fafc;
                    border-color: #94a3b8;
                }
            """)
