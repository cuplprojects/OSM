"""
Sequence Correction Dialog for OSM Scanner Studio.
Displays captured document scan with interactive pan/zoom and Page Number ROI close-up,
allowing operators to instantly correct OCR page number errors, discard & rescan pages,
or accept warnings on the go.
"""

import os
import re
import logging
import pathlib
from typing import Optional, Tuple, Dict, Any, List, Callable

logger = logging.getLogger("SequenceCorrectionDialog")

_ASSETS_DIR = (pathlib.Path(__file__).parent.parent / "assets").resolve().as_posix()

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QSpinBox, QScrollArea, QFrame, QSplitter, QWidget, QStackedWidget,
    QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QMessageBox, QSizePolicy, QCheckBox, QMenu
)
from PyQt6.QtCore import Qt, QPointF, QRectF, QSize, QEvent, QTimer, pyqtSignal, QByteArray
from PyQt6.QtGui import QImage, QPixmap, QPainter, QColor, QPen, QFont, QBrush, QIcon, QKeySequence, QShortcut, QAction
from PyQt6.QtSvg import QSvgRenderer

from services.page_number_validator import PageNumberValidator
from services.barcode_reader import BarcodeReader

SVG_ALERT_TRIANGLE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>"""
SVG_CHEVRON_LEFT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"/></svg>"""
SVG_CHEVRON_RIGHT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"/></svg>"""


