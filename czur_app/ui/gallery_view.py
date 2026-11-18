"""
CZUR Gallery & Page Review Widget
Thumbnail filmstrip, high-res viewer, rotate, reorder, delete, and instant color mode reprocessing.
"""

import os
from typing import Optional, List

from PyQt6.QtCore import Qt, QSize, pyqtSignal
from PyQt6.QtGui import QPixmap, QIcon, QImage, QPainter, QColor, QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QComboBox, QSplitter, QScrollArea,
    QMessageBox, QButtonGroup, QRadioButton, QFrame
)

from ..theme import theme_manager
from ..document_manager import DocumentManager, ScannedPage
from ..czur_image_processor import ColorMode


class PageViewerWidget(QWidget):
    """Interactive high-resolution image viewer with zoom/fit."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap: Optional[QPixmap] = None
        self._zoom = 1.0

    def set_image(self, pixmap: Optional[QPixmap]):
        self._pixmap = pixmap
        self.update()

    def set_zoom(self, zoom: float):
        self._zoom = max(0.2, min(5.0, zoom))
        self.update()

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
            dx = (rect.width() - dw) / 2.0
            dy = (rect.height() - dh) / 2.0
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

        self.page_info_lbl = QLabel("Page: -- / --")
        self.page_info_lbl.setObjectName("brandTitle")
        top_bar.addWidget(self.page_info_lbl)

        top_bar.addSpacing(20)

        # Quick Processing Presets
        top_bar.addWidget(QLabel("Color Mode:"))
        self.color_combo = QComboBox()
        self.color_combo.addItem("✨ Color Enhanced (Scanner Quality)", ColorMode.COLOR_ENHANCED)
        self.color_combo.addItem("🎨 Original Color (Raw Feed)", ColorMode.ORIGINAL)
        self.color_combo.addItem("📄 Document B&W", ColorMode.DOCUMENT_BW)
        self.color_combo.addItem("🌓 Grayscale", ColorMode.GRAYSCALE)
        self.color_combo.addItem("🔴 Stamp Preserve", ColorMode.STAMP_PRESERVE)
        self.color_combo.currentIndexChanged.connect(self._on_color_mode_changed)
        top_bar.addWidget(self.color_combo)

        self.btn_enhance_all = QPushButton("✨ Enhance All to Scan Quality")
        self.btn_enhance_all.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 4px 10px; border-radius: 4px;")
        self.btn_enhance_all.setToolTip("Batch-enhances all pages with professional paper whitening, shadow removal, and contrast boost")
        self.btn_enhance_all.clicked.connect(self._reprocess_all_scanner_quality)
        top_bar.addWidget(self.btn_enhance_all)

        # Rotate Buttons
        self.btn_rot_left = QPushButton("↺ Rotate 90°")
        self.btn_rot_left.clicked.connect(lambda: self._rotate_current(270))
        top_bar.addWidget(self.btn_rot_left)

        self.btn_rot_right = QPushButton("↻ Rotate 90°")
        self.btn_rot_right.clicked.connect(lambda: self._rotate_current(90))
        top_bar.addWidget(self.btn_rot_right)

        # Delete Page
        self.btn_delete = QPushButton("🗑 Delete")
        self.btn_delete.setObjectName("dangerButton")
        self.btn_delete.clicked.connect(self._delete_current)
        top_bar.addWidget(self.btn_delete)

        top_bar.addStretch()

        # OCR & Export Shortcuts
        self.btn_open_folder = QPushButton("📂 Open Scan Folder")
        self.btn_open_folder.setToolTip("Open the scanned images directory in File Explorer")
        self.btn_open_folder.clicked.connect(self._open_scan_folder)
        top_bar.addWidget(self.btn_open_folder)

        self.btn_ocr = QPushButton("🔍 Extract OCR Text")
        self.btn_ocr.setObjectName("infoButton")
        self.btn_ocr.clicked.connect(self._on_ocr_clicked)
        top_bar.addWidget(self.btn_ocr)

        self.btn_export = QPushButton("📤 Export Document")
        self.btn_export.setObjectName("primaryButton")
        self.btn_export.clicked.connect(lambda: self.export_requested.emit())
        top_bar.addWidget(self.btn_export)

        main_layout.addLayout(top_bar)

        # Central Splitter: Viewer on top, Thumbnails on bottom
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        # High-res Viewer
        self.viewer = PageViewerWidget()
        splitter.addWidget(self.viewer)

        # Bottom Thumbnail Filmstrip
        thumb_container = QWidget()
        thumb_layout = QVBoxLayout(thumb_container)
        thumb_layout.setContentsMargins(0, 4, 0, 0)
        thumb_layout.setSpacing(4)

        strip_header = QHBoxLayout()
        strip_header.addWidget(QLabel("<b>Project Filmstrip</b>"))
        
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
        thumb_layout.addWidget(self.thumb_list)

        splitter.addWidget(thumb_container)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)

        main_layout.addWidget(splitter)

    def refresh_gallery(self, select_last: bool = False):
        """Re-populates thumbnail filmstrip from DocumentManager."""
        self.thumb_list.clear()
        pages = self.doc_manager.pages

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
            
            # Load high res image
            img_bgr = page.get_display_image()
            if img_bgr is not None:
                # Convert BGR to QPixmap
                h, w, ch = img_bgr.shape
                bytes_per_line = ch * w
                qimg = QImage(img_bgr.data, w, h, bytes_per_line, QImage.Format.Format_BGR888)
                self.viewer.set_image(QPixmap.fromImage(qimg))
                
            # Update color combo box without triggering signal
            self.color_combo.blockSignals(True)
            idx = self.color_combo.findData(page.color_mode)
            if idx >= 0:
                self.color_combo.setCurrentIndex(idx)
            self.color_combo.blockSignals(False)

            self.page_selected.emit(row)

    def _on_color_mode_changed(self, combo_idx: int):
        if 0 <= self.current_page_idx < len(self.doc_manager.pages):
            mode = self.color_combo.itemData(combo_idx)
            self.doc_manager.reprocess_page(self.current_page_idx, mode)
            self.refresh_gallery(select_last=False)

    def _rotate_current(self, delta: int):
        if 0 <= self.current_page_idx < len(self.doc_manager.pages):
            self.doc_manager.rotate_page(self.current_page_idx, delta)
            self._on_thumb_selected(self.current_page_idx)

    def _delete_current(self):
        if 0 <= self.current_page_idx < len(self.doc_manager.pages):
            res = QMessageBox.question(
                self, "Confirm Delete",
                f"Are you sure you want to delete Page {self.current_page_idx + 1}?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if res == QMessageBox.StandardButton.Yes:
                self.doc_manager.delete_page(self.current_page_idx)
                self.refresh_gallery(select_last=False)

    def _clear_all_pages(self):
        if self.doc_manager.pages:
            res = QMessageBox.question(
                self, "Confirm Clear",
                "Are you sure you want to clear all scanned pages?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if res == QMessageBox.StandardButton.Yes:
                self.doc_manager.clear_project()
                self.refresh_gallery()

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
