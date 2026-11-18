"""
Sequence Correction Dialog for OSM Scanner Studio.
Displays captured document scan with interactive pan/zoom and Page Number ROI close-up,
allowing operators to instantly correct OCR page number errors, discard & rescan pages,
or accept warnings on the go.
"""

import os
from typing import Optional, Tuple, Dict, Any

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QScrollArea, QFrame, QSplitter, QWidget,
    QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QMessageBox, QSizePolicy, QCheckBox
)
from PyQt6.QtCore import Qt, QPointF, QRectF, QSize, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap, QPainter, QColor, QPen, QFont, QBrush

from services.page_number_validator import PageNumberValidator
from services.barcode_reader import BarcodeReader


class InteractiveImageCanvas(QGraphicsView):
    """
    High-performance, GPU-accelerated interactive document image viewer.
    Supports smooth zoom (wheel or buttons), pan (mouse drag), and ROI highlighting.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setStyleSheet("background-color: #0b0f19; border: 1px solid #1e293b; border-radius: 6px;")

        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._current_zoom = 1.0
        self._roi_rect = None

    def set_image(self, pixmap: QPixmap, roi: Optional[Tuple[int, int, int, int]] = None, dual_rois: Optional[Tuple[Any, Any]] = None):
        """Loads document image and draws optional highlight around Page Number ROI(s)."""
        self.scene.clear()
        self._current_zoom = 1.0
        self.resetTransform()

        if pixmap and not pixmap.isNull():
            self._pixmap_item = self.scene.addPixmap(pixmap)
            self.scene.setSceneRect(QRectF(pixmap.rect()))
            pw, ph = pixmap.width(), pixmap.height()

            # If dual ROIs (spread) provided, draw both plus a center split spine
            if dual_rois:
                left_roi, right_roi = dual_rois
                # Center divider line
                mid_x = pw // 2
                spine_pen = QPen(QColor("#f59e0b"), 2, Qt.PenStyle.DashLine)
                self.scene.addLine(mid_x, 0, mid_x, ph, spine_pen)
                lbl_spine = self.scene.addText("✂ Center Split / Spine", QFont("Segoe UI", 11, QFont.Weight.Bold))
                lbl_spine.setDefaultTextColor(QColor("#f59e0b"))
                lbl_spine.setPos(mid_x + 8, 20)

                if left_roi:
                    lx, ly, lw, lh = left_roi
                    self.scene.addRect(
                        QRectF(float(lx), float(ly), float(lw), float(lh)),
                        QPen(QColor("#38bdf8"), 3, Qt.PenStyle.DashLine),
                        QBrush(QColor(56, 189, 248, 35))
                    )
                    l_lbl = self.scene.addText("[Left Page ROI]", QFont("Segoe UI", 11, QFont.Weight.Bold))
                    l_lbl.setDefaultTextColor(QColor("#38bdf8"))
                    l_lbl.setPos(float(lx), max(0.0, float(ly) - 24.0))

                if right_roi:
                    rx, ry, rw, rh = right_roi
                    self.scene.addRect(
                        QRectF(float(rx), float(ry), float(rw), float(rh)),
                        QPen(QColor("#34d399"), 3, Qt.PenStyle.DashLine),
                        QBrush(QColor(52, 211, 153, 35))
                    )
                    r_lbl = self.scene.addText("[Right Page ROI]", QFont("Segoe UI", 11, QFont.Weight.Bold))
                    r_lbl.setDefaultTextColor(QColor("#34d399"))
                    r_lbl.setPos(float(rx), max(0.0, float(ry) - 24.0))

            elif roi:
                rx, ry, rw, rh = roi
                self._roi_rect = self.scene.addRect(
                    QRectF(float(rx), float(ry), float(rw), float(rh)),
                    QPen(QColor("#0284c7"), 4, Qt.PenStyle.DashLine),
                    QBrush(QColor(2, 132, 199, 40))
                )
                label = self.scene.addText("[Page Number ROI]", QFont("Segoe UI", 12, QFont.Weight.Bold))
                label.setDefaultTextColor(QColor("#38bdf8"))
                label.setPos(float(rx), max(0.0, float(ry) - 28.0))

            self.fit_in_view()
        else:
            self._pixmap_item = None
            text = self.scene.addText("No Image Available", QFont("Segoe UI", 14))
            text.setDefaultTextColor(QColor("#64748b"))

    def fit_in_view(self):
        """Fits entire document within viewport maintaining aspect ratio."""
        if self._pixmap_item:
            self.resetTransform()
            self.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            self._current_zoom = 1.0

    def zoom_in(self):
        self.scale(1.25, 1.25)
        self._current_zoom *= 1.25

    def zoom_out(self):
        self.scale(0.8, 0.8)
        self._current_zoom *= 0.8

    def zoom_actual(self):
        self.resetTransform()
        self._current_zoom = 1.0

    def wheelEvent(self, event):
        """Smooth zooming via mouse wheel."""
        if event.angleDelta().y() > 0:
            self.zoom_in()
        else:
            self.zoom_out()


class SequenceCorrectionDialog(QDialog):
    """
    Modal correction popup displayed automatically when a sequence error occurs during scanning.
    Provides:
    1. Full high-res document view with zoom/pan and Page Number ROI highlight.
    2. Close-up cropped preview of the Page Number area.
    3. Error diagnosis summary (Expected vs Detected vs OCR text).
    4. Action A: Manual page number correction input.
    5. Action B: Discard and rescan page button.
    6. Action C: Ignore and accept scan as-is.
    """
    def __init__(
        self,
        image_path: str,
        scan_idx: int,
        total_exp: int,
        expected_page: Optional[int],
        detected_page: Optional[int],
        raw_text: str = "",
        confidence: float = 0.0,
        status: str = "",
        seq_error_type: str = "ERROR",
        page_no_roi: Optional[str] = None,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.image_path = image_path
        self.scan_idx = scan_idx
        self.total_exp = total_exp
        self.expected_page = expected_page
        self.detected_page = detected_page
        self.raw_text = raw_text or ""
        self.confidence = confidence
        self.status_msg = status or "Sequence Validation Error"
        self.seq_error_type = seq_error_type or "ERROR"
        self.page_no_roi_str = page_no_roi

        # Parse parsed ROI tuple (x, y, w, h)
        self.parsed_roi = BarcodeReader.parse_roi(page_no_roi) if page_no_roi else None

        # Check if spread image (landscape facing pages where width > 1.15 * height)
        self.is_spread = False
        self.img_w = 0
        self.img_h = 0
        if self.image_path and os.path.exists(self.image_path):
            try:
                pix_probe = QPixmap(self.image_path)
                if not pix_probe.isNull():
                    self.img_w = pix_probe.width()
                    self.img_h = pix_probe.height()
                    self.is_spread = (self.img_w > 1.15 * self.img_h)
            except Exception:
                pass

        # Estimate initial Left and Right page numbers for spread
        if detected_page is not None:
            if detected_page % 2 == 1:
                self.default_right_page = detected_page
                self.default_left_page = max(1, detected_page - 1)
            else:
                self.default_left_page = detected_page
                self.default_right_page = detected_page + 1
        elif expected_page is not None:
            if expected_page % 2 == 0:
                self.default_left_page = expected_page
                self.default_right_page = expected_page + 1
            else:
                self.default_left_page = max(1, expected_page - 1)
                self.default_right_page = expected_page
        else:
            self.default_left_page = 2
            self.default_right_page = 3

        # Dialog output results
        self.result_action = "IGNORE"  # "CORRECT", "SPLIT", "CORRECT_SPREAD", "RESCAN", "IGNORE"
        self.corrected_page_number = expected_page or detected_page or 1
        self.split_left_page = self.default_left_page
        self.split_right_page = self.default_right_page

        self.setWindowTitle(f"⚠️ Page Sequence Alert — Scan #{self.scan_idx} of {self.total_exp}")
        self.setMinimumSize(1020, 720)
        self.resize(1160, 780)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint)

        self._setup_ui()
        self._load_document_image()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(10)
        self.setStyleSheet("""
            QDialog {
                background-color: #0f172a;
                color: #f8fafc;
            }
            QLabel {
                color: #f8fafc;
            }
        """)

        # -------------------------------------------------------------
        # TOP ALERT BANNER
        # -------------------------------------------------------------
        banner_frame = QFrame()
        banner_frame.setStyleSheet("""
            QFrame {
                background-color: #1e1b4b;
                border: 1px solid #dc2626;
                border-left: 6px solid #ef4444;
                border-radius: 6px;
                padding: 4px;
            }
        """)
        banner_layout = QHBoxLayout(banner_frame)
        banner_layout.setContentsMargins(12, 8, 12, 8)
        banner_layout.setSpacing(12)

        lbl_icon = QLabel("⚠️")
        lbl_icon.setStyleSheet("font-size: 28px;")
        banner_layout.addWidget(lbl_icon)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)

        type_badge = f"<span style='background-color: #991b1b; color: #fecaca; font-weight: bold; padding: 2px 8px; border-radius: 4px; font-size: 11px;'>{self.seq_error_type}</span>"
        spread_badge = " &nbsp; <span style='background-color: #312e81; color: #a5b4fc; font-weight: bold; padding: 2px 8px; border-radius: 4px; font-size: 11px;'>📖 Two-Page Spread</span>" if self.is_spread else ""
        title_lbl = QLabel(f"<b>Sequence Validation Alert — Scan #{self.scan_idx} of {self.total_exp}</b> &nbsp; {type_badge}{spread_badge}")
        title_lbl.setStyleSheet("font-size: 15px; color: #f8fafc;")

        desc_lbl = QLabel(f"<b>{self.status_msg}</b>")
        desc_lbl.setStyleSheet("font-size: 13px; color: #fca5a5;")
        desc_lbl.setWordWrap(True)

        exp_str = f"Page {self.expected_page}" if self.expected_page is not None else "Unknown"
        det_str = f"Page {self.detected_page}" if self.detected_page is not None else "Undetected"
        conf_str = f" (Confidence: {int(self.confidence * 100)}%)" if self.confidence > 0 else ""
        raw_str = f" &nbsp;•&nbsp; OCR Text: '<b>{self.raw_text}</b>'{conf_str}" if self.raw_text else ""
        detail_lbl = QLabel(f"<span style='color: #94a3b8;'>Expected:</span> <b>{exp_str}</b> &nbsp;•&nbsp; <span style='color: #94a3b8;'>OCR Detected:</span> <b>{det_str}</b>{raw_str}")
        detail_lbl.setStyleSheet("font-size: 12px; color: #e2e8f0;")

        text_layout.addWidget(title_lbl)
        text_layout.addWidget(desc_lbl)
        text_layout.addWidget(detail_lbl)
        banner_layout.addLayout(text_layout, 1)

        main_layout.addWidget(banner_frame)

        # -------------------------------------------------------------
        # BODY SPLITTER: Image Viewer (Left) + Correction Tools (Right)
        # -------------------------------------------------------------
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # LEFT PANE: Document Image with Toolbar
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        lbl_view_title = QLabel("📄 <b>Scanned Page View</b>")
        lbl_view_title.setStyleSheet("font-size: 12px; color: #94a3b8;")
        toolbar.addWidget(lbl_view_title)
        toolbar.addStretch()

        btn_fit = QPushButton("↔ Fit Page")
        btn_fit.setStyleSheet("background-color: #1e293b; color: #e2e8f0; padding: 4px 10px; border-radius: 4px; border: 1px solid #334155; font-size: 11px;")
        btn_fit.clicked.connect(lambda: self.canvas.fit_in_view())
        toolbar.addWidget(btn_fit)

        btn_in = QPushButton("🔍 Zoom In")
        btn_in.setStyleSheet("background-color: #1e293b; color: #e2e8f0; padding: 4px 10px; border-radius: 4px; border: 1px solid #334155; font-size: 11px;")
        btn_in.clicked.connect(lambda: self.canvas.zoom_in())
        toolbar.addWidget(btn_in)

        btn_out = QPushButton("🔍 Zoom Out")
        btn_out.setStyleSheet("background-color: #1e293b; color: #e2e8f0; padding: 4px 10px; border-radius: 4px; border: 1px solid #334155; font-size: 11px;")
        btn_out.clicked.connect(lambda: self.canvas.zoom_out())
        toolbar.addWidget(btn_out)

        btn_act = QPushButton("1:1 Actual")
        btn_act.setStyleSheet("background-color: #1e293b; color: #e2e8f0; padding: 4px 10px; border-radius: 4px; border: 1px solid #334155; font-size: 11px;")
        btn_act.clicked.connect(lambda: self.canvas.zoom_actual())
        toolbar.addWidget(btn_act)

        left_layout.addLayout(toolbar)

        self.canvas = InteractiveImageCanvas()
        left_layout.addWidget(self.canvas, 1)

        splitter.addWidget(left_widget)

        # RIGHT PANE: Correction Controls Panel
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFixedWidth(380)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_scroll.setStyleSheet("background-color: #131c2e; border: 1px solid #1e293b; border-radius: 6px;")

        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(14, 14, 14, 14)
        right_layout.setSpacing(14)

        # Card 1: Page Number ROI Zoom Preview
        crop_box = QFrame()
        crop_box.setStyleSheet("background-color: #0b0f19; border: 1px solid #334155; border-radius: 6px; padding: 8px;")
        crop_layout = QVBoxLayout(crop_box)
        crop_layout.setContentsMargins(6, 6, 6, 6)
        crop_layout.setSpacing(6)

        lbl_crop_hdr = QLabel("🔍 <b>Page Number ROI Close-up:</b>")
        lbl_crop_hdr.setStyleSheet("font-size: 11px; color: #38bdf8;")
        crop_layout.addWidget(lbl_crop_hdr)

        # Single Preview
        self.lbl_crop_preview = QLabel("Loading close-up...")
        self.lbl_crop_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_crop_preview.setMinimumHeight(110)
        self.lbl_crop_preview.setStyleSheet("background-color: #020617; border: 1px dashed #0284c7; border-radius: 4px;")
        crop_layout.addWidget(self.lbl_crop_preview)

        # Dual Spread Previews (Left & Right)
        self.spread_crops_container = QWidget()
        spread_crops_layout = QHBoxLayout(self.spread_crops_container)
        spread_crops_layout.setContentsMargins(0, 0, 0, 0)
        spread_crops_layout.setSpacing(8)

        # Left crop box
        l_crop_col = QVBoxLayout()
        lbl_l_tag = QLabel("⬅ <b>Left Page # ROI:</b>")
        lbl_l_tag.setStyleSheet("font-size: 10px; color: #38bdf8;")
        l_crop_col.addWidget(lbl_l_tag)
        self.lbl_crop_left = QLabel("Left ROI")
        self.lbl_crop_left.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_crop_left.setMinimumHeight(95)
        self.lbl_crop_left.setStyleSheet("background-color: #020617; border: 1px dashed #38bdf8; border-radius: 4px;")
        l_crop_col.addWidget(self.lbl_crop_left)

        l_nudge_row = QHBoxLayout()
        l_nudge_row.setSpacing(4)
        btn_l_left = QPushButton("◀ Shift")
        btn_l_left.setToolTip("Shift Left Page ROI Left")
        btn_l_left.setStyleSheet("background-color: #1e293b; color: #94a3b8; border: 1px solid #334155; font-size: 11px; padding: 2px 6px; border-radius: 3px;")
        btn_l_left.clicked.connect(lambda: self.nudge_left_roi(-25))
        btn_l_right = QPushButton("Shift ▶")
        btn_l_right.setToolTip("Shift Left Page ROI Right")
        btn_l_right.setStyleSheet("background-color: #1e293b; color: #94a3b8; border: 1px solid #334155; font-size: 11px; padding: 2px 6px; border-radius: 3px;")
        btn_l_right.clicked.connect(lambda: self.nudge_left_roi(25))
        l_nudge_row.addWidget(btn_l_left)
        l_nudge_row.addWidget(btn_l_right)
        l_crop_col.addLayout(l_nudge_row)

        spread_crops_layout.addLayout(l_crop_col)

        # Right crop box
        r_crop_col = QVBoxLayout()
        lbl_r_tag = QLabel("➡ <b>Right Page # ROI:</b>")
        lbl_r_tag.setStyleSheet("font-size: 10px; color: #34d399;")
        r_crop_col.addWidget(lbl_r_tag)
        self.lbl_crop_right = QLabel("Right ROI")
        self.lbl_crop_right.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_crop_right.setMinimumHeight(95)
        self.lbl_crop_right.setStyleSheet("background-color: #020617; border: 1px dashed #34d399; border-radius: 4px;")
        r_crop_col.addWidget(self.lbl_crop_right)

        r_nudge_row = QHBoxLayout()
        r_nudge_row.setSpacing(4)
        btn_r_left = QPushButton("◀ Shift")
        btn_r_left.setToolTip("Shift Right Page ROI Left towards center")
        btn_r_left.setStyleSheet("background-color: #1e293b; color: #34d399; border: 1px solid #059669; font-size: 11px; padding: 2px 6px; border-radius: 3px; font-weight: bold;")
        btn_r_left.clicked.connect(lambda: self.nudge_right_roi(-25))
        btn_r_right = QPushButton("Shift ▶")
        btn_r_right.setToolTip("Shift Right Page ROI Right towards edge")
        btn_r_right.setStyleSheet("background-color: #1e293b; color: #34d399; border: 1px solid #059669; font-size: 11px; padding: 2px 6px; border-radius: 3px; font-weight: bold;")
        btn_r_right.clicked.connect(lambda: self.nudge_right_roi(25))
        r_nudge_row.addWidget(btn_r_left)
        r_nudge_row.addWidget(btn_r_right)
        r_crop_col.addLayout(r_nudge_row)

        spread_crops_layout.addLayout(r_crop_col)

        crop_layout.addWidget(self.spread_crops_container)
        self.spread_crops_container.setVisible(self.is_spread)
        self.lbl_crop_preview.setVisible(not self.is_spread)

        right_layout.addWidget(crop_box)

        # Card 2: Manual Correction Action
        correct_card = QFrame()
        correct_card.setStyleSheet("background-color: #0b0f19; border: 1px solid #059669; border-radius: 6px; padding: 10px;")
        correct_layout = QVBoxLayout(correct_card)
        correct_layout.setContentsMargins(8, 8, 8, 8)
        correct_layout.setSpacing(8)

        lbl_corr_title = QLabel("✏ <b>Page Correction & Verification:</b>")
        lbl_corr_title.setStyleSheet("font-size: 13px; color: #34d399; font-weight: bold;")
        correct_layout.addWidget(lbl_corr_title)

        # Spread Mode Checkbox Toggle
        self.chk_spread_mode = QCheckBox("📖 Facing Spread (Two Pages in this Image)")
        self.chk_spread_mode.setChecked(self.is_spread)
        self.chk_spread_mode.setStyleSheet("font-size: 11px; font-weight: 600; color: #a5b4fc;")
        self.chk_spread_mode.toggled.connect(self._on_spread_mode_toggled)
        correct_layout.addWidget(self.chk_spread_mode)

        # --- A) Single Page Controls Container ---
        self.single_page_container = QWidget()
        single_layout = QVBoxLayout(self.single_page_container)
        single_layout.setContentsMargins(0, 0, 0, 0)
        single_layout.setSpacing(6)

        lbl_single_hint = QLabel("Verify the printed page number from the image and confirm:")
        lbl_single_hint.setStyleSheet("font-size: 11px; color: #94a3b8;")
        lbl_single_hint.setWordWrap(True)
        single_layout.addWidget(lbl_single_hint)

        spin_row = QHBoxLayout()
        spin_row.setSpacing(8)
        lbl_page_prefix = QLabel("Actual Page #:")
        lbl_page_prefix.setStyleSheet("font-size: 13px; font-weight: 600; color: #f8fafc;")
        self.spin_page_number = QSpinBox()
        self.spin_page_number.setRange(1, 500)
        default_val = self.expected_page if self.expected_page is not None else (self.detected_page or 1)
        self.spin_page_number.setValue(default_val)
        self.spin_page_number.setMinimumHeight(38)
        self.spin_page_number.setStyleSheet("""
            QSpinBox {
                background-color: #1e293b;
                color: #f8fafc;
                font-size: 16px;
                font-weight: bold;
                border: 2px solid #10b981;
                border-radius: 6px;
                padding: 4px 8px;
            }
        """)
        spin_row.addWidget(lbl_page_prefix)
        spin_row.addWidget(self.spin_page_number, 1)
        single_layout.addLayout(spin_row)

        self.btn_apply_correction = QPushButton("✔ Confirm & Correct Page")
        self.btn_apply_correction.setMinimumHeight(40)
        self.btn_apply_correction.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_correction.setStyleSheet("""
            QPushButton {
                background-color: #059669;
                color: white;
                font-size: 13px;
                font-weight: bold;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #10b981;
            }
        """)
        self.btn_apply_correction.clicked.connect(self._on_apply_correction)
        single_layout.addWidget(self.btn_apply_correction)

        correct_layout.addWidget(self.single_page_container)

        # --- B) Facing Spread (Dual Page) Controls Container ---
        self.spread_page_container = QWidget()
        spread_layout = QVBoxLayout(self.spread_page_container)
        spread_layout.setContentsMargins(0, 0, 0, 0)
        spread_layout.setSpacing(8)

        lbl_spread_hint = QLabel("This image contains two facing pages. Verify Left & Right page numbers:")
        lbl_spread_hint.setStyleSheet("font-size: 11px; color: #94a3b8;")
        lbl_spread_hint.setWordWrap(True)
        spread_layout.addWidget(lbl_spread_hint)

        dual_spin_row = QHBoxLayout()
        dual_spin_row.setSpacing(10)

        # Left Spinbox
        l_spin_box = QVBoxLayout()
        l_spin_box.setSpacing(2)
        lbl_l_spin = QLabel("⬅ Left Page #:")
        lbl_l_spin.setStyleSheet("font-size: 12px; font-weight: 600; color: #38bdf8;")
        self.spin_left_page = QSpinBox()
        self.spin_left_page.setRange(0, 500)
        self.spin_left_page.setValue(self.default_left_page)
        self.spin_left_page.setMinimumHeight(38)
        self.spin_left_page.setStyleSheet("""
            QSpinBox {
                background-color: #1e293b;
                color: #38bdf8;
                font-size: 15px;
                font-weight: bold;
                border: 2px solid #0284c7;
                border-radius: 6px;
                padding: 4px;
            }
        """)
        self.spin_left_page.valueChanged.connect(self._on_left_page_changed)
        l_spin_box.addWidget(lbl_l_spin)
        l_spin_box.addWidget(self.spin_left_page)
        dual_spin_row.addLayout(l_spin_box, 1)

        # Right Spinbox
        r_spin_box = QVBoxLayout()
        r_spin_box.setSpacing(2)
        lbl_r_spin = QLabel("➡ Right Page #:")
        lbl_r_spin.setStyleSheet("font-size: 12px; font-weight: 600; color: #34d399;")
        self.spin_right_page = QSpinBox()
        self.spin_right_page.setRange(1, 500)
        self.spin_right_page.setValue(self.default_right_page)
        self.spin_right_page.setMinimumHeight(38)
        self.spin_right_page.setStyleSheet("""
            QSpinBox {
                background-color: #1e293b;
                color: #34d399;
                font-size: 15px;
                font-weight: bold;
                border: 2px solid #059669;
                border-radius: 6px;
                padding: 4px;
            }
        """)
        self.spin_right_page.valueChanged.connect(self._update_split_button_labels)
        r_spin_box.addWidget(lbl_r_spin)
        r_spin_box.addWidget(self.spin_right_page)
        dual_spin_row.addLayout(r_spin_box, 1)

        spread_layout.addLayout(dual_spin_row)

        # Checkbox: Left page is inside cover (Instructions / No Page Number)
        self.chk_left_is_cover = QCheckBox("📄 Left Page is Inside Cover (No Page # / Notice)")
        self.chk_left_is_cover.setStyleSheet("font-size: 11px; font-weight: 600; color: #f59e0b;")
        is_first_spread = (self.expected_page == 1 or self.detected_page == 1 or self.scan_idx <= 2)
        self.chk_left_is_cover.setChecked(is_first_spread and self.is_spread)
        self.chk_left_is_cover.toggled.connect(self._on_left_is_cover_toggled)
        spread_layout.addWidget(self.chk_left_is_cover)
        if self.chk_left_is_cover.isChecked():
            self.spin_left_page.setEnabled(False)

        # Button 1: Split into 2 Pages & Apply (Recommended)
        self.btn_split_pages = QPushButton(f"✂ Split into 2 Pages (Page {self.default_left_page} & {self.default_right_page})")
        self.btn_split_pages.setMinimumHeight(42)
        self.btn_split_pages.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_split_pages.setToolTip("Splits image down the middle into 2 separate booklet pages (Left & Right) and updates PDF")
        self.btn_split_pages.setStyleSheet("""
            QPushButton {
                background-color: #4f46e5;
                color: white;
                font-size: 12px;
                font-weight: bold;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #6366f1;
            }
        """)
        self.btn_split_pages.clicked.connect(self._on_split_pages)
        spread_layout.addWidget(self.btn_split_pages)

        # Button 2: Keep as Spread & Apply
        self.btn_spread_apply = QPushButton(f"✔ Keep as Spread (Pages {self.default_left_page} & {self.default_right_page})")
        self.btn_spread_apply.setMinimumHeight(34)
        self.btn_spread_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_spread_apply.setToolTip("Keeps this image as a single 2-page spread and advances booklet sequence by 2")
        self.btn_spread_apply.setStyleSheet("""
            QPushButton {
                background-color: #0d9488;
                color: white;
                font-size: 11px;
                font-weight: 600;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #14b8a6;
            }
        """)
        self.btn_spread_apply.clicked.connect(self._on_apply_spread)
        spread_layout.addWidget(self.btn_spread_apply)

        correct_layout.addWidget(self.spread_page_container)
        self.single_page_container.setVisible(not self.is_spread)
        self.spread_page_container.setVisible(self.is_spread)

        right_layout.addWidget(correct_card)

        # Card 3: Alternative Actions (Rescan or Keep)
        alt_card = QFrame()
        alt_card.setStyleSheet("background-color: #0b0f19; border: 1px solid #334155; border-radius: 6px; padding: 10px;")
        alt_layout = QVBoxLayout(alt_card)
        alt_layout.setContentsMargins(8, 8, 8, 8)
        alt_layout.setSpacing(8)

        lbl_alt_title = QLabel("⚙ <b>Other Actions:</b>")
        lbl_alt_title.setStyleSheet("font-size: 12px; color: #cbd5e1; font-weight: 600;")
        alt_layout.addWidget(lbl_alt_title)

        self.btn_rescan = QPushButton("🔄 Discard & Rescan This Page")
        self.btn_rescan.setMinimumHeight(36)
        self.btn_rescan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rescan.setToolTip("Removes this scan and prompts you to place the correct page on the scanner")
        self.btn_rescan.setStyleSheet("""
            QPushButton {
                background-color: #b45309;
                color: white;
                font-size: 12px;
                font-weight: bold;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #d97706;
            }
        """)
        self.btn_rescan.clicked.connect(self._on_rescan_page)
        alt_layout.addWidget(self.btn_rescan)

        self.btn_ignore = QPushButton("⏩ Keep As-Is (Accept Warning)")
        self.btn_ignore.setMinimumHeight(34)
        self.btn_ignore.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ignore.setToolTip("Keeps this scan in the PDF without correcting sequence")
        self.btn_ignore.setStyleSheet("""
            QPushButton {
                background-color: #334155;
                color: #e2e8f0;
                font-size: 11px;
                font-weight: 600;
                border-radius: 6px;
                border: 1px solid #475569;
            }
            QPushButton:hover {
                background-color: #475569;
            }
        """)
        self.btn_ignore.clicked.connect(self._on_ignore_warning)
        alt_layout.addWidget(self.btn_ignore)

        right_layout.addWidget(alt_card)
        right_layout.addStretch()

        right_scroll.setWidget(right_container)
        splitter.addWidget(right_scroll)

        splitter.setStretchFactor(0, 7)
        splitter.setStretchFactor(1, 3)

        main_layout.addWidget(splitter, 1)

    def _on_spread_mode_toggled(self, checked: bool):
        """Switches UI between single page correction and dual-page spread correction."""
        self.is_spread = checked
        self.single_page_container.setVisible(not checked)
        self.spread_page_container.setVisible(checked)
        self.spread_crops_container.setVisible(checked)
        self.lbl_crop_preview.setVisible(not checked)
        self._load_document_image()

    def _on_left_page_changed(self, val: int):
        """Couples left page number with right page (default consecutive odd page)."""
        self.spin_right_page.blockSignals(True)
        self.spin_right_page.setValue(val + 1)
        self.spin_right_page.blockSignals(False)
        self._update_split_button_labels()

    def _on_left_is_cover_toggled(self, checked: bool):
        """Toggles Left Page between Inside Cover (Page 0 / No Page Number) and numbered page."""
        if checked:
            self.spin_left_page.setEnabled(False)
            self.spin_right_page.setValue(1)
        else:
            self.spin_left_page.setEnabled(True)
            if self.spin_left_page.value() == 0:
                self.spin_left_page.setValue(2)
        self._update_split_button_labels()

    def _update_split_button_labels(self):
        """Dynamically updates button labels with current spinbox page numbers."""
        if hasattr(self, "chk_left_is_cover") and self.chk_left_is_cover.isChecked():
            rp = self.spin_right_page.value()
            self.btn_split_pages.setText(f"✂ Split into Inside Cover + Page {rp}")
            self.btn_spread_apply.setText(f"✔ Keep as Spread (Inside Cover + Page {rp})")
        else:
            lp = self.spin_left_page.value()
            rp = self.spin_right_page.value()
            self.btn_split_pages.setText(f"✂ Split into 2 Pages (Page {lp} & {rp})")
            self.btn_spread_apply.setText(f"✔ Keep as Spread (Pages {lp} & {rp})")

    def _load_document_image(self):
        """Loads full document image and generates Page Number ROI close-up(s)."""
        if not self.image_path or not os.path.exists(self.image_path):
            self.lbl_crop_preview.setText("Image file not found")
            return

        pix = QPixmap(self.image_path)
        if pix.isNull():
            self.lbl_crop_preview.setText("Cannot decode image")
            return

        pw, ph = pix.width(), pix.height()
        self._current_pixmap = pix

        # Canvas reference dimensions for scaling
        tpl_w, tpl_h = 2193.0, 2922.0
        if self.parsed_roi:
            rx, ry, rw, rh = self.parsed_roi
            rel_cx = (rx + rw / 2.0) / tpl_w
            rel_cy = (ry + rh / 2.0) / tpl_h
            rel_w = max(rw / tpl_w, 0.16)
            rel_h = max(rh / tpl_h, 0.10)
        else:
            rel_cx, rel_cy = 0.50, 0.90
            rel_w, rel_h = 0.26, 0.14

        if self.is_spread:
            # Dual ROIs: Left page and Right page
            half_w = pw * 0.5
            lw = int(half_w * rel_w * 1.35)
            lh = int(ph * rel_h * 1.30)
            lx = max(0, min(int(half_w * rel_cx - lw / 2.0), int(half_w - lw)))
            ly = max(0, min(int(ph * rel_cy - lh / 2.0), int(ph - lh)))

            # Right Page ROI width: generous to avoid clipping
            rw = int(half_w * rel_w * 1.50)
            rh = lh

            # Determine right page center:
            # In a standard facing spread:
            # If left page number is centered on left page (rel_cx ~ 0.35 to 0.65):
            # The right page number is centered on right page (around 0.72 - 0.75 of pw).
            if 0.30 <= rel_cx <= 0.70:
                cx_r = int(half_w + half_w * 0.46)
            else:
                cx_r = int(half_w + half_w * rel_cx)

            rx = max(int(half_w), min(cx_r - rw // 2, pw - rw))
            ry = ly

            # Intelligent contour snapping: detect printed page number box / digit in bottom margin of right half
            if cv2 is not None and os.path.exists(self.image_path):
                try:
                    cv_img = cv2.imdecode(np.fromfile(self.image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
                    if cv_img is not None:
                        h_cv, w_cv = cv_img.shape[:2]
                        strip_y = int(h_cv * 0.68)
                        strip_x = int(w_cv * 0.50)
                        r_strip = cv_img[strip_y:h_cv - 5, strip_x:w_cv - 5]
                        r_gray = cv2.cvtColor(r_strip, cv2.COLOR_BGR2GRAY)
                        th_r = cv2.adaptiveThreshold(r_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 3)
                        cnts_r, _ = cv2.findContours(th_r, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

                        best_c = None
                        best_dist = 999999
                        for c in cnts_r:
                            bx, by, bw, bh = cv2.boundingRect(c)
                            if 8 < bw < int(w_cv * 0.15) and 6 < bh < int(h_cv * 0.10):
                                dist = r_strip.shape[0] - (by + bh)
                                if 5 < dist < best_dist:
                                    best_dist = dist
                                    best_c = (strip_x + bx, strip_y + by, bw, bh)

                        if best_c:
                            target_cx = int((best_c[0] + best_c[2] // 2) * (pw / float(w_cv)))
                            target_cy = int((best_c[1] + best_c[3] // 2) * (ph / float(h_cv)))
                            rw = max(rw, int(pw * 0.16))
                            rx = max(int(half_w), min(target_cx - rw // 2, pw - rw))
                            ry = max(0, min(target_cy - rh // 2, ph - rh))
                except Exception:
                    pass

            self._left_roi = (lx, ly, lw, lh)
            self._right_roi = (rx, ry, rw, rh)
            self._single_roi = None
            self._refresh_rois()
        else:
            cw = int(pw * rel_w * 1.25)
            ch = int(ph * rel_h * 1.25)
            cx = max(0, min(int(pw * rel_cx - cw / 2.0), int(pw - cw)))
            cy = max(0, min(int(ph * rel_cy - ch / 2.0), int(ph - ch)))
            self._single_roi = (cx, cy, cw, ch)
            self._left_roi = None
            self._right_roi = None
            self._refresh_rois()

    def _refresh_rois(self):
        """Redraws canvas highlight and crop preview windows with current ROIs."""
        if not hasattr(self, "_current_pixmap") or not self._current_pixmap or self._current_pixmap.isNull():
            return
        if self.is_spread and self._left_roi and self._right_roi:
            self.canvas.set_image(self._current_pixmap, dual_rois=(self._left_roi, self._right_roi))
            self._generate_dual_roi_crops(self._current_pixmap, self._left_roi, self._right_roi)
        elif self._single_roi:
            self.canvas.set_image(self._current_pixmap, roi=self._single_roi)
            self._generate_roi_crop(self._current_pixmap, self._single_roi)

    def nudge_right_roi(self, delta_x: int):
        """Interactive operator nudge: shifts the Right Page Number ROI horizontally."""
        if not self._right_roi:
            return
        rx, ry, rw, rh = self._right_roi
        pw = self._current_pixmap.width() if hasattr(self, "_current_pixmap") and self._current_pixmap else 2000
        rx = max(0, min(rx + delta_x, pw - rw))
        self._right_roi = (rx, ry, rw, rh)
        self._refresh_rois()

    def nudge_left_roi(self, delta_x: int):
        """Interactive operator nudge: shifts the Left Page Number ROI horizontally."""
        if not self._left_roi:
            return
        lx, ly, lw, lh = self._left_roi
        pw = self._current_pixmap.width() if hasattr(self, "_current_pixmap") and self._current_pixmap else 2000
        lx = max(0, min(lx + delta_x, pw - lw))
        self._left_roi = (lx, ly, lw, lh)
        self._refresh_rois()

    def _generate_dual_roi_crops(self, full_pixmap: QPixmap, left_roi: Tuple, right_roi: Tuple):
        """Extracts and scales both Left and Right Page Number ROI crops for visual comparison."""
        pw, ph = full_pixmap.width(), full_pixmap.height()
        lx, ly, lw, lh = left_roi
        rx, ry, rw, rh = right_roi

        crop_l = full_pixmap.copy(max(0, lx), max(0, ly), min(lw, pw - lx), min(lh, ph - ly))
        crop_r = full_pixmap.copy(max(0, rx), max(0, ry), min(rw, pw - rx), min(rh, ph - ry))

        if not crop_l.isNull():
            scaled_l = crop_l.scaled(160, 95, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.lbl_crop_left.setPixmap(scaled_l)
        else:
            self.lbl_crop_left.setText("Left ROI")

        if not crop_r.isNull():
            scaled_r = crop_r.scaled(160, 95, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.lbl_crop_right.setPixmap(scaled_r)
        else:
            self.lbl_crop_right.setText("Right ROI")

    def _generate_roi_crop(self, full_pixmap: QPixmap, scaled_roi: Optional[Tuple] = None):
        """Extracts and scales the Page Number ROI crop for instant visual check."""
        pw = full_pixmap.width()
        ph = full_pixmap.height()

        if scaled_roi:
            rx, ry, rw, rh = scaled_roi
            crop_pix = full_pixmap.copy(rx, ry, rw, rh)
        elif self.parsed_roi:
            rx, ry, rw, rh = self.parsed_roi
            crop_pix = full_pixmap.copy(rx, ry, rw, rh)
        else:
            crop_pix = full_pixmap.copy(int(pw * 0.30), int(ph * 0.80), int(pw * 0.40), int(ph * 0.18))

        if not crop_pix.isNull():
            scaled_crop = crop_pix.scaled(
                320, 110,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            self.lbl_crop_preview.setPixmap(scaled_crop)
        else:
            self.lbl_crop_preview.setText("No Page Area ROI defined")

    def _on_apply_correction(self):
        """Action A1: Confirms manual single page number correction."""
        self.result_action = "CORRECT"
        self.corrected_page_number = self.spin_page_number.value()
        self.accept()

    def _on_split_pages(self):
        """Action A2: Confirms splitting double-page spread into Left and Right pages."""
        self.result_action = "SPLIT"
        if hasattr(self, "chk_left_is_cover") and self.chk_left_is_cover.isChecked():
            self.split_left_page = 0  # 0 indicates Inside Cover (Unnumbered)
            self.split_right_page = self.spin_right_page.value()
        else:
            self.split_left_page = self.spin_left_page.value()
            self.split_right_page = self.spin_right_page.value()
        self.accept()

    def _on_apply_spread(self):
        """Action A3: Keeps double-page spread in one image and records dual page numbers."""
        self.result_action = "CORRECT_SPREAD"
        if hasattr(self, "chk_left_is_cover") and self.chk_left_is_cover.isChecked():
            self.split_left_page = 0
            self.split_right_page = self.spin_right_page.value()
        else:
            self.split_left_page = self.spin_left_page.value()
            self.split_right_page = self.spin_right_page.value()
        self.accept()

    def _on_rescan_page(self):
        """Action B: Confirms discard and rescan."""
        confirm = QMessageBox.question(
            self,
            "Confirm Rescan",
            f"Are you sure you want to discard Scan #{self.scan_idx} and rescan this page?\n\n"
            "This image will be removed from the draft booklet PDF so you can capture the correct page.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.result_action = "RESCAN"
            self.accept()

    def _on_ignore_warning(self):
        """Action C: Ignores warning and keeps scan as-is."""
        self.result_action = "IGNORE"
        self.accept()
