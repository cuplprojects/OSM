"""
Table Pagination & Paginated Table Container for OSM Application.
Mirrors the web version's TablePagination.jsx with exact top and bottom pagination controls,
page size selection, go-to-page input, and header column sorting indicators.
"""

from typing import Optional, Dict, Any, List
from PyQt6.QtCore import Qt, QTimer, QRect, QPoint, pyqtSignal
from PyQt6.QtGui import QFont, QIntValidator, QPainter, QColor, QPalette
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QFrame, QTableWidget, QHeaderView, QSizePolicy,
    QStyleOption, QStyleOptionHeader, QStyle, QDialog, QScrollArea, QStyledItemDelegate, QAbstractItemView
)

from services.table_service import TableService
from .icons import get_svg_icon, SVG_CHEVRON_LEFT, SVG_CHEVRON_RIGHT, SVG_FILTER_FUNNEL


class TableItemDelegate(QStyledItemDelegate):
    """
    Standard delegate for paginated tables:
    Preserves custom cell foreground colors (e.g. green for Synced/Valid, orange for Pending,
    red for Allocated/Error) even when rows are selected, while maintaining crisp #0f172a
    text for normal cells over the light mint selection background.
    """
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        fg = index.data(Qt.ItemDataRole.ForegroundRole)
        if fg:
            option.palette.setBrush(QPalette.ColorRole.HighlightedText, fg)


