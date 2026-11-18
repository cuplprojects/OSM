"""
Visual Template Editor & Interactive Drawing Canvas for OSM Scanner
Provides:
- Interactive multi-layer canvas for drawing:
  1. Page Crop Dimension Margin (Green)
  2. Page Number OCR ROI (Sky Blue) with live OCR testing
  3. Booklet Barcode ROI (Amber) with live Barcode decoding test
  4. Confidential Blur / Redaction ROI (Rose) with live blur preview
- Comprehensive parameter configuration:
  - Total Booklet Pages (e.g. 32)
  - Printable Page Range (e.g. 1 to 30)
  - Barcode Availability toggle
  - Blur Region & Start Pages Count
  - Unnumbered Skip Cover Pages count
"""

import os
import re
import logging
from typing import Dict, Any, List, Optional, Tuple

from PyQt6.QtCore import Qt, QRect, QPoint, QSize, pyqtSignal
from PyQt6.QtGui import (
    QPainter, QPen, QBrush, QColor, QFont, QPixmap, QImage,
    QCursor, QMouseEvent, QPaintEvent
)
from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QSpinBox, QCheckBox, QComboBox, QGroupBox, QFormLayout,
    QFileDialog, QMessageBox, QSplitter, QRadioButton, QButtonGroup,
    QFrame, QScrollArea, QToolTip
)

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from database.connection import get_db_connection
from services.barcode_reader import BarcodeReader
from services.page_number_validator import PageNumberValidator
from czur_app.czur_ocr_engine import CZUROCREngine

logger = logging.getLogger("VisualTemplateEditor")


