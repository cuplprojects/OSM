"""
CZUR Gallery & Page Review Widget
Thumbnail filmstrip, high-res viewer, rotate, reorder, delete, and instant color mode reprocessing.
"""

import os
from typing import Optional, List

from PyQt6.QtCore import Qt, QSize, pyqtSignal, QPointF, QPoint
from PyQt6.QtGui import QPixmap, QIcon, QImage, QPainter, QColor, QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QComboBox, QSplitter, QScrollArea,
    QMessageBox, QButtonGroup, QRadioButton, QFrame, QMenu, QDialog
)

from ..theme import theme_manager
from ..document_manager import DocumentManager, ScannedPage
from ..czur_image_processor import ColorMode
from czur_app.ui.icons import (
    get_svg_icon, SVG_FOLDER, SVG_OCR, SVG_REFRESH, SVG_AUDIT, SVG_TRASH
)


class PageViewerWidget(QWidget):
    """Interactive high-resolution image viewer with zoom/fit and mouse drag panning."""
    zoom_changed = pyqtSignal(float)
    image_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._pixmap: Optional[QPixmap] = None
        self._zoom: float = 1.0
        self._pan_offset = QPointF(0, 0)
        self._is_panning = False
        self._last_mouse_pos = QPointF(0, 0)

    def set_image(self, pixmap: Optional[QPixmap]):
        self._pixmap = pixmap
        self.update()

    def set_zoom(self, zoom: float):
        self._zoom = max(0.2, min(5.0, float(zoom)))
        if self._zoom <= 1.0:
            self._pan_offset = QPointF(0, 0)
        self.update()
        self.zoom_changed.emit(self._zoom)

    def zoom_in(self, factor: float = 1.25):
        self.set_zoom(self._zoom * factor)

    def zoom_out(self, factor: float = 1.25):
        self.set_zoom(self._zoom / factor)

    def reset_zoom(self):
        self._pan_offset = QPointF(0, 0)
        self.set_zoom(1.0)

    def wheelEvent(self, event):
        """Zoom in / out on mouse wheel scroll."""
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_in(1.15)
        elif delta < 0:
            self.zoom_out(1.15)

    def mousePressEvent(self, event):
        self.image_clicked.emit()
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_panning = True
            self._last_mouse_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._is_panning:
            delta = event.position() - self._last_mouse_pos
            self._pan_offset += delta
            self._last_mouse_pos = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseDoubleClickEvent(self, event):
        """Double click resets zoom to 100% Fit."""
        self.reset_zoom()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        rect = self.rect()
        bg_color = QColor("#090d16") if theme_manager.is_dark else QColor("#e2e8f0")
        painter.fillRect(rect, bg_color)

        if self._pixmap and not self._pixmap.isNull():
            pw = self._pixmap.width()
            ph = self._pixmap.height()
            scale = min(rect.width() / pw, rect.height() / ph) * self._zoom
            dw = pw * scale
            dh = ph * scale
            dx = (rect.width() - dw) / 2.0 + self._pan_offset.x()
            dy = (rect.height() - dh) / 2.0 + self._pan_offset.y()
            painter.drawPixmap(int(dx), int(dy), int(dw), int(dh), self._pixmap)
        else:
            text_color = QColor("#475569") if theme_manager.is_dark else QColor("#94a3b8")
            painter.setPen(text_color)
            painter.setFont(QFont("Segoe UI", 14))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No Page Selected\nCapture scans to preview here")