class TablePaginationWidget(QFrame):
    """
    Standardized custom pagination control matching Web OSM TablePagination.jsx.
    Supports top or bottom layout, 'Showing X–Y of Z' counter, Prev/Next buttons,
    interactive page number pills, 'Go to' page jump, and page size dropdown.
    Both top and bottom have complete detailed controls matching the web portal.
    """

    def __init__(
        self,
        table_service: TableService,
        position: str = "bottom",  # "top" or "bottom"
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.table_service = table_service
        self.position = position.lower()
        self._block_updates = False

        self._setup_ui()
        self._bind_signals()
        self.refresh()

    def paintEvent(self, event):
        opt = QStyleOption()
        opt.initFrom(self)
        p = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, p, self)
        super().paintEvent(event)

    def _setup_ui(self):
        self.setObjectName("osmTablePagination")
        self.setFixedHeight(38)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # Style matching Web OSM TablePagination.jsx - attached directly to table
        if self.position == "top":
            border_css = "border: none; border-bottom: 1px solid #cbd5e1; border-top-left-radius: 7px; border-top-right-radius: 7px;"
        else:
            border_css = "border: none; border-top: 1px solid #cbd5e1; border-bottom-left-radius: 7px; border-bottom-right-radius: 7px;"

        self.setStyleSheet(f"""
            QFrame#osmTablePagination, QWidget#osmTablePagination {{
                background-color: #ffffff;
                {border_css}
            }}
            QLabel {{
                color: #4b5563;
                font-size: 11px;
            }}
            QPushButton {{
                border-radius: 6px;
                font-size: 11px;
                font-weight: 600;
            }}
            QComboBox {{
                background-color: #ffffff;
                border: 1px solid #e5e7eb;
                border-radius: 6px;
                padding: 2px 6px;
                font-size: 11px;
                color: #374151;
            }}
            QComboBox:hover {{
                border-color: #0f766e;
            }}
            QLineEdit {{
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 0px 2px;
                margin: 0px;
                min-height: 24px;
                max-height: 25px;
                font-size: 11px;
                font-weight: 700;
                color: #111827;
            }}
            QLineEdit:hover {{
                border-color: #94a3b8;
            }}
            QLineEdit:focus {{
                border: 1.5px solid #0f766e;
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(8)

        # Left: Summary Text ("Showing X–Y of Z")
        self.lbl_summary = QLabel()
        self.lbl_summary.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.lbl_summary)

        layout.addStretch()

        # Right: Complete detailed pagination controls (Identical on both Top and Bottom)
        # 1. Prev Button
        self.btn_prev = QPushButton("Prev")
        self.btn_prev.setIcon(get_svg_icon(SVG_CHEVRON_LEFT, "#374151", 12))
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.setFixedHeight(26)
        self.btn_prev.clicked.connect(self._on_prev_clicked)
        layout.addWidget(self.btn_prev)

        # 2. Dynamic Page Number Buttons
        self.pages_container = QWidget()
        self.pages_layout = QHBoxLayout(self.pages_container)
        self.pages_layout.setContentsMargins(0, 0, 0, 0)
        self.pages_layout.setSpacing(3)
        layout.addWidget(self.pages_container)

        # 3. Next Button
        self.btn_next = QPushButton("Next")
        self.btn_next.setIcon(get_svg_icon(SVG_CHEVRON_RIGHT, "#374151", 12))
        self.btn_next.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setFixedHeight(26)
        self.btn_next.clicked.connect(self._on_next_clicked)
        layout.addWidget(self.btn_next)

        # 4. Divider 1
        self.div1 = QFrame()
        self.div1.setFrameShape(QFrame.Shape.VLine)
        self.div1.setFixedHeight(16)
        self.div1.setStyleSheet("color: #e5e7eb;")
        layout.addWidget(self.div1)

        # 5. Go to Page
        self.lbl_goto = QLabel("Go to")
        self.lbl_goto.setStyleSheet("font-weight: 600; font-size: 11px; color: #6b7280;")
        layout.addWidget(self.lbl_goto)

        self.txt_goto = QLineEdit()
        self.txt_goto.setObjectName("txtGotoPage")
        self.txt_goto.setFixedSize(36, 25)
        self.txt_goto.setStyleSheet("""
            QLineEdit#txtGotoPage {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 0px 2px;
                margin: 0px;
                min-height: 24px;
                max-height: 25px;
                font-size: 11px;
                font-weight: 700;
                color: #111827;
            }
            QLineEdit#txtGotoPage:hover {
                border-color: #94a3b8;
            }
            QLineEdit#txtGotoPage:focus {
                border: 1.5px solid #0f766e;
            }
        """)
        self.txt_goto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.txt_goto.setValidator(QIntValidator(1, 99999, self))
        self.txt_goto.returnPressed.connect(self._on_goto_submitted)
        layout.addWidget(self.txt_goto)

        self.lbl_total_pages = QLabel("/ 1")
        self.lbl_total_pages.setStyleSheet("font-size: 11px; color: #9ca3af; font-weight: 500;")
        layout.addWidget(self.lbl_total_pages)

        # 6. Divider 2
        self.div2 = QFrame()
        self.div2.setFrameShape(QFrame.Shape.VLine)
        self.div2.setFixedHeight(16)
        self.div2.setStyleSheet("color: #e5e7eb;")
        layout.addWidget(self.div2)

        # 7. Page Size Dropdown
        self.combo_page_size = QComboBox()
        self.combo_page_size.setFixedHeight(26)
        for size in self.table_service.page_size_options:
            self.combo_page_size.addItem(f"{size} / page", size)
        self.combo_page_size.currentIndexChanged.connect(self._on_page_size_changed)
        layout.addWidget(self.combo_page_size)

    def _bind_signals(self):
        self.table_service.data_changed.connect(self.refresh)
        self.table_service.page_changed.connect(lambda _: self.refresh())

    def _on_prev_clicked(self):
        if self.table_service.page > 1:
            self.table_service.set_page(self.table_service.page - 1)

    def _on_next_clicked(self):
        if self.table_service.page < self.table_service.total_pages:
            self.table_service.set_page(self.table_service.page + 1)

    def _on_goto_submitted(self):
        val = self.txt_goto.text().strip()
        if val.isdigit():
            page_num = int(val)
            self.table_service.set_page(page_num)
        self.txt_goto.clear()

    def _on_page_size_changed(self, idx: int):
        if self._block_updates:
            return
        size = self.combo_page_size.itemData(idx)
        if size:
            self.table_service.set_page_size(int(size))

    def refresh(self):
        """Refreshes all controls to match the current TableService state."""
        self._block_updates = True

        total_cnt = self.table_service.total_count
        start_it = self.table_service.start_item
        end_it = self.table_service.end_item
        cur_page = self.table_service.page
        tot_pages = self.table_service.total_pages

        # 1. Update summary label
        self.lbl_summary.setText(
            f"Showing <b style='color: #111827;'>{start_it}–{end_it}</b> of <b style='color: #111827;'>{total_cnt}</b>"
        )

        # 2. Sync page size combo
        idx = self.combo_page_size.findData(self.table_service.page_size)
        if idx >= 0 and self.combo_page_size.currentIndex() != idx:
            self.combo_page_size.setCurrentIndex(idx)

        # 3. Show / hide navigation controls if only 1 page
        has_multiple_pages = (tot_pages > 1)
        self.btn_prev.setVisible(has_multiple_pages)
        self.pages_container.setVisible(has_multiple_pages)
        self.btn_next.setVisible(has_multiple_pages)
        self.div1.setVisible(has_multiple_pages)
        self.lbl_goto.setVisible(has_multiple_pages)
        self.txt_goto.setVisible(has_multiple_pages)
        self.lbl_total_pages.setVisible(has_multiple_pages)
        self.div2.setVisible(has_multiple_pages)

        if has_multiple_pages:
            # Update Prev / Next button states
            is_prev_enabled = (cur_page > 1) and (total_cnt > 0)
            is_next_enabled = (cur_page < tot_pages) and (total_cnt > 0)

            self.btn_prev.setEnabled(is_prev_enabled)
            self.btn_next.setEnabled(is_next_enabled)

            btn_enabled_style = """
                QPushButton {
                    background-color: #ffffff;
                    color: #374151;
                    border: 1px solid #e5e7eb;
                    padding: 3px 8px;
                    border-radius: 6px;
                    font-size: 11px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    border-color: #0f766e;
                    color: #0f766e;
                    background-color: #f0fdf4;
                }
            """
            btn_disabled_style = """
                QPushButton {
                    background-color: #f3f4f6;
                    color: #9ca3af;
                    border: 1px solid #e5e7eb;
                    padding: 3px 8px;
                    border-radius: 6px;
                    font-size: 11px;
                    font-weight: 600;
                }
            """
            self.btn_prev.setStyleSheet(btn_enabled_style if is_prev_enabled else btn_disabled_style)
            self.btn_next.setStyleSheet(btn_enabled_style if is_next_enabled else btn_disabled_style)

            # Clear existing dynamic page buttons
            while self.pages_layout.count() > 0:
                item = self.pages_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

            # Dynamic Page Numbers with smart ellipsis
            if tot_pages <= 7:
                page_numbers = list(range(1, tot_pages + 1))
            else:
                pages_set = {1, tot_pages, cur_page, max(1, cur_page - 1), min(tot_pages, cur_page + 1)}
                sorted_pages = sorted(list(pages_set))
                prev = 0
                page_numbers = []
                for p in sorted_pages:
                    if prev > 0 and p - prev > 1:
                        page_numbers.append("...")
                    page_numbers.append(p)
                    prev = p

            for item in page_numbers:
                if item == "...":
                    lbl_ell = QLabel("...")
                    lbl_ell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    lbl_ell.setStyleSheet("color: #9ca3af; font-weight: bold; min-width: 18px;")
                    self.pages_layout.addWidget(lbl_ell)
                else:
                    p_num = int(item)
                    btn = QPushButton(str(p_num))
                    btn.setFixedSize(28, 28)
                    btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    # Explicit padding: 0px and min/max dimensions ensure numbers are completely visible and centered
                    if p_num == cur_page:
                        btn.setStyleSheet("""
                            QPushButton {
                                background-color: #0f766e;
                                color: #ffffff;
                                border: 1px solid #0f766e;
                                font-weight: 800;
                                font-size: 11.5px;
                                border-radius: 6px;
                                padding: 0px;
                                margin: 0px;
                                min-width: 28px;
                                min-height: 28px;
                                max-width: 28px;
                                max-height: 28px;
                                text-align: center;
                            }
                        """)
                    else:
                        btn.setStyleSheet("""
                            QPushButton {
                                background-color: #ffffff;
                                color: #374151;
                                border: 1px solid #e5e7eb;
                                font-weight: 700;
                                font-size: 11.5px;
                                border-radius: 6px;
                                padding: 0px;
                                margin: 0px;
                                min-width: 28px;
                                min-height: 28px;
                                max-width: 28px;
                                max-height: 28px;
                                text-align: center;
                            }
                            QPushButton:hover {
                                border-color: #0f766e;
                                color: #0f766e;
                                background-color: #f0fdf4;
                            }
                        """)
                    btn.clicked.connect(lambda _, pn=p_num: self.table_service.set_page(pn))
                    self.pages_layout.addWidget(btn)

            self.lbl_total_pages.setText(f"/ {tot_pages}")
            self.txt_goto.setPlaceholderText(str(cur_page))

        self._block_updates = False


def is_sno_column(header_text: str, col_index: int = -1) -> bool:
    """Checks if a column is a Serial Number column (which should not be filtered or sorted)."""
    t = str(header_text or "").replace(" ▲", "").replace(" ▼", "").replace(" ⇅", "").strip()
    clean = t.lower().replace(".", "").replace(" ", "").replace("#", "")
    if clean in ("sno", "srno", "slno", "serialno") or "s.no" in t.lower() or "serial" in t.lower():
        return True
    if col_index == 0 and (clean in ("sno", "srno", "slno") or t.strip() in ("#", "No.", "No")):
        return True
    return False


def _select_combo_value(cb: QComboBox, curr_val: str):
    """Selects matching item data in a filter combo box, handling booleans and case variants."""
    if not curr_val:
        return
    idx = cb.findData(curr_val)
    if idx < 0:
        low = curr_val.strip().lower()
        for i in range(cb.count()):
            data_val = str(cb.itemData(i) or "").strip().lower()
            if data_val == low:
                idx = i
                break
        if idx < 0 and low in ("1", "true", "active"):
            idx = cb.findData("Active")
        elif idx < 0 and low in ("0", "false", "inactive"):
            idx = cb.findData("Inactive")
    if idx >= 0:
        cb.setCurrentIndex(idx)


def _build_column_filter_input(
    table_service: TableService,
    field_key: str,
    column_title: str,
    curr_val: str,
    placeholder_prefix: str = "Filter",
    on_submit=None,
) -> QWidget:
    """Builds the appropriate QComboBox or QLineEdit widget for filtering a column."""
    custom_opts = (
        table_service.get_filter_options(field_key)
        if hasattr(table_service, "get_filter_options") else None
    )

    if custom_opts is not None:
        options = list(custom_opts)
        # Merge any live values present in current table rows that aren't already listed
        known_vals = {str(v).strip().lower() for _, v in options}
        for row in (getattr(table_service, "items", None) or []):
            if not isinstance(row, dict):
                continue
            raw = row.get(field_key)
            if raw is not None and str(raw).strip():
                raw_str = str(raw).strip()
                if raw_str.lower() not in known_vals and field_key.lower() == "status":
                    options.append((raw_str.replace("_", " ").title(), raw_str))
                    known_vals.add(raw_str.lower())
        cb = QComboBox()
        cb.addItem("All (No filter)", "")
        for label, value in options:
            cb.addItem(str(label), str(value))
        _select_combo_value(cb, curr_val)
        return cb

    if field_key.lower() in ("status", "isactive"):
        rows = (getattr(table_service, "all_items", None) or []) or (getattr(table_service, "items", None) or [])
        bool_tokens = {"0", "1", "true", "false", "active", "inactive", "enabled", "disabled"}
        distinct_non_bool = []
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw = row.get(field_key)
            if raw is None or not str(raw).strip():
                continue
            s = str(raw).strip()
            if s.lower() not in bool_tokens and s.lower() not in seen:
                distinct_non_bool.append((s.replace("_", " ").title(), s))
                seen.add(s.lower())

        cb = QComboBox()
        cb.addItem("All (No filter)", "")
        if distinct_non_bool:
            for label, value in distinct_non_bool:
                cb.addItem(label, value)
        else:
            cb.addItem("Active", "Active")
            cb.addItem("Inactive", "Inactive")
        _select_combo_value(cb, curr_val)
        return cb

    if "attendance" in field_key.lower():
        cb = QComboBox()
        cb.addItem("All (No filter)", "")
        cb.addItem("Present", "Present")
        cb.addItem("Absent", "Absent")
        cb.addItem("Malpractice", "Malpractice")
        _select_combo_value(cb, curr_val)
        return cb

    txt = QLineEdit()
    txt.setPlaceholderText(f"{placeholder_prefix} {column_title}...")
    txt.setText(curr_val)
    if on_submit is not None:
        txt.returnPressed.connect(on_submit)
    return txt


class ColumnFilterPopover(QFrame):
    """
    Floating popover for filtering a specific column against the backend.
    Appears right beneath the column header when its filter icon is clicked.
    """
    def __init__(
        self,
        col_index: int,
        field_key: str,
        column_title: str,
        table_service: TableService,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.col_index = col_index
        self.field_key = field_key
        self.column_title = column_title
        self.table_service = table_service

        self.setObjectName("columnFilterPopover")
        self.setStyleSheet("""
            QFrame#columnFilterPopover {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
            }
            QLabel {
                font-size: 11.5px;
                color: #334155;
            }
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
            QComboBox {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QComboBox:focus {
                border-color: #0f766e;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # Header title
        title_row = QHBoxLayout()
        lbl_icon = QLabel()
        lbl_icon.setPixmap(get_svg_icon(SVG_FILTER_FUNNEL, "#0f766e", 14).pixmap(14, 14))
        title_row.addWidget(lbl_icon)

        lbl_title = QLabel(f"Filter {self.column_title}")
        lbl_title.setStyleSheet("font-weight: 700; font-size: 12px; color: #0f172a;")
        title_row.addWidget(lbl_title)
        title_row.addStretch()

        btn_close = QPushButton("×")
        btn_close.setFixedSize(18, 18)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet("border: none; font-size: 14px; font-weight: 700; color: #94a3b8;")
        btn_close.clicked.connect(self.close)
        title_row.addWidget(btn_close)
        layout.addLayout(title_row)

        curr_val = str(self.table_service.filters.get(self.field_key) or "")

        # Input widget
        self.input_widget = _build_column_filter_input(
            self.table_service,
            self.field_key,
            self.column_title,
            curr_val,
            placeholder_prefix="Filter",
            on_submit=self._apply,
        )
        if isinstance(self.input_widget, QComboBox):
            self.combo = self.input_widget
        else:
            self.txt_filter = self.input_widget
            QTimer.singleShot(50, self.txt_filter.setFocus)
        layout.addWidget(self.input_widget)

        # Action Buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        btn_clear = QPushButton("Clear")
        btn_clear.setFixedHeight(26)
        btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear.setStyleSheet("""
            QPushButton {
                background: #f1f5f9;
                color: #475569;
                border: 1px solid #cbd5e1;
                border-radius: 5px;
                padding: 0 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #e2e8f0;
                color: #1e293b;
            }
        """)
        btn_clear.clicked.connect(self._clear)
        btn_row.addWidget(btn_clear)

        btn_apply = QPushButton("Apply Filter")
        btn_apply.setFixedHeight(26)
        btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply.setStyleSheet("""
            QPushButton {
                background: #0f766e;
                color: #ffffff;
                border: none;
                border-radius: 5px;
                padding: 0 12px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #0d9488;
            }
        """)
        btn_apply.clicked.connect(self._apply)
        btn_row.addWidget(btn_apply)

        layout.addLayout(btn_row)
        self.setFixedWidth(230)

    def _apply(self):
        if hasattr(self, "combo"):
            val = self.combo.currentData()
        else:
            val = self.txt_filter.text().strip()
        self.table_service.set_filter(self.field_key, val)
        self.close()

    def _clear(self):
        self.table_service.set_filter(self.field_key, "")
        self.close()


class QuickColumnFiltersDialog(QDialog):
    """
    Centralized modal dialog to configure column-level filters across all fields in the table.
    """
    def __init__(
        self,
        table_service: TableService,
        column_headers: Dict[int, str],
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.setWindowTitle("Table Column Filters")
        self.setFixedWidth(420)
        self.table_service = table_service
        self.column_headers = column_headers
        self._inputs = {}

        self.setStyleSheet("""
            QDialog {
                background-color: #ffffff;
            }
            QLabel {
                font-size: 11.5px;
                color: #334155;
            }
            QLineEdit, QComboBox {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 5px 8px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus, QComboBox:focus {
                border-color: #0f766e;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Header title
        title_box = QHBoxLayout()
        lbl_icon = QLabel()
        lbl_icon.setPixmap(get_svg_icon(SVG_FILTER_FUNNEL, "#0f766e", 18).pixmap(18, 18))
        title_box.addWidget(lbl_icon)

        lbl_t = QLabel("Filter Table Columns (Backend)")
        lbl_t.setStyleSheet("font-size: 14px; font-weight: 700; color: #0f172a;")
        title_box.addWidget(lbl_t)
        title_box.addStretch()
        layout.addLayout(title_box)

        lbl_sub = QLabel("Configure filters to query against backend records directly.")
        lbl_sub.setStyleSheet("font-size: 11px; color: #64748b;")
        layout.addWidget(lbl_sub)

        # Scroll area for filter fields
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll_content = QWidget()
        form_layout = QVBoxLayout(scroll_content)
        form_layout.setContentsMargins(0, 4, 0, 4)
        form_layout.setSpacing(10)

        current_filters = self.table_service.filters

        for col, field in sorted(self.table_service._column_mappings.items()):
            raw_title = self.column_headers.get(col, field)
            clean_title = raw_title.replace(" ▲", "").replace(" ▼", "").replace(" ⇅", "").strip()
            if clean_title.lower() in ("actions", "desk actions", "action"):
                continue
            if is_sno_column(clean_title, col):
                continue

            field_box = QVBoxLayout()
            field_box.setSpacing(4)
            lbl = QLabel(clean_title)
            lbl.setStyleSheet("font-weight: 600; font-size: 11.5px; color: #334155;")
            field_box.addWidget(lbl)

            curr_val = str(current_filters.get(field, ""))
            inp_widget = _build_column_filter_input(
                self.table_service,
                field,
                clean_title,
                curr_val,
                placeholder_prefix="Filter by",
            )
            field_box.addWidget(inp_widget)
            self._inputs[field] = inp_widget

            form_layout.addLayout(field_box)

        scroll.setWidget(scroll_content)
        layout.addWidget(scroll)

        # Footer buttons
        btn_box = QHBoxLayout()
        btn_box.setSpacing(8)

        btn_clear = QPushButton("Clear All Filters")
        btn_clear.setFixedHeight(30)
        btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear.setStyleSheet("""
            QPushButton {
                background: #fef2f2;
                color: #dc2626;
                border: 1px solid #fecaca;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #fee2e2;
            }
        """)
        btn_clear.clicked.connect(self._clear_all)
        btn_box.addWidget(btn_clear)

        btn_box.addStretch()

        btn_cancel = QPushButton("Cancel")
        btn_cancel.setFixedHeight(30)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background: #f1f5f9;
                color: #475569;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #e2e8f0;
            }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(btn_cancel)

        btn_apply = QPushButton("Apply Filters")
        btn_apply.setFixedHeight(30)
        btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply.setStyleSheet("""
            QPushButton {
                background: #0f766e;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #0d9488;
            }
        """)
        btn_apply.clicked.connect(self._apply)
        btn_box.addWidget(btn_apply)

        layout.addLayout(btn_box)

    def _apply(self):
        new_filters = {}
        for field, widget in self._inputs.items():
            if isinstance(widget, QComboBox):
                val = widget.currentData() if widget.currentData() is not None else widget.currentText()
                if val and str(val).lower() not in ("all", "all (no filter)"):
                    new_filters[field] = val
            elif isinstance(widget, QLineEdit):
                val = widget.text().strip()
                if val:
                    new_filters[field] = val
        self.table_service.set_filters(new_filters)
        self.accept()

    def _clear_all(self):
        self.table_service.clear_filters()
        self.accept()


class ActiveFiltersBar(QFrame):
    """
    Toolbar displaying active filter pills with instant one-click removal and Clear All.
    """
    def __init__(self, table_service: TableService, column_headers: Dict[int, str], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.table_service = table_service
        self.column_headers = column_headers
        self.setObjectName("osmActiveFiltersBar")
        self.setStyleSheet("""
            QFrame#osmActiveFiltersBar {
                background-color: #f8fafc;
                border-bottom: 1px solid #e2e8f0;
            }
        """)
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        self.bar_layout = QHBoxLayout(self)
        self.bar_layout.setContentsMargins(12, 5, 12, 5)
        self.bar_layout.setSpacing(6)

    def refresh(self):
        while self.bar_layout.count() > 0:
            item = self.bar_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        filters = self.table_service.filters
        if not filters:
            self.setVisible(False)
            return

        self.setVisible(True)

        lbl_icon = QLabel()
        lbl_icon.setPixmap(get_svg_icon(SVG_FILTER_FUNNEL, "#0f766e", 13).pixmap(13, 13))
        self.bar_layout.addWidget(lbl_icon)

        lbl_title = QLabel("Active Filters:")
        lbl_title.setStyleSheet("font-size: 11px; font-weight: 700; color: #475569;")
        self.bar_layout.addWidget(lbl_title)

        field_to_title = {}
        for col, field in self.table_service._column_mappings.items():
            raw_title = self.column_headers.get(col, field)
            clean_title = raw_title.replace(" ▲", "").replace(" ▼", "").replace(" ⇅", "").strip()
            field_to_title[field] = clean_title

        for field_key, filter_val in filters.items():
            title = field_to_title.get(field_key, field_key)
            disp_val = filter_val
            opts = (
                self.table_service.get_filter_options(field_key)
                if hasattr(self.table_service, "get_filter_options") else None
            )
            if opts:
                for lbl_opt, val_opt in opts:
                    if str(val_opt).lower() == str(filter_val).lower():
                        disp_val = lbl_opt
                        break
            chip = QFrame()
            chip.setStyleSheet("""
                QFrame {
                    background-color: #f0fdfa;
                    border: 1px solid #99f6e4;
                    border-radius: 11px;
                }
            """)
            c_layout = QHBoxLayout(chip)
            c_layout.setContentsMargins(8, 2, 8, 2)
            c_layout.setSpacing(6)

            lbl_chip = QLabel(f"<b>{title}:</b> {disp_val}")
            lbl_chip.setStyleSheet("font-size: 11px; color: #0f766e;")
            c_layout.addWidget(lbl_chip)

            btn_del = QPushButton("×")
            btn_del.setFixedSize(14, 14)
            btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_del.setStyleSheet("""
                QPushButton {
                    border: none;
                    background: transparent;
                    color: #0f766e;
                    font-size: 13px;
                    font-weight: 700;
                    padding: 0;
                    margin: 0;
                }
                QPushButton:hover {
                    color: #dc2626;
                }
            """)
            btn_del.clicked.connect(lambda _, fk=field_key: self.table_service.remove_filter(fk))
            c_layout.addWidget(btn_del)

            self.bar_layout.addWidget(chip)

        self.bar_layout.addStretch()

        btn_clear_all = QPushButton("Clear All Filters")
        btn_clear_all.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear_all.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                color: #dc2626;
                font-size: 11px;
                font-weight: 600;
                text-decoration: underline;
                padding-right: 4px;
            }
            QPushButton:hover {
                color: #b91c1c;
            }
        """)
        btn_clear_all.clicked.connect(self.table_service.clear_filters)
        self.bar_layout.addWidget(btn_clear_all)


class FilterableHeaderView(QHeaderView):
    """
    Enhanced QHeaderView showing an interactive filter icon on every filterable column.
    Clicking the filter icon opens a column filter popup; clicking elsewhere sorts.
    Right-clicking opens the column filter context popup.
    Excludes S.No. / serial number columns from filtering and sort arrows.
    """
    def __init__(self, table_service: TableService, column_headers: Dict[int, str], parent: Optional[QTableWidget] = None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.table_service = table_service
        self.column_headers = column_headers
        self.setSectionsClickable(True)
        self.setMouseTracking(True)

    def _is_sno(self, col: int) -> bool:
        raw_title = self.column_headers.get(col, "")
        if not raw_title and self.model():
            raw_title = str(self.model().headerData(col, Qt.Orientation.Horizontal) or "")
        return is_sno_column(raw_title, col)

    def _get_filter_icon_rect(self, col: int) -> QRect:
        sec_x = self.sectionViewportPosition(col)
        sec_w = self.sectionSize(col)
        h = self.height()
        return QRect(sec_x + sec_w - 22, (h - 14) // 2, 14, 14)

    def sectionSizeFromContents(self, logicalIndex: int):
        from PyQt6.QtCore import QSize
        base_size = super().sectionSizeFromContents(logicalIndex)
        if not self._is_sno(logicalIndex) and self.table_service.get_field_for_column(logicalIndex):
            return QSize(base_size.width() + 36, base_size.height())
        return base_size

    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int):
        if self._is_sno(logicalIndex):
            super().paintSection(painter, rect, logicalIndex)
            return

        field = self.table_service.get_field_for_column(logicalIndex)
        if not field:
            super().paintSection(painter, rect, logicalIndex)
            return

        painter.save()
        opt = QStyleOptionHeader()
        self.initStyleOption(opt)
        self.initStyleOptionForIndex(opt, logicalIndex)
        opt.rect = rect
        opt.text = ""
        self.style().drawControl(QStyle.ControlElement.CE_HeaderSection, opt, painter, self)

        label_opt = QStyleOptionHeader()
        self.initStyleOption(label_opt)
        self.initStyleOptionForIndex(label_opt, logicalIndex)
        label_opt.rect = rect.adjusted(4, 0, -26, 0)
        self.style().drawControl(QStyle.ControlElement.CE_HeaderLabel, label_opt, painter, self)
        painter.restore()

        icon_rect = QRect(rect.right() - 20, rect.top() + (rect.height() - 14) // 2, 14, 14)
        is_filtered = bool(self.table_service.filters.get(field))

        if is_filtered:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QColor("#f0fdfa"))
            painter.setPen(QColor("#99f6e4"))
            painter.drawRoundedRect(icon_rect.adjusted(-2, -2, 2, 2), 4, 4)
            painter.restore()

            icon = get_svg_icon(SVG_FILTER_FUNNEL, "#0f766e", 12)
            icon.paint(painter, icon_rect)
        else:
            icon = get_svg_icon(SVG_FILTER_FUNNEL, "#94a3b8", 12)
            icon.paint(painter, icon_rect)

    def mousePressEvent(self, event):
        pos = event.pos()
        col = self.logicalIndexAt(pos)
        if col >= 0 and not self._is_sno(col):
            field = self.table_service.get_field_for_column(col)
            if field:
                icon_rect = self._get_filter_icon_rect(col)
                if icon_rect.adjusted(-4, -4, 4, 4).contains(pos):
                    self._open_filter_popover(col)
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.pos()
        col = self.logicalIndexAt(pos)
        if col >= 0 and not self._is_sno(col) and self.table_service.get_field_for_column(col):
            icon_rect = self._get_filter_icon_rect(col)
            if icon_rect.adjusted(-4, -4, 4, 4).contains(pos):
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                col_item = self.model().headerData(col, Qt.Orientation.Horizontal) if self.model() else ""
                clean_name = str(col_item).replace(" ▲", "").replace(" ▼", "").replace(" ⇅", "").strip()
                field = self.table_service.get_field_for_column(col)
                curr_filter = self.table_service.filters.get(field)
                if curr_filter:
                    self.setToolTip(f"Filter: '{curr_filter}' (Click to edit/clear)")
                else:
                    self.setToolTip(f"Filter by {clean_name}")
                super().mouseMoveEvent(event)
                return
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setToolTip("")
        super().mouseMoveEvent(event)

    def contextMenuEvent(self, event):
        pos = event.pos()
        col = self.logicalIndexAt(pos)
        if col >= 0 and not self._is_sno(col) and self.table_service.get_field_for_column(col):
            self._open_filter_popover(col)
            return
        super().contextMenuEvent(event)

    def _open_filter_popover(self, col: int):
        if self._is_sno(col):
            return
        field = self.table_service.get_field_for_column(col)
        if not field:
            return
        col_item = self.model().headerData(col, Qt.Orientation.Horizontal) if self.model() else ""
        clean_name = str(col_item).replace(" ▲", "").replace(" ▼", "").replace(" ⇅", "").strip()

        pop = ColumnFilterPopover(col, field, clean_name, self.table_service, self)
        sec_x = self.sectionViewportPosition(col)
        global_pos = self.mapToGlobal(QPoint(sec_x, self.height() + 2))
        pop.move(global_pos)
        pop.show()


class PaginatedTableContainer(QFrame):
    """
    Bordered card container that wraps the table with top and bottom pagination.
    Uses QFrame so the 1px border and border-radius actually render in Qt.
    """

    def __init__(
        self,
        table: QTableWidget,
        table_service: TableService,
        column_mappings: Optional[Dict[int, str]] = None,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.table = table
        self.table_service = table_service

        if column_mappings:
            self.table_service.set_column_mappings(column_mappings)

        self._original_headers: Dict[int, str] = {}
        for col in range(self.table.columnCount()):
            item = self.table.horizontalHeaderItem(col)
            if item:
                self._original_headers[col] = item.text()

        self._setup_layout()
        self._bind_signals()

    def paintEvent(self, event):
        """Ensure QSS background and border are painted on this QFrame subclass."""
        opt = QStyleOption()
        opt.initFrom(self)
        p = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, p, self)
        super().paintEvent(event)

    def _setup_layout(self):
        self.setObjectName("osmPaginatedTableContainer")
        self.setStyleSheet("""
            QFrame#osmPaginatedTableContainer {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 10px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Top Pagination (Attached seamlessly inside table card)
        self.top_pagination = TablePaginationWidget(self.table_service, position="top", parent=self)
        layout.addWidget(self.top_pagination)

        # 1b. Active Filters Bar (Shows filter chips when any column filter is active)
        self.active_filters_bar = ActiveFiltersBar(self.table_service, self._original_headers, parent=self)
        layout.addWidget(self.active_filters_bar)

        # Upgrade horizontal header to FilterableHeaderView with interactive funnel icons
        old_hdr = self.table.horizontalHeader()
        col_count = self.table.columnCount()
        modes = [old_hdr.sectionResizeMode(i) for i in range(col_count)]
        widths = [self.table.columnWidth(i) for i in range(col_count)]

        self.header_view = FilterableHeaderView(self.table_service, self._original_headers, self.table)
        self.table.setHorizontalHeader(self.header_view)

        for i in range(col_count):
            if i < len(modes):
                self.header_view.setSectionResizeMode(i, modes[i])
                if modes[i] in (QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Interactive):
                    self.table.setColumnWidth(i, widths[i])

        # 2. Table (Border removed so it attaches directly to top & bottom pagination inside container)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        pal = self.table.palette()
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#0f172a"))
        self.table.setPalette(pal)
        self.table.setItemDelegate(TableItemDelegate(self.table))
        sel_bg = "transparent" if self.table.selectionMode() == QAbstractItemView.SelectionMode.NoSelection else "#f1f5f9"
        sel_hover_bg = "transparent" if self.table.selectionMode() == QAbstractItemView.SelectionMode.NoSelection else "#e2e8f0"
        self.table.setStyleSheet(f"""
            QTableWidget {{
                border: none;
                border-radius: 0px;
                background-color: #ffffff;
                outline: none;
                selection-background-color: {sel_bg};
                selection-color: #0f172a;
            }}
            QTableWidget::item {{
                border-bottom: 1px solid #f1f5f9;
                padding: 4px 8px;
            }}
            QTableWidget::item:selected {{
                background-color: {sel_bg};
            }}
            QTableWidget::item:selected:hover {{
                background-color: {sel_hover_bg};
            }}
            QTableWidget::item:hover:!selected {{
                background-color: #f8fafc;
            }}
        """)
        layout.addWidget(self.table)

        # 3. Bottom Pagination (Attached seamlessly inside table card)
        self.bottom_pagination = TablePaginationWidget(self.table_service, position="bottom", parent=self)
        layout.addWidget(self.bottom_pagination)

        # Dynamic Sizing Policy to avoid massive white void
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._adjust_table_height()

    def _bind_signals(self):
        # Click on horizontal header -> sort
        self.header_view.sectionClicked.connect(self._on_header_section_clicked)

        self.table_service.data_changed.connect(self._on_service_data_changed)

    def _on_service_data_changed(self):
        if hasattr(self, "active_filters_bar"):
            self.active_filters_bar.refresh()
        if hasattr(self, "top_pagination"):
            self.top_pagination.refresh()
        if hasattr(self, "header_view"):
            self.header_view.viewport().update()
        self._update_sort_indicators()
        QTimer.singleShot(20, self._adjust_table_height)

    def _open_all_filters_dialog(self):
        dlg = QuickColumnFiltersDialog(self.table_service, self._original_headers, self)
        dlg.exec()

    def _adjust_table_height(self):
        """
        Dynamically adjusts the table and container height based on the number of rows.
        Snugly wraps small record sets (e.g. 1 to 5 rows) without huge empty space,
        while enabling smooth scrolling when row count exceeds the comfortable height.
        """
        header_h = self.table.horizontalHeader().height()
        if header_h <= 0:
            header_h = self.table.horizontalHeader().sizeHint().height() or 38

        row_count = self.table.rowCount()
        if row_count == 0:
            total_rows_h = 100
        else:
            total_rows_h = 0
            for r in range(row_count):
                h = self.table.rowHeight(r)
                if h <= 0:
                    h = self.table.verticalHeader().defaultSectionSize() or 44
                total_rows_h += h

        # Check if horizontal scrollbar is shown
        h_scroll_h = 0
        if self.table.horizontalScrollBar().isVisible() or self.table.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOn:
            h_scroll_h = self.table.horizontalScrollBar().height() or 16

        # Content height = header + rows + horizontal scrollbar + border/padding margin
        needed_table_h = header_h + total_rows_h + h_scroll_h + 4
        # Maximum table height before scrolling kicks in
        max_table_h = 540
        actual_table_h = min(needed_table_h, max_table_h)

        self.table.setFixedHeight(actual_table_h)

        top_h = self.top_pagination.height() if hasattr(self, "top_pagination") and self.top_pagination.height() > 0 else 38
        filters_h = self.active_filters_bar.height() if hasattr(self, "active_filters_bar") and self.active_filters_bar.isVisible() else 0
        bot_h = self.bottom_pagination.height() if hasattr(self, "bottom_pagination") and self.bottom_pagination.height() > 0 else 38
        self.setFixedHeight(top_h + filters_h + actual_table_h + bot_h + 2)

    def _on_header_section_clicked(self, col_index: int):
        self.table_service.handle_column_header_clicked(col_index)

    def _update_sort_indicators(self):
        """Updates horizontal header labels with sort arrows ▲ / ▼ matching active sort column."""
        active_field = self.table_service.sort_field
        active_order = self.table_service.sort_order

        for col in range(self.table.columnCount()):
            raw_title = self._original_headers.get(col)
            if not raw_title:
                item = self.table.horizontalHeaderItem(col)
                if item:
                    raw_title = item.text()
                    self._original_headers[col] = raw_title

            if not raw_title:
                continue

            clean_base = raw_title.replace(" ▲", "").replace(" ▼", "").replace(" ⇅", "").replace(" ▽", "").replace("▽", "").strip()

            header_item = self.table.horizontalHeaderItem(col)

            # Never append sort arrows or indicators to S.No. / serial columns
            if is_sno_column(clean_base, col):
                if header_item and header_item.text() != clean_base:
                    header_item.setText(clean_base)
                continue

            field = self.table_service.get_field_for_column(col)
            if field and field == active_field:
                arrow = " ▲" if active_order == "asc" else " ▼"
                display_title = f"{clean_base}{arrow}"
            elif field:
                display_title = f"{clean_base} ⇅"
            else:
                display_title = f"{clean_base}"

            if header_item and header_item.text() != display_title:
                header_item.setText(display_title)
                if hasattr(self, "header_view") and self.header_view.sectionResizeMode(col) == QHeaderView.ResizeMode.ResizeToContents:
                    self.table.resizeColumnToContents(col)