# =============================================================================
# Interactive ROI Drawing Canvas
# =============================================================================
class TemplateDrawingCanvas(QWidget):
    """
    Interactive Canvas supporting visual selection and manipulation of:
    - Page Dimension Crop Margin (GREEN)
    - Page Number OCR Area (BLUE)
    - Candidate Barcode ROI (AMBER)
    - Confidential Blur Mask ROI (ROSE)
    """
    roi_changed = pyqtSignal(str, tuple)  # mode, (x, y, w, h) in image pixels

    MODE_NONE = "none"
    MODE_PAGE_CROP = "page_crop"
    MODE_PAGE_NO = "page_no"
    MODE_BARCODE = "barcode"
    MODE_BLUR = "blur"

    HANDLE_SIZE = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 420)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.current_image_path: Optional[str] = None
        self.cv_image: Optional[np.ndarray] = None
        self.pixmap: Optional[QPixmap] = None
        self.img_w: int = 2400
        self.img_h: int = 3200

        self.current_mode: str = self.MODE_PAGE_CROP
        self.preview_blur: bool = False

        # ROIs in Image Coordinate space (x, y, w, h)
        self.roi_page_crop: Optional[Tuple[int, int, int, int]] = (100, 100, 2200, 3000)
        self.roi_page_no: Optional[Tuple[int, int, int, int]] = (1850, 150, 350, 160)
        self.roi_barcode: Optional[Tuple[int, int, int, int]] = (1200, 120, 600, 220)
        self.roi_blur: Optional[Tuple[int, int, int, int]] = (200, 400, 800, 350)
        self.has_barcode: bool = True
        self.has_page_number: bool = True

        # Interaction State
        self.is_drawing = False
        self.is_dragging = False
        self.active_handle = None  # None, 'TL', 'TR', 'BL', 'BR', 'MOVE'
        self.drag_start_pos = QPoint()
        self.draw_start_img_pt = None
        self.drag_orig_rect = None

        self.brightness_adjustment: int = 0

        # Create default placeholder canvas
        self._create_placeholder_image(page_num=1)

    def _create_placeholder_image(self, page_num: int = 1):
        """Generates a high-res sample booklet page template for instant visual feedback."""
        h, w = 1600, 1200
        blank = np.full((h, w, 3), 250, dtype=np.uint8)
        # Add sample borders and booklet mock text
        cv2.rectangle(blank, (50, 50), (w - 50, h - 50), (210, 210, 210), 2)
        if page_num == 1:
            cv2.putText(blank, "EXAMINATION BOOKLET - COVER PAGE 01", (100, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (70, 70, 70), 2)
            cv2.putText(blank, "Page No: 01", (w - 240, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 180), 2)
            cv2.rectangle(blank, (w - 380, 70), (w - 60, 210), (220, 180, 100), 1)

            # Sample barcode graphic
            cv2.putText(blank, "BARCODE: *EXAM-2026-B1001*", (w // 2 - 200, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (120, 80, 20), 1)
            for i in range(25):
                bx = (w // 2 - 190) + i * 14
                bw = 4 if i % 3 == 0 else (2 if i % 2 == 0 else 7)
                cv2.rectangle(blank, (bx, 130), (bx + bw, 210), (30, 30, 30), -1)

            # Candidate Details area (for blur sample)
            cv2.rectangle(blank, (100, 280), (550, 500), (200, 200, 200), 1)
            cv2.putText(blank, "Candidate Roll No: 2026-ENG-89104", (110, 320), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (50, 50, 50), 1)
            cv2.putText(blank, "Subject: Computer Science (CS-201)", (110, 360), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (50, 50, 50), 1)
            cv2.putText(blank, "Exam Center Code: 0492-North", (110, 400), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (50, 50, 50), 1)

            # Mock Answer lines
            for y in range(560, h - 120, 40):
                cv2.line(blank, (100, y), (w - 100, y), (225, 230, 235), 1)
        else:
            cv2.putText(blank, f"EXAMINATION BOOKLET - CONTENT PAGE {page_num:02d}", (100, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (70, 70, 70), 2)
            cv2.putText(blank, f"Page No: {page_num:02d}", (w - 240, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 180), 2)
            cv2.rectangle(blank, (w - 380, 70), (w - 60, 210), (220, 180, 100), 1)
            # Question and answers
            cv2.putText(blank, f"Section A - Question {page_num-1}: Write your detailed answers below.", (105, 270), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (50, 50, 50), 1)
            for y in range(320, h - 120, 40):
                cv2.line(blank, (100, y), (w - 100, y), (230, 235, 240), 1)

        self.cv_image = blank
        self.img_h, self.img_w = h, w
        self.roi_page_crop = (40, 40, w - 80, h - 80)
        self.roi_page_no = (w - 380, 70, 320, 140)
        self.roi_barcode = (w // 2 - 210, 70, 420, 160)
        self.roi_blur = (90, 270, 480, 240)
        self._update_pixmap()

    def create_mock_page(self, page_num: int = 1):
        """Generates mock page for sample booklet navigation."""
        self._create_placeholder_image(page_num=page_num)
        self.update()

    def load_image(self, image_path: str):
        """Loads a real scanned image into the canvas."""
        if not os.path.exists(image_path):
            return False
        try:
            img = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return False
            self.cv_image = img
            self.current_image_path = image_path
            self.img_h, self.img_w = img.shape[:2]

            # Adjust default ROIs relative to real resolution
            self.roi_page_crop = (int(self.img_w * 0.03), int(self.img_h * 0.02), int(self.img_w * 0.94), int(self.img_h * 0.96))
            self.roi_page_no = (int(self.img_w * 0.70), int(self.img_h * 0.02), int(self.img_w * 0.26), int(self.img_h * 0.10))
            self.roi_barcode = (int(self.img_w * 0.35), int(self.img_h * 0.02), int(self.img_w * 0.32), int(self.img_h * 0.10))
            self.roi_blur = (int(self.img_w * 0.08), int(self.img_h * 0.10), int(self.img_w * 0.40), int(self.img_h * 0.18))

            self._update_pixmap()
            self.update()
            return True
        except Exception as e:
            logger.error(f"Error loading canvas image: {e}")
            return False

    def load_from_cv_frame(self, frame: np.ndarray):
        """Loads an OpenCV BGR frame directly (e.g. from camera)."""
        if frame is None:
            return
        self.cv_image = frame.copy()
        self.current_image_path = None
        self.img_h, self.img_w = frame.shape[:2]
        self._update_pixmap()
        self.update()

    def set_brightness(self, val: int):
        """Adjusts brightness of the displayed canvas image live."""
        self.brightness_adjustment = val
        self._update_pixmap()
        self.update()

    def _update_pixmap(self):
        if self.cv_image is None:
            return
        disp_img = self.cv_image
        if getattr(self, "brightness_adjustment", 0) != 0:
            from czur_app.czur_image_processor import CZURImageProcessor
            disp_img = CZURImageProcessor.adjust_brightness_contrast(disp_img, brightness=self.brightness_adjustment)
        rgb = cv2.cvtColor(disp_img, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        q_img = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888)
        self.pixmap = QPixmap.fromImage(q_img)

    def set_mode(self, mode: str):
        self.current_mode = mode
        self.update()

    def set_has_page_number(self, val: bool):
        self.has_page_number = val
        self.update()

    def set_has_barcode(self, val: bool):
        self.has_barcode = val
        self.update()

    def set_preview_blur(self, val: bool):
        self.preview_blur = val
        self.update()

    # -------------------------------------------------------------
    # Coordinate Transforms
    # -------------------------------------------------------------
    def _get_display_geometry(self) -> Tuple[int, int, int, int, float]:
        """Calculates image draw rectangle and scale factor within canvas widget."""
        if not self.pixmap or self.pixmap.isNull():
            return 0, 0, self.width(), self.height(), 1.0

        canvas_w = self.width()
        canvas_h = self.height()
        img_w = float(self.img_w)
        img_h = float(self.img_h)

        scale = min(canvas_w / img_w, canvas_h / img_h)
        disp_w = int(img_w * scale)
        disp_h = int(img_h * scale)
        offset_x = (canvas_w - disp_w) // 2
        offset_y = (canvas_h - disp_h) // 2

        return offset_x, offset_y, disp_w, disp_h, scale

    def img_to_canvas_rect(self, roi: Optional[Tuple[int, int, int, int]]) -> Optional[QRect]:
        if not roi:
            return None
        ox, oy, dw, dh, scale = self._get_display_geometry()
        rx, ry, rw, rh = roi
        cx = int(ox + rx * scale)
        cy = int(oy + ry * scale)
        cw = int(rw * scale)
        ch = int(rh * scale)
        return QRect(cx, cy, cw, ch)

    def canvas_pt_to_img(self, pt: QPoint) -> Tuple[int, int]:
        ox, oy, dw, dh, scale = self._get_display_geometry()
        if scale <= 0:
            return 0, 0
        ix = int((pt.x() - ox) / scale)
        iy = int((pt.y() - oy) / scale)
        ix = max(0, min(self.img_w, ix))
        iy = max(0, min(self.img_h, iy))
        return ix, iy

    # -------------------------------------------------------------
    # Get active ROI reference
    # -------------------------------------------------------------
    def _get_active_roi(self) -> Optional[Tuple[int, int, int, int]]:
        if self.current_mode == self.MODE_PAGE_CROP:
            return self.roi_page_crop
        elif self.current_mode == self.MODE_PAGE_NO and self.has_page_number:
            return self.roi_page_no
        elif self.current_mode == self.MODE_BARCODE and self.has_barcode:
            return self.roi_barcode
        elif self.current_mode == self.MODE_BLUR:
            return self.roi_blur
        return None

    def _set_active_roi(self, roi: Tuple[int, int, int, int]):
        # Normalize (x, y, w, h)
        x, y, w, h = roi
        if w < 0:
            x += w
            w = abs(w)
        if h < 0:
            y += h
            h = abs(h)
        norm_roi = (max(0, x), max(0, y), min(w, self.img_w - x), min(h, self.img_h - y))

        if self.current_mode == self.MODE_PAGE_CROP:
            self.roi_page_crop = norm_roi
        elif self.current_mode == self.MODE_PAGE_NO:
            self.roi_page_no = norm_roi
        elif self.current_mode == self.MODE_BARCODE:
            self.roi_barcode = norm_roi
        elif self.current_mode == self.MODE_BLUR:
            self.roi_blur = norm_roi

        self.roi_changed.emit(self.current_mode, norm_roi)
        self.update()

    # -------------------------------------------------------------
    # Mouse Interaction for Resizing & Drawing
    # -------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            active_rect = self.img_to_canvas_rect(self._get_active_roi())
            pos = event.pos()

            if active_rect and active_rect.isValid():
                # Check handle hits
                handle = self._get_handle_at(pos, active_rect)
                if handle:
                    self.is_dragging = True
                    self.active_handle = handle
                    self.drag_start_pos = pos
                    self.drag_orig_rect = self._get_active_roi()
                    return

            # Start drawing new box in current mode
            self.is_drawing = True
            self.draw_start_img_pt = self.canvas_pt_to_img(pos)
            self._set_active_roi((self.draw_start_img_pt[0], self.draw_start_img_pt[1], 10, 10))

    def mouseMoveEvent(self, event: QMouseEvent):
        pos = event.pos()
        if self.is_drawing and self.draw_start_img_pt:
            curr_x, curr_y = self.canvas_pt_to_img(pos)
            sx, sy = self.draw_start_img_pt
            x = min(sx, curr_x)
            y = min(sy, curr_y)
            w = abs(curr_x - sx)
            h = abs(curr_y - sy)
            self._set_active_roi((x, y, w, h))

        elif self.is_dragging and self.drag_orig_rect:
            ox, oy, dw, dh, scale = self._get_display_geometry()
            dx = int((pos.x() - self.drag_start_pos.x()) / scale)
            dy = int((pos.y() - self.drag_start_pos.y()) / scale)
            rx, ry, rw, rh = self.drag_orig_rect

            if self.active_handle == "MOVE":
                self._set_active_roi((rx + dx, ry + dy, rw, rh))
            elif self.active_handle == "TL":
                self._set_active_roi((rx + dx, ry + dy, rw - dx, rh - dy))
            elif self.active_handle == "TR":
                self._set_active_roi((rx, ry + dy, rw + dx, rh - dy))
            elif self.active_handle == "BL":
                self._set_active_roi((rx + dx, ry, rw - dx, rh + dy))
            elif self.active_handle == "BR":
                self._set_active_roi((rx, ry, rw + dx, rh + dy))

        else:
            # Update cursor shape
            active_rect = self.img_to_canvas_rect(self._get_active_roi())
            if active_rect:
                h = self._get_handle_at(pos, active_rect)
                if h in ("TL", "BR"):
                    self.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
                elif h in ("TR", "BL"):
                    self.setCursor(QCursor(Qt.CursorShape.SizeBDiagCursor))
                elif h == "MOVE":
                    self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
                else:
                    self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
            else:
                self.setCursor(QCursor(Qt.CursorShape.CrossCursor))

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_drawing = False
            self.is_dragging = False
            self.active_handle = None
            self.draw_start_img_pt = None
            self.drag_orig_rect = None

    def _get_handle_at(self, pos: QPoint, q_rect: QRect) -> Optional[str]:
        hs = self.HANDLE_SIZE + 4
        tl = QRect(q_rect.left() - hs // 2, q_rect.top() - hs // 2, hs, hs)
        tr = QRect(q_rect.right() - hs // 2, q_rect.top() - hs // 2, hs, hs)
        bl = QRect(q_rect.left() - hs // 2, q_rect.bottom() - hs // 2, hs, hs)
        br = QRect(q_rect.right() - hs // 2, q_rect.bottom() - hs // 2, hs, hs)

        if tl.contains(pos):
            return "TL"
        if tr.contains(pos):
            return "TR"
        if bl.contains(pos):
            return "BL"
        if br.contains(pos):
            return "BR"
        if q_rect.contains(pos):
            return "MOVE"
        return None

    # -------------------------------------------------------------
    # Painting
    # -------------------------------------------------------------
    def paintEvent(self, event: QPaintEvent):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Background
        painter.fillRect(self.rect(), QColor("#0f172a"))

        ox, oy, dw, dh, scale = self._get_display_geometry()

        # Draw Base Image
        if self.pixmap and not self.pixmap.isNull():
            target_rect = QRect(ox, oy, dw, dh)
            painter.drawPixmap(target_rect, self.pixmap)

        # Draw Blur Simulation if active
        if self.preview_blur and self.roi_blur:
            b_rect = self.img_to_canvas_rect(self.roi_blur)
            if b_rect and b_rect.isValid():
                painter.save()
                painter.setBrush(QBrush(QColor(15, 23, 42, 235)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRect(b_rect)
                painter.setPen(QColor("#f43f5e"))
                painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, "REDACTED / BLURRED")
                painter.restore()

        # 1. Draw Page Crop Margin (Green)
        self._draw_roi_box(
            painter, self.roi_page_crop,
            color=QColor("#10b981"),
            label="[5a] Page Dimension Margin",
            is_active=(self.current_mode == self.MODE_PAGE_CROP),
            dashed=True
        )

        # 2. Draw Page Number OCR ROI (Sky Blue)
        if self.has_page_number:
            self._draw_roi_box(
                painter, self.roi_page_no,
                color=QColor("#0284c7"),
                label="[5b] Page No OCR ROI",
                is_active=(self.current_mode == self.MODE_PAGE_NO)
            )
            # If facing spread (2 pages per image), draw projected Right Page ROI in Emerald Green
            if getattr(self, "is_facing_spread", False) and self.roi_page_no:
                rx, ry, rw, rh = self.roi_page_no
                cx_l = rx + rw // 2
                rel_cx = cx_l / float(max(self.img_w, 1))
                if rel_cx < 0.5:
                    r_cx = int(self.img_w * 0.5 + cx_l)
                else:
                    r_cx = int(self.img_w * 0.73)
                r_x = max(0, min(r_cx - rw // 2, self.img_w - rw))
                self._draw_roi_box(
                    painter, (r_x, ry, rw, rh),
                    color=QColor("#34d399"),
                    label="[5b] Projected Right Page # ROI",
                    is_active=False,
                    dashed=True
                )

        # 3. Draw Barcode ROI (Amber)
        if self.has_barcode:
            self._draw_roi_box(
                painter, self.roi_barcode,
                color=QColor("#f59e0b"),
                label="[5f] Booklet Barcode ROI",
                is_active=(self.current_mode == self.MODE_BARCODE)
            )

        # 4. Draw Confidential Blur ROI (Rose)
        if self.roi_blur:
            is_full = (self.roi_blur[0] == 0 and self.roi_blur[1] == 0 and self.roi_blur[2] >= self.img_w - 50 and self.roi_blur[3] >= self.img_h - 50)
            blur_lbl = "[5g] FULL Page Confidential Blur (Page 1 Cover)" if is_full else "[5g] Starting Blur / Mask ROI"
            self._draw_roi_box(
                painter, self.roi_blur,
                color=QColor("#f43f5e"),
                label=blur_lbl,
                is_active=(self.current_mode == self.MODE_BLUR),
                fill_alpha=60
            )

        painter.end()


    def _draw_roi_box(
        self,
        painter: QPainter,
        roi: Optional[Tuple[int, int, int, int]],
        color: QColor,
        label: str,
        is_active: bool = False,
        dashed: bool = False,
        fill_alpha: int = 25
    ):
        q_rect = self.img_to_canvas_rect(roi)
        if not q_rect or not q_rect.isValid():
            return

        painter.save()

        # Semi-transparent fill
        fill_color = QColor(color.red(), color.green(), color.blue(), fill_alpha if not is_active else fill_alpha + 30)
        painter.fillRect(q_rect, fill_color)

        # Outline
        pen = QPen(color, 2 if is_active else 1)
        if dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawRect(q_rect)

        # Header Badge / Tag
        badge_h = 20
        badge_rect = QRect(q_rect.left(), max(0, q_rect.top() - badge_h), max(160, len(label) * 7 + 14), badge_h)
        painter.fillRect(badge_rect, color)
        painter.setPen(QColor("#ffffff"))
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, label)

        # Draw Drag Handles if active
        if is_active:
            hs = self.HANDLE_SIZE
            painter.setBrush(QBrush(QColor("#ffffff")))
            painter.setPen(QPen(color, 2))
            painter.drawRect(q_rect.left() - hs // 2, q_rect.top() - hs // 2, hs, hs)
            painter.drawRect(q_rect.right() - hs // 2, q_rect.top() - hs // 2, hs, hs)
            painter.drawRect(q_rect.left() - hs // 2, q_rect.bottom() - hs // 2, hs, hs)
            painter.drawRect(q_rect.right() - hs // 2, q_rect.bottom() - hs // 2, hs, hs)

        painter.restore()


# =============================================================================
# Full Visual Template Editor Dialog
# =============================================================================
class VisualTemplateEditorDialog(QDialog):
    """
    State-of-the-Art Visual Template Creator & Editor fulfilling requirements 5a to 5h.
    Supports editing existing templates and creating new ones.
    """
    def __init__(self, template_data: Optional[Dict[str, Any]] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🎨 Interactive Visual Template Editor & Creator (OSM)")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.setMinimumSize(1240, 780)
        self.resize(1320, 840)
        self.template_data = dict(template_data) if template_data else {}
        self.ocr_engine = CZUROCREngine()
        self.sample_page_files: List[str] = []
        self.current_sample_page_idx: int = 0

        self._setup_ui()
        self._init_mock_sample_pages()
        self._populate_template_selector()
        self._load_initial_data()

    def _setup_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(14)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # -------------------------------------------------------------
        # LEFT PANEL: Interactive Canvas & Drawing Toolbar
        # -------------------------------------------------------------
        canvas_panel = QWidget()
        canvas_layout = QVBoxLayout(canvas_panel)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        canvas_layout.setSpacing(8)

        # Top Canvas Toolbar
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)
        self.btn_load_img = QPushButton("📁 Load Sample Scan Image")
        self.btn_load_img.setStyleSheet("background-color: #334155; color: white; font-weight: bold; padding: 6px 12px;")
        self.btn_load_img.clicked.connect(self._browse_sample_image)
        top_bar.addWidget(self.btn_load_img)

        # Sample Booklet Page Navigator
        lbl_p = QLabel("📄 Page:")
        lbl_p.setStyleSheet("font-weight: bold; color: #94a3b8; margin-left: 6px;")
        self.btn_prev_sample_page = QPushButton("◀")
        self.btn_prev_sample_page.setToolTip("Previous Booklet Page")
        self.btn_prev_sample_page.setStyleSheet("background-color: #1e293b; color: white; font-weight: bold; padding: 4px 8px; border: 1px solid #475569;")
        self.btn_prev_sample_page.clicked.connect(self._prev_sample_page)

        self.combo_sample_page = QComboBox()
        self.combo_sample_page.setToolTip("Select booklet sample page to inspect and test (cover, barcodes, content pages)")
        self.combo_sample_page.setStyleSheet("background-color: #0f172a; color: #38bdf8; font-weight: bold; min-width: 140px; padding: 2px 6px;")
        self.combo_sample_page.currentIndexChanged.connect(self._on_sample_page_changed)

        self.btn_next_sample_page = QPushButton("▶")
        self.btn_next_sample_page.setToolTip("Next Booklet Page")
        self.btn_next_sample_page.setStyleSheet("background-color: #1e293b; color: white; font-weight: bold; padding: 4px 8px; border: 1px solid #475569;")
        self.btn_next_sample_page.clicked.connect(self._next_sample_page)

        top_bar.addWidget(lbl_p)
        top_bar.addWidget(self.btn_prev_sample_page)
        top_bar.addWidget(self.combo_sample_page)
        top_bar.addWidget(self.btn_next_sample_page)

        self.btn_test_ocr = QPushButton("🔍 [5b] Test OCR Page No")
        self.btn_test_ocr.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 6px 12px;")
        self.btn_test_ocr.clicked.connect(self._test_ocr_page_number)
        top_bar.addWidget(self.btn_test_ocr)

        self.btn_test_bc = QPushButton("⚡ [5f] Test Read Barcode")
        self.btn_test_bc.setStyleSheet("background-color: #d97706; color: white; font-weight: bold; padding: 6px 12px;")
        self.btn_test_bc.clicked.connect(self._test_read_barcode)
        top_bar.addWidget(self.btn_test_bc)

        self.chk_preview_blur = QCheckBox("👁 [5g] Preview Blur")
        self.chk_preview_blur.toggled.connect(lambda v: self.canvas.set_preview_blur(v))
        top_bar.addWidget(self.chk_preview_blur)

        top_bar.addStretch()
        canvas_layout.addLayout(top_bar)

        # Mode Selection Bar
        mode_bar = QHBoxLayout()
        mode_lbl = QLabel("Active Draw Tool:")
        mode_lbl.setStyleSheet("font-weight: bold; color: #94a3b8;")
        mode_bar.addWidget(mode_lbl)

        self.btn_group_modes = QButtonGroup(self)

        self.rad_page_crop = QRadioButton("🟩 [5a] Page Dimension")
        self.rad_page_crop.setChecked(True)
        self.rad_page_crop.toggled.connect(lambda c: self._set_canvas_mode(TemplateDrawingCanvas.MODE_PAGE_CROP) if c else None)
        self.btn_group_modes.addButton(self.rad_page_crop)
        mode_bar.addWidget(self.rad_page_crop)

        self.rad_page_no = QRadioButton("🟦 [5b] Page No Area")
        self.rad_page_no.toggled.connect(lambda c: self._set_canvas_mode(TemplateDrawingCanvas.MODE_PAGE_NO) if c else None)
        self.btn_group_modes.addButton(self.rad_page_no)
        mode_bar.addWidget(self.rad_page_no)

        self.rad_barcode = QRadioButton("🟧 [5f] Barcode Area")
        self.rad_barcode.toggled.connect(lambda c: self._set_canvas_mode(TemplateDrawingCanvas.MODE_BARCODE) if c else None)
        self.btn_group_modes.addButton(self.rad_barcode)
        mode_bar.addWidget(self.rad_barcode)

        self.rad_blur = QRadioButton("🟥 [5g] Starting Blur Area")
        self.rad_blur.toggled.connect(lambda c: self._set_canvas_mode(TemplateDrawingCanvas.MODE_BLUR) if c else None)
        self.btn_group_modes.addButton(self.rad_blur)
        mode_bar.addWidget(self.rad_blur)

        mode_bar.addStretch()
        canvas_layout.addLayout(mode_bar)

        # Canvas Widget
        self.canvas = TemplateDrawingCanvas()
        self.canvas.roi_changed.connect(self._on_canvas_roi_changed)
        canvas_layout.addWidget(self.canvas, 1)

        # Live Results Feedback Banner
        self.lbl_feedback = QLabel("💡 Tip: Click and drag on the image canvas to draw or resize margins.")
        self.lbl_feedback.setStyleSheet("background-color: #1e293b; color: #38bdf8; padding: 6px 12px; border-radius: 4px;")
        canvas_layout.addWidget(self.lbl_feedback)

        splitter.addWidget(canvas_panel)

        # -------------------------------------------------------------
        # RIGHT PANEL: Configuration Parameters & Save
        # -------------------------------------------------------------
        right_panel = QWidget()
        right_panel.setMinimumWidth(500)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(4, 0, 4, 0)
        right_layout.setSpacing(10)

        # Template Switcher Card
        selector_card = QGroupBox("📑 Template Selection")
        selector_layout = QVBoxLayout(selector_card)
        selector_layout.setContentsMargins(10, 10, 10, 10)
        selector_layout.setSpacing(8)

        sel_row = QHBoxLayout()
        sel_lbl = QLabel("Template:")
        sel_lbl.setStyleSheet("font-weight: bold; color: #e2e8f0;")
        self.combo_select_template = QComboBox()
        self.combo_select_template.setMinimumHeight(32)
        self.combo_select_template.currentIndexChanged.connect(self._on_template_selector_changed)

        self.btn_new_tpl_mode = QPushButton("➕ Create New")
        self.btn_new_tpl_mode.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 6px 12px;")
        self.btn_new_tpl_mode.clicked.connect(self._reset_to_new_template)

        sel_row.addWidget(sel_lbl)
        sel_row.addWidget(self.combo_select_template, 1)
        sel_row.addWidget(self.btn_new_tpl_mode)
        selector_layout.addLayout(sel_row)

        self.lbl_mode_badge = QLabel("✏️ Editing Template")
        self.lbl_mode_badge.setStyleSheet("font-size: 12px; font-weight: bold; color: #38bdf8; padding: 4px 8px; background-color: #0f172a; border-radius: 4px;")
        selector_layout.addWidget(self.lbl_mode_badge)

        right_layout.addWidget(selector_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        container = QWidget()
        form_layout = QFormLayout(container)
        form_layout.setContentsMargins(10, 10, 10, 10)
        form_layout.setSpacing(14)
        form_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form_layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        # Template Header
        header_lbl = QLabel("⚙ Template Specifications")
        header_lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #38bdf8; margin-bottom: 4px;")
        header_lbl.setWordWrap(True)
        form_layout.addRow(header_lbl)

        # 1. Template Name
        self.txt_tpl_name = QLineEdit("Standard 32-Page Booklet")
        self.txt_tpl_name.setMinimumHeight(32)
        form_layout.addRow("Template Name:*", self.txt_tpl_name)

        # 5a. Page Dimension Preset & Crop Coordinates
        self.combo_page_size = QComboBox()
        self.combo_page_size.addItems(["A4", "Letter", "Legal", "Custom Crop"])
        self.combo_page_size.setMinimumHeight(32)
        form_layout.addRow("Page Preset (5a):", self.combo_page_size)

        self.txt_crop_margin = QLineEdit("100,100,2200,3000")
        self.txt_crop_margin.setMinimumHeight(32)
        self.txt_crop_margin.setToolTip("Crop Bounding Box (x,y,w,h) in pixels drawn on canvas")
        self.txt_crop_margin.textChanged.connect(self._on_txt_crop_changed)
        form_layout.addRow("Crop Margin (5a):", self.txt_crop_margin)

        # 5b. Page Number Available Checkbox & ROI
        self.chk_has_page_no = QCheckBox("Page Number Available on Booklet Pages")
        self.chk_has_page_no.setChecked(True)
        self.chk_has_page_no.setStyleSheet("font-weight: 600; padding: 2px 0;")
        self.chk_has_page_no.toggled.connect(self._toggle_page_no_availability)
        form_layout.addRow("Page No (5b):", self.chk_has_page_no)

        self.txt_page_no_pos = QLineEdit("1850,150,350,160")
        self.txt_page_no_pos.setMinimumHeight(32)
        self.txt_page_no_pos.setToolTip("Page Number OCR ROI (x,y,w,h)")
        self.txt_page_no_pos.textChanged.connect(self._on_txt_page_no_changed)
        form_layout.addRow("Page Area (5b):", self.txt_page_no_pos)

        # 5c. Total Pages in Booklet (with Quick Booklet Preset & Auto-Set Defaults)
        pages_box = QVBoxLayout()
        pages_box.setSpacing(6)

        row_pages = QHBoxLayout()
        row_pages.setSpacing(8)

        self.spin_total_pages = QSpinBox()
        self.spin_total_pages.setRange(1, 500)
        self.spin_total_pages.setValue(32)
        self.spin_total_pages.setMinimumHeight(32)
        self.spin_total_pages.valueChanged.connect(self._on_total_or_skip_changed)

        self.combo_booklet_preset = QComboBox()
        self.combo_booklet_preset.setMinimumHeight(32)
        self.combo_booklet_preset.addItem("⚡ Quick Size...", 0)
        for p in [4, 16, 24, 32, 34, 40, 48, 64]:
            self.combo_booklet_preset.addItem(f"📖 {p} Pages", p)
        self.combo_booklet_preset.currentIndexChanged.connect(self._on_booklet_preset_selected)

        self.btn_auto_default = QPushButton("⚡ Auto-Set All Defaults")
        self.btn_auto_default.setMinimumHeight(30)
        self.btn_auto_default.setStyleSheet("background-color: #0369a1; color: white; font-weight: bold; padding: 4px 10px; border-radius: 4px;")
        self.btn_auto_default.setToolTip("Automatically configure page range, skip cover pages, confidential blur, DPI (300), Quality (90%), and Brightness (0) for the current total pages")
        self.btn_auto_default.clicked.connect(lambda: self._apply_auto_defaults_for_current_pages())

        row_pages.addWidget(self.spin_total_pages, 1)
        row_pages.addWidget(self.combo_booklet_preset, 2)
        pages_box.addLayout(row_pages)
        pages_box.addWidget(self.btn_auto_default)

        form_layout.addRow("Total Pages (5c):*", pages_box)

        # Page Capture Format (Single Page vs Two Pages in One Image)
        capture_fmt_box = QVBoxLayout()
        capture_fmt_box.setSpacing(4)

        self.combo_pages_per_image = QComboBox()
        self.combo_pages_per_image.setMinimumHeight(32)
        self.combo_pages_per_image.addItem("📄 Single Page (1 Page per Image / Flat)", 1)
        self.combo_pages_per_image.addItem("📖 Two Pages in One Image (Facing Spread / Booklet)", 2)
        self.combo_pages_per_image.currentIndexChanged.connect(self._on_pages_per_image_changed)
        capture_fmt_box.addWidget(self.combo_pages_per_image)

        # Sub-options for Two Pages in One Image
        self.two_page_options_widget = QWidget()
        two_page_opt_layout = QVBoxLayout(self.two_page_options_widget)
        two_page_opt_layout.setContentsMargins(4, 2, 4, 2)
        two_page_opt_layout.setSpacing(4)

        self.chk_auto_split_pages = QCheckBox("✂ Auto-Split Spread into 2 Individual Pages in PDF")
        self.chk_auto_split_pages.setChecked(True)
        self.chk_auto_split_pages.setToolTip("Automatically splits open booklet spreads down the center spine into Left and Right pages.")
        two_page_opt_layout.addWidget(self.chk_auto_split_pages)

        self.chk_first_spread_inside_cover = QCheckBox("📑 First Opening: Inside Cover on Left (No #) + Page 1 on Right")
        self.chk_first_spread_inside_cover.setChecked(True)
        self.chk_first_spread_inside_cover.setToolTip("Handles booklets where the inside front cover has instructions/notice and Page 1 begins on the right.")
        two_page_opt_layout.addWidget(self.chk_first_spread_inside_cover)

        capture_fmt_box.addWidget(self.two_page_options_widget)
        self.two_page_options_widget.setVisible(False)

        form_layout.addRow("Page Capture Format:*", capture_fmt_box)

        # 5h. Number of pages to skip (where page number is not printed)
        self.spin_skip_pages = QSpinBox()
        self.spin_skip_pages.setRange(0, 20)
        self.spin_skip_pages.setValue(1)
        self.spin_skip_pages.setMinimumHeight(32)
        self.spin_skip_pages.setToolTip("Number of unnumbered cover/instruction pages to skip from start before counting page 1")
        self.spin_skip_pages.valueChanged.connect(self._on_total_or_skip_changed)
        form_layout.addRow("Skip Cover (5h):", self.spin_skip_pages)

        # 5d. Page Number Range
        range_box = QHBoxLayout()
        range_box.setSpacing(8)
        self.spin_range_start = QSpinBox()
        self.spin_range_start.setRange(1, 500)
        self.spin_range_start.setValue(1)
        self.spin_range_start.setMinimumHeight(32)
        self.spin_range_end = QSpinBox()
        self.spin_range_end.setRange(1, 500)
        self.spin_range_end.setValue(30)
        self.spin_range_end.setMinimumHeight(32)
        range_lbl_to = QLabel("to")
        range_lbl_to.setStyleSheet("color: #94a3b8; font-weight: bold;")
        range_box.addWidget(self.spin_range_start, 1)
        range_box.addWidget(range_lbl_to)
        range_box.addWidget(self.spin_range_end, 1)
        form_layout.addRow("Page Range (5d):*", range_box)

        # 5e. Barcode Available Toggle
        self.chk_has_barcode = QCheckBox("Barcode Available on Candidate Page")
        self.chk_has_barcode.setChecked(True)
        self.chk_has_barcode.setStyleSheet("font-weight: 600; padding: 2px 0;")
        self.chk_has_barcode.toggled.connect(self._toggle_barcode_availability)
        form_layout.addRow("Barcode (5e):", self.chk_has_barcode)

        # 5f. Barcode ROI Block
        self.txt_barcode_pos = QLineEdit("1200,120,600,220")
        self.txt_barcode_pos.setMinimumHeight(32)
        self.txt_barcode_pos.setToolTip("Booklet candidate barcode ROI (x,y,w,h)")
        self.txt_barcode_pos.textChanged.connect(self._on_txt_barcode_changed)
        form_layout.addRow("Barcode Area (5f):", self.txt_barcode_pos)

        # 5g. Blur / Redact Area from start
        blur_row = QHBoxLayout()
        blur_row.setSpacing(6)
        self.txt_blur_pos = QLineEdit("FULL")
        self.txt_blur_pos.setMinimumHeight(32)
        self.txt_blur_pos.setToolTip("Area to blur/redact on initial pages (type FULL for whole page or x,y,w,h for custom area)")
        self.txt_blur_pos.textChanged.connect(self._on_txt_blur_changed)

        self.btn_blur_full = QPushButton("⬛ Full")
        self.btn_blur_full.setToolTip("Set confidential blur to mask the entire page")
        self.btn_blur_full.setStyleSheet("background-color: #334155; color: #f8fafc; font-weight: bold; padding: 4px 10px; font-size: 11px; border-radius: 4px; border: 1px solid #475569;")
        self.btn_blur_full.clicked.connect(lambda: self.txt_blur_pos.setText("FULL"))

        blur_row.addWidget(self.txt_blur_pos, 1)
        blur_row.addWidget(self.btn_blur_full)
        form_layout.addRow("Blur Area (5g):", blur_row)

        self.spin_blur_pages = QSpinBox()
        self.spin_blur_pages.setRange(0, 10)
        self.spin_blur_pages.setValue(1)
        self.spin_blur_pages.setMinimumHeight(32)
        self.spin_blur_pages.setToolTip("Number of starting pages to apply blur masking (e.g. 1 for cover page only)")
        self.spin_blur_pages.valueChanged.connect(self._on_blur_pages_changed)
        form_layout.addRow("Blur Pages (5g):", self.spin_blur_pages)

        # 5i. Scan & PDF Output Quality Tuning (DPI, Compression Quality, Brightness Compensation & Page Targeting)
        tune_hdr = QLabel("🎚 Output Quality & Illumination Tuning:")
        tune_hdr.setStyleSheet("font-size: 14px; font-weight: bold; color: #38bdf8; margin-top: 10px; margin-bottom: 2px;")
        tune_hdr.setWordWrap(True)
        form_layout.addRow(tune_hdr)

        # 1. Resolution (DPI)
        self.combo_tpl_dpi = QComboBox()
        self.combo_tpl_dpi.setMinimumHeight(32)
        self.combo_tpl_dpi.addItem("150 DPI (Draft)", 150)
        self.combo_tpl_dpi.addItem("200 DPI (Compact)", 200)
        self.combo_tpl_dpi.addItem("300 DPI (Standard OCR)", 300)
        self.combo_tpl_dpi.addItem("400 DPI (High Detail)", 400)
        self.combo_tpl_dpi.addItem("600 DPI (Archival)", 600)
        self.combo_tpl_dpi.setCurrentIndex(2)
        form_layout.addRow("Resolution (DPI):*", self.combo_tpl_dpi)

        # 2. Compression Quality
        qual_box = QHBoxLayout()
        qual_box.setSpacing(8)
        self.spin_tpl_quality = QSpinBox()
        self.spin_tpl_quality.setRange(50, 100)
        self.spin_tpl_quality.setValue(90)
        self.spin_tpl_quality.setSuffix(" %")
        self.spin_tpl_quality.setMinimumHeight(32)
        lbl_qual_hint = QLabel("(85% - 95%)")
        lbl_qual_hint.setStyleSheet("color: #94a3b8; font-size: 11px;")
        qual_box.addWidget(self.spin_tpl_quality, 1)
        qual_box.addWidget(lbl_qual_hint)
        form_layout.addRow("Image Quality:*", qual_box)

        # 3. Brightness Selection (Select Brightness)
        bright_box = QHBoxLayout()
        bright_box.setSpacing(8)

        self.combo_tpl_brightness_preset = QComboBox()
        self.combo_tpl_brightness_preset.setMinimumHeight(32)
        self.combo_tpl_brightness_preset.addItem("0 (Default)", 0)
        self.combo_tpl_brightness_preset.addItem("+5 (Slight Boost)", 5)
        self.combo_tpl_brightness_preset.addItem("+10 (Clear Bright)", 10)
        self.combo_tpl_brightness_preset.addItem("+15 (Medium Bright)", 15)
        self.combo_tpl_brightness_preset.addItem("+20 (High)", 20)
        self.combo_tpl_brightness_preset.addItem("+30 (Ultra)", 30)
        self.combo_tpl_brightness_preset.addItem("-10 (Dim)", -10)
        self.combo_tpl_brightness_preset.addItem("-20 (Dark)", -20)
        self.combo_tpl_brightness_preset.currentIndexChanged.connect(self._on_brightness_preset_changed)

        self.spin_tpl_brightness = QSpinBox()
        self.spin_tpl_brightness.setRange(-100, 100)
        self.spin_tpl_brightness.setValue(0)
        self.spin_tpl_brightness.setMinimumHeight(32)
        self.spin_tpl_brightness.valueChanged.connect(self._on_brightness_value_changed)

        bright_box.addWidget(self.combo_tpl_brightness_preset, 2)
        bright_box.addWidget(self.spin_tpl_brightness, 1)
        form_layout.addRow("Brightness:*", bright_box)

        # 4. Target Pages for Brightness (Select Page)
        page_bright_box = QHBoxLayout()
        page_bright_box.setSpacing(8)

        self.combo_tpl_brightness_pages = QComboBox()
        self.combo_tpl_brightness_pages.setMinimumHeight(32)
        self.combo_tpl_brightness_pages.addItem("📄 All Pages", "ALL")
        self.combo_tpl_brightness_pages.addItem("📖 Cover Only (Page 1)", "1")
        self.combo_tpl_brightness_pages.addItem("📝 Content (Pages 2+)", "2+")
        self.combo_tpl_brightness_pages.addItem("📑 Custom Pages...", "CUSTOM")
        self.combo_tpl_brightness_pages.currentIndexChanged.connect(self._on_brightness_pages_selection_changed)

        self.txt_tpl_brightness_pages = QLineEdit("ALL")
        self.txt_tpl_brightness_pages.setMinimumHeight(32)
        self.txt_tpl_brightness_pages.setToolTip("Target page numbers for illumination adjustment (e.g. ALL, 1, 1-4, 2-32)")
        self.txt_tpl_brightness_pages.setVisible(False)

        page_bright_box.addWidget(self.combo_tpl_brightness_pages, 2)
        page_bright_box.addWidget(self.txt_tpl_brightness_pages, 1)
        form_layout.addRow("Brightness Page:*", page_bright_box)


        scroll.setWidget(container)
        right_layout.addWidget(scroll, 1)

        # Dialog Buttons
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setMinimumHeight(36)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save_as_new = QPushButton("➕ Save as New")
        self.btn_save_as_new.setMinimumHeight(36)
        self.btn_save_as_new.setStyleSheet("background-color: #3b82f6; color: white; font-weight: bold; padding: 8px 14px; border-radius: 4px;")
        self.btn_save_as_new.clicked.connect(lambda: self._save_template(as_new=True))

        self.btn_save = QPushButton("💾 Update Template")
        self.btn_save.setMinimumHeight(36)
        self.btn_save.setStyleSheet("background-color: #10b981; color: white; font-weight: bold; padding: 8px 18px; font-size: 13px; border-radius: 4px;")
        self.btn_save.clicked.connect(lambda: self._save_template(as_new=False))

        btn_box.addWidget(self.btn_cancel)
        btn_box.addStretch()
        btn_box.addWidget(self.btn_save_as_new)
        btn_box.addWidget(self.btn_save)
        right_layout.addLayout(btn_box)

        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 4)
        splitter.setSizes([700, 560])

        main_layout.addWidget(splitter)

    # -------------------------------------------------------------
    # Selector & Data Population
    # -------------------------------------------------------------
    def _populate_template_selector(self):
        self._is_populating = True
        self.combo_select_template.clear()
        self.combo_select_template.addItem("➕ [Create New Template]", -1)

        db = get_db_connection()
        templates = db.get_templates()
        selected_idx = 0
        target_id = self.template_data.get("template_id")

        for idx, tpl in enumerate(templates):
            item_text = f"ID: {tpl['template_id']} - {tpl['template_name']}"
            self.combo_select_template.addItem(item_text, tpl["template_id"])
            if target_id and tpl["template_id"] == target_id:
                selected_idx = idx + 1

        self.combo_select_template.setCurrentIndex(selected_idx)
        self._is_populating = False

    def _on_template_selector_changed(self, index: int):
        if self._is_populating or index < 0:
            return

        tpl_id = self.combo_select_template.currentData()
        if tpl_id == -1 or tpl_id is None:
            self._reset_to_new_template()
        else:
            db = get_db_connection()
            tpl = db.get_template_by_id(tpl_id)
            if tpl:
                self.template_data = dict(tpl)
                self._load_initial_data()

    def _reset_to_new_template(self):
        self.template_data = {
            "template_id": None,
            "template_name": "New Custom Booklet Template",
            "total_pages": 32,
            "skip_pages": 1,
            "page_range": "1-30",
            "page_dimension": "A4:100,100,2200,3000",
            "page_no_position": "1850,150,350,160",
            "has_page_number": True,
            "has_barcode": True,
            "barcode_dimensions": "1200,120,600,220",
            "blur_area": "200,400,800,350",
            "blur_pages_count": 1,
            "dpi": 300,
            "quality": 90,
            "brightness": 0,
            "brightness_pages": "ALL"
        }
        self._is_populating = True
        self.combo_select_template.setCurrentIndex(0)
        self._is_populating = False
        self._load_initial_data()

    def _load_initial_data(self):
        if not self.template_data:
            self._reset_to_new_template()
            return

        tpl_id = self.template_data.get("template_id")
        name = self.template_data.get("template_name", "Standard Booklet")
        self.txt_tpl_name.setText(name)
        self.spin_total_pages.setValue(int(self.template_data.get("total_pages", 32)))
        self.spin_skip_pages.setValue(int(self.template_data.get("skip_pages", 0)))

        # Page capture layout (Single Page vs Two Pages in One Image)
        pages_per_img = int(self.template_data.get("pages_per_image", 1) or 1)
        if self.template_data.get("auto_split_facing") or self.template_data.get("page_layout") == "facing_spread":
            pages_per_img = 2
        idx_layout = self.combo_pages_per_image.findData(pages_per_img)
        if idx_layout >= 0:
            self.combo_pages_per_image.blockSignals(True)
            self.combo_pages_per_image.setCurrentIndex(idx_layout)
            self.combo_pages_per_image.blockSignals(False)
        self.two_page_options_widget.setVisible(pages_per_img == 2)
        self.chk_auto_split_pages.setChecked(bool(self.template_data.get("auto_split_facing", True) if pages_per_img == 2 else False))
        self.chk_first_spread_inside_cover.setChecked(bool(self.template_data.get("first_spread_inside_cover", True) if pages_per_img == 2 else False))
        
        # Range parsing e.g. "1-30"
        p_range = str(self.template_data.get("page_range", "1-32"))
        m = re.match(r"(\d+)\s*[-to]+\s*(\d+)", p_range)
        if m:
            self.spin_range_start.setValue(int(m.group(1)))
            self.spin_range_end.setValue(int(m.group(2)))

        # Parse Page Dimension
        page_dim = str(self.template_data.get("page_dimension", "A4:100,100,2200,3000"))
        if ":" in page_dim:
            preset, crop_str = page_dim.split(":", 1)
            idx = self.combo_page_size.findText(preset)
            if idx >= 0:
                self.combo_page_size.setCurrentIndex(idx)
            self.txt_crop_margin.setText(crop_str)
        else:
            idx = self.combo_page_size.findText(page_dim)
            if idx >= 0:
                self.combo_page_size.setCurrentIndex(idx)

        if self.template_data.get("page_no_position"):
            self.txt_page_no_pos.setText(str(self.template_data["page_no_position"]))
        if self.template_data.get("barcode_dimensions"):
            self.txt_barcode_pos.setText(str(self.template_data["barcode_dimensions"]))

        blur_cnt = int(self.template_data.get("blur_pages_count", 1) or 0)
        self.spin_blur_pages.setValue(blur_cnt)
        blur_val = str(self.template_data.get("blur_area", "FULL") or "").strip().upper()
        if blur_cnt >= 1 or blur_val in ("FULL", "FULL_PAGE", "ALL", "ALL_PAGE", "PAGE", ""):
            self.txt_blur_pos.setText("FULL")
            self.canvas.roi_blur = (0, 0, self.canvas.img_w, self.canvas.img_h)
        else:
            self.txt_blur_pos.setText(blur_val)
            blur_roi = BarcodeReader.parse_roi(blur_val)
            if blur_roi:
                self.canvas.roi_blur = blur_roi

        has_pno = bool(self.template_data.get("has_page_number", True))
        self.chk_has_page_no.setChecked(has_pno)
        self._toggle_page_no_availability(has_pno)

        has_bc = bool(self.template_data.get("has_barcode", True))
        self.chk_has_barcode.setChecked(has_bc)
        self._toggle_barcode_availability(has_bc)

        # Output Quality & Illumination Tuning
        dpi_val = int(self.template_data.get("dpi", 300) or 300)
        idx_dpi = self.combo_tpl_dpi.findData(dpi_val)
        if idx_dpi >= 0:
            self.combo_tpl_dpi.setCurrentIndex(idx_dpi)
        else:
            self.combo_tpl_dpi.setCurrentIndex(2)

        self.spin_tpl_quality.setValue(int(self.template_data.get("quality", 90) or 90))
        b_val = int(self.template_data.get("brightness", 0) or 0)
        self.spin_tpl_brightness.blockSignals(True)
        self.spin_tpl_brightness.setValue(b_val)
        self.spin_tpl_brightness.blockSignals(False)

        idx_bp = self.combo_tpl_brightness_preset.findData(b_val)
        self.combo_tpl_brightness_preset.blockSignals(True)
        if idx_bp >= 0:
            self.combo_tpl_brightness_preset.setCurrentIndex(idx_bp)
        else:
            self.combo_tpl_brightness_preset.setCurrentIndex(-1)
        self.combo_tpl_brightness_preset.blockSignals(False)

        # Target Pages for Brightness
        b_pages = str(self.template_data.get("brightness_pages", "ALL") or "ALL").strip()
        idx_bpages = self.combo_tpl_brightness_pages.findData(b_pages)
        if idx_bpages >= 0:
            self.combo_tpl_brightness_pages.setCurrentIndex(idx_bpages)
            self.txt_tpl_brightness_pages.setText(b_pages)
            self.txt_tpl_brightness_pages.setVisible(False)
        else:
            idx_cust = self.combo_tpl_brightness_pages.findData("CUSTOM")
            if idx_cust >= 0:
                self.combo_tpl_brightness_pages.setCurrentIndex(idx_cust)
            self.txt_tpl_brightness_pages.setText(b_pages)
            self.txt_tpl_brightness_pages.setVisible(True)

        if hasattr(self.canvas, "set_brightness"):
            self.canvas.set_brightness(b_val)

        # Update Canvas ROIs explicitly
        crop_roi = BarcodeReader.parse_roi(self.txt_crop_margin.text())
        if crop_roi:
            self.canvas.roi_page_crop = crop_roi

        pno_roi = BarcodeReader.parse_roi(self.txt_page_no_pos.text())
        if pno_roi:
            self.canvas.roi_page_no = pno_roi

        bc_roi = BarcodeReader.parse_roi(self.txt_barcode_pos.text())
        if bc_roi:
            self.canvas.roi_barcode = bc_roi

        self.canvas.update()

        # Update UI state & button captions
        if tpl_id:
            self.lbl_mode_badge.setText(f"✏️ Editing Template: {name} (ID: {tpl_id})")
            self.lbl_mode_badge.setStyleSheet("font-size: 12px; font-weight: bold; color: #38bdf8; padding: 4px 8px; background-color: #0f172a; border: 1px solid #0284c7; border-radius: 4px;")
            self.btn_save.setText("💾 Update Template")
            self.btn_save_as_new.setVisible(True)
        else:
            self.lbl_mode_badge.setText("✨ Creating New Template")
            self.lbl_mode_badge.setStyleSheet("font-size: 12px; font-weight: bold; color: #34d399; padding: 4px 8px; background-color: #064e3b; border: 1px solid #10b981; border-radius: 4px;")
            self.btn_save.setText("💾 Save Template")
            self.btn_save_as_new.setVisible(False)

    # -------------------------------------------------------------
    # Interactive Event Handlers
    # -------------------------------------------------------------
    def _set_canvas_mode(self, mode: str):
        self.canvas.set_mode(mode)

    def _toggle_page_no_availability(self, checked: bool):
        self.canvas.set_has_page_number(checked)
        self.txt_page_no_pos.setEnabled(checked)
        self.rad_page_no.setEnabled(checked)
        self.btn_test_ocr.setEnabled(checked)
        if not checked and self.canvas.current_mode == TemplateDrawingCanvas.MODE_PAGE_NO:
            if self.chk_has_barcode.isChecked():
                self.rad_barcode.setChecked(True)
            else:
                self.rad_page_crop.setChecked(True)

    def _toggle_barcode_availability(self, checked: bool):
        self.canvas.set_has_barcode(checked)
        self.txt_barcode_pos.setEnabled(checked)
        self.rad_barcode.setEnabled(checked)
        self.btn_test_bc.setEnabled(checked)

    def _on_total_or_skip_changed(self):
        total = self.spin_total_pages.value()
        skip = self.spin_skip_pages.value()
        # Automatically update end range suggestion
        end_val = max(1, total - skip)
        self.spin_range_end.setValue(end_val)

    def _on_pages_per_image_changed(self, index: int):
        is_two = (self.combo_pages_per_image.currentData() == 2)
        self.two_page_options_widget.setVisible(is_two)

    def _on_booklet_preset_selected(self, index: int):
        if index <= 0:
            return
        p_val = self.combo_booklet_preset.currentData()
        if p_val and p_val > 0:
            self._apply_auto_defaults_for_current_pages(pages=p_val)
            self.combo_booklet_preset.blockSignals(True)
            self.combo_booklet_preset.setCurrentIndex(0)
            self.combo_booklet_preset.blockSignals(False)

    def _apply_auto_defaults_for_current_pages(self, pages: Optional[int] = None):
        """Automatically fills all template parameters with optimal defaults based on booklet page count."""
        if pages is None:
            pages = self.spin_total_pages.value()
        else:
            self.spin_total_pages.setValue(pages)

        skip = 1 if pages > 4 else 0
        self.spin_skip_pages.setValue(skip)
        self.spin_range_start.setValue(1)
        self.spin_range_end.setValue(max(1, pages - skip))

        # Standard preset & regions
        idx_a4 = self.combo_page_size.findText("A4")
        if idx_a4 >= 0:
            self.combo_page_size.setCurrentIndex(idx_a4)
        self.txt_crop_margin.setText("100,100,2200,3000")
        self.txt_page_no_pos.setText("1850,150,350,160")
        self.txt_barcode_pos.setText("1200,120,600,220")
        self.chk_has_page_no.setChecked(True)
        self.chk_has_barcode.setChecked(True)

        self.spin_blur_pages.setValue(skip)
        self.txt_blur_pos.setText("FULL" if skip > 0 else "")

        # Default Scan & PDF Tuning (300 DPI, 90% Quality, +0 Brightness, All Pages)
        idx_300 = self.combo_tpl_dpi.findData(300)
        if idx_300 >= 0:
            self.combo_tpl_dpi.setCurrentIndex(idx_300)
        self.spin_tpl_quality.setValue(90)
        self.spin_tpl_brightness.setValue(0)
        idx_0 = self.combo_tpl_brightness_preset.findData(0)
        if idx_0 >= 0:
            self.combo_tpl_brightness_preset.setCurrentIndex(idx_0)
        idx_all = self.combo_tpl_brightness_pages.findData("ALL")
        if idx_all >= 0:
            self.combo_tpl_brightness_pages.setCurrentIndex(idx_all)
        self.txt_tpl_brightness_pages.setText("ALL")
        self.txt_tpl_brightness_pages.setVisible(False)
        if hasattr(self.canvas, "set_brightness"):
            self.canvas.set_brightness(0)

        # Suggest template name if new or standard
        curr_name = self.txt_tpl_name.text().strip()
        if not curr_name or "Standard" in curr_name or "New" in curr_name or "Custom" in curr_name:
            self.txt_tpl_name.setText(f"Standard {pages}-Page Booklet")

        self.lbl_feedback.setText(f"⚡ Auto-Set All Defaults for {pages}-Page Booklet: 300 DPI, 90% Quality, +0 Brightness, Skip {skip}, Range 1-{max(1, pages-skip)}.")

    def _on_blur_pages_changed(self, val: int):
        if val >= 1:
            self.txt_blur_pos.setText("FULL")
            self.canvas.roi_blur = (0, 0, self.canvas.img_w, self.canvas.img_h)
            self.lbl_feedback.setText(f"ℹ️ Blur Page Defined as {val}: Full page confidential blur will cover page 1 to {val}.")
        else:
            self.canvas.roi_blur = None
            self.lbl_feedback.setText("ℹ️ Confidential blur disabled (0 pages).")
        self.canvas.update()


    def _init_mock_sample_pages(self):
        """Populates sample page selector with default mock booklet pages."""
        if not hasattr(self, "combo_sample_page"):
            return
        self.combo_sample_page.blockSignals(True)
        self.combo_sample_page.clear()
        tot_pages = self.spin_total_pages.value() if hasattr(self, "spin_total_pages") else 32
        max_p = min(tot_pages, 8)
        self.combo_sample_page.addItem("📖 Page 1 (Cover / Barcode)", 1)
        for p in range(2, max_p + 1):
            self.combo_sample_page.addItem(f"📄 Page {p} (Content Page)", p)
        self.combo_sample_page.setCurrentIndex(0)
        self.combo_sample_page.blockSignals(False)

    def _on_sample_page_changed(self, idx: int):
        """Loads selected sample booklet page onto canvas."""
        if idx < 0:
            return
        if self.sample_page_files and idx < len(self.sample_page_files):
            file_path = self.sample_page_files[idx]
            self.canvas.load_image(file_path)
            self.lbl_feedback.setText(f"📄 Viewing Page {idx + 1} of {len(self.sample_page_files)}: {os.path.basename(file_path)}")
        else:
            p_num = self.combo_sample_page.currentData() or (idx + 1)
            self.canvas.create_mock_page(p_num)
            self.lbl_feedback.setText(f"📄 Viewing Sample Booklet Page {p_num}")

    def _prev_sample_page(self):
        curr = self.combo_sample_page.currentIndex()
        if curr > 0:
            self.combo_sample_page.setCurrentIndex(curr - 1)

    def _next_sample_page(self):
        curr = self.combo_sample_page.currentIndex()
        if curr < self.combo_sample_page.count() - 1:
            self.combo_sample_page.setCurrentIndex(curr + 1)

    def _on_brightness_preset_changed(self, idx: int):
        val = self.combo_tpl_brightness_preset.currentData()
        if val is not None:
            self.spin_tpl_brightness.blockSignals(True)
            self.spin_tpl_brightness.setValue(int(val))
            self.spin_tpl_brightness.blockSignals(False)
            if hasattr(self.canvas, "set_brightness"):
                self.canvas.set_brightness(int(val))
            self.lbl_feedback.setText(f"💡 Brightness adjusted to {int(val):+d}. Live illumination active on canvas.")

    def _on_brightness_value_changed(self, val: int):
        idx = self.combo_tpl_brightness_preset.findData(val)
        self.combo_tpl_brightness_preset.blockSignals(True)
        if idx >= 0:
            self.combo_tpl_brightness_preset.setCurrentIndex(idx)
        else:
            self.combo_tpl_brightness_preset.setCurrentIndex(-1)
        self.combo_tpl_brightness_preset.blockSignals(False)
        if hasattr(self.canvas, "set_brightness"):
            self.canvas.set_brightness(val)
        self.lbl_feedback.setText(f"💡 Brightness adjusted to {val:+d}. Live illumination active on canvas.")

    def _on_brightness_pages_selection_changed(self, idx: int):
        code = self.combo_tpl_brightness_pages.currentData()
        is_custom = (code == "CUSTOM")
        self.txt_tpl_brightness_pages.setVisible(is_custom)
        if is_custom and not self.txt_tpl_brightness_pages.text().strip():
            self.txt_tpl_brightness_pages.setText("1-5")

    def _get_effective_brightness_pages(self) -> str:
        code = self.combo_tpl_brightness_pages.currentData()
        if code == "CUSTOM":
            txt = self.txt_tpl_brightness_pages.text().strip()
            return txt if txt else "ALL"
        return str(code or "ALL")

    def _browse_sample_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Sample Scan Image", "", "Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff)"
        )
        if path:
            folder = os.path.dirname(path)
            valid_exts = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
            try:
                siblings = sorted([
                    os.path.join(folder, f).replace("\\", "/")
                    for f in os.listdir(folder)
                    if os.path.splitext(f.lower())[1] in valid_exts
                ])
            except Exception:
                siblings = [path.replace("\\", "/")]

            if siblings:
                self.sample_page_files = siblings
                self.combo_sample_page.blockSignals(True)
                self.combo_sample_page.clear()
                curr_idx = 0
                for i, s in enumerate(siblings):
                    base = os.path.basename(s)
                    self.combo_sample_page.addItem(f"📄 Page {i+1} ({base})", i+1)
                    if os.path.abspath(s) == os.path.abspath(path):
                        curr_idx = i
                self.combo_sample_page.setCurrentIndex(curr_idx)
                self.combo_sample_page.blockSignals(False)

            success = self.canvas.load_image(path)
            if success:
                self.lbl_feedback.setText(f"Loaded: {os.path.basename(path)} ({self.canvas.img_w}x{self.canvas.img_h} px)")
            else:
                QMessageBox.warning(self, "Image Error", "Could not load image file.")

    def _on_canvas_roi_changed(self, mode: str, roi: tuple):
        roi_str = f"{roi[0]},{roi[1]},{roi[2]},{roi[3]}"
        if mode == TemplateDrawingCanvas.MODE_PAGE_CROP:
            self.txt_crop_margin.setText(roi_str)
        elif mode == TemplateDrawingCanvas.MODE_PAGE_NO:
            self.txt_page_no_pos.setText(roi_str)
        elif mode == TemplateDrawingCanvas.MODE_BARCODE:
            self.txt_barcode_pos.setText(roi_str)
        elif mode == TemplateDrawingCanvas.MODE_BLUR:
            self.txt_blur_pos.setText(roi_str)

    def _on_txt_crop_changed(self, text: str):
        roi = BarcodeReader.parse_roi(text)
        if roi:
            self.canvas.roi_page_crop = roi
            self.canvas.update()

    def _on_txt_page_no_changed(self, text: str):
        roi = BarcodeReader.parse_roi(text)
        if roi:
            self.canvas.roi_page_no = roi
            self.canvas.update()

    def _on_txt_barcode_changed(self, text: str):
        roi = BarcodeReader.parse_roi(text)
        if roi:
            self.canvas.roi_barcode = roi
            self.canvas.update()

    def _on_txt_blur_changed(self, text: str):
        clean = text.strip().upper()
        if clean in ("FULL", "FULL_PAGE", "ALL", "ALL_PAGE", "PAGE"):
            self.canvas.roi_blur = (0, 0, self.canvas.img_w, self.canvas.img_h)
            self.canvas.update()
        else:
            roi = BarcodeReader.parse_roi(text)
            if roi:
                self.canvas.roi_blur = roi
                self.canvas.update()


    # -------------------------------------------------------------
    # Live OCR & Barcode Testing
    # -------------------------------------------------------------
    def _test_ocr_page_number(self):
        """Runs OCR on the selected Page Number ROI to test extraction in real-time."""
        if not self.chk_has_page_no.isChecked():
            QMessageBox.information(self, "OCR Test", "Page number is marked as not available for this template.")
            return

        if self.canvas.cv_image is None or not self.canvas.roi_page_no:
            QMessageBox.information(self, "OCR Test", "Please load an image and draw a Page Number ROI first.")
            return

        x, y, w, h = self.canvas.roi_page_no
        img_h, img_w = self.canvas.cv_image.shape[:2]
        crop = self.canvas.cv_image[max(0, y):min(img_h, y+h), max(0, x):min(img_w, x+w)]

        if crop.size == 0:
            QMessageBox.warning(self, "OCR Test", "Selected ROI crop is empty.")
            return

        try:
            self.lbl_feedback.setText("🔍 Running OCR on selected ROI...")
            # Use PageNumberValidator for multi-pass OCR & digit recognition
            ocr_res = PageNumberValidator.read_page_number_from_image(crop)
            det_page = ocr_res.get("page_number")
            raw_text = ocr_res.get("raw_text", "").strip()
            conf = ocr_res.get("confidence", 0.0)

            # Also try full OCR engine recognition as supplementary
            if not raw_text:
                full_res = self.ocr_engine.recognize_text(crop)
                raw_text = full_res.get("full_text", "").strip()

            if det_page is not None:
                msg = f"✅ Page Number Detected: {det_page}\nRaw OCR Text: '{raw_text}'\nConfidence: {conf:.2f}"
                self.lbl_feedback.setText(f"✅ OCR Detected Page Number: {det_page}")
                QMessageBox.information(self, "Page Number OCR Test Result", msg)
            elif raw_text:
                msg = f"OCR Recognized Text: '{raw_text}'\n(No clean page number digit extracted)"
                self.lbl_feedback.setText(f"ℹ OCR Text: {raw_text}")
                QMessageBox.information(self, "Page Number OCR Test Result", msg)
            else:
                self.lbl_feedback.setText("⚠ No text recognized in selected Page Number ROI.")
                QMessageBox.warning(self, "OCR Test", "No text or digits recognized in the selected Page Number ROI box.\nTry drawing a slightly larger box around the page number.")
        except Exception as e:
            self.lbl_feedback.setText(f"❌ OCR Error: {e}")
            QMessageBox.warning(self, "OCR Error", f"Failed to run OCR: {e}")

    def _test_read_barcode(self):
        """Runs pyzbar barcode reader on the selected Barcode ROI."""
        if self.canvas.cv_image is None or not self.canvas.roi_barcode:
            QMessageBox.information(self, "Barcode Test", "Please load an image and draw a Barcode ROI first.")
            return

        x, y, w, h = self.canvas.roi_barcode
        img_h, img_w = self.canvas.cv_image.shape[:2]
        crop = self.canvas.cv_image[max(0, y):min(img_h, y+h), max(0, x):min(img_w, x+w)]

        if crop.size == 0:
            QMessageBox.warning(self, "Barcode Test", "Selected Barcode ROI crop is empty.")
            return

        res = BarcodeReader.read_barcode_from_image(crop)
        if res["success"]:
            bc_val = res["barcode"]
            bc_type = res.get("barcode_type", "Unknown")
            self.lbl_feedback.setText(f"✅ Barcode Detected: {bc_val} ({bc_type})")
            QMessageBox.information(self, "Barcode Read Test", f"Successfully Decoded Barcode:\n\nValue: {bc_val}\nType: {bc_type}")
        else:
            self.lbl_feedback.setText("❌ No barcode decoded in selected ROI.")
            QMessageBox.warning(self, "Barcode Read Test", "No barcode detected in the selected ROI block. Ensure the box surrounds the full barcode.")

    # -------------------------------------------------------------
    # Save Template to Database
    # -------------------------------------------------------------
    def _save_template(self, as_new: bool = False):
        name = self.txt_tpl_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Validation", "Template Name is required.")
            return

        total_p = self.spin_total_pages.value()
        skip_p = self.spin_skip_pages.value()
        r_start = self.spin_range_start.value()
        r_end = self.spin_range_end.value()
        page_range_str = f"{r_start}-{r_end}"

        page_crop = self.txt_crop_margin.text().strip()
        page_dim = self.combo_page_size.currentText()
        if page_crop:
            page_dim = f"{page_dim}:{page_crop}"

        pages_per_img = self.combo_pages_per_image.currentData() or 1
        is_two = (pages_per_img == 2)

        db = get_db_connection()
        template_payload = {
            "template_name": name,
            "total_pages": total_p,
            "skip_pages": skip_p,
            "page_range": page_range_str,
            "page_dimension": page_dim,
            "page_no_position": self.txt_page_no_pos.text().strip() if self.chk_has_page_no.isChecked() else "",
            "has_page_number": self.chk_has_page_no.isChecked(),
            "has_barcode": self.chk_has_barcode.isChecked(),
            "barcode_dimensions": self.txt_barcode_pos.text().strip() if self.chk_has_barcode.isChecked() else "",
            "barcode_position": "Top-Right" if self.chk_has_barcode.isChecked() else "None",
            "barcode_availability": "Top-Right" if self.chk_has_barcode.isChecked() else "None",
            "blur_area": self.txt_blur_pos.text().strip(),
            "blur_pages_count": self.spin_blur_pages.value(),
            "dpi": self.combo_tpl_dpi.currentData() or 300,
            "quality": self.spin_tpl_quality.value(),
            "brightness": self.spin_tpl_brightness.value(),
            "brightness_pages": self._get_effective_brightness_pages(),
            "pages_per_image": pages_per_img,
            "page_layout": "facing_spread" if is_two else "single",
            "auto_split_facing": self.chk_auto_split_pages.isChecked() if is_two else False,
            "first_spread_inside_cover": self.chk_first_spread_inside_cover.isChecked() if is_two else False
        }

        existing_id = self.template_data.get("template_id")
        if not as_new and existing_id:
            template_payload["template_id"] = existing_id

        try:
            saved_id = db.save_template(template_payload)
            self.template_data["template_id"] = saved_id
            self.template_data.update(template_payload)
            action_desc = "updated" if (not as_new and existing_id) else "created"
            QMessageBox.information(self, "Success", f"Template '{name}' {action_desc} successfully (ID: {saved_id})!")
            self.accept()
        except Exception as e:
            logger.exception("Failed to save template")
            QMessageBox.critical(self, "Database Error", f"Failed to save template: {e}")
