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
import json
import shutil
import logging
import datetime
import threading
import time
from typing import Dict, Any, List, Optional, Tuple

from PyQt6.QtCore import Qt, QRect, QPoint, QSize, pyqtSignal
from PyQt6.QtGui import (
    QPainter, QPen, QBrush, QColor, QFont, QPixmap, QImage,
    QCursor, QMouseEvent, QPaintEvent, QIcon, QKeySequence, QShortcut
)
from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QLineEdit, QSpinBox, QCheckBox, QComboBox, QGroupBox, QFormLayout,
    QFileDialog, QMessageBox, QSplitter, QRadioButton, QButtonGroup,
    QFrame, QScrollArea, QToolTip, QTabWidget, QStyle, QApplication,
    QSizePolicy, QMenu
)

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

try:
    from ..device_utils import is_dummy_or_standby_frame
except ImportError:
    try:
        from device_utils import is_dummy_or_standby_frame
    except ImportError:
        def is_dummy_or_standby_frame(f): return False

from database.connection import get_db_connection
from services.barcode_reader import BarcodeReader
from services.page_number_validator import PageNumberValidator
from czur_app.czur_ocr_engine import CZUROCREngine
from czur_app.czur_image_processor import CZURImageProcessor, ColorMode
from czur_app.ui.camera_view import CameraPreviewWidget
from ..theme import (
    CHEVRON_DOWN_DARK, CHEVRON_DOWN_DARK_HOVER,
    CHEVRON_DOWN_LIGHT, CHEVRON_DOWN_LIGHT_HOVER
)
from czur_app.ui.icons import (
    get_svg_icon, enable_adaptive_tab_icons, SVG_FOLDER, SVG_BOOKLET, SVG_CAMERA, SVG_GALLERY,
    SVG_OCR, SVG_CONSOLE, SVG_USER_SHIELD, SVG_REFRESH, SVG_SETTINGS,
    SVG_DATABASE, SVG_SEARCH, SVG_PLUS, SVG_SAVE, SVG_CHEVRON_DOWN,
    SVG_CHEVRON_RIGHT, SVG_CHEVRON_LEFT, SVG_CHECK, SVG_BARCODE, SVG_LAYOUT, SVG_TRASH
)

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
    MODE_RIGHT_PAGE_NO = "right_page_no"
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

        self.current_mode: str = self.MODE_NONE
        self.preview_blur: bool = False

        # ROIs in Image Coordinate space (x, y, w, h) — start empty until drawn or loaded from a template
        self.roi_page_crop: Optional[Tuple[int, int, int, int]] = None
        self.roi_page_no: Optional[Tuple[int, int, int, int]] = None
        self.roi_right_page_no: Optional[Tuple[int, int, int, int]] = None
        self.roi_barcode: Optional[Tuple[int, int, int, int]] = None
        self.roi_blur: Optional[Tuple[int, int, int, int]] = None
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

        # Start empty until user scans or loads a sample image
        self.clear_image()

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
        self._update_pixmap()

    def clear_image(self):
        """Clears the active canvas image so the user can scan or load a sample."""
        self.cv_image = None
        self.pixmap = None
        self.current_image_path = None
        self.update()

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
        elif self.current_mode == self.MODE_RIGHT_PAGE_NO and self.has_page_number:
            return self.roi_right_page_no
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
        elif self.current_mode == self.MODE_RIGHT_PAGE_NO:
            self.roi_right_page_no = norm_roi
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
            if not self.pixmap or self.pixmap.isNull():
                return
            if self.current_mode == self.MODE_NONE:
                return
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
            if self.current_mode == self.MODE_NONE:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
                return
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

        # Draw Base Image or Empty State Prompt
        if self.pixmap and not self.pixmap.isNull():
            target_rect = QRect(ox, oy, dw, dh)
            painter.drawPixmap(target_rect, self.pixmap)
        else:
            pad_x = max(40, int(self.width() * 0.14))
            pad_y = max(40, int(self.height() * 0.22))
            box_rect = self.rect().adjusted(pad_x, pad_y, -pad_x, -pad_y)
            painter.save()
            pen = QPen(QColor("#334155"), 2, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(QBrush(QColor("#111827")))
            painter.drawRoundedRect(box_rect, 12, 12)

            title_rect = QRect(box_rect.left() + 24, box_rect.center().y() - 34, box_rect.width() - 48, 30)
            sub_rect = QRect(box_rect.left() + 24, box_rect.center().y() + 2, box_rect.width() - 48, 44)
            painter.setPen(QColor("#e2e8f0"))
            painter.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
            painter.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, "No Sample Image Loaded")
            painter.setPen(QColor("#94a3b8"))
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(
                sub_rect,
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                "Click 'Live Scan' to scan a booklet page or 'Load Sample' to open an image."
            )
            painter.restore()
            return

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

        # Draw only the annotation corresponding to the currently active Draw Tool
        # 1. Draw Page Boundary (Green)
        if self.current_mode == self.MODE_PAGE_CROP and self.roi_page_crop:
            self._draw_roi_box(
                painter, self.roi_page_crop,
                color=QColor("#10b981"),
                label="Page Boundary",
                is_active=True,
                dashed=True
            )

        # 2. Draw Page Number OCR Box (Sky Blue / Emerald for Right Page)
        elif self.current_mode in (self.MODE_PAGE_NO, self.MODE_RIGHT_PAGE_NO) and self.has_page_number:
            if self.roi_page_no:
                self._draw_roi_box(
                    painter, self.roi_page_no,
                    color=QColor("#0f766e"),
                    label="Page Number Box",
                    is_active=(self.current_mode == self.MODE_PAGE_NO)
                )
            # If facing spread (2 pages per image), draw Right Page Box in Emerald Green
            if getattr(self, "is_facing_spread", False):
                if self.roi_right_page_no:
                    self._draw_roi_box(
                        painter, self.roi_right_page_no,
                        color=QColor("#10b981"),
                        label="Right Page Number Box",
                        is_active=(self.current_mode == self.MODE_RIGHT_PAGE_NO)
                    )
                elif self.roi_page_no:
                    rx, ry, rw, rh = self.roi_page_no
                    half_w = int(self.img_w * 0.5)
                    r_x = max(half_w, min(half_w + rx, self.img_w - rw))
                    self._draw_roi_box(
                        painter, (r_x, ry, rw, rh),
                        color=QColor("#34d399"),
                        label="Auto-Aligned Right Page Box",
                        is_active=(self.current_mode == self.MODE_RIGHT_PAGE_NO),
                        dashed=True
                    )

        # 3. Draw Barcode Box (Amber)
        elif self.current_mode == self.MODE_BARCODE and self.has_barcode and self.roi_barcode:
            self._draw_roi_box(
                painter, self.roi_barcode,
                color=QColor("#f59e0b"),
                label="Barcode Box",
                is_active=True
            )

        # 4. Draw Confidential Mask Box (Rose)
        elif self.current_mode == self.MODE_BLUR and self.roi_blur:
            is_full = (self.roi_blur[0] == 0 and self.roi_blur[1] == 0 and self.roi_blur[2] >= self.img_w - 50 and self.roi_blur[3] >= self.img_h - 50)
            blur_lbl = "Full Confidential Mask (Cover)" if is_full else "Confidential Mask Box"
            self._draw_roi_box(
                painter, self.roi_blur,
                color=QColor("#f43f5e"),
                label=blur_lbl,
                is_active=True,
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


def _create_color_icon(color_hex: str, size: int = 14) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(color_hex))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(1, 1, size - 2, size - 2, 3, 3)
    p.end()
    return QIcon(pix)


