"""
CZUR OCR Studio & Layout Inspector
Interactive text recognition studio featuring:
- Visual bounding box canvas with confidence color-coding (High / Med / Low)
- Bi-directional linking: click image bounding box to jump to text; click text to highlight box
- Zoom & pan interactive canvas (wheel zoom, fit view, 100%)
- Real-time search with simultaneous document image & text editor highlighting
- Page navigation controls (Previous / Next / Page Selector)
- Multi-mode recognition ('accurate', 'fast', 'paragraph') & multi-language support (English, Hindi, etc.)
- Multi-page batch OCR processing with background worker thread
- Hardware acceleration & accuracy status bar (CUDA GPU detection, average confidence, timings)
- Multi-format document export (Copy, .TXT, .DOCX, Searchable .PDF)
"""

import os
import time
from typing import Optional, Dict, Any, List, Tuple

from PyQt6.QtCore import Qt, pyqtSignal, QThread, QPoint, QPointF, QRectF, QSize
from PyQt6.QtGui import (
    QPixmap, QImage, QColor, QPainter, QPen, QBrush, QTextCursor,
    QTextCharFormat, QFont, QCursor, QWheelEvent, QMouseEvent, QPaintEvent
)
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTextEdit, QLineEdit, QSplitter, QProgressBar, QMessageBox,
    QApplication, QFileDialog, QComboBox, QCheckBox, QToolButton,
    QFrame, QSizePolicy, QToolTip
)

from ..document_manager import DocumentManager, ScannedPage
from ..czur_ocr_engine import CZUROCREngine, is_cuda_available, get_ocr_device_name
from .icons import (
    get_svg_icon,
    SVG_CHEVRON_LEFT,
    SVG_CHEVRON_RIGHT,
    SVG_TARGET,
    SVG_ZAP,
    SVG_LAYOUT,
    SVG_BOOK_OPEN,
    SVG_PLUS,
    SVG_MINUS,
    SVG_MAXIMIZE,
    SVG_COPY,
    SVG_SAVE,
    SVG_FILE_TEXT,
    SVG_AUDIT,
)


# ---------------------------------------------------------------------
# Background Worker Threads
# ---------------------------------------------------------------------
class SinglePageOCRWorker(QThread):
    """Worker thread for recognizing a single page without blocking the UI."""
    ocr_finished = pyqtSignal(dict, int)
    ocr_error = pyqtSignal(str, int)

    def __init__(
        self,
        ocr_engine: CZUROCREngine,
        image_path: str,
        page_idx: int,
        mode: str = "accurate",
        auto_deskew: bool = True,
        parent=None
    ):
        super().__init__(parent)
        self.ocr_engine = ocr_engine
        self.image_path = image_path
        self.page_idx = page_idx
        self.mode = mode
        self.auto_deskew = auto_deskew

    def run(self):
        try:
            res = self.ocr_engine.recognize_text(
                self.image_path,
                mode=self.mode,
                auto_deskew=self.auto_deskew,
                enhance=True
            )
            self.ocr_finished.emit(res, self.page_idx)
        except Exception as e:
            self.ocr_error.emit(str(e), self.page_idx)


# Maintain backward compatibility alias
OCRThread = SinglePageOCRWorker


class BatchOCRWorker(QThread):
    """Worker thread to run OCR across all scanned pages sequentially."""
    page_started = pyqtSignal(int, int)  # current_idx, total
    page_completed = pyqtSignal(int, dict)  # page_idx, res
    batch_finished = pyqtSignal(int, int, float)  # succeeded, failed, total_time

    def __init__(
        self,
        ocr_engine: CZUROCREngine,
        pages: List[ScannedPage],
        mode: str = "fast",
        parent=None
    ):
        super().__init__(parent)
        self.ocr_engine = ocr_engine
        self.pages = pages
        self.mode = mode
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        start_time = time.time()
        succeeded = 0
        failed = 0
        total = len(self.pages)

        for idx, page in enumerate(self.pages):
            if self._is_cancelled:
                break

            self.page_started.emit(idx, total)
            target_path = (
                page.processed_path
                if (os.path.exists(page.processed_path) and os.path.getsize(page.processed_path) > 0)
                else page.raw_path
            )

            try:
                res = self.ocr_engine.recognize_text(target_path, mode=self.mode)
                if res.get("success", False):
                    page.ocr_data = res
                    succeeded += 1
                else:
                    failed += 1
                self.page_completed.emit(idx, res)
            except Exception:
                failed += 1

        total_time = time.time() - start_time
        self.batch_finished.emit(succeeded, failed, total_time)