class GalleryReviewWidget(QWidget):
    """
    Project scan review panel with thumbnail strip and editing tools.
    """
    page_selected = pyqtSignal(int)
    ocr_requested = pyqtSignal(int)
    export_requested = pyqtSignal()
    image_clicked = pyqtSignal()
    pages_cleared = pyqtSignal()
    page_deleted = pyqtSignal(int)
    page_rotated = pyqtSignal()

    def __init__(self, doc_manager: DocumentManager, parent=None):
        super().__init__(parent)
        self.doc_manager = doc_manager
        self.current_page_idx = -1

        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # Top Action Toolbar for Selected Page
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        # Standard button styles matching application design system
        style_outline_btn = """
            QPushButton {
                background-color: #ffffff;
                color: #334155;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 600;
                padding: 0 12px;
                min-height: 32px;
                max-height: 32px;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                border-color: #94a3b8;
            }
            QPushButton:pressed {
                background-color: #f1f5f9;
            }
            QPushButton:disabled {
                color: #94a3b8;
                border-color: #e2e8f0;
                background-color: #f8fafc;
            }
        """

        style_danger_btn = """
            QPushButton {
                background-color: #ef4444;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 600;
                padding: 0 14px;
                min-height: 32px;
                max-height: 32px;
            }
            QPushButton:hover {
                background-color: #dc2626;
            }
            QPushButton:pressed {
                background-color: #b91c1c;
            }
        """

        style_primary_btn = """
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 600;
                padding: 0 14px;
                min-height: 32px;
                max-height: 32px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
            QPushButton:pressed {
                background-color: #0b534d;
            }
        """

        self.page_info_lbl = QLabel("Page: -- / --")
        self.page_info_lbl.setObjectName("brandTitle")
        self.page_info_lbl.setStyleSheet("font-size: 13px; color: #0f766e; font-weight: bold;")
        top_bar.addWidget(self.page_info_lbl)

        top_bar.addSpacing(16)

        # Rotate Buttons
        self.btn_rot_left = QPushButton("Rotate Left")
        self.btn_rot_left.setFixedHeight(32)
        self.btn_rot_left.setStyleSheet(style_outline_btn)
        self.btn_rot_left.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rot_left.clicked.connect(lambda: self._rotate_current(270))
        top_bar.addWidget(self.btn_rot_left)

        self.btn_rot_right = QPushButton("Rotate Right")
        self.btn_rot_right.setFixedHeight(32)
        self.btn_rot_right.setStyleSheet(style_outline_btn)
        self.btn_rot_right.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rot_right.clicked.connect(lambda: self._rotate_current(90))
        top_bar.addWidget(self.btn_rot_right)

        # Delete Page
        self.btn_delete = QPushButton("Delete")
        self.btn_delete.setFixedHeight(32)
        self.btn_delete.setStyleSheet(style_danger_btn)
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.clicked.connect(self._delete_current)
        top_bar.addWidget(self.btn_delete)

        top_bar.addSpacing(14)

        # Zoom Controls (with ample width and padding so text never clips)
        self.btn_zoom_out = QPushButton("Zoom -")
        self.btn_zoom_out.setToolTip("Zoom Out (or scroll wheel down)")
        self.btn_zoom_out.setFixedHeight(32)
        self.btn_zoom_out.setMinimumWidth(75)
        self.btn_zoom_out.setStyleSheet(style_outline_btn)
        self.btn_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_out.clicked.connect(lambda: self.viewer.zoom_out())
        top_bar.addWidget(self.btn_zoom_out)

        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_zoom.setFixedWidth(50)
        self.lbl_zoom.setFixedHeight(32)
        self.lbl_zoom.setStyleSheet("font-weight: 600; font-size: 11.5px; color: #0f766e;")
        top_bar.addWidget(self.lbl_zoom)

        self.btn_zoom_in = QPushButton("Zoom +")
        self.btn_zoom_in.setToolTip("Zoom In (or scroll wheel up)")
        self.btn_zoom_in.setFixedHeight(32)
        self.btn_zoom_in.setMinimumWidth(75)
        self.btn_zoom_in.setStyleSheet(style_outline_btn)
        self.btn_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_in.clicked.connect(lambda: self.viewer.zoom_in())
        top_bar.addWidget(self.btn_zoom_in)

        self.btn_zoom_fit = QPushButton("Fit")
        self.btn_zoom_fit.setToolTip("Reset Zoom to 100% Fit (or double click)")
        self.btn_zoom_fit.setFixedHeight(32)
        self.btn_zoom_fit.setMinimumWidth(50)
        self.btn_zoom_fit.setStyleSheet(style_outline_btn)
        self.btn_zoom_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_fit.clicked.connect(lambda: self.viewer.reset_zoom())
        top_bar.addWidget(self.btn_zoom_fit)

        top_bar.addStretch()

        # OCR & Export Shortcuts
        self.btn_open_folder = QPushButton("Open Scan Folder")
        self.btn_open_folder.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 15))
        self.btn_open_folder.setIconSize(QSize(15, 15))
        self.btn_open_folder.setFixedHeight(32)
        self.btn_open_folder.setStyleSheet(style_outline_btn)
        self.btn_open_folder.setToolTip("Open the scanned images directory in File Explorer")
        self.btn_open_folder.clicked.connect(self._open_scan_folder)
        top_bar.addWidget(self.btn_open_folder)

        self.btn_ocr = QPushButton("Extract OCR Text")
        self.btn_ocr.setIcon(get_svg_icon(SVG_OCR, "#ffffff", 15))
        self.btn_ocr.setIconSize(QSize(15, 15))
        self.btn_ocr.setFixedHeight(32)
        self.btn_ocr.setStyleSheet(style_primary_btn)
        self.btn_ocr.clicked.connect(self._on_ocr_clicked)
        top_bar.addWidget(self.btn_ocr)

        self.btn_export = QPushButton("Export Document")
        self.btn_export.setIcon(get_svg_icon(SVG_AUDIT, "#ffffff", 15))
        self.btn_export.setIconSize(QSize(15, 15))
        self.btn_export.setFixedHeight(32)
        self.btn_export.setStyleSheet(style_primary_btn)
        self.btn_export.clicked.connect(lambda: self.export_requested.emit())
        top_bar.addWidget(self.btn_export)

        main_layout.addLayout(top_bar)

        # Central Splitter: Viewer on top, Thumbnails on bottom
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        # High-res Viewer
        self.viewer = PageViewerWidget()
        self.viewer.zoom_changed.connect(lambda z: self.lbl_zoom.setText(f"{int(round(z * 100))}%"))
        self.viewer.image_clicked.connect(self.image_clicked.emit)
        self.viewer.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.viewer.customContextMenuRequested.connect(self._on_viewer_context_menu)
        splitter.addWidget(self.viewer)

        # Bottom Thumbnail Filmstrip
        thumb_container = QWidget()
        thumb_layout = QVBoxLayout(thumb_container)
        thumb_layout.setContentsMargins(0, 4, 0, 0)
        thumb_layout.setSpacing(4)

        strip_header = QHBoxLayout()
        strip_header.addWidget(QLabel("<b>Script Preview</b>"))
        
        self.btn_clear = QPushButton("Clear All")
        self.btn_clear.clicked.connect(self._clear_all_pages)
        strip_header.addStretch()
        strip_header.addWidget(self.btn_clear)
        thumb_layout.addLayout(strip_header)

        self.thumb_list = QListWidget()
        self.thumb_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.thumb_list.setIconSize(QSize(130, 160))
        self.thumb_list.setGridSize(QSize(150, 190))
        self.thumb_list.setMovement(QListWidget.Movement.Static)
        self.thumb_list.setSpacing(10)
        self.thumb_list.setFixedHeight(210)
        self.thumb_list.currentRowChanged.connect(self._on_thumb_selected)
        self.thumb_list.itemClicked.connect(lambda _item: self.image_clicked.emit())
        self.thumb_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.thumb_list.customContextMenuRequested.connect(self._on_thumb_context_menu)
        thumb_layout.addWidget(self.thumb_list)

        splitter.addWidget(thumb_container)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)

        main_layout.addWidget(splitter)

    def refresh_gallery(self, select_last: bool = False, incremental: bool = True):
        """Re-populates thumbnail filmstrip from DocumentManager with incremental append support."""
        pages = self.doc_manager.pages
        total = len(pages)
        curr_count = self.thumb_list.count()

        if incremental and 0 < curr_count <= total:
            for idx in range(curr_count, total):
                page = pages[idx]
                item = QListWidgetItem()
                item.setText(f"Page {page.page_num}")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if page.thumbnail_path and os.path.exists(page.thumbnail_path):
                    pix = QPixmap(page.thumbnail_path)
                    item.setIcon(QIcon(pix))
                self.thumb_list.addItem(item)
            if total > 0 and select_last:
                self.thumb_list.setCurrentRow(total - 1)
            return

        self.thumb_list.clear()
        for idx, page in enumerate(pages):
            item = QListWidgetItem()
            item.setText(f"Page {page.page_num}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            if page.thumbnail_path and os.path.exists(page.thumbnail_path):
                pix = QPixmap(page.thumbnail_path)
                item.setIcon(QIcon(pix))
            self.thumb_list.addItem(item)

        if pages:
            target_idx = (len(pages) - 1) if select_last else (self.current_page_idx if 0 <= self.current_page_idx < len(pages) else 0)
            self.thumb_list.setCurrentRow(target_idx)
        else:
            self.current_page_idx = -1
            self.viewer.set_image(None)
            self.page_info_lbl.setText("Page: 0 / 0")

    def _on_thumb_selected(self, row: int):
        if 0 <= row < len(self.doc_manager.pages):
            self.current_page_idx = row
            page = self.doc_manager.pages[row]
            self.page_info_lbl.setText(f"Page: {row + 1} / {len(self.doc_manager.pages)}")
            self.viewer.reset_zoom()
            
            # Load high res image
            img_bgr = page.get_display_image()
            if img_bgr is not None:
                # Convert BGR to QPixmap
                h, w, ch = img_bgr.shape
                bytes_per_line = ch * w
                qimg = QImage(img_bgr.data, w, h, bytes_per_line, QImage.Format.Format_BGR888)
                self.viewer.set_image(QPixmap.fromImage(qimg))
                
            # Update color combo box without triggering signal (if present)
            if hasattr(self, "color_combo"):
                self.color_combo.blockSignals(True)
                idx = self.color_combo.findData(page.color_mode)
                if idx >= 0:
                    self.color_combo.setCurrentIndex(idx)
                self.color_combo.blockSignals(False)

            self.page_selected.emit(row)

    def _on_color_mode_changed(self, combo_idx: int):
        if hasattr(self, "color_combo") and 0 <= self.current_page_idx < len(self.doc_manager.pages):
            mode = self.color_combo.itemData(combo_idx)
            self.doc_manager.reprocess_page(self.current_page_idx, mode)
            self.refresh_gallery(select_last=False)

    def _rotate_current(self, delta: int):
        if 0 <= self.current_page_idx < len(self.doc_manager.pages):
            self.doc_manager.rotate_page(self.current_page_idx, delta)
            self._on_thumb_selected(self.current_page_idx)
            self.page_rotated.emit()

    def _delete_current(self):
        if 0 <= self.current_page_idx < len(self.doc_manager.pages):
            deleted_idx = self.current_page_idx
            from .osm_scanner_view import StyledConfirmDialog
            dlg = StyledConfirmDialog(
                title="Confirm Delete",
                headline=f"Delete Page {deleted_idx + 1}?",
                description=f"This will permanently delete page #{deleted_idx + 1} from the current project gallery.",
                confirm_text="Delete Page",
                cancel_text="Cancel",
                is_danger=True,
                parent=self.window() or self
            )
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.doc_manager.delete_page(deleted_idx)
                self.refresh_gallery(select_last=False)
                self.page_deleted.emit(deleted_idx)

    def _on_thumb_context_menu(self, pos: QPoint):
        """Displays right-click context menu on thumbnail to Rotate or Delete."""
        item = self.thumb_list.itemAt(pos)
        if not item:
            return
        row = self.thumb_list.row(item)
        if not (0 <= row < len(self.doc_manager.pages)):
            return

        self.current_page_idx = row
        self._on_thumb_selected(row)
        self._show_page_context_menu(row, self.thumb_list.mapToGlobal(pos))

    def _on_viewer_context_menu(self, pos: QPoint):
        """Displays right-click context menu on the large preview viewer to Rotate or Delete."""
        if not (0 <= self.current_page_idx < len(self.doc_manager.pages)):
            return
        self._show_page_context_menu(self.current_page_idx, self.viewer.mapToGlobal(pos))

    def _show_page_context_menu(self, row: int, global_pos: QPoint):
        """Shared context menu for both the large preview viewer and thumbnail strip."""
        if not (0 <= row < len(self.doc_manager.pages)):
            return
        page_num = self.doc_manager.pages[row].page_num if row < len(self.doc_manager.pages) else (row + 1)

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                color: #111827;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                padding: 4px;
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 20px 6px 10px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #f0fdf4;
                color: #0f766e;
                font-weight: 600;
            }
            QMenu::separator {
                height: 1px;
                background-color: #e5e7eb;
                margin: 4px 6px;
            }
        """)

        act_rot_l = menu.addAction("Rotate Left 90°")
        act_rot_l.setIcon(get_svg_icon(SVG_REFRESH, "#0f766e", 14))
        act_rot_l.triggered.connect(lambda: self._rotate_current(-90))

        act_rot_r = menu.addAction("Rotate Right 90°")
        act_rot_r.setIcon(get_svg_icon(SVG_REFRESH, "#0f766e", 14))
        act_rot_r.triggered.connect(lambda: self._rotate_current(90))

        menu.addSeparator()

        act_del = menu.addAction(f"Delete Page {page_num}")
        act_del.setIcon(get_svg_icon(SVG_TRASH, "#dc2626", 14))
        act_del.triggered.connect(self._delete_current)

        menu.exec(global_pos)

    def _clear_all_pages(self):
        if self.doc_manager.pages:
            from .osm_scanner_view import StyledConfirmDialog
            dlg = StyledConfirmDialog(
                title="Confirm Clear",
                headline="Clear All Scanned Pages?",
                description=f"This will remove all {len(self.doc_manager.pages)} scanned pages from the current project session.",
                confirm_text="Clear All",
                cancel_text="Cancel",
                is_danger=True,
                parent=self.window() or self
            )
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.doc_manager.clear_project()
                self.refresh_gallery()
                self.pages_cleared.emit()

    def _on_ocr_clicked(self):
        if 0 <= self.current_page_idx < len(self.doc_manager.pages):
            self.ocr_requested.emit(self.current_page_idx)

    def _reprocess_all_scanner_quality(self):
        if not self.doc_manager.pages:
            return
        for idx in range(len(self.doc_manager.pages)):
            self.doc_manager.reprocess_page(idx, ColorMode.COLOR_ENHANCED)
        self.refresh_gallery(select_last=False)

    def _open_scan_folder(self):
        folder = self.doc_manager.workspace_dir
        if os.path.exists(folder):
            import sys, subprocess
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.call(["open", folder])
            else:
                subprocess.call(["xdg-open", folder])
        else:
            QMessageBox.warning(self, "Folder Not Found", f"Directory does not exist on disk:\n{folder}")