# =============================================================================
# Live Scanner Capture Dialog for Visual Template Editor
# =============================================================================
class TemplateLiveScanDialog(QDialog):
    """
    Live Camera / Scanner Capture Dialog for Visual Template Editor.
    Enables placing the physical booklet under the scanner lens, viewing the real-time feed,
    and capturing sample pages (Cover, Content, or Facing Spreads) to design templates.
    """
    _fallback_frame_ready = pyqtSignal(bytes, dict)

    def __init__(self, main_window=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Live Scanner Capture — Design Template")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.resize(1020, 740)
        self.setMinimumSize(860, 620)
        self.main_window = main_window
        self.captured_file_paths: List[str] = []
        self._last_raw_frame = None
        self._owns_camera_stream = False
        self._fallback_running = False
        self._fallback_thread = None
        self._object_or_hand_detected: bool = False
        self._object_detected_desc: str = ""
        self._last_obj_check_ts: float = 0.0

        self._setup_ui()
        self._fallback_frame_ready.connect(self._on_frame_received)
        self._start_camera_feed()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Header Banner
        header = QWidget()
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(10)

        lbl_title = QLabel("Live Booklet Sample Capture")
        lbl_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        h_layout.addWidget(lbl_title)
        h_layout.addStretch()
        layout.addWidget(header)

        # Live Camera Preview in Center
        self.preview = CameraPreviewWidget(self)
        self.preview.setMinimumSize(640, 420)
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.preview, 1)

        # Notification & Feedback Strip
        self.lbl_notify = QLabel("Align the booklet with center laser / guidelines. Press Spacebar to capture.")
        self.lbl_notify.setStyleSheet("color: #0f766e; font-weight: 600; font-size: 12px; padding: 4px 8px; background-color: #f0fdfa; border-radius: 4px;")
        layout.addWidget(self.lbl_notify)

        # Options Toolbar
        opts_frame = QFrame()
        opts_frame.setStyleSheet("QFrame { background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 4px; }")
        opts_layout = QHBoxLayout(opts_frame)
        opts_layout.setContentsMargins(10, 8, 10, 8)
        opts_layout.setSpacing(14)

        # 1. Scan Mode: Single Page vs Facing Spread (Book)
        lbl_mode = QLabel("Scan Mode:")
        lbl_mode.setStyleSheet("font-weight: 600; color: #334155; font-size: 12px;")
        self.combo_scan_mode = QComboBox()
        self.combo_scan_mode.addItem("Single Page (Flat / Cover)", "flat")
        self.combo_scan_mode.addItem("Facing Spread (Book / 2-Page)", "book")
        self.combo_scan_mode.setStyleSheet("padding: 4px 8px; font-size: 12px; border-radius: 4px; border: 1px solid #cbd5e1; background-color: #ffffff;")
        opts_layout.addWidget(lbl_mode)
        opts_layout.addWidget(self.combo_scan_mode)

        # 2. Color Enhancement Mode (default to Original raw image with no filter for accurate template setup)
        lbl_color = QLabel("Color Mode:")
        lbl_color.setStyleSheet("font-weight: 600; color: #334155; font-size: 12px;")
        self.combo_color_mode = QComboBox()
        self.combo_color_mode.addItem("Original (No Filter)", "raw_camera")
        self.combo_color_mode.addItem("Original (Natural Colors)", ColorMode.ORIGINAL)
        self.combo_color_mode.addItem("Color Enhanced (Clear White)", ColorMode.COLOR_ENHANCED)
        self.combo_color_mode.addItem("Grayscale", ColorMode.GRAYSCALE)
        self.combo_color_mode.setStyleSheet("padding: 4px 8px; font-size: 12px; border-radius: 4px; border: 1px solid #cbd5e1; background-color: #ffffff;")
        opts_layout.addWidget(lbl_color)
        opts_layout.addWidget(self.combo_color_mode)

        opts_layout.addStretch()

        layout.addWidget(opts_frame)

        # Bottom Actions Bar
        actions_bar = QHBoxLayout()
        actions_bar.setContentsMargins(0, 4, 0, 0)
        actions_bar.setSpacing(10)

        self.lbl_captured_count = QLabel("Captured: 0 pages")
        self.lbl_captured_count.setStyleSheet("font-size: 12px; color: #64748b; font-weight: 600;")
        actions_bar.addWidget(self.lbl_captured_count)

        actions_bar.addStretch()

        self.btn_cancel = QPushButton("Close")
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #f1f5f9;
                color: #475569;
                border: 1px solid #cbd5e1;
                font-weight: 600;
                font-size: 12px;
                padding: 8px 18px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
                color: #1e293b;
            }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        actions_bar.addWidget(self.btn_cancel)

        self.btn_capture = QPushButton("  Capture Sample Page (Space)")
        self.btn_capture.setIcon(get_svg_icon(SVG_CAMERA, "#ffffff", 18))
        self.btn_capture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_capture.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                border: 1px solid #0f766e;
                font-weight: bold;
                font-size: 13px;
                padding: 8px 24px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #115e59;
                border-color: #115e59;
            }
            QPushButton:pressed {
                background-color: #134e4a;
            }
            QPushButton:disabled {
                background-color: #94a3b8;
                border-color: #94a3b8;
                color: #f8fafc;
            }
        """)
        self.btn_capture.setToolTip("Capture sample page (Space)")
        self.btn_capture.clicked.connect(self._on_capture_clicked)
        actions_bar.addWidget(self.btn_capture)

        layout.addLayout(actions_bar)

        # Keyboard Shortcut: Spacebar triggers capture
        self.shortcut_space = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        self.shortcut_space.activated.connect(self._on_capture_clicked)

    def _start_camera_feed(self):
        mw = self.main_window
        if mw and hasattr(mw, "sdk_client") and mw.sdk_client:
            if getattr(mw.sdk_client, "_cv_running", False):
                mw.sdk_client.frame_received.connect(self._on_frame_received)
                return
            else:
                cam_idx = getattr(mw, "camera_index", 0)
                try:
                    mw.sdk_client.start_cv_camera(cam_idx, width=1920, height=1080)
                    self._owns_camera_stream = True
                    mw.sdk_client.frame_received.connect(self._on_frame_received)
                    return
                except Exception as e:
                    logger.warning(f"Could not start camera via main_window sdk_client: {e}")

        # Fallback OpenCV worker
        self._start_fallback_cv_worker()

    def _start_fallback_cv_worker(self):
        if cv2 is None:
            if hasattr(self, "lbl_notify") and self.lbl_notify:
                self.lbl_notify.setText("OpenCV camera fallback unavailable.")
            return

        self._fallback_running = True
        self._fallback_thread = threading.Thread(target=self._fallback_camera_loop, daemon=True, name="TemplateLiveScan_FallbackWorker")
        self._fallback_thread.start()

    def _fallback_camera_loop(self):
        cam_idx = 0
        if self.main_window and hasattr(self.main_window, "camera_index"):
            cam_idx = getattr(self.main_window, "camera_index", 0)

        cap = cv2.VideoCapture(cam_idx, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(cam_idx)
        if not cap.isOpened():
            return

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)

        while self._fallback_running:
            ret, frame = cap.read()
            if ret and frame is not None:
                _, buf = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                meta = {"raw_frame": frame}
                try:
                    self._fallback_frame_ready.emit(buf.tobytes(), meta)
                except Exception:
                    pass
            time.sleep(0.03)

        cap.release()

    def _update_object_detection_ui(self, has_obj: bool, obj_desc: str = ""):
        """Synchronize live object/hand detection status across preview, banner, and capture button."""
        was_detected = self._object_or_hand_detected
        self._object_or_hand_detected = bool(has_obj)
        self._object_detected_desc = obj_desc if has_obj else ""

        if hasattr(self, "preview") and self.preview:
            self.preview.set_hand_detected(bool(has_obj))

        if has_obj:
            detail = f" ({obj_desc})" if obj_desc else ""
            if hasattr(self, "btn_capture") and self.btn_capture:
                self.btn_capture.setEnabled(False)
                self.btn_capture.setToolTip(
                    f"Object Detected{detail}: Remove hand or object from the document before capturing."
                )
            if hasattr(self, "lbl_notify") and self.lbl_notify:
                self.lbl_notify.setText(
                    f"⚠ Object Detected{detail} — Remove hand or object to capture."
                )
                self.lbl_notify.setStyleSheet(
                    "color: #b45309; font-weight: 700; font-size: 12px; padding: 4px 8px; "
                    "background-color: #fef3c7; border: 1px solid #fcd34d; border-radius: 4px;"
                )
        else:
            if hasattr(self, "btn_capture") and self.btn_capture:
                self.btn_capture.setEnabled(True)
                self.btn_capture.setToolTip("Capture sample page (Space)")
            if was_detected and hasattr(self, "lbl_notify") and self.lbl_notify:
                self.lbl_notify.setText(
                    "Align the booklet with center laser / guidelines. Press Spacebar to capture."
                )
                self.lbl_notify.setStyleSheet(
                    "color: #0f766e; font-weight: 600; font-size: 12px; padding: 4px 8px; "
                    "background-color: #f0fdfa; border-radius: 4px;"
                )

    def _on_frame_received(self, frame_bytes: bytes, meta: Dict[str, Any]):
        if meta and meta.get("raw_frame") is not None:
            self._last_raw_frame = meta["raw_frame"]
        elif cv2 is not None and frame_bytes:
            arr = np.frombuffer(frame_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None:
                self._last_raw_frame = img

        if meta is None:
            meta = {}
        else:
            meta = dict(meta)

        is_dummy = bool(meta.get("is_dummy", False))
        if not is_dummy and self._last_raw_frame is not None:
            is_dummy = is_dummy_or_standby_frame(self._last_raw_frame)

        if is_dummy:
            if hasattr(self, "preview") and self.preview:
                self.preview.set_camera_offline(
                    True, "Camera Standby (No Video Feed)\nSelected device is in standby or disconnected."
                )
            self._update_object_detection_ui(False, "")
            return

        if self._last_raw_frame is not None:
            if "brightness" not in meta:
                telemetry = CZURImageProcessor.detect_glare_and_telemetry(self._last_raw_frame[::4, ::4])
                meta["brightness"] = telemetry["luminance_pct"]
                meta["glare_pct"] = telemetry["glare_pct"]
                meta["has_excessive_glare"] = telemetry["has_excessive_glare"]
                meta["illumination_status"] = telemetry["status"]

            now_ts = time.monotonic()
            if (now_ts - self._last_obj_check_ts) >= 0.16:
                self._last_obj_check_ts = now_ts
                has_obj, _kind, obj_desc, _area = CZURImageProcessor.detect_object_or_hand(self._last_raw_frame)
                self._update_object_detection_ui(bool(has_obj), obj_desc if has_obj else "")

        if hasattr(self, "preview") and self.preview:
            self.preview.update_frame(frame_bytes, meta)

    def _on_capture_clicked(self):
        raw_frame = self._last_raw_frame
        if raw_frame is None and self.main_window:
            raw_frame = getattr(self.main_window, "last_frame_raw", None) or getattr(self.main_window, "last_valid_frame_raw", None)

        if (
            raw_frame is None
            or (hasattr(raw_frame, "size") and raw_frame.size == 0)
            or is_dummy_or_standby_frame(raw_frame)
            or (self.main_window and hasattr(self.main_window, "has_active_camera") and not self.main_window.has_active_camera())
        ):
            QMessageBox.warning(self, "No Camera Frame", "No active camera connected to scanner.\nPlease ensure a CZUR scanner or webcam is connected and illuminated.")
            return

        has_obj, obj_kind, obj_desc, _ = CZURImageProcessor.detect_object_or_hand(raw_frame)
        self._update_object_detection_ui(bool(has_obj), obj_desc if has_obj else "")
        if has_obj:
            label = "Hand / Finger" if obj_kind == "hand" else "Object"
            QMessageBox.warning(
                self,
                "Object Detected",
                f"Object Detected! ({label})\n\n"
                f"{obj_desc}.\n\n"
                "Please remove your hand or any object from the document before capturing the image.",
            )
            return

        # Visual flash & audio confirmation
        if hasattr(self, "preview") and self.preview:
            self.preview.trigger_flash()
        if self.main_window and hasattr(self.main_window, "play_scan_beep"):
            self.main_window.play_scan_beep()

        is_book_mode = self.combo_scan_mode.currentData() == "book"
        color_mode = self.combo_color_mode.currentData() or "raw_camera"
        auto_deskew = False
        auto_crop = False
        remove_fingers = False

        save_dir = os.path.join(os.getcwd(), "data", "template_samples", "live_scans").replace("\\", "/")
        os.makedirs(save_dir, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]

        try:
            if is_book_mode:
                left_raw, right_raw = CZURImageProcessor.split_facing_pages(raw_frame)
                left_proc = CZURImageProcessor.process_scanned_image(
                    left_raw, color_mode=color_mode, remove_fingers=remove_fingers,
                    auto_deskew=auto_deskew, auto_crop=auto_crop
                )
                right_proc = CZURImageProcessor.process_scanned_image(
                    right_raw, color_mode=color_mode, remove_fingers=remove_fingers,
                    auto_deskew=auto_deskew, auto_crop=auto_crop
                )
                p_left = os.path.join(save_dir, f"sample_live_{ts}_left.jpg").replace("\\", "/")
                p_right = os.path.join(save_dir, f"sample_live_{ts}_right.jpg").replace("\\", "/")

                cv2.imwrite(p_left, left_proc if left_proc is not None else left_raw, [cv2.IMWRITE_JPEG_QUALITY, 95])
                cv2.imwrite(p_right, right_proc if right_proc is not None else right_raw, [cv2.IMWRITE_JPEG_QUALITY, 95])

                self.captured_file_paths.extend([p_left, p_right])
            else:
                proc = CZURImageProcessor.process_scanned_image(
                    raw_frame, color_mode=color_mode, remove_fingers=remove_fingers,
                    auto_deskew=auto_deskew, auto_crop=auto_crop
                )
                p_out = os.path.join(save_dir, f"sample_live_{ts}.jpg").replace("\\", "/")
                cv2.imwrite(p_out, proc if proc is not None else raw_frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
                self.captured_file_paths.append(p_out)

            total_c = len(self.captured_file_paths)
            self.lbl_captured_count.setText(f"Captured: {total_c} page{'s' if total_c > 1 else ''}")
            self.lbl_notify.setText(f"✔ Page {total_c} captured successfully! ({os.path.basename(self.captured_file_paths[-1])})")

            self.accept()

        except Exception as e:
            logger.error(f"Error processing live scan for template: {e}")
            QMessageBox.critical(self, "Scan Error", f"Failed to process scanned image:\n\n{e}")

    def closeEvent(self, event):
        self._fallback_running = False
        mw = self.main_window
        if mw and hasattr(mw, "sdk_client") and mw.sdk_client:
            try:
                mw.sdk_client.frame_received.disconnect(self._on_frame_received)
            except Exception:
                pass
            if self._owns_camera_stream:
                try:
                    mw.sdk_client.stop_cv_camera()
                except Exception:
                    pass
        super().closeEvent(event)


# =============================================================================
# Pre-Save Confirmation Summary Dialog
# =============================================================================
class TemplateSaveSummaryDialog(QDialog):
    """Displays a grouped read-only summary of all configured template details for confirmation before saving."""

    def __init__(self, sections: List[Tuple[str, List[Tuple[str, str]]]], is_update: bool = False, parent=None):
        super().__init__(parent)
        action_word = "Update" if is_update else "Save"
        self.setWindowTitle(f"Confirm Template Details")
        self.setMinimumSize(560, 560)
        self.resize(620, 690)
        self.setStyleSheet("QDialog { background-color: #f8fafc; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        hdr = QLabel(f"Confirm {action_word} Template")
        hdr.setStyleSheet("font-size: 16px; font-weight: 700; color: #0f172a;")
        sub = QLabel("Please review all template details below before saving.")
        sub.setStyleSheet("font-size: 12px; color: #64748b;")
        root.addWidget(hdr)
        root.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(0, 0, 4, 0)
        c_layout.setSpacing(10)

        for section_title, rows in sections:
            card = QFrame()
            card.setStyleSheet("QFrame { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; }")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 10, 12, 10)
            card_layout.setSpacing(6)

            sec_lbl = QLabel(section_title)
            sec_lbl.setStyleSheet(
                "font-size: 12.5px; font-weight: 700; color: #0f766e; border: none; "
                "padding-bottom: 4px; border-bottom: 1px solid #e2e8f0;"
            )
            card_layout.addWidget(sec_lbl)

            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(5)
            grid.setColumnStretch(0, 0)
            grid.setColumnStretch(1, 1)

            for r_idx, (field_label, field_val) in enumerate(rows):
                k_lbl = QLabel(f"{field_label}:")
                k_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569; border: none;")
                v_lbl = QLabel(str(field_val))
                v_lbl.setWordWrap(True)
                v_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #0f172a; border: none;")
                grid.addWidget(k_lbl, r_idx, 0, Qt.AlignmentFlag.AlignTop)
                grid.addWidget(v_lbl, r_idx, 1, Qt.AlignmentFlag.AlignTop)

            card_layout.addLayout(grid)
            c_layout.addWidget(card)

        c_layout.addStretch()
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_back = QPushButton("Back to Edit")
        self.btn_back.setMinimumHeight(36)
        self.btn_back.setStyleSheet(
            "QPushButton { background-color: #ffffff; color: #334155; border: 1px solid #cbd5e1; "
            "font-weight: 600; padding: 6px 16px; border-radius: 6px; }"
            "QPushButton:hover { background-color: #f1f5f9; }"
        )
        self.btn_back.clicked.connect(self.reject)

        self.btn_confirm = QPushButton(f"Confirm && {action_word}")
        self.btn_confirm.setIcon(get_svg_icon(SVG_SAVE, "#ffffff", 15))
        self.btn_confirm.setMinimumHeight(36)
        self.btn_confirm.setStyleSheet(
            "QPushButton { background-color: #0f766e; color: #ffffff; border: none; "
            "font-weight: 700; padding: 6px 18px; border-radius: 6px; }"
            "QPushButton:hover { background-color: #0d655e; }"
        )
        self.btn_confirm.clicked.connect(self.accept)

        btn_row.addStretch()
        btn_row.addWidget(self.btn_back)
        btn_row.addWidget(self.btn_confirm)
        root.addLayout(btn_row)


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
        self.setWindowTitle("Interactive Visual Template Editor & Creator (OSM)")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.setMinimumSize(1240, 780)
        self.resize(1320, 840)
        self.template_data = dict(template_data) if template_data else {}
        self.ocr_engine = CZUROCREngine()
        self.sample_page_files: List[str] = []
        self.current_sample_page_idx: int = 0

        self._setup_ui()
        self._init_empty_sample_pages()
        self._populate_template_selector()
        self._load_initial_data()

    def _setup_ui(self):
        style = self.style()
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
        canvas_layout.setSpacing(6)

        # Top Canvas Toolbar: Sample & Test Bar (Clean & Compact)
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)
        self.btn_load_img = QPushButton("Load Sample")
        self.btn_load_img.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 16))
        self.btn_load_img.setToolTip("Select sample scan image(s) from booklet (Cover and Content pages)")
        self.btn_load_img.setStyleSheet("background-color: #ffffff; color: #0f766e; border: 1px solid #a7f3d0; font-weight: bold; padding: 6px 12px; border-radius: 6px;")
        self.btn_load_img.clicked.connect(self._browse_sample_image)
        top_bar.addWidget(self.btn_load_img)

        self.btn_live_scan = QPushButton("Live Scan")
        self.btn_live_scan.setIcon(get_svg_icon(SVG_CAMERA, "#ffffff", 16))
        self.btn_live_scan.setToolTip("Capture live scan from connected CZUR scanner or webcam to design template")
        self.btn_live_scan.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                border: 1px solid #0f766e;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #115e59;
                border-color: #115e59;
            }
            QPushButton:pressed {
                background-color: #134e4a;
            }
        """)
        self.btn_live_scan.clicked.connect(self._on_live_scan_clicked)
        top_bar.addWidget(self.btn_live_scan)

        # Clear, intuitive Page Switcher: [ Prev ]  Page 1 of 4  [ Next ]
        self.page_nav_widget = QWidget()
        page_nav_layout = QHBoxLayout(self.page_nav_widget)
        page_nav_layout.setContentsMargins(0, 0, 0, 0)
        page_nav_layout.setSpacing(4)

        self.btn_prev_sample_page = QPushButton("Prev")
        self.btn_prev_sample_page.setIcon(get_svg_icon(SVG_CHEVRON_LEFT, "#374151", 14))
        self.btn_prev_sample_page.setToolTip("Switch to Previous Page (e.g. Cover Page for Barcode & Mask)")
        self.btn_prev_sample_page.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #374151;
                font-weight: bold;
                font-size: 11px;
                padding: 5px 10px;
                border: 1px solid #d1d5db;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #f0fdf4;
                border-color: #0f766e;
                color: #0f766e;
            }
            QPushButton:disabled {
                background-color: #f3f4f6;
                color: #9ca3af;
                border-color: #e5e7eb;
            }
        """)
        self.btn_prev_sample_page.clicked.connect(self._prev_sample_page)
        self.btn_prev_sample_page.setEnabled(False)

        self.lbl_page_indicator = QLabel("Page 1 of 1")
        self.lbl_page_indicator.setStyleSheet("color: #111827; font-weight: bold; font-size: 12px; padding: 0 4px;")

        self.btn_next_sample_page = QPushButton("Next")
        self.btn_next_sample_page.setIcon(get_svg_icon(SVG_CHEVRON_RIGHT, "#374151", 14))
        self.btn_next_sample_page.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.btn_next_sample_page.setToolTip("Switch to Next Page (e.g. Content Page for Page Number)")
        self.btn_next_sample_page.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #374151;
                font-weight: bold;
                font-size: 11px;
                padding: 5px 10px;
                border: 1px solid #d1d5db;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #f0fdf4;
                border-color: #0f766e;
                color: #0f766e;
            }
            QPushButton:disabled {
                background-color: #f3f4f6;
                color: #9ca3af;
                border-color: #e5e7eb;
            }
        """)
        self.btn_next_sample_page.clicked.connect(self._next_sample_page)
        self.btn_next_sample_page.setEnabled(False)

        page_nav_layout.addWidget(self.btn_prev_sample_page)
        page_nav_layout.addWidget(self.lbl_page_indicator)
        page_nav_layout.addWidget(self.btn_next_sample_page)
        top_bar.addWidget(self.page_nav_widget)

        # Hidden combobox preserved for backward compatibility
        self.combo_sample_page = QComboBox()
        self.combo_sample_page.setVisible(False)
        self.combo_sample_page.currentIndexChanged.connect(self._on_sample_page_changed)

        self.chk_preview_blur = QCheckBox("Preview Mask")
        self.chk_preview_blur.setStyleSheet("color: #e11d48; font-weight: bold; font-size: 12px; margin-left: 6px;")
        self.chk_preview_blur.toggled.connect(lambda v: self.canvas.set_preview_blur(v))
        top_bar.addWidget(self.chk_preview_blur)

        top_bar.addStretch()

        self.btn_test_ocr = QPushButton("Test OCR")
        self.btn_test_ocr.setIcon(get_svg_icon(SVG_OCR, "#ffffff", 16))
        self.btn_test_ocr.setToolTip("Draw or enter Page Number Box before testing OCR.")
        self.btn_test_ocr.setStyleSheet(
            "QPushButton { background-color: #0f766e; color: white; font-weight: bold; padding: 6px 12px; border-radius: 4px; }"
            "QPushButton:disabled { background-color: #94a3b8; color: #e2e8f0; }"
        )
        self.btn_test_ocr.setEnabled(False)
        self.btn_test_ocr.clicked.connect(self._test_ocr_page_number)
        top_bar.addWidget(self.btn_test_ocr)

        self.btn_test_bc = QPushButton("Test Barcode")
        self.btn_test_bc.setIcon(get_svg_icon(SVG_BARCODE, "#ffffff", 16))
        self.btn_test_bc.setToolTip("Run barcode decoding on the selected Barcode Box")
        self.btn_test_bc.setStyleSheet("background-color: #d97706; color: white; font-weight: bold; padding: 6px 12px; border-radius: 4px;")
        self.btn_test_bc.clicked.connect(self._test_read_barcode)
        top_bar.addWidget(self.btn_test_bc)

        canvas_layout.addLayout(top_bar)

        # Canvas Widget
        self.canvas = TemplateDrawingCanvas()
        self.canvas.roi_changed.connect(self._on_canvas_roi_changed)
        self.canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.canvas.customContextMenuRequested.connect(self._on_canvas_context_menu)
        canvas_layout.addWidget(self.canvas, 1)

        # Live Results Feedback Banner
        self.lbl_feedback = QLabel("Tip: Click and drag on the image canvas to draw or resize detection boxes.")
        self.lbl_feedback.setStyleSheet("background-color: #f0fdf4; color: #0f766e; border: 1px solid #ccfbf1; font-weight: bold; padding: 6px 12px; border-radius: 6px;")
        canvas_layout.addWidget(self.lbl_feedback)

        splitter.addWidget(canvas_panel)

        # -------------------------------------------------------------
        # RIGHT PANEL: Modern Categorized Tabbed Configuration
        # -------------------------------------------------------------
        right_panel = QWidget()
        right_panel.setMinimumWidth(480)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(4, 0, 4, 0)
        right_layout.setSpacing(8)

        # Draw Tools Card (Right Panel top block, matching Teal/White App Theme; none selected by default)
        draw_card = QFrame()
        draw_card.setStyleSheet("QFrame { background-color: #ffffff; border-radius: 8px; border: 1px solid #e2e8e6; }")
        draw_card_layout = QVBoxLayout(draw_card)
        draw_card_layout.setContentsMargins(10, 8, 10, 8)
        draw_card_layout.setSpacing(6)

        draw_hdr = QHBoxLayout()
        draw_lbl = QLabel("Draw Tools:")
        draw_lbl.setStyleSheet("font-weight: 700; color: #0f172a; font-size: 12px; border: none;")
        draw_hint = QLabel("Select a tool to draw on canvas")
        draw_hint.setStyleSheet("color: #64748b; font-size: 11px; border: none;")
        draw_hdr.addWidget(draw_lbl)
        draw_hdr.addStretch()
        draw_hdr.addWidget(draw_hint)
        draw_card_layout.addLayout(draw_hdr)

        self.btn_group_modes = QButtonGroup(self)
        self.btn_group_modes.setExclusive(False)

        draw_tool_qss = """
            QPushButton {
                background-color: #f8fafc;
                color: #334155;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:!checked:hover:!disabled {
                background-color: #f1f5f9;
                border-color: #0f766e;
                color: #0f172a;
            }
            QPushButton:checked {
                background-color: #0f766e;
                color: #ffffff;
                border-color: #0f766e;
                font-weight: 700;
            }
            QPushButton:checked:hover {
                background-color: #0d655e;
                border-color: #0d655e;
                color: #ffffff;
                font-weight: 700;
            }
            QPushButton:pressed {
                background-color: #115e59;
                border-color: #115e59;
                color: #ffffff;
            }
            QPushButton:disabled {
                background-color: #f1f5f9;
                color: #94a3b8;
                border-color: #e2e8f0;
            }
        """

        self.rad_page_crop = QPushButton("Page Boundary")
        self.rad_page_crop.setToolTip("Select or draw full page boundary")

        self.rad_page_no = QPushButton("Page Number")
        self.rad_page_no.setToolTip("Draw Page Number OCR detection box")

        # Hidden for internal compatibility
        self.rad_right_page_no = QPushButton()
        self.rad_right_page_no.setVisible(False)

        self.rad_barcode = QPushButton("Barcode")
        self.rad_barcode.setToolTip("Draw candidate barcode detection box")

        self.rad_blur = QPushButton("Confidential Mask")
        self.rad_blur.setToolTip("Draw confidential redaction/mask box")

        draw_grid = QGridLayout()
        draw_grid.setSpacing(6)
        self._draw_tool_modes = [
            (self.rad_page_crop, TemplateDrawingCanvas.MODE_PAGE_CROP, 0, 0),
            (self.rad_page_no, TemplateDrawingCanvas.MODE_PAGE_NO, 0, 1),
            (self.rad_barcode, TemplateDrawingCanvas.MODE_BARCODE, 1, 0),
            (self.rad_blur, TemplateDrawingCanvas.MODE_BLUR, 1, 1),
        ]
        for btn, mode_val, r, c in self._draw_tool_modes:
            btn.setCheckable(True)
            btn.setChecked(False)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setStyleSheet(draw_tool_qss)
            btn.toggled.connect(lambda checked, b=btn, m=mode_val: self._on_draw_tool_toggled(b, m, checked))
            self.btn_group_modes.addButton(btn)
            draw_grid.addWidget(btn, r, c)

        draw_card_layout.addLayout(draw_grid)
        right_layout.addWidget(draw_card)

        # Hidden backward-compatibility widgets
        self.txt_crop_margin = QLineEdit()
        self.txt_crop_margin.setVisible(False)
        self.txt_crop_margin.textChanged.connect(self._on_txt_crop_changed)

        self.combo_booklet_preset = QComboBox()
        self.combo_booklet_preset.setVisible(False)

        self.spin_tpl_quality = QSpinBox()
        self.spin_tpl_quality.setRange(50, 100)
        self.spin_tpl_quality.setValue(90)
        self.spin_tpl_quality.setVisible(False)

        # Modern Tabbed Configuration Widget
        self.tab_widget = QTabWidget()
        self.tab_widget.setUsesScrollButtons(False)
        if self.tab_widget.tabBar():
            self.tab_widget.tabBar().setUsesScrollButtons(False)
            self.tab_widget.tabBar().setExpanding(True)

        self.tab_widget.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #e2e8e6;
                border-radius: 8px;
                background-color: #ffffff;
                padding: 10px;
            }
            QTabBar::scroller {
                width: 0px;
                height: 0px;
            }
            QTabBar QToolButton {
                width: 0px;
                height: 0px;
            }
            QTabBar::tab {
                background-color: #f1f5f9;
                color: #4b5563;
                font-weight: 700;
                font-size: 11px;
                padding: 7px 14px;
                border: 1px solid #e2e8e6;
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 2px;
            }
            QTabBar::tab:selected {
                background-color: #0f766e;
                color: #ffffff;
                border-color: #0f766e;
            }
            QTabBar::tab:selected:hover {
                background-color: #0d655e;
                border-color: #0d655e;
            }
            QTabBar::tab:hover:!selected {
                background-color: #e2e8f0;
                color: #111827;
            }
        """)

        # -------------------------------------------------------------
        # TAB 1: Booklet & Pages
        # -------------------------------------------------------------
        tab_booklet = QWidget()
        tab_booklet_layout = QVBoxLayout(tab_booklet)
        tab_booklet_layout.setContentsMargins(4, 4, 4, 4)
        tab_booklet_layout.setSpacing(10)

        booklet_scroll = QScrollArea()
        booklet_scroll.setWidgetResizable(True)
        booklet_scroll.setFrameShape(QFrame.Shape.NoFrame)
        booklet_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        booklet_container = QWidget()
        form_booklet = QFormLayout(booklet_container)
        form_booklet.setContentsMargins(6, 6, 6, 6)
        form_booklet.setSpacing(12)
        form_booklet.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form_booklet.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.txt_tpl_name = QLineEdit()
        self.txt_tpl_name.setPlaceholderText("Enter template name (required)")
        self.txt_tpl_name.setMinimumHeight(32)
        form_booklet.addRow("Template Name:*", self.txt_tpl_name)

        self.combo_page_size = QComboBox()
        self.combo_page_size.addItems(["A4", "Letter", "Legal", "Custom Crop"])
        self.combo_page_size.setMinimumHeight(32)
        form_booklet.addRow("Page Preset:*", self.combo_page_size)

        row_pages = QHBoxLayout()
        row_pages.setSpacing(6)
        self.spin_total_pages = QSpinBox()
        self.spin_total_pages.setRange(1, 500)
        self.spin_total_pages.setValue(32)
        self.spin_total_pages.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_total_pages.setFixedSize(80, 32)
        self.spin_total_pages.valueChanged.connect(self._on_total_or_skip_changed)

        row_pages.addWidget(self.spin_total_pages)
        row_pages.addStretch()
        form_booklet.addRow("Total Pages:*", row_pages)

        # Capture Format
        capture_fmt_box = QVBoxLayout()
        capture_fmt_box.setSpacing(4)
        self.combo_pages_per_image = QComboBox()
        self.combo_pages_per_image.setMinimumHeight(32)
        self.combo_pages_per_image.addItem("Single Page (1 Page per Image / Flat)", 1)
        self.combo_pages_per_image.addItem("Two Pages in One Image (Facing Spread / Booklet)", 2)
        self.combo_pages_per_image.currentIndexChanged.connect(self._on_pages_per_image_changed)
        capture_fmt_box.addWidget(self.combo_pages_per_image)

        self.two_page_options_widget = QWidget()
        two_page_opt_layout = QVBoxLayout(self.two_page_options_widget)
        two_page_opt_layout.setContentsMargins(4, 2, 4, 2)
        two_page_opt_layout.setSpacing(4)

        self.chk_auto_split_pages = QCheckBox("Auto-Split Spread into 2 Pages in PDF")
        self.chk_auto_split_pages.setChecked(True)
        self.chk_auto_split_pages.setToolTip("Automatically splits open booklet spreads down the center spine into Left and Right pages.")
        two_page_opt_layout.addWidget(self.chk_auto_split_pages)

        self.chk_first_spread_inside_cover = QCheckBox("First Opening: Inside Cover on Left (No #) + Page 1 on Right")
        self.chk_first_spread_inside_cover.setChecked(True)
        self.chk_first_spread_inside_cover.setToolTip("Handles booklets where inside front cover has instructions and Page 1 begins on the right.")
        two_page_opt_layout.addWidget(self.chk_first_spread_inside_cover)

        capture_fmt_box.addWidget(self.two_page_options_widget)
        self.two_page_options_widget.setVisible(False)
        form_booklet.addRow("Capture Format:*", capture_fmt_box)

        # Skip Cover Pages
        self.spin_skip_pages = QSpinBox()
        self.spin_skip_pages.setRange(0, 20)
        self.spin_skip_pages.setValue(1)
        self.spin_skip_pages.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_skip_pages.setFixedSize(80, 32)
        self.spin_skip_pages.setToolTip("Number of unnumbered cover/instruction pages to skip from start before counting page 1")
        self.spin_skip_pages.valueChanged.connect(self._on_total_or_skip_changed)
        form_booklet.addRow("Skip Cover Pages:*", self.spin_skip_pages)

        # Page Number Range
        range_box = QHBoxLayout()
        range_box.setSpacing(6)
        self.spin_range_start = QSpinBox()
        self.spin_range_start.setRange(1, 500)
        self.spin_range_start.setValue(1)
        self.spin_range_start.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_range_start.setFixedSize(80, 32)
        self.spin_range_end = QSpinBox()
        self.spin_range_end.setRange(1, 500)
        self.spin_range_end.setValue(30)
        self.spin_range_end.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_range_end.setFixedSize(80, 32)
        range_lbl_to = QLabel("to")
        range_lbl_to.setStyleSheet("color: #94a3b8; font-weight: bold;")
        range_box.addWidget(self.spin_range_start)
        range_box.addWidget(range_lbl_to)
        range_box.addWidget(self.spin_range_end)
        range_box.addStretch()
        form_booklet.addRow("Page Range:*", range_box)

        booklet_scroll.setWidget(booklet_container)
        tab_booklet_layout.addWidget(booklet_scroll)
        self.tab_widget.addTab(tab_booklet, get_svg_icon(SVG_BOOKLET, "#0f766e", 16), "Booklet")

        # -------------------------------------------------------------
        # TAB 2: Page Number & OCR
        # -------------------------------------------------------------
        tab_ocr = QWidget()
        tab_ocr_layout = QVBoxLayout(tab_ocr)
        tab_ocr_layout.setContentsMargins(4, 4, 4, 4)
        tab_ocr_layout.setSpacing(10)

        ocr_scroll = QScrollArea()
        ocr_scroll.setWidgetResizable(True)
        ocr_scroll.setFrameShape(QFrame.Shape.NoFrame)
        ocr_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        ocr_container = QWidget()
        form_ocr = QFormLayout(ocr_container)
        form_ocr.setContentsMargins(6, 6, 6, 6)
        form_ocr.setSpacing(12)
        form_ocr.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form_ocr.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.chk_has_page_no = QCheckBox("Page Number Available on Booklet Pages")
        self.chk_has_page_no.setChecked(True)
        self.chk_has_page_no.setStyleSheet("font-weight: 600; padding: 2px 0;")
        self.chk_has_page_no.toggled.connect(self._toggle_page_no_availability)
        form_ocr.addRow("Detection Toggle:*", self.chk_has_page_no)

        self.combo_ocr_system = QComboBox()
        self.combo_ocr_system.setMinimumHeight(32)
        self.combo_ocr_system.addItem("On Every Scan (Real-Time Sequence Check)", "on_scan")
        self.combo_ocr_system.addItem("After Answer Book Completed (Batch Verification)", "after_booklet")
        self.combo_ocr_system.addItem("Disabled (No Sequence OCR)", "off")
        self.combo_ocr_system.currentIndexChanged.connect(self._on_ocr_system_changed)
        form_ocr.addRow("Sequence OCR Mode:*", self.combo_ocr_system)

        self.txt_page_no_pos = QLineEdit()
        self.txt_page_no_pos.setPlaceholderText("Draw Page Number box on canvas (x,y,w,h)")
        self.txt_page_no_pos.setMinimumHeight(32)
        self.txt_page_no_pos.setToolTip("Page Number Detection Box (x,y,w,h). Drag blue box on canvas to adjust.")
        self.txt_page_no_pos.textChanged.connect(self._on_txt_page_no_changed)
        form_ocr.addRow("Page Number Box:*", self.txt_page_no_pos)

        # Right Page Number Box (hidden from UI per user request, preserved internally for compatibility)
        self.txt_right_page_no_pos = QLineEdit()
        self.txt_right_page_no_pos.setVisible(False)
        self.txt_right_page_no_pos.textChanged.connect(self._on_txt_right_page_no_changed)

        ocr_scroll.setWidget(ocr_container)
        tab_ocr_layout.addWidget(ocr_scroll)
        self.tab_widget.addTab(tab_ocr, get_svg_icon(SVG_OCR, "#0f766e", 16), "Page No")

        # -------------------------------------------------------------
        # TAB 3: Barcode & Masking
        # -------------------------------------------------------------
        tab_barcode = QWidget()
        tab_barcode_layout = QVBoxLayout(tab_barcode)
        tab_barcode_layout.setContentsMargins(4, 4, 4, 4)
        tab_barcode_layout.setSpacing(10)

        bc_scroll = QScrollArea()
        bc_scroll.setWidgetResizable(True)
        bc_scroll.setFrameShape(QFrame.Shape.NoFrame)
        bc_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        bc_container = QWidget()
        form_bc = QFormLayout(bc_container)
        form_bc.setContentsMargins(6, 6, 6, 6)
        form_bc.setSpacing(12)
        form_bc.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form_bc.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.chk_has_barcode = QCheckBox("Barcode Available on Candidate Page")
        self.chk_has_barcode.setChecked(True)
        self.chk_has_barcode.setStyleSheet("font-weight: 600; padding: 2px 0;")
        self.chk_has_barcode.toggled.connect(self._toggle_barcode_availability)
        form_bc.addRow("Candidate Barcode:*", self.chk_has_barcode)

        self.txt_barcode_pos = QLineEdit()
        self.txt_barcode_pos.setPlaceholderText("Draw Barcode box on canvas (x,y,w,h)")
        self.txt_barcode_pos.setMinimumHeight(32)
        self.txt_barcode_pos.setToolTip("Candidate barcode box (x,y,w,h). Drag amber box on canvas to adjust.")
        self.txt_barcode_pos.textChanged.connect(self._on_txt_barcode_changed)
        form_bc.addRow("Barcode Box:*", self.txt_barcode_pos)

        mask_sep = QLabel("Confidential Masking (Cover Redaction)")
        mask_sep.setStyleSheet("font-size: 13px; font-weight: bold; color: #f43f5e; margin-top: 10px; margin-bottom: 2px;")
        form_bc.addRow(mask_sep)

        blur_row = QHBoxLayout()
        blur_row.setSpacing(6)
        self.txt_blur_pos = QLineEdit()
        self.txt_blur_pos.setPlaceholderText("Draw Confidential Mask on canvas or click Full Page")
        self.txt_blur_pos.setMinimumHeight(32)
        self.txt_blur_pos.setToolTip("Area to mask on initial pages (type FULL for whole page or x,y,w,h for custom area)")
        self.txt_blur_pos.textChanged.connect(self._on_txt_blur_changed)

        self.btn_blur_full = QPushButton("Full Page")
        self.btn_blur_full.setToolTip("Set confidential mask to cover the entire page")
        self.btn_blur_full.setStyleSheet("background-color: #ffffff; color: #0f766e; font-weight: bold; padding: 4px 10px; font-size: 11px; border-radius: 6px; border: 1px solid #a7f3d0;")
        self.btn_blur_full.clicked.connect(self._on_full_page_blur_clicked)

        blur_row.addWidget(self.txt_blur_pos, 1)
        blur_row.addWidget(self.btn_blur_full)
        form_bc.addRow("Mask Area:*", blur_row)

        self.spin_blur_pages = QSpinBox()
        self.spin_blur_pages.setRange(0, 10)
        self.spin_blur_pages.setValue(0)
        self.spin_blur_pages.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_blur_pages.setFixedSize(80, 32)
        self.spin_blur_pages.setToolTip("Number of starting pages to apply confidential masking (e.g. 1 for cover page only)")
        self.spin_blur_pages.valueChanged.connect(self._on_blur_pages_changed)
        form_bc.addRow("Mask Pages Count:*", self.spin_blur_pages)

        bc_scroll.setWidget(bc_container)
        tab_barcode_layout.addWidget(bc_scroll)
        self.tab_widget.addTab(tab_barcode, get_svg_icon(SVG_BARCODE, "#0f766e", 16), "Barcode & Mask")

        # -------------------------------------------------------------
        # TAB 4: Output Quality
        # -------------------------------------------------------------
        tab_quality = QWidget()
        tab_quality_layout = QVBoxLayout(tab_quality)
        tab_quality_layout.setContentsMargins(4, 4, 4, 4)
        tab_quality_layout.setSpacing(10)

        self.lbl_quality_info = QLabel(
            "Note: Quality, DPI, and brightness settings are used for data extraction (OCR & barcode recognition)."
        )
        self.lbl_quality_info.setWordWrap(True)
        self.lbl_quality_info.setMinimumWidth(0)
        self.lbl_quality_info.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self.lbl_quality_info.setStyleSheet(
            "background-color: #f0fdf4; color: #0f766e; border: 1px solid #ccfbf1; "
            "border-radius: 6px; padding: 8px 10px; font-size: 11.5px; font-weight: 600;"
        )
        tab_quality_layout.addWidget(self.lbl_quality_info)

        q_scroll = QScrollArea()
        q_scroll.setWidgetResizable(True)
        q_scroll.setFrameShape(QFrame.Shape.NoFrame)
        q_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        q_container = QWidget()
        form_q = QFormLayout(q_container)
        form_q.setContentsMargins(6, 6, 6, 6)
        form_q.setSpacing(12)
        form_q.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form_q.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.combo_tpl_dpi = QComboBox()
        self.combo_tpl_dpi.setMinimumHeight(32)
        self.combo_tpl_dpi.addItem("150 DPI (Draft)", 150)
        self.combo_tpl_dpi.addItem("200 DPI (Compact)", 200)
        self.combo_tpl_dpi.addItem("300 DPI (Standard OCR)", 300)
        self.combo_tpl_dpi.addItem("400 DPI (High Detail)", 400)
        self.combo_tpl_dpi.addItem("600 DPI (Archival)", 600)
        self.combo_tpl_dpi.setCurrentIndex(2)
        form_q.addRow("Resolution (DPI):*", self.combo_tpl_dpi)

        bright_box = QHBoxLayout()
        bright_box.setSpacing(6)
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
        self.spin_tpl_brightness.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_tpl_brightness.setFixedSize(80, 32)
        self.spin_tpl_brightness.valueChanged.connect(self._on_brightness_value_changed)

        bright_box.addWidget(self.combo_tpl_brightness_preset, 2)
        bright_box.addWidget(self.spin_tpl_brightness, 1)
        form_q.addRow("Brightness:*", bright_box)

        page_bright_box = QHBoxLayout()
        page_bright_box.setSpacing(6)
        self.combo_tpl_brightness_pages = QComboBox()
        self.combo_tpl_brightness_pages.setMinimumHeight(32)
        self.combo_tpl_brightness_pages.addItem("All Pages", "ALL")
        self.combo_tpl_brightness_pages.addItem("Cover Only (Page 1)", "1")
        self.combo_tpl_brightness_pages.addItem("Content (Pages 2+)", "2+")
        self.combo_tpl_brightness_pages.addItem("Custom Pages...", "CUSTOM")
        self.combo_tpl_brightness_pages.currentIndexChanged.connect(self._on_brightness_pages_selection_changed)

        self.txt_tpl_brightness_pages = QLineEdit("ALL")
        self.txt_tpl_brightness_pages.setMinimumHeight(32)
        self.txt_tpl_brightness_pages.setToolTip("Target page numbers for illumination adjustment (e.g. ALL, 1, 1-4, 2-32)")
        self.txt_tpl_brightness_pages.setVisible(False)

        page_bright_box.addWidget(self.combo_tpl_brightness_pages, 2)
        page_bright_box.addWidget(self.txt_tpl_brightness_pages, 1)
        form_q.addRow("Target Pages:*", page_bright_box)

        q_scroll.setWidget(q_container)
        tab_quality_layout.addWidget(q_scroll)
        self.tab_widget.addTab(tab_quality, get_svg_icon(SVG_SETTINGS, "#0f766e", 16), "Quality")

        right_layout.addWidget(self.tab_widget, 1)

        enable_adaptive_tab_icons(self.tab_widget, {
            0: (SVG_BOOKLET, 16),
            1: (SVG_OCR, 16),
            2: (SVG_BARCODE, 16),
            3: (SVG_SETTINGS, 16)
        })

        # Dialog Buttons
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setMinimumHeight(36)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save_as_new = QPushButton("Save as New")
        self.btn_save_as_new.setIcon(get_svg_icon(SVG_PLUS, "#ffffff", 16))
        self.btn_save_as_new.setMinimumHeight(36)
        self.btn_save_as_new.setStyleSheet("background-color: #3b82f6; color: white; font-weight: bold; padding: 8px 14px; border-radius: 4px;")
        self.btn_save_as_new.clicked.connect(lambda: self._save_template(as_new=True))

        self.btn_save = QPushButton("Update Template")
        self.btn_save.setIcon(get_svg_icon(SVG_SAVE, "#ffffff", 16))
        self.btn_save.setMinimumHeight(36)
        self.btn_save.setStyleSheet("background-color: #10b981; color: white; font-weight: bold; padding: 8px 18px; font-size: 13px; border-radius: 4px;")
        self.btn_save.clicked.connect(lambda: self._save_template(as_new=False))

        btn_box.addWidget(self.btn_cancel)
        btn_box.addStretch()
        btn_box.addWidget(self.btn_save_as_new)
        btn_box.addWidget(self.btn_save)
        right_layout.addLayout(btn_box)

        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 4)
        splitter.setSizes([740, 560])

        main_layout.addWidget(splitter)

    # -------------------------------------------------------------
    # Selector & Data Population
    # -------------------------------------------------------------
    def _populate_template_selector(self):
        """Top template selector card removed; kept as no-op for backward compatibility."""
        return

    def _reset_to_new_template(self):
        self.template_data = {
            "template_id": None,
            "template_name": "",
            "total_pages": 32,
            "skip_pages": 1,
            "page_range": "1-30",
            "page_dimension": "A4",
            "page_no_position": "",
            "has_page_number": True,
            "has_barcode": True,
            "barcode_dimensions": "",
            "blur_area": "",
            "blur_pages_count": 0,
            "dpi": 300,
            "quality": 90,
            "brightness": 0,
            "brightness_pages": "ALL"
        }
        self.sample_page_files = []
        self._init_empty_sample_pages()
        self._load_initial_data()

    def _load_initial_data(self):
        if not self.template_data:
            self._reset_to_new_template()
            return

        tpl_id = self.template_data.get("template_id")
        name = self.template_data.get("template_name", "")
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
        page_dim = str(self.template_data.get("page_dimension") or "A4")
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
            self.txt_crop_margin.setText("")

        self.txt_page_no_pos.setText(str(self.template_data.get("page_no_position") or ""))
        if hasattr(self, "txt_right_page_no_pos"):
            r_pos = str(self.template_data.get("right_page_no_position") or "")
            self.txt_right_page_no_pos.setText(r_pos)
            self.canvas.roi_right_page_no = BarcodeReader.parse_roi(r_pos) if r_pos else None
        self.txt_barcode_pos.setText(str(self.template_data.get("barcode_dimensions") or ""))

        blur_cnt = int(self.template_data.get("blur_pages_count") or 0)
        self.spin_blur_pages.blockSignals(True)
        self.spin_blur_pages.setValue(blur_cnt)
        self.spin_blur_pages.blockSignals(False)
        blur_val = str(self.template_data.get("blur_area") or "").strip().upper()
        if blur_val in ("FULL", "FULL_PAGE", "ALL", "ALL_PAGE", "PAGE") or (tpl_id and blur_cnt >= 1 and blur_val == ""):
            self.txt_blur_pos.setText("FULL")
            self.canvas.roi_blur = (0, 0, self.canvas.img_w, self.canvas.img_h)
        elif blur_val:
            self.txt_blur_pos.setText(blur_val)
            self.canvas.roi_blur = BarcodeReader.parse_roi(blur_val)
        else:
            self.txt_blur_pos.setText("")
            self.canvas.roi_blur = None

        raw_ocr_mode = str(self.template_data.get("ocr_validation_mode") or "").strip()
        has_pno_raw = self.template_data.get("has_page_number", True)
        has_pno = False if (has_pno_raw is False or has_pno_raw == 0 or str(has_pno_raw).strip() == "0") else True
        if raw_ocr_mode == "off" or not has_pno:
            ocr_mode = "off"
            has_pno = False
        else:
            ocr_mode = raw_ocr_mode if raw_ocr_mode in ("on_scan", "after_booklet") else "on_scan"

        self.chk_has_page_no.blockSignals(True)
        self.chk_has_page_no.setChecked(has_pno)
        self.chk_has_page_no.blockSignals(False)

        idx_ocr = self.combo_ocr_system.findData(ocr_mode)
        if idx_ocr >= 0:
            self.combo_ocr_system.blockSignals(True)
            self.combo_ocr_system.setCurrentIndex(idx_ocr)
            self.combo_ocr_system.blockSignals(False)
        self._on_ocr_system_changed(self.combo_ocr_system.currentIndex())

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

        # Update Canvas ROIs explicitly (None when not drawn/configured yet)
        self.canvas.roi_page_crop = BarcodeReader.parse_roi(self.txt_crop_margin.text()) if self.txt_crop_margin.text().strip() else None
        self.canvas.roi_page_no = BarcodeReader.parse_roi(self.txt_page_no_pos.text()) if self.txt_page_no_pos.text().strip() else None
        self.canvas.roi_barcode = BarcodeReader.parse_roi(self.txt_barcode_pos.text()) if self.txt_barcode_pos.text().strip() else None

        self.canvas.update()
        self._update_test_ocr_button_state()

        # Restore and display loaded sample booklet images if available for this template
        loaded_sample_files = []
        raw_samples = self.template_data.get("sample_images")
        if raw_samples:
            try:
                if isinstance(raw_samples, list):
                    candidates = raw_samples
                elif str(raw_samples).strip().startswith("["):
                    candidates = json.loads(str(raw_samples))
                else:
                    candidates = [p.strip() for p in str(raw_samples).replace(";", ",").split(",") if p.strip()]
                for p in candidates:
                    if p and os.path.exists(p) and p not in loaded_sample_files:
                        loaded_sample_files.append(p.replace("\\", "/"))
            except Exception as e:
                logger.debug(f"Error parsing sample_images: {e}")

        # Check local persistent folder data/template_samples/tpl_{tpl_id}
        if tpl_id:
            sample_dir = os.path.join(os.getcwd(), "data", "template_samples", f"tpl_{tpl_id}").replace("\\", "/")
            if os.path.exists(sample_dir):
                valid_exts = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
                for f in sorted(os.listdir(sample_dir)):
                    if os.path.splitext(f.lower())[1] in valid_exts:
                        full_p = os.path.join(sample_dir, f).replace("\\", "/")
                        if full_p not in loaded_sample_files and os.path.exists(full_p):
                            loaded_sample_files.append(full_p)

        if loaded_sample_files:
            self.sample_page_files = loaded_sample_files
            self.current_sample_page_idx = 0
            self._update_sample_page_display()
        elif not self.sample_page_files:
            self._init_empty_sample_pages()

        # Update UI state & button captions
        self._clear_draw_tool_selection()
        if tpl_id:
            self.btn_save.setText("Update Template")
            self.btn_save_as_new.setVisible(True)
        else:
            self.btn_save.setText("Save Template")
            self.btn_save_as_new.setVisible(False)

    # -------------------------------------------------------------
    # Interactive Event Handlers
    # -------------------------------------------------------------
    def _clear_draw_tool_selection(self):
        """Unchecks all draw tool buttons and clears active canvas mode."""
        for btn, _mode, _r, _c in getattr(self, "_draw_tool_modes", []):
            btn.blockSignals(True)
            btn.setChecked(False)
            btn.blockSignals(False)
        if hasattr(self, "canvas"):
            self.canvas.set_mode(TemplateDrawingCanvas.MODE_NONE)

    def _on_draw_tool_toggled(self, active_btn: QPushButton, mode: str, checked: bool):
        if checked:
            for btn, _m, _r, _c in getattr(self, "_draw_tool_modes", []):
                if btn is not active_btn and btn.isChecked():
                    btn.blockSignals(True)
                    btn.setChecked(False)
                    btn.blockSignals(False)
            self._set_canvas_mode(mode)
            mode_tab_map = {
                TemplateDrawingCanvas.MODE_PAGE_CROP: 0,
                TemplateDrawingCanvas.MODE_PAGE_NO: 1,
                TemplateDrawingCanvas.MODE_RIGHT_PAGE_NO: 1,
                TemplateDrawingCanvas.MODE_BARCODE: 2,
                TemplateDrawingCanvas.MODE_BLUR: 2,
            }
            if mode in mode_tab_map and hasattr(self, "tab_widget"):
                self.tab_widget.setCurrentIndex(mode_tab_map[mode])
        else:
            if not any(b.isChecked() for b, _m, _r, _c in getattr(self, "_draw_tool_modes", [])):
                self._set_canvas_mode(TemplateDrawingCanvas.MODE_NONE)

    def _set_canvas_mode(self, mode: str):
        self.canvas.set_mode(mode)

    def _update_test_ocr_button_state(self):
        """Enables Test OCR only when Page Number is enabled and a Page Number ROI is annotated."""
        if not hasattr(self, "btn_test_ocr"):
            return
        has_pno = bool(hasattr(self, "chk_has_page_no") and self.chk_has_page_no.isChecked())
        if hasattr(self, "combo_ocr_system") and self.combo_ocr_system.currentData() == "off":
            has_pno = False
        has_roi = bool(
            (hasattr(self, "txt_page_no_pos") and self.txt_page_no_pos.text().strip())
            or (hasattr(self, "txt_right_page_no_pos") and self.txt_right_page_no_pos.text().strip())
            or getattr(self.canvas, "roi_page_no", None) is not None
            or getattr(self.canvas, "roi_right_page_no", None) is not None
        )
        enabled = has_pno and has_roi
        self.btn_test_ocr.setEnabled(enabled)
        self.btn_test_ocr.setToolTip(
            "Run OCR extraction on the selected Page Number Box"
            if enabled
            else "Draw or enter Page Number Box before testing OCR."
        )

    def _toggle_page_no_availability(self, checked: bool):
        self.canvas.set_has_page_number(checked)
        self.txt_page_no_pos.setEnabled(checked)
        self.rad_page_no.setEnabled(checked)
        self._update_test_ocr_button_state()
        if not checked:
            idx_off = self.combo_ocr_system.findData("off")
            if idx_off >= 0 and self.combo_ocr_system.currentIndex() != idx_off:
                self.combo_ocr_system.blockSignals(True)
                self.combo_ocr_system.setCurrentIndex(idx_off)
                self.combo_ocr_system.blockSignals(False)
        else:
            if self.combo_ocr_system.currentData() == "off":
                self.combo_ocr_system.blockSignals(True)
                self.combo_ocr_system.setCurrentIndex(0)
                self.combo_ocr_system.blockSignals(False)

        if not checked and self.canvas.current_mode == TemplateDrawingCanvas.MODE_PAGE_NO:
            self._clear_draw_tool_selection()

    def _on_ocr_system_changed(self, index: int):
        mode = self.combo_ocr_system.currentData()
        if mode == "off":
            self.chk_has_page_no.blockSignals(True)
            self.chk_has_page_no.setChecked(False)
            self.chk_has_page_no.blockSignals(False)
            self.canvas.set_has_page_number(False)
            self.txt_page_no_pos.setEnabled(False)
            self.rad_page_no.setEnabled(False)
            self.btn_test_ocr.setEnabled(False)
            if self.canvas.current_mode == TemplateDrawingCanvas.MODE_PAGE_NO:
                self._clear_draw_tool_selection()
        else:
            self.chk_has_page_no.blockSignals(True)
            self.chk_has_page_no.setChecked(True)
            self.chk_has_page_no.blockSignals(False)
            self.canvas.set_has_page_number(True)
            self.txt_page_no_pos.setEnabled(True)
            self.rad_page_no.setEnabled(True)
            self.btn_test_ocr.setEnabled(True)

    def _toggle_barcode_availability(self, checked: bool):
        self.canvas.set_has_barcode(checked)
        self.txt_barcode_pos.setEnabled(checked)
        self.rad_barcode.setEnabled(checked)
        self.btn_test_bc.setEnabled(checked)
        self.btn_test_bc.setVisible(checked)
        if not checked and hasattr(self, "rad_barcode") and self.rad_barcode.isChecked():
            self._clear_draw_tool_selection()

    def _on_total_or_skip_changed(self):
        total = self.spin_total_pages.value()
        skip = self.spin_skip_pages.value()
        # Automatically update end range suggestion
        end_val = max(1, total - skip)
        self.spin_range_end.setValue(end_val)

    def _on_pages_per_image_changed(self, index: int):
        is_two = (self.combo_pages_per_image.currentData() == 2)
        self.two_page_options_widget.setVisible(is_two)
        self.canvas.is_facing_spread = is_two
        self.canvas.update()

    def _on_txt_right_page_no_changed(self, text: str):
        if not text.strip():
            self.canvas.roi_right_page_no = None
            self.canvas.update()
            self._update_test_ocr_button_state()
            return
        roi = BarcodeReader.parse_roi(text)
        if roi:
            self.canvas.roi_right_page_no = roi
            self.canvas.update()
        self._update_test_ocr_button_state()

    def _auto_align_right_page_no(self):
        if self.canvas.roi_page_no:
            lx, ly, lw, lh = self.canvas.roi_page_no
            half_w = int(self.canvas.img_w * 0.5)
            rx = int(half_w + lx)
            ry = ly
            self.canvas.roi_right_page_no = (rx, ry, lw, lh)
            if hasattr(self, "txt_right_page_no_pos"):
                self.txt_right_page_no_pos.setText(f"{rx},{ry},{lw},{lh}")
            self.canvas.update()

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
        idx_on = self.combo_ocr_system.findData("on_scan")
        if idx_on >= 0:
            self.combo_ocr_system.setCurrentIndex(idx_on)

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

        self.lbl_feedback.setText(f"Auto-Set All Defaults for {pages}-Page Booklet: 300 DPI, 90% Quality, +0 Brightness, Skip {skip}, Range 1-{max(1, pages-skip)}.")

    def _on_full_page_blur_clicked(self):
        self.txt_blur_pos.setText("FULL")
        if self.spin_blur_pages.value() < 1:
            self.spin_blur_pages.setValue(1)

    def _on_blur_pages_changed(self, val: int):
        if val >= 1:
            existing_txt = self.txt_blur_pos.text().strip()
            if not existing_txt or existing_txt.upper() in ("NONE", "OFF"):
                self.txt_blur_pos.setText("FULL")
                self.canvas.roi_blur = (0, 0, self.canvas.img_w, self.canvas.img_h)
            else:
                self._on_txt_blur_changed(existing_txt)
            self.lbl_feedback.setText(f"Blur Page Defined as {val}: Confidential blur will cover page 1 to {val}.")
        else:
            self.canvas.roi_blur = None
            self.lbl_feedback.setText("Confidential blur disabled (0 pages).")
        self.canvas.update()


    def _init_empty_sample_pages(self):
        """Initializes sample page indicator cleanly with no preloaded mock image."""
        self.sample_page_files = []
        self.current_sample_page_idx = 0
        if hasattr(self, "canvas"):
            self.canvas.clear_image()
        if hasattr(self, "lbl_page_indicator"):
            self.lbl_page_indicator.setText("Page 0 of 0")
        if hasattr(self, "btn_prev_sample_page"):
            self.btn_prev_sample_page.setEnabled(False)
        if hasattr(self, "btn_next_sample_page"):
            self.btn_next_sample_page.setEnabled(False)
        if hasattr(self, "lbl_feedback"):
            self.lbl_feedback.setText("Tip: Click 'Live Scan' or 'Load Sample' to add a sample booklet page.")

    def _update_sample_page_display(self):
        """Refreshes the canvas with the currently selected sample page and updates the stepper."""
        if not self.sample_page_files:
            self._init_empty_sample_pages()
            return

        total = len(self.sample_page_files)
        idx = max(0, min(self.current_sample_page_idx, total - 1))
        self.current_sample_page_idx = idx

        file_path = self.sample_page_files[idx]
        success = self.canvas.load_image(file_path)
        fname = os.path.basename(file_path)

        if hasattr(self, "lbl_page_indicator"):
            self.lbl_page_indicator.setText(f"Page {idx + 1} of {total}")
        if hasattr(self, "btn_prev_sample_page"):
            self.btn_prev_sample_page.setEnabled(idx > 0)
        if hasattr(self, "btn_next_sample_page"):
            self.btn_next_sample_page.setEnabled(idx < total - 1)

        if success:
            hint = "Cover (Barcode / Mask)" if idx == 0 else "Content (Page Number)"
            self.lbl_feedback.setText(f"Page {idx + 1} of {total}: {fname} [{hint}] — Draw boxes on image")

    def _prev_sample_page(self):
        if self.current_sample_page_idx > 0:
            self.current_sample_page_idx -= 1
            self._update_sample_page_display()

    def _next_sample_page(self):
        max_idx = len(self.sample_page_files) - 1 if self.sample_page_files else -1
        if self.current_sample_page_idx < max_idx:
            self.current_sample_page_idx += 1
            self._update_sample_page_display()

    def _on_sample_page_changed(self, idx: int):
        self.current_sample_page_idx = idx
        self._update_sample_page_display()

    def _on_brightness_preset_changed(self, idx: int):
        val = self.combo_tpl_brightness_preset.currentData()
        if val is not None:
            self.spin_tpl_brightness.blockSignals(True)
            self.spin_tpl_brightness.setValue(int(val))
            self.spin_tpl_brightness.blockSignals(False)
            if hasattr(self.canvas, "set_brightness"):
                self.canvas.set_brightness(int(val))
            self.lbl_feedback.setText(f"Brightness adjusted to {int(val):+d}. Live illumination active on canvas.")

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
        self.lbl_feedback.setText(f"Brightness adjusted to {val:+d}. Live illumination active on canvas.")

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
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Select Sample Scan Image(s) - e.g. Cover Page and Content Page", "", "Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff)"
        )
        if not paths:
            return

        if len(paths) > 1:
            self.sample_page_files = [p.replace("\\", "/") for p in paths]
            self.current_sample_page_idx = 0
        else:
            path = paths[0]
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

            self.sample_page_files = siblings if siblings else [path.replace("\\", "/")]
            curr_idx = 0
            for i, s in enumerate(self.sample_page_files):
                if os.path.abspath(s) == os.path.abspath(path):
                    curr_idx = i
                    break
            self.current_sample_page_idx = curr_idx

        self._update_sample_page_display()

    def _get_main_window(self):
        """Locates the MainWindow instance to access camera stream and scanner hardware."""
        curr = self.parent()
        while curr:
            if hasattr(curr, "last_frame_raw") or hasattr(curr, "sdk_client") or hasattr(curr, "capture_frame_for_correction"):
                return curr
            if hasattr(curr, "main_window") and curr.main_window:
                return curr.main_window
            curr = curr.parent() if callable(getattr(curr, "parent", None)) else None

        for w in QApplication.topLevelWidgets():
            if hasattr(w, "last_frame_raw") or hasattr(w, "sdk_client"):
                return w
        return None

    def _on_live_scan_clicked(self):
        """Opens the live scanner capture dialog to scan a sample page directly into the template editor."""
        mw = self._get_main_window()
        dlg = TemplateLiveScanDialog(main_window=mw, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_paths = dlg.captured_file_paths
            if new_paths:
                # If previously only mock pages existed, replace with real scans
                if not self.sample_page_files:
                    self.sample_page_files = [p.replace("\\", "/") for p in new_paths]
                    self.current_sample_page_idx = 0
                else:
                    for p in new_paths:
                        norm_p = p.replace("\\", "/")
                        if norm_p not in self.sample_page_files:
                            self.sample_page_files.append(norm_p)
                    self.current_sample_page_idx = len(self.sample_page_files) - 1

                self._update_sample_page_display()
                last_fname = os.path.basename(self.sample_page_files[self.current_sample_page_idx])
                self.lbl_feedback.setText(f"✔ Live scan captured & loaded: {last_fname}! You can now draw detection boxes.")

    def _on_canvas_context_menu(self, pos: QPoint):
        """Shows a context menu with Rescan and Discard options when right-clicking a scanned preview."""
        if not self.sample_page_files or not self.canvas.pixmap or self.canvas.pixmap.isNull():
            return

        page_num = self.current_sample_page_idx + 1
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

        act_rescan = menu.addAction(f"Rescan Page {page_num}")
        act_rescan.setIcon(get_svg_icon(SVG_CAMERA, "#0f766e", 14))
        act_rescan.triggered.connect(self._rescan_current_sample_page)

        act_replace = menu.addAction("Replace from File...")
        act_replace.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 14))
        act_replace.triggered.connect(self._replace_current_sample_page_from_file)

        menu.addSeparator()

        act_discard = menu.addAction(f"Discard Page {page_num}")
        act_discard.setIcon(get_svg_icon(SVG_TRASH, "#dc2626", 14))
        act_discard.triggered.connect(self._discard_current_sample_page)

        menu.exec(self.canvas.mapToGlobal(pos))

    def _rescan_current_sample_page(self):
        """Rescans and replaces the currently previewed sample page via Live Scan."""
        if not self.sample_page_files:
            self._on_live_scan_clicked()
            return
        idx = max(0, min(self.current_sample_page_idx, len(self.sample_page_files) - 1))
        mw = self._get_main_window()
        dlg = TemplateLiveScanDialog(main_window=mw, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.captured_file_paths:
            repl = [p.replace("\\", "/") for p in dlg.captured_file_paths]
            self.sample_page_files[idx : idx + 1] = repl
            self.current_sample_page_idx = idx
            self._update_sample_page_display()
            fname = os.path.basename(self.sample_page_files[idx])
            self.lbl_feedback.setText(f"✔ Page {idx + 1} rescanned: {fname}")

    def _replace_current_sample_page_from_file(self):
        """Replaces the currently previewed sample page with an image selected from disk."""
        if not self.sample_page_files:
            self._browse_sample_image()
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Replace Sample Page {self.current_sample_page_idx + 1}",
            "",
            "Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff)",
        )
        if not path or not os.path.exists(path):
            return
        idx = max(0, min(self.current_sample_page_idx, len(self.sample_page_files) - 1))
        self.sample_page_files[idx] = path.replace("\\", "/")
        self._update_sample_page_display()
        self.lbl_feedback.setText(f"✔ Page {idx + 1} replaced with {os.path.basename(path)}")

    def _discard_current_sample_page(self):
        """Discards the currently previewed sample page from the template editor."""
        if not self.sample_page_files:
            return
        idx = max(0, min(self.current_sample_page_idx, len(self.sample_page_files) - 1))
        self.sample_page_files.pop(idx)
        self.current_sample_page_idx = min(idx, max(0, len(self.sample_page_files) - 1))
        self._update_sample_page_display()
        if self.sample_page_files:
            self.lbl_feedback.setText(f"Sample page discarded ({len(self.sample_page_files)} remaining).")
        else:
            self.lbl_feedback.setText("Sample page discarded. Click 'Live Scan' or 'Load Sample' to add a sample booklet page.")

    def _on_canvas_roi_changed(self, mode: str, roi: tuple):
        roi_str = f"{roi[0]},{roi[1]},{roi[2]},{roi[3]}"
        if mode == TemplateDrawingCanvas.MODE_PAGE_CROP:
            self.txt_crop_margin.setText(roi_str)
        elif mode == TemplateDrawingCanvas.MODE_PAGE_NO:
            self.txt_page_no_pos.setText(roi_str)
        elif mode == TemplateDrawingCanvas.MODE_RIGHT_PAGE_NO:
            self.txt_right_page_no_pos.setText(roi_str)
        elif mode == TemplateDrawingCanvas.MODE_BARCODE:
            self.txt_barcode_pos.setText(roi_str)
        elif mode == TemplateDrawingCanvas.MODE_BLUR:
            self.txt_blur_pos.setText(roi_str)
            if self.spin_blur_pages.value() < 1:
                self.spin_blur_pages.setValue(1)

    def _on_txt_crop_changed(self, text: str):
        if not text.strip():
            self.canvas.roi_page_crop = None
            self.canvas.update()
            return
        roi = BarcodeReader.parse_roi(text)
        if roi:
            self.canvas.roi_page_crop = roi
            self.canvas.update()

    def _on_txt_page_no_changed(self, text: str):
        if not text.strip():
            self.canvas.roi_page_no = None
            self.canvas.update()
            self._update_test_ocr_button_state()
            return
        roi = BarcodeReader.parse_roi(text)
        if roi:
            self.canvas.roi_page_no = roi
            self.canvas.update()
        self._update_test_ocr_button_state()

    def _on_txt_barcode_changed(self, text: str):
        if not text.strip():
            self.canvas.roi_barcode = None
            self.canvas.update()
            return
        roi = BarcodeReader.parse_roi(text)
        if roi:
            self.canvas.roi_barcode = roi
            self.canvas.update()

    def _on_txt_blur_changed(self, text: str):
        clean = text.strip().upper()
        if not clean:
            self.canvas.roi_blur = None
            self.canvas.update()
        elif clean in ("FULL", "FULL_PAGE", "ALL", "ALL_PAGE", "PAGE"):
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
        """Runs OCR on the selected Page Number area to test extraction in real-time."""
        if not self.chk_has_page_no.isChecked():
            QMessageBox.information(self, "OCR Test", "Page number is marked as not available for this template.")
            return

        if self.canvas.cv_image is None or not self.canvas.roi_page_no:
            QMessageBox.information(self, "OCR Test", "Please load an image and draw a Page Number Box first.")
            return

        x, y, w, h = self.canvas.roi_page_no
        img_h, img_w = self.canvas.cv_image.shape[:2]
        crop = self.canvas.cv_image[max(0, y):min(img_h, y+h), max(0, x):min(img_w, x+w)]

        if crop.size == 0:
            QMessageBox.warning(self, "OCR Test", "Selected Page Number Box is empty.")
            return

        try:
            self.lbl_feedback.setText("Running EasyOCR on selected box...")
            # Use PageNumberValidator for multi-pass EasyOCR & digit recognition
            ocr_res = PageNumberValidator.read_page_number_from_image(crop)
            det_page = ocr_res.get("page_number")
            raw_text = ocr_res.get("raw_text", "").strip()
            conf = ocr_res.get("confidence", 0.0)

            # Also try full OCR engine recognition as supplementary
            if not raw_text:
                full_res = self.ocr_engine.recognize_text(crop)
                raw_text = full_res.get("full_text", "").strip()

            if det_page is not None:
                msg = f"Page Number Detected: {det_page}"
                self.lbl_feedback.setText(f"EasyOCR Detected Page: {det_page}")
                QMessageBox.information(self, "Page Number EasyOCR Test Result", msg)
            elif raw_text:
                msg = f"EasyOCR Recognized Text: '{raw_text}'"
                self.lbl_feedback.setText(f"EasyOCR Text: {raw_text}")
                QMessageBox.information(self, "Page Number EasyOCR Test Result", msg)
            else:
                self.lbl_feedback.setText("No text recognized in selected Page Number Box.")
                QMessageBox.warning(self, "EasyOCR Test", "No text or digits recognized in the selected Page Number Box.\nTry drawing a slightly larger box around the page number.")
        except Exception as e:
            self.lbl_feedback.setText(f"EasyOCR Error: {e}")
            QMessageBox.warning(self, "EasyOCR Error", f"Failed to run EasyOCR: {e}")

    def _test_read_barcode(self):
        """Runs multi-engine barcode reader (PyZbar + OpenCV) on the selected Barcode box."""
        if self.canvas.cv_image is None or not self.canvas.roi_barcode:
            QMessageBox.information(self, "Barcode Test", "Please load an image and draw a Barcode Box first.")
            return

        x, y, w, h = self.canvas.roi_barcode
        img_h, img_w = self.canvas.cv_image.shape[:2]
        crop = self.canvas.cv_image[max(0, y):min(img_h, y+h), max(0, x):min(img_w, x+w)]

        if crop.size == 0:
            QMessageBox.warning(self, "Barcode Test", "Selected Barcode Box is empty.")
            return

        self.lbl_feedback.setText("Decoding barcode with multi-engine detector...")
        res = BarcodeReader.read_barcode_from_image(crop)
        if res.get("success"):
            bc_val = res.get("barcode")
            bc_type = res.get("barcode_type") or res.get("type", "Unknown")
            engine = res.get("engine", "pyzbar")
            self.lbl_feedback.setText(f"Barcode Detected: {bc_val} ({bc_type})")
            QMessageBox.information(self, "Barcode Read Test", f"Successfully Decoded Barcode:\n\nValue: {bc_val}\nType: {bc_type}\nEngine: {engine}")
        else:
            # Check full image as helpful fallback
            full_res = BarcodeReader.read_barcode_from_image(self.canvas.cv_image)
            if full_res.get("success"):
                bc_val = full_res.get("barcode")
                bc_type = full_res.get("barcode_type") or full_res.get("type", "Unknown")
                engine = full_res.get("engine", "pyzbar")
                self.lbl_feedback.setText(f"Barcode Found on Page: {bc_val} ({bc_type})")
                QMessageBox.information(
                    self,
                    "Barcode Read Test",
                    f"Barcode detected elsewhere on the image (outside current box):\n\nValue: {bc_val}\nType: {bc_type}\nEngine: {engine}\n\nPlease resize or move the Barcode Box to snap onto this barcode."
                )
            else:
                self.lbl_feedback.setText("No barcode decoded in selected box.")
                QMessageBox.warning(self, "Barcode Read Test", "No barcode detected in the selected box.\nEnsure the box surrounds the full barcode bars and margins.")

    # -------------------------------------------------------------
    # Validation & Save Template to Database
    # -------------------------------------------------------------
    def _validate_template_inputs(self, as_new: bool = False) -> bool:
        """Validates all required fields across tabs before creating/saving a template."""
        def _fail(msg: str, tab_idx: Optional[int] = None, widget: Optional[QWidget] = None) -> bool:
            if tab_idx is not None and hasattr(self, "tab_widget"):
                self.tab_widget.setCurrentIndex(tab_idx)
            if widget is not None:
                widget.setFocus()
            QMessageBox.warning(self, "Validation", msg)
            return False

        name = self.txt_tpl_name.text().strip()
        if not name:
            return _fail("Template Name is required. Please enter a template name.", 0, self.txt_tpl_name)

        existing_id = self.template_data.get("template_id")
        is_creating_new = bool(as_new or not existing_id)
        if is_creating_new and not self.sample_page_files:
            return _fail(
                "Sample Image is required when creating a template. Please click 'Live Scan' or 'Load Sample' first."
            )

        preset = self.combo_page_size.currentText().strip()
        if not preset:
            return _fail("Page Preset is required.", 0, self.combo_page_size)
        if preset == "Custom Crop" and not self.txt_crop_margin.text().strip():
            return _fail(
                "Page Boundary box is required for Custom Crop preset. Draw 'Page Boundary' on the sample image.",
                0,
                self.combo_page_size,
            )

        total_p = self.spin_total_pages.value()
        skip_p = self.spin_skip_pages.value()
        r_start = self.spin_range_start.value()
        r_end = self.spin_range_end.value()
        if total_p < 1:
            return _fail("Total Pages is required and must be at least 1.", 0, self.spin_total_pages)
        if skip_p >= total_p:
            return _fail("Skip Cover Pages must be less than Total Pages.", 0, self.spin_skip_pages)
        if r_start < 1 or r_end < 1 or r_start > r_end:
            return _fail("Valid Page Range is required (start page must be <= end page).", 0, self.spin_range_start)
        if r_end > total_p:
            return _fail(f"Page Range end ({r_end}) cannot exceed Total Pages ({total_p}).", 0, self.spin_range_end)

        if self.combo_pages_per_image.currentData() is None:
            return _fail("Capture Format is required.", 0, self.combo_pages_per_image)

        ocr_mode = self.combo_ocr_system.currentData()
        if not ocr_mode:
            return _fail("Sequence OCR Mode is required.", 1, self.combo_ocr_system)
        if self.chk_has_page_no.isChecked() and ocr_mode != "off":
            pno_txt = self.txt_page_no_pos.text().strip()
            if not pno_txt or BarcodeReader.parse_roi(pno_txt) is None:
                return _fail(
                    "Page Number Box is required. Draw 'Page Number' on the sample image or enter valid x,y,w,h coordinates.",
                    1,
                    self.txt_page_no_pos,
                )

        if self.chk_has_barcode.isChecked():
            bc_txt = self.txt_barcode_pos.text().strip()
            if not bc_txt or BarcodeReader.parse_roi(bc_txt) is None:
                return _fail(
                    "Barcode Box is required. Draw 'Barcode' on the sample image or enter valid x,y,w,h coordinates.",
                    2,
                    self.txt_barcode_pos,
                )

        blur_txt = self.txt_blur_pos.text().strip().upper()
        is_valid_blur = blur_txt in ("FULL", "FULL_PAGE", "ALL", "ALL_PAGE", "PAGE") or (
            BarcodeReader.parse_roi(blur_txt) is not None if blur_txt else False
        )
        if not blur_txt or not is_valid_blur:
            return _fail(
                "Mask Area is required. Draw 'Confidential Mask' on the sample image or click 'Full Page'.",
                2,
                self.txt_blur_pos,
            )
        if self.spin_blur_pages.value() < 1:
            return _fail("Mask Pages Count is required and must be at least 1.", 2, self.spin_blur_pages)

        if self.combo_tpl_dpi.currentData() is None:
            return _fail("Resolution (DPI) is required.", 3, self.combo_tpl_dpi)
        if self.combo_tpl_brightness_pages.currentData() == "CUSTOM" and not self.txt_tpl_brightness_pages.text().strip():
            return _fail(
                "Target Pages is required when 'Custom Pages...' is selected.",
                3,
                self.txt_tpl_brightness_pages,
            )

        return True

    def _build_summary_sections(self) -> List[Tuple[str, List[Tuple[str, str]]]]:
        """Collects human-readable configuration sections for pre-save confirmation."""
        pages_per_img = self.combo_pages_per_image.currentData() or 1
        is_two = (pages_per_img == 2)
        preset = self.combo_page_size.currentText().strip()
        crop_txt = self.txt_crop_margin.text().strip()
        preset_disp = f"{preset} (Boundary: {crop_txt})" if crop_txt else preset

        booklet_rows = [
            ("Template Name", self.txt_tpl_name.text().strip()),
            ("Sample Pages", f"{len(self.sample_page_files)} page(s) loaded" if self.sample_page_files else "None"),
            ("Page Preset", preset_disp),
            ("Total Pages", str(self.spin_total_pages.value())),
            ("Capture Format", self.combo_pages_per_image.currentText()),
            ("Skip Cover Pages", str(self.spin_skip_pages.value())),
            ("Page Range", f"{self.spin_range_start.value()} to {self.spin_range_end.value()}"),
        ]
        if is_two:
            booklet_rows.append(("Auto-Split Spread", "Yes" if self.chk_auto_split_pages.isChecked() else "No"))
            booklet_rows.append(("Inside Cover on Left", "Yes" if self.chk_first_spread_inside_cover.isChecked() else "No"))

        has_pno = self.chk_has_page_no.isChecked()
        pno_rows = [
            ("Page Number Available", "Yes" if has_pno else "No"),
            ("Sequence OCR Mode", self.combo_ocr_system.currentText()),
            ("Page Number Box", self.txt_page_no_pos.text().strip() if has_pno else "Disabled"),
        ]

        has_bc = self.chk_has_barcode.isChecked()
        bc_mask_rows = [
            ("Candidate Barcode", "Yes" if has_bc else "No"),
            ("Barcode Box", self.txt_barcode_pos.text().strip() if has_bc else "Disabled"),
            ("Mask Area", self.txt_blur_pos.text().strip()),
            ("Mask Pages Count", f"{self.spin_blur_pages.value()} page(s)"),
        ]

        b_pages_code = self.combo_tpl_brightness_pages.currentData()
        b_pages_disp = (
            f"Custom ({self.txt_tpl_brightness_pages.text().strip()})"
            if b_pages_code == "CUSTOM"
            else self.combo_tpl_brightness_pages.currentText()
        )
        quality_rows = [
            ("Resolution (DPI)", self.combo_tpl_dpi.currentText()),
            ("Brightness", f"{self.spin_tpl_brightness.value():+d}"),
            ("Target Pages", b_pages_disp),
        ]

        return [
            ("Booklet Settings", booklet_rows),
            ("Page Number & OCR", pno_rows),
            ("Barcode & Confidential Masking", bc_mask_rows),
            ("Quality & Extraction Tuning", quality_rows),
        ]

    def _confirm_save_summary(self, is_update: bool = False) -> bool:
        """Shows all configured template details for final confirmation before persisting."""
        sections = self._build_summary_sections()
        dlg = TemplateSaveSummaryDialog(sections=sections, is_update=is_update, parent=self)
        return dlg.exec() == QDialog.DialogCode.Accepted

    def _save_template(self, as_new: bool = False):
        if not self._validate_template_inputs(as_new=as_new):
            return
        name = self.txt_tpl_name.text().strip()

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

        ocr_mode = self.combo_ocr_system.currentData() or "on_scan"
        if not self.chk_has_page_no.isChecked():
            ocr_mode = "off"

        db = get_db_connection()
        template_payload = {
            "template_name": name,
            "total_pages": total_p,
            "skip_pages": skip_p,
            "page_range": page_range_str,
            "page_dimension": page_dim,
            "page_no_position": self.txt_page_no_pos.text().strip() if self.chk_has_page_no.isChecked() else "",
            "has_page_number": self.chk_has_page_no.isChecked() and (ocr_mode != "off"),
            "ocr_validation_mode": ocr_mode,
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
            "first_spread_inside_cover": self.chk_first_spread_inside_cover.isChecked() if is_two else False,
            "right_page_no_position": self.txt_right_page_no_pos.text().strip() if (is_two and hasattr(self, "txt_right_page_no_pos") and self.txt_right_page_no_pos.text().strip()) else None
        }

        existing_id = self.template_data.get("template_id")
        target_tpl_id = existing_id if (not as_new and existing_id) else None
        is_update = bool(not as_new and existing_id)

        if not self._confirm_save_summary(is_update=is_update):
            return

        # Persist loaded sample booklet images to permanent storage
        persisted_sample_files = []
        if self.sample_page_files:
            try:
                base_sample_dir = os.path.join(os.getcwd(), "data", "template_samples")
                temp_dir = os.path.join(base_sample_dir, f"tpl_{target_tpl_id}" if target_tpl_id else "tpl_draft").replace("\\", "/")
                os.makedirs(temp_dir, exist_ok=True)
                for idx, src in enumerate(self.sample_page_files):
                    if src and os.path.exists(src):
                        ext = os.path.splitext(src)[1].lower() or ".jpg"
                        dest = os.path.join(temp_dir, f"sample_p{idx+1}{ext}").replace("\\", "/")
                        if os.path.abspath(src) != os.path.abspath(dest):
                            shutil.copy2(src, dest)
                        persisted_sample_files.append(dest)
                if persisted_sample_files:
                    template_payload["sample_images"] = json.dumps(persisted_sample_files)
            except Exception as e:
                logger.warning(f"Could not persist sample images: {e}")

        if not as_new and existing_id:
            template_payload["template_id"] = existing_id

        try:
            saved_id = db.save_template(template_payload)
            self.saved_template_id = saved_id
            self.template_data["template_id"] = saved_id

            # If creating a new template (or as_new), migrate sample files to final tpl_{saved_id}
            if persisted_sample_files and (as_new or not existing_id or target_tpl_id != saved_id):
                try:
                    final_dir = os.path.join(os.getcwd(), "data", "template_samples", f"tpl_{saved_id}").replace("\\", "/")
                    os.makedirs(final_dir, exist_ok=True)
                    final_files = []
                    for idx, src in enumerate(persisted_sample_files):
                        ext = os.path.splitext(src)[1].lower() or ".jpg"
                        dest = os.path.join(final_dir, f"sample_p{idx+1}{ext}").replace("\\", "/")
                        if os.path.abspath(src) != os.path.abspath(dest):
                            shutil.copy2(src, dest)
                        final_files.append(dest)
                    if final_files:
                        template_payload["sample_images"] = json.dumps(final_files)
                        self.sample_page_files = final_files
                        db.update_template(saved_id, template_payload)
                except Exception as e:
                    logger.warning(f"Could not finalize sample images directory: {e}")

            self.template_data.update(template_payload)
            action_desc = "updated" if (not as_new and existing_id) else "created"
            QMessageBox.information(self, "Success", f"Template '{name}' {action_desc} successfully!")
            self.accept()
        except Exception as e:
            logger.exception("Failed to save template")
            QMessageBox.critical(self, "Database Error", f"Failed to save template: {e}")