# ---------------------------------------------------------------------
# Interactive OCR Visual Canvas
# ---------------------------------------------------------------------
class InteractiveOCRCanvas(QWidget):
    """
    High-performance document canvas rendering scanned pages with:
    - Bounding box overlays color-coded by confidence (Green/Amber/Red)
    - Hover tooltips and highlights
    - Click selection emitting box_clicked
    - Live search highlighting in sync with text editor
    - Smooth pan & zoom controls
    """
    box_clicked = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._pixmap: Optional[QPixmap] = None
        self._image_size: Tuple[int, int] = (1, 1)  # (w, h)
        self._blocks: List[Dict[str, Any]] = []
        self._selected_block: Optional[Dict[str, Any]] = None
        self._hovered_block: Optional[Dict[str, Any]] = None
        self._search_query: str = ""

        self._show_boxes: bool = True
        self._show_low_conf_only: bool = False

        # Zoom & Pan State
        self._zoom_factor: float = 1.0
        self._pan_x: float = 0.0
        self._pan_y: float = 0.0
        self._is_panning: bool = False
        self._last_mouse_pos: QPoint = QPoint()

        self.setStyleSheet("background-color: #090d16; border-radius: 8px;")

    def set_image(self, pixmap: QPixmap, original_size: Tuple[int, int]):
        self._pixmap = pixmap
        self._image_size = original_size
        self._selected_block = None
        self._hovered_block = None
        self.reset_view()
        self.update()

    def set_blocks(self, blocks: List[Dict[str, Any]]):
        self._blocks = blocks or []
        self._selected_block = None
        self._hovered_block = None
        self.update()

    def set_selected_block(self, block: Optional[Dict[str, Any]]):
        self._selected_block = block
        self.update()

    def set_search_query(self, query: str):
        self._search_query = query.strip().lower()
        self.update()

    def set_show_boxes(self, show: bool):
        self._show_boxes = show
        self.update()

    def set_low_conf_only(self, show_low_only: bool):
        self._show_low_conf_only = show_low_only
        self.update()

    def zoom_in(self):
        self._zoom_factor = min(4.0, self._zoom_factor * 1.25)
        self.update()

    def zoom_out(self):
        self._zoom_factor = max(0.4, self._zoom_factor / 1.25)
        self.update()

    def reset_view(self):
        self._zoom_factor = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self.update()

    def _get_transform_params(self) -> Tuple[float, float, float, float, float]:
        """Returns (scale, draw_w, draw_h, offset_x, offset_y)."""
        w, h = self._image_size
        if w <= 0 or h <= 0:
            return 1.0, 1.0, 1.0, 0.0, 0.0

        canvas_w = max(10, self.width())
        canvas_h = max(10, self.height())

        fit_scale = min(canvas_w / float(w), canvas_h / float(h)) * 0.96
        scale = fit_scale * self._zoom_factor
        draw_w = w * scale
        draw_h = h * scale
        offset_x = (canvas_w - draw_w) / 2.0 + self._pan_x
        offset_y = (canvas_h - draw_h) / 2.0 + self._pan_y

        return scale, draw_w, draw_h, offset_x, offset_y

    def _canvas_to_image_coords(self, cx: float, cy: float) -> Tuple[int, int]:
        scale, _, _, offset_x, offset_y = self._get_transform_params()
        if scale <= 0:
            return 0, 0
        px = int((cx - offset_x) / scale)
        py = int((cy - offset_y) / scale)
        return px, py

    def _find_block_at(self, px: int, py: int) -> Optional[Dict[str, Any]]:
        if not self._blocks:
            return None
        # Reverse search so topmost blocks take precedence
        for block in reversed(self._blocks):
            rect = block.get("rect")
            if rect and len(rect) == 4:
                rx, ry, rw, rh = rect
                if rx <= px <= rx + rw and ry <= py <= ry + rh:
                    return block
            else:
                bbox = block.get("bbox")
                if bbox and len(bbox) >= 4:
                    xs = [pt[0] for pt in bbox]
                    ys = [pt[1] for pt in bbox]
                    if min(xs) <= px <= max(xs) and min(ys) <= py <= max(ys):
                        return block
        return None

    def paintEvent(self, event: QPaintEvent):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Background fill
        painter.fillRect(self.rect(), QColor("#090d16"))

        if self._pixmap is None or self._pixmap.isNull():
            painter.setPen(QColor("#64748b"))
            painter.setFont(QFont("Segoe UI", 12))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No page image loaded")
            return

        scale, draw_w, draw_h, offset_x, offset_y = self._get_transform_params()

        # 1. Draw Document Image
        img_rect = QRectF(offset_x, offset_y, draw_w, draw_h)
        painter.drawPixmap(img_rect.toRect(), self._pixmap)

        # Draw subtle page border and shadow
        painter.setPen(QPen(QColor("#334155"), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(img_rect)

        # 2. Draw Bounding Boxes Overlay
        if self._show_boxes and self._blocks:
            for block in self._blocks:
                conf = block.get("confidence", 0.0)
                if self._show_low_conf_only and conf >= 0.70:
                    continue

                rect = block.get("rect")
                if not rect or len(rect) < 4:
                    continue
                rx, ry, rw, rh = rect

                bx = offset_x + rx * scale
                by = offset_y + ry * scale
                bw = rw * scale
                bh = rh * scale
                box_rect = QRectF(bx, by, bw, bh)

                is_selected = (self._selected_block is not None and self._selected_block == block)
                is_hovered = (self._hovered_block is not None and self._hovered_block == block)
                text_lower = block.get("text", "").lower()
                is_search_match = bool(self._search_query and self._search_query in text_lower)

                # Determine Colors based on state and confidence
                if is_selected:
                    pen = QPen(QColor("#00f0ff"), 2.6)
                    brush = QBrush(QColor(0, 240, 255, 80))
                elif is_search_match:
                    pen = QPen(QColor("#facc15"), 2.4)
                    brush = QBrush(QColor(250, 204, 21, 90))
                elif is_hovered:
                    pen = QPen(QColor("#0f766e"), 2.0)
                    brush = QBrush(QColor(56, 189, 248, 65))
                else:
                    if conf >= 0.80:
                        pen = QPen(QColor("#10b981"), 1.2)  # Emerald High
                        brush = QBrush(QColor(16, 185, 129, 32))
                    elif conf >= 0.50:
                        pen = QPen(QColor("#f59e0b"), 1.2)  # Amber Medium
                        brush = QBrush(QColor(245, 158, 11, 40))
                    else:
                        pen = QPen(QColor("#ef4444"), 1.6)  # Red Low
                        brush = QBrush(QColor(239, 68, 68, 55))

                painter.setPen(pen)
                painter.setBrush(brush)
                painter.drawRoundedRect(box_rect, 2.0, 2.0)

    def mouseMoveEvent(self, event: QMouseEvent):
        pos = event.position()
        if self._is_panning:
            dx = pos.x() - self._last_mouse_pos.x()
            dy = pos.y() - self._last_mouse_pos.y()
            self._pan_x += dx
            self._pan_y += dy
            self._last_mouse_pos = pos.toPoint()
            self.update()
            return

        px, py = self._canvas_to_image_coords(pos.x(), pos.y())
        hit_block = self._find_block_at(px, py)

        if hit_block != self._hovered_block:
            self._hovered_block = hit_block
            self.update()

            if hit_block:
                self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                conf_pct = hit_block.get("confidence", 0.0) * 100.0
                conf_tag = "High" if conf_pct >= 80 else ("Med" if conf_pct >= 50 else "Low")
                tooltip_text = (
                    f"<b>Text:</b> \"{hit_block.get('text', '')}\"<br>"
                    f"<b>Confidence:</b> {conf_pct:.1f}% ({conf_tag})<br>"
                    f"<b>Line:</b> {hit_block.get('line_no', 1)}, <b>Word:</b> {hit_block.get('word_no', 1)}"
                )
                QToolTip.showText(event.globalPosition().toPoint(), tooltip_text, self)
            else:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
                QToolTip.hideText()

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.MiddleButton or (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self._is_panning = True
            self._last_mouse_pos = event.position().toPoint()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            return

        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            px, py = self._canvas_to_image_coords(pos.x(), pos.y())
            hit_block = self._find_block_at(px, py)
            if hit_block:
                self._selected_block = hit_block
                self.update()
                self.box_clicked.emit(hit_block)
            else:
                self._selected_block = None
                self.update()

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.MiddleButton or self._is_panning:
            self._is_panning = False
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

    def wheelEvent(self, event: QWheelEvent):
        # Zoom with wheel
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_in()
        elif delta < 0:
            self.zoom_out()


# ---------------------------------------------------------------------
# Main OCR Inspector Studio Widget
# ---------------------------------------------------------------------
class OCRInspectorWidget(QWidget):
    """
    Modern OCR Text Recognition Studio and Layout Inspector.
    Provides deep bi-directional linking, confidence overlays, page navigation,
    batch processing, search, and multi-format document exporting.
    """
    def __init__(self, doc_manager: DocumentManager, parent=None):
        super().__init__(parent)
        self.doc_manager = doc_manager
        self.ocr_engine = CZUROCREngine(languages=['en'])
        self.current_page_idx = -1
        self._single_worker: Optional[SinglePageOCRWorker] = None
        self._batch_worker: Optional[BatchOCRWorker] = None

        self._setup_ui()
        self._refresh_hardware_status()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(8)

        # Reusable Button and Input Styles (consistent 32px standard)
        style_outline_btn = """
            QPushButton {
                background-color: #ffffff;
                color: #334155;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 600;
                padding: 0 12px;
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

        style_primary_btn = """
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 600;
                padding: 0 14px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
            QPushButton:pressed {
                background-color: #0b534d;
            }
            QPushButton:disabled {
                background-color: #94a3b8;
                color: #e2e8f0;
            }
        """

        style_pdf_btn = """
            QPushButton {
                background-color: #ffffff;
                color: #0f766e;
                border: 1px solid #0f766e;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 600;
                padding: 0 12px;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
                border-color: #0d655e;
            }
            QPushButton:pressed {
                background-color: #ccfbf1;
            }
        """

        style_combo = """
            QComboBox {
                background-color: #ffffff;
                color: #1e293b;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 500;
                padding: 0 10px;
            }
            QComboBox:hover {
                border-color: #94a3b8;
            }
            QComboBox:focus {
                border-color: #0f766e;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border-left: none;
            }
            QComboBox QAbstractItemView {
                background-color: #ffffff;
                color: #1e293b;
                selection-background-color: #f0fdfa;
                selection-color: #0f766e;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px;
            }
        """

        style_tool_btn_square = """
            QToolButton {
                background-color: #ffffff;
                color: #334155;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QToolButton:hover {
                background-color: #f8fafc;
                border-color: #94a3b8;
            }
            QToolButton:pressed {
                background-color: #f1f5f9;
            }
        """

        style_tool_btn_fit = """
            QToolButton {
                background-color: #ffffff;
                color: #334155;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                font-size: 11.5px;
                font-weight: 600;
                padding: 0 10px;
            }
            QToolButton:hover {
                background-color: #f8fafc;
                border-color: #94a3b8;
            }
            QToolButton:pressed {
                background-color: #f1f5f9;
            }
        """

        # -------------------------------------------------------------
        # TOP TOOLBAR 1: Navigation, Mode, Engine Controls
        # -------------------------------------------------------------
        top_bar1 = QHBoxLayout()
        top_bar1.setSpacing(8)

        # Brand Title
        self.lbl_title = QLabel("<b>OCR Text Studio</b>")
        self.lbl_title.setObjectName("brandTitle")
        self.lbl_title.setStyleSheet("font-size: 15px; color: #0f766e; font-weight: bold;")
        top_bar1.addWidget(self.lbl_title)

        top_bar1.addSpacing(6)

        # Page Navigation
        self.btn_prev_page = QPushButton("Prev")
        self.btn_prev_page.setIcon(get_svg_icon(SVG_CHEVRON_LEFT, "#334155", 14))
        self.btn_prev_page.setIconSize(QSize(14, 14))
        self.btn_prev_page.setFixedHeight(32)
        self.btn_prev_page.setStyleSheet(style_outline_btn)
        self.btn_prev_page.setToolTip("Go to previous scanned page")
        self.btn_prev_page.clicked.connect(self._on_prev_page)
        top_bar1.addWidget(self.btn_prev_page)

        self.lbl_page_counter = QLabel("Page 0 of 0")
        self.lbl_page_counter.setStyleSheet("color: #64748b; font-weight: bold; min-width: 65px; text-align: center; font-size: 11.5px;")
        self.lbl_page_counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_bar1.addWidget(self.lbl_page_counter)

        self.btn_next_page = QPushButton("Next")
        self.btn_next_page.setIcon(get_svg_icon(SVG_CHEVRON_RIGHT, "#334155", 14))
        self.btn_next_page.setIconSize(QSize(14, 14))
        self.btn_next_page.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.btn_next_page.setFixedHeight(32)
        self.btn_next_page.setStyleSheet(style_outline_btn)
        self.btn_next_page.setToolTip("Go to next scanned page")
        self.btn_next_page.clicked.connect(self._on_next_page)
        top_bar1.addWidget(self.btn_next_page)

        top_bar1.addSpacing(8)

        # OCR Recognition Mode Selector
        lbl_mode = QLabel("Mode:")
        lbl_mode.setStyleSheet("color: #64748b; font-size: 11.5px; font-weight: 500;")
        top_bar1.addWidget(lbl_mode)

        self.combo_mode = QComboBox()
        self.combo_mode.addItem(get_svg_icon(SVG_TARGET, "#0f766e", 15), "High Accuracy (Ensemble)", "accurate")
        self.combo_mode.addItem(get_svg_icon(SVG_ZAP, "#0f766e", 15), "Fast Mode (Single-Pass)", "fast")
        self.combo_mode.addItem(get_svg_icon(SVG_LAYOUT, "#0f766e", 15), "Paragraph Layout", "paragraph")
        self.combo_mode.setToolTip("Select OCR precision and layout pipeline")
        self.combo_mode.setFixedHeight(32)
        self.combo_mode.setMinimumWidth(190)
        self.combo_mode.setStyleSheet(style_combo)
        top_bar1.addWidget(self.combo_mode)

        # Language Selector
        lbl_lang = QLabel("Language:")
        lbl_lang.setStyleSheet("color: #64748b; font-size: 11.5px; font-weight: 500;")
        top_bar1.addWidget(lbl_lang)

        self.combo_lang = QComboBox()
        self.combo_lang.addItem("English (en)", ["en"])
        self.combo_lang.addItem("Hindi + English (hi, en)", ["hi", "en"])
        self.combo_lang.addItem("Hindi (hi)", ["hi"])
        self.combo_lang.addItem("French (fr)", ["fr"])
        self.combo_lang.addItem("Spanish (es)", ["es"])
        self.combo_lang.addItem("German (de)", ["de"])
        self.combo_lang.setFixedHeight(32)
        self.combo_lang.setMinimumWidth(115)
        self.combo_lang.setStyleSheet(style_combo)
        self.combo_lang.currentIndexChanged.connect(self._on_language_changed)
        top_bar1.addWidget(self.combo_lang)

        top_bar1.addStretch()

        # Run OCR on Current Page
        self.btn_run_ocr = QPushButton("Run OCR (Page)")
        self.btn_run_ocr.setIcon(get_svg_icon(SVG_ZAP, "#ffffff", 14))
        self.btn_run_ocr.setIconSize(QSize(14, 14))
        self.btn_run_ocr.setObjectName("primaryButton")
        self.btn_run_ocr.setFixedHeight(32)
        self.btn_run_ocr.setStyleSheet(style_primary_btn)
        self.btn_run_ocr.clicked.connect(self._run_ocr_current)
        top_bar1.addWidget(self.btn_run_ocr)

        # Batch OCR All Pages
        self.btn_batch_ocr = QPushButton("OCR All Pages")
        self.btn_batch_ocr.setIcon(get_svg_icon(SVG_BOOK_OPEN, "#ffffff", 14))
        self.btn_batch_ocr.setIconSize(QSize(14, 14))
        self.btn_batch_ocr.setToolTip("Run OCR recognition across all pages in the document")
        self.btn_batch_ocr.setFixedHeight(32)
        self.btn_batch_ocr.setStyleSheet(style_primary_btn)
        self.btn_batch_ocr.clicked.connect(self._run_batch_ocr)
        top_bar1.addWidget(self.btn_batch_ocr)

        main_layout.addLayout(top_bar1)

        # -------------------------------------------------------------
        # TOP TOOLBAR 2: Canvas Tools, Search, Exporters
        # -------------------------------------------------------------
        top_bar2 = QHBoxLayout()
        top_bar2.setSpacing(8)

        # Canvas Controls: Zoom & Overlays
        self.btn_zoom_in = QToolButton()
        self.btn_zoom_in.setIcon(get_svg_icon(SVG_PLUS, "#334155", 14))
        self.btn_zoom_in.setIconSize(QSize(14, 14))
        self.btn_zoom_in.setFixedSize(32, 32)
        self.btn_zoom_in.setStyleSheet(style_tool_btn_square)
        self.btn_zoom_in.setToolTip("Zoom In")
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.zoom_in())
        top_bar2.addWidget(self.btn_zoom_in)

        self.btn_zoom_out = QToolButton()
        self.btn_zoom_out.setIcon(get_svg_icon(SVG_MINUS, "#334155", 14))
        self.btn_zoom_out.setIconSize(QSize(14, 14))
        self.btn_zoom_out.setFixedSize(32, 32)
        self.btn_zoom_out.setStyleSheet(style_tool_btn_square)
        self.btn_zoom_out.setToolTip("Zoom Out")
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.zoom_out())
        top_bar2.addWidget(self.btn_zoom_out)

        self.btn_zoom_fit = QToolButton()
        self.btn_zoom_fit.setIcon(get_svg_icon(SVG_MAXIMIZE, "#334155", 14))
        self.btn_zoom_fit.setIconSize(QSize(14, 14))
        self.btn_zoom_fit.setText("Fit")
        self.btn_zoom_fit.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_zoom_fit.setFixedHeight(32)
        self.btn_zoom_fit.setStyleSheet(style_tool_btn_fit)
        self.btn_zoom_fit.setToolTip("Reset Zoom & Fit to Page")
        self.btn_zoom_fit.clicked.connect(lambda: self.canvas.reset_view())
        top_bar2.addWidget(self.btn_zoom_fit)

        # Toggle Bounding Boxes
        self.chk_show_boxes = QCheckBox("Show Boxes")
        self.chk_show_boxes.setStyleSheet("QCheckBox { font-size: 11.5px; color: #334155; }")
        self.chk_show_boxes.setChecked(True)
        self.chk_show_boxes.toggled.connect(lambda val: self.canvas.set_show_boxes(val))
        top_bar2.addWidget(self.chk_show_boxes)

        # Toggle Low-Confidence Filter
        self.chk_low_conf = QCheckBox("Low Conf Only (<70%)")
        self.chk_low_conf.setStyleSheet("QCheckBox { font-size: 11.5px; color: #334155; }")
        self.chk_low_conf.setToolTip("Show only low confidence detections for rapid proofreading")
        self.chk_low_conf.toggled.connect(lambda val: self.canvas.set_low_conf_only(val))
        top_bar2.addWidget(self.chk_low_conf)

        top_bar2.addSpacing(14)

        # Live Search Field
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search text & canvas...")
        self.search_box.textChanged.connect(self._on_search_text)
        self.search_box.setFixedWidth(220)
        self.search_box.setFixedHeight(32)
        self.search_box.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                color: #111827;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
            }
            QLineEdit:hover {
                border-color: #94a3b8;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        top_bar2.addWidget(self.search_box)

        self.lbl_search_count = QLabel("")
        self.lbl_search_count.setStyleSheet("color: #0f766e; font-size: 11px; font-weight: 600;")
        top_bar2.addWidget(self.lbl_search_count)

        top_bar2.addStretch()

        # Document Exporters
        self.btn_copy = QPushButton("Copy")
        self.btn_copy.setIcon(get_svg_icon(SVG_COPY, "#334155", 14))
        self.btn_copy.setIconSize(QSize(14, 14))
        self.btn_copy.setFixedHeight(32)
        self.btn_copy.setStyleSheet(style_outline_btn)
        self.btn_copy.setToolTip("Copy recognized text to clipboard")
        self.btn_copy.clicked.connect(self._copy_to_clipboard)
        top_bar2.addWidget(self.btn_copy)

        self.btn_export_txt = QPushButton(".TXT")
        self.btn_export_txt.setIcon(get_svg_icon(SVG_SAVE, "#334155", 14))
        self.btn_export_txt.setIconSize(QSize(14, 14))
        self.btn_export_txt.setFixedHeight(32)
        self.btn_export_txt.setStyleSheet(style_outline_btn)
        self.btn_export_txt.setToolTip("Save OCR text as plain text file")
        self.btn_export_txt.clicked.connect(self._export_txt)
        top_bar2.addWidget(self.btn_export_txt)

        self.btn_export_docx = QPushButton(".DOCX")
        self.btn_export_docx.setIcon(get_svg_icon(SVG_FILE_TEXT, "#334155", 14))
        self.btn_export_docx.setIconSize(QSize(14, 14))
        self.btn_export_docx.setFixedHeight(32)
        self.btn_export_docx.setStyleSheet(style_outline_btn)
        self.btn_export_docx.setToolTip("Save as Microsoft Word Document")
        self.btn_export_docx.clicked.connect(self._export_docx)
        top_bar2.addWidget(self.btn_export_docx)

        self.btn_export_pdf = QPushButton("Searchable .PDF")
        self.btn_export_pdf.setIcon(get_svg_icon(SVG_AUDIT, "#0f766e", 14))
        self.btn_export_pdf.setIconSize(QSize(14, 14))
        self.btn_export_pdf.setFixedHeight(32)
        self.btn_export_pdf.setStyleSheet(style_pdf_btn)
        self.btn_export_pdf.setToolTip("Export high-quality PDF with embedded invisible searchable text layer")
        self.btn_export_pdf.clicked.connect(self._export_pdf)
        top_bar2.addWidget(self.btn_export_pdf)

        main_layout.addLayout(top_bar2)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(5)
        self.progress_bar.setStyleSheet(
            "QProgressBar { background-color: #e2e8e6; border: none; } QProgressBar::chunk { background-color: #0f766e; }"
        )
        main_layout.addWidget(self.progress_bar)

        # -------------------------------------------------------------
        # MAIN BODY SPLITTER: Left Canvas, Right Text Editor
        # -------------------------------------------------------------
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Left: Interactive OCR Canvas
        self.canvas = InteractiveOCRCanvas(self)
        self.canvas.box_clicked.connect(self._on_canvas_box_clicked)
        splitter.addWidget(self.canvas)

        # Right: Reconstructed Text Editor
        editor_container = QWidget()
        editor_layout = QVBoxLayout(editor_container)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(4)

        lbl_editor_hdr = QLabel("<b>Extracted Text & Layout Structure:</b>")
        lbl_editor_hdr.setStyleSheet("color: #6b7280; font-size: 11px;")
        editor_layout.addWidget(lbl_editor_hdr)

        self.text_edit = QTextEdit()
        self.text_edit.setPlaceholderText("OCR recognized text will appear here. Click words to locate on image...")
        self.text_edit.setFont(QFont("Consolas", 11))
        self.text_edit.setStyleSheet(
            "background-color: #ffffff; color: #111827; border: 1px solid #e2e8e6; border-radius: 6px; padding: 8px;"
        )
        self.text_edit.cursorPositionChanged.connect(self._on_text_cursor_changed)
        editor_layout.addWidget(self.text_edit)

        splitter.addWidget(editor_container)
        splitter.setStretchFactor(0, 11)
        splitter.setStretchFactor(1, 10)
        splitter.setSizes([640, 580])

        main_layout.addWidget(splitter, 1)

        # -------------------------------------------------------------
        # BOTTOM STATUS & METRICS FOOTER
        # -------------------------------------------------------------
        self.footer_bar = QHBoxLayout()
        self.footer_bar.setContentsMargins(4, 2, 4, 2)
        self.footer_bar.setSpacing(12)

        # Hardware Engine Pill
        self.lbl_hw_status = QLabel("Device: Probing...")
        self.lbl_hw_status.setStyleSheet("color: #10b981; font-weight: bold; font-size: 11px;")
        self.footer_bar.addWidget(self.lbl_hw_status)

        self.footer_bar.addSpacing(8)

        # Confidence Badge
        self.lbl_confidence = QLabel("Confidence: --")
        self.lbl_confidence.setStyleSheet("color: #64748b; font-size: 11px;")
        self.footer_bar.addWidget(self.lbl_confidence)

        # Word & Char Count
        self.lbl_counts = QLabel("Words: 0 | Chars: 0")
        self.lbl_counts.setStyleSheet("color: #64748b; font-size: 11px;")
        self.footer_bar.addWidget(self.lbl_counts)

        # Latency / Timing
        self.lbl_timing = QLabel("Time: --")
        self.lbl_timing.setStyleSheet("color: #64748b; font-size: 11px;")
        self.footer_bar.addWidget(self.lbl_timing)

        # Deskew Angle
        self.lbl_deskew = QLabel("Deskew: 0.0°")
        self.lbl_deskew.setStyleSheet("color: #64748b; font-size: 11px;")
        self.footer_bar.addWidget(self.lbl_deskew)

        self.footer_bar.addStretch()

        # Legend Pills
        lbl_legend = QLabel(
            "<span style='color:#10b981;'>■ &ge;80% High</span> &nbsp; "
            "<span style='color:#f59e0b;'>■ 50-80% Med</span> &nbsp; "
            "<span style='color:#ef4444;'>■ &lt;50% Low</span>"
        )
        lbl_legend.setStyleSheet("font-size: 11px;")
        self.footer_bar.addWidget(lbl_legend)

        main_layout.addLayout(self.footer_bar)

    def _refresh_hardware_status(self):
        dev_info = self.ocr_engine.device_info
        if dev_info.get("use_gpu") and dev_info.get("cuda_available"):
            self.lbl_hw_status.setText(f"GPU Accelerated: {dev_info.get('device_name')}")
            self.lbl_hw_status.setStyleSheet("color: #10b981; font-weight: bold; font-size: 11px;")
        else:
            self.lbl_hw_status.setText("CPU Engine (No CUDA)")
            self.lbl_hw_status.setStyleSheet("color: #64748b; font-size: 11px;")

    # -------------------------------------------------------------
    # Page Navigation & Loading
    # -------------------------------------------------------------
    def load_page(self, page_index: int):
        """Loads specified page for inspection and triggers OCR if not cached."""
        total_pages = len(self.doc_manager.pages)
        if total_pages == 0:
            self.current_page_idx = -1
            if hasattr(self, "lbl_title"):
                self.lbl_title.setText("<b>OCR Text Studio</b>")
            self.lbl_page_counter.setText("Page 0 of 0")
            self.btn_prev_page.setEnabled(False)
            self.btn_next_page.setEnabled(False)
            self.text_edit.clear()
            self.canvas.set_image(QPixmap(), (1, 1))
            return

        idx = max(0, min(page_index, total_pages - 1))
        self.current_page_idx = idx
        page = self.doc_manager.pages[idx]

        self.lbl_title.setText(f"<b>OCR Text Studio — Page {page.page_num}</b>")
        self.lbl_page_counter.setText(f"Page {page.page_num} of {total_pages}")
        self.btn_prev_page.setEnabled(idx > 0)
        self.btn_next_page.setEnabled(idx < total_pages - 1)

        # Load image into Canvas
        img = page.get_display_image()
        if img is not None:
            h, w = img.shape[:2]
            qimg = QImage(img.data, w, h, img.strides[0], QImage.Format.Format_BGR888)
            pix = QPixmap.fromImage(qimg)
            self.canvas.set_image(pix, (w, h))
        else:
            self.canvas.set_image(QPixmap(), (1, 1))

        # Check existing OCR data
        if page.ocr_data and page.ocr_data.get("full_text"):
            self._display_ocr_results(page.ocr_data)
        else:
            self._run_ocr_current()

    def _on_prev_page(self):
        if self.current_page_idx > 0:
            self.load_page(self.current_page_idx - 1)

    def _on_next_page(self):
        if self.current_page_idx < len(self.doc_manager.pages) - 1:
            self.load_page(self.current_page_idx + 1)

    def _on_language_changed(self):
        selected_langs = self.combo_lang.currentData()
        if selected_langs:
            self.ocr_engine = CZUROCREngine(languages=selected_langs)
            self._refresh_hardware_status()
            # If current page loaded, re-run OCR with new language
            if self.current_page_idx >= 0:
                self._run_ocr_current()

    # -------------------------------------------------------------
    # OCR Execution
    # -------------------------------------------------------------
    def _run_ocr_current(self):
        if not (0 <= self.current_page_idx < len(self.doc_manager.pages)):
            return

        page = self.doc_manager.pages[self.current_page_idx]
        self.progress_bar.setVisible(True)
        self.btn_run_ocr.setEnabled(False)
        self.text_edit.setPlaceholderText("Extracting high-accuracy text via OCR engine, please wait...")

        target_path = (
            page.processed_path
            if (os.path.exists(page.processed_path) and os.path.getsize(page.processed_path) > 0)
            else page.raw_path
        )

        mode = self.combo_mode.currentData() or "accurate"

        if self._single_worker and self._single_worker.isRunning():
            self._single_worker.terminate()
            self._single_worker.wait()

        self._single_worker = SinglePageOCRWorker(
            self.ocr_engine, target_path, self.current_page_idx, mode=mode, auto_deskew=True, parent=self
        )
        self._single_worker.ocr_finished.connect(self._on_ocr_finished)
        self._single_worker.ocr_error.connect(self._on_ocr_error)
        self._single_worker.start()

    def _on_ocr_finished(self, res: dict, page_idx: int):
        self.progress_bar.setVisible(False)
        self.btn_run_ocr.setEnabled(True)

        if 0 <= page_idx < len(self.doc_manager.pages):
            page = self.doc_manager.pages[page_idx]
            page.ocr_data = res

            if page_idx == self.current_page_idx:
                self._display_ocr_results(res)

    def _on_ocr_error(self, err_msg: str, page_idx: int):
        self.progress_bar.setVisible(False)
        self.btn_run_ocr.setEnabled(True)
        if page_idx == self.current_page_idx:
            self.text_edit.setPlainText(f"OCR Recognition Error:\n{err_msg}")
            self.lbl_confidence.setText("Confidence: Error")

    def _display_ocr_results(self, res: dict):
        full_text = res.get("full_text", "")
        blocks = res.get("blocks", [])

        if full_text:
            self.text_edit.setPlainText(full_text)
        else:
            self.text_edit.setPlainText("")
            self.text_edit.setPlaceholderText("No text detected on this scanned document page.")

        self.canvas.set_blocks(blocks)

        # Update metrics footer
        stats = res.get("statistics", {})
        avg_conf = stats.get("avg_confidence", 0.0) * 100.0
        word_count = stats.get("word_count", len(blocks))
        char_count = stats.get("char_count", len(full_text.replace(" ", "").replace("\n", "")))
        duration_ms = stats.get("duration_ms", 0)
        deskew_angle = stats.get("deskew_angle", 0.0)

        conf_color = "#10b981" if avg_conf >= 80 else ("#f59e0b" if avg_conf >= 50 else "#ef4444")
        self.lbl_confidence.setText(f"<span style='color:{conf_color}; font-weight:bold;'>Avg Conf: {avg_conf:.1f}%</span>")
        self.lbl_counts.setText(f"Words: {word_count} | Chars: {char_count}")
        self.lbl_timing.setText(f"Time: {duration_ms} ms")
        self.lbl_deskew.setText(f"Deskew: {deskew_angle:+.1f}°")

    # -------------------------------------------------------------
    # Batch OCR Across All Pages
    # -------------------------------------------------------------
    def _run_batch_ocr(self):
        total_pages = len(self.doc_manager.pages)
        if total_pages == 0:
            QMessageBox.information(self, "No Pages", "No scanned pages in the document to process.")
            return

        confirm = QMessageBox.question(
            self,
            "Batch OCR Processing",
            f"Run OCR across all {total_pages} scanned page(s)?\nHardware acceleration will process pages in sequence.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, total_pages)
        self.progress_bar.setValue(0)
        self.btn_batch_ocr.setEnabled(False)
        self.btn_run_ocr.setEnabled(False)

        mode = self.combo_mode.currentData() or "fast"
        self._batch_worker = BatchOCRWorker(self.ocr_engine, self.doc_manager.pages, mode=mode, parent=self)
        self._batch_worker.page_started.connect(self._on_batch_page_started)
        self._batch_worker.page_completed.connect(self._on_batch_page_done)
        self._batch_worker.batch_finished.connect(self._on_batch_finished)
        self._batch_worker.start()

    def _on_batch_page_started(self, idx: int, total: int):
        self.progress_bar.setValue(idx)
        self.lbl_page_counter.setText(f"Processing {idx + 1}/{total}...")

    def _on_batch_page_done(self, idx: int, res: dict):
        if idx == self.current_page_idx:
            self._display_ocr_results(res)

    def _on_batch_finished(self, succeeded: int, failed: int, total_time: float):
        self.progress_bar.setVisible(False)
        self.btn_batch_ocr.setEnabled(True)
        self.btn_run_ocr.setEnabled(True)

        if 0 <= self.current_page_idx < len(self.doc_manager.pages):
            page = self.doc_manager.pages[self.current_page_idx]
            self.lbl_page_counter.setText(f"Page {page.page_num} of {len(self.doc_manager.pages)}")
            if page.ocr_data:
                self._display_ocr_results(page.ocr_data)

        QMessageBox.information(
            self,
            "Batch OCR Completed",
            f"Processed {succeeded + failed} page(s) in {total_time:.2f} seconds.\n"
            f"Succeeded: {succeeded}\n"
            f"Errors: {failed}"
        )

    # -------------------------------------------------------------
    # Bi-Directional Linking & Canvas Interaction
    # -------------------------------------------------------------
    def _on_canvas_box_clicked(self, block: dict):
        """Image box clicked -> highlight and scroll to text in text editor."""
        target_text = block.get("text", "")
        if not target_text:
            return

        doc = self.text_edit.document()
        cursor = doc.find(target_text)
        if not cursor.isNull():
            self.text_edit.setTextCursor(cursor)
            self.text_edit.ensureCursorVisible()

    def _on_text_cursor_changed(self):
        """Text editor cursor moved -> highlight corresponding word on canvas."""
        cursor = self.text_edit.textCursor()
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        word = cursor.selectedText().strip()
        if not word:
            return

        # Find matching block on current page
        if 0 <= self.current_page_idx < len(self.doc_manager.pages):
            page = self.doc_manager.pages[self.current_page_idx]
            if page.ocr_data and "blocks" in page.ocr_data:
                for b in page.ocr_data["blocks"]:
                    if b.get("text", "").strip().lower() == word.lower():
                        self.canvas.set_selected_block(b)
                        return

    # -------------------------------------------------------------
    # Live Search in Text and Canvas
    # -------------------------------------------------------------
    def _on_search_text(self, query: str):
        self.canvas.set_search_query(query)

        if not query:
            self.lbl_search_count.setText("")
            # Clear text highlights
            cursor = self.text_edit.textCursor()
            cursor.clearSelection()
            self.text_edit.setTextCursor(cursor)
            return

        # Highlight in text editor
        document = self.text_edit.document()
        cursor = QTextCursor(document)
        format_match = QTextCharFormat()
        format_match.setBackground(QColor("#facc15"))
        format_match.setForeground(QColor("#000000"))

        count = 0
        while not cursor.isNull() and not cursor.atEnd():
            cursor = document.find(query, cursor)
            if not cursor.isNull():
                cursor.mergeCharFormat(format_match)
                count += 1

        self.lbl_search_count.setText(f"{count} match{'es' if count != 1 else ''}")

    # -------------------------------------------------------------
    # Document Exporters
    # -------------------------------------------------------------
    def _copy_to_clipboard(self):
        text = self.text_edit.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            QMessageBox.information(self, "Copied", "Text copied to clipboard.")
        else:
            QMessageBox.warning(self, "No Text", "No text to copy.")

    def _export_txt(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Text File", "Scanned_Text.txt", "Text Files (*.txt)")
        if path:
            ok = self.doc_manager.export_text(path)
            if ok:
                QMessageBox.information(self, "Exported", f"Saved successfully to:\n{path}")
            else:
                QMessageBox.critical(self, "Error", "Failed to export text file.")

    def _export_docx(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Word Document", "Scanned_Document.docx", "Word Documents (*.docx)")
        if path:
            ok = self.doc_manager.export_docx(path)
            if ok:
                QMessageBox.information(self, "Exported", f"Saved Word document to:\n{path}")
            else:
                QMessageBox.critical(self, "Error", "Failed to export DOCX file.")

    def _export_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Searchable PDF", "Searchable_Document.pdf", "PDF Documents (*.pdf)")
        if path:
            ok = self.doc_manager.export_pdf(path, include_ocr=True)
            if ok:
                QMessageBox.information(
                    self,
                    "Exported",
                    f"Saved Searchable PDF with embedded text layer to:\n{path}"
                )
            else:
                QMessageBox.critical(self, "Error", "Failed to export searchable PDF.")

