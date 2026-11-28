"""
Table Pagination & Paginated Table Container for OSM Application.
Mirrors the web version's TablePagination.jsx with exact top and bottom pagination controls,
page size selection, go-to-page input, and header column sorting indicators.
"""

from typing import Optional, Dict
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QIntValidator, QPainter
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QFrame, QTableWidget, QHeaderView, QSizePolicy,
    QStyleOption, QStyle
)

from services.table_service import TableService
from .icons import get_svg_icon, SVG_CHEVRON_LEFT, SVG_CHEVRON_RIGHT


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

        # 2. Table (Border removed so it attaches directly to top & bottom pagination inside container)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setStyleSheet("""
            QTableWidget {
                border: none;
                border-radius: 0px;
                background-color: #ffffff;
                outline: none;
            }
            QTableWidget::item {
                border-bottom: 1px solid #f1f5f9;
                padding: 4px 8px;
            }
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
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().sectionClicked.connect(self._on_header_section_clicked)
        self.table_service.data_changed.connect(self._update_sort_indicators)
        self.table_service.data_changed.connect(lambda: QTimer.singleShot(20, self._adjust_table_height))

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
        bot_h = self.bottom_pagination.height() if hasattr(self, "bottom_pagination") and self.bottom_pagination.height() > 0 else 38
        self.setFixedHeight(top_h + actual_table_h + bot_h + 2)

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

            filter_suffix = " ▽" if "▽" in raw_title else ""
            clean_base = raw_title.replace(" ▲", "").replace(" ▼", "").replace(" ⇅", "").replace(" ▽", "").replace("▽", "").strip()

            field = self.table_service.get_field_for_column(col)
            if field and field == active_field:
                arrow = " ▲" if active_order == "asc" else " ▼"
                display_title = f"{clean_base}{arrow}{filter_suffix}"
            elif field:
                display_title = f"{clean_base} ⇅{filter_suffix}"
            else:
                display_title = f"{clean_base}{filter_suffix}"

            header_item = self.table.horizontalHeaderItem(col)
            if header_item and header_item.text() != display_title:
                header_item.setText(display_title)
