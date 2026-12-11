"""
Post-Scanning OCR Page Correction Workflow for OSM Scanner Studio.
Provides:
1. PostScanningCorrectionDialog: Unified correction window displayed once booklet
   scanning & OCR completes, allowing operators to review all pages, view detected
   numbers, highlight mismatches/duplicates/missing/unreadable pages, preview,
   recapture from scanner, retake, replace in-place, and confirm final PDF.
2. BookletCompletionDialog & PageCorrectionWorkflowDialog: Supporting compatibility interfaces.
"""

import os
import time
import datetime
from typing import Optional, List, Dict, Any, Tuple

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from PyQt6.QtCore import Qt, QSize, pyqtSignal, QTimer, QRectF
from PyQt6.QtGui import QIcon, QPixmap, QImage, QColor, QFont, QPainter, QPen, QBrush
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QScrollArea, QFrame, QSplitter, QWidget,
    QMessageBox, QSizePolicy, QGroupBox, QGraphicsView,
    QGraphicsScene, QGraphicsPixmapItem, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QButtonGroup, QRadioButton, QStackedWidget,
    QMenu
)

from .camera_view import CameraPreviewWidget

from services.page_number_validator import PageNumberValidator
from services.barcode_reader import BarcodeReader
from czur_app.czur_image_processor import CZURImageProcessor, ColorMode
from ..theme import CHEVRON_DOWN_LIGHT, CHEVRON_DOWN_LIGHT_HOVER
from .icons import (
    get_svg_icon, SVG_SHIELD_CHECK, SVG_AUDIT, SVG_CAMERA,
    SVG_BOOKLET, SVG_REFRESH, SVG_SAVE, SVG_CHEVRON_RIGHT, SVG_SEARCH,
    SVG_ALERT_TRIANGLE, SVG_TRASH
)


# =============================================================================
# High-Performance Interactive Image Canvas
# =============================================================================

class CorrectionImageCanvas(QGraphicsView):
    """Document image viewer with smooth zoom, pan, and ROI visualization."""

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
        self.setStyleSheet("background-color: #0f172a; border: 1px solid #cbd5e1; border-radius: 6px;")
        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._current_zoom = 1.0

    def set_image(self, pixmap: QPixmap, highlight_box: Optional[Tuple[int, int, int, int]] = None):
        self.scene.clear()
        self.resetTransform()
        self._current_zoom = 1.0
        if pixmap and not pixmap.isNull():
            self._pixmap_item = self.scene.addPixmap(pixmap)
            self.scene.setSceneRect(QRectF(pixmap.rect()))
            if highlight_box:
                box_vals = None
                if isinstance(highlight_box, str):
                    try:
                        parts = [int(p.strip()) for p in highlight_box.split(",") if p.strip()]
                        if len(parts) == 4:
                            box_vals = parts
                    except Exception:
                        box_vals = None
                elif isinstance(highlight_box, (list, tuple)) and len(highlight_box) == 4:
                    box_vals = highlight_box

                if box_vals is not None:
                    x, y, w, h = box_vals
                    self.scene.addRect(
                        QRectF(float(x), float(y), float(w), float(h)),
                        QPen(QColor("#0f766e"), 3, Qt.PenStyle.DashLine),
                        QBrush(QColor(15, 118, 110, 45))
                    )
            self.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            QTimer.singleShot(0, self._fit_image)
        else:
            self._pixmap_item = None
            empty_lbl = self.scene.addText("No Preview Available", QFont("Segoe UI", 12))
            empty_lbl.setDefaultTextColor(QColor("#64748b"))

    def _fit_image(self):
        """Fits the loaded document image to the canvas viewport when not manually zoomed."""
        if self._pixmap_item is not None and abs(self._current_zoom - 1.0) < 1e-3:
            self.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_image()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_image()

    def clear_image(self):
        self.scene.clear()
        self.resetTransform()
        self._current_zoom = 1.0
        self._pixmap_item = None
        empty_lbl = self.scene.addText("No Replacement Staged", QFont("Segoe UI", 12))
        empty_lbl.setDefaultTextColor(QColor("#64748b"))

    def wheelEvent(self, event):
        """Smooth zooming via mouse wheel."""
        if event.angleDelta().y() > 0:
            self.scale(1.2, 1.2)
            self._current_zoom *= 1.2
        else:
            self.scale(0.83, 0.83)
            self._current_zoom *= 0.83


# =============================================================================
# Unified Post-Scanning OCR Correction Dialog
# =============================================================================