def get_svg_icon(svg_str: str, color: str = "#ef4444", size: int = 24) -> QIcon:
    formatted_svg = svg_str.replace("currentColor", color) if "currentColor" in svg_str else svg_str
    renderer = QSvgRenderer(QByteArray(formatted_svg.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


class InteractiveImageCanvas(QGraphicsView):
    """
    High-performance, GPU-accelerated interactive document image viewer.
    Supports smooth zoom (wheel or buttons), pan (mouse drag), and ROI highlighting.
    """
    canvas_clicked = pyqtSignal(float, float)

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
        self.setStyleSheet("background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px;")

        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._current_zoom = 1.0
        self._roi_rect = None
        self._press_pos = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.pos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self._press_pos is not None and event.button() == Qt.MouseButton.LeftButton:
            dist = (event.pos() - self._press_pos).manhattanLength()
            self._press_pos = None
            if dist < 6:
                scene_pt = self.mapToScene(event.pos())
                self.canvas_clicked.emit(scene_pt.x(), scene_pt.y())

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
                lbl_spine = self.scene.addText("Center Split / Spine", QFont("Segoe UI", 10, QFont.Weight.Bold))
                lbl_spine.setDefaultTextColor(QColor("#d97706"))
                lbl_spine.setPos(mid_x + 8, 20)

                if left_roi:
                    lx, ly, lw, lh = left_roi
                    self.scene.addRect(
                        QRectF(float(lx), float(ly), float(lw), float(lh)),
                        QPen(QColor("#0f766e"), 2, Qt.PenStyle.DashLine),
                        QBrush(QColor(15, 118, 110, 25))
                    )
                    l_lbl = self.scene.addText("[Left Page ROI]", QFont("Segoe UI", 10, QFont.Weight.Bold))
                    l_lbl.setDefaultTextColor(QColor("#0f766e"))
                    l_lbl.setPos(float(lx), max(0.0, float(ly) - 22.0))

                if right_roi:
                    rx, ry, rw, rh = right_roi
                    self.scene.addRect(
                        QRectF(float(rx), float(ry), float(rw), float(rh)),
                        QPen(QColor("#059669"), 2, Qt.PenStyle.DashLine),
                        QBrush(QColor(5, 150, 105, 25))
                    )
                    r_lbl = self.scene.addText("[Right Page ROI]", QFont("Segoe UI", 10, QFont.Weight.Bold))
                    r_lbl.setDefaultTextColor(QColor("#059669"))
                    r_lbl.setPos(float(rx), max(0.0, float(ry) - 22.0))

            elif roi:
                rx, ry, rw, rh = roi
                self._roi_rect = self.scene.addRect(
                    QRectF(float(rx), float(ry), float(rw), float(rh)),
                    QPen(QColor("#0f766e"), 2, Qt.PenStyle.DashLine),
                    QBrush(QColor(15, 118, 110, 25))
                )
                label = self.scene.addText("[Page Number ROI]", QFont("Segoe UI", 10, QFont.Weight.Bold))
                label.setDefaultTextColor(QColor("#0f766e"))
                label.setPos(float(rx), max(0.0, float(ry) - 22.0))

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

    def showEvent(self, event):
        super().showEvent(event)
        if self._pixmap_item and abs(self._current_zoom - 1.0) < 1e-3:
            self.fit_in_view()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._pixmap_item and abs(self._current_zoom - 1.0) < 1e-3:
            self.fit_in_view()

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
        right_page_no_roi: Optional[str] = None,
        template_config: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
        duplicate_images: Optional[List[Any]] = None,
        on_delete_preview_callback: Optional[Callable[[Dict[str, Any]], Optional[List[Dict[str, Any]]]]] = None,
        spread_batch_items: Optional[List[Any]] = None,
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
        self.template_config = template_config or {}
        self.right_page_no_roi_str = right_page_no_roi or self.template_config.get("right_page_no_position")
        self.duplicate_images = self._normalize_duplicate_images(duplicate_images)
        self.is_duplicate_comparison = (len(self.duplicate_images) >= 2)
        self.spread_batch_items = self._normalize_spread_batch_items(spread_batch_items)
        self.is_multi_page_comparison = self.is_duplicate_comparison or (len(self.spread_batch_items) >= 2)
        self.on_delete_preview_callback = on_delete_preview_callback
        self.deleted_preview_scan_indices: List[int] = []
        self._dup_card_refs: List[Tuple[QLabel, QPixmap]] = []
        self._current_inspect_idx: int = 0

        # Parse parsed ROI tuples (x, y, w, h)
        self.parsed_roi = BarcodeReader.parse_roi(page_no_roi) if page_no_roi else None
        self.parsed_right_roi = BarcodeReader.parse_roi(self.right_page_no_roi_str) if self.right_page_no_roi_str else None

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

        self.setWindowTitle(f"Page Sequence Alert — Scan #{self.scan_idx} of {self.total_exp}")
        self.setMinimumSize(1020, 700)
        self.resize(1180, 800)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint)
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

        self._setup_ui()
        self._load_document_image()
        if self.is_multi_page_comparison:
            self._populate_duplicate_grid()
            self._set_view_mode("grid")

    @staticmethod
    def _normalize_duplicate_images(raw_items: Optional[List[Any]]) -> List[Dict[str, Any]]:
        """Normalizes duplicate image entries into sorted unique dicts with group & duplicate role metadata."""
        if not raw_items:
            return []
        normalized: List[Dict[str, Any]] = []
        seen = set()
        for idx, item in enumerate(raw_items):
            if isinstance(item, dict):
                path = str(item.get("image_path") or item.get("path") or "").strip()
                s_idx = item.get("scan_idx")
                label = str(item.get("label") or "").strip()
                is_curr = bool(item.get("is_current", False))
                has_dup_flag = ("is_duplicate" in item)
                has_orig_flag = ("is_original" in item)
                is_orig = bool(item.get("is_original", False)) if has_orig_flag else (
                    (not bool(item.get("is_duplicate"))) if has_dup_flag else (idx == 0 and not is_curr)
                )
                is_dup = bool(item.get("is_duplicate")) if has_dup_flag else (not is_orig)
                dup_group_id = item.get("dup_group_id")
                dup_group_label = item.get("dup_group_label")
                det_p = item.get("detected_page")
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                label = str(item[0] or "").strip()
                path = str(item[1] or "").strip()
                s_idx = None
                is_curr = False
                is_orig = (idx == 0)
                is_dup = not is_orig
                dup_group_id = None
                dup_group_label = None
                det_p = None
            else:
                path = str(item or "").strip()
                s_idx = None
                label = ""
                is_curr = False
                is_orig = (idx == 0)
                is_dup = not is_orig
                dup_group_id = None
                dup_group_label = None
                det_p = None

            if not path:
                continue
            norm_key = (s_idx, os.path.normcase(os.path.abspath(path)))
            if norm_key in seen:
                continue
            seen.add(norm_key)
            if not label:
                if is_curr and s_idx is not None:
                    label = f"Scan #{s_idx} (Current Duplicate)"
                elif idx == 0 and s_idx is not None:
                    label = f"Scan #{s_idx} (Original)"
                elif s_idx is not None:
                    label = f"Scan #{s_idx} (Duplicate)"
                else:
                    label = f"Scan Copy #{len(normalized) + 1}"
            normalized.append({
                "scan_idx": s_idx,
                "image_path": path,
                "label": label,
                "is_current": is_curr,
                "is_original": is_orig,
                "is_duplicate": is_dup,
                "dup_group_id": dup_group_id,
                "dup_group_label": dup_group_label,
                "detected_page": det_p,
            })
        return normalized

    @staticmethod
    def _normalize_spread_batch_items(raw_items: Optional[List[Any]]) -> List[Dict[str, Any]]:
        """Normalizes companion spread batch entries (e.g. Left Page 12 + Right Page 13) for side-by-side display & joint discard."""
        if not raw_items:
            return []
        normalized: List[Dict[str, Any]] = []
        seen = set()
        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                continue
            path = str(item.get("image_path") or item.get("path") or "").strip()
            s_idx = item.get("scan_idx")
            if not path:
                continue
            key = (s_idx, os.path.normcase(os.path.abspath(path)))
            if key in seen:
                continue
            seen.add(key)
            det_p = item.get("detected_page")
            side = item.get("page_side")
            label = str(item.get("label") or "").strip()
            if not label:
                prefix = f"Page {det_p} • " if det_p is not None else (f"{str(side).title()} • " if side else "")
                label = f"{prefix}Scan #{s_idx}" if s_idx is not None else f"{prefix}Page Copy #{len(normalized) + 1}"
            normalized.append({
                "scan_idx": s_idx,
                "image_path": path,
                "label": label,
                "is_current": True,
                "is_original": False,
                "is_duplicate": False,
                "is_spread_batch_item": True,
                "detected_page": det_p,
                "page_side": side,
            })
        normalized.sort(key=lambda d: int(d.get("scan_idx") or 0))
        return normalized

    def _get_comparison_items(self) -> List[Dict[str, Any]]:
        """Returns active multi-card items (duplicates if present, otherwise spread batch items)."""
        return self.duplicate_images if self.is_duplicate_comparison else self.spread_batch_items

    def get_discard_spread_entries(self) -> List[Dict[str, Any]]:
        """Returns spread batch entries to discard together when a non-duplicate spread error (e.g. JUMP) occurs."""
        if self.is_duplicate_comparison or len(self.spread_batch_items) < 2:
            return []
        return list(self.spread_batch_items)

    def get_discard_spread_indices(self) -> List[int]:
        """Returns sorted descending 1-based scan indices for all spread entries to discard together."""
        indices = []
        seen = set()
        for e in self.get_discard_spread_entries():
            s_idx = e.get("scan_idx")
            if isinstance(s_idx, int) and s_idx >= 1 and s_idx not in seen:
                seen.add(s_idx)
                indices.append(s_idx)
        return sorted(indices, reverse=True)

    def get_discard_duplicate_entries(self) -> List[Dict[str, Any]]:
        """Returns all duplicate (non-original) occurrence entries across every duplicated page."""
        if not self.duplicate_images:
            return []
        dups = [e for e in self.duplicate_images if e.get("is_duplicate", False) and not e.get("is_original", False)]
        if not dups and len(self.duplicate_images) >= 2:
            # Fallback for custom callers without explicit is_duplicate flags: keep first item, discard rest
            dups = [e for e in self.duplicate_images[1:]]
        return dups

    def get_discard_duplicate_indices(self) -> List[int]:
        """Returns sorted descending 1-based scan indices of all duplicate instances to discard."""
        indices = []
        seen = set()
        for e in self.get_discard_duplicate_entries():
            s_idx = e.get("scan_idx")
            if isinstance(s_idx, int) and s_idx >= 1 and s_idx not in seen:
                seen.add(s_idx)
                indices.append(s_idx)
        if not indices and isinstance(self.scan_idx, int) and self.scan_idx >= 1:
            indices.append(self.scan_idx)
        return sorted(indices, reverse=True)

    def _get_duplicate_group_count(self) -> int:
        """Returns the count of distinct duplicate groups represented in duplicate_images."""
        gids = {e.get("dup_group_id") for e in (self.duplicate_images or []) if e.get("dup_group_id") is not None}
        if gids:
            return len(gids)
        return 1 if len(self.duplicate_images or []) >= 2 else 0

    def _format_banner_title_html(self) -> str:
        type_badge = f"<span style='background-color: #fef2f2; color: #b91c1c; font-weight: 700; padding: 2px 8px; border-radius: 9999px; font-size: 11px; border: 1px solid #fecaca;'>{self.seq_error_type}</span>"
        dup_count_badge = ""
        if self.is_duplicate_comparison:
            dup_groups = self._get_duplicate_group_count()
            badge_txt = (
                f"{len(self.duplicate_images)} Occurrences ({dup_groups} Pages)"
                if dup_groups > 1 else
                f"{len(self.duplicate_images)} Matching Images"
            )
            dup_count_badge = (
                f" &nbsp; <span style='background-color: #fffbeb; color: #b45309; font-weight: 700; "
                f"padding: 2px 8px; border-radius: 9999px; font-size: 11px; border: 1px solid #fde68a;'>{badge_txt}</span>"
            )
        elif len(self.spread_batch_items) >= 2:
            dup_count_badge = (
                f" &nbsp; <span style='background-color: #fffbeb; color: #b45309; font-weight: 700; "
                f"padding: 2px 8px; border-radius: 9999px; font-size: 11px; border: 1px solid #fde68a;'>{len(self.spread_batch_items)} Captured Pages</span>"
            )
        spread_badge = " &nbsp; <span style='background-color: #f0fdfa; color: #0f766e; font-weight: 700; padding: 2px 8px; border-radius: 9999px; font-size: 11px; border: 1px solid #ccfbf1;'>Two-Page Spread</span>" if self.is_spread else ""
        return f"<b>Sequence Validation Alert — Scan #{self.scan_idx} of {self.total_exp}</b> &nbsp; {type_badge}{dup_count_badge}{spread_badge}"

    def _setup_ui(self):
        self.setObjectName("seqCorrectionDialog")
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)
        self.setStyleSheet("""
            QDialog#seqCorrectionDialog {
                background-color: #f8fafc;
                color: #0f172a;
                font-family: "Outfit", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
            }
            QDialog#seqCorrectionDialog QLabel {
                color: #0f172a;
            }
            QDialog#seqCorrectionDialog QToolTip {
                background-color: #0f172a;
                color: #f8fafc;
                border: 1px solid #334155;
                padding: 5px 8px;
                border-radius: 4px;
            }
            QMessageBox {
                background-color: #ffffff;
                color: #0f172a;
            }
            QMessageBox QLabel {
                background-color: transparent;
                color: #0f172a;
                padding: 4px 2px;
            }
            QMessageBox QPushButton {
                background-color: #ffffff;
                color: #334155;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 6px 16px;
                min-width: 75px;
                font-weight: 600;
            }
            QMessageBox QPushButton:hover {
                background-color: #f1f5f9;
                color: #0f172a;
            }
        """)

        # -------------------------------------------------------------
        # TOP ALERT BANNER
        # -------------------------------------------------------------
        banner_frame = QFrame()
        banner_frame.setObjectName("seqAlertBanner")
        banner_frame.setStyleSheet("""
            QFrame#seqAlertBanner {
                background-color: #ffffff;
                border: 1px solid #fee2e2;
                border-left: 5px solid #ef4444;
                border-radius: 8px;
            }
            QFrame#seqAlertBanner QLabel {
                background: transparent;
                border: none;
                padding: 0px;
            }
        """)
        banner_layout = QHBoxLayout(banner_frame)
        banner_layout.setContentsMargins(14, 12, 14, 12)
        banner_layout.setSpacing(14)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_svg_icon(SVG_ALERT_TRIANGLE, "#ef4444", 28).pixmap(28, 28))
        icon_lbl.setFixedSize(30, 30)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        banner_layout.addWidget(icon_lbl)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(4)

        self.lbl_banner_title = QLabel(self._format_banner_title_html())
        self.lbl_banner_title.setStyleSheet("font-size: 14px; color: #0f172a; font-weight: 700;")

        desc_lbl = QLabel(f"<b>{self.status_msg}</b>")
        desc_lbl.setStyleSheet("font-size: 13px; color: #dc2626; font-weight: 600;")
        desc_lbl.setWordWrap(True)

        exp_str = f"Page {self.expected_page}" if self.expected_page is not None else "Unknown"
        det_str = f"Page {self.detected_page}" if self.detected_page is not None else "Undetected"
        conf_str = f" (Confidence: {int(self.confidence * 100)}%)" if self.confidence > 0 else ""
        raw_str = f" &nbsp;•&nbsp; OCR Text: '<b style=\"color: #0f172a;\">{self.raw_text}</b>'{conf_str}" if self.raw_text else ""
        detail_lbl = QLabel(f"<span style='color: #64748b;'>Expected:</span> <b style='color: #0f172a;'>{exp_str}</b> &nbsp;•&nbsp; <span style='color: #64748b;'>OCR Detected:</span> <b style='color: #0f172a;'>{det_str}</b>{raw_str}")
        detail_lbl.setStyleSheet("font-size: 12px; color: #64748b;")

        text_layout.addWidget(self.lbl_banner_title)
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
        left_layout.setSpacing(8)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self.lbl_view_title = QLabel("<b>Scanned Page View</b>")
        self.lbl_view_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #0f172a;")
        toolbar.addWidget(self.lbl_view_title)
        toolbar.addStretch()

        self.btn_toggle_dup_view = QPushButton("Single Zoom View")
        self.btn_toggle_dup_view.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_dup_view.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                padding: 4px 12px;
                border-radius: 6px;
                border: none;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
        """)
        self.btn_toggle_dup_view.setVisible(False)
        self.btn_toggle_dup_view.clicked.connect(self._toggle_duplicate_view_mode)
        toolbar.addWidget(self.btn_toggle_dup_view)

        btn_fit = QPushButton("Fit Page")
        btn_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fit.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #334155;
                padding: 4px 10px;
                border-radius: 6px;
                border: 1px solid #cbd5e1;
                font-size: 11.5px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                border-color: #94a3b8;
                color: #0f172a;
            }
        """)
        btn_fit.clicked.connect(lambda: self.canvas.fit_in_view())
        toolbar.addWidget(btn_fit)

        btn_in = QPushButton("Zoom In")
        btn_in.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_in.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #334155;
                padding: 4px 10px;
                border-radius: 6px;
                border: 1px solid #cbd5e1;
                font-size: 11.5px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                border-color: #94a3b8;
                color: #0f172a;
            }
        """)
        btn_in.clicked.connect(lambda: self.canvas.zoom_in())
        toolbar.addWidget(btn_in)

        btn_out = QPushButton("Zoom Out")
        btn_out.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_out.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #334155;
                padding: 4px 10px;
                border-radius: 6px;
                border: 1px solid #cbd5e1;
                font-size: 11.5px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                border-color: #94a3b8;
                color: #0f172a;
            }
        """)
        btn_out.clicked.connect(lambda: self.canvas.zoom_out())
        toolbar.addWidget(btn_out)

        btn_act = QPushButton("1:1 Actual")
        btn_act.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_act.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #334155;
                padding: 4px 10px;
                border-radius: 6px;
                border: 1px solid #cbd5e1;
                font-size: 11.5px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                border-color: #94a3b8;
                color: #0f172a;
            }
        """)
        btn_act.clicked.connect(lambda: self.canvas.zoom_actual())
        toolbar.addWidget(btn_act)

        # Quick Manual Orientation Tools (Fix inverted or sideways scans)
        toolbar.addSpacing(6)
        btn_rot_left = QPushButton("↶ 90°")
        btn_rot_left.setToolTip("Rotate 90° Counter-Clockwise")
        btn_rot_left.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rot_left.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #0f766e;
                padding: 4px 10px;
                border-radius: 6px;
                border: 1px solid #0f766e;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
            }
            QPushButton:pressed {
                background-color: #ccfbf1;
            }
        """)
        btn_rot_left.clicked.connect(lambda: self.rotate_image_and_refresh(270))
        toolbar.addWidget(btn_rot_left)

        btn_rot_right = QPushButton("↷ 90°")
        btn_rot_right.setToolTip("Rotate 90° Clockwise")
        btn_rot_right.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rot_right.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #0f766e;
                padding: 4px 10px;
                border-radius: 6px;
                border: 1px solid #0f766e;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
            }
            QPushButton:pressed {
                background-color: #ccfbf1;
            }
        """)
        btn_rot_right.clicked.connect(lambda: self.rotate_image_and_refresh(90))
        toolbar.addWidget(btn_rot_right)

        btn_flip_180 = QPushButton("Flip 180°")
        btn_flip_180.setToolTip("Rotate 180° (Fix Inverted / Upside-Down Scan)")
        btn_flip_180.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_flip_180.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #b45309;
                padding: 4px 10px;
                border-radius: 6px;
                border: 1px solid #f59e0b;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #fffbeb;
            }
            QPushButton:pressed {
                background-color: #fef3c7;
            }
        """)
        btn_flip_180.clicked.connect(lambda: self.rotate_image_and_refresh(180))
        toolbar.addWidget(btn_flip_180)
        self._zoom_rot_buttons = [btn_fit, btn_in, btn_out, btn_act, btn_rot_left, btn_rot_right, btn_flip_180]

        left_layout.addLayout(toolbar)

        self.view_stack = QStackedWidget()

        # Page 0: Edge-to-edge preview card with circular translucent side arrow overlays
        self.single_preview_wrapper = QFrame()
        self.single_preview_wrapper.setObjectName("singlePreviewFrame")
        self.single_preview_wrapper.setStyleSheet("""
            QFrame#singlePreviewFrame {
                background-color: #f3f4f6;
                border: 1px solid #d1d5db;
                border-radius: 8px;
            }
        """)
        self.single_preview_wrapper.installEventFilter(self)
        single_wrap_layout = QHBoxLayout(self.single_preview_wrapper)
        single_wrap_layout.setContentsMargins(0, 0, 0, 0)
        single_wrap_layout.setSpacing(0)

        self.canvas = InteractiveImageCanvas()
        self.canvas.setStyleSheet("background-color: transparent; border: none;")
        self.canvas.canvas_clicked.connect(self._on_canvas_clicked)
        self.canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.canvas.customContextMenuRequested.connect(self._on_single_preview_context_menu)
        single_wrap_layout.addWidget(self.canvas, 1)

        side_nav_style = """
            QPushButton {
                background-color: rgba(75, 85, 99, 0.56);
                border: none;
                border-radius: 21px;
            }
            QPushButton:hover {
                background-color: rgba(55, 65, 81, 0.80);
            }
            QPushButton:pressed {
                background-color: rgba(31, 41, 55, 0.92);
            }
            QPushButton:disabled {
                background-color: rgba(156, 163, 175, 0.28);
            }
        """
        self.btn_dup_prev = QPushButton(self.single_preview_wrapper)
        self.btn_dup_prev.setIcon(get_svg_icon(SVG_CHEVRON_LEFT, "#ffffff", 20))
        self.btn_dup_prev.setIconSize(QSize(20, 20))
        self.btn_dup_prev.setToolTip("Previous Image (Left Arrow)")
        self.btn_dup_prev.setFixedSize(42, 42)
        self.btn_dup_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dup_prev.setStyleSheet(side_nav_style)
        self.btn_dup_prev.setVisible(False)
        self.btn_dup_prev.clicked.connect(lambda: self._inspect_adjacent_duplicate(-1))

        self.btn_dup_next = QPushButton(self.single_preview_wrapper)
        self.btn_dup_next.setIcon(get_svg_icon(SVG_CHEVRON_RIGHT, "#ffffff", 20))
        self.btn_dup_next.setIconSize(QSize(20, 20))
        self.btn_dup_next.setToolTip("Next Image (Right Arrow)")
        self.btn_dup_next.setFixedSize(42, 42)
        self.btn_dup_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dup_next.setStyleSheet(side_nav_style)
        self.btn_dup_next.setVisible(False)
        self.btn_dup_next.clicked.connect(lambda: self._inspect_adjacent_duplicate(1))

        self._sc_dup_prev = QShortcut(QKeySequence(Qt.Key.Key_Left), self)
        self._sc_dup_prev.activated.connect(self._on_shortcut_prev_duplicate)
        self._sc_dup_next = QShortcut(QKeySequence(Qt.Key.Key_Right), self)
        self._sc_dup_next.activated.connect(self._on_shortcut_next_duplicate)

        self.view_stack.addWidget(self.single_preview_wrapper)

        # Duplicate Comparison / Grid Container (for 2 side-by-side or >2 grid layout)
        self.dup_grid_scroll = QScrollArea()
        self.dup_grid_scroll.setObjectName("dupGridScroll")
        self.dup_grid_scroll.setWidgetResizable(True)
        self.dup_grid_scroll.setStyleSheet("""
            QScrollArea#dupGridScroll {
                background-color: #f1f5f9;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
            }
        """)
        self.dup_grid_container = QWidget()
        self.dup_grid_container.setStyleSheet("background-color: #f1f5f9;")
        self.dup_grid_layout = QGridLayout(self.dup_grid_container)
        self.dup_grid_layout.setContentsMargins(10, 10, 10, 10)
        self.dup_grid_layout.setSpacing(10)
        self.dup_grid_scroll.setWidget(self.dup_grid_container)
        self.view_stack.addWidget(self.dup_grid_scroll)

        left_layout.addWidget(self.view_stack, 1)

        self.lbl_hint = QLabel("💡 <b>Tip:</b> Click directly on the printed page number in the image above to snap the detection box onto it.")
        self.lbl_hint.setStyleSheet("""
            font-size: 11.5px;
            color: #0f766e;
            background-color: #f0fdfa;
            padding: 7px 12px;
            border-radius: 6px;
            border: 1px solid #ccfbf1;
            font-weight: 500;
        """)
        left_layout.addWidget(self.lbl_hint)

        splitter.addWidget(left_widget)

        # RIGHT PANE: Compact Correction Controls Panel (maximizes image/grid space on left)
        self.right_scroll = QScrollArea()
        right_scroll = self.right_scroll
        right_scroll.setWidgetResizable(True)
        right_scroll.setFixedWidth(270)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        right_scroll.setStyleSheet("""
            QScrollArea {
                background-color: transparent;
                border: none;
            }
            QScrollBar:vertical {
                border: none;
                background: #f1f5f9;
                width: 7px;
                border-radius: 3px;
                margin: 0px;
            }
            QScrollBar::handle:vertical {
                background: #cbd5e1;
                border-radius: 3px;
                min-height: 25px;
            }
            QScrollBar::handle:vertical:hover {
                background: #94a3b8;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        right_container = QWidget()
        right_container.setStyleSheet("background-color: transparent;")
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 2, 0)
        right_layout.setSpacing(8)

        # Nudge button unified styling
        nudge_btn_style = """
            QPushButton {
                background-color: #f8fafc;
                color: #334155;
                border: 1px solid #cbd5e1;
                font-size: 11px;
                font-weight: 600;
                padding: 4px 4px;
                border-radius: 5px;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
                color: #0f172a;
                border-color: #94a3b8;
            }
            QPushButton:pressed {
                background-color: #cbd5e1;
            }
        """

        # Card 1: Page Number ROI Zoom Preview
        crop_box = QFrame()
        crop_box.setObjectName("cropBox")
        crop_box.setStyleSheet("""
            QFrame#cropBox {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        crop_layout = QVBoxLayout(crop_box)
        crop_layout.setContentsMargins(10, 8, 10, 8)
        crop_layout.setSpacing(6)

        lbl_crop_hdr = QLabel("<b>Page Number ROI Close-up:</b>")
        lbl_crop_hdr.setStyleSheet("font-size: 12px; color: #0f172a; font-weight: 700;")
        crop_layout.addWidget(lbl_crop_hdr)

        # Single Preview
        self.single_crop_container = QWidget()
        s_crop_layout = QVBoxLayout(self.single_crop_container)
        s_crop_layout.setContentsMargins(0, 0, 0, 0)
        s_crop_layout.setSpacing(6)
        self.lbl_crop_preview = QLabel("Loading close-up...")
        self.lbl_crop_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_crop_preview.setMinimumHeight(105)
        self.lbl_crop_preview.setStyleSheet("background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; color: #64748b; font-size: 11px;")
        s_crop_layout.addWidget(self.lbl_crop_preview)

        s_nudge_row = QHBoxLayout()
        s_nudge_row.setSpacing(4)
        btn_s_left = QPushButton("◀")
        btn_s_left.setToolTip("Shift ROI Left (-20px)")
        btn_s_left.setStyleSheet(nudge_btn_style)
        btn_s_left.clicked.connect(lambda: self.nudge_single_roi(-20, 0))
        btn_s_up = QPushButton("▲")
        btn_s_up.setToolTip("Shift ROI Up (-20px)")
        btn_s_up.setStyleSheet(nudge_btn_style)
        btn_s_up.clicked.connect(lambda: self.nudge_single_roi(0, -20))
        btn_s_down = QPushButton("▼")
        btn_s_down.setToolTip("Shift ROI Down (+20px)")
        btn_s_down.setStyleSheet(nudge_btn_style)
        btn_s_down.clicked.connect(lambda: self.nudge_single_roi(0, 20))
        btn_s_right = QPushButton("▶")
        btn_s_right.setToolTip("Shift ROI Right (+20px)")
        btn_s_right.setStyleSheet(nudge_btn_style)
        btn_s_right.clicked.connect(lambda: self.nudge_single_roi(20, 0))
        s_nudge_row.addWidget(btn_s_left)
        s_nudge_row.addWidget(btn_s_up)
        s_nudge_row.addWidget(btn_s_down)
        s_nudge_row.addWidget(btn_s_right)
        s_crop_layout.addLayout(s_nudge_row)

        crop_layout.addWidget(self.single_crop_container)

        # Dual Spread Previews (Left & Right)
        self.spread_crops_container = QWidget()
        spread_crops_layout = QHBoxLayout(self.spread_crops_container)
        spread_crops_layout.setContentsMargins(0, 0, 0, 0)
        spread_crops_layout.setSpacing(8)

        # Left crop box
        l_crop_col = QVBoxLayout()
        lbl_l_tag = QLabel("<b>Left Page # ROI:</b>")
        lbl_l_tag.setStyleSheet("font-size: 11px; font-weight: 600; color: #0f766e;")
        l_crop_col.addWidget(lbl_l_tag)
        self.lbl_crop_left = QLabel("Left ROI")
        self.lbl_crop_left.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_crop_left.setMinimumHeight(90)
        self.lbl_crop_left.setStyleSheet("background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; color: #64748b; font-size: 11px;")
        l_crop_col.addWidget(self.lbl_crop_left)

        l_nudge_row = QHBoxLayout()
        l_nudge_row.setSpacing(4)
        btn_l_left = QPushButton("◀")
        btn_l_left.setToolTip("Shift Left Page ROI Left (-20px)")
        btn_l_left.setStyleSheet(nudge_btn_style)
        btn_l_left.clicked.connect(lambda: self.nudge_left_roi(-20, 0))
        btn_l_up = QPushButton("▲")
        btn_l_up.setToolTip("Shift Left Page ROI Up (-20px)")
        btn_l_up.setStyleSheet(nudge_btn_style)
        btn_l_up.clicked.connect(lambda: self.nudge_left_roi(0, -20))
        btn_l_down = QPushButton("▼")
        btn_l_down.setToolTip("Shift Left Page ROI Down (+20px)")
        btn_l_down.setStyleSheet(nudge_btn_style)
        btn_l_down.clicked.connect(lambda: self.nudge_left_roi(0, 20))
        btn_l_right = QPushButton("▶")
        btn_l_right.setToolTip("Shift Left Page ROI Right (+20px)")
        btn_l_right.setStyleSheet(nudge_btn_style)
        btn_l_right.clicked.connect(lambda: self.nudge_left_roi(20, 0))
        l_nudge_row.addWidget(btn_l_left)
        l_nudge_row.addWidget(btn_l_up)
        l_nudge_row.addWidget(btn_l_down)
        l_nudge_row.addWidget(btn_l_right)
        l_crop_col.addLayout(l_nudge_row)

        spread_crops_layout.addLayout(l_crop_col)

        # Right crop box
        r_crop_col = QVBoxLayout()
        lbl_r_tag = QLabel("<b>Right Page # ROI:</b>")
        lbl_r_tag.setStyleSheet("font-size: 11px; font-weight: 600; color: #059669;")
        r_crop_col.addWidget(lbl_r_tag)
        self.lbl_crop_right = QLabel("Right ROI")
        self.lbl_crop_right.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_crop_right.setMinimumHeight(90)
        self.lbl_crop_right.setStyleSheet("background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; color: #64748b; font-size: 11px;")
        r_crop_col.addWidget(self.lbl_crop_right)

        r_nudge_row = QHBoxLayout()
        r_nudge_row.setSpacing(4)
        btn_r_left = QPushButton("◀")
        btn_r_left.setToolTip("Shift Right Page ROI Left (-20px)")
        btn_r_left.setStyleSheet(nudge_btn_style)
        btn_r_left.clicked.connect(lambda: self.nudge_right_roi(-20, 0))
        btn_r_up = QPushButton("▲")
        btn_r_up.setToolTip("Shift Right Page ROI Up (-20px)")
        btn_r_up.setStyleSheet(nudge_btn_style)
        btn_r_up.clicked.connect(lambda: self.nudge_right_roi(0, -20))
        btn_r_down = QPushButton("▼")
        btn_r_down.setToolTip("Shift Right Page ROI Down (+20px)")
        btn_r_down.setStyleSheet(nudge_btn_style)
        btn_r_down.clicked.connect(lambda: self.nudge_right_roi(0, 20))
        btn_r_right = QPushButton("▶")
        btn_r_right.setToolTip("Shift Right Page ROI Right (+20px)")
        btn_r_right.setStyleSheet(nudge_btn_style)
        btn_r_right.clicked.connect(lambda: self.nudge_right_roi(20, 0))
        r_nudge_row.addWidget(btn_r_left)
        r_nudge_row.addWidget(btn_r_up)
        r_nudge_row.addWidget(btn_r_down)
        r_nudge_row.addWidget(btn_r_right)
        r_crop_col.addLayout(r_nudge_row)

        btn_r_align = QPushButton("Reset / Align with Left")
        btn_r_align.setToolTip("Resets Right Page ROI to match Left Page baseline height and symmetrical margin")
        btn_r_align.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_r_align.setStyleSheet("""
            QPushButton {
                background-color: #f0fdfa;
                color: #0f766e;
                font-size: 11px;
                font-weight: 600;
                padding: 5px 8px;
                border-radius: 5px;
                border: 1px solid #99f6e4;
            }
            QPushButton:hover {
                background-color: #ccfbf1;
            }
            QPushButton:pressed {
                background-color: #99f6e4;
            }
        """)
        btn_r_align.clicked.connect(self.align_right_roi_with_left)
        r_crop_col.addWidget(btn_r_align)

        spread_crops_layout.addLayout(r_crop_col)

        crop_layout.addWidget(self.spread_crops_container)
        self.spread_crops_container.setVisible(self.is_spread)
        self.single_crop_container.setVisible(not self.is_spread)

        right_layout.addWidget(crop_box)

        # Standard Spinbox style
        spin_style = f"""
            QSpinBox {{
                background-color: #ffffff;
                color: #0f172a;
                font-size: 14px;
                font-weight: 700;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding-left: 8px;
                padding-right: 22px;
                min-height: 32px;
            }}
            QSpinBox:focus {{
                border: 1.5px solid #0f766e;
            }}
            QSpinBox:disabled {{
                background-color: #f8fafc;
                color: #94a3b8;
                border-color: #e2e8f0;
            }}
            QSpinBox::up-button {{
                subcontrol-origin: border;
                subcontrol-position: top right;
                width: 16px;
                height: 14px;
                border: none;
                background: transparent;
                margin-right: 4px;
                margin-top: 3px;
            }}
            QSpinBox::up-arrow {{
                image: url({_ASSETS_DIR}/spin_arrow_up.svg);
                width: 7px;
                height: 5px;
            }}
            QSpinBox::down-button {{
                subcontrol-origin: border;
                subcontrol-position: bottom right;
                width: 16px;
                height: 14px;
                border: none;
                background: transparent;
                margin-right: 4px;
                margin-bottom: 3px;
            }}
            QSpinBox::down-arrow {{
                image: url({_ASSETS_DIR}/spin_arrow_down.svg);
                width: 7px;
                height: 5px;
            }}
        """

        # Card 2: Manual Correction Action
        correct_card = QFrame()
        correct_card.setObjectName("correctCard")
        correct_card.setStyleSheet("""
            QFrame#correctCard {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        correct_layout = QVBoxLayout(correct_card)
        correct_layout.setContentsMargins(12, 10, 12, 10)
        correct_layout.setSpacing(8)

        lbl_corr_title = QLabel("<b>Page Correction & Verification:</b>")
        lbl_corr_title.setStyleSheet("font-size: 12.5px; color: #0f172a; font-weight: 700;")
        correct_layout.addWidget(lbl_corr_title)

        # Spread Mode Checkbox Toggle
        self.chk_spread_mode = QCheckBox("Facing Spread (Two Pages in this Image)")
        self.chk_spread_mode.setChecked(self.is_spread)
        self.chk_spread_mode.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #1e293b; padding: 2px 0px;")
        self.chk_spread_mode.toggled.connect(self._on_spread_mode_toggled)
        correct_layout.addWidget(self.chk_spread_mode)

        # --- A) Single Page Controls Container ---
        self.single_page_container = QWidget()
        single_layout = QVBoxLayout(self.single_page_container)
        single_layout.setContentsMargins(0, 0, 0, 0)
        single_layout.setSpacing(6)

        lbl_single_hint = QLabel("Verify the printed page number from the image and confirm:")
        lbl_single_hint.setStyleSheet("font-size: 11px; color: #64748b;")
        lbl_single_hint.setWordWrap(True)
        single_layout.addWidget(lbl_single_hint)

        spin_row = QHBoxLayout()
        spin_row.setSpacing(8)
        lbl_page_prefix = QLabel("Actual Page #:")
        lbl_page_prefix.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155;")
        self.spin_page_number = QSpinBox()
        self.spin_page_number.setRange(1, 500)
        default_val = self.expected_page if self.expected_page is not None else (self.detected_page or 1)
        self.spin_page_number.setValue(default_val)
        self.spin_page_number.setStyleSheet(spin_style)
        spin_row.addWidget(lbl_page_prefix)
        spin_row.addWidget(self.spin_page_number, 1)
        single_layout.addLayout(spin_row)

        self.btn_apply_correction = QPushButton("Confirm Correct Page")
        self.btn_apply_correction.setMinimumHeight(36)
        self.btn_apply_correction.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_correction.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-size: 12.5px;
                font-weight: 700;
                border-radius: 6px;
                border: none;
                padding: 7px 14px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
            QPushButton:pressed {
                background-color: #065f46;
            }
        """)
        self.btn_apply_correction.clicked.connect(self._on_apply_correction)
        single_layout.addWidget(self.btn_apply_correction)

        correct_layout.addWidget(self.single_page_container)

        # --- B) Facing Spread (Dual Page) Controls Container ---
        self.spread_page_container = QWidget()
        spread_layout = QVBoxLayout(self.spread_page_container)
        spread_layout.setContentsMargins(0, 0, 0, 0)
        spread_layout.setSpacing(6)

        lbl_spread_hint = QLabel("This image contains two facing pages. Verify Left & Right page numbers:")
        lbl_spread_hint.setStyleSheet("font-size: 11px; color: #64748b;")
        lbl_spread_hint.setWordWrap(True)
        spread_layout.addWidget(lbl_spread_hint)

        dual_spin_row = QHBoxLayout()
        dual_spin_row.setSpacing(8)

        # Left Spinbox
        l_spin_box = QVBoxLayout()
        l_spin_box.setSpacing(3)
        lbl_l_spin = QLabel("Left Page #:")
        lbl_l_spin.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155;")
        self.spin_left_page = QSpinBox()
        self.spin_left_page.setRange(0, 500)
        self.spin_left_page.setValue(self.default_left_page)
        self.spin_left_page.setStyleSheet(spin_style)
        self.spin_left_page.valueChanged.connect(self._on_left_page_changed)
        l_spin_box.addWidget(lbl_l_spin)
        l_spin_box.addWidget(self.spin_left_page)
        dual_spin_row.addLayout(l_spin_box, 1)

        # Right Spinbox
        r_spin_box = QVBoxLayout()
        r_spin_box.setSpacing(3)
        lbl_r_spin = QLabel("Right Page #:")
        lbl_r_spin.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155;")
        self.spin_right_page = QSpinBox()
        self.spin_right_page.setRange(1, 500)
        self.spin_right_page.setValue(self.default_right_page)
        self.spin_right_page.setStyleSheet(spin_style)
        self.spin_right_page.valueChanged.connect(self._update_split_button_labels)
        r_spin_box.addWidget(lbl_r_spin)
        r_spin_box.addWidget(self.spin_right_page)
        dual_spin_row.addLayout(r_spin_box, 1)

        spread_layout.addLayout(dual_spin_row)

        # Checkbox: Left page is inside cover (Instructions / No Page Number)
        self.chk_left_is_cover = QCheckBox("Left Page is Inside Cover (No Page # / Notice)")
        self.chk_left_is_cover.setStyleSheet("font-size: 11px; font-weight: 600; color: #475569; padding: 2px 0px;")
        is_first_spread = (self.expected_page == 1 or self.detected_page == 1 or self.scan_idx <= 2)
        self.chk_left_is_cover.setChecked(is_first_spread and self.is_spread)
        self.chk_left_is_cover.toggled.connect(self._on_left_is_cover_toggled)
        spread_layout.addWidget(self.chk_left_is_cover)
        if self.chk_left_is_cover.isChecked():
            self.spin_left_page.setEnabled(False)

        # Button 1: Split into 2 Pages & Apply (Recommended)
        self.btn_split_pages = QPushButton(f"Split into 2 Pages (Page {self.default_left_page} && {self.default_right_page})")
        self.btn_split_pages.setMinimumHeight(38)
        self.btn_split_pages.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_split_pages.setToolTip("Splits image down the middle into 2 separate booklet pages (Left & Right) and updates PDF")
        self.btn_split_pages.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-size: 12px;
                font-weight: 700;
                border-radius: 6px;
                border: none;
                padding: 7px 14px;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
            QPushButton:pressed {
                background-color: #065f46;
            }
        """)
        self.btn_split_pages.clicked.connect(self._on_split_pages)
        spread_layout.addWidget(self.btn_split_pages)

        # Button 2: Keep as Spread & Apply
        self.btn_spread_apply = QPushButton(f"Keep as Spread (Pages {self.default_left_page} && {self.default_right_page})")
        self.btn_spread_apply.setMinimumHeight(32)
        self.btn_spread_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_spread_apply.setToolTip("Keeps this image as a single 2-page spread and advances booklet sequence by 2")
        self.btn_spread_apply.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #0f766e;
                font-size: 11.5px;
                font-weight: 600;
                border-radius: 6px;
                border: 1px solid #0f766e;
                padding: 5px 12px;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
            }
            QPushButton:pressed {
                background-color: #ccfbf1;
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
        alt_card.setObjectName("altCard")
        alt_card.setStyleSheet("""
            QFrame#altCard {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        alt_layout = QVBoxLayout(alt_card)
        alt_layout.setContentsMargins(12, 10, 12, 10)
        alt_layout.setSpacing(6)

        lbl_alt_title = QLabel("<b>Other Actions:</b>")
        lbl_alt_title.setStyleSheet("font-size: 12px; color: #0f172a; font-weight: 700;")
        alt_layout.addWidget(lbl_alt_title)

        self.btn_recapture_page = QPushButton("Recapture")
        self.btn_recapture_page.setMinimumHeight(32)
        self.btn_recapture_page.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recapture_page.setToolTip("Capture a new scan for this page from the connected camera/scanner")
        self.btn_recapture_page.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #0f766e;
                border: 1px solid #0f766e;
                font-size: 11.5px;
                font-weight: 600;
                border-radius: 6px;
                padding: 5px 12px;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
            }
            QPushButton:pressed {
                background-color: #ccfbf1;
            }
        """)
        self.btn_recapture_page.clicked.connect(self._on_recapture_page)
        alt_layout.addWidget(self.btn_recapture_page)

        self.btn_open_full_workflow = QPushButton("Full Booklet Review")
        self.btn_open_full_workflow.setMinimumHeight(30)
        self.btn_open_full_workflow.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_full_workflow.setToolTip("Open full-screen visual booklet correction grid to review and recapture any page")
        self.btn_open_full_workflow.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #334155;
                font-size: 11px;
                font-weight: 500;
                border-radius: 6px;
                border: 1px solid #cbd5e1;
                padding: 4px 10px;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                border-color: #94a3b8;
                color: #0f172a;
            }
            QPushButton:pressed {
                background-color: #f1f5f9;
            }
        """)
        self.btn_open_full_workflow.clicked.connect(self._on_open_full_workflow)
        alt_layout.addWidget(self.btn_open_full_workflow)

        self.btn_rescan = QPushButton("Discard && Rescan")
        self.btn_rescan.setMinimumHeight(32)
        self.btn_rescan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rescan.setToolTip("Removes this scan and prompts you to place the correct page on the scanner")
        self.btn_rescan.setStyleSheet("""
            QPushButton {
                background-color: #fff1f2;
                color: #e11d48;
                font-size: 11.5px;
                font-weight: 600;
                border-radius: 6px;
                border: 1px solid #fecdd3;
                padding: 5px 12px;
            }
            QPushButton:hover {
                background-color: #ffe4e6;
                color: #be123c;
                border-color: #fda4af;
            }
            QPushButton:pressed {
                background-color: #fecdd3;
            }
        """)
        self.btn_rescan.clicked.connect(self._on_rescan_page)
        alt_layout.addWidget(self.btn_rescan)

        self.btn_discard_only = QPushButton("Discard")
        self.btn_discard_only.setMinimumHeight(32)
        self.btn_discard_only.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_discard_only.setToolTip("Only discard and remove this page from the booklet without rescanning")
        self.btn_discard_only.setStyleSheet("""
            QPushButton {
                background-color: #fef2f2;
                color: #dc2626;
                font-size: 11.5px;
                font-weight: 600;
                border-radius: 6px;
                border: 1px solid #fecaca;
                padding: 5px 12px;
            }
            QPushButton:hover {
                background-color: #fee2e2;
                color: #b91c1c;
                border-color: #fca5a5;
            }
            QPushButton:pressed {
                background-color: #fecaca;
            }
        """)
        self.btn_discard_only.clicked.connect(self._on_discard_only)
        alt_layout.addWidget(self.btn_discard_only)

        self.btn_ignore = QPushButton("Accept Warning")
        self.btn_ignore.setMinimumHeight(30)
        self.btn_ignore.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ignore.setToolTip("Keeps this scan in the PDF without correcting sequence")
        self.btn_ignore.setStyleSheet("""
            QPushButton {
                background-color: #f8fafc;
                color: #64748b;
                font-size: 11px;
                font-weight: 500;
                border-radius: 6px;
                border: 1px solid #e2e8f0;
                padding: 4px 10px;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                color: #334155;
                border-color: #cbd5e1;
            }
            QPushButton:pressed {
                background-color: #e2e8f0;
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
            self.btn_split_pages.setText(f"Split into Inside Cover + Page {rp}")
            self.btn_spread_apply.setText(f"Keep as Spread (Inside Cover + Page {rp})")
        else:
            lp = self.spin_left_page.value()
            rp = self.spin_right_page.value()
            self.btn_split_pages.setText(f"Split into 2 Pages (Page {lp} && {rp})")
            self.btn_spread_apply.setText(f"Keep as Spread (Pages {lp} && {rp})")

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
        self.img_w = pw
        self.img_h = ph
        self.is_spread = (pw > 1.15 * ph)
        if hasattr(self, "single_page_container") and hasattr(self, "spread_page_container"):
            self.single_page_container.setVisible(not self.is_spread)
            self.spread_page_container.setVisible(self.is_spread)
        if hasattr(self, "lbl_crop_preview") and hasattr(self, "spread_crops_container"):
            self.lbl_crop_preview.setVisible(not self.is_spread)
            self.spread_crops_container.setVisible(self.is_spread)

        # Canvas reference dimensions for scaling
        tpl_w, tpl_h = 2193.0, 2922.0
        p_dim_str = str(self.template_config.get("page_dimension") or "")
        dim_match = re.search(r'(\d+)x(\d+)', p_dim_str)
        if dim_match:
            tpl_w, tpl_h = float(dim_match.group(1)), float(dim_match.group(2))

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

            # If template has an explicit Right Page ROI configured, use it
            if self.parsed_right_roi:
                r_x, r_y, r_w, r_h = self.parsed_right_roi
                rw = int(half_w * (r_w / tpl_w) * 1.35)
                rh = int(ph * (r_h / tpl_h) * 1.30)
                if r_x >= tpl_w * 0.5:
                    rx = max(int(half_w), min(int(r_x * (pw / tpl_w)), pw - rw))
                else:
                    rx = max(int(half_w), min(int(half_w + r_x * (half_w / tpl_w)), pw - rw))
                ry = max(0, min(int(r_y * (ph / tpl_h)), ph - rh))
            else:
                rw = lw
                rh = lh
                ry = ly  # EXACT same vertical baseline! Zero vertical shift!
                # Symmetrical offset on right half matching left page offset from its margin
                rx = max(int(half_w), min(int(half_w + lx), pw - rw))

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

    def nudge_right_roi(self, delta_x: int, delta_y: int = 0):
        """Interactive operator nudge: shifts the Right Page Number ROI horizontally and/or vertically."""
        if not self._right_roi or not hasattr(self, "_current_pixmap") or not self._current_pixmap:
            return
        pw, ph = self._current_pixmap.width(), self._current_pixmap.height()
        rx, ry, rw, rh = self._right_roi
        rx = max(int(pw * 0.5), min(rx + delta_x, pw - rw))
        ry = max(0, min(ry + delta_y, ph - rh))
        self._right_roi = (rx, ry, rw, rh)
        self._refresh_rois()
        self._reocr_current_rois()

    def nudge_left_roi(self, delta_x: int, delta_y: int = 0):
        """Interactive operator nudge: shifts the Left Page Number ROI horizontally and/or vertically."""
        if not self._left_roi or not hasattr(self, "_current_pixmap") or not self._current_pixmap:
            return
        pw, ph = self._current_pixmap.width(), self._current_pixmap.height()
        half_w = int(pw * 0.5)
        lx, ly, lw, lh = self._left_roi
        lx = max(0, min(lx + delta_x, half_w - lw))
        ly = max(0, min(ly + delta_y, ph - lh))
        self._left_roi = (lx, ly, lw, lh)
        self._refresh_rois()
        self._reocr_current_rois()

    def nudge_single_roi(self, delta_x: int, delta_y: int = 0):
        """Interactive operator nudge: shifts the Single Page Number ROI."""
        if not self._single_roi or not hasattr(self, "_current_pixmap") or not self._current_pixmap:
            return
        pw, ph = self._current_pixmap.width(), self._current_pixmap.height()
        sx, sy, sw, sh = self._single_roi
        sx = max(0, min(sx + delta_x, pw - sw))
        sy = max(0, min(sy + delta_y, ph - sh))
        self._single_roi = (sx, sy, sw, sh)
        self._refresh_rois()
        self._reocr_current_rois()

    def align_right_roi_with_left(self):
        """Resets the Right Page ROI to match Left Page vertical baseline and relative offset."""
        if not self._left_roi or not hasattr(self, "_current_pixmap") or not self._current_pixmap:
            return
        pw, ph = self._current_pixmap.width(), self._current_pixmap.height()
        half_w = pw * 0.5
        lx, ly, lw, lh = self._left_roi
        rx = max(int(half_w), min(int(half_w + lx), pw - lw))
        ry = ly
        self._right_roi = (rx, ry, lw, lh)
        self._refresh_rois()
        self._reocr_current_rois()

    def _on_canvas_clicked(self, cx: float, cy: float):
        """Operator clicked on the document image: snap the nearest ROI box directly onto the click."""
        if not hasattr(self, "_current_pixmap") or not self._current_pixmap:
            return
        pw, ph = self._current_pixmap.width(), self._current_pixmap.height()
        if self.is_spread:
            half_w = pw * 0.5
            if cx >= half_w:
                # Right Page ROI
                if self._right_roi:
                    _, _, rw, rh = self._right_roi
                else:
                    rw, rh = int(half_w * 0.25), int(ph * 0.12)
                rx = max(int(half_w), min(int(cx - rw / 2.0), pw - rw))
                ry = max(0, min(int(cy - rh / 2.0), ph - rh))
                self._right_roi = (rx, ry, rw, rh)
            else:
                # Left Page ROI
                if self._left_roi:
                    _, _, lw, lh = self._left_roi
                else:
                    lw, lh = int(half_w * 0.25), int(ph * 0.12)
                lx = max(0, min(int(cx - lw / 2.0), int(half_w - lw)))
                ly = max(0, min(int(cy - lh / 2.0), ph - lh))
                self._left_roi = (lx, ly, lw, lh)
        else:
            if self._single_roi:
                _, _, sw, sh = self._single_roi
            else:
                sw, sh = int(pw * 0.25), int(ph * 0.12)
            sx = max(0, min(int(cx - sw / 2.0), pw - sw))
            sy = max(0, min(int(cy - sh / 2.0), ph - sh))
            self._single_roi = (sx, sy, sw, sh)

        self._refresh_rois()
        self._reocr_current_rois()

    def _reocr_current_rois(self):
        """Runs fast OCR on the updated cropped ROI(s) and updates spinbox values."""
        if not hasattr(self, "_current_pixmap") or not self._current_pixmap or self._current_pixmap.isNull():
            return
        try:
            qimg = self._current_pixmap.toImage().convertToFormat(QImage.Format.Format_BGR888)
            ptr = qimg.bits()
            ptr.setsize(qimg.sizeInBytes())
            arr = np.frombuffer(ptr, np.uint8).reshape((qimg.height(), qimg.width(), 3))

            pw, ph = self._current_pixmap.width(), self._current_pixmap.height()
            if self.is_spread and self._left_roi and self._right_roi:
                lx, ly, lw, lh = self._left_roi
                rx, ry, rw, rh = self._right_roi
                crop_l = arr[max(0, ly):min(ph, ly+lh), max(0, lx):min(pw, lx+lw)]
                crop_r = arr[max(0, ry):min(ph, ry+rh), max(0, rx):min(pw, rx+rw)]

                p_l = None
                p_r = None
                if crop_l.size > 0:
                    res_l = PageNumberValidator.read_page_number_from_image(crop_l)
                    p_l = res_l.get("page_number")

                if crop_r.size > 0:
                    res_r = PageNumberValidator.read_page_number_from_image(crop_r)
                    p_r = res_r.get("page_number")

                # Sequential reconciliation: in book spread, facing pages are strictly sequential
                if p_l is not None and p_r is not None:
                    if p_r == p_l + 1:
                        target_l, target_r = p_l, p_r
                    elif p_l % 2 == 0:
                        target_l = p_l
                        target_r = p_l + 1
                    elif p_r % 2 == 1:
                        target_l = max(1, p_r - 1)
                        target_r = p_r
                    else:
                        target_l, target_r = p_l, p_l + 1
                elif p_l is not None:
                    target_l = p_l
                    target_r = p_l + 1
                elif p_r is not None:
                    target_r = p_r
                    target_l = max(1, p_r - 1)
                else:
                    target_l = self.default_left_page
                    target_r = self.default_right_page

                if hasattr(self, "spin_left_page"):
                    self.spin_left_page.blockSignals(True)
                    self.spin_left_page.setValue(target_l)
                    self.spin_left_page.blockSignals(False)

                if hasattr(self, "spin_right_page"):
                    self.spin_right_page.blockSignals(True)
                    self.spin_right_page.setValue(target_r)
                    self.spin_right_page.blockSignals(False)
                self._update_split_button_labels()
            elif self._single_roi:
                sx, sy, sw, sh = self._single_roi
                crop_s = arr[max(0, sy):min(ph, sy+sh), max(0, sx):min(pw, sx+sw)]
                if crop_s.size > 0:
                    res_s = PageNumberValidator.read_page_number_from_image(crop_s)
                    p_s = res_s.get("page_number")
                    if p_s is not None and hasattr(self, "spin_page_number"):
                        self.spin_page_number.setValue(p_s)
        except Exception:
            pass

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

    def _populate_duplicate_grid(self):
        """Builds side-by-side (2 images) or responsive grid (>2 images) cards for duplicate scans."""
        while self.dup_grid_layout.count():
            item = self.dup_grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._dup_card_refs.clear()

        items = self._get_comparison_items()
        count = len(items)
        if count < 2:
            return

        cols = 2 if count <= 4 else 3
        for c in range(3):
            self.dup_grid_layout.setColumnStretch(c, 1 if c < cols else 0)

        rows = (count + cols - 1) // cols
        for r in range(rows + 2):
            self.dup_grid_layout.setRowStretch(r, 1 if (count <= 2 and r == 0) else 0)

        for idx, entry in enumerate(items):
            r = idx // cols
            c = idx % cols
            is_curr = bool(entry.get("is_current", False))
            is_orig = bool(entry.get("is_original", False))
            is_dup = bool(entry.get("is_duplicate", not is_orig))

            card = QFrame()
            card.setObjectName("dupCompareCard")
            border_col = "#ef4444" if is_curr else ("#f59e0b" if is_dup else "#cbd5e1")
            border_w = "2px" if (is_curr or is_dup) else "1px"
            card.setStyleSheet(f"""
                QFrame#dupCompareCard {{
                    background-color: #ffffff;
                    border: {border_w} solid {border_col};
                    border-radius: 8px;
                }}
                QFrame#dupCompareCard:hover {{
                    border: 2px solid #0f766e;
                }}
            """)
            card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            card.customContextMenuRequested.connect(
                lambda pos, w=card, e=entry: self._on_card_context_menu(w, pos, e)
            )
            if count <= 2:
                card.setMinimumHeight(320)
                card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
            else:
                card.setMinimumHeight(230)
                card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.MinimumExpanding)
            card.setMinimumWidth(140)

            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 8, 8, 8)
            card_layout.setSpacing(6)

            hdr = QHBoxLayout()
            hdr.setSpacing(6)
            badge = QLabel(entry.get("label") or f"Copy #{idx + 1}")
            badge.setWordWrap(True)
            badge.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            if is_curr:
                badge.setStyleSheet(
                    "background-color: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; "
                    "border-radius: 9999px; padding: 2px 8px; font-size: 11px; font-weight: 700;"
                )
            elif is_dup:
                badge.setStyleSheet(
                    "background-color: #fffbeb; color: #b45309; border: 1px solid #fde68a; "
                    "border-radius: 9999px; padding: 2px 8px; font-size: 11px; font-weight: 700;"
                )
            else:
                badge.setStyleSheet(
                    "background-color: #f0fdfa; color: #0f766e; border: 1px solid #ccfbf1; "
                    "border-radius: 9999px; padding: 2px 8px; font-size: 11px; font-weight: 700;"
                )
            hdr.addWidget(badge, 1)

            btn_inspect = QPushButton("Zoom")
            btn_inspect.setToolTip("Zoom / Inspect this preview")
            btn_inspect.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_inspect.setStyleSheet("""
                QPushButton {
                    background-color: #f8fafc;
                    color: #334155;
                    border: 1px solid #cbd5e1;
                    border-radius: 5px;
                    padding: 2px 8px;
                    font-size: 10.5px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #f0fdfa;
                    color: #0f766e;
                    border-color: #0f766e;
                }
            """)
            btn_inspect.clicked.connect(lambda _chk=False, e=entry: self._inspect_duplicate_card(e))
            hdr.addWidget(btn_inspect)
            card_layout.addLayout(hdr)

            img_lbl = QLabel()
            img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            img_lbl.setStyleSheet("background-color: #0f172a; border-radius: 6px; padding: 4px; color: #94a3b8;")
            img_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
            img_lbl.setMinimumWidth(120)
            img_lbl.setMinimumHeight(165 if count > 2 else 250)
            img_lbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            img_lbl.customContextMenuRequested.connect(
                lambda pos, w=img_lbl, e=entry: self._on_card_context_menu(w, pos, e)
            )

            path = entry.get("image_path", "")
            src_pix = QPixmap(path) if (path and os.path.exists(path)) else QPixmap()
            if src_pix.isNull():
                img_lbl.setText(f"Image not available\n{os.path.basename(path)}")
            else:
                self._dup_card_refs.append((img_lbl, src_pix))

            card_layout.addWidget(img_lbl, 1)

            fname_lbl = QLabel(
                f"{os.path.basename(path)} • Right-click to delete"
                if path else "Right-click to delete"
            )
            fname_lbl.setWordWrap(True)
            fname_lbl.setStyleSheet("font-size: 10px; color: #64748b;")
            fname_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(fname_lbl)

            self.dup_grid_layout.addWidget(card, r, c)

        self._refresh_duplicate_card_pixmaps()

    def refresh_duplicate_images(self, raw_items: Optional[List[Any]]):
        """Updates the duplicate comparison items live and refreshes grid/zoom UI."""
        self.duplicate_images = self._normalize_duplicate_images(raw_items)
        self.is_duplicate_comparison = (len(self.duplicate_images) >= 2)
        if hasattr(self, "lbl_banner_title"):
            self.lbl_banner_title.setText(self._format_banner_title_html())
        if self._current_inspect_idx >= len(self.duplicate_images):
            self._current_inspect_idx = max(0, len(self.duplicate_images) - 1)
        if self.is_duplicate_comparison:
            self._populate_duplicate_grid()
            if self.view_stack.currentIndex() == 1:
                self._set_view_mode("grid")
            elif self.duplicate_images:
                self._inspect_duplicate_card(self.duplicate_images[self._current_inspect_idx])
        else:
            self._populate_duplicate_grid()
            self._set_view_mode("single")

    def _show_duplicate_entry_context_menu(self, global_pos, entry: Dict[str, Any]):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px;
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 14px;
                border-radius: 4px;
                color: #0f172a;
            }
            QMenu::item:selected {
                background-color: #fef2f2;
                color: #b91c1c;
            }
        """)
        s_idx = entry.get("scan_idx")
        label = entry.get("label") or (f"Scan #{s_idx}" if s_idx else "This Preview")
        act_del = QAction(f"Delete This Preview ({label})", menu)
        act_del.triggered.connect(lambda _chk=False, e=entry: self.delete_duplicate_card(e, confirm=True))
        menu.addAction(act_del)

        if self.view_stack.currentIndex() == 1:
            act_zoom = QAction("Zoom / Inspect Preview", menu)
            act_zoom.triggered.connect(lambda _chk=False, e=entry: self._inspect_duplicate_card(e))
            menu.addAction(act_zoom)
        menu.exec(global_pos)

    def _on_card_context_menu(self, widget: QWidget, pos, entry: Dict[str, Any]):
        self._show_duplicate_entry_context_menu(widget.mapToGlobal(pos), entry)

    def _on_single_preview_context_menu(self, pos):
        items = self._get_comparison_items()
        if not self.is_multi_page_comparison or not items:
            return
        idx = max(0, min(self._current_inspect_idx, len(items) - 1))
        self._show_duplicate_entry_context_menu(self.canvas.viewport().mapToGlobal(pos), items[idx])

    def delete_duplicate_card(self, entry: Dict[str, Any], confirm: bool = True) -> bool:
        """Deletes a single preview occurrence from Combine Preview and refreshes remaining duplicates."""
        s_idx = entry.get("scan_idx")
        label = entry.get("label") or (f"Scan #{s_idx}" if s_idx is not None else "this preview")
        if confirm:
            confirmed = self._confirm_discard_dialog(
                title="Delete Preview",
                headline=f"Delete preview '{label}'?",
                description="Only this selected preview image will be permanently removed from the booklet/gallery."
            )
            if not confirmed:
                return False

        if isinstance(s_idx, int) and s_idx >= 1:
            self.deleted_preview_scan_indices.append(s_idx)

        if callable(self.on_delete_preview_callback):
            updated = self.on_delete_preview_callback(entry)
            if updated is not None:
                if self.is_duplicate_comparison:
                    self.refresh_duplicate_images(updated)
                    if not self.is_duplicate_comparison:
                        self.result_action = "RESOLVED_BY_DELETE"
                        self.accept()
                    return True
                else:
                    remaining_sp = [
                        it for it in self.spread_batch_items
                        if not (s_idx is not None and it.get("scan_idx") == s_idx)
                    ]
                    self.spread_batch_items = remaining_sp
                    self.is_multi_page_comparison = len(self.spread_batch_items) >= 2
                    if self.is_multi_page_comparison:
                        self._populate_duplicate_grid()
                        self._set_view_mode("grid")
                    else:
                        self.result_action = "RESOLVED_BY_DELETE"
                        self.accept()
                    return True

        # Local fallback update if no host callback is attached
        target_path = os.path.normcase(os.path.abspath(entry.get("image_path", ""))) if entry.get("image_path") else ""
        remaining = []
        for item in self.duplicate_images:
            same_idx = (s_idx is not None and item.get("scan_idx") == s_idx)
            item_path = os.path.normcase(os.path.abspath(item.get("image_path", ""))) if item.get("image_path") else ""
            same_path = bool(target_path and item_path == target_path)
            if same_idx or (s_idx is None and same_path):
                continue
            item_copy = dict(item)
            if isinstance(s_idx, int) and isinstance(item_copy.get("scan_idx"), int) and item_copy["scan_idx"] > s_idx:
                item_copy["scan_idx"] -= 1
            remaining.append(item_copy)

        # Prune singleton groups that no longer have duplicates
        group_counts: Dict[Any, int] = {}
        for item in remaining:
            gid = item.get("dup_group_id")
            if gid is not None:
                group_counts[gid] = group_counts.get(gid, 0) + 1
        if group_counts:
            remaining = [
                item for item in remaining
                if item.get("dup_group_id") is None or group_counts.get(item.get("dup_group_id"), 0) >= 2
            ]

        self.refresh_duplicate_images(remaining)
        if not self.is_duplicate_comparison:
            self.result_action = "RESOLVED_BY_DELETE"
            self.accept()
        return True

    def _refresh_duplicate_card_pixmaps(self):
        """Scales card thumbnails to fit current card bounds sharply without distortion."""
        if not self._dup_card_refs:
            return
        count = len(self._get_comparison_items())
        cols = 2 if count <= 4 else 3
        vp_w = max(self.dup_grid_scroll.viewport().width(), 640)
        vp_h = max(self.dup_grid_scroll.viewport().height(), 460)
        fallback_w = max(200, (vp_w - (cols + 1) * 16) // cols - 20)
        fallback_h = max(175, (vp_h - 60) if count <= 2 else (vp_h - 60) // 2)

        for img_lbl, src_pix in self._dup_card_refs:
            if src_pix.isNull():
                continue
            target_w = max(img_lbl.width() - 8, 0) or fallback_w
            target_h = max(img_lbl.height() - 8, 0) or fallback_h
            scaled = src_pix.scaled(
                target_w,
                target_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            img_lbl.setPixmap(scaled)

    def _set_view_mode(self, mode: str, inspect_label: Optional[str] = None):
        """Switches left pane between 'grid' (2+ pages/duplicates) and 'single' (zoom/ROI canvas)."""
        items = self._get_comparison_items()
        is_grid = (mode == "grid") and self.is_multi_page_comparison
        self.view_stack.setCurrentIndex(1 if is_grid else 0)
        # Never show "Single Zoom View" button while on Grid/Compare view; cards already have Zoom / Inspect.
        self.btn_toggle_dup_view.setVisible(self.is_multi_page_comparison and (not is_grid))
        if hasattr(self, "btn_dup_prev") and hasattr(self, "btn_dup_next"):
            show_nav = self.is_multi_page_comparison and (not is_grid)
            self.btn_dup_prev.setVisible(show_nav)
            self.btn_dup_next.setVisible(show_nav)
            if show_nav:
                self.btn_dup_prev.setEnabled(self._current_inspect_idx > 0)
                self.btn_dup_next.setEnabled(self._current_inspect_idx < len(items) - 1)

        for b in getattr(self, "_zoom_rot_buttons", []):
            b.setVisible(not is_grid)

        if is_grid:
            count = len(items)
            if self.is_duplicate_comparison:
                dup_groups = self._get_duplicate_group_count()
                if count == 2:
                    self.lbl_view_title.setText("<b>Duplicate Scan Comparison (2 Images Side-by-Side)</b>")
                elif dup_groups > 1:
                    self.lbl_view_title.setText(f"<b>Duplicate Scans Grid ({count} Occurrences across {dup_groups} Pages)</b>")
                else:
                    self.lbl_view_title.setText(f"<b>Duplicate Scans Grid ({count} Matching Images)</b>")
                self.lbl_hint.setText(
                    "💡 <b>Tip:</b> Right-click any preview card to delete that specific image, "
                    "or click <b>Discard</b> / <b>Discard &amp; Rescan</b> to remove all duplicate occurrences."
                )
            else:
                self.lbl_view_title.setText(f"<b>Captured Spread Pages ({count} Pages Side-by-Side)</b>")
                self.lbl_hint.setText(
                    "💡 <b>Tip:</b> Both pages from this scan are shown. "
                    "Click <b>Discard</b> or <b>Discard &amp; Rescan</b> to discard both pages together, or click <b>Zoom</b> on a card to inspect ROI."
                )
            self._refresh_duplicate_card_pixmaps()
        else:
            self.lbl_view_title.setText(f"<b>{inspect_label}</b>" if inspect_label else "<b>Scanned Page View</b>")
            if self.is_multi_page_comparison:
                n = len(items)
                self.btn_toggle_dup_view.setText("Side-by-Side (2)" if n == 2 else f"Compare Grid ({n})")
            self.lbl_hint.setText(
                "💡 <b>Tip:</b> Click directly on the printed page number in the image above to snap the detection box onto it."
            )
            self._reposition_side_nav_buttons()
            QTimer.singleShot(0, self._reposition_side_nav_buttons)

    def _reposition_side_nav_buttons(self):
        """Centers the floating left/right circular arrow overlays vertically along the preview edges."""
        if not (hasattr(self, "single_preview_wrapper") and hasattr(self, "btn_dup_prev") and hasattr(self, "btn_dup_next")):
            return
        w = self.single_preview_wrapper.width()
        h = self.single_preview_wrapper.height()
        if w <= 0 or h <= 0:
            return
        bw = self.btn_dup_prev.width()
        bh = self.btn_dup_prev.height()
        cy = max(8, (h - bh) // 2)
        margin_x = 18
        sb = self.canvas.verticalScrollBar()
        right_sb_w = sb.width() if (sb and sb.isVisible()) else 0
        self.btn_dup_prev.move(margin_x, cy)
        self.btn_dup_next.move(max(margin_x, w - bw - margin_x - right_sb_w), cy)
        self.btn_dup_prev.raise_()
        self.btn_dup_next.raise_()

    def _on_shortcut_prev_duplicate(self):
        if self.is_multi_page_comparison and self.view_stack.currentIndex() == 0:
            if not isinstance(self.focusWidget(), QSpinBox):
                self._inspect_adjacent_duplicate(-1)

    def _on_shortcut_next_duplicate(self):
        if self.is_multi_page_comparison and self.view_stack.currentIndex() == 0:
            if not isinstance(self.focusWidget(), QSpinBox):
                self._inspect_adjacent_duplicate(1)

    def eventFilter(self, watched, event):
        if watched is getattr(self, "single_preview_wrapper", None) and event.type() == QEvent.Type.Resize:
            self._reposition_side_nav_buttons()
        return super().eventFilter(watched, event)

    def _toggle_duplicate_view_mode(self):
        items = self._get_comparison_items()
        if self.view_stack.currentIndex() == 1:
            idx = max(0, min(self._current_inspect_idx, len(items) - 1)) if items else 0
            if items:
                self._inspect_duplicate_card(items[idx])
            else:
                self._load_document_image()
                self._set_view_mode("single")
        else:
            self._set_view_mode("grid")

    def _inspect_adjacent_duplicate(self, delta: int):
        """Steps Previous / Next directly between comparison cards while staying in Zoom / Inspect view."""
        items = self._get_comparison_items()
        if not items:
            return
        new_idx = max(0, min(self._current_inspect_idx + delta, len(items) - 1))
        if new_idx != self._current_inspect_idx or self.view_stack.currentIndex() != 0:
            self._inspect_duplicate_card(items[new_idx])

    def _inspect_duplicate_card(self, entry: Dict[str, Any]):
        """Opens a selected comparison card inside the full interactive zoom canvas."""
        items = self._get_comparison_items()
        if entry in items:
            self._current_inspect_idx = items.index(entry)
        else:
            path_target = entry.get("image_path", "")
            for i, item in enumerate(items):
                if item.get("image_path") == path_target:
                    self._current_inspect_idx = i
                    break

        path = entry.get("image_path", "")
        label = entry.get("label") or os.path.basename(path)
        if path and self.image_path and os.path.abspath(path) == os.path.abspath(self.image_path):
            self._load_document_image()
        elif path and os.path.exists(path):
            pix = QPixmap(path)
            if not pix.isNull():
                self.canvas.set_image(pix, None, None)
        pos_txt = f" ({self._current_inspect_idx + 1} of {len(items)})" if len(items) >= 2 else ""
        self._set_view_mode("single", inspect_label=f"Inspecting: {label}{pos_txt}")

    def showEvent(self, event):
        super().showEvent(event)
        if not (self.windowState() & Qt.WindowState.WindowMaximized):
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        if getattr(self, "is_multi_page_comparison", False) and self.view_stack.currentIndex() == 1:
            self._refresh_duplicate_card_pixmaps()
        self._reposition_side_nav_buttons()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "is_multi_page_comparison", False) and self.view_stack.currentIndex() == 1:
            self._refresh_duplicate_card_pixmaps()
        self._reposition_side_nav_buttons()

    def rotate_image_and_refresh(self, angle: int):
        """
        Rotates the document image on disk by angle (90, 180, 270)
        and refreshes the canvas, ROI positions, close-up crops, and page number detection.
        """
        if not self.image_path or not os.path.exists(self.image_path) or cv2 is None:
            return
        try:
            img = cv2.imread(self.image_path)
            if img is None:
                return
            if angle == 90:
                rotated = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
            elif angle == 180:
                rotated = cv2.rotate(img, cv2.ROTATE_180)
            elif angle == 270:
                rotated = cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
            else:
                return
            cv2.imwrite(self.image_path, rotated)
            self._load_document_image()
            self._reocr_current_rois()
            if getattr(self, "is_duplicate_comparison", False):
                self._populate_duplicate_grid()
        except Exception as e:
            logger.warning(f"Failed to rotate image: {e}")

    def _confirm_discard_dialog(self, title: str, headline: str, description: str) -> bool:
        """Displays styled confirmation prompt before removing a page."""
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(title)
        msg_box.setText(
            f"<b>{headline}</b><br><br>"
            f"<span style='color: #64748b; font-size: 12px;'>{description}</span>"
        )
        msg_box.setIcon(QMessageBox.Icon.Question)
        btn_discard = msg_box.addButton("Yes, Discard", QMessageBox.ButtonRole.YesRole)
        btn_cancel = msg_box.addButton("Cancel", QMessageBox.ButtonRole.NoRole)
        btn_discard.setStyleSheet("""
            QPushButton {
                background-color: #dc2626;
                color: #ffffff;
                font-weight: 600;
                border: none;
                border-radius: 6px;
                padding: 7px 18px;
                min-width: 90px;
            }
            QPushButton:hover {
                background-color: #b91c1c;
            }
        """)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #475569;
                font-weight: 500;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 7px 18px;
                min-width: 80px;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                color: #0f172a;
            }
        """)
        msg_box.setDefaultButton(btn_discard)
        msg_box.exec()
        return msg_box.clickedButton() == btn_discard

    def _on_rescan_page(self):
        """Action B: Confirms discarding all duplicate/spread occurrences (or active scan) and rescan."""
        dup_entries = self.get_discard_duplicate_entries() if self.is_duplicate_comparison else []
        spread_entries = self.get_discard_spread_entries() if not self.is_duplicate_comparison else []
        if len(dup_entries) > 1:
            names = ", ".join(e.get("label") or f"Scan #{e.get('scan_idx')}" for e in dup_entries[:6])
            if len(dup_entries) > 6:
                names += f", +{len(dup_entries) - 6} more"
            headline = f"Discard all {len(dup_entries)} duplicate occurrences and rescan?"
            description = (
                f"Duplicate occurrences to discard: {names}.\n\n"
                "Original occurrences will be kept, all duplicate copies will be removed from the booklet, "
                "and you can place the correct page(s) on the scanner to rescan."
            )
        elif len(spread_entries) >= 2:
            names = ", ".join(e.get("label") or f"Scan #{e.get('scan_idx')}" for e in spread_entries)
            headline = f"Discard both pages ({names}) and rescan?"
            description = (
                "Both pages from this skipped/out-of-sequence capture will be removed from the draft booklet "
                "so you can place the correct pages on the scanner and rescan."
            )
        else:
            headline = f"Discard Scan #{self.scan_idx} and rescan this page?"
            description = "This scan image will be removed from the draft booklet so you can place and capture the correct page from the scanner."

        confirmed = self._confirm_discard_dialog(
            title="Confirm Rescan",
            headline=headline,
            description=description,
        )
        if confirmed:
            self.result_action = "RESCAN"
            self.accept()

    def _on_discard_only(self):
        """Action F: Confirms discarding all duplicate/spread occurrences (or active scan) without rescanning."""
        dup_entries = self.get_discard_duplicate_entries() if self.is_duplicate_comparison else []
        spread_entries = self.get_discard_spread_entries() if not self.is_duplicate_comparison else []
        if len(dup_entries) > 1:
            names = ", ".join(e.get("label") or f"Scan #{e.get('scan_idx')}" for e in dup_entries[:6])
            if len(dup_entries) > 6:
                names += f", +{len(dup_entries) - 6} more"
            headline = f"Discard all {len(dup_entries)} duplicate instances?"
            description = (
                f"Duplicate instances to discard: {names}.\n\n"
                "Original pages will be kept and all duplicate instances will be permanently removed "
                "without starting a rescan."
            )
        elif len(spread_entries) >= 2:
            names = ", ".join(e.get("label") or f"Scan #{e.get('scan_idx')}" for e in spread_entries)
            headline = f"Discard both pages ({names})?"
            description = (
                "Both pages from this skipped/out-of-sequence capture will be permanently removed from the "
                "current booklet and gallery without starting a rescan."
            )
        else:
            headline = f"Discard Scan #{self.scan_idx}?"
            description = "This page will be permanently removed from the current booklet and gallery without starting a rescan."

        confirmed = self._confirm_discard_dialog(
            title="Confirm Discard",
            headline=headline,
            description=description,
        )
        if confirmed:
            self.result_action = "DISCARD"
            self.accept()

    def _on_recapture_page(self):
        """Action D: Requests recapture of page directly from scanner."""
        self.result_action = "RECAPTURE"
        self.accept()

    def _on_open_full_workflow(self):
        """Action E: Requests opening full booklet correction workflow."""
        self.result_action = "FULL_WORKFLOW"
        self.accept()

    def _on_ignore_warning(self):
        """Action C: Ignores warning and keeps scan as-is."""
        self.result_action = "IGNORE"
        self.accept()