class PostScanningCorrectionDialog(QDialog):
    """
    Complete Post-Scanning OCR Page Correction Workflow:
    - Automatically displays once the full booklet is scanned and OCR finishes.
    - Lists all scanned pages with their detected numbers and visual category badges.
    - Highlights: Valid (green), Mismatch (red), Duplicate (amber), Missing (amber), Unreadable (red).
    - For any page: Preview, Recapture from connected scanner, Retake, Replace in-place.
    - Reprocesses corrected page: re-runs OCR & sequence validation, updates sequence in-place.
    - Final Confirmation: Confirm & Generate PDF or Back to Correction.
    """

    page_replaced = pyqtSignal(int, str, dict)  # (scan_idx, new_image_path, ocr_result)
    page_deleted = pyqtSignal(int)  # (scan_idx)

    def __init__(
        self,
        live_booklet_images: List[str],
        live_detected_pages: List[Optional[int]],
        live_sequence_errors: List[dict],
        template_config: dict,
        barcode_config: dict,
        candidate_barcode: str = "",
        project_name: str = "",
        paper_name: str = "",
        main_window: Optional[QWidget] = None,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.live_booklet_images = list(live_booklet_images)
        self.live_detected_pages = list(live_detected_pages)
        self.live_sequence_errors = list(live_sequence_errors)
        self.template_config = dict(template_config or {})
        self.barcode_config = dict(barcode_config or {})
        self.candidate_barcode = candidate_barcode or f"BOOKLET_{len(self.live_booklet_images)}P"
        self.project_name = project_name or "Active Project"
        self.paper_name = paper_name or ""
        self.main_window = self._resolve_main_window(main_window, parent)

        self.chosen_action = "CORRECT"  # 'CONFIRM' or 'CORRECT'
        self.current_selected_idx = 0
        self._preview_mode = "EMPTY"  # 'EMPTY' | 'SINGLE' | 'RETAKE'
        self.staged_preview_path: Optional[str] = None
        self.staged_preview_pixmap: Optional[QPixmap] = None
        self.corrections_count = 0
        self._record_sides: Dict[int, Optional[str]] = {}
        self._last_live_frame_key = None

        self._live_cam_timer = QTimer(self)
        self._live_cam_timer.setInterval(60)
        self._live_cam_timer.timeout.connect(self._poll_live_camera_frame)

        self.setObjectName("postCorrectionDialog")
        self.setWindowTitle("Answer Booklet OCR Review & Page Correction")
        self.resize(1180, 760)
        self.setModal(True)
        self.setStyleSheet("""
            QDialog#postCorrectionDialog {
                background-color: #f8fafc;
                color: #0f172a;
                font-family: "Outfit", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
            }
            QDialog#postCorrectionDialog QLabel {
                color: #0f172a;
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

        self._analyze_pages()
        self._setup_ui()
        self.btn_accept_page = self.btn_replace
        self.page_corrected = self.page_replaced
        self.table_pages.clearSelection()
        self.table_pages.setCurrentCell(-1, -1)
        self._set_preview_mode("EMPTY")

    @staticmethod
    def _resolve_main_window(main_window: Optional[QWidget], parent: Optional[QWidget]) -> Optional[QWidget]:
        """Resolves the main window exposing camera feed state and recapture helpers."""
        candidates = []
        if main_window is not None:
            candidates.append(main_window)
        if parent is not None:
            candidates.append(parent)
            if callable(getattr(parent, "window", None)):
                candidates.append(parent.window())
        for cand in candidates:
            if cand is not None and any(
                hasattr(cand, attr)
                for attr in ("capture_frame_for_correction", "has_active_camera", "last_frame_raw")
            ):
                return cand
        return main_window

    @property
    def staged_captured_path(self):
        return self.staged_preview_path

    @staged_captured_path.setter
    def staged_captured_path(self, val):
        self.staged_preview_path = val

    @property
    def combo_page_select(self):
        class _ComboAdapter:
            def __init__(adapter_self, dlg):
                adapter_self.dlg = dlg
            def count(adapter_self):
                return len(adapter_self.dlg.page_records)
            def currentData(adapter_self):
                return adapter_self.dlg.current_selected_idx
            def findData(adapter_self, val):
                for i, r in enumerate(adapter_self.dlg.page_records):
                    if r["scan_idx"] == val:
                        return i
                return -1
            def setCurrentIndex(adapter_self, idx):
                if 0 <= idx < adapter_self.dlg.table_pages.rowCount():
                    adapter_self.dlg.table_pages.selectRow(idx)
        return _ComboAdapter(self)

    def _analyze_pages(self):
        """Analyzes all booklet pages to classify valid, mismatch, duplicate, missing, and unreadable."""
        self.page_records: List[Dict[str, Any]] = []
        skip_count = int(self.template_config.get("skip_pages", 1))
        seen_pages = {}

        for i, img_path in enumerate(self.live_booklet_images):
            scan_idx = i + 1
            is_cover = scan_idx <= skip_count
            exp_p = "Cover" if is_cover else (scan_idx - skip_count)
            det_p = self.live_detected_pages[i] if i < len(self.live_detected_pages) else None

            # Find matching sequence error if logged
            err = next((e for e in self.live_sequence_errors if e.get("scan_idx") == scan_idx), None)
            conf = float(err.get("conf", 0.0) if err else (0.95 if det_p is not None else 0.0))
            raw_txt = err.get("raw_text", "") if err else (f"Page {det_p}" if det_p is not None else "")

            # Classify category
            if err and (err.get("status") or err.get("error")):
                err_type = str(err.get("seq_error_type") or "").upper()
                err_desc = err.get("status") or str(err.get("error"))
                category = "DUPLICATE" if (err_type == "DUPLICATE" or "duplicate" in err_desc.lower()) else "MISMATCH"
                desc = err_desc
            elif is_cover:
                category = "VALID"
                desc = "Cover Page (Skipped)"
            elif det_p is None:
                category = "MISSING"
                desc = "Missing / Undetected Page Number"
            elif det_p in seen_pages:
                category = "DUPLICATE"
                desc = f"Duplicate Page {det_p} (Already seen at Scan #{seen_pages[det_p]})"
            elif isinstance(exp_p, int) and det_p != exp_p:
                category = "MISMATCH"
                desc = f"Mismatch: Expected Page {exp_p}, Detected Page {det_p}"
            elif conf > 0 and conf < 0.35:
                category = "UNREADABLE"
                desc = f"Low Confidence ({conf:.0%}) / Potential Blur"
            else:
                category = "VALID"
                desc = f"Verified: Page {det_p}"

            if det_p is not None and not is_cover:
                seen_pages[det_p] = scan_idx

            lower_path = str(img_path or "").lower()
            if "_left" in lower_path or "_pl." in lower_path or "_pl_" in lower_path:
                inferred_side: Optional[str] = "left"
            elif "_right" in lower_path or "_pr." in lower_path or "_pr_" in lower_path:
                inferred_side = "right"
            else:
                inferred_side = self._record_sides.get(scan_idx)
            if inferred_side:
                self._record_sides[scan_idx] = inferred_side

            self.page_records.append({
                "scan_idx": scan_idx,
                "row": i,
                "image_path": img_path,
                "expected_page": exp_p,
                "detected_page": det_p,
                "confidence": conf,
                "raw_text": raw_txt,
                "category": category,
                "desc": desc,
                "is_cover": is_cover,
                "page_side": inferred_side,
            })

    def _setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(18, 16, 18, 16)
        root_layout.setSpacing(12)

        # 1. Top Header Banner
        top_header = QFrame()
        top_header.setObjectName("topHeaderBanner")
        top_header.setStyleSheet("""
            QFrame#topHeaderBanner {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        th_layout = QHBoxLayout(top_header)
        th_layout.setContentsMargins(14, 12, 14, 12)
        th_layout.setSpacing(12)

        has_issues = any(r["category"] != "VALID" for r in self.page_records)
        icon_box = QFrame()
        icon_box.setFixedSize(38, 38)
        icon_box.setStyleSheet(f"""
            QFrame {{
                background-color: {'#fffbeb' if has_issues else '#ecfdf5'};
                border: 1px solid {'#fde68a' if has_issues else '#a7f3d0'};
                border-radius: 8px;
            }}
        """)
        ib_layout = QVBoxLayout(icon_box)
        ib_layout.setContentsMargins(0, 0, 0, 0)
        ib_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_badge = QLabel()
        badge_svg = SVG_ALERT_TRIANGLE if has_issues else SVG_SHIELD_CHECK
        badge_color = "#d97706" if has_issues else "#059669"
        icon_badge.setPixmap(get_svg_icon(badge_svg, badge_color, 20).pixmap(20, 20))
        ib_layout.addWidget(icon_badge)
        th_layout.addWidget(icon_box)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)
        lbl_title = QLabel("Answer Booklet OCR Review & Page Correction")
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #0f172a;")
        detail_txt = f"Booklet: <b style='color: #0f172a;'>{self.candidate_barcode}</b> &nbsp;•&nbsp; Project: <b style='color: #0f172a;'>{self.project_name}</b>"
        if self.paper_name:
            detail_txt += f" &nbsp;•&nbsp; Paper: <b style='color: #0f172a;'>{self.paper_name}</b>"
        lbl_detail = QLabel(detail_txt)
        lbl_detail.setStyleSheet("font-size: 12px; color: #64748b;")
        info_col.addWidget(lbl_title)
        info_col.addWidget(lbl_detail)
        th_layout.addLayout(info_col, 1)

        # Stat Badges
        valid_cnt = sum(1 for r in self.page_records if r["category"] == "VALID")
        issue_cnt = len(self.page_records) - valid_cnt

        self.lbl_stat_valid = QLabel(f"[OK] {valid_cnt} Valid")
        self.lbl_stat_valid.setStyleSheet("""
            background-color: #ecfdf5;
            color: #065f46;
            font-weight: 700;
            font-size: 11.5px;
            padding: 5px 12px;
            border-radius: 9999px;
            border: 1px solid #a7f3d0;
        """)
        th_layout.addWidget(self.lbl_stat_valid)

        self.lbl_stat_issues = QLabel(f"[!] {issue_cnt} Need Review" if issue_cnt > 0 else "0 Need Review")
        if issue_cnt > 0:
            self.lbl_stat_issues.setStyleSheet("""
                background-color: #fffbeb;
                color: #92400e;
                font-weight: 700;
                font-size: 11.5px;
                padding: 5px 12px;
                border-radius: 9999px;
                border: 1px solid #fde68a;
            """)
        else:
            self.lbl_stat_issues.setStyleSheet("""
                background-color: #f1f5f9;
                color: #64748b;
                font-weight: 600;
                font-size: 11.5px;
                padding: 5px 12px;
                border-radius: 9999px;
                border: 1px solid #e2e8f0;
            """)
        th_layout.addWidget(self.lbl_stat_issues)

        root_layout.addWidget(top_header)

        # 2. Main Body Splitter (Left: Page List/Table | Right: Preview & Recapture Workspace)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setStyleSheet("QSplitter::handle { background-color: #e2e8f0; width: 4px; }")

        # LEFT PANEL: Page Table with status indicators
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(8)

        # Filter row
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        lbl_filter = QLabel("Filter:")
        lbl_filter.setStyleSheet("font-size: 11.5px; color: #475569; font-weight: 600;")
        filter_row.addWidget(lbl_filter)

        self.combo_filter = QComboBox()
        self.combo_filter.addItem("Show All Pages", "ALL")
        self.combo_filter.addItem("Needs Review Only", "ISSUES")
        self.combo_filter.addItem("Valid Pages Only", "VALID")
        self.combo_filter.setStyleSheet(f"""
            QComboBox {{
                background-color: #ffffff;
                color: #1e293b;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 26px 4px 10px;
                font-size: 11.5px;
                font-weight: 500;
                min-height: 28px;
            }}
            QComboBox:hover {{
                border-color: #0f766e;
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border: none;
                background: transparent;
            }}
            QComboBox::down-arrow {{
                image: url({CHEVRON_DOWN_LIGHT});
                width: 12px;
                height: 12px;
            }}
            QComboBox::down-arrow:hover {{
                image: url({CHEVRON_DOWN_LIGHT_HOVER});
            }}
            QComboBox QAbstractItemView {{
                background-color: #ffffff;
                color: #1e293b;
                selection-background-color: #f0fdfa;
                selection-color: #0f766e;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px;
                outline: none;
            }}
        """)
        self.combo_filter.currentIndexChanged.connect(self._apply_table_filter)
        filter_row.addWidget(self.combo_filter, 1)
        left_layout.addLayout(filter_row)

        # Page Table
        self.table_pages = QTableWidget()
        self.table_pages.setColumnCount(3)
        self.table_pages.setHorizontalHeaderLabels(["Page", "Detected", "Status Indicator"])
        self.table_pages.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_pages.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_pages.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table_pages.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_pages.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table_pages.setShowGrid(True)
        self.table_pages.setStyleSheet("""
            QTableWidget {
                background-color: #ffffff;
                color: #0f172a;
                gridline-color: #f1f5f9;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                font-size: 11.5px;
                outline: none;
            }
            QTableWidget::item {
                padding: 6px 8px;
                border-bottom: 1px solid #f1f5f9;
            }
            QTableWidget::item:selected {
                background-color: #f0fdfa;
                color: #0f766e;
            }
            QHeaderView::section {
                background-color: #f8fafc;
                color: #475569;
                font-weight: 700;
                font-size: 11px;
                text-transform: uppercase;
                letter-spacing: 0.5px;
                padding: 8px 10px;
                border: none;
                border-bottom: 1px solid #e2e8f0;
            }
        """)
        self.table_pages.itemSelectionChanged.connect(self._on_table_selection_changed)
        self.table_pages.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_pages.customContextMenuRequested.connect(self._on_table_context_menu)
        left_layout.addWidget(self.table_pages, 1)

        splitter.addWidget(left_widget)

        # RIGHT PANEL: Preview, Recapture & Correction Workspace
        right_widget = QWidget()
        self.right_widget = right_widget
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(6, 0, 0, 0)
        right_layout.setSpacing(8)

        # Selected Page Title & Badge Bar
        self.banner_selected_page = QFrame()
        self.banner_selected_page.setObjectName("bannerSelectedPage")
        self.banner_selected_page.setStyleSheet("""
            QFrame#bannerSelectedPage {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        sp_layout = QHBoxLayout(self.banner_selected_page)
        sp_layout.setContentsMargins(12, 10, 12, 10)
        sp_layout.setSpacing(10)

        self.lbl_selected_title = QLabel("Selected: Page 1")
        self.lbl_selected_title.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #0f172a;")
        sp_layout.addWidget(self.lbl_selected_title)

        self.lbl_selected_badge = QLabel("✓ Valid")
        self.lbl_selected_badge.setStyleSheet("font-size: 11px; font-weight: 700; color: #065f46; background-color: #ecfdf5; border: 1px solid #a7f3d0; padding: 2px 8px; border-radius: 9999px;")
        sp_layout.addWidget(self.lbl_selected_badge)

        self.lbl_selected_meta = QLabel("Expected: 1  •  Detected: 1")
        self.lbl_selected_meta.setStyleSheet("font-size: 11.5px; color: #64748b;")
        sp_layout.addWidget(self.lbl_selected_meta, 1)

        right_layout.addWidget(self.banner_selected_page)

        # Dual Canvas Viewer Splitter (Left: Current Image | Right: New Preview)
        self.view_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.view_splitter.setStyleSheet("QSplitter::handle { background-color: #e2e8f0; width: 4px; }")

        # Left Canvas: Current Scanned Page Card
        self.box_current_image = QFrame()
        self.box_current_image.setObjectName("boxCurrentImage")
        self.box_current_image.setStyleSheet("""
            QFrame#boxCurrentImage {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        bci_layout = QVBoxLayout(self.box_current_image)
        bci_layout.setContentsMargins(10, 10, 10, 10)
        bci_layout.setSpacing(6)

        bci_hdr = QHBoxLayout()
        bci_hdr.setSpacing(6)
        icon_cur = QLabel()
        icon_cur.setPixmap(get_svg_icon(SVG_AUDIT, "#64748b", 14).pixmap(14, 14))
        bci_hdr.addWidget(icon_cur)
        lbl_cur = QLabel("CURRENT PAGE IMAGE")
        lbl_cur.setStyleSheet("font-size: 11px; font-weight: 700; color: #475569; letter-spacing: 0.5px;")
        bci_hdr.addWidget(lbl_cur)
        bci_hdr.addStretch()
        bci_layout.addLayout(bci_hdr)

        self.canvas_current = CorrectionImageCanvas(self)
        self.canvas_current.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.canvas_current.customContextMenuRequested.connect(self._on_current_canvas_context_menu)
        bci_layout.addWidget(self.canvas_current, 1)
        self.view_splitter.addWidget(self.box_current_image)

        # Right Canvas: Newly Captured Preview Card
        self.box_staged_image = QFrame()
        self.box_staged_image.setObjectName("boxStagedImage")
        self.box_staged_image.setStyleSheet("""
            QFrame#boxStagedImage {
                background-color: #ffffff;
                border: 1px solid #ccfbf1;
                border-radius: 8px;
            }
        """)
        bsi_layout = QVBoxLayout(self.box_staged_image)
        bsi_layout.setContentsMargins(10, 10, 10, 10)
        bsi_layout.setSpacing(6)

        bsi_hdr = QHBoxLayout()
        bsi_hdr.setSpacing(6)
        icon_new = QLabel()
        icon_new.setPixmap(get_svg_icon(SVG_CAMERA, "#0f766e", 14).pixmap(14, 14))
        bsi_hdr.addWidget(icon_new)
        self.lbl_preview_hdr = QLabel("LIVE CAMERA FEED")
        self.lbl_preview_hdr.setStyleSheet("font-size: 11px; font-weight: 700; color: #0f766e; letter-spacing: 0.5px;")
        bsi_hdr.addWidget(self.lbl_preview_hdr)
        bsi_hdr.addStretch()
        bsi_layout.addLayout(bsi_hdr)

        self.preview_stack = QStackedWidget()
        self.preview_stack.setStyleSheet("background: transparent; border: none;")

        self.live_camera_preview = CameraPreviewWidget(self)
        self.live_camera_preview.setMinimumSize(220, 260)
        self.live_camera_preview.show_grid = False
        self.live_camera_preview.show_info_overlay = False
        self.live_camera_preview.show_detected_bounds = False
        self.live_camera_preview._block_low_light = False
        self.live_camera_preview.set_camera_offline(True, "Connecting to live camera...")
        self.preview_stack.addWidget(self.live_camera_preview)

        self.canvas_preview = CorrectionImageCanvas(self)
        self.preview_stack.addWidget(self.canvas_preview)

        self.preview_stack.setCurrentIndex(0)
        bsi_layout.addWidget(self.preview_stack, 1)
        self.view_splitter.addWidget(self.box_staged_image)

        self.view_splitter.setSizes([450, 450])
        right_layout.addWidget(self.view_splitter, 1)

        # Page Correction Actions Bar (Recapture, Retake, Replace)
        action_bar = QFrame()
        action_bar.setObjectName("actionBar")
        action_bar.setStyleSheet("""
            QFrame#actionBar {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
        """)
        ab_layout = QHBoxLayout(action_bar)
        ab_layout.setContentsMargins(10, 8, 10, 8)
        ab_layout.setSpacing(10)

        # 0. Retake Picture Trigger (shown in single-page preview before opening live camera)
        self.btn_start_retake = QPushButton("Retake Picture")
        self.btn_start_retake.setIcon(get_svg_icon(SVG_CAMERA, "#ffffff", 15))
        self.btn_start_retake.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_retake.setToolTip("Open live camera preview to retake and replace this page")
        self.btn_start_retake.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 600;
                font-size: 12px;
                padding: 0 16px;
                border-radius: 6px;
                border: none;
                min-height: 34px;
            }
            QPushButton:hover {
                background-color: #0d9488;
            }
            QPushButton:pressed {
                background-color: #115e59;
            }
        """)
        self.btn_start_retake.clicked.connect(self._enter_live_retake_mode)
        ab_layout.addWidget(self.btn_start_retake)

        # 1. Recapture
        self.btn_recapture = QPushButton("Recapture Page from Scanner")
        self.btn_recapture.setIcon(get_svg_icon(SVG_CAMERA, "#ffffff", 15))
        self.btn_recapture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recapture.setToolTip("Capture live frame from the connected scanner for this page")
        self.btn_recapture.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 600;
                font-size: 12px;
                padding: 0 16px;
                border-radius: 6px;
                border: none;
                min-height: 34px;
            }
            QPushButton:hover {
                background-color: #0d9488;
            }
            QPushButton:pressed {
                background-color: #115e59;
            }
        """)
        self.btn_recapture.clicked.connect(self._on_recapture_clicked)
        ab_layout.addWidget(self.btn_recapture)

        # 1a. Recapture Side / Format Selector (Auto matches Book Left/Right or Flat)
        self.combo_recapture_side = QComboBox()
        self.combo_recapture_side.addItem("Side: Auto", "auto")
        self.combo_recapture_side.addItem("Left Half (Book)", "left")
        self.combo_recapture_side.addItem("Right Half (Book)", "right")
        self.combo_recapture_side.addItem("Flat (Single Page)", "flat")
        self.combo_recapture_side.currentIndexChanged.connect(lambda _idx: self._update_live_camera_overlay())
        self.combo_recapture_side.setToolTip("Choose which half of an open booklet spread to crop on recapture (Auto matches the original scan side)")
        self.combo_recapture_side.setStyleSheet(f"""
            QComboBox {{
                background-color: #ffffff;
                color: #334155;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 24px 4px 10px;
                font-size: 11.5px;
                font-weight: 600;
                min-height: 24px;
            }}
            QComboBox:hover {{
                border-color: #0f766e;
            }}
            QComboBox::drop-down {{
                border: none;
                width: 20px;
                background: transparent;
            }}
            QComboBox::down-arrow {{
                image: url({CHEVRON_DOWN_LIGHT});
                width: 11px;
                height: 11px;
            }}
            QComboBox QAbstractItemView {{
                background-color: #ffffff;
                color: #1e293b;
                selection-background-color: #f0fdfa;
                selection-color: #0f766e;
                border: 1px solid #cbd5e1;
            }}
        """)
        ab_layout.addWidget(self.combo_recapture_side)

        ab_layout.addStretch(1)

        # 2. Retake
        self.btn_retake = QPushButton("Retake")
        self.btn_retake.setIcon(get_svg_icon(SVG_REFRESH, "#64748b", 14))
        self.btn_retake.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_retake.setEnabled(False)
        self.btn_retake.setToolTip("Discard newly scanned image preview and capture again")
        self.btn_retake.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #334155;
                border: 1px solid #cbd5e1;
                font-size: 12px;
                font-weight: 600;
                padding: 0 14px;
                border-radius: 6px;
                min-height: 34px;
            }
            QPushButton:hover {
                background-color: #f8fafc;
                border-color: #64748b;
            }
            QPushButton:disabled {
                background-color: #f1f5f9;
                color: #94a3b8;
                border-color: #e2e8f0;
            }
        """)
        self.btn_retake.clicked.connect(self._on_retake_clicked)
        ab_layout.addWidget(self.btn_retake)

        # 3. Replace
        self.btn_replace = QPushButton("Replace Page")
        self.btn_replace.setIcon(get_svg_icon(SVG_SHIELD_CHECK, "#ffffff", 15))
        self.btn_replace.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_replace.setEnabled(False)
        self.btn_replace.setToolTip("Replace the existing page with the newly captured scan and re-run OCR")
        self.btn_replace.setStyleSheet("""
            QPushButton {
                background-color: #10b981;
                color: #ffffff;
                font-weight: 700;
                font-size: 12px;
                padding: 0 18px;
                border-radius: 6px;
                border: none;
                min-height: 34px;
            }
            QPushButton:hover {
                background-color: #059669;
            }
            QPushButton:pressed {
                background-color: #047857;
            }
            QPushButton:disabled {
                background-color: #f1f5f9;
                color: #94a3b8;
                border: 1px solid #e2e8f0;
            }
        """)
        self.btn_replace.clicked.connect(self._on_replace_clicked)
        ab_layout.addWidget(self.btn_replace)

        right_layout.addWidget(action_bar)
        splitter.addWidget(right_widget)

        splitter.setSizes([440, 720])
        root_layout.addWidget(splitter, 1)

        # 3. Bottom Bar: Final Confirmation
        bottom_bar = QHBoxLayout()
        bottom_bar.setContentsMargins(0, 4, 0, 0)
        bottom_bar.setSpacing(12)

        self.lbl_bottom_summary = QLabel(f"Total: {len(self.page_records)} pages  •  {valid_cnt} valid  •  {issue_cnt} warnings")
        self.lbl_bottom_summary.setStyleSheet("font-size: 12px; color: #64748b; font-weight: 500;")
        bottom_bar.addWidget(self.lbl_bottom_summary)
        bottom_bar.addStretch(1)

        # Confirm & Generate PDF
        self.btn_confirm_generate = QPushButton("Confirm && Generate PDF")
        self.btn_confirm_generate.setIcon(get_svg_icon(SVG_SHIELD_CHECK, "#ffffff", 16))
        self.btn_confirm_generate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_confirm_generate.setToolTip("Confirm all pages and generate final PDF")
        self.btn_confirm_generate.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 700;
                font-size: 13px;
                padding: 0 22px;
                border-radius: 6px;
                border: none;
                min-height: 36px;
            }
            QPushButton:hover {
                background-color: #0d9488;
            }
            QPushButton:pressed {
                background-color: #115e59;
            }
            QPushButton:disabled {
                background-color: #cbd5e1;
                color: #64748b;
            }
        """)
        self.btn_confirm_generate.clicked.connect(self._on_confirm_generate_clicked)
        bottom_bar.addWidget(self.btn_confirm_generate)

        root_layout.addLayout(bottom_bar)

        self._populate_page_table()
        self._update_stat_badges()

    def _populate_page_table(self):
        """Fills the page table with status highlighting and badges."""
        self.table_pages.setRowCount(0)
        filter_mode = self.combo_filter.currentData() if hasattr(self, "combo_filter") else "ALL"

        for rec in self.page_records:
            cat = rec["category"]
            if filter_mode == "ISSUES" and cat == "VALID":
                continue
            if filter_mode == "VALID" and cat != "VALID":
                continue

            row = self.table_pages.rowCount()
            self.table_pages.insertRow(row)

            # Col 0: Page / Scan
            scan_idx = rec["scan_idx"]
            page_item = QTableWidgetItem(f"Scan #{scan_idx}")
            page_item.setData(Qt.ItemDataRole.UserRole, scan_idx)
            page_item.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            page_item.setForeground(QColor("#0f172a"))
            self.table_pages.setItem(row, 0, page_item)

            # Col 1: Detected Number
            det_p = rec["detected_page"]
            det_str = f"Page {det_p}" if det_p is not None else ("Cover" if rec["is_cover"] else "-")
            det_item = QTableWidgetItem(det_str)
            det_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            det_item.setForeground(QColor("#0f172a") if det_p is not None else QColor("#94a3b8"))
            self.table_pages.setItem(row, 1, det_item)

            # Col 2: Status Indicator Badge
            badge_item = self._create_status_badge_item(cat, rec["desc"])
            self.table_pages.setItem(row, 2, badge_item)

    def _create_status_badge_item(self, category: str, desc: str) -> QTableWidgetItem:
        """Creates styled table item with color-coded status badge."""
        item = QTableWidgetItem()
        if category == "VALID":
            item.setText(f"[OK] {desc}")
            item.setForeground(QColor("#059669"))
        elif category == "MISMATCH":
            item.setText(f"[!] {desc}")
            item.setForeground(QColor("#dc2626"))
            f = item.font()
            f.setBold(True)
            item.setFont(f)
        elif category == "DUPLICATE":
            item.setText(f"[!] {desc}")
            item.setForeground(QColor("#d97706"))
            f = item.font()
            f.setBold(True)
            item.setFont(f)
        elif category == "MISSING":
            item.setText(f"[!] {desc}")
            item.setForeground(QColor("#d97706"))
            f = item.font()
            f.setBold(True)
            item.setFont(f)
        elif category == "UNREADABLE":
            item.setText(f"[!] {desc}")
            item.setForeground(QColor("#dc2626"))
            f = item.font()
            f.setBold(True)
            item.setFont(f)
        else:
            item.setText(desc)
            item.setForeground(QColor("#64748b"))
        return item

    def _apply_table_filter(self):
        self._populate_page_table()
        if self.table_pages.rowCount() > 0:
            self.table_pages.selectRow(0)

    def _select_first_error_or_first_page(self):
        """Auto-selects the first error page if one exists, otherwise selects Page 1."""
        first_err_row = -1
        for r in range(self.table_pages.rowCount()):
            item = self.table_pages.item(r, 0)
            if item:
                scan_idx = item.data(Qt.ItemDataRole.UserRole)
                rec = next((x for x in self.page_records if x["scan_idx"] == scan_idx), None)
                if rec and rec["category"] != "VALID":
                    first_err_row = r
                    break
        if first_err_row >= 0:
            self.table_pages.selectRow(first_err_row)
        elif self.table_pages.rowCount() > 0:
            self.table_pages.selectRow(0)

    def _set_preview_mode(self, mode: str):
        """Controls progressive disclosure: EMPTY (no page selected) -> SINGLE (current image only) -> RETAKE (live feed + options)."""
        self._preview_mode = mode
        if mode == "EMPTY":
            if hasattr(self, "right_widget"):
                self.right_widget.setVisible(False)
            if self._live_cam_timer.isActive():
                self._live_cam_timer.stop()
            return

        if hasattr(self, "right_widget"):
            self.right_widget.setVisible(True)
        if hasattr(self, "box_current_image"):
            self.box_current_image.setVisible(True)

        is_retake = (mode == "RETAKE")
        if hasattr(self, "box_staged_image"):
            self.box_staged_image.setVisible(is_retake)
        if hasattr(self, "btn_start_retake"):
            self.btn_start_retake.setVisible(not is_retake)
        for ctrl in (
            getattr(self, "btn_recapture", None),
            getattr(self, "combo_recapture_side", None),
            getattr(self, "btn_retake", None),
            getattr(self, "btn_replace", None),
        ):
            if ctrl is not None:
                ctrl.setVisible(is_retake)
        if not is_retake and self._live_cam_timer.isActive():
            self._live_cam_timer.stop()

    def _enter_live_retake_mode(self):
        """Opens the live camera feed and capture controls so the user can retake the selected page."""
        if not (1 <= self.current_selected_idx <= len(self.live_booklet_images)):
            return
        self._set_preview_mode("RETAKE")
        self._sync_live_camera_preview()

    def _on_table_selection_changed(self):
        """Loads and displays the selected page image and metadata."""
        selected_rows = self.table_pages.selectionModel().selectedRows()
        if not selected_rows:
            self.current_selected_idx = 0
            self._set_preview_mode("EMPTY")
            return
        row = selected_rows[0].row()
        item = self.table_pages.item(row, 0)
        if not item:
            return
        scan_idx = item.data(Qt.ItemDataRole.UserRole)
        self.current_selected_idx = scan_idx

        rec = next((x for x in self.page_records if x["scan_idx"] == scan_idx), None)
        if not rec:
            return

        # Show single-page preview first (hide live camera & retake controls until user clicks Retake)
        self._set_preview_mode("SINGLE")
        self._clear_staged_preview()

        # Sync Auto label in recapture side dropdown to selected scan's side
        if hasattr(self, "combo_recapture_side"):
            rec_side = rec.get("page_side")
            if rec_side == "right":
                self.combo_recapture_side.setItemText(0, "Auto (Right Half)")
            elif rec_side == "left":
                self.combo_recapture_side.setItemText(0, "Auto (Left Half)")
            else:
                self.combo_recapture_side.setItemText(0, "Side: Auto")
            self.combo_recapture_side.setCurrentIndex(0)

        # Update Banner
        det_str = f"Page {rec['detected_page']}" if rec['detected_page'] is not None else "None"
        exp_str = f"Page {rec['expected_page']}" if not rec['is_cover'] else "Cover"
        self.lbl_selected_title.setText(f"Selected: Scan #{scan_idx}")
        self.lbl_selected_meta.setText(f"Expected: <b style='color: #0f172a;'>{exp_str}</b> &nbsp;•&nbsp; Detected: <b style='color: #0f172a;'>{det_str}</b> &nbsp;•&nbsp; File: <span style='color: #64748b;'>{os.path.basename(rec['image_path'])}</span>")

        cat = rec["category"]
        if cat == "VALID":
            self.lbl_selected_badge.setText("[OK] Valid")
            self.lbl_selected_badge.setStyleSheet("font-size: 11px; font-weight: 700; color: #065f46; background-color: #ecfdf5; border: 1px solid #a7f3d0; padding: 2px 8px; border-radius: 9999px;")
        elif cat == "MISMATCH":
            self.lbl_selected_badge.setText("[!] Number Mismatch")
            self.lbl_selected_badge.setStyleSheet("font-size: 11px; font-weight: 700; color: #991b1b; background-color: #fef2f2; border: 1px solid #fecaca; padding: 2px 8px; border-radius: 9999px;")
        elif cat == "DUPLICATE":
            self.lbl_selected_badge.setText("[!] Duplicate Page")
            self.lbl_selected_badge.setStyleSheet("font-size: 11px; font-weight: 700; color: #92400e; background-color: #fffbeb; border: 1px solid #fde68a; padding: 2px 8px; border-radius: 9999px;")
        elif cat == "MISSING":
            self.lbl_selected_badge.setText("[!] Missing Number")
            self.lbl_selected_badge.setStyleSheet("font-size: 11px; font-weight: 700; color: #92400e; background-color: #fffbeb; border: 1px solid #fde68a; padding: 2px 8px; border-radius: 9999px;")
        else:
            self.lbl_selected_badge.setText(f"[!] {cat}")
            self.lbl_selected_badge.setStyleSheet("font-size: 11px; font-weight: 700; color: #991b1b; background-color: #fef2f2; border: 1px solid #fecaca; padding: 2px 8px; border-radius: 9999px;")

        # Render Left Canvas
        if rec["image_path"] and os.path.exists(rec["image_path"]):
            pix = QPixmap(rec["image_path"])
            roi = self.template_config.get("page_no_position")
            self.canvas_current.set_image(pix, highlight_box=roi)
        else:
            self.canvas_current.set_image(QPixmap())

    def _update_live_camera_overlay(self):
        """Updates spread center-guide visibility on the live camera feed to match target recapture mode."""
        if not hasattr(self, "live_camera_preview"):
            return
        eff_side = self._get_effective_recapture_side(self.current_selected_idx)
        self.live_camera_preview.show_center_line = eff_side in ("left", "right")
        self.live_camera_preview.update()

    def _sync_live_camera_preview(self):
        """Shows live camera when no staged capture exists, or staged preview when one is active."""
        if not hasattr(self, "preview_stack"):
            return
        if getattr(self, "_preview_mode", "EMPTY") != "RETAKE":
            if self._live_cam_timer.isActive():
                self._live_cam_timer.stop()
            return
        self._update_live_camera_overlay()
        if self.staged_preview_path:
            if self._live_cam_timer.isActive():
                self._live_cam_timer.stop()
            self.preview_stack.setCurrentIndex(1)
            self.lbl_preview_hdr.setText("NEWLY CAPTURED PAGE (PREVIEW)")
        else:
            self.preview_stack.setCurrentIndex(0)
            self.lbl_preview_hdr.setText("LIVE CAMERA FEED")
            self._last_live_frame_key = None
            self._poll_live_camera_frame()
            if not self._live_cam_timer.isActive():
                self._live_cam_timer.start()

    def _poll_live_camera_frame(self):
        """Streams latest frame from main_window into the embedded CameraPreviewWidget."""
        if not hasattr(self, "preview_stack") or self.preview_stack.currentIndex() != 0:
            return
        mw = self.main_window
        if not mw:
            self.live_camera_preview.set_camera_offline(True, "No Camera Connected")
            return
        frame = getattr(mw, "last_frame_raw", None)
        has_cam_fn = getattr(mw, "has_active_camera", None)
        has_cam = bool(has_cam_fn()) if callable(has_cam_fn) else (frame is not None)
        if has_cam and frame is not None and cv2 is not None:
            frame_time = getattr(mw, "last_frame_time", None)
            frame_key = (id(frame), frame_time, getattr(frame, "shape", None)) if frame_time is not None else None
            if frame_key is not None and frame_key == self._last_live_frame_key:
                return
            try:
                h, w = frame.shape[:2]
                preview_frame = frame
                if max(h, w) > 1280:
                    scale = 1280.0 / float(max(h, w))
                    preview_frame = cv2.resize(
                        frame,
                        (max(1, int(w * scale)), max(1, int(h * scale))),
                        interpolation=cv2.INTER_AREA,
                    )
                ok, buf = cv2.imencode(".jpg", preview_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                if ok:
                    self._last_live_frame_key = frame_key
                    self.live_camera_preview.set_camera_offline(False)
                    self.live_camera_preview.update_frame(buf.tobytes(), {})
                    return
            except Exception:
                pass
        self._last_live_frame_key = None
        self.live_camera_preview.set_camera_offline(True, "No Camera Connected")

    def _clear_staged_preview(self):
        """Clears right canvas, disables retake/replace, and returns to live camera feed."""
        self.staged_preview_path = None
        self.staged_preview_pixmap = None
        self.canvas_preview.clear_image()
        self.btn_replace.setEnabled(False)
        self.btn_retake.setEnabled(False)
        self._sync_live_camera_preview()

    def _display_staged_preview(self, image_path: str):
        """Loads captured replacement image into right canvas preview."""
        if not os.path.exists(image_path):
            return
        pix = QPixmap(image_path)
        if pix.isNull():
            return
        self.staged_preview_path = image_path
        self.staged_preview_pixmap = pix

        roi = self.template_config.get("page_no_position")
        self.canvas_preview.set_image(pix, highlight_box=roi)
        if getattr(self, "_preview_mode", "EMPTY") != "RETAKE":
            self._set_preview_mode("RETAKE")
        self.btn_replace.setEnabled(True)
        self.btn_retake.setEnabled(True)
        self._sync_live_camera_preview()

    def _get_effective_recapture_side(self, target_page: int) -> Optional[str]:
        """Resolves whether scanner recapture should capture Left Half, Right Half, or Flat single frame."""
        sel_mode = self.combo_recapture_side.currentData() if hasattr(self, "combo_recapture_side") else "auto"
        if sel_mode in ("left", "right", "flat"):
            return sel_mode
        rec = next((x for x in self.page_records if x["scan_idx"] == target_page), None)
        if rec and rec.get("page_side") in ("left", "right"):
            return rec["page_side"]
        if rec and rec.get("image_path") and os.path.exists(rec["image_path"]) and cv2 is not None:
            try:
                pix = QPixmap(rec["image_path"])
                if not pix.isNull() and pix.height() > pix.width():
                    # Portrait page recorded from facing spread -> infer side by scan order if template is facing spread
                    if self.template_config.get("pages_per_image") == 2 or self.template_config.get("page_layout") == "facing_spread" or self.template_config.get("auto_split_facing"):
                        return "left" if (target_page % 2 == 1) else "right"
            except Exception:
                pass
        return None

    def _on_recapture_clicked(self):
        """Captures that particular page again using the connected scanner."""
        target_page = self.current_selected_idx
        eff_side = self._get_effective_recapture_side(target_page)

        # Use MainWindow camera frame capture helper if available
        if self.main_window and hasattr(self.main_window, "capture_frame_for_correction"):
            proc_path, _raw, err_msg = self.main_window.capture_frame_for_correction(
                target_page_num=target_page,
                target_side=eff_side,
            )
            if proc_path and os.path.exists(proc_path):
                self._display_staged_preview(proc_path)
                return
            elif err_msg != "OK":
                QMessageBox.warning(self, "Scanner Recapture", f"Scanner capture failed:\n\n{err_msg}\n\nPlease ensure the CZUR scanner is connected and try again.")
                return

        # Direct raw frame from main_window.last_frame_raw fallback (only if active camera)
        if self.main_window and hasattr(self.main_window, "has_active_camera") and not self.main_window.has_active_camera():
            return
        raw_frame = getattr(self.main_window, "last_frame_raw", None)
        if raw_frame is not None and cv2 is not None:
            try:
                row = target_page - 1
                base_dir = os.path.dirname(self.live_booklet_images[row]) if (0 <= row < len(self.live_booklet_images)) else "scratch"
                os.makedirs(base_dir, exist_ok=True)
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
                side_suffix = f"_{eff_side}" if eff_side in ("left", "right") else ""
                out_path = os.path.join(base_dir, f"corrected_p{target_page}{side_suffix}_{ts}.jpg").replace("\\", "/")

                page_src = raw_frame.copy()
                if eff_side in ("left", "right") and page_src.shape[1] > 1.15 * page_src.shape[0]:
                    l_raw, r_raw = CZURImageProcessor.split_facing_pages(page_src)
                    page_src = r_raw if eff_side == "right" else l_raw

                processed = CZURImageProcessor.process_document_image(
                    page_src,
                    color_mode=ColorMode.COLOR_ENHANCED,
                    remove_fingers=False,
                    auto_deskew=True,
                    auto_crop=True,
                    template_config=self.template_config,
                )
                _, buf = cv2.imencode(".jpg", processed if processed is not None else page_src)
                buf.tofile(out_path)
                self._display_staged_preview(out_path)
                return
            except Exception as e:
                QMessageBox.critical(self, "Recapture Error", f"Failed to process scanner frame: {e}")
                return

        QMessageBox.information(
            self, "Scanner Offline",
            "No active video frame received from scanner device.\n\n"
            "Please ensure the CZUR scanner device is opened in Live Camera Preview."
        )

    def _on_retake_clicked(self):
        """Discards newly scanned preview to allow another capture."""
        self._clear_staged_preview()

    def _on_replace_clicked(self):
        """
        Replaces the old page image with the newly captured image after operator confirmation:
        - Maintains original page sequence and booklet info.
        - Re-runs OCR and page-number validation on the new image.
        - Updates the page's OCR result and live table.
        - Replaces without creating duplicate pages.
        """
        if not self.staged_preview_path or not os.path.exists(self.staged_preview_path):
            return

        page_idx = self.current_selected_idx
        row = page_idx - 1

        from .osm_scanner_view import StyledConfirmDialog
        confirm_dlg = StyledConfirmDialog(
            title="Confirm Page Replacement",
            headline=f"Replace Scan #{page_idx} with New Capture?",
            description=(
                f"Are you sure you want to replace Page {page_idx} with the newly captured scan?<br>"
                "This will update the page in the booklet and re-run OCR validation."
            ),
            confirm_text="Replace Page",
            cancel_text="Cancel",
            is_danger=False,
            parent=self,
        )
        if confirm_dlg.exec() != QDialog.DialogCode.Accepted:
            return

        new_img_path = self.staged_preview_path

        # 1. In-place replacement in image list
        self.live_booklet_images[row] = new_img_path

        # 2. Re-run OCR, Sequence & Duplicate Validation across booklet (matching live scanning)
        prev_pages = [r["detected_page"] for i, r in enumerate(self.page_records) if i < row and r["detected_page"] is not None]
        seq_res = PageNumberValidator.validate_page_sequence_on_scan(
            image_input=new_img_path,
            scan_idx=page_idx,
            template_config=self.template_config,
            previous_detected_pages=prev_pages
        )

        det_page = seq_res.get("detected_page")
        while len(self.live_detected_pages) <= row:
            self.live_detected_pages.append(None)
        self.live_detected_pages[row] = det_page

        # Rebuild sequence & duplicate errors across all booklet pages
        rebuilt_errors = []
        running_prev: List[int] = []
        for i_pg, img_p in enumerate(self.live_booklet_images):
            s_idx = i_pg + 1
            if i_pg == row:
                res_i = seq_res
            else:
                res_i = PageNumberValidator.validate_page_sequence_on_scan(
                    image_input=img_p,
                    scan_idx=s_idx,
                    template_config=self.template_config,
                    previous_detected_pages=list(running_prev),
                )
            d_i = res_i.get("detected_page")
            if i_pg < len(self.live_detected_pages):
                self.live_detected_pages[i_pg] = d_i
            if d_i is not None:
                running_prev.append(d_i)
            if not res_i.get("is_seq_valid", True):
                rebuilt_errors.append(res_i)

        self.live_sequence_errors = rebuilt_errors

        self.corrections_count += 1

        # Emit replacement signal to notify OSMScannerView
        self.page_replaced.emit(page_idx, new_img_path, seq_res)

        # Re-analyze all records and refresh UI
        self._analyze_pages()
        self._populate_page_table()
        self._clear_staged_preview()
        self._update_stat_badges()

        # Select the replaced row again to show new state
        for r in range(self.table_pages.rowCount()):
            item = self.table_pages.item(r, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == page_idx:
                self.table_pages.selectRow(r)
                break

        from .osm_scanner_view import StyledInfoDialog
        info_dlg = StyledInfoDialog(
            title="Page Replaced",
            headline=f"Page {page_idx} Replaced & Re-Validated",
            details_html=(
                f"<b>Detected Page Number:</b> {det_page if det_page is not None else 'None'}<br>"
                f"<b>Status:</b> {seq_res.get('status', 'OK')}<br><br>"
                "You may review other pages, or click <b>Confirm &amp; Generate PDF</b> when finished."
            ),
            ok_text="OK",
            parent=self,
        )
        info_dlg.exec()

    def _update_stat_badges(self):
        """Refreshes top valid/review stat pills and footer page summary."""
        valid_cnt = sum(1 for r in self.page_records if r["category"] == "VALID")
        issue_cnt = len(self.page_records) - valid_cnt
        self.lbl_stat_valid.setText(f"[OK] {valid_cnt} Valid")
        self.lbl_stat_issues.setText(f"[!] {issue_cnt} Need Review" if issue_cnt > 0 else "0 Need Review")
        if issue_cnt > 0:
            self.lbl_stat_issues.setStyleSheet("""
                background-color: #fffbeb;
                color: #92400e;
                font-weight: 700;
                font-size: 11.5px;
                padding: 5px 12px;
                border-radius: 9999px;
                border: 1px solid #fde68a;
            """)
        else:
            self.lbl_stat_issues.setStyleSheet("""
                background-color: #f1f5f9;
                color: #64748b;
                font-weight: 600;
                font-size: 11.5px;
                padding: 5px 12px;
                border-radius: 9999px;
                border: 1px solid #e2e8f0;
            """)
        self.lbl_bottom_summary.setText(f"Total: {len(self.page_records)} pages  •  {valid_cnt} valid  •  {issue_cnt} warnings")
        if hasattr(self, "btn_confirm_generate"):
            self.btn_confirm_generate.setEnabled(issue_cnt == 0)
            self.btn_confirm_generate.setCursor(
                Qt.CursorShape.PointingHandCursor if issue_cnt == 0 else Qt.CursorShape.ForbiddenCursor
            )
            self.btn_confirm_generate.setToolTip(
                "Confirm all pages and generate final PDF"
                if issue_cnt == 0
                else f"Cannot create PDF while {issue_cnt} page error(s) remain uncorrected."
            )

    def _on_table_context_menu(self, pos):
        """Opens right-click context menu on a row in the pages table."""
        item = self.table_pages.itemAt(pos)
        if item is None:
            return
        row = item.row()
        self.table_pages.selectRow(row)
        scan_item = self.table_pages.item(row, 0)
        if not scan_item:
            return
        scan_idx = scan_item.data(Qt.ItemDataRole.UserRole)
        if scan_idx is None:
            return
        self._show_page_row_context_menu(int(scan_idx), self.table_pages.viewport().mapToGlobal(pos))

    def _on_current_canvas_context_menu(self, pos):
        """Opens right-click context menu on the Current Page Image preview canvas."""
        if not (1 <= self.current_selected_idx <= len(self.live_booklet_images)):
            return
        self._show_page_row_context_menu(self.current_selected_idx, self.canvas_current.mapToGlobal(pos))

    def _show_page_row_context_menu(self, scan_idx: int, global_pos):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px;
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 18px 6px 10px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #f0fdfa;
                color: #0f766e;
                font-weight: 600;
            }
        """)
        act_replace = menu.addAction(f"Replace / Recapture Scan #{scan_idx}")
        act_replace.setIcon(get_svg_icon(SVG_CAMERA, "#0f766e", 14))
        act_replace.triggered.connect(lambda _chk=False, idx=scan_idx: self._focus_page_for_live_replace(idx))

        menu.addSeparator()

        act_delete = menu.addAction(f"Delete Image (Scan #{scan_idx})")
        act_delete.setIcon(get_svg_icon(SVG_TRASH, "#dc2626", 14))
        act_delete.triggered.connect(lambda _chk=False, idx=scan_idx: self.delete_page_at(idx))
        menu.exec(global_pos)

    def _focus_page_for_live_replace(self, scan_idx: int):
        """Selects scan_idx and opens the live camera feed for replacement."""
        for r in range(self.table_pages.rowCount()):
            item = self.table_pages.item(r, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == scan_idx:
                self.table_pages.selectRow(r)
                break
        self._enter_live_retake_mode()
        self._clear_staged_preview()

    def delete_page_at(self, scan_idx: int, confirm: bool = True) -> bool:
        """Deletes the specified page from this dialog and notifies the parent scanner view."""
        row = scan_idx - 1
        if not (0 <= row < len(self.live_booklet_images)):
            return False

        if confirm:
            from .osm_scanner_view import StyledConfirmDialog
            dlg = StyledConfirmDialog(
                title="Delete Scanned Image",
                headline=f"Delete Scan #{scan_idx}?",
                description="This will remove the selected image from the current booklet and draft PDF.",
                confirm_text="Delete Image",
                cancel_text="Cancel",
                is_danger=True,
                parent=self,
            )
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return False

        self.live_booklet_images.pop(row)
        if 0 <= row < len(self.live_detected_pages):
            self.live_detected_pages.pop(row)

        new_errs = []
        for err in self.live_sequence_errors:
            e_idx = err.get("scan_idx")
            if e_idx == scan_idx:
                continue
            if isinstance(e_idx, int) and e_idx > scan_idx:
                err = dict(err)
                err["scan_idx"] = e_idx - 1
            new_errs.append(err)
        self.live_sequence_errors = new_errs

        new_sides: Dict[int, Optional[str]] = {}
        for k, v in self._record_sides.items():
            if k == scan_idx:
                continue
            new_sides[(k - 1) if k > scan_idx else k] = v
        self._record_sides = new_sides

        self.page_deleted.emit(scan_idx)

        if not self.live_booklet_images:
            self._clear_staged_preview()
            self.reject()
            return True

        self._analyze_pages()
        self._populate_page_table()
        self._clear_staged_preview()
        self._update_stat_badges()

        next_row = min(row, max(0, self.table_pages.rowCount() - 1))
        if self.table_pages.rowCount() > 0:
            self.table_pages.selectRow(next_row)
        return True

    def _on_confirm_generate_clicked(self):
        """Displays final confirmation dialog offering Confirm & Generate PDF or Back to Correction."""
        issue_cnt = sum(1 for r in self.page_records if r["category"] != "VALID")
        if issue_cnt > 0:
            QMessageBox.warning(
                self,
                "Cannot Create PDF — Unresolved Errors",
                f"{issue_cnt} page error(s) remain uncorrected.\n\n"
                "PDF creation is blocked until all errors are corrected, replaced, recaptured, or deleted.",
            )
            return

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Confirm & Generate Final PDF")
        msg_box.setText(
            f"Ready to finalize Answer Booklet <b>{self.candidate_barcode}</b> ({len(self.page_records)} pages)?\n\n"
            "• Stamp candidate & tracking barcodes onto all pages\n"
            "• Assemble final PDF in designated project folder\n"
            "• Log booklet transaction in PDF Audit Records"
        )
        msg_box.setIcon(QMessageBox.Icon.Question)

        btn_confirm = msg_box.addButton("Confirm && Generate PDF", QMessageBox.ButtonRole.AcceptRole)
        btn_confirm.setStyleSheet("background-color: #0f766e; color: #ffffff; font-weight: 700; padding: 6px 18px; border-radius: 6px; border: none; font-size: 12.5px;")
        btn_back = msg_box.addButton("Back to Correction", QMessageBox.ButtonRole.RejectRole)
        btn_back.setStyleSheet("background-color: #ffffff; color: #334155; border: 1px solid #cbd5e1; padding: 6px 14px; border-radius: 6px; font-weight: 600; font-size: 12px;")

        msg_box.exec()

        if msg_box.clickedButton() == btn_confirm:
            self.chosen_action = "CONFIRM"
            self.accept()
        else:
            # Back to correction: stays in the dialog
            pass

    def done(self, result: int):
        if getattr(self, "_live_cam_timer", None) and self._live_cam_timer.isActive():
            self._live_cam_timer.stop()
        super().done(result)

    def closeEvent(self, event):
        if getattr(self, "_live_cam_timer", None) and self._live_cam_timer.isActive():
            self._live_cam_timer.stop()
        super().closeEvent(event)


# =============================================================================
# Compatibility Aliases
# =============================================================================

class BookletCompletionDialog(QDialog):
    """Compatibility wrapper that routes directly into the complete correction workflow."""

    def __init__(
        self,
        booklet_id: str,
        total_pages: int,
        scanned_pages: int,
        sequence_errors: List[dict],
        project_name: str = "",
        paper_name: str = "",
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.booklet_id = booklet_id
        self.total_pages = total_pages
        self.scanned_pages = scanned_pages
        self.sequence_errors = list(sequence_errors or [])
        self.project_name = project_name
        self.paper_name = paper_name
        self.chosen_action = "CONFIRM"

        self.setWindowTitle("Booklet Completed")
        self.setMinimumWidth(560)
        self.setModal(True)
        self.setStyleSheet("""
            QDialog {
                background-color: #f8fafc;
                color: #0f172a;
                font-family: "Outfit", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
            }
            QLabel {
                color: #0f172a;
            }
        """)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header_row = QHBoxLayout()
        has_warnings = len(self.sequence_errors) > 0
        icon_box = QFrame()
        icon_box.setFixedSize(40, 40)
        icon_box.setStyleSheet(f"""
            QFrame {{
                background-color: {'#fffbeb' if has_warnings else '#ecfdf5'};
                border: 1px solid {'#fde68a' if has_warnings else '#a7f3d0'};
                border-radius: 8px;
            }}
        """)
        ib_layout = QVBoxLayout(icon_box)
        ib_layout.setContentsMargins(0, 0, 0, 0)
        ib_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_badge = QLabel()
        icon_badge.setPixmap(get_svg_icon(SVG_ALERT_TRIANGLE if has_warnings else SVG_SHIELD_CHECK, "#d97706" if has_warnings else "#059669", 22).pixmap(22, 22))
        ib_layout.addWidget(icon_badge)
        header_row.addWidget(icon_box)

        header_text = QVBoxLayout()
        header_text.setSpacing(3)
        lbl_h = QLabel(f"<b>Booklet Completed</b> ({self.scanned_pages}/{self.total_pages} Pages)")
        lbl_h.setStyleSheet("font-size: 15px; font-weight: 700; color: #0f172a;")
        sub_parts = [f"Booklet: <b style='color: #0f766e;'>{self.booklet_id}</b>"]
        if self.project_name:
            sub_parts.append(f"Project: <b style='color: #0f172a;'>{self.project_name}</b>")
        if self.paper_name:
            sub_parts.append(f"Paper: <b style='color: #0f172a;'>{self.paper_name}</b>")
        lbl_sub = QLabel(" &nbsp;•&nbsp; ".join(sub_parts))
        lbl_sub.setStyleSheet("font-size: 12px; color: #64748b;")
        header_text.addWidget(lbl_h)
        header_text.addWidget(lbl_sub)
        header_row.addLayout(header_text, 1)
        layout.addLayout(header_row)

        prompt_box = QFrame()
        prompt_box.setStyleSheet("background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px;")
        pb_layout = QVBoxLayout(prompt_box)
        pb_layout.setSpacing(6)
        q_lbl = QLabel("<b>Have all pages been scanned and validated correctly?</b>")
        q_lbl.setStyleSheet("font-size: 13px; color: #0f172a;")
        pb_layout.addWidget(q_lbl)
        if has_warnings:
            w_lbl = QLabel(
                f"⚠ {len(self.sequence_errors)} page error(s) detected. "
                "PDF cannot be created until all errors are resolved — click 'Correct a Page' to fix them."
            )
            w_lbl.setWordWrap(True)
            w_lbl.setStyleSheet("color: #92400e; font-size: 11.5px; font-weight: 600; background-color: #fffbeb; border: 1px solid #fde68a; border-radius: 6px; padding: 6px 10px;")
            pb_layout.addWidget(w_lbl)
        layout.addWidget(prompt_box)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        self.btn_correct_page = QPushButton("Correct a Page")
        self.btn_correct_page.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_correct_page.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #d97706;
                border: 1px solid #fde68a;
                font-weight: 700;
                font-size: 12.5px;
                padding: 8px 18px;
                border-radius: 6px;
                min-height: 36px;
            }
            QPushButton:hover {
                background-color: #fffbeb;
                border-color: #d97706;
            }
        """)
        self.btn_correct_page.clicked.connect(self._on_correct_clicked)
        btn_row.addWidget(self.btn_correct_page)

        self.btn_confirm_continue = QPushButton("Confirm & Continue")
        self.btn_confirm_continue.setIcon(get_svg_icon(SVG_SHIELD_CHECK, "#ffffff", 16))
        self.btn_confirm_continue.setCursor(
            Qt.CursorShape.ForbiddenCursor if has_warnings else Qt.CursorShape.PointingHandCursor
        )
        self.btn_confirm_continue.setEnabled(not has_warnings)
        if has_warnings:
            self.btn_confirm_continue.setToolTip("Resolve all page errors before creating PDF")
        self.btn_confirm_continue.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                font-weight: 700;
                font-size: 13px;
                padding: 8px 20px;
                border-radius: 6px;
                border: none;
                min-height: 36px;
            }
            QPushButton:hover {
                background-color: #0d9488;
            }
            QPushButton:pressed {
                background-color: #115e59;
            }
            QPushButton:disabled {
                background-color: #cbd5e1;
                color: #64748b;
            }
        """)
        self.btn_confirm_continue.clicked.connect(self._on_confirm_clicked)
        btn_row.addWidget(self.btn_confirm_continue)

        layout.addLayout(btn_row)

    def _on_confirm_clicked(self):
        self.chosen_action = "CONFIRM"
        self.accept()

    def _on_correct_clicked(self):
        self.chosen_action = "CORRECT"
        self.accept()


# Alias for backward compatibility
PageCorrectionWorkflowDialog = PostScanningCorrectionDialog
