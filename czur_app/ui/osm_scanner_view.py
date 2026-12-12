"""
OSM Scanner View - Full Examination Booklet Verification & Digitization Manager
Provides:
- Project Configuration Dashboard (Project, Subject Code, Template, Barcode, Paper Code, Input/Output Folders, OCR Flags)
- Interactive Visual Template Creator (Margins, Page Number OCR, Barcode ROI, Blur Masking, Skip Pages, Range)
- Barcode Generator & Dynamic Page Incorporator (Positions, Code128/QR, Dynamic Patterns)
- Direct PDF Generation Pipeline & Hot-Folder Automation
- Live Booklet Scanning Assistant & Camera Feed Integration
- PDF Audit Records & Traceability
"""

import csv
import datetime
import hashlib
import logging
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
from typing import Dict, Any, List, Optional, Union, Tuple

logger = logging.getLogger("OSM_ScannerView")

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QThread, QSettings, QSize
from PyQt6.QtGui import QIcon, QColor, QFont, QPixmap, QImage
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QSpinBox, QCheckBox, QTabWidget,
    QGroupBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QFileDialog, QMessageBox, QProgressBar, QTextEdit, QSplitter,
    QDialog, QFormLayout, QFrame, QScrollArea, QStackedWidget,
    QGraphicsDropShadowEffect, QApplication, QStyle, QSizePolicy,
    QInputDialog
)

try:
    from PyQt6.QtPdf import QPdfDocument
    from PyQt6.QtPdfWidgets import QPdfView
except ImportError:
    QPdfDocument = None
    QPdfView = None

from database.connection import get_db_connection
from database.db_config import get_output_drive, has_explicit_output_drive, normalize_output_drive
from services.file_loader import FileLoader
from services.barcode_reader import BarcodeReader
from services.page_number_validator import PageNumberValidator
from services.watcher import HotFolderWatcher
from services.auth_manager import auth_manager
from utils.pdf_generator import PDFGenerator
from czur_app.czur_image_processor import CZURImageProcessor
from ..theme import (
    CHEVRON_DOWN_DARK, CHEVRON_DOWN_DARK_HOVER, CHEVRON_DOWN_DARK_DISABLED,
    CHEVRON_DOWN_LIGHT, CHEVRON_DOWN_LIGHT_HOVER, CHEVRON_DOWN_LIGHT_DISABLED
)
from .visual_template_editor import VisualTemplateEditorDialog
from .barcode_config_dialog import BarcodeConfigDialog, BlankZeroSpinBox
from services.table_service import TableService
from .table_pagination import TablePaginationWidget, PaginatedTableContainer
from .web_page_header import WebPageHeaderWidget, WebSubTabToolbar
from .icons import (
    get_svg_icon, SVG_DASHBOARD, SVG_FOLDER, SVG_PLAY_SCAN, SVG_AUDIT,
    SVG_SHIELD_CHECK, SVG_FILE_CODE, SVG_BARCODE, SVG_LAYOUT, SVG_KEY,
    SVG_BOOKLET, SVG_CAMERA, SVG_GALLERY, SVG_OCR, SVG_CONSOLE,
    SVG_USER_SHIELD, SVG_REFRESH, SVG_SETTINGS, SVG_DATABASE, SVG_SEARCH,
    SVG_PLUS, SVG_SAVE, SVG_CHEVRON_DOWN, SVG_CHEVRON_RIGHT, SVG_CHEVRON_LEFT,
    SVG_TRASH, SVG_EDIT, SVG_CHECK, SVG_EYE, SVG_USER,
    SVG_CIRCLE_DOT, SVG_ALERT_TRIANGLE, SVG_CHECK_CIRCLE, SVG_ARROW_LEFT,
    SVG_SQUARE, SVG_FILE_TEXT
)

_ASSETS_DIR = (pathlib.Path(__file__).parent.parent / "assets").resolve().as_posix()
SPINBOX_STYLE = f"""
    QSpinBox {{
        background-color: #ffffff;
        border: 1px solid #cbd5e1;
        border-radius: 6px;
        padding-left: 4px;
        padding-right: 20px;
        font-size: 12.5px;
        font-weight: 600;
        color: #1e293b;
    }}
    QSpinBox:focus {{
        border: 1.5px solid #0f766e;
    }}
    QSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 16px;
        height: 13px;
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
    QSpinBox::up-arrow:hover {{
        image: url({_ASSETS_DIR}/spin_arrow_up_hover.svg);
    }}
    QSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 16px;
        height: 13px;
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
    QSpinBox::down-arrow:hover {{
        image: url({_ASSETS_DIR}/spin_arrow_down_hover.svg);
    }}
"""


# =============================================================================
# Worker Threads
# =============================================================================
class BatchWorker(QThread):
    progress = pyqtSignal(int, int, str)
    booklet_finished = pyqtSignal(dict)
    finished_all = pyqtSignal(int, int)

    def __init__(
        self,
        input_folder: str,
        output_folder: str,
        project_name: str,
        barcode_prefix: str,
        template_config: dict,
        barcode_config: Optional[dict] = None,
        validate_pages: bool = True,
        project_id: Optional[Union[str, int]] = None,
        paper_id: Optional[Union[str, int]] = None,
        dpi: Optional[int] = None,
        quality: Optional[int] = None,
        brightness: Optional[int] = None,
        bundle_no: Optional[str] = None,
        user_id: Optional[int] = None
    ):
        super().__init__()
        self.input_folder = input_folder
        self.output_folder = output_folder
        self.project_name = project_name
        self.barcode_prefix = barcode_prefix
        self.template_config = template_config
        self.barcode_config = barcode_config or {}
        self.validate_pages = validate_pages
        self.project_id = str(project_id) if project_id is not None else project_name
        self.paper_id = str(paper_id) if paper_id is not None else None
        self.dpi = dpi
        self.quality = quality
        self.brightness = brightness
        self.bundle_no = bundle_no
        self.user_id = user_id

    def run(self):
        booklets = FileLoader.scan_batch_directory(self.input_folder)
        total = len(booklets)
        valid_count = 0
        failed_count = 0

        for idx, b in enumerate(booklets):
            self.progress.emit(idx + 1, total, f"Processing {b['booklet_name']} ({idx + 1}/{total})...")
            success, msg, val_rep, pdf_rep = PDFGenerator.generate_pdf_per_folder_with_page_validation(
                input_folder=b["folder_path"],
                output_folder=self.output_folder,
                project_name=self.project_name,
                barcode_prefix=self.barcode_prefix,
                template_config=self.template_config,
                barcode_config=self.barcode_config,
                validate_page_numbers=self.validate_pages,
                project_id=self.project_id,
                paper_id=self.paper_id,
                dpi=self.dpi,
                quality=self.quality,
                brightness=self.brightness,
                bundle_no=self.bundle_no,
                user_id=self.user_id
            )
            if success:
                valid_count += 1
            else:
                failed_count += 1

            self.booklet_finished.emit({
                "booklet_name": b["booklet_name"],
                "folder_path": b["folder_path"],
                "success": success,
                "message": msg,
                "validation_report": val_rep,
                "pdf_report": pdf_rep
            })


class DirectPDFWorker(QThread):
    """Worker thread to generate booklet PDFs with template crop, blur mask, and barcodes."""
    progress = pyqtSignal(int, int, str)
    finished = pyqtSignal(int, list, str, dict)  # success_count, error_messages, target_out, tpl
    failed = pyqtSignal(str)

    def __init__(
        self,
        booklets: list,
        output_folder: str,
        project_name: str,
        barcode_prefix: str,
        template_config: dict,
        barcode_config: dict,
        validate_pages: bool,
        project_id: str,
        paper_id: Optional[str] = None,
        dpi: Optional[int] = None,
        quality: Optional[int] = None,
        brightness: Optional[int] = None,
        bundle_no: Optional[str] = None,
        user_id: Optional[int] = None,
        parent=None
    ):
        super().__init__(parent)
        self.booklets = booklets
        self.output_folder = output_folder
        self.project_name = project_name
        self.barcode_prefix = barcode_prefix
        self.template_config = template_config
        self.barcode_config = barcode_config
        self.validate_pages = validate_pages
        self.project_id = str(project_id)
        self.paper_id = str(paper_id) if paper_id is not None else None
        self.dpi = dpi
        self.quality = quality
        self.brightness = brightness
        self.bundle_no = bundle_no
        self.user_id = user_id
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        try:
            total = len(self.booklets)
            success_count = 0
            error_messages = []

            for idx, b in enumerate(self.booklets):
                if self._is_cancelled:
                    break

                b_name = b.get("booklet_name", f"Booklet_{idx+1}")
                self.progress.emit(
                    idx,
                    total,
                    f"Processing '{b_name}' ({idx + 1}/{total})...\nApplying confidential blur mask, sequence check & barcode stamping."
                )
                success, msg, val_rep, pdf_rep = PDFGenerator.generate_pdf_per_folder_with_page_validation(
                    input_folder=b["folder_path"],
                    output_folder=self.output_folder,
                    project_name=self.project_name,
                    barcode_prefix=self.barcode_prefix,
                    template_config=self.template_config,
                    barcode_config=self.barcode_config,
                    validate_page_numbers=self.validate_pages,
                    project_id=self.project_id,
                    paper_id=self.paper_id,
                    dpi=self.dpi,
                    quality=self.quality,
                    brightness=self.brightness,
                    bundle_no=self.bundle_no,
                    user_id=self.user_id
                )
                if success:
                    success_count += 1
                else:
                    error_messages.append(f"{b_name}: {msg}")

            target_out = OSMScannerView._resolve_pdf_output_dir(
                self.output_folder, self.project_id, self.paper_id or 1
            )

            self.finished.emit(success_count, error_messages, target_out, self.template_config)
        except Exception as e:
            self.failed.emit(str(e))


class BundleNumberPromptDialog(QDialog):
    """Modal prompt requiring operators to enter a physical Bundle Number before starting scanning."""

    def __init__(
        self,
        initial_bundle: str = "",
        context_text: str = "",
        confirm_text: str = "Start Scanning",
        parent: Optional[QWidget] = None,
        validator=None,
    ):
        super().__init__(parent)
        self._validator = validator
        self.setWindowTitle("Bundle Number Required")
        self.setMinimumSize(460, 210)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)
        self.setStyleSheet("""
            QDialog {
                background-color: #ffffff;
                border: 1px solid #e2e8e6;
                border-radius: 8px;
            }
            QLabel {
                background: transparent;
                color: #111827;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        lbl_head = QLabel("Enter Bundle Number Before Scanning")
        lbl_head.setStyleSheet("font-size: 15px; font-weight: 800; color: #0f172a;")
        layout.addWidget(lbl_head)

        if context_text:
            lbl_desc = QLabel(context_text)
            lbl_desc.setWordWrap(True)
            lbl_desc.setStyleSheet("font-size: 12px; color: #475569;")
            layout.addWidget(lbl_desc)

        lbl_field = QLabel("Bundle Number *")
        lbl_field.setStyleSheet("font-size: 12px; font-weight: 700; color: #1e293b;")
        layout.addWidget(lbl_field)

        self.txt_bundle = QLineEdit(initial_bundle)
        self.txt_bundle.setPlaceholderText("e.g. BND-01 or 101")
        self.txt_bundle.setFixedHeight(36)
        self.txt_bundle.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                color: #111827;
                border: 1.5px solid #cbd5e1;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 13px;
                font-weight: 600;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_bundle.returnPressed.connect(self._on_confirm)
        layout.addWidget(self.txt_bundle)

        self.lbl_error = QLabel("")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        self.lbl_error.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #dc2626;")
        layout.addWidget(self.lbl_error)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setFixedHeight(34)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #f8fafc;
                color: #334155;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 6px 16px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #f1f5f9; }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton(confirm_text)
        self.btn_confirm.setFixedHeight(34)
        self.btn_confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_confirm.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 6px 18px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #0d655e; }
        """)
        self.btn_confirm.clicked.connect(self._on_confirm)
        btn_row.addWidget(self.btn_confirm)
        layout.addLayout(btn_row)

        self.txt_bundle.setFocus()

    def _on_confirm(self):
        val = self.txt_bundle.text().strip()
        if not val:
            self.lbl_error.setText("Bundle Number is required. Please enter a Bundle Number to continue.")
            self.lbl_error.setVisible(True)
            self.txt_bundle.setFocus()
            return
        if callable(self._validator):
            err_msg = self._validator(val)
            if isinstance(err_msg, str) and err_msg.strip():
                self.lbl_error.setText(err_msg.strip())
                self.lbl_error.setVisible(True)
                self.txt_bundle.setFocus()
                self.txt_bundle.selectAll()
                return
        self.accept()

    @property
    def bundle_no(self) -> str:
        return self.txt_bundle.text().strip()


class StyledConfirmDialog(QDialog):
    """
    High-contrast, dark-slate styled modal confirmation dialog.
    Eliminates native Windows white boxes, prevents text clipping, and matches the app design.
    """
    def __init__(
        self,
        title: str,
        headline: str,
        description: str,
        confirm_text: str = "Confirm",
        cancel_text: str = "Cancel",
        is_danger: bool = False,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(480, 195)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)
        self.setStyleSheet("""
            QDialog {
                background-color: #ffffff;
                border: 1px solid #e2e8e6;
                border-radius: 8px;
            }
            QLabel {
                background: transparent;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 18)
        layout.setSpacing(14)

        row = QHBoxLayout()
        row.setSpacing(14)

        icon_lbl = QLabel()
        icon_svg = SVG_AUDIT if is_danger else SVG_SHIELD_CHECK
        icon_color = "#ef4444" if is_danger else "#0f766e"
        icon_lbl.setPixmap(get_svg_icon(icon_svg, icon_color, 32).pixmap(32, 32))
        icon_lbl.setFixedSize(36, 36)
        row.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)

        lbl_head = QLabel(headline)
        lbl_head.setStyleSheet("color: #111827; font-size: 15px; font-weight: bold;")
        text_col.addWidget(lbl_head)

        lbl_desc = QLabel(description)
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("color: #4b5563; font-size: 12px; line-height: 1.4;")
        text_col.addWidget(lbl_desc)

        row.addLayout(text_col, 1)
        layout.addLayout(row)

        layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        btn_cancel = QPushButton(cancel_text)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #374151;
                font-weight: 600;
                font-size: 12px;
                padding: 7px 18px;
                border-radius: 6px;
                border: 1px solid #d1d5db;
                min-width: 110px;
            }
            QPushButton:hover {
                background-color: #f9fafb;
                border-color: #9ca3af;
            }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_confirm = QPushButton(confirm_text)
        btn_confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_bg = "#dc2626" if is_danger else "#0f766e"
        confirm_hover = "#b91c1c" if is_danger else "#065f46"
        btn_confirm.setStyleSheet(f"""
            QPushButton {{
                background-color: {confirm_bg};
                color: #ffffff;
                font-weight: bold;
                font-size: 12px;
                padding: 7px 20px;
                border-radius: 6px;
                border: none;
                min-width: 110px;
            }}
            QPushButton:hover {{
                background-color: {confirm_hover};
            }}
        """)
        btn_confirm.clicked.connect(self.accept)
        btn_row.addWidget(btn_confirm)

        layout.addLayout(btn_row)
        self.adjustSize()
        self.resize(480, max(195, self.sizeHint().height()))


class StyledInfoDialog(QDialog):
    """
    Modern styled information/summary dialog with crisp SVG header and full-height
    word-wrapped details that never clip multi-line paths or metadata.
    """
    def __init__(
        self,
        title: str,
        headline: str,
        details_html: str,
        ok_text: str = "OK",
        is_error: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("styledInfoDialog")
        self.setWindowTitle(title)
        self.setMinimumWidth(540)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)
        self.setStyleSheet("""
            QDialog#styledInfoDialog {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
            }
            QDialog#styledInfoDialog QLabel {
                background: transparent;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        hdr = QHBoxLayout()
        hdr.setSpacing(14)

        icon_lbl = QLabel()
        icon_svg = SVG_AUDIT if is_error else SVG_SHIELD_CHECK
        icon_color = "#dc2626" if is_error else "#0f766e"
        icon_lbl.setPixmap(get_svg_icon(icon_svg, icon_color, 34).pixmap(34, 34))
        icon_lbl.setFixedSize(38, 38)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        hdr.addWidget(icon_lbl)

        lbl_head = QLabel(headline)
        lbl_head.setWordWrap(True)
        lbl_head.setStyleSheet("color: #0f172a; font-size: 16px; font-weight: 700;")
        hdr.addWidget(lbl_head, 1)
        layout.addLayout(hdr)

        details_frame = QFrame()
        details_frame.setStyleSheet(
            "QFrame { background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }"
        )
        df_layout = QVBoxLayout(details_frame)
        df_layout.setContentsMargins(14, 12, 14, 12)

        lbl_details = QLabel(details_html)
        lbl_details.setWordWrap(True)
        lbl_details.setTextFormat(Qt.TextFormat.RichText)
        lbl_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl_details.setStyleSheet("color: #334155; font-size: 12.5px; line-height: 1.5; border: none;")
        df_layout.addWidget(lbl_details)
        layout.addWidget(details_frame)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_ok = QPushButton(ok_text)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.setDefault(True)
        btn_bg = "#dc2626" if is_error else "#0f766e"
        btn_hover = "#b91c1c" if is_error else "#065f46"
        btn_ok.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_bg};
                color: #ffffff;
                font-weight: 700;
                font-size: 12.5px;
                padding: 8px 26px;
                border-radius: 6px;
                border: none;
                min-width: 110px;
            }}
            QPushButton:hover {{
                background-color: {btn_hover};
            }}
        """)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

        self.adjustSize()
        self.resize(max(540, self.sizeHint().width()), max(230, self.sizeHint().height()))


class PDFProcessingLoaderDialog(QDialog):
    """
    Sleek, modern frameless loader dialog with glowing borders,
    translucent background, custom progress indicator, and zero white artifacts.
    """
    def __init__(self, parent=None, title="Creating PDF Document"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setFixedSize(560, 240)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        # Outer root layout (for drop shadow padding)
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(14, 14, 14, 14)

        # Main Card Container
        self.card = QFrame()
        self.card.setObjectName("loaderCard")
        self.card.setStyleSheet("""
            QFrame#loaderCard {
                background-color: #ffffff;
                border: 1.5px solid #0f766e;
                border-radius: 16px;
            }
            QLabel {
                background: transparent;
                background-color: transparent;
                color: #111827;
            }
        """)

        # Soft drop shadow
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setColor(QColor(0, 0, 0, 40))
        shadow.setOffset(0, 8)
        self.card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(24, 20, 24, 20)
        card_layout.setSpacing(14)

        # Header: Icon Badge + Titles + Percentage
        header_row = QHBoxLayout()
        header_row.setSpacing(14)

        # Circular Icon Badge
        self.icon_badge = QLabel()
        self.icon_badge.setPixmap(get_svg_icon(SVG_AUDIT, "#0f766e", 24).pixmap(24, 24))
        self.icon_badge.setFixedSize(46, 46)
        self.icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_badge.setStyleSheet("""
            background-color: #f0fdf4;
            border: 1px solid #ccfbf1;
            border-radius: 23px;
        """)
        header_row.addWidget(self.icon_badge)

        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(2)
        self.lbl_title = QLabel("Creating PDF Document...")
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #111827; background: transparent;")

        self.lbl_subtitle = QLabel("Applying template crop margins, confidential blur mask & barcode.")
        self.lbl_subtitle.setStyleSheet("font-size: 11px; color: #6b7280; background: transparent;")
        self.lbl_subtitle.setWordWrap(True)
        title_vbox.addWidget(self.lbl_title)
        title_vbox.addWidget(self.lbl_subtitle)
        header_row.addLayout(title_vbox, 1)

        # Percentage Pill
        self.lbl_pct = QLabel("0%")
        self.lbl_pct.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_pct.setStyleSheet("""
            background-color: #f0fdf4;
            color: #0f766e;
            font-weight: 700;
            font-size: 12px;
            padding: 5px 12px;
            border-radius: 12px;
            border: 1px solid #ccfbf1;
            min-width: 42px;
        """)
        header_row.addWidget(self.lbl_pct)

        card_layout.addLayout(header_row)

        # Progress Bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setTextVisible(False)  # Clean modern line without centered text
        self.progress_bar.setRange(0, 0)  # Marquee by default
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: #e2e8e6;
                border: none;
                border-radius: 3px;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #0f766e);
                border-radius: 3px;
            }
        """)
        card_layout.addWidget(self.progress_bar)

        # Status Pill Box
        status_box = QFrame()
        status_box.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #e2e8e6;
                border-radius: 8px;
            }
        """)
        status_layout = QHBoxLayout(status_box)
        status_layout.setContentsMargins(12, 8, 12, 8)
        status_layout.setSpacing(8)

        lbl_step_icon = QLabel("")
        lbl_step_icon.setStyleSheet("font-size: 13px; background: transparent;")
        status_layout.addWidget(lbl_step_icon)

        self.lbl_status = QLabel("Initializing PDF generation pipeline, please wait...")
        self.lbl_status.setStyleSheet("color: #cbd5e1; font-size: 11px; font-weight: 500; background: transparent;")
        self.lbl_status.setWordWrap(True)
        status_layout.addWidget(self.lbl_status, 1)

        card_layout.addWidget(status_box)

        root_layout.addWidget(self.card)

    def showEvent(self, event):
        super().showEvent(event)
        if self.parent() and self.parent().window():
            p_geo = self.parent().window().geometry()
            x = p_geo.x() + (p_geo.width() - self.width()) // 2
            y = p_geo.y() + (p_geo.height() - self.height()) // 2
            self.move(max(10, x), max(10, y))

    def set_status(self, text: str, current: Optional[int] = None, total: Optional[int] = None):
        clean_text = text.replace("\n", " — ")
        self.lbl_status.setText(clean_text)
        if current is not None and total is not None and total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(current)
            pct = int((current / float(total)) * 100)
            self.lbl_pct.setText(f"{pct}%")
        else:
            self.progress_bar.setRange(0, 0)
            self.lbl_pct.setText("Active")


class LiveScanPageWorker(QThread):
    page_analyzed = pyqtSignal(dict)

    def __init__(
        self,
        row: int,
        scan_idx: int,
        image_path: str,
        template_config: dict,
        skip_count: int,
        total_exp: int,
        previous_detected_pages: Optional[List[int]] = None
    ):
        super().__init__()
        self.row = row
        self.scan_idx = scan_idx
        self.image_path = image_path
        self.template_config = template_config or {}
        self.skip_count = skip_count
        self.total_exp = total_exp
        self.previous_detected_pages = list(previous_detected_pages or [])

    def run(self):
        candidate_bc = None
        if self.scan_idx == 1 and bool(self.template_config.get("has_barcode", True)):
            try:
                bc_res = BarcodeReader.read_barcode_from_image(self.image_path, roi=self.template_config.get("barcode_dimensions"))
                if bc_res.get("success"):
                    candidate_bc = bc_res.get("barcode")
            except Exception:
                pass

        try:
            seq_res = PageNumberValidator.validate_page_sequence_on_scan(
                image_input=self.image_path,
                scan_idx=self.scan_idx,
                template_config=self.template_config,
                previous_detected_pages=self.previous_detected_pages
            )
        except Exception as e:
            seq_res = {
                "scan_idx": self.scan_idx,
                "is_skipped": False,
                "expected_page": self.scan_idx - self.skip_count,
                "detected_page": None,
                "raw_text": f"Error: {e}",
                "confidence": 0.0,
                "is_seq_valid": False,
                "status": f"Error: {e}",
                "seq_error_type": "ERROR",
                "details": str(e)
            }

        self.page_analyzed.emit({
            "row": self.row,
            "scan_idx": self.scan_idx,
            "det_page": seq_res.get("detected_page"),
            "exp_page": seq_res.get("expected_page"),
            "raw_text": seq_res.get("raw_text", ""),
            "conf": seq_res.get("confidence", 0.0),
            "status": seq_res.get("status", ""),
            "is_seq_valid": seq_res.get("is_seq_valid", True),
            "seq_error_type": seq_res.get("seq_error_type"),
            "details": seq_res.get("details", ""),
            "is_skipped": seq_res.get("is_skipped", False),
            "candidate_bc": candidate_bc,
            "total_exp": self.total_exp,
            "image_path": self.image_path
        })


class BookletSequenceBatchWorker(QThread):
    """
    Background worker thread that verifies the complete booklet's page sequence in batch
    once all pages are captured or when operator completes the answer book.
    """
    page_verified = pyqtSignal(dict)
    verification_finished = pyqtSignal(dict)

    def __init__(
        self,
        image_paths: List[str],
        template_config: dict,
        skip_count: int,
        total_exp: int
    ):
        super().__init__()
        self.image_paths = list(image_paths)
        self.template_config = dict(template_config or {})
        self.skip_count = skip_count
        self.total_exp = total_exp

    def run(self):
        detected_pages: List[Optional[int]] = []
        errors: List[dict] = []
        page_results: List[dict] = []
        candidate_bc = None
        fp_history: List[Optional[Any]] = []
        try:
            from czur_app.czur_image_processor import CZURImageProcessor
        except Exception:
            CZURImageProcessor = None

        for idx, img_path in enumerate(self.image_paths):
            scan_idx = idx + 1
            if scan_idx == 1 and bool(self.template_config.get("has_barcode", True)):
                try:
                    bc_res = BarcodeReader.read_barcode_from_image(img_path, roi=self.template_config.get("barcode_dimensions"))
                    if bc_res.get("success"):
                        candidate_bc = bc_res.get("barcode")
                except Exception:
                    pass

            prev_detected = detected_pages[self.skip_count:] if len(detected_pages) > self.skip_count else []
            try:
                seq_res = PageNumberValidator.validate_page_sequence_on_scan(
                    image_input=img_path,
                    scan_idx=scan_idx,
                    template_config=self.template_config,
                    previous_detected_pages=prev_detected
                )
            except Exception as e:
                seq_res = {
                    "scan_idx": scan_idx,
                    "is_skipped": False,
                    "expected_page": scan_idx - self.skip_count,
                    "detected_page": None,
                    "raw_text": f"Error: {e}",
                    "confidence": 0.0,
                    "is_seq_valid": False,
                    "status": f"Error: {e}",
                    "seq_error_type": "ERROR",
                    "details": str(e)
                }

            # Strict visual duplicate check across all prior pages in booklet (even when OCR is off/skipped/unreadable)
            curr_fp = None
            vis_dup_orig_idx = None
            det_p_curr = seq_res.get("detected_page")
            curr_is_skip = bool(seq_res.get("is_skipped", False))
            if CZURImageProcessor is not None and img_path:
                fp_img = CZURImageProcessor._load_image_for_fingerprint(img_path)
                curr_fp = CZURImageProcessor.compute_frame_fingerprint(fp_img) if fp_img is not None else None
                if curr_fp is not None:
                    for prev_i, prev_fp in enumerate(fp_history):
                        if prev_fp is None:
                            continue
                        prev_det = detected_pages[prev_i] if prev_i < len(detected_pages) else None
                        prev_is_skip = (prev_i + 1) <= self.skip_count
                        if det_p_curr is not None and prev_det is not None and str(det_p_curr) != str(prev_det):
                            continue
                        if curr_is_skip != prev_is_skip and (det_p_curr is not None or prev_det is not None):
                            continue
                        is_vis_match, _ = CZURImageProcessor.are_fingerprints_duplicate(curr_fp, prev_fp)
                        if is_vis_match:
                            vis_dup_orig_idx = prev_i
                            break
            fp_history.append(curr_fp)

            if vis_dup_orig_idx is not None and seq_res.get("seq_error_type") != "DUPLICATE":
                seq_res["is_seq_valid"] = False
                seq_res["seq_error_type"] = "DUPLICATE"
                seq_res["status"] = f"✖ Duplicate Scan (Identical to Scan #{vis_dup_orig_idx + 1})"
                seq_res["details"] = f"This image visually duplicates Scan #{vis_dup_orig_idx + 1}."

            det_p = seq_res.get("detected_page")
            detected_pages.append(det_p)

            res_dict = {
                "row": idx,
                "scan_idx": scan_idx,
                "det_page": det_p,
                "exp_page": seq_res.get("expected_page"),
                "raw_text": seq_res.get("raw_text", ""),
                "conf": seq_res.get("confidence", 0.0),
                "status": seq_res.get("status", ""),
                "is_seq_valid": seq_res.get("is_seq_valid", True),
                "seq_error_type": seq_res.get("seq_error_type"),
                "details": seq_res.get("details", ""),
                "is_skipped": seq_res.get("is_skipped", False),
                "candidate_bc": candidate_bc,
                "total_exp": self.total_exp,
                "image_path": img_path
            }
            if not seq_res.get("is_seq_valid", True) and seq_res.get("seq_error_type"):
                errors.append(res_dict)

            page_results.append(res_dict)
            self.page_verified.emit(res_dict)

        self.verification_finished.emit({
            "is_valid": (len(errors) == 0),
            "errors": errors,
            "detected_pages": detected_pages,
            "page_results": page_results,
            "candidate_bc": candidate_bc,
            "total_pages": len(self.image_paths)
        })


class LivePdfWorker(QThread):
    """
    Background worker thread that compiles or appends scanned pages into the live draft PDF
    without blocking the camera preview or scanning UI.
    """
    pdf_completed = pyqtSignal(dict)

    def __init__(
        self,
        image_paths: List[str],
        output_pdf_path: str,
        row: int,
        scan_idx: int,
        template_config: Optional[dict] = None,
        barcode_config: Optional[dict] = None,
        skip_brightness_paths: Optional[set] = None
    ):
        super().__init__()
        self.image_paths = list(image_paths)
        self.output_pdf_path = output_pdf_path
        self.row = row
        self.scan_idx = scan_idx
        self.template_config = template_config
        self.barcode_config = barcode_config
        self.skip_brightness_paths = skip_brightness_paths

    def run(self):
        err = ""
        success = False
        try:
            from utils.pdf_generator import PDFGenerator
            success = PDFGenerator.assemble_pdf_from_images(
                image_paths=self.image_paths,
                output_pdf_path=self.output_pdf_path,
                barcode_value=None,
                stamp_barcode=False,
                inbuilt_barcode=None,
                template_config=self.template_config,
                barcode_config=self.barcode_config,
                skip_brightness_paths=self.skip_brightness_paths,
                preprocessed=True
            )
        except Exception as e:
            success = False
            err = str(e)

        self.pdf_completed.emit({
            "success": success,
            "row": self.row,
            "scan_idx": self.scan_idx,
            "pages_so_far": len(self.image_paths),
            "error": err
        })


# =============================================================================
# Master Management Dialogs
# =============================================================================
class SubjectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add / Edit Subject Code")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("e.g. Computer Science & Engineering")
        self.txt_code = QLineEdit()
        self.txt_code.setPlaceholderText("e.g. CS-201 or TSTE85F")

        form.addRow("Subject Name:*", self.txt_name)
        form.addRow("Subject Code:*", self.txt_code)
        layout.addLayout(form)

        btn_box = QHBoxLayout()
        btn_save = QPushButton("Save Subject")
        btn_save.setStyleSheet("background-color: #10b981; color: white; font-weight: bold; padding: 6px 14px;")
        btn_save.clicked.connect(self._save)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)

        btn_box.addStretch()
        btn_box.addWidget(btn_cancel)
        btn_box.addWidget(btn_save)
        layout.addLayout(btn_box)

    def _save(self):
        name = self.txt_name.text().strip()
        code = self.txt_code.text().strip()
        if not name or not code:
            QMessageBox.warning(self, "Validation", "Subject Name and Subject Code are both required.")
            return
        db = get_db_connection()
        db.save_subject(name, code)
        self.accept()


class PaperCodeDialog(QDialog):
    def __init__(self, parent=None, project_id: Optional[int] = None):
        super().__init__(parent)
        self.project_id = project_id
        self.created_project_paper_id = None
        self.setWindowTitle("Add / Edit Paper Code")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.txt_code = QLineEdit()
        self.txt_code.setPlaceholderText("e.g. 1R1194 or 2K9041")
        self.txt_desc = QLineEdit()
        self.txt_desc.setPlaceholderText("e.g. Monitored didactic knowledge user")

        form.addRow("Paper Code:*", self.txt_code)
        form.addRow("Paper Description:*", self.txt_desc)
        layout.addLayout(form)

        btn_box = QHBoxLayout()
        btn_save = QPushButton("Save Paper Code")
        btn_save.setStyleSheet("background-color: #10b981; color: white; font-weight: bold; padding: 6px 14px;")
        btn_save.clicked.connect(self._save)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)

        btn_box.addStretch()
        btn_box.addWidget(btn_cancel)
        btn_box.addWidget(btn_save)
        layout.addLayout(btn_box)

    def _save(self):
        code = self.txt_code.text().strip()
        desc = self.txt_desc.text().strip()
        if not code or not desc:
            QMessageBox.warning(self, "Validation", "Paper Code and Description are both required.")
            return
        db = get_db_connection()
        self.created_project_paper_id = db.save_paper_code(code, desc, project_id=self.project_id)
        self.accept()


class ProjectDialog(QDialog):
    def __init__(self, project_data: Optional[Dict[str, Any]] = None, parent=None):
        super().__init__(parent)
        self.project_data = project_data
        self.setWindowTitle("Edit Examination Project" if project_data else "Create New Examination Project")
        self.setMinimumWidth(440)
        self.created_project_id = project_data.get("ProjectId") if project_data else None
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("e.g. TestProject_2A098090")
        if project_data:
            self.txt_name.setText(str(project_data.get("ProjectName") or ""))

        self.txt_desc = QLineEdit()
        self.txt_desc.setPlaceholderText("e.g. Semester End Examination 2026")
        if project_data:
            self.txt_desc.setText(str(project_data.get("Description") or ""))

        self.chk_active = QCheckBox("Active Project")
        is_act = bool(project_data.get("IsActive", project_data.get("Status", 1))) if project_data else True
        self.chk_active.setChecked(is_act)

        form.addRow("Project Name:*", self.txt_name)
        form.addRow("Description:", self.txt_desc)
        form.addRow("Status:", self.chk_active)
        layout.addLayout(form)

        btn_box = QHBoxLayout()
        btn_save = QPushButton("Update Project" if project_data else "Save Project")
        btn_save.setStyleSheet("background-color: #0f766e; color: white; font-weight: bold; padding: 6px 14px; border-radius: 6px;")
        btn_save.clicked.connect(self._save)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)

        btn_box.addStretch()
        btn_box.addWidget(btn_cancel)
        btn_box.addWidget(btn_save)
        layout.addLayout(btn_box)

    def _save(self):
        name = self.txt_name.text().strip()
        desc = self.txt_desc.text().strip()
        if not name:
            QMessageBox.warning(self, "Validation", "Project Name is required.")
            return
        db = get_db_connection()
        try:
            if self.project_data and self.project_data.get("ProjectId"):
                p_id = self.project_data["ProjectId"]
                db.update_project(p_id, name, desc, is_active=self.chk_active.isChecked())
                self.created_project_id = p_id
            else:
                self.created_project_id = db.save_project(name, desc, is_active=self.chk_active.isChecked())
            self.accept()
        except ValueError as ve:
            QMessageBox.warning(self, "Project Locked", str(ve))


class OSMCollapsibleSection(QWidget):
    """
    Sleek collapsible accordion section for OSM Navigation Sidebar.
    Supports single-open exclusive accordion behavior.
    """
    expanded = pyqtSignal(object)

    def __init__(self, title: str, parent=None, is_expanded: bool = False):
        super().__init__(parent)
        self.is_expanded = is_expanded
        self._title = title.replace("&", "&&") if "&&" not in title else title
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header Toggle Button
        self.toggle_btn = QPushButton(f"  {self._title}")
        self.toggle_btn.setIcon(get_svg_icon(SVG_CHEVRON_DOWN if self.is_expanded else SVG_CHEVRON_RIGHT, "#0f766e", 12))
        self.toggle_btn.setObjectName("collapsibleSectionBtn")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.clicked.connect(self.toggle)
        layout.addWidget(self.toggle_btn)

        # Content Card
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(4, 4, 4, 6)
        self.content_layout.setSpacing(3)
        self.content_widget.setVisible(self.is_expanded)
        self.content_widget.setObjectName("collapsibleContentCard")
        layout.addWidget(self.content_widget)

    def set_expanded(self, expanded: bool):
        self.is_expanded = bool(expanded)
        self.content_widget.setVisible(self.is_expanded)
        self.toggle_btn.setIcon(get_svg_icon(SVG_CHEVRON_DOWN if self.is_expanded else SVG_CHEVRON_RIGHT, "#0f766e", 12))

    def toggle(self):
        new_state = not self.is_expanded
        self.set_expanded(new_state)
        if new_state:
            self.expanded.emit(self)

    def addWidget(self, widget: QWidget):
        self.content_layout.addWidget(widget)

    def addLayout(self, l):
        self.content_layout.addLayout(l)


# =============================================================================
# Navigation Sidebar Button Styles
# =============================================================================
OSM_NAV_BTN_INACTIVE_STYLE = """
    QPushButton {
        background-color: transparent;
        color: #4b5563;
        font-weight: 600;
        font-size: 11.5px;
        border-radius: 6px;
        text-align: left;
        padding: 7px 10px;
        border: none;
    }
    QPushButton:hover {
        background-color: #f0fdf4;
        color: #0f766e;
    }
"""

OSM_NAV_BTN_ACTIVE_STYLE = """
    QPushButton {
        background-color: #0f766e;
        color: #ffffff;
        font-weight: 700;
        font-size: 11.5px;
        border-radius: 6px;
        text-align: left;
        padding: 7px 10px;
        border: none;
    }
    QPushButton:hover {
        background-color: #0d655e;
        color: #ffffff;
    }
"""


class BulkEditTemplatesDialog(QDialog):
    """Modal dialog for applying shared configuration updates across multiple checked templates."""

    def __init__(self, templates: List[Dict[str, Any]], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.templates = templates or []
        self.setWindowTitle(f"Edit {len(self.templates)} Selected Templates")
        self.setMinimumWidth(480)
        self._field_controls: List[Tuple[str, QCheckBox, QWidget]] = []
        self._setup_ui()

    def _setup_ui(self):
        self.setStyleSheet("""
            QDialog { background-color: #f8fafc; }
            QLabel { color: #0f172a; font-size: 12px; }
            QSpinBox, QLineEdit, QComboBox {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 8px;
                min-height: 28px;
                color: #0f172a;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        names = ", ".join(str(t.get("template_name", f"#{t.get('template_id')}")) for t in self.templates[:5])
        if len(self.templates) > 5:
            names += f" (+{len(self.templates) - 5} more)"
        lbl_hdr = QLabel(
            f"<b>Bulk Edit {len(self.templates)} Templates</b><br>"
            f"<span style='color: #64748b; font-size: 11px;'>Selected: {names}<br>"
            "Check each field below that you want to update across all selected templates.</span>"
        )
        lbl_hdr.setWordWrap(True)
        layout.addWidget(lbl_hdr)

        form_card = QFrame()
        form_card.setStyleSheet("QFrame { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; }")
        grid = QGridLayout(form_card)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        first = self.templates[0] if self.templates else {}

        spin_pages = QSpinBox()
        spin_pages.setRange(1, 500)
        spin_pages.setValue(int(first.get("total_pages", 32) or 32))

        txt_range = QLineEdit(str(first.get("page_range", "1-32") or "1-32"))

        spin_skip = QSpinBox()
        spin_skip.setRange(0, 50)
        spin_skip.setValue(int(first.get("skip_pages", 0) or 0))

        combo_dpi = QComboBox()
        for d in (150, 200, 300, 600):
            combo_dpi.addItem(f"{d} DPI", d)
        idx_d = combo_dpi.findData(int(first.get("dpi", 300) or 300))
        if idx_d >= 0:
            combo_dpi.setCurrentIndex(idx_d)

        spin_quality = QSpinBox()
        spin_quality.setRange(10, 100)
        spin_quality.setValue(int(first.get("quality", 90) or 90))

        combo_ocr = QComboBox()
        combo_ocr.addItem("Per-Scan Sequence OCR", "on_scan")
        combo_ocr.addItem("Verify After Booklet", "after_booklet")
        combo_ocr.addItem("Sequence OCR Off", "off")
        idx_o = combo_ocr.findData(str(first.get("ocr_validation_mode") or "on_scan"))
        if idx_o >= 0:
            combo_ocr.setCurrentIndex(idx_o)

        combo_blur = QComboBox()
        for b in ("NONE", "TOP", "BOTTOM", "FULL"):
            combo_blur.addItem(b, b)
        idx_b = combo_blur.findData(str(first.get("blur_area") or "NONE").upper())
        if idx_b >= 0:
            combo_blur.setCurrentIndex(idx_b)

        rows_spec = [
            ("total_pages", "Total Pages", spin_pages),
            ("page_range", "Page Range", txt_range),
            ("skip_pages", "Skip Pages", spin_skip),
            ("dpi", "Resolution (DPI)", combo_dpi),
            ("quality", "Quality (%)", spin_quality),
            ("ocr_validation_mode", "Sequence OCR Mode", combo_ocr),
            ("blur_area", "Blur Area", combo_blur),
        ]

        for r_idx, (key, label, editor) in enumerate(rows_spec):
            chk = QCheckBox(label)
            chk.setStyleSheet("font-weight: 600; color: #334155;")
            editor.setEnabled(False)
            chk.toggled.connect(editor.setEnabled)
            grid.addWidget(chk, r_idx, 0)
            grid.addWidget(editor, r_idx, 1)
            self._field_controls.append((key, chk, editor))

        layout.addWidget(form_card)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.setFixedHeight(34)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("QPushButton { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; padding: 0 16px; font-weight: 600; color: #475569; }")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_apply = QPushButton("Apply Changes")
        btn_apply.setObjectName("primaryButton")
        btn_apply.setFixedHeight(34)
        btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply.clicked.connect(self._on_apply)
        btn_row.addWidget(btn_apply)
        layout.addLayout(btn_row)

    def _on_apply(self):
        if not any(chk.isChecked() for _, chk, _ in self._field_controls):
            QMessageBox.information(self, "Select Fields", "Please check at least one field to update.")
            return
        self.accept()

    def get_updates(self) -> Dict[str, Any]:
        updates: Dict[str, Any] = {}
        for key, chk, editor in self._field_controls:
            if not chk.isChecked():
                continue
            if isinstance(editor, QSpinBox):
                updates[key] = int(editor.value())
            elif isinstance(editor, QLineEdit):
                updates[key] = editor.text().strip()
            elif isinstance(editor, QComboBox):
                val = editor.currentData()
                updates[key] = val
                if key == "ocr_validation_mode":
                    updates["has_page_number"] = (val != "off")
        return updates


# =============================================================================
# Main OSM Scanner View Widget
# =============================================================================
class OSMScannerView(QWidget):
    """
    Main integrated OSM Booklet Engine View for CZUR Scanner Suite.
    Provides complete project configuration, visual template creation,
    barcode stamping, batch digestion, live booklet assistant, and PDF audit records.
    """
    live_session_started = pyqtSignal(dict)
    live_session_stopped = pyqtSignal()
    live_session_page_added = pyqtSignal(dict)
    live_session_page_analyzed = pyqtSignal(dict)
    live_session_finalized = pyqtSignal(dict)
    def __init__(self, doc_manager=None, parent=None):
        super().__init__(parent)
        self.doc_manager = doc_manager
        self.main_window = parent
        self.db = get_db_connection()
        self.watcher: Optional[HotFolderWatcher] = None
        self.batch_worker: Optional[BatchWorker] = None

        # Live Booklet State
        self.live_booklet_images: List[str] = []
        self.live_candidate_barcode: Optional[str] = None
        self.live_detected_pages: List[int] = []
        self.live_sequence_errors: List[dict] = []
        self._live_page_data: dict = {}
        self._booklet_batch_verified: bool = False
        self._live_booklet_generation: int = 0

        # Live Scan Session State
        self._live_session_active: bool = False
        self._live_session_pdf_path: Optional[str] = None
        self._live_session_pdf_dir: Optional[str] = None
        self._live_session_pdf_filename: Optional[str] = None
        self._live_session_pdf_images: List[str] = []

        self._init_table_services()
        self._setup_ui()
        self._load_masters_data()
        self._load_saved_project_configuration()
        self._refresh_records()

    def _get_current_project_id(self) -> Optional[int]:
        if hasattr(self, "combo_project_select") and self.combo_project_select.count() > 0:
            pid = self.combo_project_select.currentData()
            if pid:
                try:
                    return int(pid)
                except Exception:
                    pass
        if hasattr(self, "header_papers") and getattr(self.header_papers, "_current_project_id", None):
            return self.header_papers._current_project_id
        return 7

    def _get_records_project_id(self) -> Optional[int]:
        """Returns the project ID selected in the PDF Audit header dropdown (0 = All Projects)."""
        if hasattr(self, "header_records") and getattr(self.header_records, "_current_project_id", None) is not None:
            return self.header_records._current_project_id
        return self._get_current_project_id()

    def toggle_navigation_drawer(self):
        """Toggles the left navigation drawer between expanded and compact/hidden."""
        if hasattr(self, "nav_sidebar"):
            self.nav_sidebar.setVisible(not self.nav_sidebar.isVisible())

    def _init_table_services(self):
        """Initializes standardized TableServices with true Backend Pagination, Sorting, Search, and Filtering."""
        # 1. Templates Master (Backend Paginated)
        self.service_templates = TableService(
            fetch_fn=lambda p: self.db.get_paginated_templates(
                page=p.get("page", 1),
                page_size=p.get("pageSize", 10),
                search=p.get("search", ""),
                sort_field=p.get("sortField", ""),
                sort_order=p.get("sortOrder", "asc"),
                filters=p.get("filters")
            ),
            parent=self
        )
        self.service_templates.set_column_mappings({
            1: "template_name", 2: "total_pages", 3: "page_range", 4: "skip_pages",
            5: "dpi", 6: "page_no_position", 7: "blur_area"
        })
        self.service_templates.data_changed.connect(self._render_templates_table)

        # 2. Unique Codes Master
        self.service_barcodes = TableService(parent=self)
        self.service_barcodes.set_column_mappings({
            0: "BarcodeId", 1: "BarcodeText", 2: "CustomFormat", 3: "Position", 4: "Status"
        })
        self.service_barcodes.data_changed.connect(self._render_barcodes_table)

        # 2b. Subjects Master
        self.service_subjects = TableService(parent=self)
        self.service_subjects.set_column_mappings({
            0: "SubjectId", 1: "SubName", 2: "SubCode", 3: "Status"
        })
        self.service_subjects.data_changed.connect(self._render_subjects_table)

        # 3. Paper Codes Master / Papers & Sections (Backend Paginated matching Web)
        self.service_papers = TableService(
            fetch_fn=lambda p: self.db.get_paginated_papers(
                project_id=self._get_current_project_id(),
                page=p.get("page", 1),
                page_size=p.get("pageSize", 10),
                search=p.get("search", ""),
                sort_field=p.get("sortField", ""),
                sort_order=p.get("sortOrder", "asc"),
                filters=p.get("filters")
            ),
            parent=self
        )
        self.service_papers.set_column_mappings({
            0: "paperCode",
            1: "paperName",
            2: "catchNo",
            3: "paperNumber",
            4: "subjectName",
            5: "totalQuestions",
            6: "maxMarks"
        })
        self.service_papers.data_changed.connect(self._render_papers_table)

        # 4. Projects Master (Backend Paginated)
        self.service_projects = TableService(
            fetch_fn=lambda p: self.db.get_paginated_projects(
                page=p.get("page", 1),
                page_size=p.get("pageSize", 10),
                search=p.get("search", ""),
                sort_field=p.get("sortField", ""),
                sort_order=p.get("sortOrder", "asc"),
                filters=p.get("filters")
            ),
            parent=self
        )
        self.service_projects.set_column_mappings({
            0: "ProjectId", 1: "ProjectName", 2: "PaperCode", 3: "template_name",
            4: "BarcodeText", 5: "Status"
        })
        self.service_projects.data_changed.connect(self._render_projects_table)

        # 5. Master Question Papers
        self.service_master_qp = TableService(parent=self)
        self.service_master_qp.set_column_mappings({
            0: "id", 1: "paper_code", 2: "max_marks", 3: "total_questions"
        })
        self.service_master_qp.data_changed.connect(self._render_master_qp_table)

        # 6. Audit Records (Backend Paginated)
        self.service_records = TableService(
            fetch_fn=lambda p: self.db.get_paginated_pdf_records(
                project_id=self._get_records_project_id(),
                page=p.get("page", 1),
                page_size=p.get("pageSize", 10),
                search=p.get("search", ""),
                sort_field=p.get("sortField", ""),
                sort_order=p.get("sortOrder", "asc"),
                filters=p.get("filters")
            ),
            parent=self
        )
        self.service_records.set_column_mappings({
            0: "id", 1: "pdf_name", 2: "generated_unique_code", 3: "inbuilt_unique_code",
            4: "bundle_no", 5: "user_id", 6: "total_pages", 7: "sync_status"
        })
        self.service_records.set_filter_options({
            "sync_status": [
                ("Synced", "1"),
                ("Pending", "0"),
                ("Failed", "2"),
            ],
        })
        self.service_records.data_changed.connect(self._render_records_table)

        # 7. Triangulation - Missing Booklets
        self.service_missing = TableService(parent=self)
        self.service_missing.set_column_mappings({
            0: "roll_number", 1: "candidate_name", 2: "exam_center_code",
            3: "subject_code", 4: "attendance_status"
        })
        self.service_missing.data_changed.connect(self._render_missing_booklets_table)

        # 8. Triangulation - Candidate Roster
        self.service_roster = TableService(parent=self)
        self.service_roster.set_column_mappings({
            0: "roster_id", 1: "roll_number", 2: "candidate_name",
            3: "exam_center_code", 4: "subject_code", 5: "category", 6: "attendance_status"
        })
        self.service_roster.data_changed.connect(self._render_candidate_roster_table)

    def _setup_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(10)

        # -------------------------------------------------------------
        # Left OSM Navigation Sidebar
        # -------------------------------------------------------------
        self.nav_sidebar = QFrame()
        self.nav_sidebar.setObjectName("osmNavSidebar")
        self.nav_sidebar.setFixedWidth(215)
        sidebar_outer = QVBoxLayout(self.nav_sidebar)
        sidebar_outer.setContentsMargins(0, 0, 0, 0)
        sidebar_outer.setSpacing(0)

        # Title / Section Header
        lbl_brand = QLabel("  OSM NAVIGATION")
        lbl_brand.setObjectName("osmNavHeader")
        lbl_brand.setFixedHeight(30)
        sidebar_outer.addWidget(lbl_brand)

        # Scrollable container for navigation sections
        scroll_nav = QScrollArea()
        scroll_nav.setObjectName("osmNavScrollArea")
        scroll_nav.setWidgetResizable(True)
        scroll_nav.setFrameShape(QFrame.Shape.NoFrame)
        scroll_nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_nav.setStyleSheet("QScrollArea#osmNavScrollArea { border: none; background: transparent; }")

        scroll_content = QWidget()
        scroll_content.setObjectName("osmNavScrollContent")
        scroll_content.setStyleSheet("QWidget#osmNavScrollContent { background: transparent; }")
        nav_layout = QVBoxLayout(scroll_content)
        nav_layout.setContentsMargins(6, 4, 6, 8)
        nav_layout.setSpacing(6)

        style = self.style()

        # =========================================================
        # Section 1: Operations Hub (Collapsible Accordion)
        # =========================================================
        self.sec_ops = OSMCollapsibleSection("Operations Hub", parent=self.nav_sidebar, is_expanded=False)

        self.btn_nav_config = QPushButton("  Project Dashboard")
        self.btn_nav_config.setIcon(get_svg_icon(SVG_DASHBOARD, "#0f766e", 16))
        self.btn_nav_config.setObjectName("osmNavBtn")
        self.btn_nav_config.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_config.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_config.clicked.connect(self._nav_to_project_dashboard)
        self.sec_ops.addWidget(self.btn_nav_config)

        self.btn_nav_records = QPushButton("  PDF Audit Records")
        self.btn_nav_records.setIcon(get_svg_icon(SVG_AUDIT, "#0f766e", 16))
        self.btn_nav_records.setObjectName("osmNavBtn")
        self.btn_nav_records.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_records.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_records.clicked.connect(lambda: self.switch_to_page(self.tab_records))
        self.sec_ops.addWidget(self.btn_nav_records)

        # Hidden/commented out for now: Triangulation Audit navigation button
        # self.btn_nav_triangulation = QPushButton("  Triangulation Audit")
        # self.btn_nav_triangulation.setIcon(get_svg_icon(SVG_SHIELD_CHECK, "#0f766e", 16))
        # self.btn_nav_triangulation.setObjectName("osmNavBtn")
        # self.btn_nav_triangulation.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        # self.btn_nav_triangulation.setCursor(Qt.CursorShape.PointingHandCursor)
        # self.btn_nav_triangulation.clicked.connect(lambda: self.switch_to_page(self.tab_triangulation))
        # self.sec_ops.addWidget(self.btn_nav_triangulation)

        self.btn_nav_receive_copies = QPushButton("  Receive Copies && Bundles")
        self.btn_nav_receive_copies.setIcon(get_svg_icon(SVG_BOOKLET, "#0f766e", 16))
        self.btn_nav_receive_copies.setObjectName("osmNavBtn")
        self.btn_nav_receive_copies.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_receive_copies.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_receive_copies.clicked.connect(lambda: self.switch_to_page(self.tab_receive_copies))
        self.sec_ops.addWidget(self.btn_nav_receive_copies)

        nav_layout.addWidget(self.sec_ops)

        # =========================================================
        # Section 2: Master Data Registry (Collapsible Accordion)
        # =========================================================
        self.sec_masters = OSMCollapsibleSection("Master Registry", parent=self.nav_sidebar, is_expanded=False)

        self.btn_nav_papers = QPushButton("  Paper Codes Master")
        self.btn_nav_papers.setIcon(get_svg_icon(SVG_FILE_CODE, "#0f766e", 16))
        self.btn_nav_papers.setObjectName("osmNavBtn")
        self.btn_nav_papers.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_papers.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_papers.clicked.connect(lambda: self.switch_to_page(self.tab_papers))
        self.sec_masters.addWidget(self.btn_nav_papers)

        self.btn_nav_bc = QPushButton("  Unique Codes Master")
        self.btn_nav_bc.setIcon(get_svg_icon(SVG_BARCODE, "#0f766e", 16))
        self.btn_nav_bc.setObjectName("osmNavBtn")
        self.btn_nav_bc.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_bc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_bc.clicked.connect(lambda: self.switch_to_page(self.tab_bc))
        self.sec_masters.addWidget(self.btn_nav_bc)

        self.btn_nav_tpl = QPushButton("  Templates Master")
        self.btn_nav_tpl.setIcon(get_svg_icon(SVG_LAYOUT, "#0f766e", 16))
        self.btn_nav_tpl.setObjectName("osmNavBtn")
        self.btn_nav_tpl.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_tpl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_tpl.clicked.connect(lambda: self.switch_to_page(self.tab_tpl))
        self.sec_masters.addWidget(self.btn_nav_tpl)

        nav_layout.addWidget(self.sec_masters)

        # =========================================================
        # Section 3: Scanner Studio (From Top Tab Bar into Sidebar)
        # =========================================================
        self.sec_studio = OSMCollapsibleSection("Scanner Studio", parent=self.nav_sidebar, is_expanded=False)

        self.btn_nav_camera = QPushButton("  Live Camera Preview")
        self.btn_nav_camera.setIcon(get_svg_icon(SVG_CAMERA, "#0f766e", 16))
        self.btn_nav_camera.setObjectName("osmNavBtn")
        self.btn_nav_camera.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_camera.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_camera.clicked.connect(lambda: self.switch_to_page(getattr(self, "tab_camera", None)))
        self.sec_studio.addWidget(self.btn_nav_camera)

        self.btn_nav_console = QPushButton("  SDK Console")
        self.btn_nav_console.setIcon(get_svg_icon(SVG_CONSOLE, "#0f766e", 16))
        self.btn_nav_console.setObjectName("osmNavBtn")
        self.btn_nav_console.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_console.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_console.clicked.connect(lambda: self.switch_to_page(getattr(self, "tab_rpc", None)))
        self.sec_studio.addWidget(self.btn_nav_console)

        nav_layout.addWidget(self.sec_studio)

        # =========================================================
        # Section 4: System Administration & Settings (Collapsible Accordion)
        # =========================================================
        self.sec_system = OSMCollapsibleSection("System & Settings", parent=self.nav_sidebar, is_expanded=False)

        self.btn_nav_roles = QPushButton("  Roles && Permissions")
        self.btn_nav_roles.setIcon(get_svg_icon(SVG_SHIELD_CHECK, "#0f766e", 16))
        self.btn_nav_roles.setObjectName("osmNavBtn")
        self.btn_nav_roles.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_roles.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_roles.clicked.connect(self._open_roles_dialog)
        self.sec_system.addWidget(self.btn_nav_roles)

        self.btn_nav_settings = QPushButton("  System Settings")
        self.btn_nav_settings.setIcon(get_svg_icon(SVG_SETTINGS, "#0f766e", 16))
        self.btn_nav_settings.setObjectName("osmNavBtn")
        self.btn_nav_settings.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_settings.clicked.connect(self._open_settings_dialog)
        self.sec_system.addWidget(self.btn_nav_settings)

        self.btn_nav_db_sync = QPushButton("  Database Synchronization")
        self.btn_nav_db_sync.setIcon(get_svg_icon(SVG_DATABASE, "#0f766e", 16))
        self.btn_nav_db_sync.setObjectName("osmNavBtn")
        self.btn_nav_db_sync.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
        self.btn_nav_db_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_db_sync.clicked.connect(self._open_db_sync_dialog)
        self.sec_system.addWidget(self.btn_nav_db_sync)

        nav_layout.addWidget(self.sec_system)
        nav_layout.addStretch()

        # Exclusive accordion: only one section open at a time in the sidebar
        self._nav_sections = [self.sec_ops, self.sec_masters, self.sec_studio, self.sec_system]
        for sec in self._nav_sections:
            sec.expanded.connect(self._on_section_expanded)

        scroll_nav.setWidget(scroll_content)
        sidebar_outer.addWidget(scroll_nav)

        main_layout.addWidget(self.nav_sidebar)

        # -------------------------------------------------------------
        # Right Stacked Content Area
        # -------------------------------------------------------------
        self.stack_pages = QStackedWidget()

        # Page 1: Project Configuration
        self.tab_config = QWidget()
        self._setup_project_config_tab()
        self.stack_pages.addWidget(self.tab_config)

        # Internal backing widget for Live Camera On-The-Go session state (not exposed as standalone page)
        self.tab_live = QWidget()
        self._setup_live_tab()

        # Page 2: PDF Audit Records
        self.tab_records = QWidget()
        self._setup_records_tab()
        self.stack_pages.addWidget(self.tab_records)

        # Page 5: Missing Booklet Triangulation Audit (commented out for now)
        # self.tab_triangulation = QWidget()
        # self._setup_triangulation_tab()
        # self.stack_pages.addWidget(self.tab_triangulation)
        self.tab_triangulation = None

        # Page 6: Receive Copies & Auto-Bundle Creation
        self.tab_receive_copies = QWidget()
        self._setup_receive_copies_tab()
        self.stack_pages.addWidget(self.tab_receive_copies)

        # Master Data Pages
        self._setup_masters_pages()
        self.stack_pages.addWidget(self.tab_papers)
        self.stack_pages.addWidget(self.tab_bc)
        self.stack_pages.addWidget(self.tab_tpl)
        self.tab_qp = None

        # Standalone Scanner & Studio Pages (Registered via register_scanner_pages)
        self.tab_camera = None
        self.tab_gallery = None
        self.tab_ocr = None
        self.tab_rpc = None

        # Standalone System & Settings Pages (Initialized / registered via register_system_pages)
        self.tab_roles = None
        self.tab_settings = None
        self.tab_db_sync = None
        self.tab_profile = None

        self.tab_masters = self.tab_papers  # Alias for backward-compatibility

        main_layout.addWidget(self.stack_pages, 1)

        # Nav map for button highlights
        self._nav_btn_map = {
            self.btn_nav_config: self.tab_config,
            self.btn_nav_records: self.tab_records,
            # self.btn_nav_triangulation: self.tab_triangulation,
            self.btn_nav_receive_copies: self.tab_receive_copies,
            self.btn_nav_papers: self.tab_papers,
            self.btn_nav_bc: self.tab_bc,
            self.btn_nav_tpl: self.tab_tpl,
        }

        self._nav_btn_icons = {
            self.btn_nav_config: SVG_DASHBOARD,
            self.btn_nav_records: SVG_AUDIT,
            # self.btn_nav_triangulation: SVG_SHIELD_CHECK,
            self.btn_nav_receive_copies: SVG_BOOKLET,
            self.btn_nav_papers: SVG_FILE_CODE,
            self.btn_nav_bc: SVG_BARCODE,
            self.btn_nav_tpl: SVG_LAYOUT,
            self.btn_nav_camera: SVG_CAMERA,
            self.btn_nav_console: SVG_CONSOLE,
            self.btn_nav_roles: SVG_SHIELD_CHECK,
            self.btn_nav_settings: SVG_SETTINGS,
            self.btn_nav_db_sync: SVG_DATABASE,
        }

        # Sub_tabs compatibility reference
        self.sub_tabs = self

        # Initial selection
        self.switch_to_page(self.tab_config)

    def register_studio_pages(self, camera_widget=None, gallery_widget=None, ocr_widget=None, rpc_widget=None):
        """Registers external studio views into the OSM stacked pages and navigation sidebar."""
        self.tab_camera = camera_widget
        self.tab_gallery = None
        self.tab_ocr = None
        self.tab_rpc = rpc_widget

        if hasattr(self, "stack_pages"):
            for w in (camera_widget, rpc_widget):
                if w and self.stack_pages.indexOf(w) == -1:
                    self.stack_pages.addWidget(w)

        if hasattr(self, "_nav_btn_map"):
            if hasattr(self, "btn_nav_camera") and camera_widget:
                self._nav_btn_map[self.btn_nav_camera] = camera_widget
            if hasattr(self, "btn_nav_console") and rpc_widget:
                self._nav_btn_map[self.btn_nav_console] = rpc_widget

        if hasattr(self, "_nav_btn_icons"):
            if hasattr(self, "btn_nav_camera"):
                self._nav_btn_icons[self.btn_nav_camera] = SVG_CAMERA
            if hasattr(self, "btn_nav_console"):
                self._nav_btn_icons[self.btn_nav_console] = SVG_CONSOLE

    def register_system_pages(self, settings_widget=None, db_sync_widget=None, roles_widget=None, profile_widget=None):
        """Registers system settings, database sync, roles & permissions, and user profile views into OSM stacked pages and navigation sidebar."""
        if roles_widget:
            self.tab_roles = roles_widget
            if hasattr(self, "stack_pages") and self.stack_pages.indexOf(roles_widget) == -1:
                self.stack_pages.addWidget(roles_widget)
            if hasattr(self, "_nav_btn_map") and hasattr(self, "btn_nav_roles"):
                self._nav_btn_map[self.btn_nav_roles] = roles_widget

        if settings_widget:
            self.tab_settings = settings_widget
            if hasattr(self, "stack_pages") and self.stack_pages.indexOf(settings_widget) == -1:
                self.stack_pages.addWidget(settings_widget)
            if hasattr(self, "_nav_btn_map") and hasattr(self, "btn_nav_settings"):
                self._nav_btn_map[self.btn_nav_settings] = settings_widget
            if hasattr(settings_widget, "cancelled"):
                settings_widget.cancelled.connect(self._on_settings_cancelled)

        if db_sync_widget:
            self.tab_db_sync = db_sync_widget
            if hasattr(self, "stack_pages") and self.stack_pages.indexOf(db_sync_widget) == -1:
                self.stack_pages.addWidget(db_sync_widget)
            if hasattr(self, "_nav_btn_map") and hasattr(self, "btn_nav_db_sync"):
                self._nav_btn_map[self.btn_nav_db_sync] = db_sync_widget
            if hasattr(db_sync_widget, "output_drive_changed") and not getattr(db_sync_widget, "_osm_output_drive_wired", False):
                db_sync_widget.output_drive_changed.connect(lambda _drv: self.refresh_output_drive_from_config())
                db_sync_widget._osm_output_drive_wired = True

        if profile_widget:
            self.tab_profile = profile_widget
            if hasattr(self, "stack_pages") and self.stack_pages.indexOf(profile_widget) == -1:
                self.stack_pages.addWidget(profile_widget)

    def _on_settings_cancelled(self):
        """Navigates back to previous page or dashboard when settings are cancelled."""
        prev = getattr(self, "_previous_page", None) or self.tab_config
        self.switch_to_page(prev)

    def _on_section_expanded(self, expanded_section):
        """Ensures exclusive accordion behavior: when one section opens, all other sections close."""
        for sec in getattr(self, "_nav_sections", []):
            if sec is not expanded_section and getattr(sec, "is_expanded", False):
                sec.set_expanded(False)

    def is_page_permitted(self, page_widget: QWidget) -> bool:
        """Determines if the current authenticated user has permission to access the target page widget."""
        if not page_widget:
            return False

        # When not authenticated, only allow safe landing views
        if not auth_manager.is_authenticated:
            return page_widget in (getattr(self, "tab_config", None), getattr(self, "tab_camera", None))

        # System Administrator has unrestricted access
        if auth_manager.is_admin():
            return True

        # Roles & Permissions View
        if page_widget == getattr(self, "tab_roles", None) or page_widget == "tab_roles":
            return auth_manager.has_any_permission("READ_ROLE", "READ_USER", "CREATE_USER")

        # System Settings View
        if page_widget == getattr(self, "tab_settings", None) or page_widget == "tab_settings":
            return auth_manager.has_permission("MANAGE_SETTINGS")

        # Database Synchronization View
        if page_widget == getattr(self, "tab_db_sync", None) or page_widget == "tab_db_sync":
            return False

        # Operations Hub / Project Dashboard
        if page_widget == getattr(self, "tab_config", None):
            return auth_manager.has_any_permission("UPDATE_PROJECT", "READ_PROJECT", "CREATE_PROJECT")

        # Records & Reports
        if page_widget == getattr(self, "tab_records", None):
            return auth_manager.has_any_permission("VIEW_REPORTS", "EXPORT_REPORTS", "READ_SCRIPT")

        # Triangulation Audit (commented out for now)
        # if page_widget == getattr(self, "tab_triangulation", None):
        #     return auth_manager.has_any_permission("VIEW_REPORTS", "EXPORT_REPORTS", "READ_SCRIPT", "READ_PROJECT", "CREATE_PROJECT", "UPDATE_PROJECT")

        # Receive Copies & Auto-Bundle Creation
        if page_widget == getattr(self, "tab_receive_copies", None):
            return auth_manager.has_any_permission(
                "READ_PROJECT", "CREATE_PROJECT", "UPDATE_PROJECT",
                "CREATE_SCRIPT", "SCANNER_CONTROL", "READ_SCRIPT", "VIEW_REPORTS"
            )

        # Live Camera Preview
        if page_widget == getattr(self, "tab_camera", None):
            return auth_manager.has_any_permission("SCAN_PREVIEW", "SCANNER_CONTROL")

        # Scanned Pages Gallery
        if page_widget == getattr(self, "tab_gallery", None):
            return auth_manager.has_any_permission("READ_SCRIPT", "UPDATE_SCRIPT", "EXPORT_PDF")

        # SDK Console
        if page_widget == getattr(self, "tab_rpc", None):
            return auth_manager.has_any_permission("MANAGE_SETTINGS", "VIEW_LOGS")

        # Masters & Templates
        can_masters = auth_manager.has_any_permission("MANAGE_TEMPLATES", "MANAGE_UNIQUE_CODES", "MANAGE_BARCODES", "READ_PAPER", "CREATE_PAPER", "CREATE_SUBJECT")
        if page_widget == getattr(self, "tab_masters", None):
            return can_masters
        if page_widget == getattr(self, "tab_papers", None):
            return can_masters and auth_manager.has_any_permission("READ_PAPER", "CREATE_PAPER")
        if page_widget == getattr(self, "tab_bc", None):
            return can_masters and auth_manager.has_any_permission("MANAGE_UNIQUE_CODES", "MANAGE_BARCODES")
        if page_widget == getattr(self, "tab_tpl", None):
            return can_masters and auth_manager.has_permission("MANAGE_TEMPLATES")

        # User Profile View
        if page_widget == getattr(self, "tab_profile", None):
            return True

        # Fallback check against navigation button visibility in _nav_btn_map
        btn = next((b for b, p in getattr(self, "_nav_btn_map", {}).items() if p == page_widget), None)
        if btn is not None:
            return not btn.isHidden()

        return True

    def get_default_permitted_page(self) -> Optional[QWidget]:
        """Finds the first permitted landing page according to priority."""
        candidates = [
            getattr(self, "tab_config", None),
            getattr(self, "tab_camera", None),
            getattr(self, "tab_records", None),
        ]
        for page in candidates:
            if page is not None and self.is_page_permitted(page):
                return page

        for btn, page in getattr(self, "_nav_btn_map", {}).items():
            if page and self.is_page_permitted(page):
                return page

        return getattr(self, "tab_camera", None) or getattr(self, "tab_config", None)

    def switch_to_page(self, widget: QWidget):
        """Switches the right content area to the target page and highlights the sidebar button."""
        if not widget:
            return
        if not self.is_page_permitted(widget):
            logger.warning(f"OSMScannerView: Access denied to page {widget}. Redirecting to permitted default page.")
            widget = self.get_default_permitted_page()
            if not widget:
                return

        if hasattr(self, "stack_pages"):
            current = self.stack_pages.currentWidget()
            if current and current != widget:
                self._previous_page = current
            if self.stack_pages.indexOf(widget) != -1:
                self.stack_pages.setCurrentWidget(widget)

        for btn, page in getattr(self, "_nav_btn_map", {}).items():
            is_active = (page == widget)
            btn.setProperty("active", "true" if is_active else "false")
            svg = getattr(self, "_nav_btn_icons", {}).get(btn)
            if is_active:
                btn.setStyleSheet(OSM_NAV_BTN_ACTIVE_STYLE)
                if svg:
                    btn.setIcon(get_svg_icon(svg, "#ffffff", 16))
                for sec in getattr(self, "_nav_sections", []):
                    if hasattr(sec, "content_widget") and btn in sec.content_widget.findChildren(QPushButton):
                        if not getattr(sec, "is_expanded", False):
                            sec.set_expanded(True)
                            self._on_section_expanded(sec)
                        break
            else:
                btn.setStyleSheet(OSM_NAV_BTN_INACTIVE_STYLE)
                if svg:
                    btn.setIcon(get_svg_icon(svg, "#0f766e", 16))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.update()

        # Automatically collapse the OSM navigation sidebar on Live Camera Preview; keep it open on all other pages
        if hasattr(self, "nav_sidebar"):
            is_camera_page = (getattr(self, "tab_camera", None) is not None and widget == self.tab_camera)
            self.nav_sidebar.setVisible(not is_camera_page)

        # Notify parent MainWindow if active widget changed
        p = self.window()
        if p and hasattr(p, "_on_active_view_changed"):
            p._on_active_view_changed(widget)

        # Refresh live config banner whenever user navigates to Live Scan tab
        if hasattr(self, "tab_live") and widget == self.tab_live:
            self._update_live_config_banner()
        elif hasattr(self, "tab_config") and widget == self.tab_config:
            self._load_projects_table()
        elif hasattr(self, "tab_records") and widget == self.tab_records:
            self._refresh_records()
        elif hasattr(self, "tab_papers") and widget == self.tab_papers:
            if hasattr(self, "service_papers"):
                self.service_papers.refresh()
        # elif getattr(self, "tab_triangulation", None) is not None and widget == self.tab_triangulation:
        #     self._refresh_triangulation_data()
        elif hasattr(self, "tab_receive_copies") and widget == self.tab_receive_copies:
            self._refresh_receive_copies_page()

    def _create_page_top_bar(self, breadcrumb_html: str, back_tooltip: str = "Return to Dashboard", show_back: bool = False) -> QFrame:
        """Helper to create a top navigation bar with an optional Back button and breadcrumb title."""
        top_bar = QFrame()
        top_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(0, 0, 0, 2)
        top_layout.setSpacing(12)

        if show_back:
            btn_back = QPushButton("Back to Dashboard")
            btn_back.setIcon(get_svg_icon(SVG_CHEVRON_LEFT, "#0f766e", 14))
            btn_back.setObjectName("backNavBtn")
            btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_back.setToolTip(back_tooltip)
            btn_back.clicked.connect(self._on_nav_back)
            top_layout.addWidget(btn_back)

        lbl_crumb = QLabel(breadcrumb_html)
        lbl_crumb.setObjectName("sectionTitle")
        top_layout.addWidget(lbl_crumb)
        top_layout.addStretch()

        return top_bar

    def _on_nav_back(self):
        """Navigates back to the previous page or Project Dashboard."""
        current = self.stack_pages.currentWidget() if hasattr(self, "stack_pages") else None
        if hasattr(self, "_previous_page") and self._previous_page and self._previous_page != current:
            self.switch_to_page(self._previous_page)
        else:
            self._nav_to_project_dashboard()

    def setCurrentWidget(self, widget: QWidget):
        if hasattr(self, "tab_masters") and widget == self.tab_masters:
            self.switch_to_page(self.tab_papers)
        else:
            self.switch_to_page(widget)

    def currentWidget(self):
        return self.stack_pages.currentWidget() if hasattr(self, "stack_pages") else None

    def setCurrentIndex(self, index: int):
        if hasattr(self, "stack_pages") and 0 <= index < self.stack_pages.count():
            self.switch_to_page(self.stack_pages.widget(index))

    def currentIndex(self):
        return self.stack_pages.currentIndex() if hasattr(self, "stack_pages") else 0


    def _nav_to_project_dashboard(self):
        """Navigates to the Project Dashboard overview."""
        self.switch_to_page(self.tab_config)
        self.back_to_projects_dashboard()

    def _open_roles_dialog(self):
        """Switches to Roles & Permissions standalone page."""
        can_roles = auth_manager.is_admin() or auth_manager.has_any_permission("READ_ROLE", "READ_USER", "CREATE_USER")
        if not can_roles:
            QMessageBox.warning(self, "Access Denied", "You do not have permission to view or manage Roles & Permissions.")
            return
        if not getattr(self, "tab_roles", None):
            try:
                from .roles_permissions_dialog import RolesPermissionsWidget
                widget = RolesPermissionsWidget(parent=self)
                self.register_system_pages(roles_widget=widget)
            except Exception as e:
                logger.error(f"Failed to create RolesPermissionsWidget: {e}")
        if getattr(self, "tab_roles", None):
            self.switch_to_page(self.tab_roles)

    def _open_settings_dialog(self):
        """Switches to Scanner & System Settings standalone page."""
        can_settings = auth_manager.is_admin() or auth_manager.has_permission("MANAGE_SETTINGS")
        if not can_settings:
            QMessageBox.warning(self, "Access Denied", "You do not have permission to access System Settings.")
            return
        if not getattr(self, "tab_settings", None):
            try:
                from .settings_dialog import SettingsWidget
                doc_mgr = getattr(self, "doc_manager", None)
                win = self.window()
                sdk_client = getattr(win, "sdk_client", None)
                widget = SettingsWidget(sdk_client, doc_mgr, parent=self)
                if win and hasattr(win, "_sync_settings_from_dialog"):
                    widget.settings_saved.connect(win._sync_settings_from_dialog)
                self.register_system_pages(settings_widget=widget)
            except Exception as e:
                logger.error(f"Failed to create SettingsWidget: {e}")
        if getattr(self, "tab_settings", None):
            self.switch_to_page(self.tab_settings)

    def _open_db_sync_dialog(self):
        """Switches to Database Synchronization standalone page."""
        if not auth_manager.is_admin():
            QMessageBox.warning(self, "Access Denied", "You do not have administrator permissions to access Database Synchronization.")
            return
        if not getattr(self, "tab_db_sync", None):
            try:
                from .database_sync_dialog import DatabaseSyncWidget
                widget = DatabaseSyncWidget(parent=self)
                win = self.window()
                if win and hasattr(win, "_on_database_synced"):
                    widget.sync_completed.connect(win._on_database_synced)
                    widget.connection_changed.connect(win._on_database_synced)
                widget.output_drive_changed.connect(lambda _drv: self.refresh_output_drive_from_config())
                self.register_system_pages(db_sync_widget=widget)
            except Exception as e:
                logger.error(f"Failed to create DatabaseSyncWidget: {e}")
        if getattr(self, "tab_db_sync", None):
            self.switch_to_page(self.tab_db_sync)

    # -------------------------------------------------------------
    # Tab 1: Project Dashboard & Configuration Stack
    # -------------------------------------------------------------
    def _setup_project_config_tab(self):
        """
        Creates a 2-level stacked workflow:
        1. Projects Overview Dashboard (KPI stats, search, projects grid with 'Configure' triggers)
        2. Project Configuration & Digitization Form (Detailed settings with '← Back to Projects' navigation)
        """
        tab_layout = QVBoxLayout(self.tab_config)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.setSpacing(0)

        self.project_stack = QStackedWidget()

        # View 0: Projects Overview Dashboard
        self.view_projects_dashboard = QWidget()
        self._setup_projects_dashboard_view()
        self.project_stack.addWidget(self.view_projects_dashboard)

        # View 1: Project Configuration Page
        self.view_project_config = QWidget()
        self._setup_project_config_view()
        self.project_stack.addWidget(self.view_project_config)

        tab_layout.addWidget(self.project_stack)

    def _setup_projects_dashboard_view(self):
        """Overview listing all examination projects with stats and configuration triggers."""
        layout = QVBoxLayout(self.view_projects_dashboard)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        # Header Title Banner
        header_row = QHBoxLayout()
        header_text_layout = QVBoxLayout()
        header_title = QLabel("Project Management & Digitization Dashboard")
        header_title.setObjectName("sectionTitle")
        header_sub = QLabel("Select any project below to configure settings, barcode stamping, and booklet rules")
        header_sub.setObjectName("subtleLabel")
        header_text_layout.addWidget(header_title)
        header_text_layout.addWidget(header_sub)
        header_row.addLayout(header_text_layout)
        header_row.addStretch()
        layout.addLayout(header_row)

        # KPI Summary Cards Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)

        # 1. Total Projects
        card_p = QFrame()
        card_p.setObjectName("statCard")
        cl_p = QVBoxLayout(card_p)
        cl_p.setContentsMargins(12, 10, 12, 10)
        cl_p.setSpacing(2)
        lbl_p_title = QLabel("TOTAL PROJECTS")
        lbl_p_title.setObjectName("statCardTitle")
        self.lbl_kpi_total_proj = QLabel("0")
        self.lbl_kpi_total_proj.setObjectName("statCardValue")
        cl_p.addWidget(lbl_p_title)
        cl_p.addWidget(self.lbl_kpi_total_proj)
        kpi_row.addWidget(card_p)

        # 2. Configured Projects
        card_cfg = QFrame()
        card_cfg.setObjectName("statCard")
        cl_cfg = QVBoxLayout(card_cfg)
        cl_cfg.setContentsMargins(12, 10, 12, 10)
        cl_cfg.setSpacing(2)
        lbl_cfg_title = QLabel("ACTIVE PROJECTS")
        lbl_cfg_title.setObjectName("statCardTitle")
        self.lbl_kpi_active_proj = QLabel("0")
        self.lbl_kpi_active_proj.setObjectName("statCardValue")
        cl_cfg.addWidget(lbl_cfg_title)
        cl_cfg.addWidget(self.lbl_kpi_active_proj)
        kpi_row.addWidget(card_cfg)

        # 3. Available Subjects
        card_sub = QFrame()
        card_sub.setObjectName("statCard")
        cl_sub = QVBoxLayout(card_sub)
        cl_sub.setContentsMargins(12, 10, 12, 10)
        cl_sub.setSpacing(2)
        lbl_sub_title = QLabel("REGISTERED SUBJECTS")
        lbl_sub_title.setObjectName("statCardTitle")
        self.lbl_kpi_subjects = QLabel("0")
        self.lbl_kpi_subjects.setObjectName("statCardValue")
        cl_sub.addWidget(lbl_sub_title)
        cl_sub.addWidget(self.lbl_kpi_subjects)
        kpi_row.addWidget(card_sub)

        # 4. Master Templates
        card_tpl = QFrame()
        card_tpl.setObjectName("statCard")
        cl_tpl = QVBoxLayout(card_tpl)
        cl_tpl.setContentsMargins(12, 10, 12, 10)
        cl_tpl.setSpacing(2)
        lbl_tpl_title = QLabel("MASTER TEMPLATES")
        lbl_tpl_title.setObjectName("statCardTitle")
        self.lbl_kpi_templates = QLabel("0")
        self.lbl_kpi_templates.setObjectName("statCardValue")
        cl_tpl.addWidget(lbl_tpl_title)
        cl_tpl.addWidget(self.lbl_kpi_templates)
        kpi_row.addWidget(card_tpl)

        layout.addLayout(kpi_row)

        # Search Toolbar (Search input on left with compact width, Refresh button on far right)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)

        self.txt_search_projects = QLineEdit()
        self.txt_search_projects.setPlaceholderText("Filter projects by name, code, subject, template...")
        self.txt_search_projects.textChanged.connect(self.service_projects.set_search)
        self.txt_search_projects.setFixedWidth(320)
        self.txt_search_projects.setFixedHeight(34)
        self.txt_search_projects.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        toolbar.addWidget(self.txt_search_projects)

        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        # Projects Overview Table with Web-style Pagination & Sorting
        self.table_projects = QTableWidget()
        self.table_projects.setColumnCount(7)
        self.table_projects.setHorizontalHeaderLabels([
            "S.No.", "Project Name", "Paper Code", "Template", "Unique Code Rule", "Status", "Actions"
        ])
        self.table_projects.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_projects.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table_projects.setColumnWidth(0, 65)
        self.table_projects.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_projects.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_projects.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.table_projects.setColumnWidth(5, 110)
        self.table_projects.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table_projects.setColumnWidth(6, 95)
        self.table_projects.verticalHeader().setVisible(False)
        self.table_projects.setAlternatingRowColors(True)
        self.table_projects.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_projects.verticalHeader().setDefaultSectionSize(44)
        self.table_projects.doubleClicked.connect(self._on_project_table_double_clicked)
        self.container_projects = PaginatedTableContainer(self.table_projects, self.service_projects)
        layout.addWidget(self.container_projects)
        layout.addStretch(1)

    def _setup_project_config_view(self):
        """Detailed project configuration form with back navigation button."""
        config_layout = QVBoxLayout(self.view_project_config)
        config_layout.setContentsMargins(0, 0, 0, 0)
        config_layout.setSpacing(0)

        # Top Navigation Bar with Back Button & Breadcrumbs
        top_bar = QFrame()
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(16, 12, 16, 8)
        top_layout.setSpacing(12)

        self.btn_back_to_projects = QPushButton("Back to Projects Dashboard")
        self.btn_back_to_projects.setIcon(get_svg_icon(SVG_CHEVRON_LEFT, "#0f766e", 14))
        self.btn_back_to_projects.setObjectName("backNavBtn")
        self.btn_back_to_projects.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back_to_projects.clicked.connect(self.back_to_projects_dashboard)
        top_layout.addWidget(self.btn_back_to_projects)

        self.lbl_config_breadcrumb = QLabel("Projects / <b>Configuration Settings</b>")
        self.lbl_config_breadcrumb.setObjectName("sectionTitle")
        top_layout.addWidget(self.lbl_config_breadcrumb)
        top_layout.addStretch()

        config_layout.addWidget(top_bar)

        # Scroll Area for Form
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(16, 4, 16, 16)
        layout.setSpacing(16)

        # Header Title Banner
        header_layout = QVBoxLayout()
        header_title = QLabel("Project Configuration & Booklet Digitization")
        header_title.setObjectName("sectionTitle")
        self.lbl_config_subtitle = QLabel("Configure settings for selected project")
        self.lbl_config_subtitle.setObjectName("subtleLabel")
        header_layout.addWidget(header_title)
        header_layout.addWidget(self.lbl_config_subtitle)
        layout.addLayout(header_layout)

        # 1. Project Details Card
        card_details = QGroupBox("Project Details")
        card_details_layout = QFormLayout(card_details)
        card_details_layout.setContentsMargins(16, 20, 16, 16)
        card_details_layout.setSpacing(12)

        proj_row = QHBoxLayout()
        self.combo_project_select = QComboBox()
        self.combo_project_select.setMinimumWidth(320)
        self.combo_project_select.currentIndexChanged.connect(self._on_project_changed)
        self.btn_new_project = QPushButton("New Project")
        self.btn_new_project.setObjectName("accentButton")
        self.btn_new_project.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new_project.clicked.connect(self._open_new_project_dialog)
        proj_row.addWidget(self.combo_project_select)
        proj_row.addWidget(self.btn_new_project)
        proj_row.addStretch()

        card_details_layout.addRow("Select Project:*", proj_row)
        layout.addWidget(card_details)

        # 2. Configuration Settings Card (Requirements 2, 3, 5)
        card_settings = QGroupBox("Configuration Settings & Target Profiles")
        card_settings_layout = QFormLayout(card_settings)
        card_settings_layout.setContentsMargins(16, 20, 16, 16)
        card_settings_layout.setSpacing(14)

        # Unique Code Dropdown + Setup
        bc_row = QHBoxLayout()
        self.combo_barcode = QComboBox()
        self.combo_barcode.setMinimumWidth(340)
        self.combo_barcode.setPlaceholderText("-- Select or Setup Unique Code --")
        self.combo_barcode.currentIndexChanged.connect(self._on_barcode_selection_changed)
        self.btn_add_barcode = QPushButton("Setup Unique Code Rule")
        self.btn_add_barcode.setObjectName("accentButton")
        self.btn_add_barcode.clicked.connect(self._open_barcode_editor_dialog)
        bc_row.addWidget(self.combo_barcode)
        bc_row.addWidget(self.btn_add_barcode)
        bc_row.addStretch()
        card_settings_layout.addRow("Unique Code Rule (2):*", bc_row)


        # Paper Code Dropdown (Requirement 3)
        paper_row = QHBoxLayout()
        self.combo_paper_code = QComboBox()
        self.combo_paper_code.setMinimumWidth(340)
        self.combo_paper_code.currentIndexChanged.connect(self._on_paper_code_selection_changed)
        paper_row.addWidget(self.combo_paper_code)
        paper_row.addStretch()
        card_settings_layout.addRow("Paper Code (3):*", paper_row)

        # Template Dropdown + Visual Editor Buttons (Requirement 1, 3, 5a-5h)
        tpl_row = QHBoxLayout()
        self.combo_template = QComboBox()
        self.combo_template.setMinimumWidth(320)
        self.combo_template.currentIndexChanged.connect(self._on_template_selection_changed)
        self.btn_edit_template = QPushButton("Edit Template")
        self.btn_edit_template.setObjectName("infoButton")
        self.btn_edit_template.setToolTip("Edit the currently selected template")
        self.btn_edit_template.clicked.connect(lambda: self._open_visual_template_dialog())

        self.btn_new_template = QPushButton("New Template")
        self.btn_new_template.setObjectName("accentButton")
        self.btn_new_template.setToolTip("Create a new visual template definition")
        self.btn_new_template.clicked.connect(self._open_new_template_dialog)

        tpl_row.addWidget(self.combo_template, 1)
        tpl_row.addWidget(self.btn_edit_template)
        tpl_row.addWidget(self.btn_new_template)
        card_settings_layout.addRow("Select Template (1, 5):*", tpl_row)

        # Backing attributes for internal compatibility (not shown in dashboard layout)
        self.combo_page_count_selector = QComboBox()
        self.lbl_auto_config_badge = QLabel()
        self.combo_config_dpi = QComboBox()
        self.combo_config_dpi.addItem("150 DPI", 150)
        self.combo_config_dpi.addItem("200 DPI", 200)
        self.combo_config_dpi.addItem("300 DPI", 300)
        self.combo_config_dpi.addItem("400 DPI", 400)
        self.combo_config_dpi.addItem("600 DPI", 600)
        self.combo_config_dpi.setCurrentIndex(2)

        self.spin_config_quality = QSpinBox()
        self.spin_config_quality.setRange(50, 100)
        self.spin_config_quality.setValue(90)
        self.spin_config_quality.setSuffix(" %")
        self.spin_config_quality.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_config_quality.setFixedSize(76, 32)

        self.spin_config_brightness = QSpinBox()
        self.spin_config_brightness.setRange(-100, 100)
        self.spin_config_brightness.setValue(0)
        self.spin_config_brightness.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_config_brightness.setFixedSize(76, 32)

        # Input Folder, Output Folder & Scan Save Location kept as internal backing state (not shown in Project Configuration UI)
        default_in = os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/")
        self.txt_config_input_folder = QLineEdit(default_in)
        self.btn_browse_config_in = QPushButton("Browse")
        self.btn_browse_config_in.clicked.connect(lambda: self._browse_folder(self.txt_config_input_folder))

        default_out = f"{self._get_configured_output_drive()}/1/1/copies"
        self.txt_config_output_folder = QLineEdit(default_out)
        self.btn_browse_config_out = QPushButton("Browse")
        self.btn_browse_config_out.clicked.connect(lambda: self._browse_folder(self.txt_config_output_folder))

        default_scan_ws = getattr(self.doc_manager, "workspace_dir", "") if hasattr(self, "doc_manager") and self.doc_manager else ""
        self.txt_config_scan_save_folder = QLineEdit(default_scan_ws)
        self.txt_config_scan_save_folder.setReadOnly(True)
        self.txt_config_scan_save_folder.setToolTip(default_scan_ws)
        self.btn_change_scan_save_folder = QPushButton("Change")
        self.btn_change_scan_save_folder.setObjectName("infoButton")
        self.btn_change_scan_save_folder.setToolTip("Select custom folder to save raw and processed scans")
        self.btn_change_scan_save_folder.clicked.connect(self._change_scan_save_folder)

        self.btn_open_scan_save_folder = QPushButton("Open")
        self.btn_open_scan_save_folder.setToolTip("Open scan save folder in File Explorer")
        self.btn_open_scan_save_folder.clicked.connect(self._open_scan_save_folder)

        # Sequence OCR, manual correction, page layout & banner kept as internal backing state (not shown in Project Configuration UI)
        self.combo_ocr_system = QComboBox()
        self.combo_ocr_system.setMinimumHeight(32)
        self.combo_ocr_system.addItem("On Every Scan (Real-Time Sequence Verification)", "on_scan")
        self.combo_ocr_system.addItem("After Answer Book Completed (Batch Sequence Verification)", "after_booklet")
        self.combo_ocr_system.addItem("Disabled (Turn Sequence OCR Off)", "off")
        self.combo_ocr_system.setEnabled(False)
        self.combo_ocr_system.currentIndexChanged.connect(self._on_ocr_system_dropdown_changed)

        self.chk_enable_ocr_val = QCheckBox("Sequence OCR Enabled")
        self.chk_enable_ocr_val.setChecked(True)
        self.chk_enable_ocr_val.toggled.connect(self._on_ocr_val_toggled)
        self.chk_enable_ocr_val.setVisible(False)

        self.chk_enable_manual_correction = QCheckBox("Enable Manual Correction / Discard Dialog for Failed Sequence")
        self.chk_enable_manual_correction.setChecked(True)

        self.combo_page_layout = QComboBox()
        self.combo_page_layout.setMinimumHeight(32)
        self.combo_page_layout.addItem("Single Page (1 Page per Scan / Image)", "single")
        self.combo_page_layout.addItem("Two Pages in One Image (Facing Pages Spread / Booklet)", "facing_spread")
        self.combo_page_layout.currentIndexChanged.connect(self._on_page_layout_changed)

        self.facing_options_container = QWidget()
        self.chk_auto_split_facing = QCheckBox("Auto-Split Spread into 2 Individual Pages in Output PDF")
        self.chk_auto_split_facing.setChecked(True)
        self.chk_first_spread_cover = QCheckBox("First Opening: Inside Cover on Left (No #) + Page 1 on Right")
        self.chk_first_spread_cover.setChecked(True)

        layout.addWidget(card_settings)

        # Inline Direct PDF Loader Widget
        self.direct_pdf_loader = QWidget()
        loader_box = QVBoxLayout(self.direct_pdf_loader)
        loader_box.setContentsMargins(14, 12, 14, 12)
        loader_box.setSpacing(6)
        self.direct_pdf_loader.setStyleSheet(
            "background-color: #f0fdf4; border: 1px solid #ccfbf1; border-radius: 8px;"
        )
        self.lbl_direct_pdf_status = QLabel("<b>Creating PDF Document...</b> Applying template crop, blur mask & barcode stamping.")
        self.lbl_direct_pdf_status.setStyleSheet("color: #0f766e; font-size: 13px;")
        self.progress_direct_pdf = QProgressBar()
        self.progress_direct_pdf.setFixedHeight(8)
        self.progress_direct_pdf.setRange(0, 0)
        self.progress_direct_pdf.setStyleSheet(
            "QProgressBar { background-color: #e2e8e6; border: none; border-radius: 4px; } "
            "QProgressBar::chunk { background-color: #0f766e; border-radius: 4px; }"
        )
        loader_box.addWidget(self.lbl_direct_pdf_status)
        loader_box.addWidget(self.progress_direct_pdf)
        self.direct_pdf_loader.setVisible(False)
        layout.addWidget(self.direct_pdf_loader)

        # Action Buttons (Requirement 4)
        btn_bar = QHBoxLayout()
        btn_bar.setSpacing(12)

        self.btn_save_config = QPushButton("Save Configuration")
        self.btn_save_config.setObjectName("infoButton")
        self.btn_save_config.clicked.connect(self._save_project_configuration)

        # Hidden backing widget kept for DirectPDFWorker compatibility; removed from Project Configuration UI
        self.btn_gen_pdf_direct = QPushButton("Create PDF & Save in Output Folder", container)
        self.btn_gen_pdf_direct.setVisible(False)

        btn_bar.addStretch()
        btn_bar.addWidget(self.btn_save_config)
        layout.addLayout(btn_bar)

        layout.addStretch()
        scroll.setWidget(container)
        config_layout.addWidget(scroll, 1)

    # -------------------------------------------------------------
    # Tab 2: Batch Processing UI
    # -------------------------------------------------------------
    def _setup_batch_tab(self):
        layout = QVBoxLayout(self.tab_batch)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        # Top Navigation Bar (without Back button)
        top_bar = self._create_page_top_bar("Projects / <b>Batch Validation & Hot-Folder Watcher</b>", show_back=False)
        self.btn_batch_back = None
        layout.addWidget(top_bar)

        # Folder Selectors - Single Line Layout
        folders_group = QGroupBox("Directory Setup & Target Profile")
        f_layout = QHBoxLayout(folders_group)
        f_layout.setContentsMargins(14, 18, 14, 12)
        f_layout.setSpacing(10)

        # 1. Input Scans Folder
        lbl_in = QLabel("Input Scans Folder:")
        lbl_in.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #374151;")
        self.txt_batch_input_folder = QLineEdit(os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/"))
        self.txt_batch_input_folder.setFixedHeight(30)
        self.btn_browse_in = QPushButton("Browse...")
        self.btn_browse_in.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 14))
        self.btn_browse_in.setFixedHeight(30)
        self.btn_browse_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse_in.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #374151;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f9fafb;
                border-color: #0f766e;
                color: #0f766e;
            }
        """)
        self.btn_browse_in.clicked.connect(lambda: self._browse_folder(self.txt_batch_input_folder))

        f_layout.addWidget(lbl_in)
        f_layout.addWidget(self.txt_batch_input_folder, 1)
        f_layout.addWidget(self.btn_browse_in)

        # Space separator between the two inputs
        f_layout.addSpacing(18)

        # 2. Output PDFs Folder
        lbl_out = QLabel("Output PDFs Folder:")
        lbl_out.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #374151;")
        self.txt_batch_output_folder = QLineEdit(f"{self._get_configured_output_drive()}/1/1/copies")
        self.txt_batch_output_folder.setFixedHeight(30)
        self.btn_browse_out = QPushButton("Browse...")
        self.btn_browse_out.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 14))
        self.btn_browse_out.setFixedHeight(30)
        self.btn_browse_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse_out.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #374151;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f9fafb;
                border-color: #0f766e;
                color: #0f766e;
            }
        """)
        self.btn_browse_out.clicked.connect(lambda: self._browse_folder(self.txt_batch_output_folder))

        f_layout.addWidget(lbl_out)
        f_layout.addWidget(self.txt_batch_output_folder, 1)
        f_layout.addWidget(self.btn_browse_out)

        layout.addWidget(folders_group)

        # Actions & Watcher Controls - Compact & Absolute Right Aligned
        ctrl_layout = QHBoxLayout()
        ctrl_layout.setContentsMargins(0, 0, 0, 0)
        ctrl_layout.setSpacing(10)
        ctrl_layout.addStretch(1)

        self.btn_start_batch = QPushButton("Run Batch Validation & PDF Generation")
        self.btn_start_batch.setIcon(get_svg_icon(SVG_PLAY_SCAN, "#ffffff", 14))
        self.btn_start_batch.setObjectName("primaryButton")
        self.btn_start_batch.setFixedHeight(30)
        self.btn_start_batch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_batch.setStyleSheet("""
            QPushButton#primaryButton {
                background-color: #0f766e;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 5px 14px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton#primaryButton:hover {
                background-color: #0d655e;
            }
            QPushButton#primaryButton:pressed {
                background-color: #065f46;
            }
            QPushButton#primaryButton:disabled {
                background-color: #94a3b8;
                color: #f1f5f9;
            }
        """)
        self.btn_start_batch.clicked.connect(self._run_batch)
        ctrl_layout.addWidget(self.btn_start_batch)

        self.btn_toggle_watcher = QPushButton("Start Automated Hot-Folder Watcher")
        self.btn_toggle_watcher.setIcon(get_svg_icon(SVG_REFRESH, "#ffffff", 14))
        self.btn_toggle_watcher.setFixedHeight(30)
        self.btn_toggle_watcher.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_watcher.setStyleSheet("""
            QPushButton {
                background-color: #0f766e;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 5px 14px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #0d655e;
            }
            QPushButton:pressed {
                background-color: #065f46;
            }
        """)
        self.btn_toggle_watcher.clicked.connect(self._toggle_watcher)
        ctrl_layout.addWidget(self.btn_toggle_watcher)

        layout.addLayout(ctrl_layout)

        # Progress bar
        self.progress_batch = QProgressBar()
        self.progress_batch.setValue(0)
        self.progress_batch.setFixedHeight(18)
        self.progress_batch.setTextVisible(True)
        self.progress_batch.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_batch.setStyleSheet("""
            QProgressBar {
                background-color: #f1f5f9;
                border: 1px solid #e2e8f0;
                border-radius: 6px;
                text-align: center;
                font-size: 11px;
                font-weight: 600;
                color: #334155;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0f766e, stop:1 #14b8a6);
                border-radius: 5px;
            }
        """)
        layout.addWidget(self.progress_batch)

        # Batch Results Table
        self.table_batch = QTableWidget()
        self.table_batch.setColumnCount(6)
        self.table_batch.setHorizontalHeaderLabels([
            "Booklet Name", "Status", "Pages", "Tracking Barcode", "Inbuilt Barcode", "Output PDF"
        ])
        self.table_batch.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_batch.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_batch.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_batch.verticalHeader().setVisible(False)
        self.table_batch.setAlternatingRowColors(True)
        self.table_batch.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_batch.verticalHeader().setDefaultSectionSize(40)
        layout.addWidget(self.table_batch)

    # -------------------------------------------------------------
    # Tab 3: Live Booklet Scanning UI
    # -------------------------------------------------------------
    def _setup_live_tab(self):
        layout = QVBoxLayout(self.tab_live)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Top Navigation Bar (no back button as requested)
        top_bar = self._create_page_top_bar("Projects / <b>Live Booklet Scanning Assistant</b>", show_back=False)
        self.btn_live_back = None
        layout.addWidget(top_bar)

        # ─────────────────────────────────────────────────────────
        # Step 1: Configuration Status Banner
        # ─────────────────────────────────────────────────────────
        self.live_config_banner = QFrame()
        self.live_config_banner.setObjectName("liveConfigBanner")
        self.live_config_banner.setStyleSheet("""
            QFrame#liveConfigBanner {
                background-color: #ffffff;
                border: 1px solid #e2e8e6;
                border-radius: 10px;
                padding: 2px;
            }
        """)
        banner_layout = QHBoxLayout(self.live_config_banner)
        banner_layout.setContentsMargins(14, 10, 14, 10)
        banner_layout.setSpacing(12)

        # Status Indicator Dot (SVG icon instead of emoji)
        self.lbl_cfg_dot = QLabel()
        self.lbl_cfg_dot.setFixedSize(16, 16)
        self.lbl_cfg_dot.setPixmap(get_svg_icon(SVG_CIRCLE_DOT, "#ef4444", 16).pixmap(16, 16))
        banner_layout.addWidget(self.lbl_cfg_dot)

        # Config Info Text
        cfg_info_col = QVBoxLayout()
        cfg_info_col.setSpacing(2)
        self.lbl_cfg_status_title = QLabel("Step 1: Configure Project First")
        self.lbl_cfg_status_title.setStyleSheet(
            "font-weight: 700; font-size: 13px; color: #111827; background: transparent;"
        )
        self.lbl_cfg_status_detail = QLabel("No project configured. Select a project and configure settings before scanning.")
        self.lbl_cfg_status_detail.setStyleSheet(
            "font-size: 11px; color: #6b7280; background: transparent;"
        )
        self.lbl_cfg_status_detail.setWordWrap(True)
        cfg_info_col.addWidget(self.lbl_cfg_status_title)
        cfg_info_col.addWidget(self.lbl_cfg_status_detail)
        banner_layout.addLayout(cfg_info_col, 1)

        # Quick Project & Paper Code Selectors directly on Live Screen
        live_combo_style = f"""
            QComboBox#comboLiveProject, QComboBox#comboLivePaper {{
                background-color: #ffffff;
                color: #111827;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                padding: 4px 28px 4px 10px;
                font-size: 12px;
                font-weight: 500;
                min-height: 28px;
            }}
            QComboBox#comboLiveProject:hover, QComboBox#comboLivePaper:hover {{
                border-color: #0f766e;
                background-color: #f8fafc;
            }}
            QComboBox#comboLiveProject:focus, QComboBox#comboLivePaper:focus {{
                border: 1.5px solid #0f766e;
                background-color: #ffffff;
            }}
            QComboBox#comboLiveProject:disabled, QComboBox#comboLivePaper:disabled {{
                background-color: #f3f4f6;
                color: #9ca3af;
                border-color: #e5e7eb;
            }}
            QComboBox#comboLiveProject::drop-down, QComboBox#comboLivePaper::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border: none;
                background: transparent;
            }}
            QComboBox#comboLiveProject::down-arrow, QComboBox#comboLivePaper::down-arrow {{
                image: url({CHEVRON_DOWN_LIGHT});
                width: 13px;
                height: 13px;
            }}
            QComboBox#comboLiveProject::down-arrow:hover, QComboBox#comboLivePaper::down-arrow:hover {{
                image: url({CHEVRON_DOWN_LIGHT_HOVER});
            }}
            QComboBox#comboLiveProject::down-arrow:disabled, QComboBox#comboLivePaper::down-arrow:disabled {{
                image: url({CHEVRON_DOWN_LIGHT_DISABLED});
            }}
            QComboBox#comboLiveProject QAbstractItemView, QComboBox#comboLivePaper QAbstractItemView {{
                background-color: #ffffff;
                color: #111827;
                border: 1px solid #e2e8e6;
                border-radius: 6px;
                selection-background-color: #ccfbf1;
                selection-color: #0f766e;
                padding: 4px;
                outline: none;
            }}
        """

        self.lbl_live_proj = QLabel("Project:")
        self.lbl_live_proj.setStyleSheet("font-weight: 600; font-size: 12px; color: #94a3b8; background: transparent; margin-left: 6px;")
        banner_layout.addWidget(self.lbl_live_proj)

        self.combo_live_project = QComboBox()
        self.combo_live_project.setObjectName("comboLiveProject")
        self.combo_live_project.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.combo_live_project.setMinimumWidth(150)
        self.combo_live_project.setMaximumWidth(280)
        self.combo_live_project.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.combo_live_project.view().setMinimumWidth(240)
        self.combo_live_project.setToolTip("Select active examination project directly on Live Screen")
        self.combo_live_project.setStyleSheet(live_combo_style)
        self.combo_live_project.currentIndexChanged.connect(self._on_live_project_changed)
        banner_layout.addWidget(self.combo_live_project)

        self.lbl_live_paper = QLabel("Paper Code:")
        self.lbl_live_paper.setStyleSheet("font-weight: 600; font-size: 12px; color: #94a3b8; background: transparent; margin-left: 6px;")
        banner_layout.addWidget(self.lbl_live_paper)

        self.combo_live_paper = QComboBox()
        self.combo_live_paper.setObjectName("comboLivePaper")
        self.combo_live_paper.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.combo_live_paper.setMinimumWidth(160)
        self.combo_live_paper.setMaximumWidth(320)
        self.combo_live_paper.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.combo_live_paper.view().setMinimumWidth(280)
        self.combo_live_paper.setToolTip("Select active paper code for scanning directly on Live Screen")
        self.combo_live_paper.setStyleSheet(live_combo_style)
        self.combo_live_paper.currentIndexChanged.connect(self._on_live_paper_changed)
        banner_layout.addWidget(self.combo_live_paper)

        self.lbl_live_bundle = QLabel("Bundle No:*")
        self.lbl_live_bundle.setStyleSheet("font-weight: 700; font-size: 12px; color: #374151; background: transparent; margin-left: 6px;")
        banner_layout.addWidget(self.lbl_live_bundle)

        self.txt_live_bundle_no = QLineEdit()
        self.txt_live_bundle_no.setObjectName("txtLiveBundleNo")
        self.txt_live_bundle_no.setPlaceholderText("Bundle No.*")
        self.txt_live_bundle_no.setFixedHeight(30)
        self.txt_live_bundle_no.setMinimumWidth(95)
        self.txt_live_bundle_no.setMaximumWidth(135)
        self.txt_live_bundle_no.setStyleSheet("""
            QLineEdit#txtLiveBundleNo {
                background-color: #ffffff;
                color: #111827;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 600;
            }
            QLineEdit#txtLiveBundleNo:focus {
                border: 1.5px solid #0f766e;
                background-color: #ffffff;
            }
        """)
        self.txt_live_bundle_no.setToolTip("Compulsory physical Bundle Number recorded with each scanned PDF before starting scanning")
        self.txt_live_bundle_no.textChanged.connect(lambda _txt: self._update_live_config_banner())
        banner_layout.addWidget(self.txt_live_bundle_no)

        # Quick-action buttons
        self.btn_live_configure = QPushButton("Configure Project")
        self.btn_live_configure.setIcon(get_svg_icon(SVG_SETTINGS, "#ffffff", 14))
        self.btn_live_configure.setObjectName("primaryButton")
        self.btn_live_configure.setFixedHeight(32)
        self.btn_live_configure.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_live_configure.clicked.connect(self._nav_to_project_dashboard)
        banner_layout.addWidget(self.btn_live_configure)

        self.btn_start_scan_session = QPushButton("Start Scanning Session")
        self.btn_start_scan_session.setIcon(get_svg_icon(SVG_PLAY_SCAN, "#ffffff", 14))
        self.btn_start_scan_session.setObjectName("primaryButton")
        self.btn_start_scan_session.setFixedHeight(32)
        self.btn_start_scan_session.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_scan_session.setEnabled(False)
        self.btn_start_scan_session.clicked.connect(self._start_live_scan_session)
        banner_layout.addWidget(self.btn_start_scan_session)

        self.btn_stop_scan_session = QPushButton("Stop Session")
        self.btn_stop_scan_session.setObjectName("dangerButton")
        self.btn_stop_scan_session.setFixedHeight(32)
        self.btn_stop_scan_session.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_scan_session.setVisible(False)
        self.btn_stop_scan_session.clicked.connect(self._stop_live_scan_session)
        banner_layout.addWidget(self.btn_stop_scan_session)

        layout.addWidget(self.live_config_banner)

        # ─────────────────────────────────────────────────────────
        # Step 2: On-the-Go PDF Status Bar
        # ─────────────────────────────────────────────────────────
        self.live_pdf_status_bar = QFrame()
        self.live_pdf_status_bar.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
            }
        """)
        pdf_status_layout = QHBoxLayout(self.live_pdf_status_bar)
        pdf_status_layout.setContentsMargins(12, 7, 12, 7)
        pdf_status_layout.setSpacing(10)

        lbl_pdf_icon = QLabel()
        lbl_pdf_icon.setPixmap(get_svg_icon(SVG_AUDIT, "#0f766e", 18).pixmap(18, 18))
        lbl_pdf_icon.setStyleSheet("background: transparent;")
        pdf_status_layout.addWidget(lbl_pdf_icon)

        self.lbl_live_pdf_status = QLabel("PDF not started — begin scanning to create PDF on the go.")
        self.lbl_live_pdf_status.setStyleSheet(
            "color: #0f766e; font-size: 12px; font-weight: 500; background: transparent;"
        )
        pdf_status_layout.addWidget(self.lbl_live_pdf_status, 1)

        self.lbl_live_pdf_path = QLabel("")
        self.lbl_live_pdf_path.setStyleSheet(
            "color: #64748b; font-size: 10px; background: transparent;"
        )
        self.lbl_live_pdf_path.setWordWrap(False)
        pdf_status_layout.addWidget(self.lbl_live_pdf_path)

        self.live_pdf_status_bar.setVisible(False)
        layout.addWidget(self.live_pdf_status_bar)

        # ─────────────────────────────────────────────────────────
        # Step 3: Scanning Progress Info Card
        # ─────────────────────────────────────────────────────────
        info_card = QFrame()
        info_card.setObjectName("cardFrame")
        ic_layout = QHBoxLayout(info_card)
        ic_layout.setContentsMargins(12, 8, 12, 8)
        ic_layout.setSpacing(12)

        self.lbl_live_status = QLabel("<b>Booklet Status:</b> Idle — configure project and start session first")
        self.lbl_live_status.setObjectName("brandTitle")
        ic_layout.addWidget(self.lbl_live_status)

        self.lbl_live_counter = QLabel("<b>Progress:</b> 0 / 32 Pages")
        self.lbl_live_counter.setObjectName("sectionTitle")
        ic_layout.addWidget(self.lbl_live_counter)

        # Toggle for automatic error popup during fast On-The-Go scanning
        self.chk_auto_popup_alert = QCheckBox("Auto-Popup Alert on Error")
        self.chk_auto_popup_alert.setChecked(False)
        self.chk_auto_popup_alert.setToolTip(
            "When checked, sequence warnings immediately pop up as a blocking dialog.\n"
            "When unchecked (default for fast continuous On-The-Go scanning), errors are marked in the table without stopping the scanner."
        )
        self.chk_auto_popup_alert.setStyleSheet("font-size: 11px; font-weight: 600; color: #475569;")
        ic_layout.addWidget(self.chk_auto_popup_alert)

        ic_layout.addStretch()

        self.btn_correct_page_live = QPushButton("Correct a Page")
        self.btn_correct_page_live.setIcon(get_svg_icon(SVG_REFRESH, "#ffffff", 14))
        self.btn_correct_page_live.setObjectName("primaryButton")
        self.btn_correct_page_live.setFixedHeight(32)
        self.btn_correct_page_live.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_correct_page_live.setToolTip("Rescan or correct an individual page without rescanning the entire booklet")
        self.btn_correct_page_live.clicked.connect(lambda: self.open_page_correction_workflow())
        ic_layout.addWidget(self.btn_correct_page_live)

        self.btn_compile_live = QPushButton("Finalize & Save PDF")
        self.btn_compile_live.setIcon(get_svg_icon(SVG_SAVE, "#ffffff", 14))
        self.btn_compile_live.setObjectName("primaryButton")
        self.btn_compile_live.setFixedHeight(32)
        self.btn_compile_live.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_compile_live.setToolTip("Finalize, stamp Unique Code and save the current booklet PDF")
        self.btn_compile_live.clicked.connect(self._compile_live_booklet)
        self.btn_compile_live.setEnabled(False)
        ic_layout.addWidget(self.btn_compile_live)

        self.btn_clear_live = QPushButton("Reset Booklet")
        self.btn_clear_live.setIcon(get_svg_icon(SVG_REFRESH, "#ffffff", 14))
        self.btn_clear_live.setObjectName("dangerButton")
        self.btn_clear_live.setFixedHeight(32)
        self.btn_clear_live.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_live.clicked.connect(lambda _checked=False: self.clear_all_session_pages(keep_session_active=False))
        ic_layout.addWidget(self.btn_clear_live)

        layout.addWidget(info_card)

        # ─────────────────────────────────────────────────────────
        # Scanned Pages Live Table (6 columns — added PDF status)
        # ─────────────────────────────────────────────────────────
        self.table_live_pages = QTableWidget()
        self.table_live_pages.setColumnCount(6)
        self.table_live_pages.setHorizontalHeaderLabels([
            "Scan #", "Detected Page No", "Raw OCR Text", "Confidence", "Validation Status", "PDF Status"
        ])
        self.table_live_pages.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_live_pages.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_live_pages.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_live_pages.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table_live_pages.verticalHeader().setVisible(False)
        self.table_live_pages.setAlternatingRowColors(True)
        self.table_live_pages.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_live_pages.verticalHeader().setDefaultSectionSize(40)
        self.table_live_pages.doubleClicked.connect(self._on_live_table_row_double_clicked)
        layout.addWidget(self.table_live_pages)

    # -------------------------------------------------------------
    # Tab 4: PDF Audit Records & Traceability
    # -------------------------------------------------------------
    def _setup_records_tab(self):
        layout = QVBoxLayout(self.tab_records)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)

        # Standardized Web Page Header with Project Dropdown matching Paper Codes page
        self.header_records = WebPageHeaderWidget(
            title="PDF Audit Records & Synchronized Booklets",
            subtitle="Inspect scanned answer booklets, barcode traceability, and server synchronization status",
            title_icon=SVG_AUDIT,
            active_tab_id="allocations",
            show_nav_tabs=False,
            allow_all_projects=True,
            parent=self.tab_records
        )
        self.header_records.project_changed.connect(self._on_records_header_project_changed)
        self.header_records.tab_clicked.connect(self._on_header_nav_tab_clicked)
        self.btn_records_back = None
        layout.addWidget(self.header_records)

        # Compact Search & Action Bar Row
        search_widget = QWidget()
        search_widget.setFixedHeight(38)
        search_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        search_row = QHBoxLayout(search_widget)
        search_row.setContentsMargins(0, 2, 0, 2)
        search_row.setSpacing(8)

        self.txt_search_records = QLineEdit()
        self.txt_search_records.setPlaceholderText("Search by Unique Code, PDF Name, or Inbuilt Code...")
        self.txt_search_records.setMinimumWidth(220)
        self.txt_search_records.setMaximumWidth(360)
        self.txt_search_records.setFixedHeight(34)
        self.txt_search_records.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_records.textChanged.connect(self._search_records)
        search_row.addWidget(self.txt_search_records, 1)

        search_row.addStretch(1)

        btn_sync = QPushButton("Sync with Server")
        btn_sync.setIcon(get_svg_icon(SVG_DATABASE, "#ffffff", 14))
        btn_sync.setObjectName("primaryButton")
        btn_sync.setFixedHeight(34)
        btn_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sync.clicked.connect(self._open_sync_dialog)
        search_row.addWidget(btn_sync)

        layout.addWidget(search_widget)

        # Windows Explorer-style Horizontal Split: Table (Left) + Inline PDF Preview Pane (Right Half)
        self.records_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.records_splitter.setChildrenCollapsible(False)
        self.records_splitter.setHandleWidth(6)
        self.records_splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.records_splitter.setStyleSheet("""
            QSplitter::handle {
                background-color: #e2e8f0;
                border-radius: 3px;
            }
            QSplitter::handle:hover {
                background-color: #0f766e;
            }
        """)

        # Table (Left) wrapped so table stays top-aligned while right preview pane fills full height
        left_pane = QWidget()
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        self.table_records = QTableWidget()
        self.table_records.setColumnCount(7)
        self.table_records.setHorizontalHeaderLabels([
            "S.No.", "PDF Name", "Unique Code", "Inbuilt Barcode",
            "Bundle No", "Pages", "Server Sync"
        ])
        self.table_records.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_records.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_records.setColumnWidth(0, 48)
        self.table_records.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table_records.setColumnWidth(3, 110)
        for col_idx in (4, 5, 6):
            self.table_records.horizontalHeader().setSectionResizeMode(col_idx, QHeaderView.ResizeMode.ResizeToContents)
        self.table_records.verticalHeader().setVisible(False)
        self.table_records.setAlternatingRowColors(True)
        self.table_records.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_records.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_records.verticalHeader().setDefaultSectionSize(40)
        self.table_records.clicked.connect(lambda _index: self._open_selected_pdf(from_double_click=True))
        self.table_records.doubleClicked.connect(lambda _index: self._open_selected_pdf(from_double_click=True))
        self.container_records = PaginatedTableContainer(self.table_records, self.service_records)
        left_layout.addWidget(self.container_records)
        left_layout.addStretch(1)
        self.records_splitter.addWidget(left_pane)

        # Inline PDF Preview Pane (Right Half — hidden until a PDF row is clicked)
        self.records_pdf_preview_panel = self._build_records_pdf_preview_panel()
        self.records_pdf_preview_panel.setVisible(False)
        self.records_splitter.addWidget(self.records_pdf_preview_panel)
        self.records_splitter.setStretchFactor(0, 1)
        self.records_splitter.setStretchFactor(1, 1)

        layout.addWidget(self.records_splitter, 1)

    # -------------------------------------------------------------
    # Master Data Pages (Subjects, Paper Codes, Barcodes, Templates)
    # -------------------------------------------------------------
    def _setup_masters_pages(self):
        # 1. Subjects Page
        self.tab_sub = QWidget()
        sub_layout = QVBoxLayout(self.tab_sub)
        sub_layout.setContentsMargins(14, 14, 14, 14)
        sub_layout.setSpacing(10)

        top_bar_sub = self._create_page_top_bar("Masters / <b>Subjects Registry</b>")
        sub_layout.addWidget(top_bar_sub)

        sub_toolbar_widget = QWidget()
        sub_toolbar_widget.setFixedHeight(42)
        sub_toolbar = QHBoxLayout(sub_toolbar_widget)
        sub_toolbar.setContentsMargins(0, 4, 0, 4)
        sub_toolbar.setSpacing(10)

        self.txt_search_subjects = QLineEdit()
        self.txt_search_subjects.setPlaceholderText("Filter subjects by name or code...")
        self.txt_search_subjects.setFixedWidth(340)
        self.txt_search_subjects.setFixedHeight(34)
        self.txt_search_subjects.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_subjects.textChanged.connect(self.service_subjects.set_search)
        sub_toolbar.addWidget(self.txt_search_subjects)

        sub_toolbar.addStretch(1)

        btn_new_sub = QPushButton("Add Subject")
        btn_new_sub.setIcon(get_svg_icon(SVG_PLUS, "#ffffff", 14))
        btn_new_sub.setObjectName("primaryButton")
        btn_new_sub.setFixedHeight(34)
        btn_new_sub.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new_sub.clicked.connect(self._open_new_subject_dialog)
        sub_toolbar.addWidget(btn_new_sub)

        sub_layout.addWidget(sub_toolbar_widget)
        sub_layout.addSpacing(10)

        self.table_subjects = QTableWidget()
        self.table_subjects.setColumnCount(4)
        self.table_subjects.setHorizontalHeaderLabels(["S.No.", "Subject Name", "Subject Code", "Status"])
        self.table_subjects.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_subjects.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table_subjects.setColumnWidth(0, 65)
        self.table_subjects.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table_subjects.setColumnWidth(3, 110)
        self.table_subjects.verticalHeader().setVisible(False)
        self.table_subjects.setAlternatingRowColors(True)
        self.table_subjects.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_subjects.verticalHeader().setDefaultSectionSize(40)
        self.container_subjects = PaginatedTableContainer(self.table_subjects, self.service_subjects)
        sub_layout.addWidget(self.container_subjects)
        sub_layout.addStretch(1)

        # 2. Paper Codes Page / Papers & Sections Management (Matching Web OSM Portal)
        self.tab_papers = QWidget()
        papers_layout = QVBoxLayout(self.tab_papers)
        papers_layout.setContentsMargins(14, 14, 14, 14)
        papers_layout.setSpacing(12)

        # Standardized Web Page Header matching Web Portal (ProjectConfigHeader.jsx)
        self.header_papers = WebPageHeaderWidget(
            title="Examination Papers",
            subtitle="View Registered Paper Details",
            active_tab_id="papers",
            show_nav_tabs=False,
            parent=self.tab_papers
        )
        self.header_papers.project_changed.connect(self._on_header_project_changed)
        self.header_papers.tab_clicked.connect(self._on_header_nav_tab_clicked)
        papers_layout.addWidget(self.header_papers)

        # Sub-tab & Action Toolbar (Read-only mode: title on left, search on right)
        self.toolbar_papers = WebSubTabToolbar(read_only=True, show_refresh=False, parent=self.tab_papers)
        self.toolbar_papers.search_changed.connect(self.service_papers.set_search)
        papers_layout.addWidget(self.toolbar_papers)

        # 7-column read-only table widget
        self.table_papers = QTableWidget()
        self.table_papers.setColumnCount(7)
        self.table_papers.setHorizontalHeaderLabels([
            "PAPER CODE",
            "PAPER NAME",
            "CATCH NO",
            "PAPER NO",
            "SUBJECT",
            "TOTAL QS",
            "MAX MARKS"
        ])
        header = self.table_papers.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for col_idx in (0, 2, 3, 5, 6):
            header.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.ResizeToContents)
        for col_idx in (1, 4):
            header.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.Stretch)
        self.table_papers.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.table_papers.verticalHeader().setVisible(False)
        self.table_papers.verticalHeader().setDefaultSectionSize(38)
        self.table_papers.setAlternatingRowColors(False)
        self.table_papers.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table_papers.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table_papers.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_papers.setShowGrid(False)
        self.table_papers.setStyleSheet("""
            QTableWidget {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                gridline-color: transparent;
                selection-background-color: transparent;
            }
            QTableWidget::item {
                border-bottom: 1px solid #f1f5f9;
                padding: 2px 6px;
            }
            QTableWidget::item:selected {
                background-color: transparent;
            }
            QHeaderView::section {
                background-color: #ffffff;
                color: #475569;
                font-weight: 800;
                font-size: 11px;
                padding: 6px 8px;
                border: none;
                border-bottom: 1px solid #cbd5e1;
            }
        """)

        self.container_papers = PaginatedTableContainer(self.table_papers, self.service_papers)
        papers_layout.addWidget(self.container_papers)
        papers_layout.addStretch(1)

        # 3. Barcodes Page
        self.tab_bc = QWidget()
        bc_layout = QVBoxLayout(self.tab_bc)
        bc_layout.setContentsMargins(14, 14, 14, 14)
        bc_layout.setSpacing(10)

        top_bar_bc = self._create_page_top_bar("Masters / <b>Unique Code Rules & Specifications</b>")
        bc_layout.addWidget(top_bar_bc)

        bc_toolbar_widget = QWidget()
        bc_toolbar_widget.setFixedHeight(42)
        bc_toolbar = QHBoxLayout(bc_toolbar_widget)
        bc_toolbar.setContentsMargins(0, 4, 0, 4)
        bc_toolbar.setSpacing(10)

        self.txt_search_barcodes = QLineEdit()
        self.txt_search_barcodes.setPlaceholderText("Filter unique code rules...")
        self.txt_search_barcodes.setFixedWidth(340)
        self.txt_search_barcodes.setFixedHeight(34)
        self.txt_search_barcodes.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_barcodes.textChanged.connect(self.service_barcodes.set_search)
        bc_toolbar.addWidget(self.txt_search_barcodes)

        bc_toolbar.addStretch(1)

        btn_new_bc = QPushButton("Setup Unique Code Rule")
        btn_new_bc.setIcon(get_svg_icon(SVG_PLUS, "#ffffff", 14))
        btn_new_bc.setObjectName("primaryButton")
        btn_new_bc.setFixedHeight(34)
        btn_new_bc.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new_bc.clicked.connect(self._open_barcode_editor_dialog)
        bc_toolbar.addWidget(btn_new_bc)

        bc_layout.addWidget(bc_toolbar_widget)
        bc_layout.addSpacing(10)

        self.table_barcodes = QTableWidget()
        self.table_barcodes.setColumnCount(5)
        self.table_barcodes.setHorizontalHeaderLabels([
            "S.No.", "Unique Code Rule Name", "Format / Structure", "First-Page Position", "Status"
        ])
        self.table_barcodes.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_barcodes.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table_barcodes.setColumnWidth(0, 65)
        self.table_barcodes.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.table_barcodes.setColumnWidth(4, 110)
        self.table_barcodes.verticalHeader().setVisible(False)
        self.table_barcodes.setAlternatingRowColors(True)
        self.table_barcodes.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_barcodes.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_barcodes.doubleClicked.connect(self._on_barcode_table_double_clicked)
        self.table_barcodes.verticalHeader().setDefaultSectionSize(40)
        self.container_barcodes = PaginatedTableContainer(self.table_barcodes, self.service_barcodes)
        bc_layout.addWidget(self.container_barcodes)
        bc_layout.addStretch(1)

        # 4. Templates Page
        self.tab_tpl = QWidget()
        tpl_layout = QVBoxLayout(self.tab_tpl)
        tpl_layout.setContentsMargins(14, 14, 14, 14)
        tpl_layout.setSpacing(10)

        top_bar_tpl = self._create_page_top_bar("Masters / <b>Visual Templates Registry</b>")
        tpl_layout.addWidget(top_bar_tpl)

        tpl_toolbar_widget = QWidget()
        tpl_toolbar_widget.setFixedHeight(42)
        tpl_toolbar = QHBoxLayout(tpl_toolbar_widget)
        tpl_toolbar.setContentsMargins(0, 4, 0, 4)
        tpl_toolbar.setSpacing(10)

        self.txt_search_templates = QLineEdit()
        self.txt_search_templates.setPlaceholderText("Filter templates...")
        self.txt_search_templates.setFixedWidth(340)
        self.txt_search_templates.setFixedHeight(34)
        self.txt_search_templates.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_templates.textChanged.connect(self.service_templates.set_search)
        tpl_toolbar.addWidget(self.txt_search_templates)

        tpl_toolbar.addStretch(1)

        btn_new_tpl = QPushButton("Visual Template Creator")
        btn_new_tpl.setIcon(get_svg_icon(SVG_PLUS, "#ffffff", 14))
        btn_new_tpl.setObjectName("primaryButton")
        btn_new_tpl.setFixedHeight(34)
        btn_new_tpl.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new_tpl.clicked.connect(self._open_new_template_dialog)
        tpl_toolbar.addWidget(btn_new_tpl)

        btn_edit_tpl = QPushButton("Edit Selected")
        btn_edit_tpl.setIcon(get_svg_icon(SVG_LAYOUT, "#ffffff", 14))
        btn_edit_tpl.setObjectName("primaryButton")
        btn_edit_tpl.setFixedHeight(34)
        btn_edit_tpl.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_edit_tpl.clicked.connect(self._edit_selected_table_template)
        tpl_toolbar.addWidget(btn_edit_tpl)

        btn_del_tpl = QPushButton("Delete")
        btn_del_tpl.setIcon(get_svg_icon(SVG_TRASH, "#ffffff", 14))
        btn_del_tpl.setFixedHeight(34)
        btn_del_tpl.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del_tpl.setStyleSheet("""
            QPushButton {
                background-color: #dc2626;
                color: #ffffff;
                border: 1px solid #dc2626;
                border-radius: 6px;
                padding: 4px 14px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #b91c1c;
                border-color: #b91c1c;
            }
        """)
        btn_del_tpl.clicked.connect(self._delete_selected_table_template)
        tpl_toolbar.addWidget(btn_del_tpl)

        tpl_layout.addWidget(tpl_toolbar_widget)
        tpl_layout.addSpacing(10)

        self.table_templates = QTableWidget()
        self.table_templates.setColumnCount(9)
        self.table_templates.setHorizontalHeaderLabels([
            "", "Template Name", "Total Pages", "Page Range", "Skip Pages", "DPI / Quality", "Page No ROI", "Blur Area", "Actions"
        ])
        if self.table_templates.horizontalHeaderItem(0):
            self.table_templates.horizontalHeaderItem(0).setToolTip("Click to select / deselect all visible templates")
        self.table_templates.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_templates.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_templates.setColumnWidth(0, 44)
        self.table_templates.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_templates.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_templates.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table_templates.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table_templates.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeMode.Fixed)
        self.table_templates.setColumnWidth(8, 95)
        self.table_templates.verticalHeader().setVisible(False)
        self.table_templates.setAlternatingRowColors(True)
        self.table_templates.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table_templates.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table_templates.setStyleSheet("""
            QTableWidget {
                background-color: #ffffff;
                selection-background-color: transparent;
                selection-color: #1e293b;
            }
            QTableWidget::item:selected {
                background-color: transparent;
                color: #1e293b;
            }
            QTableWidget::item:focus {
                background-color: transparent;
                outline: none;
            }
        """)
        self.table_templates.verticalHeader().setDefaultSectionSize(40)
        self.table_templates.doubleClicked.connect(self._on_template_table_double_clicked)
        self.container_templates = PaginatedTableContainer(self.table_templates, self.service_templates)
        self.container_templates.header_view.sectionClicked.connect(self._on_templates_header_clicked)
        tpl_layout.addWidget(self.container_templates)
        tpl_layout.addStretch(1)

    # -------------------------------------------------------------
    # Missing Booklet Triangulation Audit & Master Question Papers
    # -------------------------------------------------------------
    def _create_tri_metric_card(self, title: str, initial_value: str, color_hex: str, subtitle: str) -> QFrame:
        card = QFrame()
        card.setObjectName("statCard")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(14, 12, 14, 12)
        c_layout.setSpacing(4)

        lbl_sub = QLabel(subtitle.upper())
        lbl_sub.setObjectName("statCardTitle")
        lbl_sub.setStyleSheet("color: #6b7280; font-size: 11px; font-weight: 700; text-transform: uppercase; border: none; background: transparent;")
        c_layout.addWidget(lbl_sub)

        lbl_val = QLabel(initial_value)
        lbl_val.setObjectName(f"val_{title.lower()}")
        lbl_val.setStyleSheet(f"font-size: 24px; font-weight: 800; color: {color_hex}; border: none; background: transparent;")
        c_layout.addWidget(lbl_val)

        return card

    def _setup_triangulation_tab(self):
        """Sets up the Missing Booklet Triangulation Audit & Candidate Roster view."""
        layout = QVBoxLayout(self.tab_triangulation)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # Unified Header Row: Title and Subtext on Left, Action Button at Absolute Right
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 4)
        header_row.setSpacing(16)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(4)

        lbl_title = QLabel("Pre-Evaluation Audits / <b>Missing Booklet Triangulation Audit</b>")
        lbl_title.setObjectName("sectionTitle")
        title_col.addWidget(lbl_title)

        header_desc = QLabel(
            "Triangulates registered candidate enrollment rosters, center attendance sheets, and physical scanned answer scripts "
            "to guarantee zero physical scripts are lost, un-scanned, or misplaced."
        )
        header_desc.setWordWrap(True)
        header_desc.setStyleSheet("color: #6b7280; font-size: 12px; line-height: 1.4;")
        title_col.addWidget(header_desc)

        header_row.addLayout(title_col, 1)

        header_row.addStretch(1)

        btn_recalc = QPushButton("Re-Run Triangulation Audit")
        btn_recalc.setIcon(get_svg_icon(SVG_REFRESH, "#ffffff", 14))
        btn_recalc.setObjectName("primaryButton")
        btn_recalc.setFixedHeight(34)
        btn_recalc.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_recalc.clicked.connect(self._refresh_triangulation_data)
        header_row.addWidget(btn_recalc, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        layout.addLayout(header_row)

        # KPI Metric Cards Grid
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)

        self.card_tri_registered = self._create_tri_metric_card("Registered", "0", "#0f766e", "Total Candidates")
        self.card_tri_present = self._create_tri_metric_card("Present", "0", "#22c55e", "Marked Present")
        self.card_tri_absent = self._create_tri_metric_card("Absent", "0", "#94a3b8", "Absentee Logs")
        self.card_tri_scanned = self._create_tri_metric_card("Scanned", "0", "#a855f7", "Scanned Booklets")
        self.card_tri_missing = self._create_tri_metric_card("Missing", "0", "#ef4444", "Missing Booklets")
        self.card_tri_proxy = self._create_tri_metric_card("Conflicts", "0", "#f59e0b", "Absent/Unreg Scanned")

        kpi_row.addWidget(self.card_tri_registered)
        kpi_row.addWidget(self.card_tri_present)
        kpi_row.addWidget(self.card_tri_absent)
        kpi_row.addWidget(self.card_tri_scanned)
        kpi_row.addWidget(self.card_tri_missing)
        kpi_row.addWidget(self.card_tri_proxy)
        layout.addLayout(kpi_row)

        # Reconciliation Status Banner
        self.lbl_tri_banner = QLabel("Audit Status: Calculating reconciliation...")
        self.lbl_tri_banner.setStyleSheet(
            "background-color: #f0fdf4; color: #0f766e; border: 1px solid #ccfbf1; padding: 10px 14px; border-radius: 6px; font-weight: bold; font-size: 13px;"
        )
        layout.addWidget(self.lbl_tri_banner)

        # Sub-tabs for Triangulation details
        self.tri_tabs = QTabWidget()
        self.tri_tabs.setStyleSheet("""
            QTabWidget::pane { border: 1px solid #e2e8e6; border-radius: 6px; background-color: #ffffff; }
            QTabBar::tab { background: #f1f5f9; color: #4b5563; padding: 8px 16px; margin-right: 4px; border-top-left-radius: 4px; border-top-right-radius: 4px; font-weight: 600; }
            QTabBar::tab:selected { background: #0f766e; color: white; font-weight: bold; }
            QTabBar::tab:selected:hover { background: #0d655e; }
            QTabBar::tab:hover:!selected { background: #e2e8f0; color: #111827; }
        """)

        # Tab 1: Missing Booklets Table
        tab_missing_widget = QWidget()
        missing_layout = QVBoxLayout(tab_missing_widget)
        missing_layout.setContentsMargins(12, 10, 12, 10)
        missing_layout.setSpacing(8)

        missing_toolbar_widget = QWidget()
        missing_toolbar_widget.setFixedHeight(40)
        missing_toolbar_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        missing_toolbar = QHBoxLayout(missing_toolbar_widget)
        missing_toolbar.setContentsMargins(0, 2, 0, 4)
        missing_toolbar.setSpacing(10)

        self.txt_search_missing = QLineEdit()
        self.txt_search_missing.setPlaceholderText("Filter missing scripts by Roll No, Name, Center, or Subject...")
        self.txt_search_missing.setFixedWidth(340)
        self.txt_search_missing.setFixedHeight(34)
        self.txt_search_missing.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_missing.textChanged.connect(self.service_missing.set_search)
        missing_toolbar.addWidget(self.txt_search_missing)

        missing_toolbar.addStretch(1)

        btn_export_missing = QPushButton("Export Missing Scripts CSV")
        btn_export_missing.setObjectName("secondaryAccentButton")
        btn_export_missing.setFixedHeight(34)
        btn_export_missing.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_export_missing.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 14px;
                font-size: 11.5px;
                font-weight: 600;
                color: #0f766e;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
                border-color: #0f766e;
            }
        """)
        btn_export_missing.clicked.connect(self._export_missing_booklets_csv)
        missing_toolbar.addWidget(btn_export_missing)

        missing_layout.addWidget(missing_toolbar_widget)
        missing_layout.addSpacing(6)

        self.table_missing_booklets = QTableWidget()
        self.table_missing_booklets.setColumnCount(7)
        self.table_missing_booklets.setHorizontalHeaderLabels([
            "Roll Number", "Candidate Name", "Center Code", "Subject Code", "Attendance", "Discrepancy Severity", "Desk Actions"
        ])
        self.table_missing_booklets.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_missing_booklets.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_missing_booklets.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table_missing_booklets.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table_missing_booklets.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.table_missing_booklets.verticalHeader().setVisible(False)
        self.table_missing_booklets.setAlternatingRowColors(True)
        self.table_missing_booklets.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_missing_booklets.verticalHeader().setDefaultSectionSize(40)
        self.container_missing = PaginatedTableContainer(self.table_missing_booklets, self.service_missing)
        missing_layout.addWidget(self.container_missing)
        missing_layout.addStretch(1)

        self.tri_tabs.addTab(tab_missing_widget, "Missing Physical Booklets (0)")

        # Tab 2: Full Master Candidate Roster
        tab_roster_widget = QWidget()
        roster_layout = QVBoxLayout(tab_roster_widget)
        roster_layout.setContentsMargins(12, 10, 12, 10)
        roster_layout.setSpacing(8)

        roster_toolbar_widget = QWidget()
        roster_toolbar_widget.setFixedHeight(40)
        roster_toolbar_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        roster_toolbar = QHBoxLayout(roster_toolbar_widget)
        roster_toolbar.setContentsMargins(0, 2, 0, 4)
        roster_toolbar.setSpacing(8)

        self.txt_search_roster = QLineEdit()
        self.txt_search_roster.setPlaceholderText("Search candidate roster...")
        self.txt_search_roster.setFixedWidth(280)
        self.txt_search_roster.setFixedHeight(34)
        self.txt_search_roster.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_roster.textChanged.connect(self.service_roster.set_search)
        roster_toolbar.addWidget(self.txt_search_roster)

        self.combo_filter_attendance = QComboBox()
        self.combo_filter_attendance.addItems(["All Attendance", "Present", "Absent", "Malpractice"])
        self.combo_filter_attendance.setFixedHeight(34)
        self.combo_filter_attendance.currentTextChanged.connect(lambda _: self._refresh_triangulation_data())
        roster_toolbar.addWidget(self.combo_filter_attendance)

        self.combo_filter_scanned = QComboBox()
        self.combo_filter_scanned.addItems(["All Scan States", "Scanned Only", "Un-scanned Only"])
        self.combo_filter_scanned.setFixedHeight(34)
        self.combo_filter_scanned.currentTextChanged.connect(lambda _: self._refresh_triangulation_data())
        roster_toolbar.addWidget(self.combo_filter_scanned)

        roster_toolbar.addStretch(1)

        btn_import_roster = QPushButton("Import Roster CSV")
        btn_import_roster.setObjectName("primaryButton")
        btn_import_roster.setFixedHeight(34)
        btn_import_roster.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_import_roster.clicked.connect(self._import_roster_csv)
        roster_toolbar.addWidget(btn_import_roster)

        btn_sample_roster = QPushButton("Sample CSV")
        btn_sample_roster.setObjectName("secondaryAccentButton")
        btn_sample_roster.setFixedHeight(34)
        btn_sample_roster.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sample_roster.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 14px;
                font-size: 11.5px;
                font-weight: 600;
                color: #0f766e;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
                border-color: #0f766e;
            }
        """)
        btn_sample_roster.clicked.connect(self._export_sample_roster_csv)
        roster_toolbar.addWidget(btn_sample_roster)

        btn_export_roster = QPushButton("Export Roster")
        btn_export_roster.setObjectName("primaryButton")
        btn_export_roster.setFixedHeight(34)
        btn_export_roster.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_export_roster.clicked.connect(self._export_roster_csv)
        roster_toolbar.addWidget(btn_export_roster)

        roster_layout.addWidget(roster_toolbar_widget)
        roster_layout.addSpacing(6)

        self.table_candidate_roster = QTableWidget()
        self.table_candidate_roster.setColumnCount(10)
        self.table_candidate_roster.setHorizontalHeaderLabels([
            "S.No.", "Roll Number", "Candidate Name", "Center Code", "Subject Code", "Category", "Attendance", "Scanned?", "Scanned Barcode", "Actions"
        ])
        self.table_candidate_roster.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_candidate_roster.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table_candidate_roster.setColumnWidth(0, 65)
        self.table_candidate_roster.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_candidate_roster.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Interactive)
        self.table_candidate_roster.setColumnWidth(6, 110)
        self.table_candidate_roster.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        self.table_candidate_roster.horizontalHeader().setSectionResizeMode(9, QHeaderView.ResizeMode.ResizeToContents)
        self.table_candidate_roster.verticalHeader().setVisible(False)
        self.table_candidate_roster.setAlternatingRowColors(True)
        self.table_candidate_roster.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_candidate_roster.verticalHeader().setDefaultSectionSize(40)
        self.container_roster = PaginatedTableContainer(self.table_candidate_roster, self.service_roster)
        roster_layout.addWidget(self.container_roster)
        roster_layout.addStretch(1)

        self.tri_tabs.addTab(tab_roster_widget, "Candidate Roster & Attendance Register")
        layout.addWidget(self.tri_tabs)

    def _setup_receive_copies_tab(self):
        """Sets up the Receive Copies & Auto-Bundle Creation page."""
        layout = QVBoxLayout(self.tab_receive_copies)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # Header Row
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 2)
        header_row.setSpacing(14)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(3)

        lbl_title = QLabel("Operations Hub / <b>Receive Copies & Bundle Creation</b>")
        lbl_title.setObjectName("sectionTitle")
        title_col.addWidget(lbl_title)

        lbl_desc = QLabel(
            "Receive physical answer booklet copies under a Project and Paper Code, and optionally "
            "auto-split them into numbered bundles of a fixed copy quantity."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("color: #6b7280; font-size: 12px;")
        title_col.addWidget(lbl_desc)
        header_row.addLayout(title_col, 1)

        btn_refresh = QPushButton("Refresh")
        btn_refresh.setIcon(get_svg_icon(SVG_REFRESH, "#ffffff", 14))
        btn_refresh.setObjectName("primaryButton")
        btn_refresh.setFixedHeight(34)
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.clicked.connect(self._refresh_receive_copies_page)
        header_row.addWidget(btn_refresh, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header_row)

        # KPI Cards Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.card_rc_copies = self._create_tri_metric_card("RC_Copies", "0", "#2563eb", "Copies Received")
        self.card_rc_bundles = self._create_tri_metric_card("RC_Bundles", "0", "#7c3aed", "Bundles Created")
        self.card_rc_pending = self._create_tri_metric_card("RC_Pending", "0", "#d97706", "Pending Bundles")
        kpi_row.addWidget(self.card_rc_copies)
        kpi_row.addWidget(self.card_rc_bundles)
        kpi_row.addWidget(self.card_rc_pending)
        layout.addLayout(kpi_row)

        # Intake Form Card
        grp_intake = QGroupBox("Receive Physical Copies & Auto-Create Bundles")
        grp_layout = QVBoxLayout(grp_intake)
        grp_layout.setContentsMargins(14, 16, 14, 14)
        grp_layout.setSpacing(10)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        spin_style = """
            QSpinBox {
                background-color: #ffffff;
                color: #111827;
                border: 1.5px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 24px 4px 8px;
                font-size: 13px;
                font-weight: 700;
            }
            QSpinBox:focus { border-color: #0f766e; }
            QSpinBox:disabled { background-color: #f1f5f9; color: #94a3b8; }
        """

        grid.addWidget(QLabel("<b>Project:*</b>"), 0, 0)
        self.combo_rc_project = QComboBox()
        self.combo_rc_project.setMinimumHeight(34)
        self.combo_rc_project.currentIndexChanged.connect(self._on_rc_project_changed)
        grid.addWidget(self.combo_rc_project, 0, 1)

        grid.addWidget(QLabel("<b>Paper Code:*</b>"), 0, 2)
        self.combo_rc_paper = QComboBox()
        self.combo_rc_paper.setMinimumHeight(34)
        self.combo_rc_paper.currentIndexChanged.connect(self._update_rc_split_preview)
        grid.addWidget(self.combo_rc_paper, 0, 3)

        grid.addWidget(QLabel("<b>Copies Received:*</b>"), 0, 4)
        self.spin_rc_copies = BlankZeroSpinBox()
        self.spin_rc_copies.setRange(0, 1000000)
        self.spin_rc_copies.setValue(0)
        self.spin_rc_copies.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_rc_copies.setMinimumWidth(120)
        self.spin_rc_copies.setFixedHeight(34)
        self.spin_rc_copies.setStyleSheet(spin_style)
        self.spin_rc_copies.valueChanged.connect(self._update_rc_split_preview)
        grid.addWidget(self.spin_rc_copies, 0, 5)

        grid.addWidget(QLabel("<b>Bundle Quantity:*</b>"), 1, 0)
        self.spin_rc_bundle_qty = BlankZeroSpinBox()
        self.spin_rc_bundle_qty.setRange(0, 100000)
        self.spin_rc_bundle_qty.setValue(0)
        self.spin_rc_bundle_qty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_rc_bundle_qty.setMinimumWidth(120)
        self.spin_rc_bundle_qty.setFixedHeight(34)
        self.spin_rc_bundle_qty.setStyleSheet(spin_style)
        self.spin_rc_bundle_qty.setToolTip("Number of copies per bundle (remainder forms the final bundle)")
        self.spin_rc_bundle_qty.valueChanged.connect(self._update_rc_split_preview)
        grid.addWidget(self.spin_rc_bundle_qty, 1, 1)

        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(3, 2)
        grid.setColumnStretch(5, 1)
        grp_layout.addLayout(grid)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(12)

        self.lbl_rc_split_preview = QLabel("")
        self.lbl_rc_split_preview.setWordWrap(True)
        self.lbl_rc_split_preview.setStyleSheet(
            "background-color: #f0fdf4; color: #0f766e; border: 1px solid #99f6e4; "
            "border-radius: 6px; padding: 8px 12px; font-weight: 700; font-size: 12px;"
        )
        preview_row.addWidget(self.lbl_rc_split_preview, 1)

        self.btn_rc_save = QPushButton("  Receive Copies && Create Bundles")
        self.btn_rc_save.setIcon(get_svg_icon(SVG_SAVE, "#ffffff", 15))
        self.btn_rc_save.setFixedHeight(38)
        self.btn_rc_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rc_save.setStyleSheet(
            "QPushButton { background-color: #059669; color: #ffffff; border: none; border-radius: 6px; "
            "font-weight: 700; font-size: 12.5px; padding: 0 18px; }"
            "QPushButton:hover { background-color: #047857; }"
        )
        self.btn_rc_save.clicked.connect(self._save_receive_copies)
        preview_row.addWidget(self.btn_rc_save)

        grp_layout.addLayout(preview_row)
        layout.addWidget(grp_intake)

        # Bottom Split: Receipts History (Left) & Created Bundles (Right)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(6)

        # Left Panel: Receipts
        grp_receipts = QGroupBox("Received Copies Log (copy_receipts)")
        rec_layout = QVBoxLayout(grp_receipts)
        rec_layout.setContentsMargins(10, 14, 10, 10)
        rec_layout.setSpacing(8)

        rec_toolbar = QHBoxLayout()
        rec_toolbar.setSpacing(8)
        self.txt_rc_search = QLineEdit()
        self.txt_rc_search.setPlaceholderText("Filter by Paper Code or Project...")
        self.txt_rc_search.setFixedHeight(32)
        self.txt_rc_search.textChanged.connect(lambda: self._refresh_rc_receipts_table())
        rec_toolbar.addWidget(self.txt_rc_search, 1)

        self.combo_rc_filter_project = QComboBox()
        self.combo_rc_filter_project.setFixedHeight(32)
        self.combo_rc_filter_project.setMinimumWidth(160)
        self.combo_rc_filter_project.currentIndexChanged.connect(self._on_rc_filter_project_changed)
        rec_toolbar.addWidget(self.combo_rc_filter_project)
        rec_layout.addLayout(rec_toolbar)

        self.table_rc_receipts = QTableWidget(0, 7)
        self.table_rc_receipts.setHorizontalHeaderLabels([
            "S.No.", "Project", "Paper Code", "Copies", "Bundle Qty", "Bundles", "Date"
        ])
        rc_rec_hdr = self.table_rc_receipts.horizontalHeader()
        rc_rec_hdr.setMinimumSectionSize(50)
        rc_rec_hdr.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        rc_rec_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_rc_receipts.verticalHeader().setVisible(False)
        self.table_rc_receipts.verticalHeader().setDefaultSectionSize(42)
        self.table_rc_receipts.setWordWrap(False)
        self.table_rc_receipts.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table_rc_receipts.setAlternatingRowColors(True)
        self.table_rc_receipts.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_rc_receipts.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_rc_receipts.itemSelectionChanged.connect(self._on_rc_receipt_selected)
        rec_layout.addWidget(self.table_rc_receipts)
        splitter.addWidget(grp_receipts)

        # Right Panel: Created Bundles
        grp_bundles = QGroupBox("Auto-Created Bundles (copy_bundles)")
        bun_layout = QVBoxLayout(grp_bundles)
        bun_layout.setContentsMargins(10, 14, 10, 10)
        bun_layout.setSpacing(8)

        bun_toolbar = QVBoxLayout()
        bun_toolbar.setSpacing(6)
        self.lbl_rc_bundles_title = QLabel("Showing all created bundles")
        self.lbl_rc_bundles_title.setStyleSheet("color: #475569; font-weight: 600; font-size: 12px;")
        bun_toolbar.addWidget(self.lbl_rc_bundles_title)

        bun_btn_row = QHBoxLayout()
        bun_btn_row.setSpacing(6)
        self.btn_rc_export_pdf = QPushButton("Download PDF")
        self.btn_rc_export_pdf.setFixedHeight(28)
        self.btn_rc_export_pdf.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rc_export_pdf.setToolTip("Download displayed / selected project bundle list as PDF")
        self.btn_rc_export_pdf.setStyleSheet(
            "QPushButton { background-color: #f0fdfa; color: #0f766e; border: 1px solid #99f6e4; "
            "border-radius: 5px; font-weight: 700; font-size: 11.5px; padding: 0 10px; }"
            "QPushButton:hover { background-color: #ccfbf1; }"
        )
        self.btn_rc_export_pdf.clicked.connect(self._export_bundles_to_pdf)
        bun_btn_row.addWidget(self.btn_rc_export_pdf)

        self.btn_rc_export_excel = QPushButton("Download Excel")
        self.btn_rc_export_excel.setFixedHeight(28)
        self.btn_rc_export_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rc_export_excel.setToolTip("Download displayed / selected project bundle list as Excel (.xlsx)")
        self.btn_rc_export_excel.setStyleSheet(
            "QPushButton { background-color: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; "
            "border-radius: 5px; font-weight: 700; font-size: 11.5px; padding: 0 10px; }"
            "QPushButton:hover { background-color: #d1fae5; }"
        )
        self.btn_rc_export_excel.clicked.connect(self._export_bundles_to_excel)
        bun_btn_row.addWidget(self.btn_rc_export_excel)

        bun_btn_row.addStretch(1)

        self.btn_rc_show_all_bundles = QPushButton("Show All Bundles")
        self.btn_rc_show_all_bundles.setFixedHeight(28)
        self.btn_rc_show_all_bundles.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rc_show_all_bundles.clicked.connect(lambda: self._refresh_rc_bundles_table(receipt_id=None))
        bun_btn_row.addWidget(self.btn_rc_show_all_bundles)
        bun_toolbar.addLayout(bun_btn_row)
        bun_layout.addLayout(bun_toolbar)
        self._current_rc_bundles: List[Dict[str, Any]] = []

        self.table_rc_bundles = QTableWidget(0, 5)
        self.table_rc_bundles.setHorizontalHeaderLabels([
            "Bundle No", "Project", "Paper Code", "Copies", "Status"
        ])
        rc_bun_hdr = self.table_rc_bundles.horizontalHeader()
        rc_bun_hdr.setMinimumSectionSize(60)
        rc_bun_hdr.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        rc_bun_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_rc_bundles.verticalHeader().setVisible(False)
        self.table_rc_bundles.verticalHeader().setDefaultSectionSize(42)
        self.table_rc_bundles.setWordWrap(False)
        self.table_rc_bundles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table_rc_bundles.setAlternatingRowColors(True)
        self.table_rc_bundles.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_rc_bundles.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        bun_layout.addWidget(self.table_rc_bundles)
        splitter.addWidget(grp_bundles)

        splitter.setSizes([640, 420])
        layout.addWidget(splitter, 1)
        self._rc_selected_receipt_id: Optional[int] = None
        self._update_rc_split_preview()

    def _on_rc_project_changed(self):
        if not hasattr(self, "combo_rc_project") or not hasattr(self, "combo_rc_paper"):
            return
        proj_id = self.combo_rc_project.currentData()
        papers = []
        if proj_id:
            try:
                res = self.db.get_project_papers(proj_id)
                if isinstance(res, list):
                    papers = res
            except Exception as e:
                logger.warning(f"Failed loading papers for Receive Copies project_id={proj_id}: {e}")

        self.combo_rc_paper.blockSignals(True)
        self.combo_rc_paper.clear()
        self.combo_rc_paper.addItem("-- Select Paper Code --", None)
        for pp in papers:
            if not isinstance(pp, dict):
                continue
            code = str(pp.get("PaperCode") or f"Paper #{pp.get('PaperId')}")
            name = str(pp.get("PaperName") or "")
            label = f"{code} - {name}" if name else code
            pp_id = pp.get("ProjectPaperId") or pp.get("Id")
            self.combo_rc_paper.addItem(
                label,
                {
                    "project_paper_id": pp_id,
                    "paper_id": pp.get("PaperId"),
                    "paper_code": code,
                    "paper_name": name,
                },
            )
        if proj_id and self.combo_rc_paper.count() == 1:
            self.combo_rc_paper.setItemText(0, "(No Paper Codes mapped to this project)")
        self.combo_rc_paper.blockSignals(False)
        self._update_rc_split_preview()

    def _update_rc_split_preview(self):
        if not hasattr(self, "lbl_rc_split_preview"):
            return
        ok_style = (
            "background-color: #f0fdf4; color: #0f766e; border: 1px solid #99f6e4; "
            "border-radius: 6px; padding: 8px 12px; font-weight: 700; font-size: 12px;"
        )
        warn_style = (
            "background-color: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; "
            "border-radius: 6px; padding: 8px 12px; font-weight: 700; font-size: 12px;"
        )
        total = self.spin_rc_copies.value()
        if total <= 0:
            self.lbl_rc_split_preview.setStyleSheet(ok_style)
            self.lbl_rc_split_preview.setText(
                "Select Project, Paper Code, Copies Received, and Bundle Quantity to create bundles."
            )
            return

        qty = self.spin_rc_bundle_qty.value()
        if qty <= 0:
            self.lbl_rc_split_preview.setStyleSheet(ok_style)
            self.lbl_rc_split_preview.setText(
                f"Enter Bundle Quantity (copies per bundle) to split {total} copies."
            )
            return
        if total < qty:
            self.lbl_rc_split_preview.setStyleSheet(warn_style)
            self.lbl_rc_split_preview.setText(
                f"Invalid: Copies Received ({total}) must be greater than or equal to Bundle Quantity ({qty})."
            )
            return
        full_count, remainder = divmod(total, qty)
        total_bundles = full_count + (1 if remainder > 0 else 0)
        parts = []
        if full_count > 0:
            parts.append(f"{full_count} bundle(s) x {qty} copies")
        if remainder > 0:
            parts.append(f"1 bundle x {remainder} copies")
        breakdown = " + ".join(parts)
        self.lbl_rc_split_preview.setStyleSheet(ok_style)
        self.lbl_rc_split_preview.setText(
            f"Bundle Plan: {breakdown} = {total_bundles} total bundle(s) ({total} copies)"
        )

    def _reset_receive_copies_form(self):
        if hasattr(self, "combo_rc_project"):
            self.combo_rc_project.blockSignals(True)
            self.combo_rc_project.setCurrentIndex(0)
            self.combo_rc_project.blockSignals(False)
            self._on_rc_project_changed()
        if hasattr(self, "spin_rc_copies"):
            self.spin_rc_copies.setValue(0)
        if hasattr(self, "spin_rc_bundle_qty"):
            self.spin_rc_bundle_qty.setValue(0)
        self._update_rc_split_preview()

    def _save_receive_copies(self):
        proj_id = self.combo_rc_project.currentData()
        if not proj_id:
            QMessageBox.warning(self, "Validation", "Please select a Project first.")
            return
        pp_data = self.combo_rc_paper.currentData()
        if not isinstance(pp_data, dict) or not pp_data.get("paper_code"):
            QMessageBox.warning(self, "Validation", "Please select a valid Paper Code under the chosen Project.")
            return

        copies = self.spin_rc_copies.value()
        if copies <= 0:
            QMessageBox.warning(self, "Validation", "Please enter Copies Received (greater than 0).")
            return
        create_bundles = True
        bundle_qty = self.spin_rc_bundle_qty.value()
        if not bundle_qty or bundle_qty <= 0:
            QMessageBox.warning(self, "Validation", "Please enter Bundle Quantity (greater than 0).")
            return
        if copies < bundle_qty:
            QMessageBox.warning(
                self,
                "Validation",
                "Copies Received must be greater than or equal to Bundle Quantity.",
            )
            self.spin_rc_copies.setFocus()
            return
        user_id = self._get_active_user_id()

        try:
            result = self.db.receive_copies_and_create_bundles(
                project_id=int(proj_id),
                paper_code=pp_data["paper_code"],
                copies_received=copies,
                create_bundles=create_bundles,
                bundle_quantity=bundle_qty,
                projectpaperid=pp_data.get("project_paper_id"),
                paper_id=pp_data.get("paper_id"),
                paper_name=pp_data.get("paper_name", ""),
                user_id=user_id,
                remarks="",
            )
            self._rc_selected_receipt_id = result["receipt_id"]
            self._refresh_receive_copies_page(selected_receipt_id=result["receipt_id"])
            self._reset_receive_copies_form()
            added_note = (
                f"Added {copies} copies (Updated total: {result['copies_received']})"
                if result.get("merged")
                else f"Recorded {copies} copies"
            )
            if create_bundles:
                QMessageBox.information(
                    self,
                    "Copies Received & Bundles Created",
                    f"{added_note} for {pp_data['paper_code']} and auto-created {result['bundle_count']} bundle(s)."
                )
            else:
                QMessageBox.information(
                    self,
                    "Copies Received",
                    f"{added_note} for {pp_data['paper_code']}."
                )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save received copies: {e}")

    def _refresh_receive_copies_page(self, selected_receipt_id: Optional[int] = None):
        if not hasattr(self, "combo_rc_project"):
            return
        projects = []
        try:
            res = self.db.get_projects(active_only=True)
            if isinstance(res, list):
                projects = res
        except Exception:
            projects = []

        self.combo_rc_project.blockSignals(True)
        self.combo_rc_project.clear()
        self.combo_rc_project.addItem("-- Select Project --", None)
        for p in projects:
            if isinstance(p, dict) and p.get("ProjectName"):
                self.combo_rc_project.addItem(str(p["ProjectName"]), p.get("ProjectId"))
        self.combo_rc_project.setCurrentIndex(0)
        self.combo_rc_project.blockSignals(False)
        self._on_rc_project_changed()

        prev_filter = self.combo_rc_filter_project.currentData() if hasattr(self, "combo_rc_filter_project") else None
        self.combo_rc_filter_project.blockSignals(True)
        self.combo_rc_filter_project.clear()
        self.combo_rc_filter_project.addItem("All Projects", None)
        for p in projects:
            if isinstance(p, dict) and p.get("ProjectName"):
                self.combo_rc_filter_project.addItem(str(p["ProjectName"]), p.get("ProjectId"))
        if prev_filter is not None:
            f_idx = self.combo_rc_filter_project.findData(prev_filter)
            if f_idx >= 0:
                self.combo_rc_filter_project.setCurrentIndex(f_idx)
        self.combo_rc_filter_project.blockSignals(False)

        self._refresh_rc_receipts_table()
        target_rid = selected_receipt_id if selected_receipt_id is not None else self._rc_selected_receipt_id
        self._refresh_rc_bundles_table(receipt_id=target_rid)

    def _update_rc_kpis(self, receipts: List[Dict[str, Any]], all_bundles: List[Dict[str, Any]]):
        total_copies = sum(int(r.get("copies_received") or 0) for r in receipts)
        total_bundles = len(all_bundles)
        pending_bundles = sum(1 for b in all_bundles if str(b.get("status") or "PENDING").upper() == "PENDING")

        for card, key, val in [
            (getattr(self, "card_rc_copies", None), "val_rc_copies", f"{total_copies:,}"),
            (getattr(self, "card_rc_bundles", None), "val_rc_bundles", str(total_bundles)),
            (getattr(self, "card_rc_pending", None), "val_rc_pending", str(pending_bundles)),
        ]:
            if card:
                lbl = card.findChild(QLabel, key)
                if lbl:
                    lbl.setText(val)

    def _refresh_rc_receipts_table(self):
        if not hasattr(self, "table_rc_receipts"):
            return
        proj_filter = self.combo_rc_filter_project.currentData() if hasattr(self, "combo_rc_filter_project") else None
        search_txt = self.txt_rc_search.text().strip() if hasattr(self, "txt_rc_search") else ""
        receipts = self.db.get_copy_receipts(project_id=proj_filter, search=search_txt)
        all_bundles = self.db.get_copy_bundles(project_id=proj_filter)
        self._update_rc_kpis(receipts, all_bundles)

        self.table_rc_receipts.blockSignals(True)
        self.table_rc_receipts.setRowCount(0)
        for row_idx, r in enumerate(receipts):
            self.table_rc_receipts.insertRow(row_idx)
            rid = int(r["id"])
            item_sno = QTableWidgetItem(str(row_idx + 1))
            item_sno.setData(Qt.ItemDataRole.UserRole, rid)
            item_sno.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_rc_receipts.setItem(row_idx, 0, item_sno)
            proj_label = str(r.get("ProjectName") or f"Project #{r.get('project_id')}")
            item_proj = QTableWidgetItem(proj_label)
            item_proj.setToolTip(proj_label)
            self.table_rc_receipts.setItem(row_idx, 1, item_proj)

            pc_code = str(r.get("paper_code") or "")
            item_pc = QTableWidgetItem(pc_code)
            if r.get("paper_name"):
                item_pc.setToolTip(f"{pc_code} - {r['paper_name']}")
            self.table_rc_receipts.setItem(row_idx, 2, item_pc)

            for col_num, val_num in [
                (3, str(r.get("copies_received") or 0)),
                (4, str(r.get("bundle_quantity") or "-")),
                (5, str(r.get("bundles_created") or 0)),
            ]:
                it_n = QTableWidgetItem(val_num)
                it_n.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table_rc_receipts.setItem(row_idx, col_num, it_n)

            rec_time = str(r.get("received_at") or "")[:16]
            item_rem = QTableWidgetItem(rec_time)
            item_rem.setToolTip(rec_time)
            self.table_rc_receipts.setItem(row_idx, 6, item_rem)
        self.table_rc_receipts.blockSignals(False)

    def _on_rc_receipt_selected(self):
        rows = self.table_rc_receipts.selectedIndexes()
        if not rows:
            return
        row_idx = rows[0].row()
        id_item = self.table_rc_receipts.item(row_idx, 0)
        rid = id_item.data(Qt.ItemDataRole.UserRole) if id_item else None
        if rid:
            self._rc_selected_receipt_id = int(rid)
            self._refresh_rc_bundles_table(receipt_id=int(rid))

    def _on_rc_filter_project_changed(self):
        self._refresh_rc_receipts_table()
        self._refresh_rc_bundles_table(receipt_id=None)

    def _refresh_rc_bundles_table(self, receipt_id: Optional[int] = None):
        if not hasattr(self, "table_rc_bundles"):
            return
        self._rc_selected_receipt_id = receipt_id
        proj_filter = self.combo_rc_filter_project.currentData() if (receipt_id is None and hasattr(self, "combo_rc_filter_project")) else None
        bundles = self.db.get_copy_bundles(receipt_id=receipt_id, project_id=proj_filter) or []
        self._current_rc_bundles = list(bundles)

        if hasattr(self, "lbl_rc_bundles_title"):
            if receipt_id is not None:
                self.lbl_rc_bundles_title.setText(f"Showing {len(bundles)} bundle(s) for Receipt #{receipt_id}")
            elif proj_filter is not None and hasattr(self, "combo_rc_filter_project"):
                proj_nm = self.combo_rc_filter_project.currentText().strip()
                self.lbl_rc_bundles_title.setText(f"Showing {len(bundles)} bundle(s) for {proj_nm}")
            else:
                self.lbl_rc_bundles_title.setText(f"Showing all {len(bundles)} created bundle(s)")

        self.table_rc_bundles.setRowCount(0)
        for row_idx, b in enumerate(bundles):
            self.table_rc_bundles.insertRow(row_idx)
            item_bno = QTableWidgetItem(str(b.get("bundle_no") or ""))
            item_bno.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_rc_bundles.setItem(row_idx, 0, item_bno)

            proj_lbl = str(b.get("ProjectName") or f"Project #{b.get('project_id')}")
            item_bp = QTableWidgetItem(proj_lbl)
            item_bp.setToolTip(proj_lbl)
            self.table_rc_bundles.setItem(row_idx, 1, item_bp)

            self.table_rc_bundles.setItem(row_idx, 2, QTableWidgetItem(str(b.get("paper_code") or "")))

            item_cnt = QTableWidgetItem(str(b.get("copies_count") or 0))
            item_cnt.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_rc_bundles.setItem(row_idx, 3, item_cnt)

            item_st = QTableWidgetItem(str(b.get("status") or "PENDING"))
            item_st.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_rc_bundles.setItem(row_idx, 4, item_st)

    def _get_exportable_bundle_list(self) -> Tuple[List[Dict[str, Any]], str, str]:
        """Returns (bundles, scope_title, filename_slug) for the currently selected project or receipt."""
        rec_id = getattr(self, "_rc_selected_receipt_id", None)
        proj_filter = (
            self.combo_rc_filter_project.currentData()
            if (rec_id is None and hasattr(self, "combo_rc_filter_project"))
            else None
        )
        bundles = getattr(self, "_current_rc_bundles", None)
        if not isinstance(bundles, list):
            bundles = self.db.get_copy_bundles(receipt_id=rec_id, project_id=proj_filter) or []

        if rec_id is not None:
            proj_part = str(bundles[0].get("ProjectName") or f"Receipt_{rec_id}") if bundles else f"Receipt_{rec_id}"
            pc_part = str(bundles[0].get("paper_code") or "") if bundles else ""
            scope_title = f"Receipt #{rec_id} — {proj_part}" + (f" ({pc_part})" if pc_part else "")
            slug = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{proj_part}_{pc_part}_Receipt_{rec_id}").strip("_")
        elif proj_filter is not None and hasattr(self, "combo_rc_filter_project"):
            proj_nm = self.combo_rc_filter_project.currentText().strip() or f"Project_{proj_filter}"
            scope_title = f"Project: {proj_nm}"
            slug = re.sub(r"[^A-Za-z0-9_-]+", "_", proj_nm).strip("_")
        else:
            scope_title = "All Projects"
            slug = "All_Projects"

        return list(bundles), scope_title, (slug or "Bundles")

    @staticmethod
    def _write_bundles_excel(out_path: str, bundles: List[Dict[str, Any]], scope_label: str) -> None:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        wb = Workbook()
        ws = wb.active
        ws.title = "Bundle List"

        thin = Side(border_style="thin", color="CBD5E1")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        hdr_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
        alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        tot_fill = PatternFill(start_color="F0FDFA", end_color="F0FDFA", fill_type="solid")

        ws.merge_cells("A1:G1")
        ws["A1"] = f"OSM Scanner Studio — Bundle List ({scope_label})"
        ws["A1"].font = Font(name="Segoe UI", size=13, bold=True, color="0F172A")
        ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[1].height = 24

        total_copies = sum(int(b.get("copies_count") or 0) for b in bundles)
        ws.merge_cells("A2:G2")
        ws["A2"] = (
            f"Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  "
            f"Total Bundles: {len(bundles)}  |  Total Copies: {total_copies}"
        )
        ws["A2"].font = Font(name="Segoe UI", size=10, color="475569")
        ws.row_dimensions[2].height = 18

        headers = ["S.No.", "Bundle No", "Project", "Paper Code", "Copies", "Status", "Created Date"]
        header_row = 4
        ws.row_dimensions[header_row].height = 22
        for col_idx, h in enumerate(headers, start=1):
            c = ws.cell(row=header_row, column=col_idx, value=h)
            c.font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
            c.fill = hdr_fill
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = border

        for idx, b in enumerate(bundles, start=1):
            r_num = header_row + idx
            proj_lbl = str(b.get("ProjectName") or f"Project #{b.get('project_id') or ''}")
            created_str = str(b.get("created_at") or "")[:19]
            row_vals = [
                idx,
                str(b.get("bundle_no") or ""),
                proj_lbl,
                str(b.get("paper_code") or ""),
                int(b.get("copies_count") or 0),
                str(b.get("status") or "PENDING"),
                created_str,
            ]
            for col_idx, val in enumerate(row_vals, start=1):
                c = ws.cell(row=r_num, column=col_idx, value=val)
                c.font = Font(name="Segoe UI", size=10, color="0F172A")
                c.border = border
                if idx % 2 == 0:
                    c.fill = alt_fill
                horiz = "left" if col_idx in (3, 4) else "center"
                c.alignment = Alignment(horizontal=horiz, vertical="center")

        tot_row = header_row + len(bundles) + 1
        ws.cell(row=tot_row, column=1, value="").border = border
        ws.cell(row=tot_row, column=2, value="TOTAL").font = Font(name="Segoe UI", size=10, bold=True)
        ws.cell(row=tot_row, column=2).alignment = Alignment(horizontal="center")
        ws.cell(row=tot_row, column=3, value=f"{len(bundles)} Bundle(s)").font = Font(name="Segoe UI", size=10, bold=True)
        ws.cell(row=tot_row, column=4, value="").border = border
        ws.cell(row=tot_row, column=5, value=total_copies).font = Font(name="Segoe UI", size=10, bold=True)
        ws.cell(row=tot_row, column=5).alignment = Alignment(horizontal="center")
        for col_idx in range(1, 8):
            cell_t = ws.cell(row=tot_row, column=col_idx)
            cell_t.fill = tot_fill
            cell_t.border = border

        ws.freeze_panes = "A5"
        col_widths = [8, 14, 28, 16, 12, 14, 22]
        for col_idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(col_idx)].width = width

        wb.save(out_path)

    @staticmethod
    def _write_bundles_pdf(out_path: str, bundles: List[Dict[str, Any]], scope_label: str) -> None:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        doc = SimpleDocTemplate(
            out_path,
            pagesize=A4,
            leftMargin=14 * mm,
            rightMargin=14 * mm,
            topMargin=14 * mm,
            bottomMargin=14 * mm,
            title=f"Bundle List - {scope_label}",
        )
        styles = getSampleStyleSheet()
        total_copies = sum(int(b.get("copies_count") or 0) for b in bundles)

        story = [
            Paragraph(f"<b>OSM Scanner Studio — Bundle List</b> ({scope_label})", styles["Heading2"]),
            Paragraph(
                f"Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} &nbsp;|&nbsp; "
                f"Total Bundles: <b>{len(bundles)}</b> &nbsp;|&nbsp; Total Copies: <b>{total_copies}</b>",
                styles["Normal"],
            ),
            Spacer(1, 8),
        ]

        data = [["S.No.", "Bundle No", "Project", "Paper Code", "Copies", "Status", "Created Date"]]
        for idx, b in enumerate(bundles, start=1):
            proj_lbl = str(b.get("ProjectName") or f"Project #{b.get('project_id') or ''}")
            data.append([
                str(idx),
                str(b.get("bundle_no") or ""),
                proj_lbl,
                str(b.get("paper_code") or ""),
                str(b.get("copies_count") or 0),
                str(b.get("status") or "PENDING"),
                str(b.get("created_at") or "")[:19],
            ])
        data.append(["", "TOTAL", f"{len(bundles)} Bundle(s)", "", str(total_copies), "", ""])

        col_widths = [14 * mm, 24 * mm, 46 * mm, 26 * mm, 18 * mm, 24 * mm, 30 * mm]
        tbl = Table(data, colWidths=col_widths, repeatRows=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 9),
            ("FONTSIZE", (0, 1), (-1, -1), 8.5),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("ALIGN", (2, 1), (3, -2), "LEFT"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f8fafc")]),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f0fdfa")),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(tbl)
        doc.build(story)

    def _export_bundles_to_excel(self):
        bundles, scope_title, slug = self._get_exportable_bundle_list()
        if not bundles:
            QMessageBox.warning(self, "No Bundles", "No bundles available to export for the current selection.")
            return
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"Bundle_List_{slug}_{ts}.xlsx"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Download Bundle List (Excel)",
            default_name,
            "Excel Workbook (*.xlsx)",
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".xlsx"):
            out_path += ".xlsx"
        try:
            self._write_bundles_excel(out_path, bundles, scope_title)
            QMessageBox.information(
                self,
                "Excel Downloaded",
                f"Exported {len(bundles)} bundle(s) ({scope_title}) to:\n{out_path}",
            )
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export Excel file:\n{e}")

    def _export_bundles_to_pdf(self):
        bundles, scope_title, slug = self._get_exportable_bundle_list()
        if not bundles:
            QMessageBox.warning(self, "No Bundles", "No bundles available to export for the current selection.")
            return
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"Bundle_List_{slug}_{ts}.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Download Bundle List (PDF)",
            default_name,
            "PDF Document (*.pdf)",
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".pdf"):
            out_path += ".pdf"
        try:
            self._write_bundles_pdf(out_path, bundles, scope_title)
            QMessageBox.information(
                self,
                "PDF Downloaded",
                f"Exported {len(bundles)} bundle(s) ({scope_title}) to:\n{out_path}",
            )
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export PDF file:\n{e}")

    def _create_bundles_for_existing_receipt(self, receipt_id: int, total_copies: int):
        if int(total_copies) < 1:
            QMessageBox.warning(
                self,
                "Validation",
                "Copies Received must be at least 1.",
            )
            return
        qty, ok = QInputDialog.getInt(
            self,
            "Auto-Create Bundles",
            f"Enter bundle quantity for Receipt #{receipt_id} ({total_copies} copies, <= {total_copies}):",
            value=min(50, max(1, int(total_copies))),
            min=1,
            max=max(1, int(total_copies)),
        )
        if not ok:
            return
        try:
            res = self.db.generate_bundles_for_receipt(
                receipt_id=receipt_id,
                bundle_quantity=qty,
                user_id=self._get_active_user_id(),
            )
            self._refresh_receive_copies_page(selected_receipt_id=receipt_id)
            QMessageBox.information(
                self,
                "Bundles Created",
                f"Auto-created {res['bundle_count']} bundle(s) for Receipt #{receipt_id}."
            )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create bundles: {e}")

    def _setup_qp_tab(self):
        """Sets up Master Question Papers & Model Marking Schemes page."""
        layout = QVBoxLayout(self.tab_qp)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        top_bar = self._create_page_top_bar("Masters / <b>Question Papers & Model Marking Schemes</b>")
        layout.addWidget(top_bar)

        desc = QLabel(
            "Associate official Question Papers, Answer Keys, and Model Marking Schemes to Paper Codes. "
            "These documents synchronize directly with On-Screen Marking (OSM) evaluation streams."
        )
        desc.setStyleSheet("color: #94a3b8; font-size: 12px;")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        # Upload / Register GroupBox
        form_group = QGroupBox("Register Official Question Paper & Marking Scheme")
        form_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                color: #0f766e;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
                margin-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 12px;
                padding: 0 6px;
                background-color: #ffffff;
            }
        """)
        form_group.setMinimumHeight(150)
        fg_layout = QVBoxLayout(form_group)
        fg_layout.setContentsMargins(14, 18, 14, 12)
        fg_layout.setSpacing(6)

        # --- ROW 1: All 6 Form Fields in One Continuous Row ---
        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(6)
        row1.setAlignment(Qt.AlignmentFlag.AlignTop)

        # 1. Course Paper Code
        col_pcode = QVBoxLayout()
        col_pcode.setContentsMargins(0, 0, 0, 0)
        col_pcode.setSpacing(0)
        row_pcode_ctrl = QHBoxLayout()
        row_pcode_ctrl.setSpacing(6)
        lbl_pcode = QLabel("Course Paper Code:")
        lbl_pcode.setStyleSheet("font-weight: bold; color: #1e293b; font-size: 11px;")
        self.combo_qp_paper_code = QComboBox()
        self.combo_qp_paper_code.setEditable(True)
        self.combo_qp_paper_code.setFixedWidth(220)
        self.combo_qp_paper_code.setFixedHeight(32)
        row_pcode_ctrl.addWidget(lbl_pcode)
        row_pcode_ctrl.addWidget(self.combo_qp_paper_code)
        col_pcode.addLayout(row_pcode_ctrl)
        col_pcode.addSpacing(22)
        row1.addLayout(col_pcode)

        # 2. Max Marks
        col_marks = QVBoxLayout()
        col_marks.setContentsMargins(0, 0, 0, 0)
        col_marks.setSpacing(0)
        row_marks_ctrl = QHBoxLayout()
        row_marks_ctrl.setSpacing(4)
        lbl_marks = QLabel("Max Marks:")
        lbl_marks.setStyleSheet("font-weight: bold; color: #1e293b; font-size: 11px;")
        self.spin_qp_max_marks = QSpinBox()
        self.spin_qp_max_marks.setRange(1, 1000)
        self.spin_qp_max_marks.setValue(100)
        self.spin_qp_max_marks.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_qp_max_marks.setFixedSize(58, 32)
        self.spin_qp_max_marks.setStyleSheet(SPINBOX_STYLE)
        row_marks_ctrl.addWidget(lbl_marks)
        row_marks_ctrl.addWidget(self.spin_qp_max_marks)
        col_marks.addLayout(row_marks_ctrl)
        col_marks.addSpacing(22)
        row1.addLayout(col_marks)

        # 3. Total Questions
        col_q = QVBoxLayout()
        col_q.setContentsMargins(0, 0, 0, 0)
        col_q.setSpacing(0)
        row_q_ctrl = QHBoxLayout()
        row_q_ctrl.setSpacing(4)
        lbl_qcount = QLabel("Total Questions:")
        lbl_qcount.setStyleSheet("font-weight: bold; color: #1e293b; font-size: 11px;")
        self.spin_qp_total_q = QSpinBox()
        self.spin_qp_total_q.setRange(1, 500)
        self.spin_qp_total_q.setValue(10)
        self.spin_qp_total_q.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_qp_total_q.setFixedSize(58, 32)
        self.spin_qp_total_q.setStyleSheet(SPINBOX_STYLE)
        row_q_ctrl.addWidget(lbl_qcount)
        row_q_ctrl.addWidget(self.spin_qp_total_q)
        col_q.addLayout(row_q_ctrl)
        col_q.addSpacing(22)
        row1.addLayout(col_q)

        # 4. Question Paper PDF Selector
        col_qp = QVBoxLayout()
        col_qp.setContentsMargins(0, 0, 0, 0)
        col_qp.setSpacing(2)

        row_qp_btn = QHBoxLayout()
        row_qp_btn.setContentsMargins(0, 0, 0, 0)
        row_qp_btn.setSpacing(5)
        lbl_qp = QLabel("Question Paper PDF:")
        lbl_qp.setStyleSheet("font-weight: bold; color: #1e293b; font-size: 11px;")
        btn_choose_qp = QPushButton("Choose File")
        btn_choose_qp.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 12))
        btn_choose_qp.setFixedHeight(30)
        btn_choose_qp.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_choose_qp.setStyleSheet("""
            QPushButton {
                background-color: #f8fafc;
                border: 1px solid #cbd5e1;
                border-radius: 5px;
                padding: 3px 8px;
                font-size: 11px;
                font-weight: 600;
                color: #0f766e;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
                border-color: #0f766e;
            }
        """)
        row_qp_btn.addWidget(lbl_qp)
        row_qp_btn.addWidget(btn_choose_qp)
        col_qp.addLayout(row_qp_btn)

        self.txt_qp_pdf_path = QLineEdit()
        self.txt_qp_pdf_path.setVisible(False)

        self.container_qp_file = QWidget()
        self.container_qp_file.setFixedHeight(20)
        row_link_qp = QHBoxLayout(self.container_qp_file)
        row_link_qp.setContentsMargins(0, 0, 0, 0)
        row_link_qp.setSpacing(4)

        self.lbl_qp_file_link = QLabel("")
        self.lbl_qp_file_link.setStyleSheet("""
            QLabel {
                color: #2563eb;
                font-size: 10.5px;
                text-decoration: underline;
            }
            QLabel:hover {
                color: #1d4ed8;
            }
        """)
        self.lbl_qp_file_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_qp_file_link.mousePressEvent = lambda _: self._open_link_file(self.txt_qp_pdf_path)

        self.btn_clear_qp = QPushButton("✕")
        self.btn_clear_qp.setFixedSize(14, 14)
        self.btn_clear_qp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_qp.setToolTip("Unselect / remove file")
        self.btn_clear_qp.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: none;
                color: #64748b;
                font-size: 11px;
                font-weight: bold;
                padding: 0px;
                margin: 0px;
            }
            QPushButton:hover {
                color: #dc2626;
            }
        """)
        self.btn_clear_qp.setVisible(False)
        self.btn_clear_qp.clicked.connect(lambda: self._clear_selected_file(self.txt_qp_pdf_path, self.lbl_qp_file_link, self.btn_clear_qp))

        row_link_qp.addWidget(self.lbl_qp_file_link)
        row_link_qp.addWidget(self.btn_clear_qp)
        row_link_qp.addStretch(1)
        col_qp.addWidget(self.container_qp_file)

        btn_choose_qp.clicked.connect(lambda: self._browse_pdf_into(self.txt_qp_pdf_path, self.lbl_qp_file_link, "Select Question Paper PDF", self.btn_clear_qp))

        row1.addLayout(col_qp)

        # 5. Marking Scheme / Key Selector
        col_ans = QVBoxLayout()
        col_ans.setContentsMargins(0, 0, 0, 0)
        col_ans.setSpacing(2)

        row_ans_btn = QHBoxLayout()
        row_ans_btn.setContentsMargins(0, 0, 0, 0)
        row_ans_btn.setSpacing(5)
        lbl_ans = QLabel("Marking Scheme / Key:")
        lbl_ans.setStyleSheet("font-weight: bold; color: #1e293b; font-size: 11px;")
        btn_choose_ans = QPushButton("Choose File")
        btn_choose_ans.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 12))
        btn_choose_ans.setFixedHeight(30)
        btn_choose_ans.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_choose_ans.setStyleSheet("""
            QPushButton {
                background-color: #f8fafc;
                border: 1px solid #cbd5e1;
                border-radius: 5px;
                padding: 3px 8px;
                font-size: 11px;
                font-weight: 600;
                color: #0f766e;
            }
            QPushButton:hover {
                background-color: #f0fdfa;
                border-color: #0f766e;
            }
        """)
        row_ans_btn.addWidget(lbl_ans)
        row_ans_btn.addWidget(btn_choose_ans)
        col_ans.addLayout(row_ans_btn)

        self.txt_qp_ans_key_path = QLineEdit()
        self.txt_qp_ans_key_path.setVisible(False)

        self.container_ans_file = QWidget()
        self.container_ans_file.setFixedHeight(20)
        row_link_ans = QHBoxLayout(self.container_ans_file)
        row_link_ans.setContentsMargins(0, 0, 0, 0)
        row_link_ans.setSpacing(4)

        self.lbl_ans_file_link = QLabel("")
        self.lbl_ans_file_link.setStyleSheet("""
            QLabel {
                color: #2563eb;
                font-size: 10.5px;
                text-decoration: underline;
            }
            QLabel:hover {
                color: #1d4ed8;
            }
        """)
        self.lbl_ans_file_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_ans_file_link.mousePressEvent = lambda _: self._open_link_file(self.txt_qp_ans_key_path)

        self.btn_clear_ans = QPushButton("✕")
        self.btn_clear_ans.setFixedSize(14, 14)
        self.btn_clear_ans.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_ans.setToolTip("Unselect / remove file")
        self.btn_clear_ans.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: none;
                color: #64748b;
                font-size: 11px;
                font-weight: bold;
                padding: 0px;
                margin: 0px;
            }
            QPushButton:hover {
                color: #dc2626;
            }
        """)
        self.btn_clear_ans.setVisible(False)
        self.btn_clear_ans.clicked.connect(lambda: self._clear_selected_file(self.txt_qp_ans_key_path, self.lbl_ans_file_link, self.btn_clear_ans))

        row_link_ans.addWidget(self.lbl_ans_file_link)
        row_link_ans.addWidget(self.btn_clear_ans)
        row_link_ans.addStretch(1)
        col_ans.addWidget(self.container_ans_file)

        btn_choose_ans.clicked.connect(lambda: self._browse_pdf_into(self.txt_qp_ans_key_path, self.lbl_ans_file_link, "Select Marking Scheme PDF", self.btn_clear_ans))

        row1.addLayout(col_ans)

        # 6. Scheme Notes
        col_notes = QVBoxLayout()
        col_notes.setContentsMargins(0, 0, 0, 0)
        col_notes.setSpacing(0)
        row_notes_ctrl = QHBoxLayout()
        row_notes_ctrl.setSpacing(5)
        lbl_notes = QLabel("Scheme Notes:")
        lbl_notes.setStyleSheet("font-weight: bold; color: #1e293b; font-size: 11px;")
        self.txt_qp_notes = QLineEdit()
        self.txt_qp_notes.setFixedHeight(32)
        self.txt_qp_notes.setMinimumWidth(160)
        self.txt_qp_notes.setPlaceholderText("Optional notes, e.g. Set A...")
        self.txt_qp_notes.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 3px 8px;
                font-size: 11px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border: 1.5px solid #0f766e;
            }
        """)
        row_notes_ctrl.addWidget(lbl_notes)
        row_notes_ctrl.addWidget(self.txt_qp_notes, 1)
        col_notes.addLayout(row_notes_ctrl)
        col_notes.addSpacing(22)
        row1.addLayout(col_notes, 1)

        fg_layout.addLayout(row1)

        # --- Row 2: Save Button at Absolute Right ---
        row_btn = QHBoxLayout()
        row_btn.setContentsMargins(0, 0, 0, 0)
        row_btn.addStretch(1)

        btn_save_qp = QPushButton("Save & Synchronize Paper Scheme")
        btn_save_qp.setObjectName("primaryButton")
        btn_save_qp.setFixedHeight(34)
        btn_save_qp.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save_qp.clicked.connect(self._save_master_qp)
        row_btn.addWidget(btn_save_qp)

        fg_layout.addLayout(row_btn)

        layout.addWidget(form_group)

        # Master Table
        tbl_toolbar_widget = QWidget()
        tbl_toolbar_widget.setFixedHeight(42)
        tbl_toolbar = QHBoxLayout(tbl_toolbar_widget)
        tbl_toolbar.setContentsMargins(0, 4, 0, 4)
        tbl_toolbar.setSpacing(10)

        self.txt_search_qp = QLineEdit()
        self.txt_search_qp.setPlaceholderText("Filter Question Papers...")
        self.txt_search_qp.setFixedWidth(340)
        self.txt_search_qp.setFixedHeight(34)
        self.txt_search_qp.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11.5px;
                color: #1e293b;
            }
            QLineEdit:focus {
                border-color: #0f766e;
            }
        """)
        self.txt_search_qp.textChanged.connect(self.service_master_qp.set_search)
        tbl_toolbar.addWidget(self.txt_search_qp)

        tbl_toolbar.addStretch(1)

        layout.addWidget(tbl_toolbar_widget)
        layout.addSpacing(10)

        self.table_master_qp = QTableWidget()
        self.table_master_qp.setColumnCount(8)
        self.table_master_qp.setHorizontalHeaderLabels([
            "S.No.", "Paper Code", "Max Marks", "Questions", "Question Paper", "Marking Scheme", "Notes", "Actions"
        ])
        self.table_master_qp.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_master_qp.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table_master_qp.setColumnWidth(0, 65)
        self.table_master_qp.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_master_qp.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table_master_qp.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        self.table_master_qp.verticalHeader().setVisible(False)
        self.table_master_qp.setAlternatingRowColors(True)
        self.table_master_qp.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_master_qp.verticalHeader().setDefaultSectionSize(40)
        self.container_master_qp = PaginatedTableContainer(self.table_master_qp, self.service_master_qp)
        layout.addWidget(self.container_master_qp)
        layout.addStretch(1)

    def _browse_pdf_into(self, target_line_edit: QLineEdit, target_label: QLabel = None, title: str = "Select PDF", target_clear_btn: QPushButton = None):
        path, _ = QFileDialog.getOpenFileName(self, title, "", "PDF Files (*.pdf);;All Files (*.*)")
        if path:
            norm_p = os.path.abspath(path)
            target_line_edit.setText(norm_p)
            if target_label is not None:
                file_name = os.path.basename(norm_p)
                target_label.setText(file_name)
                target_label.setToolTip(norm_p)
            if target_clear_btn is not None:
                target_clear_btn.setVisible(True)

    def _clear_selected_file(self, target_line_edit: QLineEdit, target_label: QLabel = None, target_clear_btn: QPushButton = None):
        target_line_edit.clear()
        if target_label is not None:
            target_label.setText("")
            target_label.setToolTip("")
        if target_clear_btn is not None:
            target_clear_btn.setVisible(False)

    def _open_link_file(self, target_line_edit: QLineEdit):
        p = target_line_edit.text().strip()
        if p and os.path.exists(p):
            self._open_external_file(p)

    def _save_master_qp(self):
        paper_code = self.combo_qp_paper_code.currentText().strip()
        if not paper_code:
            QMessageBox.warning(self, "Missing Paper Code", "Please select or enter a Course Paper Code.")
            return

        qp_path = self.txt_qp_pdf_path.text().strip()
        ans_path = self.txt_qp_ans_key_path.text().strip()

        paper_id = self.combo_qp_paper_code.currentData() or 0
        try:
            paper_id = int(paper_id)
        except Exception:
            paper_id = 0

        data = {
            "paper_id": paper_id,
            "paper_code": paper_code,
            "max_marks": self.spin_qp_max_marks.value(),
            "total_questions": self.spin_qp_total_q.value(),
            "question_paper_path": qp_path or None,
            "answer_key_path": ans_path or None,
            "marking_scheme_path": ans_path or None,
            "notes": self.txt_qp_notes.text().strip() or None,
        }

        try:
            rec_id = self.db.save_master_question_paper(data)
            if rec_id:
                QMessageBox.information(self, "Success", f"Master Question Paper & Marking Scheme saved successfully (ID: {rec_id}).")
                self.txt_qp_pdf_path.clear()
                self.txt_qp_ans_key_path.clear()
                self.txt_qp_notes.clear()
                if hasattr(self, "lbl_qp_file_link"):
                    self.lbl_qp_file_link.setText("")
                    self.lbl_qp_file_link.setToolTip("")
                if hasattr(self, "btn_clear_qp"):
                    self.btn_clear_qp.setVisible(False)
                if hasattr(self, "lbl_ans_file_link"):
                    self.lbl_ans_file_link.setText("")
                    self.lbl_ans_file_link.setToolTip("")
                if hasattr(self, "btn_clear_ans"):
                    self.btn_clear_ans.setVisible(False)
                self._load_master_qps()
            else:
                QMessageBox.critical(self, "Error", "Failed to save Master Question Paper.")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Error saving Master Question Paper:\n{e}")

    def _delete_master_qp(self, record_id: int):
        reply = QMessageBox.question(
            self, "Confirm Delete",
            f"Are you sure you want to delete Master Question Paper #{record_id}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                self.db.delete_master_question_paper(record_id)
                self._load_master_qps()
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to delete record:\n{e}")

    def _load_master_qps(self):
        # Update combo_qp_paper_code from papers list if available
        if hasattr(self, "combo_qp_paper_code") and hasattr(self, "combo_paper_code"):
            self.combo_qp_paper_code.blockSignals(True)
            self.combo_qp_paper_code.clear()
            for idx in range(self.combo_paper_code.count()):
                text = self.combo_paper_code.itemText(idx)
                data = self.combo_paper_code.itemData(idx)
                self.combo_qp_paper_code.addItem(text, data)
            self.combo_qp_paper_code.blockSignals(False)

        try:
            papers = self.db.get_master_question_papers()
        except Exception:
            papers = []

        # Bind to TableService (triggers _render_master_qp_table)
        self.service_master_qp.set_data(papers)

    def _render_master_qp_table(self):
        """Renders the paginated slice of Question Papers managed by TableService."""
        if not hasattr(self, "table_master_qp") or not hasattr(self, "service_master_qp"):
            return
        papers = self.service_master_qp.items
        self.table_master_qp.setRowCount(0)
        start_idx = (self.service_master_qp.page - 1) * self.service_master_qp.page_size + 1
        for i, p in enumerate(papers):
            row = self.table_master_qp.rowCount()
            self.table_master_qp.insertRow(row)

            rec_id = p.get("id") or p.get("Id", "")
            s_no = start_idx + i
            item_sno = QTableWidgetItem(str(s_no))
            item_sno.setData(Qt.ItemDataRole.UserRole, rec_id)
            item_sno.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_master_qp.setItem(row, 0, item_sno)
            self.table_master_qp.setItem(row, 1, QTableWidgetItem(str(p.get("paper_code") or "")))
            self.table_master_qp.setItem(row, 2, QTableWidgetItem(str(p.get("max_marks") or "")))
            self.table_master_qp.setItem(row, 3, QTableWidgetItem(str(p.get("total_questions") or "")))

            # Question Paper File button/link
            qp_path = p.get("question_paper_path") or ""
            qp_btn = QPushButton("📄 Open QP" if qp_path else "—")
            qp_btn.setEnabled(bool(qp_path and os.path.exists(qp_path)))
            if qp_path:
                qp_btn.setToolTip(qp_path)
                qp_btn.clicked.connect(lambda _, path=qp_path: self._open_external_file(path))
            self.table_master_qp.setCellWidget(row, 4, qp_btn)

            # Marking Scheme File button/link
            key_path = p.get("marking_scheme_path") or p.get("answer_key_path") or ""
            key_btn = QPushButton("🔑 Open Scheme" if key_path else "—")
            key_btn.setEnabled(bool(key_path and os.path.exists(key_path)))
            if key_path:
                key_btn.setToolTip(key_path)
                key_btn.clicked.connect(lambda _, path=key_path: self._open_external_file(path))
            self.table_master_qp.setCellWidget(row, 5, key_btn)

            self.table_master_qp.setItem(row, 6, QTableWidgetItem(str(p.get("notes") or "")))

            # Delete button (Soft Red outline + Vector Icon)
            del_btn = QPushButton()
            del_btn.setIcon(get_svg_icon(SVG_TRASH, "#e11d48", 14))
            del_btn.setIconSize(QSize(14, 14))
            del_btn.setFixedSize(28, 28)
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.setToolTip("Delete Question Paper")
            del_btn.setStyleSheet("""
                QPushButton {
                    border: 1px solid #fecdd3;
                    background-color: #fff1f2;
                    border-radius: 6px;
                    margin: 0px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #fee2e2;
                    border-color: #ef4444;
                }
            """)
            del_btn.clicked.connect(lambda _, r_id=rec_id: self._delete_master_qp(r_id))
            self.table_master_qp.setCellWidget(row, 7, del_btn)

    def _open_external_file(self, file_path: str):
        if not file_path or not os.path.exists(file_path):
            QMessageBox.warning(self, "File Not Found", f"File does not exist on disk:\n{file_path}")
            return
        try:
            abs_file = os.path.abspath(file_path)
            if sys.platform == "win32":
                os.startfile(abs_file)
            elif sys.platform == "darwin":
                subprocess.call(["open", abs_file])
            else:
                subprocess.call(["xdg-open", abs_file])
        except Exception as e:
            QMessageBox.critical(self, "Error Opening File", f"Could not launch file:\n{e}")

    def _refresh_triangulation_data(self):
        """Calculates triangulation metrics and refreshes Missing Booklets and Master Roster tables."""
        if not hasattr(self, "card_tri_registered"):
            return
        proj_id_raw = self.combo_project_select.currentData()
        proj_id = int(proj_id_raw) if proj_id_raw else None

        # 1. Fetch Metrics
        try:
            metrics = self.db.get_triangulation_audit_metrics(project_id=proj_id)
        except Exception:
            metrics = {"registered": 0, "present": 0, "absent": 0, "malpractice": 0, "scanned": 0, "missing": 0, "proxy_conflict": 0}

        # Update KPI Cards
        lbl_reg = self.card_tri_registered.findChild(QLabel, "val_registered")
        if lbl_reg:
            lbl_reg.setText(str(metrics.get("registered", 0)))
        lbl_pres = self.card_tri_present.findChild(QLabel, "val_present")
        if lbl_pres:
            lbl_pres.setText(str(metrics.get("present", 0)))
        lbl_abs = self.card_tri_absent.findChild(QLabel, "val_absent")
        if lbl_abs:
            lbl_abs.setText(str(metrics.get("absent", 0)))
        lbl_scan = self.card_tri_scanned.findChild(QLabel, "val_scanned")
        if lbl_scan:
            lbl_scan.setText(str(metrics.get("scanned", 0)))
        lbl_miss = self.card_tri_missing.findChild(QLabel, "val_missing")
        if lbl_miss:
            lbl_miss.setText(str(metrics.get("missing", 0)))
        lbl_conf = self.card_tri_proxy.findChild(QLabel, "val_conflicts")
        if lbl_conf:
            lbl_conf.setText(str(metrics.get("proxy_conflict", 0)))

        # Update Reconciliation Banner
        missing_count = metrics.get("missing", 0)
        proxy_count = metrics.get("proxy_conflict", 0)
        if missing_count == 0 and proxy_count == 0 and metrics.get("registered", 0) > 0:
            self.lbl_tri_banner.setText("[OK] Ingestion Reconciled: 100% of physical candidate scripts are accounted for. Zero missing scripts.")
            self.lbl_tri_banner.setStyleSheet("background-color: #065f46; color: #a7f3d0; padding: 10px 14px; border-radius: 6px; font-weight: bold; font-size: 13px; border: 1px solid #10b981;")
        elif metrics.get("registered", 0) == 0:
            self.lbl_tri_banner.setText("ℹ No Candidate Roster loaded for this project. Import roster CSV to activate Triangulation Audit.")
            self.lbl_tri_banner.setStyleSheet("background-color: #ffffff; color: #4b5563; padding: 10px 14px; border-radius: 6px; font-weight: bold; font-size: 13px; border: 1px solid #e2e8e6;")
        else:
            self.lbl_tri_banner.setText(
                f"[!] Triangulation Alert: {missing_count} present candidate script(s) are MISSING from scan batches! "
                f"({proxy_count} proxy/conflict script(s) detected)"
            )
            self.lbl_tri_banner.setStyleSheet("background-color: #7f1d1d; color: #fecaca; padding: 10px 14px; border-radius: 6px; font-weight: bold; font-size: 13px; border: 1px solid #ef4444;")

        self.tri_tabs.setTabText(0, f"[!] Missing Physical Booklets ({missing_count})")

        # 2. Populate Missing Booklets Table
        try:
            missing_list = self.db.get_missing_booklets(project_id=proj_id)
        except Exception:
            missing_list = []

        self.service_missing.set_data(missing_list)

        # 3. Populate Candidate Roster Table
        att_filter_txt = self.combo_filter_attendance.currentText()
        att_filter = None if att_filter_txt == "All Attendance" else att_filter_txt.lower()

        scanned_filter_txt = self.combo_filter_scanned.currentText()
        scanned_filter = None
        if scanned_filter_txt == "Scanned Only":
            scanned_filter = "1"
        elif scanned_filter_txt == "Un-scanned Only":
            scanned_filter = "0"

        try:
            roster = self.db.get_candidate_roster(
                project_id=proj_id,
                attendance_filter=att_filter,
                scanned_filter=scanned_filter
            )
        except Exception:
            roster = []

        self.service_roster.set_data(roster)

    def _render_missing_booklets_table(self):
        """Renders the paginated slice of missing booklets managed by TableService."""
        if not hasattr(self, "table_missing_booklets") or not hasattr(self, "service_missing"):
            return
        items = self.service_missing.items
        self.table_missing_booklets.setRowCount(0)
        for m in items:
            row = self.table_missing_booklets.rowCount()
            self.table_missing_booklets.insertRow(row)

            self.table_missing_booklets.setItem(row, 0, QTableWidgetItem(str(m.get("roll_number") or "")))
            self.table_missing_booklets.setItem(row, 1, QTableWidgetItem(str(m.get("candidate_name") or "")))
            self.table_missing_booklets.setItem(row, 2, QTableWidgetItem(str(m.get("exam_center_code") or "")))
            self.table_missing_booklets.setItem(row, 3, QTableWidgetItem(str(m.get("subject_code") or "")))

            att_item = QTableWidgetItem(str(m.get("attendance_status") or "Present").upper())
            att_item.setForeground(QColor("#22c55e"))
            self.table_missing_booklets.setItem(row, 4, att_item)

            sev_item = QTableWidgetItem("CRITICAL MISSING")
            sev_item.setForeground(QColor("#ef4444"))
            self.table_missing_booklets.setItem(row, 5, sev_item)

            # Actions cell: Mark Absent or Mark Malpractice
            act_widget = QWidget()
            act_layout = QHBoxLayout(act_widget)
            act_layout.setContentsMargins(2, 2, 2, 2)
            act_layout.setSpacing(4)

            roster_id = m.get("roster_id") or m.get("id")
            btn_mark_abs = QPushButton("Mark Absent")
            btn_mark_abs.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_mark_abs.setStyleSheet("""
                QPushButton {
                    border: 1px solid #cbd5e1;
                    background-color: #f8fafc;
                    color: #334155;
                    border-radius: 5px;
                    font-size: 11px;
                    font-weight: 700;
                    padding: 3px 8px;
                }
                QPushButton:hover {
                    background-color: #f1f5f9;
                    border-color: #94a3b8;
                }
            """)
            btn_mark_abs.clicked.connect(lambda _, r_id=roster_id: self._update_candidate_attendance_ui(r_id, "Absent"))
            act_layout.addWidget(btn_mark_abs)

            btn_mark_mal = QPushButton("Malpractice")
            btn_mark_mal.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_mark_mal.setStyleSheet("""
                QPushButton {
                    border: 1px solid #fecdd3;
                    background-color: #fff1f2;
                    color: #e11d48;
                    border-radius: 5px;
                    font-size: 11px;
                    font-weight: 700;
                    padding: 3px 8px;
                }
                QPushButton:hover {
                    background-color: #fee2e2;
                    border-color: #ef4444;
                }
            """)
            btn_mark_mal.clicked.connect(lambda _, r_id=roster_id: self._update_candidate_attendance_ui(r_id, "Malpractice"))
            act_layout.addWidget(btn_mark_mal)

            self.table_missing_booklets.setCellWidget(row, 6, act_widget)

    def _render_candidate_roster_table(self):
        """Renders the paginated slice of candidate roster managed by TableService."""
        if not hasattr(self, "table_candidate_roster") or not hasattr(self, "service_roster"):
            return
        items = self.service_roster.items
        self.table_candidate_roster.setRowCount(0)
        start_idx = (self.service_roster.page - 1) * self.service_roster.page_size + 1
        for i, r in enumerate(items):
            row = self.table_candidate_roster.rowCount()
            self.table_candidate_roster.insertRow(row)

            roster_id = r.get("roster_id") or r.get("id")
            s_no = start_idx + i
            item_sno = QTableWidgetItem(str(s_no))
            item_sno.setData(Qt.ItemDataRole.UserRole, roster_id)
            item_sno.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_candidate_roster.setItem(row, 0, item_sno)
            self.table_candidate_roster.setItem(row, 1, QTableWidgetItem(str(r.get("roll_number") or "")))
            self.table_candidate_roster.setItem(row, 2, QTableWidgetItem(str(r.get("candidate_name") or "")))
            self.table_candidate_roster.setItem(row, 3, QTableWidgetItem(str(r.get("exam_center_code") or "")))
            self.table_candidate_roster.setItem(row, 4, QTableWidgetItem(str(r.get("subject_code") or "")))
            self.table_candidate_roster.setItem(row, 5, QTableWidgetItem(str(r.get("category") or "")))

            att_val = str(r.get("attendance_status") or "Present").capitalize()
            att_item = QTableWidgetItem(att_val)
            if att_val == "Present":
                att_item.setForeground(QColor("#22c55e"))
            elif att_val == "Absent":
                att_item.setForeground(QColor("#94a3b8"))
            else:
                att_item.setForeground(QColor("#ef4444"))
            self.table_candidate_roster.setItem(row, 6, att_item)

            is_sc = bool(r.get("is_scanned"))
            sc_item = QTableWidgetItem("[OK] Scanned" if is_sc else "— Unscanned")
            sc_item.setForeground(QColor("#22c55e") if is_sc else QColor("#ef4444"))
            self.table_candidate_roster.setItem(row, 7, sc_item)

            self.table_candidate_roster.setItem(row, 8, QTableWidgetItem(str(r.get("scanned_barcode") or "")))

            # Attendance Toggle Button
            btn_toggle_att = QPushButton("Toggle Attendance")
            btn_toggle_att.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_toggle_att.setStyleSheet("""
                QPushButton {
                    border: 1px solid #bbf7d0;
                    background-color: #f0fdf4;
                    color: #059669;
                    border-radius: 5px;
                    font-size: 11px;
                    font-weight: 700;
                    padding: 3px 8px;
                }
                QPushButton:hover {
                    background-color: #dcfce7;
                    border-color: #22c55e;
                }
            """)
            next_status = "Absent" if att_val == "Present" else "Present"
            btn_toggle_att.clicked.connect(lambda _, r_id=roster_id, n_s=next_status: self._update_candidate_attendance_ui(r_id, n_s))
            self.table_candidate_roster.setCellWidget(row, 9, btn_toggle_att)

    def _update_candidate_attendance_ui(self, roster_id: int, new_status: str):
        try:
            self.db.update_candidate_attendance(roster_id, new_status)
            self._refresh_triangulation_data()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to update candidate attendance:\n{e}")

    def _import_roster_csv(self):
        """Imports candidate roster from a CSV file."""
        file_path, _ = QFileDialog.getOpenFileName(self, "Import Candidate Roster CSV", "", "CSV Files (*.csv);;All Files (*.*)")
        if not file_path:
            return

        proj_id_raw = self.combo_project_select.currentData()
        proj_id = int(proj_id_raw) if proj_id_raw else 1

        records = []
        try:
            with open(file_path, "r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    clean_row = {k.strip().lower(): v.strip() for k, v in row.items() if k}
                    roll = clean_row.get("roll_number") or clean_row.get("roll") or clean_row.get("rollno") or clean_row.get("barcode")
                    if not roll:
                        continue
                    records.append({
                        "project_id": proj_id,
                        "paper_id": clean_row.get("paper_id") or 1,
                        "roll_number": roll,
                        "candidate_name": clean_row.get("candidate_name") or clean_row.get("name") or "Candidate",
                        "exam_center_code": clean_row.get("exam_center_code") or clean_row.get("center_code") or clean_row.get("center") or "CTR001",
                        "subject_code": clean_row.get("subject_code") or clean_row.get("sub_code") or "",
                        "category": clean_row.get("category") or "GEN",
                        "attendance_status": clean_row.get("attendance_status") or clean_row.get("attendance") or "Present"
                    })

            if not records:
                QMessageBox.warning(self, "Empty CSV", "No candidate rows found in the selected CSV file. Please check column headers.")
                return

            count = self.db.import_candidate_roster(records)
            QMessageBox.information(self, "Roster Imported", f"Successfully imported {count} candidate roster record(s) into Project #{proj_id}.")
            self._refresh_triangulation_data()
        except Exception as e:
            QMessageBox.critical(self, "Import Failed", f"Failed to parse or import CSV:\n{e}")

    def _export_sample_roster_csv(self):
        save_path, _ = QFileDialog.getSaveFileName(self, "Save Sample Candidate Roster CSV", "sample_candidate_roster.csv", "CSV Files (*.csv)")
        if not save_path:
            return
        try:
            with open(save_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["roll_number", "candidate_name", "exam_center_code", "subject_code", "category", "attendance_status"])
                writer.writerow(["10001", "Aarav Sharma", "CTR101", "CS101", "GEN", "Present"])
                writer.writerow(["10002", "Priya Verma", "CTR101", "CS101", "OBC", "Present"])
                writer.writerow(["10003", "Rohan Mehta", "CTR102", "CS101", "SC", "Absent"])
                writer.writerow(["10004", "Ananya Singh", "CTR102", "CS101", "GEN", "Present"])
            QMessageBox.information(self, "Sample Saved", f"Sample Candidate Roster CSV saved to:\n{save_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save sample CSV:\n{e}")

    def _export_roster_csv(self):
        proj_id_raw = self.combo_project_select.currentData()
        proj_id = int(proj_id_raw) if proj_id_raw else None
        try:
            roster = self.db.get_candidate_roster(project_id=proj_id)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to fetch roster:\n{e}")
            return

        save_path, _ = QFileDialog.getSaveFileName(self, "Export Candidate Roster", "candidate_roster_export.csv", "CSV Files (*.csv)")
        if not save_path:
            return

        try:
            with open(save_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["ID", "Roll Number", "Candidate Name", "Center Code", "Subject Code", "Category", "Attendance", "Is Scanned", "Scanned Barcode", "Scanned At"])
                for r in roster:
                    writer.writerow([
                        r.get("roster_id") or r.get("id"),
                        r.get("roll_number"),
                        r.get("candidate_name"),
                        r.get("exam_center_code"),
                        r.get("subject_code"),
                        r.get("category"),
                        r.get("attendance_status"),
                        "Yes" if r.get("is_scanned") else "No",
                        r.get("scanned_barcode") or "",
                        r.get("scanned_at") or ""
                    ])
            QMessageBox.information(self, "Export Complete", f"Candidate roster exported successfully to:\n{save_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to export CSV:\n{e}")

    def _export_missing_booklets_csv(self):
        proj_id_raw = self.combo_project_select.currentData()
        proj_id = int(proj_id_raw) if proj_id_raw else None
        try:
            missing_list = self.db.get_missing_booklets(project_id=proj_id)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to fetch missing scripts:\n{e}")
            return

        if not missing_list:
            QMessageBox.information(self, "No Missing Scripts", "There are currently zero missing booklets to export!")
            return

        save_path, _ = QFileDialog.getSaveFileName(self, "Export Missing Booklets Audit", "missing_booklets_audit.csv", "CSV Files (*.csv)")
        if not save_path:
            return

        try:
            with open(save_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Roll Number", "Candidate Name", "Center Code", "Subject Code", "Attendance", "Discrepancy Severity"])
                for m in missing_list:
                    writer.writerow([
                        m.get("roll_number"),
                        m.get("candidate_name"),
                        m.get("exam_center_code"),
                        m.get("subject_code"),
                        m.get("attendance_status"),
                        "CRITICAL_MISSING"
                    ])
            QMessageBox.information(self, "Export Complete", f"Missing Booklets Audit report exported successfully to:\n{save_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to export missing scripts CSV:\n{e}")

    # -------------------------------------------------------------
    # Data Loading & Master Population
    # -------------------------------------------------------------
    def _load_projects(self):
        """Reloads projects, paper codes, and master tables from database."""
        self._load_masters_data()

    def _load_masters_data(self, highlight_project_id: Optional[int] = None):
        # Snapshot current selections so background auto-sync reloads never reset active user selections
        prev_tid = self.combo_template.currentData() if hasattr(self, "combo_template") and self.combo_template.count() > 0 else None
        prev_bc_id = self.combo_barcode.currentData() if hasattr(self, "combo_barcode") and self.combo_barcode.count() > 0 else None
        prev_pp_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") and self.combo_paper_code.count() > 0 else None

        # 1. Projects (Active projects only for all dropdowns & selectors)
        projects = self.db.get_projects(active_only=True)
        prev_pid = highlight_project_id or (self.combo_project_select.currentData() if hasattr(self, "combo_project_select") and self.combo_project_select.count() > 0 else None)
        self.combo_project_select.blockSignals(True)
        self.combo_project_select.clear()
        for p in projects:
            self.combo_project_select.addItem(p["ProjectName"], p["ProjectId"])

        # Preserve previous selection or restore last configured/used project (fallback to latest DB config or Project 7)
        target_pid = prev_pid
        if target_pid is None:
            try:
                last_saved = QSettings("CZUR", "ScannerController").value("last_project_id")
                if last_saved is not None and str(last_saved).strip():
                    target_pid = int(last_saved)
            except Exception:
                target_pid = None
        if target_pid is None and hasattr(self.db, "get_project_configuration"):
            try:
                latest_cfg = self.db.get_project_configuration(None)
                if isinstance(latest_cfg, dict) and latest_cfg.get("ProjectId"):
                    target_pid = int(latest_cfg["ProjectId"])
            except Exception:
                target_pid = None
        if target_pid is None:
            target_pid = 7

        target_idx = self.combo_project_select.findData(target_pid)
        if target_idx >= 0:
            self.combo_project_select.setCurrentIndex(target_idx)
        elif self.combo_project_select.count() > 0:
            self.combo_project_select.setCurrentIndex(0)
        self.combo_project_select.blockSignals(False)

        # Synchronize Live Screen Project Selector
        if hasattr(self, "combo_live_project"):
            self.combo_live_project.blockSignals(True)
            self.combo_live_project.clear()
            for i in range(self.combo_project_select.count()):
                self.combo_live_project.addItem(self.combo_project_select.itemText(i), self.combo_project_select.itemData(i))
            self.combo_live_project.setCurrentIndex(self.combo_project_select.currentIndex())
            self.combo_live_project.blockSignals(False)

        # Update Web Header projects matching active project
        curr_pid = self._get_current_project_id()
        if hasattr(self, "header_papers"):
            self.header_papers.set_projects(projects, curr_pid)
        if hasattr(self, "header_records"):
            prev_rec_pid = getattr(self.header_records, "_current_project_id", None)
            target_rec_pid = 0 if prev_rec_pid == 0 else curr_pid
            self.header_records.set_projects(projects, target_rec_pid)
        if hasattr(self, "tab_receive_copies"):
            self._refresh_receive_copies_page()

        # Populate Projects Overview Table & Stats
        self._load_projects_table(highlight_project_id=highlight_project_id)

        # 2. Subjects
        subjects = self.db.get_subjects()
        self.service_subjects.set_data(subjects)

        # 3. Templates & Page Count Selector
        templates = self.db.get_templates()
        self.combo_template.blockSignals(True)
        self.combo_template.clear()
        for t in templates:
            display_text = f"{t['template_name']} (Total: {t['total_pages']}, Range: {t.get('page_range', '1-'+str(t['total_pages']))})"
            self.combo_template.addItem(display_text, t["template_id"])
        if prev_tid is not None:
            t_idx = self.combo_template.findData(prev_tid)
            if t_idx < 0:
                try:
                    t_idx = self.combo_template.findData(int(prev_tid))
                except Exception:
                    t_idx = -1
            if t_idx >= 0:
                self.combo_template.setCurrentIndex(t_idx)
        self.combo_template.blockSignals(False)
        if self.combo_template.currentIndex() >= 0:
            self._on_template_selection_changed(self.combo_template.currentIndex())

        # Bind templates to TableService (triggers _render_templates_table)
        self.service_templates.set_data(templates)

        # Populate Booklet Pages selector
        if hasattr(self, "combo_page_count_selector"):
            distinct_pages = sorted(list(set(int(t.get("total_pages", 32)) for t in templates if t.get("total_pages"))))
            for p in [4, 16, 24, 32, 40, 48]:
                if p not in distinct_pages:
                    distinct_pages.append(p)
            distinct_pages.sort()

            self._is_syncing_page_count = True
            self.combo_page_count_selector.blockSignals(True)
            self.combo_page_count_selector.clear()
            for p in distinct_pages:
                self.combo_page_count_selector.addItem(f"{p} Pages Booklet", p)
            self.combo_page_count_selector.blockSignals(False)
            self._is_syncing_page_count = False

        # 4. Paper Codes (load Project Papers first so Unique Code rules filter accurately per Project + Paper Code)
        curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
        self._load_project_papers_dropdown(curr_p_id)
        if prev_pp_id is not None and hasattr(self, "combo_paper_code"):
            pp_idx = self.combo_paper_code.findData(prev_pp_id)
            if pp_idx < 0:
                try:
                    pp_idx = self.combo_paper_code.findData(int(prev_pp_id))
                except Exception:
                    pp_idx = -1
            if pp_idx >= 0:
                self.combo_paper_code.blockSignals(True)
                self.combo_paper_code.setCurrentIndex(pp_idx)
                self.combo_paper_code.blockSignals(False)
                if hasattr(self, "combo_live_paper"):
                    lp_idx = self.combo_live_paper.findData(self.combo_paper_code.itemData(pp_idx))
                    if lp_idx >= 0:
                        self.combo_live_paper.blockSignals(True)
                        self.combo_live_paper.setCurrentIndex(lp_idx)
                        self.combo_live_paper.blockSignals(False)
                win = self.window()
                if win and hasattr(win, "_sync_banner_papers"):
                    win._sync_banner_papers()

        # 5. Unique Codes (filtered per active Project + Paper Code)
        barcodes = self.db.get_barcodes()
        curr_pp_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
        self._populate_barcode_combo_for_context(
            curr_p_id,
            curr_pp_id,
            barcodes=barcodes,
            preferred_bc_id=prev_bc_id,
            context_changed=False,
        )
        # Bind barcodes to TableService (triggers _render_barcodes_table)
        self.service_barcodes.set_data(barcodes)

        paper_codes = self.db.get_paper_codes()
        # Bind paper codes to TableService (triggers _render_papers_table)
        self.service_papers.set_data(paper_codes)

    def _render_subjects_table(self):
        """Renders paginated slice of subjects managed by TableService."""
        if not hasattr(self, "table_subjects") or not hasattr(self, "service_subjects"):
            return
        subjects = self.service_subjects.items
        self.table_subjects.setRowCount(0)
        start_idx = (self.service_subjects.page - 1) * self.service_subjects.page_size + 1
        for i, s in enumerate(subjects):
            row = self.table_subjects.rowCount()
            self.table_subjects.insertRow(row)
            s_id = s.get("SubjectId")
            s_no = start_idx + i
            item_sno = QTableWidgetItem(str(s_no))
            item_sno.setData(Qt.ItemDataRole.UserRole, s_id)
            item_sno.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_subjects.setItem(row, 0, item_sno)
            self.table_subjects.setItem(row, 1, QTableWidgetItem(str(s.get("SubName") or "")))
            self.table_subjects.setItem(row, 2, QTableWidgetItem(str(s.get("SubCode") or "")))
            self.table_subjects.setItem(row, 3, QTableWidgetItem("Active" if s.get("Status") else "Inactive"))

    def _render_templates_table(self):
        """Renders the paginated slice of templates managed by TableService."""
        if not hasattr(self, "table_templates") or not hasattr(self, "service_templates"):
            return
        items = self.service_templates.items
        self.table_templates.setRowCount(0)
        for t in items:
            row = self.table_templates.rowCount()
            self.table_templates.insertRow(row)

            # Col 0: Row Selection Checkbox
            chk_wrap = QWidget()
            chk_layout = QHBoxLayout(chk_wrap)
            chk_layout.setContentsMargins(0, 0, 0, 0)
            chk_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row_chk = QCheckBox()
            row_chk.setCursor(Qt.CursorShape.PointingHandCursor)
            row_chk.setProperty("template_id", t.get("template_id"))
            chk_layout.addWidget(row_chk)
            self.table_templates.setCellWidget(row, 0, chk_wrap)

            # Store template_id in UserRole of the name item
            name_item = QTableWidgetItem(t.get("template_name", ""))
            name_item.setData(Qt.ItemDataRole.UserRole, t.get("template_id"))

            self.table_templates.setItem(row, 1, name_item)
            self.table_templates.setItem(row, 2, QTableWidgetItem(str(t.get("total_pages", ""))))
            self.table_templates.setItem(row, 3, QTableWidgetItem(str(t.get("page_range", ""))))
            self.table_templates.setItem(row, 4, QTableWidgetItem(str(t.get("skip_pages", 0))))
            self.table_templates.setItem(row, 5, QTableWidgetItem(f"{t.get('dpi', 300)} DPI / {t.get('quality', 90)}%"))
            has_pno = bool(t.get("has_page_number", True))
            pno_pos = str(t.get("page_no_position", "") or "")
            pno_display = pno_pos if has_pno else "Not Available"
            self.table_templates.setItem(row, 6, QTableWidgetItem(pno_display))
            self.table_templates.setItem(row, 7, QTableWidgetItem(str(t.get("blur_area") or "-")))

            # Inline Action Buttons in table (Icon-only with hover tooltips)
            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 2, 4, 2)
            action_layout.setSpacing(6)
            action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_row_edit = QPushButton()
            btn_row_edit.setIcon(get_svg_icon(SVG_EDIT, "#059669", 14))
            btn_row_edit.setIconSize(QSize(14, 14))
            btn_row_edit.setFixedSize(28, 28)
            btn_row_edit.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_row_edit.setToolTip("Edit Template")
            btn_row_edit.setStyleSheet("""
                QPushButton {
                    border: 1px solid #bbf7d0;
                    background-color: #f0fdf4;
                    border-radius: 6px;
                    margin: 0px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #dcfce7;
                    border-color: #22c55e;
                }
            """)
            tpl_data_copy = dict(t)
            btn_row_edit.clicked.connect(lambda _, t_data=tpl_data_copy: self._open_visual_template_dialog(t_data))

            btn_row_del = QPushButton()
            btn_row_del.setIcon(get_svg_icon(SVG_TRASH, "#e11d48", 14))
            btn_row_del.setIconSize(QSize(14, 14))
            btn_row_del.setFixedSize(28, 28)
            btn_row_del.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_row_del.setToolTip("Delete Template")
            btn_row_del.setStyleSheet("""
                QPushButton {
                    border: 1px solid #fecdd3;
                    background-color: #fff1f2;
                    border-radius: 6px;
                    margin: 0px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #fee2e2;
                    border-color: #ef4444;
                }
            """)
            t_id = t.get("template_id")
            t_name = t.get("template_name", "Template")
            btn_row_del.clicked.connect(lambda _, tid=t_id, tn=t_name: self._confirm_delete_template(tid, tn))

            action_layout.addWidget(btn_row_edit)
            action_layout.addWidget(btn_row_del)
            self.table_templates.setCellWidget(row, 8, action_widget)

        if hasattr(self, "container_templates"):
            self.container_templates._adjust_table_height()

    def _render_barcodes_table(self):
        """Renders the paginated slice of barcodes managed by TableService."""
        if not hasattr(self, "table_barcodes") or not hasattr(self, "service_barcodes"):
            return
        items = self.service_barcodes.items
        self.table_barcodes.setRowCount(0)
        start_idx = (self.service_barcodes.page - 1) * self.service_barcodes.page_size + 1
        for i, b in enumerate(items):
            row = self.table_barcodes.rowCount()
            self.table_barcodes.insertRow(row)
            pos = b.get("Position", "TOP_RIGHT")
            b_id = b.get("BarcodeId", "")
            s_no = start_idx + i
            item_sno = QTableWidgetItem(str(s_no))
            item_sno.setData(Qt.ItemDataRole.UserRole, b_id)
            item_sno.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_barcodes.setItem(row, 0, item_sno)
            self.table_barcodes.setItem(row, 1, QTableWidgetItem(str(b.get("BarcodeText", ""))))
            fmt_disp = str(b.get("CustomFormat") or "{PAPER_CODE}{BUNDLE_NO}{SERIAL}")
            self.table_barcodes.setItem(row, 2, QTableWidgetItem(fmt_disp))
            self.table_barcodes.setItem(row, 3, QTableWidgetItem(str(pos)))
            self.table_barcodes.setItem(row, 4, QTableWidgetItem("Active" if b.get("Status") else "Inactive"))

    def _on_header_project_changed(self, project_id: int):
        """Called when project is changed from WebPageHeader dropdown on Paper Codes page."""
        changed_combo = False
        if hasattr(self, "combo_project_select"):
            idx = self.combo_project_select.findData(project_id)
            if idx >= 0 and self.combo_project_select.currentIndex() != idx:
                changed_combo = True
                self.combo_project_select.setCurrentIndex(idx)
        if not changed_combo:
            if hasattr(self, "header_records") and getattr(self.header_records, "_current_project_id", None) != 0:
                self.header_records.select_project(project_id, emit=False)
            if hasattr(self, "service_papers"):
                self.service_papers._page = 1
                self.service_papers.refresh()

    def _on_records_header_project_changed(self, project_id: int):
        """Called when project is changed from WebPageHeader dropdown on PDF Audit Records page."""
        changed_combo = False
        if project_id and project_id > 0:
            if hasattr(self, "combo_project_select"):
                idx = self.combo_project_select.findData(project_id)
                if idx >= 0 and self.combo_project_select.currentIndex() != idx:
                    changed_combo = True
                    self.combo_project_select.setCurrentIndex(idx)
            if hasattr(self, "header_papers"):
                self.header_papers.select_project(project_id, emit=False)
        if not changed_combo and hasattr(self, "service_records"):
            self.service_records._page = 1
            self.service_records.refresh()

    def _on_header_nav_tab_clicked(self, tab_id: str):
        """Switches main view between Dashboard, Papers & Sections, and Allocations."""
        if tab_id == "dashboard":
            self.switch_to_page(self.tab_config)
        elif tab_id == "papers":
            self.switch_to_page(self.tab_papers)
        elif tab_id == "allocations":
            self.switch_to_page(self.tab_records)

    def _on_papers_sub_tab_changed(self, sub_tab_id: str):
        """Handles sub-tab navigation on Papers Management page."""
        if sub_tab_id == "import_project":
            QMessageBox.information(self, "Import from Project", "Select a previous examination project to import paper definitions and marking schemes.")
        elif sub_tab_id == "bulk_qp":
            QMessageBox.information(self, "Bulk QP Import", "Bulk Question Paper PDF ingestion utility is ready. Select folder containing QP PDFs.")
        elif sub_tab_id == "bulk_assign":
            QMessageBox.information(self, "Bulk Assign Examiner", "Examiner auto-allocation module ready. Select evaluation center to allocate batches.")

    def _open_add_paper_dialog(self):
        """Opens dialog to configure/add a new examination paper code."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Examination Paper")
        dlg.resize(420, 320)
        dlg_layout = QVBoxLayout(dlg)
        f = QFormLayout()
        
        txt_code = QLineEdit()
        txt_code.setPlaceholderText("e.g. CS104")
        f.addRow("Paper Code *:", txt_code)
        
        txt_name = QLineEdit()
        txt_name.setPlaceholderText("e.g. Computer Networks")
        f.addRow("Paper Name *:", txt_name)
        
        spn_marks = QSpinBox()
        spn_marks.setRange(1, 1000)
        spn_marks.setValue(100)
        spn_marks.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spn_marks.setFixedSize(74, 34)
        spn_marks.setStyleSheet(SPINBOX_STYLE)
        f.addRow("Max Marks:", spn_marks)
        
        spn_qs = QSpinBox()
        spn_qs.setRange(1, 200)
        spn_qs.setValue(25)
        spn_qs.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spn_qs.setFixedSize(74, 34)
        spn_qs.setStyleSheet(SPINBOX_STYLE)
        f.addRow("Total Questions:", spn_qs)
        
        dlg_layout.addLayout(f)
        
        btn_box = QHBoxLayout()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(dlg.reject)
        btn_save = QPushButton("Save Paper")
        btn_save.setObjectName("primaryButton")
        
        def do_save():
            code = txt_code.text().strip()
            name = txt_name.text().strip()
            if not code or not name:
                QMessageBox.warning(dlg, "Validation Error", "Please provide both Paper Code and Paper Name.")
                return
            try:
                self.db.add_paper_code(code, name)
                self.service_papers.refresh()
                dlg.accept()
                QMessageBox.information(self, "Success", f"Paper {code} created successfully.")
            except Exception as ex:
                QMessageBox.critical(dlg, "Error", f"Failed to create paper: {ex}")
                
        btn_save.clicked.connect(do_save)
        btn_box.addStretch()
        btn_box.addWidget(btn_cancel)
        btn_box.addWidget(btn_save)
        dlg_layout.addLayout(btn_box)
        dlg.exec()

    def _render_papers_table(self):
        """Renders the paginated slice of examination papers in clean, single-row compact format."""
        if not hasattr(self, "table_papers") or not hasattr(self, "service_papers"):
            return
        items = self.service_papers.items
        self.table_papers.setRowCount(0)
        for pc in items:
            row = self.table_papers.rowCount()
            self.table_papers.insertRow(row)
            self.table_papers.setRowHeight(row, 38)

            # Col 0: Paper Code (Text only, configured badge removed)
            p_code = str(pc.get("PaperCode") or f"P{pc.get('PaperId', '')}")
            lbl_code = QLabel(p_code)
            lbl_code.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            lbl_code.setStyleSheet("font-weight: 800; font-size: 12px; color: #0f172a; padding-left: 6px;")
            self.table_papers.setCellWidget(row, 0, lbl_code)

            # Col 1: Paper Name (Single line, no 2-row wrapping)
            p_name = str(pc.get("PaperName") or "Examination Paper")
            lbl_name = QLabel(p_name)
            lbl_name.setWordWrap(False)
            lbl_name.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            lbl_name.setStyleSheet("font-weight: 600; font-size: 12px; color: #1e293b; padding-left: 6px;")
            self.table_papers.setCellWidget(row, 1, lbl_name)

            # Col 2: Catch No (Clean Text Only, No Badge)
            catch_val = str(pc.get("CatchNo") or f"CATCH-{str(row+1).zfill(3)}")
            lbl_catch = QLabel(catch_val)
            lbl_catch.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            lbl_catch.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155; padding-left: 6px;")
            self.table_papers.setCellWidget(row, 2, lbl_catch)

            # Col 3: Paper No
            lbl_pno = QLabel(str(pc.get("PaperNumber") or "1"))
            lbl_pno.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            lbl_pno.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155; padding-left: 6px;")
            self.table_papers.setCellWidget(row, 3, lbl_pno)

            # Col 4: Subject
            sub_val = str(pc.get("SubjectName") or "Chemistry")
            lbl_sub = QLabel(sub_val)
            lbl_sub.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            lbl_sub.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155; padding-left: 6px;")
            self.table_papers.setCellWidget(row, 4, lbl_sub)

            # Col 5: Total Questions
            lbl_tq = QLabel(str(pc.get("TotalQuestions") or 25))
            lbl_tq.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            lbl_tq.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155; padding-left: 6px;")
            self.table_papers.setCellWidget(row, 5, lbl_tq)

            # Col 6: Max Marks (Bold Teal)
            max_m = str(int(float(pc.get("MaxMarks", 100))))
            lbl_mm = QLabel(max_m)
            lbl_mm.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            lbl_mm.setStyleSheet("font-size: 12px; font-weight: 800; color: #0f766e; padding-left: 6px;")
            self.table_papers.setCellWidget(row, 6, lbl_mm)

        hdr = self.table_papers.horizontalHeader()
        for col_idx in (0, 2, 3, 5, 6):
            if hdr.sectionResizeMode(col_idx) == QHeaderView.ResizeMode.ResizeToContents:
                self.table_papers.resizeColumnToContents(col_idx)
        hdr.resizeSections()
        if hasattr(self, "container_papers"):
            self.container_papers._adjust_table_height()

    def _load_project_papers_dropdown(self, project_id: Optional[int] = None):
        """
        Populates Paper Code dropdown from projectpapers table for the selected project.
        First gets the paper id by which project is selected in projectpapers (where ProjectId matches),
        then gets the PaperName and PaperCode from papers table and shows "{PaperCode} - {PaperName}".
        Binds ProjectPaperId (Id from projectpapers).
        """
        curr_p_id = project_id if project_id is not None else (self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None)
        project_papers = self.db.get_project_papers(curr_p_id)

        self.combo_paper_code.blockSignals(True)
        self.combo_paper_code.clear()
        for pp in project_papers:
            code = pp.get("PaperCode") or f"Paper #{pp.get('PaperId')}"
            name = pp.get("PaperName") or ""
            display_text = f"{code} - {name}" if name else str(code)
            # Store ProjectPaperId (Id from projectpapers)
            proj_paper_id = pp.get("ProjectPaperId") or pp.get("Id")
            self.combo_paper_code.addItem(display_text, proj_paper_id)

        self.combo_paper_code.blockSignals(False)

        # Synchronize Live Screen Paper Code Selector
        if hasattr(self, "combo_live_paper"):
            self.combo_live_paper.blockSignals(True)
            self.combo_live_paper.clear()
            for i in range(self.combo_paper_code.count()):
                self.combo_live_paper.addItem(self.combo_paper_code.itemText(i), self.combo_paper_code.itemData(i))
            self.combo_live_paper.setCurrentIndex(self.combo_paper_code.currentIndex())
            self.combo_live_paper.blockSignals(False)

        win = self.window()
        if win and hasattr(win, "_sync_banner_papers"):
            win._sync_banner_papers()
        p = self.parent() if hasattr(self, "parent") else None
        if p and hasattr(p, "_sync_banner_papers"):
            p._sync_banner_papers()

    def _load_projects_table(self, highlight_project_id: Optional[int] = None):
        """Populates the Projects Overview table with enriched metadata and action buttons."""
        if not hasattr(self, "table_projects"):
            return

        projects_data = self.db.get_all_projects_with_details()

        # Update KPI Counters
        if hasattr(self, "lbl_kpi_total_proj"):
            self.lbl_kpi_total_proj.setText(str(len(projects_data)))
        if hasattr(self, "lbl_kpi_active_proj"):
            active_count = sum(1 for p in projects_data if bool(p.get("IsActive", p.get("Status", 1))))
            self.lbl_kpi_active_proj.setText(str(active_count))
        if hasattr(self, "lbl_kpi_subjects"):
            self.lbl_kpi_subjects.setText(str(len(self.db.get_subjects())))
        if hasattr(self, "lbl_kpi_templates"):
            self.lbl_kpi_templates.setText(str(len(self.db.get_templates())))

        target_page = 1
        if highlight_project_id is not None and hasattr(self, "service_projects"):
            page_sz = self.service_projects.page_size or 10
            for idx, p in enumerate(projects_data):
                if p.get("ProjectId") == highlight_project_id:
                    target_page = (idx // page_sz) + 1
                    break

        # Bind to TableService (triggers _render_projects_table)
        if hasattr(self, "service_projects"):
            self.service_projects.set_data(projects_data, reset_page=False)
            self.service_projects.set_page(target_page)

        # Highlight/select row if present on current page
        if highlight_project_id is not None:
            for row in range(self.table_projects.rowCount()):
                item = self.table_projects.item(row, 0)
                if item and item.data(Qt.ItemDataRole.UserRole) == highlight_project_id:
                    self.table_projects.selectRow(row)
                    self.table_projects.scrollToItem(item)
                    break

    def _render_projects_table(self):
        """Renders the paginated slice of projects managed by TableService."""
        if not hasattr(self, "table_projects") or not hasattr(self, "service_projects"):
            return
        projects_data = self.service_projects.items
        self.table_projects.setRowCount(0)
        start_idx = (self.service_projects.page - 1) * self.service_projects.page_size + 1
        for i, p in enumerate(projects_data):
            row = self.table_projects.rowCount()
            self.table_projects.insertRow(row)

            # Col 0: S.No.
            p_id = p.get("ProjectId")
            s_no = start_idx + i
            item_id = QTableWidgetItem(str(s_no))
            item_id.setData(Qt.ItemDataRole.UserRole, p_id)
            item_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_projects.setItem(row, 0, item_id)

            # Col 1: Project Name
            item_name = QTableWidgetItem(p.get("ProjectName", "Untitled"))
            item_name.setIcon(get_svg_icon(SVG_FOLDER, "#0f766e", 14))
            item_name.setData(Qt.ItemDataRole.UserRole, p_id)
            item_name.setToolTip(p.get("Description") or p.get("ProjectName", ""))
            self.table_projects.setItem(row, 1, item_name)

            # Col 2: Paper Code
            paper_text = str(p.get("PaperCode") or "—")
            self.table_projects.setItem(row, 2, QTableWidgetItem(paper_text))

            # Col 3: Template
            tpl_text = f"{p['template_name']} ({p.get('total_pages', 32)}p)" if p.get("template_name") else "Standard Booklet (32p)"
            self.table_projects.setItem(row, 3, QTableWidgetItem(tpl_text))

            # Col 4: Barcode Stamp Rule
            bc_text = str(p.get("BarcodeText") or "EXAM_STD")
            self.table_projects.setItem(row, 4, QTableWidgetItem(bc_text))

            # Col 5: Status (Interactive Toggle Badge - Compact Sleek Pill)
            is_active = bool(p.get("IsActive", p.get("Status", 1)))
            btn_status = QPushButton("ACTIVE" if is_active else "INACTIVE")
            btn_status.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_status.setToolTip("Click to toggle Active / Inactive status")
            if is_active:
                btn_status.setStyleSheet("""
                    QPushButton {
                        background-color: #ecfdf5;
                        color: #065f46;
                        border: 1px solid #a7f3d0;
                        border-radius: 6px;
                        font-weight: 700;
                        font-size: 8px;
                        padding: 0px 4px;
                        min-height: 14px;
                        max-height: 14px;
                        min-width: 36px;
                        max-width: 40px;
                    }
                    QPushButton:hover {
                        background-color: #d1fae5;
                    }
                """)
            else:
                btn_status.setStyleSheet("""
                    QPushButton {
                        background-color: #fef2f2;
                        color: #dc2626;
                        border: 1px solid #fecaca;
                        border-radius: 6px;
                        font-weight: 700;
                        font-size: 8px;
                        padding: 0px 4px;
                        min-height: 14px;
                        max-height: 14px;
                        min-width: 44px;
                        max-width: 48px;
                    }
                    QPushButton:hover {
                        background-color: #fee2e2;
                    }
                """)
            btn_status.clicked.connect(lambda _, target_id=p_id, cur_st=is_active: self._toggle_project_status(target_id, not cur_st))

            status_container = QWidget()
            status_container.setStyleSheet("background: transparent;")
            sc_layout = QHBoxLayout(status_container)
            sc_layout.setContentsMargins(0, 0, 0, 0)
            sc_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sc_layout.addWidget(btn_status)
            self.table_projects.setCellWidget(row, 5, status_container)

            # Col 6: Actions (Edit & Configure Icon-only Buttons with Hover Tooltips)
            action_widget = QWidget()
            action_widget.setStyleSheet("background: transparent;")
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 2, 4, 2)
            action_layout.setSpacing(6)
            action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            # Configure Button (Blue pill)
            btn_cfg = QPushButton()
            btn_cfg.setIcon(get_svg_icon(SVG_SETTINGS, "#2563eb", 14))
            btn_cfg.setIconSize(QSize(14, 14))
            btn_cfg.setFixedSize(28, 28)
            btn_cfg.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_cfg.setToolTip("Configure Project")
            btn_cfg.setStyleSheet("""
                QPushButton {
                    border: 1px solid #bfdbfe;
                    background-color: #eff6ff;
                    border-radius: 6px;
                    margin: 0px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #dbeafe;
                    border-color: #3b82f6;
                }
            """)
            btn_cfg.clicked.connect(lambda _, target_id=p_id: self.open_project_configuration(target_id))
            action_layout.addWidget(btn_cfg)

            self.table_projects.setCellWidget(row, 6, action_widget)

        if hasattr(self, "container_projects"):
            self.container_projects._adjust_table_height()

    def _toggle_project_status(self, project_id: int, new_status: bool):
        """Toggles a project between Active and Inactive."""
        success = self.db.update_project_status(project_id, new_status)
        if success:
            self._load_masters_data(highlight_project_id=project_id)

    def _on_project_table_double_clicked(self, index):
        """Double clicking a project row opens its configuration page."""
        row = index.row()
        item_name = self.table_projects.item(row, 1)
        if item_name:
            pid = item_name.data(Qt.ItemDataRole.UserRole)
            if pid:
                self.open_project_configuration(int(pid))

    def open_project_configuration(self, project_id: int):
        """Switches from the overview dashboard into the configuration form for the given project."""
        idx = self.combo_project_select.findData(project_id)
        if idx < 0:
            proj_data = self.db.get_project_by_id(project_id) if hasattr(self.db, "get_project_by_id") else None
            p_name = proj_data.get("ProjectName") if proj_data else f"Project #{project_id}"
            self.combo_project_select.addItem(p_name, project_id)
            idx = self.combo_project_select.findData(project_id)
        if idx >= 0:
            self.combo_project_select.blockSignals(True)
            self.combo_project_select.setCurrentIndex(idx)
            self.combo_project_select.blockSignals(False)
        try:
            QSettings("CZUR", "ScannerController").setValue("last_project_id", int(project_id))
        except Exception:
            pass

        self._load_saved_project_configuration()

        p_name = self.combo_project_select.currentText()
        if hasattr(self, "lbl_config_breadcrumb"):
            self.lbl_config_breadcrumb.setText(f"Projects / <b>{p_name}</b> - Configuration")

        if hasattr(self, "project_stack"):
            self.project_stack.setCurrentIndex(1)

    def back_to_projects_dashboard(self):
        """Returns back to the projects dashboard overview."""
        self._load_projects_table()
        if hasattr(self, "project_stack"):
            self.project_stack.setCurrentIndex(0)

    @staticmethod
    def _normalize_output_folder(path_str: str) -> str:
        """Normalizes directory slashes while preserving UNC (//server/share), drive, and root prefixes."""
        if not path_str:
            return ""
        norm = str(path_str).strip().replace("\\", "/").rstrip("/")
        if norm.startswith("//"):
            return "//" + re.sub(r"/+", "/", norm[2:])
        return re.sub(r"/+", "/", norm)

    @classmethod
    def _get_configured_output_drive(cls) -> str:
        """Returns normalized configured output drive root (e.g. '//192.168.1.16/dev/OSM' or 'OSM')."""
        return normalize_output_drive(get_output_drive()) or "OSM"

    def _get_active_bundle_no(self) -> Optional[str]:
        """Returns the trimmed Bundle No entered in the Live Scan toolbar, or None if blank."""
        if hasattr(self, "txt_live_bundle_no"):
            val = self.txt_live_bundle_no.text().strip()
            return val or None
        return None

    def _get_active_paper_code(self) -> str:
        """Resolves active PaperCode string from DB or current paper selector."""
        proj_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
        paper_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
        if hasattr(self, "db") and hasattr(self.db, "get_paper_code_for_project_paper") and paper_id:
            pc = self.db.get_paper_code_for_project_paper(paper_id, project_id=proj_id)
            if pc:
                return pc
        if hasattr(self, "combo_paper_code") and self.combo_paper_code.currentText():
            txt = self.combo_paper_code.currentText().strip()
            if " - " in txt:
                return txt.split(" - ", 1)[0].strip()
            if " (" in txt:
                return txt.split(" (", 1)[0].strip()
            return txt
        return ""

    @staticmethod
    def _get_active_user_id() -> Optional[int]:
        """Returns the authenticated user's Id, or None if no user session is active."""
        try:
            cu = auth_manager.current_user
            if isinstance(cu, dict) and cu.get("Id") is not None:
                return int(cu.get("Id"))
        except Exception:
            pass
        return None

    def refresh_output_drive_from_config(self):
        """Recomputes active output folder fields from the currently configured global output drive."""
        curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else 1
        curr_paper_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else 1
        drive_base = self._get_configured_output_drive()
        new_path = self._compute_default_output_folder(
            project_id=curr_p_id,
            paper_id=curr_paper_id,
            current_text=drive_base,
        )
        if hasattr(self, "txt_config_output_folder"):
            self.txt_config_output_folder.setText(new_path)
        if hasattr(self, "txt_batch_output_folder"):
            self.txt_batch_output_folder.setText(new_path)
        self._update_live_config_banner()

    def _effective_output_base(self) -> str:
        """Always returns the configurable Output Drive / Storage Root from Database & Storage settings."""
        return self._get_configured_output_drive()

    @classmethod
    def _resolve_pdf_output_dir(cls, out_dir: str, proj_id: Any, p_paper_id: Any) -> str:
        """Resolves final directory where booklet PDFs are saved without stripping UNC or drive prefixes."""
        default_base = cls._get_configured_output_drive()
        norm_out = cls._normalize_output_folder(out_dir) or default_base
        if "server/osm" in norm_out.lower():
            norm_out = default_base
        expected_suffix = f"/{proj_id}/{p_paper_id}/copies"
        if norm_out.endswith(expected_suffix) or norm_out.lower().endswith("/copies"):
            return norm_out
        return f"{norm_out}/{proj_id}/{p_paper_id}/copies"

    def _compute_default_output_folder(self, project_id: Any = None, paper_id: Any = None, current_text: Optional[str] = None) -> str:
        """
        Computes dynamic standard output folder: {base}/{project_id}/{paper_id}/copies.
        Preserves full UNC (//server/share), drive (D:/...), and relative (OSM/...) base paths.
        """
        p_id = str(project_id or (self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else 1) or 1)
        pp_id = str(paper_id or (self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else 1) or 1)

        default_base = self._get_configured_output_drive()
        raw_text = current_text if current_text is not None else (self.txt_config_output_folder.text().strip() if hasattr(self, "txt_config_output_folder") else "")
        raw_norm = self._normalize_output_folder(raw_text) or default_base

        # Strip existing /{pid}/{paperid}/copies, /test, /copies from base while keeping root/UNC prefix intact
        base = re.sub(r"/test$", "", raw_norm, flags=re.IGNORECASE)
        base = re.sub(r"/\d+/\d+/copies$", "", base, flags=re.IGNORECASE)
        base = re.sub(r"/copies$", "", base, flags=re.IGNORECASE)
        base = self._normalize_output_folder(base)
        if not base or "server/osm" in base.lower():
            base = default_base

        return f"{base}/{p_id}/{pp_id}/copies"

    def _get_conflicting_barcode_ids(
        self,
        project_id: Any,
        project_paper_id: Any,
        barcodes: Optional[List[Dict[str, Any]]] = None,
    ) -> set:
        """
        Returns BarcodeId integers already bound or used on a DIFFERENT paper code
        within the same project_id, so they cannot be reused on (project_id, project_paper_id).
        """
        conflicting: set = set()
        if project_id is None or project_paper_id is None:
            return conflicting
        try:
            proj_val = int(project_id)
            pp_val = int(project_paper_id)
        except Exception:
            return conflicting

        rules = barcodes
        if rules is None and hasattr(self, "db") and hasattr(self.db, "get_barcodes"):
            try:
                rules = self.db.get_barcodes() or []
            except Exception:
                rules = []
        for b in rules or []:
            if not isinstance(b, dict):
                continue
            bc_raw = b.get("BarcodeId") or b.get("UniqueCodeId")
            r_proj = b.get("ProjectId")
            r_pp = b.get("ProjectPaperId")
            if bc_raw is not None and r_proj is not None and r_pp is not None:
                try:
                    if int(r_proj) == proj_val and int(r_pp) != pp_val:
                        conflicting.add(int(bc_raw))
                except Exception:
                    pass

        session_map = getattr(self, "_session_uc_by_project_paper", None)
        if isinstance(session_map, dict):
            for (s_proj, s_pp), s_bc in session_map.items():
                if s_bc is None:
                    continue
                try:
                    if int(s_proj) == proj_val and s_pp and int(s_pp) != pp_val:
                        conflicting.add(int(s_bc))
                except Exception:
                    pass

        if hasattr(self, "db") and hasattr(self.db, "get_project_configuration"):
            try:
                cfg = self.db.get_project_configuration(proj_val)
                if isinstance(cfg, dict):
                    cfg_bc = cfg.get("UniqueCodeId") or cfg.get("BarcodeId")
                    cfg_pp = cfg.get("ProjectPaperId") or cfg.get("PaperId")
                    if cfg_bc is not None and cfg_pp is not None and int(cfg_pp) != pp_val:
                        conflicting.add(int(cfg_bc))
            except Exception:
                pass
        return conflicting

    def _check_unique_code_conflict(
        self,
        project_id: Any,
        project_paper_id: Any,
        barcode_id: Any,
    ) -> Optional[str]:
        """Checks session + database for (Project, Paper Code) unique code reuse conflicts."""
        if project_id is None or project_paper_id is None or barcode_id is None:
            return None
        try:
            bc_int = int(barcode_id)
        except Exception:
            return None

        val_fn = getattr(self.db, "validate_unique_code_for_project_paper", None) if hasattr(self, "db") else None
        if callable(val_fn):
            try:
                db_err = val_fn(bc_int, project_id, project_paper_id)
                if isinstance(db_err, str) and db_err:
                    return db_err
            except Exception:
                pass

        if bc_int in self._get_conflicting_barcode_ids(project_id, project_paper_id):
            return (
                "This Unique Code is already used for another Paper Code in this Project. "
                "Please select or create a different Unique Code."
            )
        return None

    def _populate_barcode_combo_for_context(
        self,
        project_id: Any,
        project_paper_id: Any,
        barcodes: Optional[List[Dict[str, Any]]] = None,
        preferred_bc_id: Any = None,
        context_changed: bool = False,
    ) -> Tuple[bool, Optional[int]]:
        """
        Populates combo_barcode excluding rules used by other paper codes on the same project.
        When switching to a different paper code in the same project, selects that paper's
        dedicated Unique Code if one exists, otherwise forces selection back to unselected (-1).
        Returns (was_forced_to_clear, previous_barcode_id).
        """
        if not hasattr(self, "combo_barcode"):
            return False, None

        if barcodes is None and hasattr(self, "db") and hasattr(self.db, "get_barcodes"):
            try:
                barcodes = self.db.get_barcodes() or []
            except Exception:
                barcodes = []

        prev_selected = preferred_bc_id
        if prev_selected is None and self.combo_barcode.count() > 0:
            prev_selected = self.combo_barcode.currentData()

        conflicting_ids = self._get_conflicting_barcode_ids(project_id, project_paper_id, barcodes=barcodes)

        dedicated_bc_id = None
        if project_id is not None and project_paper_id is not None:
            try:
                p_int = int(project_id)
                pp_int = int(project_paper_id)
                for b in barcodes or []:
                    if not isinstance(b, dict):
                        continue
                    r_proj = b.get("ProjectId")
                    r_pp = b.get("ProjectPaperId")
                    if r_proj is not None and r_pp is not None and int(r_proj) == p_int and int(r_pp) == pp_int:
                        dedicated_bc_id = b.get("BarcodeId") or b.get("UniqueCodeId")
                        break
            except Exception:
                dedicated_bc_id = None

        self.combo_barcode.blockSignals(True)
        self.combo_barcode.clear()
        for b in barcodes or []:
            if not isinstance(b, dict):
                continue
            bc_id = b.get("BarcodeId") or b.get("UniqueCodeId")
            try:
                if bc_id is not None and int(bc_id) in conflicting_ids:
                    continue
            except Exception:
                pass
            pos = b.get("Position", "TOP_RIGHT")
            display_text = f"{b.get('BarcodeText', '')} (First Page: {pos})"
            self.combo_barcode.addItem(display_text, bc_id)

        forced_clear = False
        target_bc = dedicated_bc_id if context_changed else (preferred_bc_id or dedicated_bc_id)
        if target_bc is not None:
            idx = self.combo_barcode.findData(target_bc)
            if idx < 0:
                try:
                    idx = self.combo_barcode.findData(int(target_bc))
                except Exception:
                    idx = -1
            if idx >= 0:
                self.combo_barcode.setCurrentIndex(idx)
            else:
                self.combo_barcode.setCurrentIndex(-1)
                forced_clear = bool(context_changed and prev_selected is not None)
        else:
            self.combo_barcode.setCurrentIndex(-1)
            forced_clear = bool(context_changed and prev_selected is not None)

        self.combo_barcode.blockSignals(False)
        return forced_clear, prev_selected

    def _on_barcode_selection_changed(self, idx: int):
        """Rejects selecting a Unique Code already used on another Paper Code in the same Project."""
        if getattr(self, "_loading_masters", False) or not hasattr(self, "combo_barcode"):
            return
        if idx < 0:
            self._update_live_config_banner()
            return
        curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
        curr_pp_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
        bc_id = self.combo_barcode.currentData()
        conflict_msg = self._check_unique_code_conflict(curr_p_id, curr_pp_id, bc_id)
        if conflict_msg:
            if not getattr(self, "_suppress_dialogs", False):
                QMessageBox.warning(self, "Unique Code Conflict", conflict_msg)
            self.combo_barcode.blockSignals(True)
            self.combo_barcode.setCurrentIndex(-1)
            self.combo_barcode.blockSignals(False)
        elif curr_p_id is not None and curr_pp_id is not None and bc_id is not None:
            if not isinstance(getattr(self, "_session_uc_by_project_paper", None), dict):
                self._session_uc_by_project_paper = {}
            self._session_uc_by_project_paper[(str(curr_p_id), str(curr_pp_id))] = bc_id
        self._update_live_config_banner()

    def _handle_unique_code_on_paper_change(
        self,
        curr_p_id: Any,
        curr_paper_id: Any,
        prev_ctx: Optional[Tuple[str, str]],
    ) -> None:
        """
        Enforces changing Unique Code whenever user switches to a different Paper Code on the same Project.
        """
        if prev_ctx is None or curr_p_id is None or curr_paper_id is None:
            return
        if prev_ctx[0] != str(curr_p_id or "") or prev_ctx[1] == str(curr_paper_id or ""):
            return
        if getattr(self, "_loading_masters", False) or getattr(self, "_loading_saved_cfg", False):
            return

        if not isinstance(getattr(self, "_session_uc_by_project_paper", None), dict):
            self._session_uc_by_project_paper = {}

        prev_bc_id = self.combo_barcode.currentData() if hasattr(self, "combo_barcode") else None
        if prev_bc_id is not None and prev_ctx[1]:
            self._session_uc_by_project_paper[prev_ctx] = prev_bc_id

        forced_clear, _ = self._populate_barcode_combo_for_context(
            curr_p_id,
            curr_paper_id,
            preferred_bc_id=None,
            context_changed=True,
        )
        if forced_clear and not getattr(self, "_suppress_dialogs", False):
            QMessageBox.warning(
                self,
                "Unique Code Change Required",
                "The same Unique Code cannot be used for a different Paper Code in this Project.\n\n"
                "Please select or create a different Unique Code for the selected Paper Code.",
            )
            if hasattr(self, "combo_barcode"):
                self.combo_barcode.setFocus()

    def _on_paper_code_selection_changed(self, idx: int):
        """Updates Output Folder, clears Bundle No, and enforces a distinct Unique Code when selected Paper Code changes."""
        curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else 1
        curr_paper_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else 1
        new_ctx = (str(curr_p_id or ""), str(curr_paper_id or ""))
        prev_ctx = getattr(self, "_last_bundle_context", None)
        if prev_ctx is not None and prev_ctx != new_ctx and not getattr(self, "_loading_masters", False):
            if hasattr(self, "txt_live_bundle_no") and not getattr(self, "_live_session_active", False):
                self.txt_live_bundle_no.clear()
            handler = getattr(self, "_handle_unique_code_on_paper_change", None)
            if callable(handler):
                handler(curr_p_id, curr_paper_id, prev_ctx)
        self._last_bundle_context = new_ctx

        new_path = self._compute_default_output_folder(
            project_id=curr_p_id,
            paper_id=curr_paper_id,
            current_text=self._get_configured_output_drive(),
        )
        if hasattr(self, "txt_config_output_folder"):
            self.txt_config_output_folder.setText(new_path)
        if hasattr(self, "txt_batch_output_folder"):
            self.txt_batch_output_folder.setText(new_path)

        # Synchronize Live Screen Paper Code Selector
        if hasattr(self, "combo_live_paper"):
            idx_pap = self.combo_live_paper.findData(curr_paper_id)
            if idx_pap != -1 and self.combo_live_paper.currentIndex() != idx_pap:
                self.combo_live_paper.blockSignals(True)
                self.combo_live_paper.setCurrentIndex(idx_pap)
                self.combo_live_paper.blockSignals(False)

        self._update_live_config_banner()

    def _load_saved_project_configuration(self):
        curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
        if not curr_p_id:
            return

        # 1. Populate Paper Code dropdown strictly from projectpapers for the selected project
        self._load_project_papers_dropdown(curr_p_id)

        cfg = self.db.get_project_configuration(curr_p_id)
        p_name = (cfg.get("ProjectName") if cfg else None) or self.combo_project_select.currentText() or "Project"
        self.lbl_config_subtitle.setText(f"Configure settings for: {p_name}")
        if hasattr(self, "lbl_config_breadcrumb"):
            self.lbl_config_breadcrumb.setText(f"Projects / <b>{p_name}</b> - Configuration")

        if not cfg:
            curr_paper_id = self.combo_paper_code.currentData() or 1
            default_out = self._compute_default_output_folder(project_id=curr_p_id, paper_id=curr_paper_id)
            if hasattr(self, "txt_config_output_folder"):
                self.txt_config_output_folder.setText(default_out)
            if hasattr(self, "txt_batch_output_folder"):
                self.txt_batch_output_folder.setText(default_out)
            return

        # Match Combos
        if cfg.get("TemplateId"):
            idx = self.combo_template.findData(cfg["TemplateId"])
            if idx < 0:
                try:
                    idx = self.combo_template.findData(int(cfg["TemplateId"]))
                except Exception:
                    idx = -1
            if idx >= 0:
                self.combo_template.setCurrentIndex(idx)
        elif self.combo_template.count() > 0:
            self.combo_template.setCurrentIndex(0)
        self._on_template_selection_changed(self.combo_template.currentIndex())

        self._loading_saved_cfg = True
        try:
            pap_val = cfg.get("ProjectPaperId") or cfg.get("PaperId")
            if pap_val:
                idx = self.combo_paper_code.findData(pap_val)
                if idx < 0:
                    try:
                        idx = self.combo_paper_code.findData(int(pap_val))
                    except Exception:
                        idx = -1
                if idx >= 0:
                    self.combo_paper_code.blockSignals(True)
                    self.combo_paper_code.setCurrentIndex(idx)
                    self.combo_paper_code.blockSignals(False)

            resolved_pp = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else pap_val
            if hasattr(self, "_populate_barcode_combo_for_context"):
                self._populate_barcode_combo_for_context(
                    curr_p_id,
                    resolved_pp,
                    preferred_bc_id=cfg.get("BarcodeId") or cfg.get("UniqueCodeId"),
                    context_changed=False,
                )
            elif cfg.get("BarcodeId"):
                idx = self.combo_barcode.findData(cfg["BarcodeId"])
                if idx < 0:
                    try:
                        idx = self.combo_barcode.findData(int(cfg["BarcodeId"]))
                    except Exception:
                        idx = -1
                if idx >= 0:
                    self.combo_barcode.setCurrentIndex(idx)
            self._last_bundle_context = (str(curr_p_id or ""), str((self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else "") or ""))
        finally:
            self._loading_saved_cfg = False

        # Synchronize Live Screen Paper Code Selector
        if hasattr(self, "combo_live_paper"):
            self.combo_live_paper.blockSignals(True)
            self.combo_live_paper.clear()
            for i in range(self.combo_paper_code.count()):
                self.combo_live_paper.addItem(self.combo_paper_code.itemText(i), self.combo_paper_code.itemData(i))
            self.combo_live_paper.setCurrentIndex(self.combo_paper_code.currentIndex())
            self.combo_live_paper.blockSignals(False)

        win = self.window()
        if win and hasattr(win, "_sync_banner_papers"):
            win._sync_banner_papers()
        p = self.parent() if hasattr(self, "parent") else None
        if p and hasattr(p, "_sync_banner_papers"):
            p._sync_banner_papers()

        # Folders
        if cfg.get("input_folder"):
            if hasattr(self, "txt_config_input_folder"):
                self.txt_config_input_folder.setText(str(cfg["input_folder"]))
            if hasattr(self, "txt_batch_input_folder"):
                self.txt_batch_input_folder.setText(str(cfg["input_folder"]))

        curr_paper_id = self.combo_paper_code.currentData() or 1
        configured_drive = self._get_configured_output_drive()
        resolved_out = self._compute_default_output_folder(
            project_id=curr_p_id,
            paper_id=curr_paper_id,
            current_text=configured_drive,
        )

        if hasattr(self, "txt_config_output_folder"):
            self.txt_config_output_folder.setText(str(resolved_out))
        if hasattr(self, "txt_batch_output_folder"):
            self.txt_batch_output_folder.setText(str(resolved_out))

        if not (cfg and cfg.get("TemplateId")):
            if cfg and cfg.get("ocr_validation_mode"):
                self.set_ocr_validation_mode(cfg["ocr_validation_mode"])
            elif cfg and "enable_ocr_validation" in cfg:
                self.set_ocr_validation_mode("on_scan" if cfg["enable_ocr_validation"] else "off")

        # Scan save location (Raw & Processed Scans Workspace)
        settings = QSettings("CZUR", "ScannerController")
        proj_saved_dir = settings.value(f"scan_save_dir_proj_{curr_p_id}", "") or settings.value("scan_save_dir", "")
        if proj_saved_dir and os.path.exists(str(proj_saved_dir)):
            clean_dir = os.path.normpath(str(proj_saved_dir))
            if hasattr(self, "txt_config_scan_save_folder"):
                self.txt_config_scan_save_folder.setText(clean_dir)
                self.txt_config_scan_save_folder.setToolTip(clean_dir)
            if getattr(self, "doc_manager", None):
                self.doc_manager.set_workspace_dir(clean_dir)
        elif getattr(self, "doc_manager", None) and hasattr(self, "txt_config_scan_save_folder"):
            self.txt_config_scan_save_folder.setText(self.doc_manager.workspace_dir)
            self.txt_config_scan_save_folder.setToolTip(self.doc_manager.workspace_dir)

        # Refresh live config banner after configuration load
        self._update_live_config_banner()

    def _filter_table(self, table: QTableWidget, search_text: str):
        """Filters table rows in real-time matching the query string."""
        query = search_text.strip().lower()
        for row in range(table.rowCount()):
            matched = False
            for col in range(table.columnCount()):
                item = table.item(row, col)
                if item and query in item.text().lower():
                    matched = True
                    break
            table.setRowHidden(row, not matched if query else False)

    def _on_page_count_selector_changed(self, idx: int):
        """When user selects the booklet page count (e.g. 32, 24, 16), automatically selects matching template and applies all defaults."""
        if getattr(self, "_is_syncing_page_count", False) or idx < 0:
            return
        target_pages = self.combo_page_count_selector.currentData()
        if not target_pages:
            return

        # Find template with matching total_pages
        best_tpl_idx = -1
        templates = self.db.get_templates()
        for i, t in enumerate(templates):
            if int(t.get("total_pages", 0)) == int(target_pages):
                c_idx = self.combo_template.findData(t["template_id"])
                if c_idx >= 0:
                    best_tpl_idx = c_idx
                    break

        if best_tpl_idx >= 0:
            self._is_syncing_page_count = True
            self.combo_template.setCurrentIndex(best_tpl_idx)
            self._is_syncing_page_count = False
            self._on_template_selection_changed(best_tpl_idx)

    def _apply_template_to_ui(self, tpl: Dict[str, Any]):
        """Applies configuration fields from a template dict to the UI controls."""
        if not tpl:
            return

        tpl_dpi = int(tpl.get("dpi") or 300)
        tpl_qual = int(tpl.get("quality") or 90)
        tpl_bright = int(tpl.get("brightness") or 0)

        if hasattr(self, "combo_config_dpi"):
            idx_dpi = self.combo_config_dpi.findData(tpl_dpi)
            if idx_dpi >= 0:
                self.combo_config_dpi.blockSignals(True)
                self.combo_config_dpi.setCurrentIndex(idx_dpi)
                self.combo_config_dpi.blockSignals(False)

        if hasattr(self, "spin_config_quality"):
            self.spin_config_quality.blockSignals(True)
            self.spin_config_quality.setValue(tpl_qual)
            self.spin_config_quality.blockSignals(False)

        if hasattr(self, "spin_config_brightness"):
            self.spin_config_brightness.blockSignals(True)
            self.spin_config_brightness.setValue(tpl_bright)
            self.spin_config_brightness.blockSignals(False)

        ocr_mode = tpl.get("ocr_validation_mode")
        if not ocr_mode:
            has_pno_raw = tpl.get("has_page_number", 1)
            has_pno = False if (has_pno_raw is False or has_pno_raw == 0 or str(has_pno_raw).strip() == "0") else True
            ocr_mode = "on_scan" if has_pno else "off"

        self._manual_ocr_override = False
        if hasattr(self, "combo_ocr_system"):
            idx_ocr = self.combo_ocr_system.findData(ocr_mode)
            if idx_ocr >= 0:
                self.combo_ocr_system.blockSignals(True)
                self.combo_ocr_system.setCurrentIndex(idx_ocr)
                self.combo_ocr_system.blockSignals(False)

        if hasattr(self, "chk_enable_ocr_val"):
            self.chk_enable_ocr_val.blockSignals(True)
            self.chk_enable_ocr_val.setChecked(ocr_mode != "off")
            self.chk_enable_ocr_val.blockSignals(False)

        pages_per_img = int(tpl.get("pages_per_image", 1) or 1)
        if tpl.get("auto_split_facing") or tpl.get("page_layout") == "facing_spread":
            pages_per_img = 2
        is_facing = (pages_per_img == 2)
        if hasattr(self, "combo_page_layout"):
            idx_layout = self.combo_page_layout.findData("facing_spread" if is_facing else "single")
            if idx_layout >= 0:
                self.combo_page_layout.blockSignals(True)
                self.combo_page_layout.setCurrentIndex(idx_layout)
                self.combo_page_layout.blockSignals(False)
        if hasattr(self, "facing_options_container") and self.facing_options_container.parent() is not None:
            self.facing_options_container.setVisible(is_facing)
        auto_split = bool(tpl.get("auto_split_facing", True) if is_facing else False)
        if hasattr(self, "chk_auto_split_facing"):
            self.chk_auto_split_facing.blockSignals(True)
            self.chk_auto_split_facing.setChecked(auto_split)
            self.chk_auto_split_facing.blockSignals(False)
        first_spread_cover = bool(tpl.get("first_spread_inside_cover", True) if is_facing else False)
        if hasattr(self, "chk_first_spread_cover"):
            self.chk_first_spread_cover.blockSignals(True)
            self.chk_first_spread_cover.setChecked(first_spread_cover)
            self.chk_first_spread_cover.blockSignals(False)

        win = self.window()
        if not win or not hasattr(win, "_on_dpi_changed"):
            p = self.parent()
            while p:
                if hasattr(p, "_on_dpi_changed"):
                    win = p
                    break
                p = p.parent()
        if win and hasattr(win, "_on_dpi_changed"):
            win.scan_dpi = tpl_dpi
            if hasattr(win, "sidebar_combo_dpi"):
                idx_w = win.sidebar_combo_dpi.findData(tpl_dpi)
                if idx_w >= 0:
                    win.sidebar_combo_dpi.blockSignals(True)
                    win.sidebar_combo_dpi.setCurrentIndex(idx_w)
                    win.sidebar_combo_dpi.blockSignals(False)
            if hasattr(win, "sidebar_slider_quality"):
                win.image_quality = tpl_qual
                win.sidebar_slider_quality.blockSignals(True)
                win.sidebar_slider_quality.setValue(tpl_qual)
                win.sidebar_slider_quality.blockSignals(False)
                if hasattr(win, "sidebar_lbl_quality"):
                    win.sidebar_lbl_quality.setText(f"{tpl_qual}%")
            if hasattr(win, "sidebar_slider_brightness"):
                win.image_brightness = tpl_bright
                win.sidebar_slider_brightness.blockSignals(True)
                win.sidebar_slider_brightness.setValue(tpl_bright)
                win.sidebar_slider_brightness.blockSignals(False)
                if hasattr(win, "sidebar_lbl_brightness"):
                    b_txt = f"{tpl_bright:+d}" if tpl_bright != 0 else "0"
                    win.sidebar_lbl_brightness.setText(b_txt)
            if hasattr(win, "camera_view") and win.camera_view:
                win.camera_view.set_brightness_adjustment(tpl_bright)
            if hasattr(win, "doc_manager") and win.doc_manager:
                win.doc_manager.dpi = tpl_dpi
                win.doc_manager.quality = tpl_qual
                win.doc_manager.brightness = tpl_bright

        if hasattr(self, "combo_page_count_selector") and not getattr(self, "_is_syncing_page_count", False):
            self._is_syncing_page_count = True
            tot_p = int(tpl.get("total_pages", 32))
            idx_p = self.combo_page_count_selector.findData(tot_p)
            if idx_p >= 0:
                self.combo_page_count_selector.setCurrentIndex(idx_p)
            self._is_syncing_page_count = False

    def _on_template_selection_changed(self, idx: int):
        """Automatically updates scan parameters (DPI, Quality, Brightness) and default folders from selected template."""
        tpl_id = self.combo_template.currentData()
        if not tpl_id:
            return
        tpl = self.db.get_template_by_id(tpl_id)
        if not tpl:
            return

        tpl_dpi = int(tpl.get("dpi") or 300)
        tpl_qual = int(tpl.get("quality") or 90)
        tpl_bright = int(tpl.get("brightness") or 0)

        self._apply_template_to_ui(tpl)

        # 4. Auto-set default barcode rule if none selected
        if self.combo_barcode.currentIndex() < 0 and self.combo_barcode.count() > 0:
            self.combo_barcode.setCurrentIndex(0)

        # 5. Auto-set default input / output folders if blank
        curr_p_id = self.combo_project_select.currentData() or 1
        curr_paper_id = self.combo_paper_code.currentData() or 1
        if not self.txt_config_output_folder.text().strip():
            self.txt_config_output_folder.setText(self._compute_default_output_folder(curr_p_id, curr_paper_id))
        if not self.txt_config_input_folder.text().strip():
            default_in = os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/")
            self.txt_config_input_folder.setText(default_in)

        # 6. Update status badge
        if hasattr(self, "lbl_auto_config_badge"):
            self.lbl_auto_config_badge.setText(
                f"⚡ Auto-Set: {tpl.get('total_pages', 32)}P | {tpl_dpi} DPI | {tpl_qual}% Qual | {tpl_bright:+d} Bright"
            )

        # 7. Refresh live scan config banner
        self._update_live_config_banner()

    def _on_project_changed(self, idx: int):
        curr_p_id = self.combo_project_select.currentData()
        if curr_p_id is not None:
            try:
                QSettings("CZUR", "ScannerController").setValue("last_project_id", int(curr_p_id))
            except Exception:
                pass

        # Synchronize Live Screen Project Selector
        if hasattr(self, "combo_live_project"):
            idx_p = self.combo_live_project.findData(curr_p_id)
            if idx_p != -1 and self.combo_live_project.currentIndex() != idx_p:
                self.combo_live_project.blockSignals(True)
                self.combo_live_project.setCurrentIndex(idx_p)
                self.combo_live_project.blockSignals(False)

        # Synchronize Web Page Headers (Paper Codes & PDF Audit Records)
        if hasattr(self, "header_papers") and curr_p_id is not None:
            self.header_papers.select_project(curr_p_id, emit=False)
        if hasattr(self, "header_records") and curr_p_id is not None:
            if getattr(self.header_records, "_current_project_id", None) != 0:
                self.header_records.select_project(curr_p_id, emit=False)

        self._load_project_papers_dropdown(curr_p_id)
        self._load_saved_project_configuration()
        self._update_live_config_banner()
        if hasattr(self, "service_papers"):
            self.service_papers._page = 1
            self.service_papers.refresh()
        if hasattr(self, "service_records"):
            self.service_records._page = 1
            self.service_records.refresh()

    def _on_live_project_changed(self, idx: int):
        """Propagates project selection made directly on Live Screen banner to project configuration."""
        if idx < 0 or not hasattr(self, "combo_live_project"):
            return
        self.combo_live_project.setToolTip(f"Active Project: {self.combo_live_project.itemText(idx)}")
        proj_id = self.combo_live_project.itemData(idx)
        if hasattr(self, "combo_project_select"):
            target_idx = self.combo_project_select.findData(proj_id) if proj_id is not None else idx
            if target_idx != -1 and self.combo_project_select.currentIndex() != target_idx:
                self.combo_project_select.setCurrentIndex(target_idx)
                return
        self._load_project_papers_dropdown(proj_id)
        self._load_saved_project_configuration()
        self._update_live_config_banner()

    def _on_live_paper_changed(self, idx: int):
        """Propagates paper code selection made directly on Live Screen banner to project configuration."""
        if idx < 0 or not hasattr(self, "combo_live_paper"):
            return
        self.combo_live_paper.setToolTip(f"Active Paper Code: {self.combo_live_paper.itemText(idx)}")
        paper_id = self.combo_live_paper.itemData(idx)
        if hasattr(self, "combo_paper_code"):
            target_idx = self.combo_paper_code.findData(paper_id) if paper_id is not None else idx
            if target_idx != -1 and self.combo_paper_code.currentIndex() != target_idx:
                self.combo_paper_code.setCurrentIndex(target_idx)
                return
        self._on_paper_code_selection_changed(idx)
        self._update_live_config_banner()

    def _on_page_layout_changed(self, index: int):
        is_facing = (self.combo_page_layout.currentData() == "facing_spread") if hasattr(self, "combo_page_layout") else False
        if hasattr(self, "facing_options_container") and self.facing_options_container.parent() is not None:
            self.facing_options_container.setVisible(is_facing)
        # Synchronize with MainWindow camera scan mode
        win = self.window()
        if not win or not hasattr(win, "combo_scan_mode"):
            p = self.parent()
            while p:
                if hasattr(p, "combo_scan_mode"):
                    win = p
                    break
                p = p.parent()
        if win and hasattr(win, "combo_scan_mode") and is_facing:
            idx_m = win.combo_scan_mode.findData("book")
            if idx_m >= 0 and win.combo_scan_mode.currentIndex() != idx_m:
                win.combo_scan_mode.blockSignals(True)
                win.combo_scan_mode.setCurrentIndex(idx_m)
                win.combo_scan_mode.blockSignals(False)

    def _get_ocr_validation_mode(self) -> str:
        """Returns the active Sequence OCR mode: template setting ('on_scan', 'after_booklet', or 'off') or explicit override."""
        if not getattr(self, "_manual_ocr_override", False):
            tpl_id = self.combo_template.currentData() if hasattr(self, "combo_template") else None
            if tpl_id:
                tpl = self._get_active_template_config()
                if tpl:
                    tpl_mode = tpl.get("ocr_validation_mode")
                    if tpl_mode in ("on_scan", "after_booklet", "off"):
                        return str(tpl_mode)
                    has_pno_raw = tpl.get("has_page_number", 1)
                    has_pno = False if (has_pno_raw is False or has_pno_raw == 0 or str(has_pno_raw).strip() == "0") else True
                    return "on_scan" if has_pno else "off"
        if hasattr(self, "combo_ocr_system"):
            return str(self.combo_ocr_system.currentData() or "on_scan")
        if hasattr(self, "chk_enable_ocr_val") and not self.chk_enable_ocr_val.isChecked():
            return "off"
        return "on_scan"

    def set_ocr_validation_mode(self, mode: str):
        """Sets the active Sequence OCR mode from code, UI, or banner."""
        self._manual_ocr_override = True
        if hasattr(self, "combo_ocr_system"):
            idx = self.combo_ocr_system.findData(mode)
            if idx >= 0 and self.combo_ocr_system.currentIndex() != idx:
                self.combo_ocr_system.blockSignals(True)
                self.combo_ocr_system.setCurrentIndex(idx)
                self.combo_ocr_system.blockSignals(False)
        if hasattr(self, "chk_enable_ocr_val"):
            self.chk_enable_ocr_val.blockSignals(True)
            self.chk_enable_ocr_val.setChecked(mode != "off")
            self.chk_enable_ocr_val.blockSignals(False)
        self._on_ocr_system_changed(mode)

    def _on_ocr_system_dropdown_changed(self, idx: int):
        self._manual_ocr_override = True
        mode = self.combo_ocr_system.currentData() or "on_scan"
        if hasattr(self, "chk_enable_ocr_val"):
            self.chk_enable_ocr_val.blockSignals(True)
            self.chk_enable_ocr_val.setChecked(mode != "off")
            self.chk_enable_ocr_val.blockSignals(False)
        self._on_ocr_system_changed(mode)

    def _on_ocr_system_changed(self, mode: str):
        """Notifies MainWindow and refreshes banners when Sequence OCR mode is updated."""
        win = self.window()
        if not win or not hasattr(win, "_update_ocr_toggle_ui"):
            p = self.parent()
            while p:
                if hasattr(p, "_update_ocr_toggle_ui"):
                    win = p
                    break
                p = p.parent()
        if win and hasattr(win, "_update_ocr_toggle_ui"):
            win._update_ocr_toggle_ui(mode)
        self._update_live_config_banner()

    def _on_ocr_val_toggled(self, is_enabled: bool):
        """Backward-compatibility handler when legacy checkbox is toggled."""
        self._manual_ocr_override = True
        mode = "on_scan" if is_enabled else "off"
        if hasattr(self, "combo_ocr_system"):
            idx = self.combo_ocr_system.findData(mode)
            if idx >= 0 and self.combo_ocr_system.currentIndex() != idx:
                self.combo_ocr_system.blockSignals(True)
                self.combo_ocr_system.setCurrentIndex(idx)
                self.combo_ocr_system.blockSignals(False)
        self._on_ocr_system_changed(mode)

    def _save_project_configuration(self):
        curr_p_id = self.combo_project_select.currentData() or 1
        started_fn = getattr(self.db, "has_project_work_started", None) if hasattr(self, "db") else None
        if callable(started_fn):
            try:
                res = started_fn(curr_p_id)
                if isinstance(res, tuple) and len(res) >= 1 and res[0] is True:
                    reason = str(res[1] or "Work has already started on this project.")
                    QMessageBox.warning(
                        self,
                        "Project Locked",
                        f"Cannot edit configuration for this project:\n\n{reason}\n\n"
                        "Project editing is not allowed once any work has started.",
                    )
                    if hasattr(self, "_load_saved_project_configuration"):
                        self._load_saved_project_configuration()
                    return
            except Exception:
                pass
        tpl_id = self.combo_template.currentData()
        bc_id = self.combo_barcode.currentData()
        proj_paper_id = self.combo_paper_code.currentData()
        in_dir = self.txt_config_input_folder.text().strip()
        out_dir = self.txt_config_output_folder.text().strip()

        if not bc_id:
            QMessageBox.warning(
                self,
                "Unique Code Required",
                "Please select or create a Unique Code rule for this Project and Paper Code.",
            )
            return

        conflict_msg = self._check_unique_code_conflict(curr_p_id, proj_paper_id, bc_id)
        if conflict_msg:
            QMessageBox.warning(self, "Unique Code Conflict", conflict_msg)
            self.combo_barcode.blockSignals(True)
            self.combo_barcode.setCurrentIndex(-1)
            self.combo_barcode.blockSignals(False)
            self._update_live_config_banner()
            return

        if not in_dir or not out_dir:
            QMessageBox.warning(self, "Validation", "Input and Output folders are required.")
            return

        norm_out = self._normalize_output_folder(out_dir) if out_dir else f"OSM/{curr_p_id}/{proj_paper_id}/copies"

        is_facing = (self.combo_page_layout.currentData() == "facing_spread") if hasattr(self, "combo_page_layout") else False
        ocr_mode = self._get_ocr_validation_mode()
        try:
            self.db.save_project_configuration({
                "project_id": curr_p_id,
                "template_id": tpl_id,
                "barcode_id": bc_id,
                "project_paper_id": proj_paper_id,
                "paper_id": proj_paper_id,
                "input_folder": in_dir,
                "output_folder": norm_out,
                "ocr_validation_mode": ocr_mode,
                "enable_ocr_validation": (ocr_mode != "off"),
                "enable_manual_correction": self.chk_enable_manual_correction.isChecked(),
                "pages_per_image": 2 if is_facing else 1,
                "page_layout": "facing_spread" if is_facing else "single",
                "auto_split_facing": self.chk_auto_split_facing.isChecked() if (is_facing and hasattr(self, "chk_auto_split_facing")) else False,
                "first_spread_inside_cover": self.chk_first_spread_cover.isChecked() if (is_facing and hasattr(self, "chk_first_spread_cover")) else False,
            })
        except ValueError as ve:
            QMessageBox.warning(self, "Unique Code Conflict", str(ve))
            return

        if curr_p_id is not None and proj_paper_id is not None and bc_id is not None:
            if not isinstance(getattr(self, "_session_uc_by_project_paper", None), dict):
                self._session_uc_by_project_paper = {}
            self._session_uc_by_project_paper[(str(curr_p_id), str(proj_paper_id))] = bc_id

        # Sync folders and text
        self.txt_config_output_folder.setText(norm_out)
        if hasattr(self, "txt_batch_input_folder"):
            self.txt_batch_input_folder.setText(in_dir)
        if hasattr(self, "txt_batch_output_folder"):
            self.txt_batch_output_folder.setText(norm_out)

        # Sync scan save folder workspace & remember last configured project
        settings = QSettings("CZUR", "ScannerController")
        try:
            settings.setValue("last_project_id", int(curr_p_id))
        except Exception:
            pass
        scan_save_dir = self.txt_config_scan_save_folder.text().strip() if hasattr(self, "txt_config_scan_save_folder") else ""
        if scan_save_dir:
            settings.setValue(f"scan_save_dir_proj_{curr_p_id}", scan_save_dir)
            settings.setValue("scan_save_dir", scan_save_dir)
            if getattr(self, "doc_manager", None):
                self.doc_manager.set_workspace_dir(scan_save_dir)

        QMessageBox.information(self, "Configuration Saved", "Project Configuration saved successfully!")

    def _jump_to_batch_and_run(self):
        # Save current config first
        self._save_project_configuration()
        # Switch to Batch Tab
        self.sub_tabs.setCurrentWidget(self.tab_batch)
        self._run_batch()

    # -------------------------------------------------------------
    # Dialog Openers
    # -------------------------------------------------------------
    def _select_saved_template_or_reload_project(self, saved_id: Any, prefer_select: bool = True):
        """After template creation/edit, keep the saved template active instead of reverting to old defaults."""
        if prefer_select and saved_id and hasattr(self, "combo_template"):
            idx = self.combo_template.findData(int(saved_id))
            if idx >= 0:
                self.combo_template.setCurrentIndex(idx)
                self._on_template_selection_changed(idx)
                self._update_live_config_banner()
                return
        self._load_saved_project_configuration()

    def _open_visual_template_dialog(self, template_data: Optional[Dict[str, Any]] = None):
        prev_selected_id = self.combo_template.currentData() if hasattr(self, "combo_template") else None
        orig_tpl_id = (template_data or {}).get("template_id") if isinstance(template_data, dict) else None
        if template_data is None:
            tpl_id = prev_selected_id
            orig_tpl_id = tpl_id
            template_data = self.db.get_template_by_id(tpl_id) if tpl_id else None
        dlg = VisualTemplateEditorDialog(template_data=template_data, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            saved_id = getattr(dlg, "saved_template_id", None) or (dlg.template_data or {}).get("template_id")
            should_select = bool(saved_id) and (
                orig_tpl_id is None
                or prev_selected_id == orig_tpl_id
                or saved_id != orig_tpl_id
            )
            self._select_saved_template_or_reload_project(saved_id, prefer_select=should_select)

    def _open_new_template_dialog(self):
        dlg = VisualTemplateEditorDialog(template_data=None, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            saved_id = getattr(dlg, "saved_template_id", None) or (dlg.template_data or {}).get("template_id")
            self._select_saved_template_or_reload_project(saved_id, prefer_select=True)

    def _get_checked_template_rows(self) -> List[tuple]:
        """Returns [(template_id, template_name, row_idx), ...] for checked rows in table_templates."""
        selected = []
        if not hasattr(self, "table_templates"):
            return selected
        for r in range(self.table_templates.rowCount()):
            cell_w = self.table_templates.cellWidget(r, 0)
            chk = cell_w.findChild(QCheckBox) if cell_w else None
            if chk and chk.isChecked():
                name_item = self.table_templates.item(r, 1)
                tid = (name_item.data(Qt.ItemDataRole.UserRole) if name_item else None) or chk.property("template_id")
                tname = name_item.text() if name_item else f"Template #{tid}"
                if tid is not None:
                    selected.append((int(tid), tname, r))
        return selected

    def _on_templates_header_clicked(self, col: int):
        """Clicking the checkbox header column toggles selection of all visible template rows."""
        if col != 0 or not hasattr(self, "table_templates"):
            return
        chks = []
        for r in range(self.table_templates.rowCount()):
            cell_w = self.table_templates.cellWidget(r, 0)
            chk = cell_w.findChild(QCheckBox) if cell_w else None
            if chk:
                chks.append(chk)
        if not chks:
            return
        select_all = not all(c.isChecked() for c in chks)
        for c in chks:
            c.setChecked(select_all)

    def _edit_selected_table_template(self):
        checked = self._get_checked_template_rows()
        if not checked:
            curr_row = self.table_templates.currentRow()
            if curr_row >= 0:
                name_item = self.table_templates.item(curr_row, 1)
                tid = name_item.data(Qt.ItemDataRole.UserRole) if name_item else None
                if tid is not None:
                    checked = [(int(tid), name_item.text(), curr_row)]
        if not checked:
            QMessageBox.information(self, "Edit Selected", "Please check one or more template rows first.")
            return

        if len(checked) == 1:
            tpl_id = checked[0][0]
            tpl = self.db.get_template_by_id(tpl_id)
            if tpl:
                self._open_visual_template_dialog(tpl)
            return

        # Bulk edit all checked templates
        templates = []
        for tid, _name, _row in checked:
            tpl = self.db.get_template_by_id(tid)
            if tpl:
                templates.append(tpl)
        if not templates:
            return

        dlg = BulkEditTemplatesDialog(templates, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updates = dlg.get_updates()
            if not updates:
                return
            updated_cnt = 0
            for tpl in templates:
                merged = dict(tpl)
                merged.update(updates)
                if self.db.update_template(int(tpl["template_id"]), merged):
                    updated_cnt += 1
            self._load_masters_data()
            self._load_saved_project_configuration()
            QMessageBox.information(
                self, "Templates Updated",
                f"Updated {updated_cnt} of {len(templates)} selected template(s)."
            )

    def _on_template_table_double_clicked(self, index):
        row = index.row()
        tpl_name_item = self.table_templates.item(row, 1)
        if tpl_name_item:
            tpl_id = tpl_name_item.data(Qt.ItemDataRole.UserRole)
            if tpl_id:
                tpl = self.db.get_template_by_id(int(tpl_id))
                if tpl:
                    self._open_visual_template_dialog(tpl)

    def _confirm_delete_template(self, tpl_id: int, tpl_name: str):
        reply = QMessageBox.question(
            self, "Confirm Delete",
            f"Are you sure you want to delete template '{tpl_name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.db.delete_template(tpl_id)
            self._load_masters_data()
            self._load_saved_project_configuration()
            QMessageBox.information(self, "Deleted", f"Template '{tpl_name}' deleted successfully.")

    def _delete_selected_table_template(self):
        checked = self._get_checked_template_rows()
        if not checked:
            curr_row = self.table_templates.currentRow()
            if curr_row >= 0:
                name_item = self.table_templates.item(curr_row, 1)
                tid = name_item.data(Qt.ItemDataRole.UserRole) if name_item else None
                if tid is not None:
                    checked = [(int(tid), name_item.text(), curr_row)]
        if not checked:
            QMessageBox.information(self, "Delete Template", "Please check one or more template rows first.")
            return
        if len(checked) == 1:
            self._confirm_delete_template(checked[0][0], checked[0][1])
            return
        reply = QMessageBox.question(
            self, "Confirm Bulk Delete",
            f"Are you sure you want to delete {len(checked)} selected templates?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            for tid, _tname, _r in checked:
                self.db.delete_template(tid)
            self._load_masters_data()
            self._load_saved_project_configuration()
            QMessageBox.information(self, "Deleted", f"Deleted {len(checked)} selected template(s).")

    def _open_barcode_editor_dialog(self, barcode_data: Optional[Dict[str, Any]] = None):
        edit_data = barcode_data if isinstance(barcode_data, dict) else None
        init_proj_id = None
        init_paper_id = None
        if not edit_data:
            if hasattr(self, "combo_project_select"):
                init_proj_id = self.combo_project_select.currentData()
            if hasattr(self, "combo_paper_code"):
                init_paper_id = self.combo_paper_code.currentData()
        if edit_data:
            init_proj_id = (
                edit_data.get("ProjectId")
                if edit_data.get("ProjectId") is not None
                else edit_data.get("project_id")
            )
            init_paper_id = (
                edit_data.get("ProjectPaperId")
                if edit_data.get("ProjectPaperId") is not None
                else edit_data.get("project_paper_id")
            )
            if (init_proj_id is None or init_paper_id is None) and edit_data.get("BarcodeId"):
                try:
                    target_bc_id = int(edit_data.get("BarcodeId"))
                    for b_row in self.db.get_barcodes() or []:
                        if b_row.get("BarcodeId") is not None and int(b_row.get("BarcodeId")) == target_bc_id:
                            if init_proj_id is None:
                                init_proj_id = b_row.get("ProjectId")
                            if init_paper_id is None:
                                init_paper_id = b_row.get("ProjectPaperId")
                            break
                except Exception:
                    pass
                if init_proj_id is None or init_paper_id is None:
                    try:
                        cfg = self.db.get_project_configuration()
                        if isinstance(cfg, dict) and cfg.get("UniqueCodeId") == edit_data.get("BarcodeId"):
                            if init_proj_id is None:
                                init_proj_id = cfg.get("ProjectId")
                            if init_paper_id is None:
                                init_paper_id = cfg.get("ProjectPaperId")
                    except Exception:
                        pass
        dlg = BarcodeConfigDialog(
            barcode_data=edit_data,
            parent=self,
            project_id=init_proj_id,
            paper_id=init_paper_id,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            sel_proj_id = getattr(dlg, "selected_project_id", None)
            sel_pp_id = getattr(dlg, "selected_project_paper_id", None)
            if sel_proj_id is not None and hasattr(self, "combo_project_select"):
                p_idx = self.combo_project_select.findData(sel_proj_id)
                if p_idx >= 0:
                    self.combo_project_select.setCurrentIndex(p_idx)
                    self._load_project_papers_dropdown(sel_proj_id)
            if sel_pp_id is not None and hasattr(self, "combo_paper_code"):
                pp_idx = self.combo_paper_code.findData(sel_pp_id)
                if pp_idx >= 0:
                    self.combo_paper_code.setCurrentIndex(pp_idx)
            saved_bc_id = getattr(dlg, "saved_barcode_id", None)
            if saved_bc_id and hasattr(self, "combo_barcode"):
                idx = self.combo_barcode.findData(int(saved_bc_id))
                if idx >= 0:
                    self.combo_barcode.setCurrentIndex(idx)
                    self._update_live_config_banner()
                    return
            self._load_saved_project_configuration()

    def _on_barcode_table_double_clicked(self, index):
        row = index.row()
        sno_item = self.table_barcodes.item(row, 0)
        bc_id = sno_item.data(Qt.ItemDataRole.UserRole) if sno_item else None
        if bc_id:
            for b in self.db.get_barcodes():
                if b["BarcodeId"] == bc_id:
                    self._open_barcode_editor_dialog(b)
                    return

    def _open_new_subject_dialog(self):
        dlg = SubjectDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            self._load_saved_project_configuration()

    def _open_new_paper_code_dialog(self):
        curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else 1
        dlg = PaperCodeDialog(self, project_id=curr_p_id)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            self._load_saved_project_configuration()
            if getattr(dlg, "created_project_paper_id", None):
                idx = self.combo_paper_code.findData(dlg.created_project_paper_id)
                if idx >= 0:
                    self.combo_paper_code.setCurrentIndex(idx)

    def _open_new_project_dialog(self):
        was_on_dashboard = (not hasattr(self, "project_stack")) or (self.project_stack.currentIndex() == 0)
        dlg = ProjectDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            created_id = getattr(dlg, "created_project_id", None)

            # Clear search filter so newly created project is visible immediately
            if hasattr(self, "txt_search_projects") and self.txt_search_projects.text():
                self.txt_search_projects.clear()
            elif hasattr(self, "service_projects") and getattr(self.service_projects, "_search_query", ""):
                self.service_projects.set_search("")

            self._load_masters_data(highlight_project_id=created_id)

            if was_on_dashboard:
                # Keep user on the Project Dashboard Overview and immediately show the project
                if hasattr(self, "project_stack"):
                    self.project_stack.setCurrentIndex(0)
            else:
                # If created from within project configuration form, load its configuration
                if created_id:
                    self.open_project_configuration(created_id)
                else:
                    self._load_saved_project_configuration()

    def _open_edit_project_dialog(self, project_data: Dict[str, Any]):
        """Opens ProjectDialog pre-populated with project details for editing (unless work has started)."""
        p_id = project_data.get("ProjectId") if isinstance(project_data, dict) else None
        if p_id and hasattr(self, "db"):
            started_fn = getattr(self.db, "has_project_work_started", None)
            if callable(started_fn):
                try:
                    res = started_fn(p_id)
                    if isinstance(res, tuple) and len(res) >= 1 and res[0] is True:
                        proj_name = str(project_data.get("ProjectName") or f"Project #{p_id}")
                        reason = str(res[1] or "Work has already started on this project.")
                        QMessageBox.warning(
                            self,
                            "Project Locked",
                            f"Cannot edit project '{proj_name}':\n\n{reason}\n\n"
                            "Project editing is not allowed once any work has started.",
                        )
                        return
                except Exception:
                    pass
        dlg = ProjectDialog(project_data=project_data, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            p_id = project_data.get("ProjectId") if project_data else None
            self._load_masters_data(highlight_project_id=p_id)

    def _browse_folder(self, target_line_edit: QLineEdit):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", target_line_edit.text())
        if folder:
            norm_folder = folder.replace("\\", "/")
            if target_line_edit in (getattr(self, "txt_config_output_folder", None), getattr(self, "txt_batch_output_folder", None)):
                curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else 1
                curr_paper_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else 1
                final_folder = self._compute_default_output_folder(project_id=curr_p_id, paper_id=curr_paper_id, current_text=norm_folder)
                target_line_edit.setText(final_folder)
                if hasattr(self, "txt_config_output_folder") and target_line_edit != self.txt_config_output_folder:
                    self.txt_config_output_folder.setText(final_folder)
                if hasattr(self, "txt_batch_output_folder") and target_line_edit != self.txt_batch_output_folder:
                    self.txt_batch_output_folder.setText(final_folder)
            else:
                target_line_edit.setText(norm_folder)

    def _change_scan_save_folder(self):
        curr = self.txt_config_scan_save_folder.text().strip() if hasattr(self, "txt_config_scan_save_folder") else (self.doc_manager.workspace_dir if getattr(self, "doc_manager", None) else "")
        new_dir = QFileDialog.getExistingDirectory(self, "Select Folder to Save Scanned Images", curr)
        if new_dir:
            norm_dir = os.path.normpath(new_dir)
            if hasattr(self, "txt_config_scan_save_folder"):
                self.txt_config_scan_save_folder.setText(norm_dir)
                self.txt_config_scan_save_folder.setToolTip(norm_dir)
            if getattr(self, "doc_manager", None):
                self.doc_manager.set_workspace_dir(norm_dir)
            curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
            settings = QSettings("CZUR", "ScannerController")
            if curr_p_id:
                settings.setValue(f"scan_save_dir_proj_{curr_p_id}", norm_dir)
            settings.setValue("scan_save_dir", norm_dir)
            QMessageBox.information(self, "Save Location Updated", f"Scanned images will now be saved in:\n{norm_dir}")

    def _open_scan_save_folder(self):
        folder = self.txt_config_scan_save_folder.text().strip() if hasattr(self, "txt_config_scan_save_folder") else (self.doc_manager.workspace_dir if getattr(self, "doc_manager", None) else "")
        if folder and os.path.exists(folder):
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.call(["open", folder])
            else:
                subprocess.call(["xdg-open", folder])
        else:
            QMessageBox.warning(self, "Folder Not Found", f"Directory does not exist on disk:\n{folder}")

    def _get_active_template_config(self) -> Dict[str, Any]:
        tpl_id = self.combo_template.currentData() if hasattr(self, "combo_template") else None
        tpl = self.db.get_template_by_id(tpl_id) if tpl_id else None
        if not tpl:
            tpl = {
                "template_name": "Standard 32-Page Booklet",
                "total_pages": 32,
                "skip_pages": 1,
                "page_no_position": "1850,150,300,150",
                "barcode_dimensions": "1200,100,600,200",
                "page_dimension": "A4",
                "has_barcode": True,
                "has_page_number": True,
                "blur_area": "FULL",
                "blur_pages_count": 1
            }

        # Augment with current live UI overrides
        if hasattr(self, "combo_page_layout"):
            is_two = (self.combo_page_layout.currentData() == "facing_spread")
            tpl["pages_per_image"] = 2 if is_two else 1
            tpl["page_layout"] = "facing_spread" if is_two else "single"
            tpl["auto_split_facing"] = self.chk_auto_split_facing.isChecked() if (is_two and hasattr(self, "chk_auto_split_facing")) else False
            tpl["first_spread_inside_cover"] = self.chk_first_spread_cover.isChecked() if (is_two and hasattr(self, "chk_first_spread_cover")) else False

        return tpl


    def _get_active_barcode_config(self) -> Dict[str, Any]:
        bc_id = self.combo_barcode.currentData()
        if bc_id:
            for b in self.db.get_barcodes():
                if b["BarcodeId"] == bc_id:
                    return b
        return {
            "BarcodeText": "PAPER_BUNDLE_SERIAL_STD",
            "BarcodeType": "Code 128",
            "Prefix": "",
            "Position": "TOP_RIGHT",
            "CustomFormat": "{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}",
            "IncludePaperCode": 1,
            "IncludeBundleNo": 1,
            "SerialStart": 1,
            "SerialDigits": 3,
            "Separator": "-"
        }

    # -------------------------------------------------------------
    # Direct PDF Generation Pipeline (Requirement 4)
    # -------------------------------------------------------------
    def _generate_pdf_direct(self):
        """
        Creates multi-page PDF from the selected Input Folder using current Dashboard selections,
        applies template crop, confidential blur mask, sequence validation, barcode stamping,
        and saves in designated Output Folder.
        Displays modern loader dialog and inline progress loader while processing.
        """
        in_dir = self.txt_config_input_folder.text().strip()
        out_dir = self._effective_output_base()
        proj_id = str(self.combo_project_select.currentData() or "1")
        proj_name = self.combo_project_select.currentText() or proj_id

        if not os.path.exists(in_dir):
            QMessageBox.critical(self, "Error", f"Input directory does not exist:\n{in_dir}")
            return

        tpl = self._get_active_template_config()
        if not tpl:
            QMessageBox.critical(self, "Template Configuration Error", "No template selected. Please select or configure a booklet template.")
            return

        is_tpl_valid, tpl_err = PDFGenerator.validate_template_configuration(tpl, strict_page_count=False)
        if not is_tpl_valid:
            QMessageBox.critical(self, "Template Configuration Error", f"Cannot create PDF: Template requirements are not met.\n\n{tpl_err}")
            return

        bc_cfg = self._get_active_barcode_config()
        val_pages = self.chk_enable_ocr_val.isChecked()
        pfx = bc_cfg.get("Prefix", "EXAM2026")
        paper_id = self.combo_paper_code.currentData() if hasattr(self, 'combo_paper_code') else None

        if not self._ensure_bundle_number_before_scan(action_label="Create PDF"):
            return

        # Check if input directory is a single booklet or batch container
        booklets = FileLoader.scan_batch_directory(in_dir)
        if not booklets:
            # Check if direct image files exist inside in_dir itself
            imgs = FileLoader.get_booklet_images(in_dir)
            if imgs:
                booklets = [{"booklet_name": os.path.basename(os.path.normpath(in_dir)), "folder_path": in_dir, "images": imgs}]

        if not booklets:
            QMessageBox.warning(self, "No Images Found", f"No valid scans (.jpg, .png, .tif) found in:\n{in_dir}")
            return

        # -------------------------------------------------------------
        # Show Loader & Disable Actions
        # -------------------------------------------------------------
        self.btn_gen_pdf_direct.setEnabled(False)
        self.btn_gen_pdf_direct.setText("⏳ Generating PDF... Please wait")
        self.btn_save_config.setEnabled(False)
        if hasattr(self, "btn_batch_mode"):
            self.btn_batch_mode.setEnabled(False)

        total_b = len(booklets)
        self.direct_pdf_loader.setVisible(True)
        self.progress_direct_pdf.setRange(0, total_b if total_b > 1 else 0)
        self.progress_direct_pdf.setValue(0)
        self.lbl_direct_pdf_status.setText(f"⏳ <b>Creating PDF Document...</b> Processing {total_b} booklet(s). Please wait.")

        # Show Modern Loader Dialog
        self._pdf_loader_dialog = PDFProcessingLoaderDialog(self, title="Creating PDF Document")
        self._pdf_loader_dialog.set_status(f"Compiling PDF for {total_b} booklet(s)... Please wait.", 0, total_b)
        self._pdf_loader_dialog.show()

        # Read tuning parameters
        cfg_dpi = int(self.combo_config_dpi.currentData() or 300) if hasattr(self, 'combo_config_dpi') else 300
        cfg_quality = int(self.spin_config_quality.value()) if hasattr(self, 'spin_config_quality') else 90
        cfg_brightness = int(self.spin_config_brightness.value()) if hasattr(self, 'spin_config_brightness') else 0

        # Launch Worker Thread
        self._direct_pdf_worker = DirectPDFWorker(
            booklets=booklets,
            output_folder=out_dir,
            project_name=proj_name,
            barcode_prefix=pfx,
            template_config=tpl,
            barcode_config=bc_cfg,
            validate_pages=val_pages,
            project_id=proj_id,
            paper_id=paper_id,
            dpi=cfg_dpi,
            quality=cfg_quality,
            brightness=cfg_brightness,
            bundle_no=self._get_active_bundle_no(),
            user_id=self._get_active_user_id(),
            parent=self
        )
        self._direct_pdf_worker.progress.connect(self._on_direct_pdf_progress)
        self._direct_pdf_worker.finished.connect(self._on_direct_pdf_finished)
        self._direct_pdf_worker.failed.connect(self._on_direct_pdf_error)
        self._direct_pdf_worker.start()

    def _on_direct_pdf_progress(self, current: int, total: int, msg: str):
        if hasattr(self, "_pdf_loader_dialog") and self._pdf_loader_dialog:
            self._pdf_loader_dialog.set_status(msg, current + 1, total)
        first_line = msg.splitlines()[0] if msg else "Processing booklet..."
        self.lbl_direct_pdf_status.setText(f"⏳ <b>Creating PDF...</b> {first_line}")
        if total > 1:
            self.progress_direct_pdf.setValue(current + 1)

    def _reset_direct_pdf_ui(self):
        if hasattr(self, "_pdf_loader_dialog") and self._pdf_loader_dialog:
            self._pdf_loader_dialog.accept()
            self._pdf_loader_dialog = None
        self.direct_pdf_loader.setVisible(False)
        self.btn_gen_pdf_direct.setEnabled(True)
        self.btn_gen_pdf_direct.setText("🚀 [4] Create PDF && Save in Output Folder")
        self.btn_save_config.setEnabled(True)
        if hasattr(self, "btn_batch_mode"):
            self.btn_batch_mode.setEnabled(True)

    def _on_direct_pdf_finished(self, success_count: int, error_messages: list, target_out: str, tpl: dict):
        self._reset_direct_pdf_ui()
        self._refresh_records()

        bc_cfg = self._get_active_barcode_config()
        if success_count > 0 and len(error_messages) == 0:
            QMessageBox.information(
                self,
                "PDF Generation Success",
                f"[OK] Successfully created {success_count} PDF(s) in:\n{target_out}\n\n"
                f"• Template: {tpl.get('template_name')}\n"
                f"• Barcode Incorporated: {bc_cfg.get('BarcodeType')} ({bc_cfg.get('Position')})\n"
                f"• Database Audit Records Logged: Yes"
            )
        elif success_count > 0:
            QMessageBox.warning(
                self,
                "Partial Success",
                f"Generated {success_count} PDF(s).\n\nIssues encountered:\n" + "\n".join(error_messages)
            )
        else:
            QMessageBox.critical(
                self,
                "Generation Failed",
                "Failed to generate PDF:\n\n" + "\n".join(error_messages)
            )

    def _on_direct_pdf_error(self, err_msg: str):
        self._reset_direct_pdf_ui()
        QMessageBox.critical(self, "PDF Generation Error", f"An error occurred while creating PDF:\n\n{err_msg}")

    # -------------------------------------------------------------
    # Batch Processing Actions
    # -------------------------------------------------------------
    def _run_batch(self):
        in_dir = self.txt_batch_input_folder.text().strip()
        out_dir = self.txt_batch_output_folder.text().strip()
        proj_id = str(self.combo_project_select.currentData() or "1")
        proj_name = self.combo_project_select.currentText() or proj_id
        
        tpl = self._get_active_template_config()
        if not tpl:
            QMessageBox.critical(self, "Template Configuration Error", "No template selected. Please select or configure a booklet template.")
            return

        is_tpl_valid, tpl_err = PDFGenerator.validate_template_configuration(tpl, strict_page_count=False)
        if not is_tpl_valid:
            QMessageBox.critical(self, "Template Configuration Error", f"Cannot run batch: Template requirements are not met.\n\n{tpl_err}")
            return

        bc_cfg = self._get_active_barcode_config()
        pfx = bc_cfg.get("Prefix", "EXAM2026")
        val_pages = self.chk_enable_ocr_val.isChecked()
        paper_id = str(self.combo_paper_code.currentData() or "1") if hasattr(self, 'combo_paper_code') else "1"

        if not os.path.exists(in_dir):
            QMessageBox.critical(self, "Error", f"Input directory does not exist:\n{in_dir}")
            return

        if not self._ensure_bundle_number_before_scan(action_label="Start Batch Processing"):
            return

        self.table_batch.setRowCount(0)
        self.progress_batch.setValue(0)
        self.btn_start_batch.setEnabled(False)

        # Read tuning parameters
        cfg_dpi = int(self.combo_config_dpi.currentData() or 300) if hasattr(self, 'combo_config_dpi') else 300
        cfg_quality = int(self.spin_config_quality.value()) if hasattr(self, 'spin_config_quality') else 90
        cfg_brightness = int(self.spin_config_brightness.value()) if hasattr(self, 'spin_config_brightness') else 0

        self.batch_worker = BatchWorker(
            input_folder=in_dir,
            output_folder=out_dir,
            project_name=proj_name,
            barcode_prefix=pfx,
            template_config=tpl,
            barcode_config=bc_cfg,
            validate_pages=val_pages,
            project_id=proj_id,
            paper_id=paper_id,
            dpi=cfg_dpi,
            quality=cfg_quality,
            brightness=cfg_brightness,
            bundle_no=self._get_active_bundle_no(),
            user_id=self._get_active_user_id()
        )
        self.batch_worker.progress.connect(self._on_batch_progress)
        self.batch_worker.booklet_finished.connect(self._on_booklet_finished)
        self.batch_worker.finished_all.connect(self._on_batch_complete)
        self.batch_worker.start()

    def _on_batch_progress(self, current: int, total: int, msg: str):
        pct = int((current / total) * 100) if total > 0 else 0
        self.progress_batch.setValue(pct)
        self.progress_batch.setFormat(f"{msg} ({pct}%)")

    def _on_booklet_finished(self, data: dict):
        row = self.table_batch.rowCount()
        self.table_batch.insertRow(row)

        self.table_batch.setItem(row, 0, QTableWidgetItem(data["booklet_name"]))
        status = "[OK] VALID" if data["success"] else "[FAIL] FAILED"
        st_item = QTableWidgetItem(status)
        st_item.setForeground(QColor("#22c55e") if data["success"] else QColor("#ef4444"))
        self.table_batch.setItem(row, 1, st_item)

        pdf_rep = data.get("pdf_report", {})
        self.table_batch.setItem(row, 2, QTableWidgetItem(str(pdf_rep.get("total_pages", "-"))))
        self.table_batch.setItem(row, 3, QTableWidgetItem(pdf_rep.get("generated_barcode", "-")))
        self.table_batch.setItem(row, 4, QTableWidgetItem(pdf_rep.get("inbuilt_barcode") or "-"))
        self.table_batch.setItem(row, 5, QTableWidgetItem(pdf_rep.get("pdf_location", data.get("message", "-"))))

    def _on_batch_complete(self, valid: int, failed: int):
        self.btn_start_batch.setEnabled(True)
        self.progress_batch.setValue(100)
        self.progress_batch.setFormat("Batch processing finished.")
        self._refresh_records()
        QMessageBox.information(
            self,
            "Batch Complete",
            f"Batch processing completed!\n\n[OK] Successful Booklets: {valid}\n[FAIL] Quarantined / Failed: {failed}"
        )

    # -------------------------------------------------------------
    # Hot Folder Automation Watcher
    # -------------------------------------------------------------
    def _toggle_watcher(self):
        if self.watcher and self.watcher.is_alive():
            self.watcher.stop()
            self.watcher = None
            self.btn_toggle_watcher.setText("Start Automated Hot-Folder Watcher")
            self.btn_toggle_watcher.setIcon(get_svg_icon(SVG_REFRESH, "#ffffff", 14))
            self.btn_toggle_watcher.setStyleSheet("""
                QPushButton {
                    background-color: #0f766e;
                    color: #ffffff;
                    border: none;
                    border-radius: 6px;
                    padding: 5px 14px;
                    font-size: 11.5px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #0d655e;
                }
                QPushButton:pressed {
                    background-color: #065f46;
                }
            """)
            QMessageBox.information(self, "Watcher", "Hot-folder watcher stopped.")
        else:
            in_dir = self.txt_batch_input_folder.text().strip()
            out_dir = self.txt_batch_output_folder.text().strip()
            proj_id = str(self.combo_project_select.currentData() or "1")
            paper_id = str(self.combo_paper_code.currentData() or "1") if hasattr(self, 'combo_paper_code') else "1"
            bc_cfg = self._get_active_barcode_config()
            pfx = bc_cfg.get("Prefix", "EXAM2026")
            tpl = self._get_active_template_config()

            if not os.path.exists(in_dir):
                QMessageBox.critical(self, "Error", f"Input directory does not exist:\n{in_dir}")
                return

            self.watcher = HotFolderWatcher(
                input_folder=in_dir,
                output_folder=out_dir,
                project_name=proj_id,
                project_id=proj_id,
                paper_id=paper_id,
                barcode_prefix=pfx,
                template_config=tpl,
                poll_interval=3.0
            )
            self.watcher.start()
            self.btn_toggle_watcher.setText("Stop Automated Hot-Folder Watcher")
            self.btn_toggle_watcher.setIcon(get_svg_icon(SVG_ALERT_TRIANGLE, "#ffffff", 14))
            self.btn_toggle_watcher.setStyleSheet("""
                QPushButton {
                    background-color: #ef4444;
                    color: #ffffff;
                    border: none;
                    border-radius: 6px;
                    padding: 5px 14px;
                    font-size: 11.5px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #dc2626;
                }
            """)
            QMessageBox.information(self, "Watcher Active", f"Hot-folder watcher is now actively monitoring:\n{in_dir}")

    # -------------------------------------------------------------
    # Live Booklet Assistant
    # -------------------------------------------------------------

    def _update_live_config_banner(self):
        """
        Refreshes the configuration status banner in the Live Scan tab.
        Called whenever the user changes project/template/barcode selections.
        Shows green/ready state when all required fields are configured.
        """
        proj_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
        proj_name = self.combo_project_select.currentText() if hasattr(self, "combo_project_select") else ""
        tpl_id = self.combo_template.currentData() if hasattr(self, "combo_template") else None
        bc_id = self.combo_barcode.currentData() if hasattr(self, "combo_barcode") else None
        paper_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
        out_dir = self.txt_config_output_folder.text().strip() if hasattr(self, "txt_config_output_folder") else ""

        if not hasattr(self, "lbl_cfg_dot"):
            return

        is_configured = bool(proj_id and tpl_id and bc_id and out_dir)
        session_active = getattr(self, "_live_session_active", False)

        if session_active:
            # Session is running — lock banner and hide project & paper dropdowns since selection is locked
            if hasattr(self, "lbl_live_proj"):
                self.lbl_live_proj.setVisible(False)
            if hasattr(self, "combo_live_project"):
                self.combo_live_project.setEnabled(False)
                self.combo_live_project.setVisible(False)
            if hasattr(self, "lbl_live_paper"):
                self.lbl_live_paper.setVisible(False)
            if hasattr(self, "combo_live_paper"):
                self.combo_live_paper.setEnabled(False)
                self.combo_live_paper.setVisible(False)

            self.lbl_cfg_dot.setPixmap(get_svg_icon(SVG_CIRCLE_DOT, "#0f766e", 16).pixmap(16, 16))
            self.live_config_banner.setStyleSheet("""
                QFrame#liveConfigBanner {
                    background-color: #ffffff;
                    border: 1px solid #e2e8e6;
                    border-radius: 10px;
                }
            """)
            pages_scanned = len(self.live_booklet_images)
            tpl = self._get_active_template_config()
            total_exp = int(tpl.get("total_pages", 32))
            tpl_text = self.combo_template.currentText() if hasattr(self, "combo_template") else ""
            bundle_val = self._get_active_bundle_no()
            self.lbl_cfg_status_title.setText(f"Scanning Session Active — {pages_scanned} / {total_exp} pages scanned")
            parts = []
            if bundle_val:
                parts.append(f"Bundle: {bundle_val}")
            if tpl_text:
                parts.append(f"Template: {tpl_text}")
            if out_dir:
                parts.append(f"Output: {out_dir}")
            self.lbl_cfg_status_detail.setText("  |  ".join(parts) if parts else f"Session running ({pages_scanned} scanned)")
            self.btn_start_scan_session.setVisible(False)
            self.btn_stop_scan_session.setVisible(True)
            self.btn_live_configure.setEnabled(False)
        elif is_configured:
            # Session is idle — show dropdowns so user can select project & paper
            if hasattr(self, "lbl_live_proj"):
                self.lbl_live_proj.setVisible(True)
            if hasattr(self, "combo_live_project"):
                self.combo_live_project.setVisible(True)
                self.combo_live_project.setEnabled(True)
            if hasattr(self, "lbl_live_paper"):
                self.lbl_live_paper.setVisible(True)
            if hasattr(self, "combo_live_paper"):
                self.combo_live_paper.setVisible(True)
                self.combo_live_paper.setEnabled(True)

            self.lbl_cfg_dot.setPixmap(get_svg_icon(SVG_CIRCLE_DOT, "#0f766e", 16).pixmap(16, 16))
            self.live_config_banner.setStyleSheet("""
                QFrame#liveConfigBanner {
                    background-color: #ffffff;
                    border: 1px solid #e2e8e6;
                    border-radius: 10px;
                }
            """)
            tpl_text = self.combo_template.currentText() if hasattr(self, "combo_template") else ""
            bundle_val = self._get_active_bundle_no()
            self.lbl_cfg_status_title.setText("Step 1: Project Configured — Ready to Scan")
            parts = []
            if bundle_val:
                parts.append(f"Bundle: {bundle_val}")
            if tpl_text:
                parts.append(f"Template: {tpl_text}")
            if out_dir:
                parts.append(f"Output: {out_dir}")
            self.lbl_cfg_status_detail.setText("  |  ".join(parts) if parts else "Ready for booklet scanning session.")
            self.btn_start_scan_session.setEnabled(True)
            self.btn_start_scan_session.setVisible(True)
            self.btn_stop_scan_session.setVisible(False)
            self.btn_live_configure.setEnabled(True)
        else:
            # Session is not configured — show dropdowns so user can select project & paper
            if hasattr(self, "lbl_live_proj"):
                self.lbl_live_proj.setVisible(True)
            if hasattr(self, "combo_live_project"):
                self.combo_live_project.setVisible(True)
                self.combo_live_project.setEnabled(True)
            if hasattr(self, "lbl_live_paper"):
                self.lbl_live_paper.setVisible(True)
            if hasattr(self, "combo_live_paper"):
                self.combo_live_paper.setVisible(True)
                self.combo_live_paper.setEnabled(True)

            self.lbl_cfg_dot.setPixmap(get_svg_icon(SVG_CIRCLE_DOT, "#ef4444", 16).pixmap(16, 16))
            self.live_config_banner.setStyleSheet("""
                QFrame#liveConfigBanner {
                    background-color: #ffffff;
                    border: 1px solid #e2e8e6;
                    border-radius: 10px;
                }
            """)
            missing = []
            if not proj_id:
                missing.append("Project")
            if not tpl_id:
                missing.append("Template")
            if not bc_id:
                missing.append("Barcode Rule")
            if not out_dir:
                missing.append("Output Folder")
            self.lbl_cfg_status_title.setText("Step 1: Configure Project Before Scanning")
            self.lbl_cfg_status_detail.setText(
                f"[!] Missing: {', '.join(missing)}. Click 'Configure Project' to set up."
            )
            self.btn_start_scan_session.setEnabled(False)
            self.btn_start_scan_session.setVisible(True)
            self.btn_stop_scan_session.setVisible(False)
            self.btn_live_configure.setEnabled(True)

        p = self.parent() if hasattr(self, "parent") else None
        if p and hasattr(p, "_sync_banner_papers"):
            p._sync_banner_papers()

    def _on_start_scanning_from_config(self):
        """Saves current configuration, verifies it, and initiates on-the-go scanning session."""
        self._save_project_configuration()
        if not self._check_scan_configuration():
            return
        self._start_live_scan_session()

    def validate_active_configuration(self) -> Tuple[bool, str]:
        """
        Validates all required project configuration fields without popup side-effects.
        Returns (is_valid, error_message).
        """
        proj_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
        if not proj_id:
            return False, "No project selected. Please configure a project first."

        tpl_id = self.combo_template.currentData() if hasattr(self, "combo_template") else None
        if not tpl_id:
            return False, "No visual template selected. Please select a booklet template."

        tpl = self._get_active_template_config()
        if not tpl:
            return False, "Unable to load active template configuration."

        is_valid, err_msg = PDFGenerator.validate_template_configuration(tpl, strict_page_count=False)
        if not is_valid:
            return False, f"Template configuration issue: {err_msg}"

        bc_id = self.combo_barcode.currentData() if hasattr(self, "combo_barcode") else None
        if not bc_id:
            return False, "No unique code rule selected. Please select or create a unique code rule for this Project and Paper Code."

        curr_pp_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
        conflict_fn = getattr(self, "_check_unique_code_conflict", None)
        if callable(conflict_fn):
            conflict_msg = conflict_fn(proj_id, curr_pp_id, bc_id)
            if conflict_msg:
                return False, conflict_msg

        out_dir = self.txt_config_output_folder.text().strip() if hasattr(self, "txt_config_output_folder") else ""
        if not out_dir:
            return False, "No output folder configured. Please specify an output folder."

        return True, ""

    def _check_scan_configuration(self) -> bool:
        """
        Validates all required project configuration fields before allowing
        a live scan session to begin. Returns True if all fields are valid.
        Navigates user to config tab and shows a detailed warning if not.
        """
        is_valid, err_msg = self.validate_active_configuration()
        if not is_valid:
            QMessageBox.warning(
                self, "Configuration Required",
                f"Project Configuration Required:\n\n{err_msg}\n\nPlease configure project settings before scanning."
            )
            self._nav_to_project_dashboard()
            return False
        return True

    def _validate_bundle_number(self, bundle_val: str) -> Optional[str]:
        """Checks that bundle_val is generated for the selected Project & Paper Code and still has remaining copy capacity."""
        clean_b = str(bundle_val or "").strip()
        if not clean_b or not hasattr(self, "db"):
            return None
        proj_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
        pp_id_raw = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
        if proj_id is None or pp_id_raw is None:
            return None
        clean_pc = self._get_active_paper_code() if hasattr(self, "_get_active_paper_code") else ""
        try:
            scan_fn = getattr(self.db, "validate_bundle_for_scanning", None)
            if callable(scan_fn):
                res = scan_fn(clean_b, proj_id, pp_id_raw, paper_code=clean_pc)
                if isinstance(res, tuple) and len(res) >= 1:
                    err = res[0]
                    if isinstance(err, str) and err.strip():
                        return err.strip()
                    return None
                if isinstance(res, str) and res.strip():
                    return res.strip()

            validator_fn = getattr(self.db, "validate_bundle_number_for_project_paper", None)
            if callable(validator_fn):
                res = validator_fn(clean_b, proj_id, pp_id_raw)
                if isinstance(res, str) and res.strip():
                    return res.strip()
        except Exception as e:
            logger.debug(f"Bundle validation check note: {e}")
        return None

    def _ensure_bundle_number_before_scan(
        self,
        action_label: str = "Start Scanning",
        always_prompt: bool = False,
    ) -> Optional[str]:
        """
        Enforces a compulsory non-empty Bundle Number before scanning or PDF generation starts.
        When always_prompt=True (default when starting a scan session), prompts the operator
        every time so a fresh/confirmed Bundle Number is recorded for the session.
        """
        existing_bundle = self._get_active_bundle_no()
        conflict_err = self._validate_bundle_number(existing_bundle) if existing_bundle else None

        if getattr(self, "_suppress_dialogs", False):
            if existing_bundle and not conflict_err:
                return existing_bundle
            if hasattr(self, "txt_live_bundle_no"):
                self.txt_live_bundle_no.setFocus()
            return None

        if not always_prompt and existing_bundle and not conflict_err:
            return existing_bundle

        proj_name = self.combo_project_select.currentText() if hasattr(self, "combo_project_select") else ""
        paper_name = self.combo_paper_code.currentText() if hasattr(self, "combo_paper_code") else ""
        ctx_parts = [
            p for p in (
                f"Project: {proj_name}" if proj_name else "",
                f"Paper: {paper_name}" if paper_name else "",
                f"Previous Bundle: {existing_bundle}" if existing_bundle else "",
            )
            if p
        ]
        dlg = BundleNumberPromptDialog(
            initial_bundle=existing_bundle if (not always_prompt and conflict_err) else "",
            context_text=" | ".join(ctx_parts),
            confirm_text=action_label,
            parent=self.window() or self,
            validator=self._validate_bundle_number,
        )
        if not always_prompt and conflict_err:
            dlg.lbl_error.setText(conflict_err)
            dlg.lbl_error.setVisible(True)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.bundle_no:
            entered = dlg.bundle_no
            if hasattr(self, "txt_live_bundle_no"):
                self.txt_live_bundle_no.setText(entered)
            return entered

        if hasattr(self, "txt_live_bundle_no"):
            self.txt_live_bundle_no.setFocus()
        return None

    def _start_live_scan_session(self):
        """
        Validates configuration, asks for a compulsory Bundle Number every time scanning starts,
        and initialises a live scan session.
        """
        if not self._check_scan_configuration():
            return

        bundle_no = self._ensure_bundle_number_before_scan(
            action_label="Start Scanning",
            always_prompt=True,
        )
        if not bundle_no:
            return

        # Determine output PDF path for this session
        out_dir = self._effective_output_base()
        proj_id = str(self.combo_project_select.currentData() or "1")
        proj_name = self.combo_project_select.currentText() or proj_id
        paper_id_raw = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
        paper_id = str(paper_id_raw or "1")
        p_paper_id = self.db._resolve_project_paper_id(paper_id, project_id=proj_id) if hasattr(self.db, "_resolve_project_paper_id") else paper_id
        bc_cfg = self._get_active_barcode_config()
        pfx = bc_cfg.get("Prefix", "EXAM2026")

        import datetime
        session_ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        session_filename = f"{pfx}_LIVE_{session_ts}.pdf"

        proj_dir = self._resolve_pdf_output_dir(out_dir, proj_id, p_paper_id)

        try:
            os.makedirs(proj_dir, exist_ok=True)
        except Exception as e:
            QMessageBox.critical(
                self, "Output Directory Error",
                f"Cannot create output directory:\n{proj_dir}\n\nError: {e}"
            )
            return

        # Initialise session state
        self._live_session_active = True
        self._live_session_pdf_dir = proj_dir
        self._live_session_pdf_filename = session_filename
        self._live_session_pdf_path = os.path.join(proj_dir, session_filename).replace("\\", "/")
        self._live_session_pdf_images: list = []

        # Reset scanning state
        self.live_booklet_images.clear()
        self._first_page_validated = False  # Track whether first page has been validated for this booklet
        self.live_candidate_barcode = None
        if hasattr(self, "_pending_correction_queue"):
            self._pending_correction_queue.clear()
        self._live_dup_fingerprints = {}
        self._live_path_meta = {}
        self._pending_live_batches = {}
        self._live_spread_groups = {}
        win = self.window()
        if win and hasattr(win, "_pending_rescan_insert_idx"):
            win._pending_rescan_insert_idx = None
            win._pending_rescan_page_num = None
        self._booklet_batch_verified = False
        self.live_detected_pages = []
        self.live_sequence_errors = []
        self._live_page_data = {}
        self.table_live_pages.setRowCount(0)

        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        self.lbl_live_counter.setText(f"<b>Progress:</b> 0 / {total_exp} Pages")
        self.lbl_live_status.setText("<b>Session Active</b> — Scan pages to build PDF on the go")

        # Show PDF status bar
        self.live_pdf_status_bar.setVisible(True)
        self.lbl_live_pdf_status.setText("⏳ Waiting for first scan to start PDF creation...")
        self.lbl_live_pdf_path.setText(self._live_session_pdf_path)

        # Disable finalize button until at least one page is scanned
        self.btn_compile_live.setEnabled(bool(self.live_booklet_images))
        if hasattr(self, "lbl_live_proj"):
            self.lbl_live_proj.setVisible(False)
        if hasattr(self, "combo_live_project"):
            self.combo_live_project.setEnabled(False)
            self.combo_live_project.setVisible(False)
        if hasattr(self, "lbl_live_paper"):
            self.lbl_live_paper.setVisible(False)
        if hasattr(self, "combo_live_paper"):
            self.combo_live_paper.setEnabled(False)
            self.combo_live_paper.setVisible(False)

        # Update banner to session-active state
        self._update_live_config_banner()

    def _validate_first_page(self, image_path: str) -> bool:
        """
        Validate that the first scanned image is actually the first page of the answer booklet,
        not an internal page. Uses the existing page-splitting logic to detect if the image
        contains two pages side-by-side.

        If the image splits into 2 populated halves, it indicates an internal page was scanned
        instead of the first page. Shows a warning and offers Rescan/Cancel actions.
        If the image splits into 1 half or no halves, it's accepted as a potential first page.

        Returns:
            bool: True if image is valid or validation was skipped/failed,
                  False if image is rejected (internal page detected).
        """
        logger.info(f"_validate_first_page called for: {image_path}")

        if not os.path.exists(image_path):
            logger.warning(f"Image path does not exist: {image_path}")
            return True

        try:
            from PIL import Image
            import cv2

            # Read image dimensions for aspect-ratio check (same as auto-split logic)
            w_p, h_p = 0, 0
            try:
                with Image.open(image_path) as im:
                    w_p, h_p = im.size
            except Exception:
                if cv2 is not None:
                    im_peek = cv2.imread(image_path)
                    if im_peek is not None:
                        h_p, w_p = im_peek.shape[:2]

            # If image is very wide (aspect ratio > 1.15), it likely contains a spread
            if w_p > 1.15 * h_p and cv2 is not None:
                img = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
                if img is not None:
                    # Use the existing page-splitting logic: select_populated_split_halves
                    halves = CZURImageProcessor.select_populated_split_halves(img, crop_background=True)

                    if len(halves) == 2:
                        # Image split into 2 populated halves - this is an internal page, not the first page
                        logger.warning(
                            f"First page validation FAILED: Image splits into 2 pages. "
                            f"Detected internal page instead of first page. Image: {image_path}"
                        )

                        # Display warning popup
                        reply = QMessageBox.warning(
                            self,
                            "Invalid Starting Page!",
                            "Invalid Starting Page! The scanned page appears to be an internal page of the answer booklet. "
                            "The actual first page is missing. Please insert the correct first page and scan again.",
                            QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Cancel,
                        )

                        if reply == QMessageBox.StandardButton.Retry:
                            # Rescan: discard this image, allow rescan
                            logger.info("Operator chose Rescan - discarding invalid first page image")
                            # Do NOT add the image to live_booklet_images, do NOT mark validation as complete
                            # The flag stays False so next capture will also validate
                            return False
                        else:
                            # Cancel Booklet: end the current session
                            logger.warning("Operator chose Cancel Booklet")
                            self._cancel_booklet()
                            return False
                    elif len(halves) == 1:
                        # Only one half detected - likely a single page or first page
                        only_side, only_img = halves[0]
                        logger.info(
                            f"First page validation PASSED: Image has 1 populated half (side: {only_side})"
                        )
                        # Accept as potential first page, mark validation as completed
                        return True
                    else:
                        # No halves detected - accept as-is
                        logger.info("First page validation: No populated halves detected, accepting image")
                        return True
                else:
                    logger.warning(f"Failed to decode image with OpenCV: {image_path}")
            else:
                # Aspect ratio not indicative of a spread - accept as potential first page
                logger.info(
                    f"First page validation PASSED: Image aspect ratio not indicative of spread "
                    f"(w={w_p}, h={h_p})"
                )
                # Accept as potential first page
                return True

        except Exception as e:
            logger.error(f"Error during first-page validation: {e}", exc_info=True)
            # On validation error, accept the image rather than blocking the session
            logger.warning("First-page validation error - accepting image to avoid blocking scan session")
            return True

        return True

    def _cancel_booklet(self):
        """
        Cancel the current booklet session. Shows a confirmation and resets the session state,
        allowing the operator to start a new booklet.
        """
        reply = QMessageBox.question(
            self,
            "Cancel Booklet",
            "Cancel the current booklet scan? All scanned pages will be discarded and a new booklet can be started.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )

        if reply == QMessageBox.StandardButton.Yes:
            logger.info("Booklet scan cancelled by operator")
            # Reset the current session state as if starting a new one
            self._start_live_scan_session()
        # If No, do nothing - stay in current session

        # Emit session started signal
        self.live_session_started.emit({
            "project_id": proj_id,
            "project_name": proj_name,
            "paper_id": str(p_paper_id),
            "paper_name": self.combo_paper_code.currentText() if hasattr(self, "combo_paper_code") else str(p_paper_id),
            "total_pages": total_exp,
            "bundle_no": bundle_no,
            "pdf_path": self._live_session_pdf_path,
            "pdf_filename": session_filename
        })

        # Auto-switch to camera preview tab in MainWindow if available
        win = self.window()
        if hasattr(win, "tabs"):
            target_cam = getattr(win, "camera_tab_wrapper", None) or getattr(win, "camera_view", None)
            if target_cam:
                win.tabs.setCurrentWidget(target_cam)

    def _stop_live_scan_session(self):
        """Stops the live scan session without finalizing or discarding scanned pages."""
        win = self.window() or self
        dlg = StyledConfirmDialog(
            title="Stop Session",
            headline="Stop Active Scanning Session?",
            description="Scanned booklet pages will be safely kept in this session.<br>You can still finalize and generate the PDF manually anytime from the gallery.",
            confirm_text="Stop Session",
            cancel_text="Continue Scanning",
            is_danger=True,
            parent=win
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        self._live_session_active = False
        if hasattr(self, "lbl_live_proj"):
            self.lbl_live_proj.setVisible(True)
        if hasattr(self, "combo_live_project"):
            self.combo_live_project.setVisible(True)
            self.combo_live_project.setEnabled(True)
        if hasattr(self, "lbl_live_paper"):
            self.lbl_live_paper.setVisible(True)
        if hasattr(self, "combo_live_paper"):
            self.combo_live_paper.setVisible(True)
            self.combo_live_paper.setEnabled(True)
        self.lbl_live_status.setText("<b>Session Stopped</b> — Click 'Finalize & Save PDF' to complete")
        self._update_live_config_banner()
        self.live_session_stopped.emit()

    def on_live_scan_page_added(
        self,
        image_path: str,
        is_visual_duplicate: bool = False,
        suppress_popup: bool = False,
        defer_pdf: bool = False,
        skip_auto_split: bool = False,
        insert_at_idx: Optional[int] = None,
        batch_id: Optional[str] = None,
        batch_total: int = 1,
        force_link_pairs: Optional[List[Tuple[int, int]]] = None,
        page_side: Optional[str] = None,
        spread_stem: Optional[str] = None,
        companion_paths: Optional[List[str]] = None,
    ):
        """
        Called by the camera/scanner integration every time a new page image
        is captured.
        - If a live project session is active: validates configuration on the scan
          and appends the page to the on-the-go PDF.
        - If no session is active: returns immediately so standard scanning can proceed without interruption.
        """
        # Gate: only process if an on-the-go project session is active
        if not getattr(self, "_live_session_active", False):
            return

        # Check configuration on the scanning
        is_valid, err_msg = self.validate_active_configuration()
        if not is_valid:
            self.lbl_live_status.setText(f"[!] <b>Configuration Error:</b> {err_msg}")
            QMessageBox.warning(
                self, "Scan Configuration Error",
                f"Configuration check failed during scan:\n{err_msg}\n\nPDF was not updated for this page."
            )
            return

        # First-page validation: ensure the scanned image is actually the first page of the booklet
        # This runs only once per booklet session, on the very first captured image
        if not getattr(self, "_first_page_validated", False):
            if not self._validate_first_page(image_path):
                return
            self._first_page_validated = True

        # Automatic 2-page facing spread detection & splitting
        if not skip_auto_split and getattr(self, "chk_auto_split_facing", None) and self.chk_auto_split_facing.isChecked():
            if os.path.exists(image_path):
                try:
                    # Fast aspect-ratio check without decoding entire 20MP image into memory
                    w_p, h_p = 0, 0
                    try:
                        from PIL import Image
                        with Image.open(image_path) as im:
                            w_p, h_p = im.size
                    except Exception:
                        if cv2 is not None:
                            im_peek = cv2.imread(image_path)
                            if im_peek is not None:
                                h_p, w_p = im_peek.shape[:2]

                    if w_p > 1.15 * h_p and cv2 is not None:
                        img = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
                        if img is not None:
                            # Spread/split detected: crop populated half(s) along center divider
                            halves = CZURImageProcessor.select_populated_split_halves(img, crop_background=True)
                            base, ext = os.path.splitext(image_path)
                            if len(halves) == 2:
                                left_path = f"{base}_pL{ext}"
                                right_path = f"{base}_pR{ext}"
                                cv2.imwrite(left_path, halves[0][1])
                                cv2.imwrite(right_path, halves[1][1])
                                # Ingest Left Page then Right Page under one shared batch so both halves
                                # participate in duplicate comparison & PDF generation coalesces cleanly.
                                spread_group = [left_path, right_path]
                                spread_batch_id = batch_id or f"spread_{time.time_ns()}"
                                self.on_live_scan_page_added(
                                    left_path,
                                    is_visual_duplicate=is_visual_duplicate,
                                    suppress_popup=suppress_popup,
                                    defer_pdf=True,
                                    skip_auto_split=True,
                                    batch_id=spread_batch_id,
                                    batch_total=2,
                                    force_link_pairs=force_link_pairs,
                                    page_side="left",
                                    spread_stem=spread_batch_id,
                                    companion_paths=spread_group,
                                )
                                self.on_live_scan_page_added(
                                    right_path,
                                    is_visual_duplicate=is_visual_duplicate,
                                    suppress_popup=suppress_popup,
                                    defer_pdf=defer_pdf,
                                    skip_auto_split=True,
                                    batch_id=spread_batch_id,
                                    batch_total=2,
                                    force_link_pairs=force_link_pairs,
                                    page_side="right",
                                    spread_stem=spread_batch_id,
                                    companion_paths=spread_group,
                                )
                                return
                            elif len(halves) == 1:
                                only_side, only_img = halves[0]
                                suf = "_pL" if only_side == "left" else "_pR"
                                single_path = f"{base}{suf}{ext}"
                                cv2.imwrite(single_path, only_img)
                                self.on_live_scan_page_added(
                                    single_path,
                                    is_visual_duplicate=is_visual_duplicate,
                                    suppress_popup=suppress_popup,
                                    defer_pdf=defer_pdf,
                                    skip_auto_split=True,
                                    insert_at_idx=insert_at_idx,
                                    batch_id=batch_id,
                                    batch_total=batch_total,
                                    force_link_pairs=force_link_pairs,
                                    page_side=only_side,
                                    spread_stem=spread_stem,
                                )
                                return
                except Exception as e:
                    logger.warning(f"Auto-split facing spread check error: {e}")

        if companion_paths and len(companion_paths) > 1:
            if not hasattr(self, "_live_spread_groups"):
                self._live_spread_groups = {}
            self._live_spread_groups[image_path] = list(companion_paths)

        is_insert = insert_at_idx is not None and 0 <= insert_at_idx < len(self.live_booklet_images)
        if not hasattr(self, "live_detected_pages"):
            self.live_detected_pages = []
        if is_insert:
            row = insert_at_idx
            self.live_booklet_images.insert(row, image_path)
            while len(self.live_detected_pages) < len(self.live_booklet_images) - 1:
                self.live_detected_pages.append(None)
            self.live_detected_pages.insert(row, None)

            if hasattr(self, "_live_page_data") and isinstance(self._live_page_data, dict):
                shifted = {}
                for k, v in self._live_page_data.items():
                    if isinstance(k, int) and k >= (row + 1):
                        vd = dict(v) if isinstance(v, dict) else v
                        if isinstance(vd, dict):
                            vd["scan_idx"] = k + 1
                            vd["row"] = vd.get("row", k - 1) + 1
                        shifted[k + 1] = vd
                    else:
                        shifted[k] = v
                self._live_page_data = shifted

            if hasattr(self, "live_sequence_errors"):
                for err in self.live_sequence_errors:
                    if isinstance(err.get("scan_idx"), int) and err["scan_idx"] >= (row + 1):
                        err["scan_idx"] += 1
                    if isinstance(err.get("row"), int) and err["row"] >= row:
                        err["row"] += 1

            scan_idx = row + 1
            self.table_live_pages.insertRow(row)
            for r_i in range(self.table_live_pages.rowCount()):
                self.table_live_pages.setItem(r_i, 0, QTableWidgetItem(f"Page {r_i + 1}"))
        else:
            self.live_booklet_images.append(image_path)
            while len(self.live_detected_pages) < len(self.live_booklet_images):
                self.live_detected_pages.append(None)
            scan_idx = len(self.live_booklet_images)
            row = self.table_live_pages.rowCount()
            self.table_live_pages.insertRow(row)
            self.table_live_pages.setItem(row, 0, QTableWidgetItem(f"Page {scan_idx}"))

        if hasattr(self, "btn_correct_page_live"):
            self.btn_correct_page_live.setEnabled(True)
        if hasattr(self, "_sync_compile_button_state"):
            self._sync_compile_button_state()
        elif hasattr(self, "btn_compile_live"):
            self.btn_compile_live.setEnabled(bool(self.live_booklet_images))
        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        skip_count = int(tpl.get("skip_pages", 1))

        self.table_live_pages.setItem(row, 1, QTableWidgetItem("..."))
        self.table_live_pages.setItem(row, 2, QTableWidgetItem("Analyzing page in background..."))
        self.table_live_pages.setItem(row, 3, QTableWidgetItem("-"))

        st_item = QTableWidgetItem("⏳ Verifying...")
        st_item.setForeground(QColor("#0f766e"))
        self.table_live_pages.setItem(row, 4, st_item)

        pdf_item = QTableWidgetItem("[Writing] Writing...")
        pdf_item.setForeground(QColor("#f59e0b"))
        self.table_live_pages.setItem(row, 5, pdf_item)

        self.lbl_live_counter.setText(f"<b>Progress:</b> {len(self.live_booklet_images)} / {total_exp} Pages")

        # Update banner progress
        self._update_live_config_banner()

        # Build PDF on the go asynchronously in background (zero UI freeze), coalesced across spread halves
        self._append_page_to_live_pdf(
            image_path,
            row,
            scan_idx,
            defer=defer_pdf,
            insert_at_idx=row if is_insert else None,
        )

        # Notify listeners
        self.live_session_page_added.emit({
            "page_idx": scan_idx,
            "total_pages": total_exp,
            "image_path": image_path,
            "pdf_path": getattr(self, "_live_session_pdf_path", "")
        })

        # Record page side ('left'/'right') and spread batch stem for Book-mode duplicate grouping
        if not hasattr(self, "_live_path_meta"):
            self._live_path_meta = {}
        curr_side, curr_stem = (None, None)
        if CZURImageProcessor is not None and image_path:
            curr_side, curr_stem = CZURImageProcessor._infer_side_and_stem(image_path, explicit_side=page_side)
        curr_side = page_side or curr_side
        curr_stem = spread_stem or curr_stem or batch_id
        if image_path:
            self._live_path_meta[image_path] = {"page_side": curr_side, "spread_stem": curr_stem}

        # Cache visual fingerprint for strict cross-page duplicate detection at every stage
        if not hasattr(self, "_live_dup_fingerprints"):
            self._live_dup_fingerprints = {}
        curr_fp = None
        if image_path and CZURImageProcessor is not None:
            curr_fp = self._live_dup_fingerprints.get(image_path)
            if curr_fp is None:
                img_fp_src = CZURImageProcessor._load_image_for_fingerprint(image_path)
                if img_fp_src is not None:
                    curr_fp = CZURImageProcessor.compute_frame_fingerprint(img_fp_src)
                    self._live_dup_fingerprints[image_path] = curr_fp
        if not is_visual_duplicate and curr_fp is not None:
            for prev_i, prev_path in enumerate(self.live_booklet_images):
                if prev_i == row:
                    continue
                prev_meta = self._live_path_meta.get(prev_path, {})
                prev_side = prev_meta.get("page_side")
                prev_stem = prev_meta.get("spread_stem")
                if prev_side is None or prev_stem is None:
                    inf_ps, inf_pst = CZURImageProcessor._infer_side_and_stem(prev_path, explicit_side=prev_side)
                    prev_side = prev_side or inf_ps
                    prev_stem = prev_stem or inf_pst
                if curr_stem and prev_stem and curr_stem == prev_stem:
                    continue
                if curr_side and prev_side and curr_side != prev_side:
                    continue
                prev_fp = self._live_dup_fingerprints.get(prev_path)
                if prev_fp is None and prev_path:
                    p_img = CZURImageProcessor._load_image_for_fingerprint(prev_path)
                    if p_img is not None:
                        prev_fp = CZURImageProcessor.compute_frame_fingerprint(p_img)
                        self._live_dup_fingerprints[prev_path] = prev_fp
                if prev_fp is not None:
                    matched_vis, _ = CZURImageProcessor.are_fingerprints_duplicate(curr_fp, prev_fp)
                    if matched_vis:
                        is_visual_duplicate = True
                        break

        if batch_id and batch_total > 1:
            if not hasattr(self, "_pending_live_batches"):
                self._pending_live_batches = {}
            b_state = self._pending_live_batches.setdefault(batch_id, {
                "expected": batch_total,
                "completed": 0,
                "rows": [],
                "results": [],
                "suppress_popup": suppress_popup,
                "force_link_pairs": list(force_link_pairs or []),
            })
            b_state["rows"].append(row)
            if force_link_pairs:
                b_state["force_link_pairs"] = list(force_link_pairs)

        # Visual Same-Page Duplicate Detection (always catch identical scans regardless of OCR mode or cover page)
        if is_visual_duplicate:
            exp_p = None if scan_idx <= skip_count else (scan_idx - skip_count)
            dup_status = "✖ Duplicate Scan: Same page scanned twice! (Identical to previous scan)"
            dup_images = self._collect_duplicate_images_for_live_scan(
                row=row,
                det_page=None,
                is_visual=True,
                current_path=image_path,
                force_link_pairs=force_link_pairs,
            )
            data = {
                "row": row,
                "scan_idx": scan_idx,
                "det_page": None,
                "exp_page": exp_p,
                "raw_text": "[Visual Duplicate Detected]",
                "conf": 1.0,
                "status": dup_status,
                "is_seq_valid": False,
                "seq_error_type": "DUPLICATE",
                "details": "This scan duplicates an earlier scan in this booklet. Choose Duplicate Preview / Discard / Rescan.",
                "is_skipped": False,
                "candidate_bc": None,
                "total_exp": total_exp,
                "image_path": image_path,
                "duplicate_images": dup_images,
                "suppress_popup": True if (batch_id and batch_total > 1) else suppress_popup,
                "force_popup": False if (batch_id and batch_total > 1) else (not suppress_popup),
                "batch_id": batch_id,
                "batch_pending": bool(batch_id and batch_total > 1),
            }
            if not hasattr(self, "live_sequence_errors"):
                self.live_sequence_errors = []
            self.live_sequence_errors.append(data)
            if row < self.table_live_pages.rowCount():
                self.table_live_pages.setItem(row, 1, QTableWidgetItem("-"))
                self.table_live_pages.setItem(row, 2, QTableWidgetItem("[Duplicate Scan]"))
                self.table_live_pages.setItem(row, 3, QTableWidgetItem("-"))
                st_item = QTableWidgetItem(dup_status)
                st_item.setForeground(QColor("#ef4444"))
                f = st_item.font()
                f.setBold(True)
                st_item.setFont(f)
                self.table_live_pages.setItem(row, 4, st_item)

            self.lbl_live_status.setText(
                f"<span style='color: #ef4444; font-weight: bold;'>[!] Page {scan_idx} Duplicate Error:</span> {dup_status}"
            )
            if not hasattr(self, "_live_page_data"):
                self._live_page_data = {}
            self._live_page_data[scan_idx] = data

            if batch_id and batch_total > 1:
                self._record_live_batch_completion(batch_id, data)
            else:
                self.live_session_page_analyzed.emit(data)
                win = self.window()
                has_mw_handler = bool(win and hasattr(win, "_on_osm_page_analyzed"))
                if not suppress_popup and not has_mw_handler and not getattr(self, "_suppress_dialogs", False):
                    QTimer.singleShot(100, lambda d=data: self.show_sequence_correction_dialog(d))
            return

        # Check active Sequence OCR system mode ('on_scan' vs 'after_booklet' vs 'off')
        ocr_mode = self._get_ocr_validation_mode()

        if ocr_mode == "off":
            # Sequence OCR is turned OFF: bypass OCR analysis completely
            candidate_bc = None
            if scan_idx == 1 and bool(tpl.get("has_barcode", True)):
                try:
                    bc_res = BarcodeReader.read_barcode_from_image(image_path, roi=tpl.get("barcode_dimensions"))
                    if bc_res.get("success"):
                        candidate_bc = bc_res.get("barcode")
                        self.live_candidate_barcode = candidate_bc
                        self.lbl_live_status.setText(f"<b>Active Booklet:</b> {self.live_candidate_barcode}")
                except Exception:
                    pass

            data = {
                "row": row,
                "scan_idx": scan_idx,
                "det_page": scan_idx,
                "exp_page": scan_idx,
                "raw_text": "[Sequence OCR: OFF]",
                "conf": 1.0,
                "status": f"[OK] Page {scan_idx} (Sequence OCR Off)",
                "is_seq_valid": True,
                "seq_error_type": None,
                "details": "Sequence OCR is disabled. Page saved sequentially.",
                "is_skipped": False,
                "candidate_bc": candidate_bc,
                "total_exp": total_exp,
                "image_path": image_path
            }
            if row < self.table_live_pages.rowCount():
                self.table_live_pages.setItem(row, 1, QTableWidgetItem(str(scan_idx)))
                self.table_live_pages.setItem(row, 2, QTableWidgetItem("[Sequence OCR Off]"))
                self.table_live_pages.setItem(row, 3, QTableWidgetItem("-"))
                st_item = QTableWidgetItem(f"[OK] Page {scan_idx} (OCR Off)")
                st_item.setForeground(QColor("#22c55e"))
                self.table_live_pages.setItem(row, 4, st_item)

            self.lbl_live_status.setText(
                f"<span style='color: #22c55e;'>[OK] Page {scan_idx} Saved:</span> Sequence OCR Off"
            )
            if not hasattr(self, "_live_page_data"):
                self._live_page_data = {}
            self._live_page_data[scan_idx] = data
            self._sync_compile_button_state()
            if batch_id and batch_total > 1:
                data["batch_id"] = batch_id
                self._record_live_batch_completion(batch_id, data)
            else:
                self.live_session_page_analyzed.emit(data)

            if scan_idx >= total_exp and getattr(self, "_live_session_active", False):
                self.lbl_live_status.setText(f"[OK] <b>All {total_exp} pages scanned!</b> Finalizing PDF...")
                QTimer.singleShot(800, self._auto_finalize_live_pdf)
            return

        elif ocr_mode == "after_booklet":
            # Mode 2: Verify sequence in batch AFTER booklet is completed
            candidate_bc = None
            if scan_idx == 1 and bool(tpl.get("has_barcode", True)):
                try:
                    bc_res = BarcodeReader.read_barcode_from_image(image_path, roi=tpl.get("barcode_dimensions"))
                    if bc_res.get("success"):
                        candidate_bc = bc_res.get("barcode")
                        self.live_candidate_barcode = candidate_bc
                        self.lbl_live_status.setText(f"<b>Active Booklet:</b> {self.live_candidate_barcode}")
                except Exception:
                    pass

            exp_p = scan_idx if scan_idx <= skip_count else (scan_idx - skip_count)
            data = {
                "row": row,
                "scan_idx": scan_idx,
                "det_page": None,
                "exp_page": exp_p,
                "raw_text": "[Booklet Complete Verification]",
                "conf": 1.0,
                "status": f"Page {scan_idx} Saved (Verifying after booklet)",
                "is_seq_valid": True,
                "seq_error_type": None,
                "details": "Batch Sequence OCR configured: page will be verified when answer booklet is completed.",
                "is_skipped": (scan_idx <= skip_count),
                "candidate_bc": candidate_bc,
                "total_exp": total_exp,
                "image_path": image_path
            }
            if row < self.table_live_pages.rowCount():
                self.table_live_pages.setItem(row, 1, QTableWidgetItem("..."))
                self.table_live_pages.setItem(row, 2, QTableWidgetItem("[Queued for booklet verify]"))
                self.table_live_pages.setItem(row, 3, QTableWidgetItem("-"))
                st_item = QTableWidgetItem(f"Page {scan_idx} (Batch)")
                st_item.setForeground(QColor("#0f766e"))
                self.table_live_pages.setItem(row, 4, st_item)

            self.lbl_live_status.setText(
                f"<span style='color: #0f766e;'>Page {scan_idx} Saved:</span> Fast Booklet Mode (Sequence OCR on Complete)"
            )
            if not hasattr(self, "_live_page_data"):
                self._live_page_data = {}
            self._live_page_data[scan_idx] = data
            self._sync_compile_button_state()
            if batch_id and batch_total > 1:
                data["batch_id"] = batch_id
                self._record_live_batch_completion(batch_id, data)
            else:
                self.live_session_page_analyzed.emit(data)

            if scan_idx >= total_exp and getattr(self, "_live_session_active", False):
                self.lbl_live_status.setText(f"<b>All {total_exp} pages scanned!</b> Checking booklet page sequence...")
                QTimer.singleShot(400, lambda: self.verify_completed_booklet_sequence(auto_finalize=True))
            return

        # Launch non-blocking background analysis thread with slot-aligned sequence history (prior rows only)
        live_det = getattr(self, "live_detected_pages", [])
        prev_pages = list(live_det[skip_count:row]) if row > skip_count else []
        worker = LiveScanPageWorker(
            row=row,
            scan_idx=scan_idx,
            image_path=image_path,
            template_config=tpl,
            skip_count=skip_count,
            total_exp=total_exp,
            previous_detected_pages=prev_pages
        )
        gen = getattr(self, "_live_booklet_generation", 0)
        worker.page_analyzed.connect(lambda d, g=gen, bid=batch_id: self._on_live_page_analyzed(d, generation=g, batch_id=bid))
        if not hasattr(self, '_active_live_workers'):
            self._active_live_workers = []
        self._active_live_workers.append(worker)
        worker.finished.connect(lambda: self._active_live_workers.remove(worker) if worker in self._active_live_workers else None)
        worker.start()

    def _record_live_batch_completion(self, batch_id: str, data: dict):
        """Coalesces multi-page Book spread analyses into one consolidated alert with all duplicate occurrences."""
        pending = getattr(self, "_pending_live_batches", {})
        b_state = pending.get(batch_id)
        if not b_state:
            self.live_session_page_analyzed.emit(data)
            return
        b_state["completed"] += 1
        b_state["results"].append(data)

        if b_state["completed"] < b_state["expected"]:
            partial = dict(data)
            partial["batch_pending"] = True
            partial["suppress_popup"] = True
            partial["force_popup"] = False
            self.live_session_page_analyzed.emit(partial)
            return

        pending.pop(batch_id, None)
        results = sorted(b_state.get("results", []), key=lambda x: int(x.get("scan_idx", 0)))
        curr_rows = {int(r.get("row", -1)) for r in results if int(r.get("row", -1)) >= 0}
        force_links = list(b_state.get("force_link_pairs", []) or [])
        all_dups = self._collect_duplicate_images_for_live_scan(
            row=-1,
            det_page=None,
            is_visual=True,
            current_path="",
            curr_rows=curr_rows,
            force_link_pairs=force_links,
        )
        err_items = [r for r in results if not r.get("is_seq_valid", True) and r.get("seq_error_type")]
        err_prio = {"DUPLICATE": 0, "JUMP": 1, "OUT_OF_RANGE": 2, "MISMATCH": 3, "UNDETECTED": 4}
        err_items.sort(key=lambda r: (err_prio.get(str(r.get("seq_error_type")), 9), int(r.get("scan_idx", 0))))
        primary = err_items[0] if err_items else (results[-1] if results else data)

        merged = dict(primary)
        merged["batch_pending"] = False
        batch_suppress = bool(b_state.get("suppress_popup", False))
        if all_dups and len(all_dups) >= 2:
            merged["is_seq_valid"] = False
            merged["seq_error_type"] = "DUPLICATE"
            dup_groups = len({d.get("dup_group_id") for d in all_dups if d.get("dup_group_id") is not None})
            pair_notes = []
            for d in all_dups:
                if d.get("is_duplicate") and d.get("duplicate_of_scan_idx") is not None:
                    pair_notes.append(f"Scan #{d['scan_idx']} = Scan #{d['duplicate_of_scan_idx']}")
            pair_suffix = f" [{', '.join(pair_notes[:4])}]" if pair_notes else ""
            merged["status"] = (
                f"✖ Duplicate Scans Detected across {dup_groups} Page(s) ({len(all_dups)} Occurrences){pair_suffix}"
                if dup_groups > 1 else
                f"✖ Duplicate Scan Detected ({len(all_dups)} Matching Images){pair_suffix}"
            )
            merged["duplicate_images"] = all_dups
            merged["suppress_popup"] = batch_suppress
            merged["force_popup"] = not batch_suppress
            # Ensure primary scan exists in live_sequence_errors for banner recovery
            if not hasattr(self, "live_sequence_errors"):
                self.live_sequence_errors = []
            if not any(e.get("scan_idx") == merged.get("scan_idx") for e in self.live_sequence_errors):
                self.live_sequence_errors.append(merged)
        else:
            merged["suppress_popup"] = batch_suppress
            if len(results) >= 2 and not merged.get("is_seq_valid", True):
                spread_items = []
                path_meta = getattr(self, "_live_path_meta", {}) or {}
                for res_r in results:
                    r_path = str(res_r.get("image_path") or "")
                    if not r_path:
                        continue
                    r_idx = int(res_r.get("scan_idx", 1))
                    r_det = res_r.get("det_page")
                    r_side = (path_meta.get(r_path) or {}).get("page_side")
                    if not r_side and CZURImageProcessor is not None:
                        r_side = CZURImageProcessor._infer_side_and_stem(r_path)[0]
                    side_lbl = f"{r_side.title()} • " if r_side else ""
                    pg_lbl = f"Page {r_det} • " if r_det is not None else side_lbl
                    spread_items.append({
                        "scan_idx": r_idx,
                        "image_path": r_path,
                        "label": f"{pg_lbl}Scan #{r_idx}",
                        "detected_page": r_det,
                        "page_side": r_side,
                    })
                if len(spread_items) >= 2:
                    merged["spread_batch_items"] = spread_items
            if merged.get("seq_error_type") in ("JUMP", "MISMATCH", "OUT_OF_RANGE"):
                merged["force_popup"] = not batch_suppress
                # Update banner text cleanly if both detected pages in spread are known
                det_pair = [r.get("det_page") for r in results if r.get("det_page") is not None]
                if merged.get("seq_error_type") == "JUMP" and len(det_pair) >= 2 and len(det_pair) == len(results):
                    exp_first = merged.get("exp_page")
                    det_min, det_max = min(det_pair), max(det_pair)
                    if exp_first is not None and det_min > exp_first:
                        miss_lbl = f"Page {exp_first}" if (det_min - exp_first) == 1 else f"Pages {exp_first}-{det_min - 1}"
                        det_str = " & ".join(str(p) for p in det_pair)
                        merged["status"] = f"✖ Sequence Jump: Missing {miss_lbl} (Detected Pages {det_str})"
                        if not hasattr(self, "live_sequence_errors"):
                            self.live_sequence_errors = []
                        if not any(e.get("scan_idx") == merged.get("scan_idx") for e in self.live_sequence_errors):
                            self.live_sequence_errors.append(merged)
        if merged.get("is_seq_valid", True) and hasattr(self, "live_sequence_errors"):
            resolved_idxs = {int(r.get("scan_idx", 0)) for r in results}
            self.live_sequence_errors = [
                e for e in self.live_sequence_errors if e.get("scan_idx") not in resolved_idxs
            ]

        self._sync_compile_button_state()
        self.live_session_page_analyzed.emit(merged)
        win = self.window()
        has_mw_handler = bool(win and hasattr(win, "_on_osm_page_analyzed"))
        manual_corr_on = hasattr(self, "chk_enable_manual_correction") and self.chk_enable_manual_correction.isChecked()
        should_local_popup = (
            not merged.get("is_seq_valid", True)
            and not batch_suppress
            and not has_mw_handler
            and not getattr(self, "_suppress_dialogs", False)
            and (
                merged.get("seq_error_type") == "DUPLICATE"
                or (merged.get("seq_error_type") in ("JUMP", "MISMATCH", "OUT_OF_RANGE") and manual_corr_on)
                or getattr(self, "auto_popup_sequence_alert", False)
                or (hasattr(self, "chk_auto_popup_alert") and self.chk_auto_popup_alert.isChecked())
            )
        )
        if should_local_popup:
            QTimer.singleShot(100, lambda d=merged: self.show_sequence_correction_dialog(d))

    def _on_live_page_analyzed(self, data: dict, generation: Optional[int] = None, batch_id: Optional[str] = None):
        if generation is not None and generation != getattr(self, "_live_booklet_generation", 0):
            return
        img_p = data.get("image_path", "")
        images = getattr(self, "live_booklet_images", []) or []
        if img_p and images and img_p not in images:
            return
        row = images.index(img_p) if (img_p and img_p in images) else data["row"]
        scan_idx = row + 1
        data["row"] = row
        data["scan_idx"] = scan_idx

        det_page = data.get("det_page")
        raw_text = data.get("raw_text", "")
        conf = data.get("conf", 0.0)
        status = data.get("status", "")
        is_seq_valid = data.get("is_seq_valid", True)
        seq_error_type = data.get("seq_error_type")
        candidate_bc = data.get("candidate_bc")
        total_exp = data.get("total_exp", 32)
        is_skipped = data.get("is_skipped", False)

        if candidate_bc:
            self.live_candidate_barcode = candidate_bc
            self.lbl_live_status.setText(f"<b>Active Booklet:</b> {self.live_candidate_barcode}")

        # Track detected page numbers aligned 1-to-1 with live_booklet_images (None for covers/undetected)
        if not hasattr(self, "live_detected_pages"):
            self.live_detected_pages = []
        while len(self.live_detected_pages) <= row:
            self.live_detected_pages.append(None)

        # Cache visual fingerprint for this analyzed image BEFORE checking OCR page-number duplicates
        curr_fp = None
        if img_p and CZURImageProcessor is not None:
            if not hasattr(self, "_live_dup_fingerprints"):
                self._live_dup_fingerprints = {}
            curr_fp = self._live_dup_fingerprints.get(img_p)
            if curr_fp is None:
                img_src = CZURImageProcessor._load_image_for_fingerprint(img_p)
                if img_src is not None:
                    curr_fp = CZURImageProcessor.compute_frame_fingerprint(img_src)
                    self._live_dup_fingerprints[img_p] = curr_fp

        def _is_row_visually_and_side_compatible(idx_p: int) -> bool:
            p_src = images[idx_p] if 0 <= idx_p < len(images) else ""
            if img_p and p_src and CZURImageProcessor is not None:
                path_meta = getattr(self, "_live_path_meta", {}) or {}
                c_side = (path_meta.get(img_p) or {}).get("page_side") or CZURImageProcessor._infer_side_and_stem(img_p)[0]
                p_side = (path_meta.get(p_src) or {}).get("page_side") or CZURImageProcessor._infer_side_and_stem(p_src)[0]
                if c_side and p_side and c_side != p_side:
                    return False
                p_fp = self._live_dup_fingerprints.get(p_src)
                if p_fp is None:
                    p_img = CZURImageProcessor._load_image_for_fingerprint(p_src)
                    if p_img is not None:
                        p_fp = CZURImageProcessor.compute_frame_fingerprint(p_img)
                        self._live_dup_fingerprints[p_src] = p_fp
                if curr_fp is not None and p_fp is not None:
                    ok, _ = CZURImageProcessor.are_fingerprints_duplicate(
                        curr_fp, p_fp, change_threshold=0.08
                    )
                    return ok
            return True

        if det_page is not None and not is_skipped:
            matching_rows = [
                idx_p for idx_p, p in enumerate(self.live_detected_pages)
                if p == det_page and idx_p != row and _is_row_visually_and_side_compatible(idx_p)
            ]
            if matching_rows and seq_error_type != "DUPLICATE":
                is_seq_valid = False
                seq_error_type = "DUPLICATE"
                status = f"✖ Duplicate Page {det_page}! (Already scanned)"
                data["is_seq_valid"] = False
                data["seq_error_type"] = "DUPLICATE"
                data["status"] = status
                data["details"] = f"Page {det_page} was already captured earlier in this booklet."
            elif seq_error_type == "DUPLICATE" and not matching_rows:
                # OCR page number matched a prior scan (e.g. '16'->'6' vs '8'->'6'), but visually
                # they are different pages -> reclassify strictly by sequence instead of DUPLICATE!
                exp_p = data.get("exp_page")
                if exp_p is not None and det_page == exp_p:
                    is_seq_valid = True
                    seq_error_type = None
                    status = f"✔ Page {det_page} (In Sequence)"
                elif exp_p is not None and det_page > exp_p:
                    is_seq_valid = False
                    seq_error_type = "JUMP"
                    gap = det_page - exp_p
                    miss_lbl = f"Page {exp_p}" if gap == 1 else f"Pages {exp_p}-{det_page - 1}"
                    status = f"✖ Sequence Jump: Missing {miss_lbl} (Detected Page {det_page})"
                else:
                    is_seq_valid = False
                    seq_error_type = "MISMATCH"
                    status = f"✖ Sequence Mismatch: Expected Page {exp_p}, got Page {det_page}"
                data["is_seq_valid"] = is_seq_valid
                data["seq_error_type"] = seq_error_type
                data["status"] = status

            # Live skipped-page guard against finalized prior rows (catches page skips even if an
            # earlier duplicate shifted expected_page, while respecting pending/in-flight spread slots!)
            if seq_error_type not in ("DUPLICATE", "JUMP", "OUT_OF_RANGE"):
                prior_pairs = [
                    (idx_p, p) for idx_p, p in enumerate(self.live_detected_pages)
                    if idx_p < row and p is not None
                ]
                if prior_pairs:
                    last_det_row, prev_max = max(prior_pairs, key=lambda item: (item[1], item[0]))
                    slot_diff = row - last_det_row
                    page_diff = det_page - prev_max
                    if page_diff > slot_diff and det_page > prev_max + 1:
                        prev_set = {p for _, p in prior_pairs}
                        missing_gap = [p for p in range(prev_max + 1, det_page) if p not in prev_set]
                        if missing_gap:
                            is_seq_valid = False
                            seq_error_type = "JUMP"
                            gap = len(missing_gap)
                            miss_start = missing_gap[0]
                            miss_lbl = f"Page {miss_start}" if gap == 1 else f"Pages {miss_start}-{det_page - 1}"
                            status = f"✖ Sequence Jump: Missing {miss_lbl} (Detected Page {det_page})"
                            data["is_seq_valid"] = False
                            data["seq_error_type"] = "JUMP"
                            data["status"] = status
                            data["details"] = (
                                f"Skipped {gap} page(s) ({miss_lbl}) between Page {prev_max} and Page {det_page}."
                            )
            self.live_detected_pages[row] = det_page
        else:
            self.live_detected_pages[row] = None

        # Visual duplicate fallback across ALL prior booklet pages (catches repeat scans even after Discard & Rescan or OCR miss)
        if not is_skipped and seq_error_type != "DUPLICATE" and img_p:
            spread_groups = getattr(self, "_live_spread_groups", {}) or {}
            sib_indices = {
                images.index(sp) for sp in spread_groups.get(img_p, [])
                if sp in images
            }
            sib_indices.add(row)
            vis_matches = self._find_visual_duplicate_indices(
                max_row=row,
                image_path=img_p,
                det_page=det_page,
                exclude_indices=sib_indices,
            )
            if vis_matches:
                is_seq_valid = False
                seq_error_type = "DUPLICATE"
                if det_page is not None:
                    status = f"✖ Duplicate Page {det_page}! (Matches Scan #{vis_matches[0] + 1})"
                else:
                    status = f"✖ Duplicate Scan: Visually identical to Scan #{vis_matches[0] + 1}!"
                data["is_seq_valid"] = False
                data["seq_error_type"] = "DUPLICATE"
                data["status"] = status
                data["details"] = "This scan matches an earlier page already captured in this booklet."

        if seq_error_type == "DUPLICATE":
            all_dups = self._collect_duplicate_images_for_live_scan(
                row=row,
                det_page=det_page,
                is_visual=True,
                current_path=img_p,
            )
            if all_dups or not data.get("duplicate_images"):
                data["duplicate_images"] = all_dups

        if not is_seq_valid and seq_error_type:
            if not hasattr(self, "live_sequence_errors"):
                self.live_sequence_errors = []
            self.live_sequence_errors.append(data)
            self.lbl_live_status.setText(
                f"<span style='color: #ef4444; font-weight: bold;'>[!] Page {scan_idx} Sequence Error:</span> {status}"
            )
            # If duplicate dialog is already open, refresh its card grid live with newly detected occurrences
            active_dlg = getattr(self, "_active_seq_correction_dialog", None)
            if active_dlg is not None and getattr(self, "_correction_dialog_active", False) and seq_error_type == "DUPLICATE":
                try:
                    active_dlg.refresh_duplicate_images(data.get("duplicate_images"))
                except Exception:
                    pass
            # Show correction popup immediately for duplicates, skipped pages (JUMP), mismatches, or when auto-popup is enabled
            manual_corr_on = hasattr(self, "chk_enable_manual_correction") and self.chk_enable_manual_correction.isChecked()
            should_popup = (
                seq_error_type == "DUPLICATE"
                or (seq_error_type in ("JUMP", "MISMATCH", "OUT_OF_RANGE") and manual_corr_on)
                or getattr(self, "auto_popup_sequence_alert", False)
                or (hasattr(self, "chk_auto_popup_alert") and self.chk_auto_popup_alert.isChecked())
            )
            if not batch_id and should_popup and not getattr(self, "_suppress_dialogs", False):
                QTimer.singleShot(150, lambda d=data: self.show_sequence_correction_dialog(d))
        else:
            if hasattr(self, "live_sequence_errors"):
                self.live_sequence_errors = [
                    e for e in self.live_sequence_errors if e.get("scan_idx") != scan_idx
                ]
            self.lbl_live_status.setText(
                f"<span style='color: #22c55e;'>[OK] Page {scan_idx} Verified:</span> {status}"
            )

        if row < self.table_live_pages.rowCount():
            self.table_live_pages.setItem(row, 1, QTableWidgetItem(str(det_page) if det_page else "-"))
            self.table_live_pages.setItem(row, 2, QTableWidgetItem(raw_text))
            self.table_live_pages.setItem(row, 3, QTableWidgetItem(f"{conf:.2f}" if conf > 0 else "-"))

            st_item = QTableWidgetItem(status)
            if is_seq_valid:
                st_item.setForeground(QColor("#22c55e"))
            elif seq_error_type == "UNDETECTED":
                st_item.setForeground(QColor("#f59e0b"))
            else:
                st_item.setForeground(QColor("#ef4444"))
                f = st_item.font()
                f.setBold(True)
                st_item.setFont(f)
            self.table_live_pages.setItem(row, 4, st_item)

        # Cache page analysis data for interactive correction dialog
        if not hasattr(self, "_live_page_data"):
            self._live_page_data = {}
        self._live_page_data[scan_idx] = data

        self._sync_compile_button_state()

        # Notify MainWindow and other listeners of sequence analysis result (coalescing batches)
        if batch_id and batch_id in getattr(self, "_pending_live_batches", {}):
            data["batch_id"] = batch_id
            self._record_live_batch_completion(batch_id, data)
        else:
            self.live_session_page_analyzed.emit(data)

        if scan_idx >= total_exp and getattr(self, "_live_session_active", False):
            unresolved_now = OSMScannerView._get_unresolved_pdf_creation_errors(
                self, include_visual_duplicates=False
            )
            if unresolved_now:
                self.lbl_live_status.setText(
                    f"<span style='color: #ef4444; font-weight: bold;'>[!] All {total_exp} pages scanned — resolve {len(unresolved_now)} error(s) before finalizing PDF.</span>"
                )
            elif not getattr(self, "_suppress_dialogs", False):
                # Prompt completion dialog only when booklet is complete with zero unresolved errors
                self.lbl_live_status.setText(f"[OK] <b>All {total_exp} pages scanned!</b> Prompting verification...")
                QTimer.singleShot(600, self._maybe_prompt_booklet_completion_when_clean)
            else:
                self.lbl_live_status.setText(f"✅ <b>All {total_exp} pages verified OK!</b> Auto-finalizing booklet PDF...")
                QTimer.singleShot(600, lambda: self._compile_live_booklet(auto_finalize=True))

    def verify_completed_booklet_sequence(self, auto_finalize: bool = False):
        """
        Mode 2: Batch Sequence Verification
        Verifies the complete booklet sequence after all pages of the answer book are scanned.
        """
        if not self.live_booklet_images:
            return

        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        skip_count = int(tpl.get("skip_pages", 1))

        self.lbl_live_status.setText(f"<span style='color: #0f766e;'><b>Verifying answer booklet sequence</b> ({len(self.live_booklet_images)} pages)...</span>")
        
        # Reset detected pages and sequence errors before fresh batch run
        self.live_detected_pages = []
        self.live_sequence_errors = []

        worker = BookletSequenceBatchWorker(
            image_paths=self.live_booklet_images,
            template_config=tpl,
            skip_count=skip_count,
            total_exp=total_exp
        )

        def _on_batch_page_verified(res: dict):
            row = res["row"]
            scan_idx = res["scan_idx"]
            det_p = res.get("det_page")
            raw_text = res.get("raw_text", "")
            conf = res.get("conf", 0.0)
            status = res.get("status", "")
            is_seq_valid = res.get("is_seq_valid", True)
            seq_error_type = res.get("seq_error_type")

            if row < self.table_live_pages.rowCount():
                self.table_live_pages.setItem(row, 1, QTableWidgetItem(str(det_p) if det_p is not None else "-"))
                self.table_live_pages.setItem(row, 2, QTableWidgetItem(raw_text))
                self.table_live_pages.setItem(row, 3, QTableWidgetItem(f"{conf:.2f}" if conf > 0 else "-"))
                st_item = QTableWidgetItem(status)
                if is_seq_valid:
                    st_item.setForeground(QColor("#22c55e"))
                elif seq_error_type == "UNDETECTED":
                    st_item.setForeground(QColor("#f59e0b"))
                else:
                    st_item.setForeground(QColor("#ef4444"))
                    f = st_item.font()
                    f.setBold(True)
                    st_item.setFont(f)
                self.table_live_pages.setItem(row, 4, st_item)

            if not hasattr(self, "_live_page_data"):
                self._live_page_data = {}
            self._live_page_data[scan_idx] = res
            self.live_session_page_analyzed.emit(res)

        def _on_batch_finished(summary: dict):
            self._booklet_batch_verified = True
            is_valid = summary.get("is_valid", False)
            errors = summary.get("errors", [])
            detected = summary.get("detected_pages", [])
            cand_bc = summary.get("candidate_bc")
            if cand_bc:
                self.live_candidate_barcode = cand_bc
                self.lbl_live_status.setText(f"<b>Active Booklet:</b> {self.live_candidate_barcode}")

            # Preserve 1-to-1 index alignment (None for cover/undetected scans)
            self.live_detected_pages = list(detected)
            self.live_sequence_errors = list(errors)

            if errors:
                err_count = len(errors)
                self.lbl_live_status.setText(
                    f"<span style='color: #ef4444; font-weight: bold;'>[!] Booklet Complete — {err_count} Sequence Warning(s) Detected!</span>"
                )
                self._sync_compile_button_state()
            else:
                self.lbl_live_status.setText(
                    f"<span style='color: #22c55e; font-weight: bold;'>[OK] Booklet Complete — All {len(self.live_booklet_images)} Pages Sequence Verified OK!</span>"
                )
                self._sync_compile_button_state()
                if not getattr(self, "_suppress_dialogs", False):
                    QTimer.singleShot(400, self._maybe_prompt_booklet_completion_when_clean)
                elif auto_finalize:
                    QTimer.singleShot(600, lambda: self._compile_live_booklet(auto_finalize=True))

        worker.page_verified.connect(_on_batch_page_verified)
        worker.verification_finished.connect(_on_batch_finished)
        if not hasattr(self, '_active_live_workers'):
            self._active_live_workers = []
        self._active_live_workers.append(worker)
        worker.finished.connect(lambda: self._active_live_workers.remove(worker) if worker in self._active_live_workers else None)
        worker.start()

        # If headless test or sync mode, wait for worker completion
        if getattr(self, "_sync_batch_mode", False) or not self.isVisible():
            worker.wait()
            QApplication.processEvents()

    def _on_live_table_row_double_clicked(self, index):
        """Allows double-clicking any row in the live table to open the page correction workflow."""
        row = index.row()
        scan_idx = row + 1
        self.open_page_correction_workflow(target_page_idx=scan_idx)

    def _find_visual_duplicate_indices(
        self,
        max_row: int,
        image_path: str,
        det_page: Optional[int] = None,
        exclude_indices: Optional[set] = None,
    ) -> List[int]:
        """Returns all prior image indices (< max_row) that visually match image_path without conflicting OCR numbers."""
        images = list(getattr(self, "live_booklet_images", []) or [])
        if not images or not image_path or not os.path.exists(image_path):
            return []

        import cv2
        from czur_app.czur_image_processor import CZURImageProcessor

        curr_img = cv2.imread(image_path)
        if curr_img is None:
            return []

        fp_cache = getattr(self, "_live_dup_fingerprints", {})
        self._live_dup_fingerprints = fp_cache
        detected = list(getattr(self, "live_detected_pages", []) or [])
        path_meta = getattr(self, "_live_path_meta", {}) or {}
        curr_meta = path_meta.get(image_path, {})
        curr_side = curr_meta.get("page_side")
        curr_stem = curr_meta.get("spread_stem")
        if curr_side is None or curr_stem is None:
            inf_cs, inf_cst = CZURImageProcessor._infer_side_and_stem(image_path, explicit_side=curr_side)
            curr_side = curr_side or inf_cs
            curr_stem = curr_stem or inf_cst
        excl = exclude_indices or set()
        matches: List[int] = []

        for idx_p in range(min(max_row, len(images))):
            if idx_p in excl:
                continue
            prior_det = detected[idx_p] if idx_p < len(detected) else None
            # Never falsely pair two pages that have distinct known printed page numbers
            if det_page is not None and prior_det is not None and prior_det != det_page:
                continue
            p_src = images[idx_p]
            prev_meta = path_meta.get(p_src, {})
            prev_side = prev_meta.get("page_side")
            prev_stem = prev_meta.get("spread_stem")
            if prev_side is None or prev_stem is None:
                inf_ps, inf_pst = CZURImageProcessor._infer_side_and_stem(p_src, explicit_side=prev_side)
                prev_side = prev_side or inf_ps
                prev_stem = prev_stem or inf_pst
            if curr_stem and prev_stem and curr_stem == prev_stem:
                continue
            if curr_side and prev_side and curr_side != prev_side:
                continue
            fp = fp_cache.get(p_src)
            if fp is None and p_src and os.path.exists(p_src):
                p_img = cv2.imread(p_src)
                if p_img is not None:
                    fp = CZURImageProcessor.compute_frame_fingerprint(p_img)
                    fp_cache[p_src] = fp
            if fp is not None:
                is_match, _ = CZURImageProcessor.is_duplicate_scan_frame(curr_img, fp)
                if is_match:
                    matches.append(idx_p)
        return matches

    def _collect_duplicate_images_for_live_scan(
        self,
        row: int,
        det_page: Optional[int],
        is_visual: bool,
        current_path: str = "",
        curr_rows: Optional[set] = None,
        force_link_pairs: Optional[List[Tuple[int, int]]] = None,
    ) -> list:
        """Collects ALL original & duplicate occurrences across EVERY duplicated page in the live booklet."""
        images = list(getattr(self, "live_booklet_images", []) or [])
        if not images:
            return []
        tpl = self._get_active_template_config() if hasattr(self, "_get_active_template_config") else {}
        skip_count = int((tpl or {}).get("skip_pages", 1) or 0)
        detected = list(getattr(self, "live_detected_pages", []) or [])
        fp_cache = getattr(self, "_live_dup_fingerprints", {})
        self._live_dup_fingerprints = fp_cache

        path_meta = dict(getattr(self, "_live_path_meta", {}) or {})
        spread_groups = getattr(self, "_live_spread_groups", {}) or {}
        path_to_idx = {p: i for i, p in enumerate(images) if p}

        # Derive spread stem/side from _live_spread_groups when _live_path_meta was not explicitly set
        unique_spread_pairs: List[Tuple[int, int]] = []
        seen_spread_keys = set()
        for gp_paths in spread_groups.values():
            if len(gp_paths) == 2 and gp_paths[0] in path_to_idx and gp_paths[1] in path_to_idx:
                i0, i1 = path_to_idx[gp_paths[0]], path_to_idx[gp_paths[1]]
                if i0 != i1 and (i0, i1) not in seen_spread_keys:
                    seen_spread_keys.add((i0, i1))
                    unique_spread_pairs.append((i0, i1))
                    stem_val = f"spread_grp_{i0}_{i1}"
                    for pos_s, (sp, side_name) in enumerate(((gp_paths[0], "left"), (gp_paths[1], "right"))):
                        if sp not in path_meta:
                            path_meta[sp] = {"page_side": side_name, "spread_stem": stem_val}
                        else:
                            meta_copy = dict(path_meta[sp])
                            if not meta_copy.get("page_side"):
                                meta_copy["page_side"] = side_name
                            if not meta_copy.get("spread_stem"):
                                meta_copy["spread_stem"] = stem_val
                            path_meta[sp] = meta_copy

        active_curr_rows = set(curr_rows or set())
        if row is not None and 0 <= row < len(images):
            active_curr_rows.add(row)
            curr_p = current_path or images[row]
            for sp in spread_groups.get(curr_p, []):
                if sp in path_to_idx:
                    active_curr_rows.add(path_to_idx[sp])

        records = []
        for i, p_path in enumerate(images):
            s_idx = i + 1
            d_p = detected[i] if i < len(detected) else None
            if i == row and det_page is not None:
                d_p = det_page
            meta = path_meta.get(p_path, {})
            records.append({
                "scan_idx": s_idx,
                "image_path": current_path if (i == row and current_path) else p_path,
                "fingerprint": fp_cache.get(p_path),
                "detected_page": d_p,
                "is_cover": (s_idx <= skip_count),
                "is_current": (i in active_curr_rows),
                "page_side": meta.get("page_side"),
                "spread_stem": meta.get("spread_stem"),
            })

        links = list(force_link_pairs or [])
        entries = CZURImageProcessor.collect_all_duplicate_entries(
            records,
            force_link_pairs=links,
            spread_pairs=unique_spread_pairs,
        )

        # Persist cached fingerprints back
        for rec in records:
            if rec.get("fingerprint") is not None and rec.get("image_path"):
                fp_cache[rec["image_path"]] = rec["fingerprint"]
        return entries

    def _delete_live_preview_from_dialog(self, entry: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
        """Deletes one specific preview occurrence from Combine Preview and returns remaining duplicates."""
        s_idx = entry.get("scan_idx")
        target_path = str(entry.get("image_path") or "").strip()
        row_to_remove = None
        if isinstance(s_idx, int) and 1 <= s_idx <= len(self.live_booklet_images):
            row_to_remove = s_idx - 1
        elif target_path:
            norm_t = os.path.normcase(os.path.abspath(target_path))
            for idx_i, p_i in enumerate(self.live_booklet_images):
                if p_i and os.path.normcase(os.path.abspath(p_i)) == norm_t:
                    row_to_remove = idx_i
                    break
        if row_to_remove is not None:
            self._remove_live_page(row_to_remove + 1, for_rescan=False, sync_doc_manager=True)
            win = self.window()
            if win and hasattr(win, "gallery_view") and win.gallery_view:
                win.gallery_view.refresh_gallery(select_last=True, incremental=False)
            if win and hasattr(win, "refresh_sidebar_pages"):
                win.refresh_sidebar_pages(select_last=True, incremental=False)
            if win and hasattr(win, "_sync_inline_preview_after_pages_changed"):
                win._sync_inline_preview_after_pages_changed()
        return self._collect_duplicate_images_for_live_scan(row=-1, det_page=None, is_visual=True)

    def discard_pages_batch(self, scan_indices: List[int], for_rescan: bool = False, sync_doc_manager: bool = True):
        """Discards multiple duplicate scan indices (sorted descending) cleanly and updates PDF/rescan slot."""
        unique_desc = sorted({int(i) for i in (scan_indices or []) if isinstance(i, int) and i >= 1}, reverse=True)
        if not unique_desc:
            return
        lowest_idx = min(unique_desc)
        for idx_s in unique_desc:
            if 1 <= idx_s <= len(self.live_booklet_images):
                self._remove_live_page(idx_s, for_rescan=for_rescan, sync_doc_manager=sync_doc_manager)
        win = self.window()
        if win:
            if for_rescan:
                win._pending_rescan_insert_idx = max(0, min(lowest_idx - 1, len(self.live_booklet_images)))
                win._pending_rescan_page_num = lowest_idx
            if hasattr(win, "gallery_view") and win.gallery_view:
                win.gallery_view.refresh_gallery(select_last=True, incremental=False)
            if hasattr(win, "refresh_sidebar_pages"):
                win.refresh_sidebar_pages(select_last=True, incremental=False)
            if hasattr(win, "_sync_inline_preview_after_pages_changed"):
                win._sync_inline_preview_after_pages_changed()

    def _collect_spread_companion_items(self, current_path: str) -> List[Dict[str, Any]]:
        """Collects both halves (Left & Right) of the spread containing current_path for side-by-side display & joint discard."""
        images = list(getattr(self, "live_booklet_images", []) or [])
        if not images or not current_path:
            return []
        detected = list(getattr(self, "live_detected_pages", []) or [])
        path_meta = getattr(self, "_live_path_meta", {}) or {}
        spread_groups = getattr(self, "_live_spread_groups", {}) or {}
        norm_curr = os.path.normcase(os.path.abspath(current_path))
        comp_paths = list(spread_groups.get(current_path, []) or [])
        if len(comp_paths) < 2 and CZURImageProcessor is not None:
            curr_stem = (path_meta.get(current_path) or {}).get("spread_stem") or CZURImageProcessor._infer_side_and_stem(current_path)[1]
            if curr_stem:
                comp_paths = [
                    p for p in images
                    if p and ((path_meta.get(p) or {}).get("spread_stem") or CZURImageProcessor._infer_side_and_stem(p)[1]) == curr_stem
                ]
        if len(comp_paths) < 2:
            return []
        path_to_idx = {os.path.normcase(os.path.abspath(p)): i for i, p in enumerate(images) if p}
        if norm_curr not in path_to_idx:
            return []
        items = []
        for p in comp_paths:
            idx_r = path_to_idx.get(os.path.normcase(os.path.abspath(p)))
            if idx_r is None:
                continue
            s_idx = idx_r + 1
            det_p = detected[idx_r] if idx_r < len(detected) else None
            side = (path_meta.get(p) or {}).get("page_side") or (CZURImageProcessor._infer_side_and_stem(p)[0] if CZURImageProcessor else None)
            prefix = f"Page {det_p} • " if det_p is not None else (f"{side.title()} • " if side else "")
            items.append({
                "scan_idx": s_idx,
                "image_path": p,
                "label": f"{prefix}Scan #{s_idx}",
                "detected_page": det_p,
                "page_side": side,
            })
        items.sort(key=lambda d: int(d["scan_idx"]))
        return items if len(items) >= 2 else []

    def show_sequence_correction_dialog(self, data: dict, parent: Optional[QWidget] = None):
        """Displays interactive sequence correction dialog (queuing simultaneous split-spread alerts)."""
        win = self.window()
        is_visible = (win and win.isVisible()) if win else self.isVisible()
        if getattr(self, "_suppress_dialogs", False) or not is_visible:
            return

        if getattr(self, "_correction_dialog_active", False):
            if not hasattr(self, "_pending_correction_queue"):
                self._pending_correction_queue = []
            img_p = data.get("image_path", "")
            if not any(q[0].get("image_path") == img_p and q[0].get("scan_idx") == data.get("scan_idx") for q in self._pending_correction_queue):
                self._pending_correction_queue.append((dict(data), parent))
            return

        self._correction_dialog_active = True
        try:
            from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

            tpl = self._get_active_template_config()
            pno_roi = tpl.get("page_no_position")
            r_pno_roi = tpl.get("right_page_no_position")

            row = int(data.get("row", max(0, data.get("scan_idx", 1) - 1)))
            dup_images = data.get("duplicate_images")
            if data.get("seq_error_type") == "DUPLICATE" and not dup_images:
                dup_images = self._collect_duplicate_images_for_live_scan(
                    row=row,
                    det_page=data.get("det_page"),
                    is_visual=True,
                    current_path=data.get("image_path", ""),
                )
                if dup_images:
                    data["duplicate_images"] = dup_images
            elif not dup_images and data.get("seq_error_type") in ("UNDETECTED", "MISMATCH", "JUMP", "OUT_OF_RANGE"):
                fallback_dups = self._collect_duplicate_images_for_live_scan(
                    row=row,
                    det_page=data.get("det_page"),
                    is_visual=True,
                    current_path=data.get("image_path", ""),
                )
                cur_s_idx = int(data.get("scan_idx", row + 1))
                if len(fallback_dups) >= 2 and any(
                    d.get("scan_idx") == cur_s_idx or d.get("is_current") for d in fallback_dups
                ):
                    dup_images = fallback_dups
                    data["duplicate_images"] = dup_images
                    data["seq_error_type"] = "DUPLICATE"
                    pair_notes = [
                        f"Scan #{d['scan_idx']} = Scan #{d['duplicate_of_scan_idx']}"
                        for d in dup_images
                        if d.get("is_duplicate") and d.get("duplicate_of_scan_idx") is not None
                    ]
                    if pair_notes:
                        data["status"] = f"✖ Duplicate Scan Detected [{', '.join(pair_notes[:4])}]"

            spread_items = data.get("spread_batch_items")
            if not dup_images and not spread_items and data.get("seq_error_type") in ("JUMP", "MISMATCH", "OUT_OF_RANGE", "UNDETECTED"):
                spread_items = self._collect_spread_companion_items(data.get("image_path", ""))
                if spread_items:
                    data["spread_batch_items"] = spread_items

            dialog_parent = parent or self.window() or self
            dlg = SequenceCorrectionDialog(
                image_path=data.get("image_path", ""),
                scan_idx=data.get("scan_idx", 1),
                total_exp=data.get("total_exp", 32),
                expected_page=data.get("exp_page"),
                detected_page=data.get("det_page"),
                raw_text=data.get("raw_text", ""),
                confidence=data.get("conf", 0.0),
                status=data.get("status", ""),
                seq_error_type=data.get("seq_error_type", "ERROR"),
                page_no_roi=pno_roi,
                right_page_no_roi=r_pno_roi,
                template_config=tpl,
                parent=dialog_parent,
                duplicate_images=dup_images,
                on_delete_preview_callback=self._delete_live_preview_from_dialog,
                spread_batch_items=spread_items,
            )
            self._active_seq_correction_dialog = dlg
            res = dlg.exec()
            if res == QDialog.DialogCode.Accepted:
                scan_idx = data.get("scan_idx", 1)
                is_dup_action = (data.get("seq_error_type") == "DUPLICATE" or dlg.is_duplicate_comparison)
                spread_discard_indices = dlg.get_discard_spread_indices()
                if dlg.result_action == "CORRECT":
                    self.apply_manual_page_correction(scan_idx, dlg.corrected_page_number)
                elif dlg.result_action == "SPLIT":
                    self.split_and_apply_two_pages(scan_idx, dlg.split_left_page, dlg.split_right_page)
                elif dlg.result_action == "CORRECT_SPREAD":
                    self.apply_manual_spread_correction(scan_idx, dlg.split_left_page, dlg.split_right_page)
                elif dlg.result_action == "RESCAN":
                    if is_dup_action:
                        self.discard_pages_batch(dlg.get_discard_duplicate_indices(), for_rescan=True)
                    elif len(spread_discard_indices) >= 2:
                        self.discard_pages_batch(spread_discard_indices, for_rescan=True)
                    else:
                        self.discard_and_rescan_page(scan_idx)
                elif dlg.result_action == "DISCARD":
                    if is_dup_action:
                        self.discard_pages_batch(dlg.get_discard_duplicate_indices(), for_rescan=False)
                    elif len(spread_discard_indices) >= 2:
                        self.discard_pages_batch(spread_discard_indices, for_rescan=False)
                    else:
                        self.discard_page(scan_idx)
                elif dlg.result_action == "RESOLVED_BY_DELETE":
                    self.lbl_live_status.setText(
                        "<span style='color: #22c55e; font-weight: bold;'>[OK] Duplicate preview removed — no duplicate pages remaining.</span>"
                    )
                elif dlg.result_action == "RECAPTURE":
                    if hasattr(dlg, "recaptured_image_path") and dlg.recaptured_image_path:
                        self.replace_booklet_page(scan_idx, dlg.recaptured_image_path)
                    else:
                        QTimer.singleShot(100, lambda idx=scan_idx: self.open_page_correction_workflow(target_page_idx=idx))
                elif dlg.result_action == "FULL_WORKFLOW":
                    QTimer.singleShot(100, lambda idx=scan_idx: self.open_page_correction_workflow(target_page_idx=idx))
                elif dlg.result_action == "IGNORE":
                    self.accept_page_warning(scan_idx)
        finally:
            self._active_seq_correction_dialog = None
            self._correction_dialog_active = False
            self._sync_compile_button_state()
            handled_curr_paths = {
                os.path.normcase(os.path.abspath(d["image_path"]))
                for d in ((data.get("duplicate_images") or []) if data.get("duplicate_images") else (data.get("spread_batch_items") or []))
                if (d.get("is_current", True) if not data.get("duplicate_images") else d.get("is_current")) and d.get("image_path")
            }
            pending_q = getattr(self, "_pending_correction_queue", None)
            if pending_q:
                images = list(getattr(self, "live_booklet_images", []) or [])
                while pending_q:
                    next_d, next_parent = pending_q.pop(0)
                    next_img = next_d.get("image_path", "")
                    if next_img and os.path.normcase(os.path.abspath(next_img)) in handled_curr_paths:
                        continue
                    if images and next_img and next_img in images:
                        new_row = images.index(next_img)
                        next_d["row"] = new_row
                        next_d["scan_idx"] = new_row + 1
                        if next_d.get("seq_error_type") == "DUPLICATE":
                            next_d["duplicate_images"] = self._collect_duplicate_images_for_live_scan(
                                row=new_row,
                                det_page=next_d.get("det_page"),
                                is_visual=True,
                                current_path=next_img,
                            )
                        QTimer.singleShot(50, lambda nd=next_d, np_=next_parent: self.show_sequence_correction_dialog(nd, parent=np_))
                        break

    def apply_manual_page_correction(self, scan_idx: int, corrected_page: int):
        """Applies manual page number override to live session, clearing sequence error."""
        row = scan_idx - 1
        if not hasattr(self, "live_detected_pages"):
            self.live_detected_pages = []
        while len(self.live_detected_pages) < scan_idx:
            self.live_detected_pages.append(None)
        self.live_detected_pages[row] = corrected_page

        # Clear error from history
        if hasattr(self, "live_sequence_errors"):
            self.live_sequence_errors = [e for e in self.live_sequence_errors if e.get("scan_idx") != scan_idx]

        # Update table row
        if row < self.table_live_pages.rowCount():
            self.table_live_pages.setItem(row, 1, QTableWidgetItem(f"{corrected_page} (Corrected)"))
            st_item = QTableWidgetItem(f"[OK] Corrected: Page {corrected_page}")
            st_item.setForeground(QColor("#22c55e"))
            f = st_item.font()
            f.setBold(True)
            st_item.setFont(f)
            self.table_live_pages.setItem(row, 4, st_item)

        self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>[OK] Page {scan_idx} manually corrected to Page {corrected_page}</span>")

        # Emit updated analysis event to synchronize MainWindow banner & status
        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        data_update = {
            "row": row,
            "scan_idx": scan_idx,
            "det_page": corrected_page,
            "exp_page": corrected_page,
            "raw_text": f"Manual Override: {corrected_page}",
            "conf": 1.0,
            "status": f"[OK] Manually corrected to Page {corrected_page}",
            "is_seq_valid": True,
            "seq_error_type": None,
            "total_exp": total_exp,
            "image_path": self.live_booklet_images[row] if row < len(self.live_booklet_images) else ""
        }
        if hasattr(self, "_live_page_data"):
            self._live_page_data[scan_idx] = data_update
        self._sync_compile_button_state()
        self.live_session_page_analyzed.emit(data_update)

    def split_and_apply_two_pages(self, scan_idx: int, left_page: int, right_page: int):
        """Splits the double-page spread at scan_idx into Left and Right pages and updates booklet."""
        row = scan_idx - 1
        if not (0 <= row < len(self.live_booklet_images)):
            return

        orig_path = self.live_booklet_images[row]
        if not (cv2 is not None and os.path.exists(orig_path)):
            return

        try:
            img = cv2.imdecode(np.fromfile(orig_path, dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return

            left_img, right_img = CZURImageProcessor.split_facing_pages(img)
            base, ext = os.path.splitext(orig_path)
            left_path = f"{base}_pL{ext}"
            right_path = f"{base}_pR{ext}"
            cv2.imwrite(left_path, left_img)
            cv2.imwrite(right_path, right_img)

            # Replace row with Left Page, insert Right Page after it
            self.live_booklet_images[row] = left_path
            self.live_booklet_images.insert(row + 1, right_path)

            if hasattr(self, "_live_session_pdf_images"):
                if row < len(self._live_session_pdf_images):
                    self._live_session_pdf_images[row] = left_path
                    self._live_session_pdf_images.insert(row + 1, right_path)

            if not hasattr(self, "live_detected_pages"):
                self.live_detected_pages = []
            while len(self.live_detected_pages) < scan_idx:
                self.live_detected_pages.append(None)
            self.live_detected_pages[row] = left_page
            self.live_detected_pages.insert(row + 1, right_page)

            # Clear errors for this scan
            if hasattr(self, "live_sequence_errors"):
                self.live_sequence_errors = [e for e in self.live_sequence_errors if e.get("scan_idx") != scan_idx]

            # Update table: Left page at row, insert new row for Right page
            self.table_live_pages.setItem(row, 0, QTableWidgetItem(f"Page {row + 1}"))
            if left_page == 0:
                self.table_live_pages.setItem(row, 1, QTableWidgetItem("Cover (Inside)"))
                self.table_live_pages.setItem(row, 2, QTableWidgetItem("Inside Cover (Notice / Unnumbered)"))
                st_l = QTableWidgetItem("[OK] Inside Cover (Skipped)")
                st_l.setForeground(QColor("#0f766e"))
                self.table_live_pages.setItem(row, 4, st_l)
            else:
                self.table_live_pages.setItem(row, 1, QTableWidgetItem(f"{left_page} (Split L)"))
                self.table_live_pages.setItem(row, 2, QTableWidgetItem(f"Facing Spread Left -> Page {left_page}"))
                st_l = QTableWidgetItem(f"[OK] Page {left_page} (Split)")
                st_l.setForeground(QColor("#22c55e"))
                self.table_live_pages.setItem(row, 4, st_l)

            # Insert new row for Right Page
            self.table_live_pages.insertRow(row + 1)
            self.table_live_pages.setItem(row + 1, 0, QTableWidgetItem(f"Page {row + 2}"))
            self.table_live_pages.setItem(row + 1, 1, QTableWidgetItem(f"{right_page} (Split R)"))
            self.table_live_pages.setItem(row + 1, 2, QTableWidgetItem(f"Facing Spread Right -> Page {right_page}"))
            self.table_live_pages.setItem(row + 1, 3, QTableWidgetItem("-"))
            st_r = QTableWidgetItem(f"[OK] Page {right_page} (Split)")
            st_r.setForeground(QColor("#22c55e"))
            self.table_live_pages.setItem(row + 1, 4, st_r)
            self.table_live_pages.setItem(row + 1, 5, QTableWidgetItem("[OK] Included"))

            # Re-index remaining rows
            for r in range(self.table_live_pages.rowCount()):
                self.table_live_pages.setItem(r, 0, QTableWidgetItem(f"Page {r + 1}"))

            tpl = self._get_active_template_config()
            total_exp = int(tpl.get("total_pages", 32))
            cur_count = len(self.live_booklet_images)
            self.lbl_live_counter.setText(f"<b>Progress:</b> {cur_count} / {total_exp} Pages")
            if left_page == 0:
                self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>[OK] Spread split into Inside Cover and Page {right_page}!</span>")
            else:
                self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>[OK] Spread split into Page {left_page} and Page {right_page}!</span>")

            # Asynchronously rebuild draft on-the-go PDF with both pages
            session_path = getattr(self, "_live_session_pdf_path", None)
            pdf_imgs = getattr(self, "_live_session_pdf_images", None) or self.live_booklet_images
            if session_path and pdf_imgs:
                try:
                    bc_cfg = self._get_active_barcode_config()
                    skip_bright = (
                        {p.processed_path for p in self.doc_manager.pages if getattr(p, "template_brightness_applied", False)}
                        if getattr(self, "doc_manager", None) else set()
                    )
                    pdf_worker = LivePdfWorker(
                        image_paths=list(pdf_imgs),
                        output_pdf_path=session_path,
                        row=row + 1,
                        scan_idx=cur_count,
                        template_config=tpl,
                        barcode_config=bc_cfg,
                        skip_brightness_paths=skip_bright
                    )
                    pdf_worker.pdf_completed.connect(self._on_live_pdf_completed)
                    if not hasattr(self, '_active_pdf_workers'):
                        self._active_pdf_workers = []
                    self._active_pdf_workers.append(pdf_worker)
                    pdf_worker.finished.connect(
                        lambda: self._active_pdf_workers.remove(pdf_worker) if pdf_worker in self._active_pdf_workers else None
                    )
                    pdf_worker.start()
                except Exception as e:
                    logger.warning(f"Draft PDF rebuild error on split: {e}")

            # Emit updated analysis event
            data_update = {
                "row": row,
                "scan_idx": scan_idx,
                "det_page": left_page,
                "exp_page": left_page,
                "status": f"[OK] Split into Pages {left_page} & {right_page}",
                "is_seq_valid": True,
                "seq_error_type": None,
                "total_exp": total_exp,
                "image_path": left_path
            }
            if hasattr(self, "_live_page_data"):
                self._live_page_data[scan_idx] = data_update
            self._sync_compile_button_state()
            self.live_session_page_analyzed.emit(data_update)

        except Exception as e:
            logger.exception("Failed to split double-page spread")

    def apply_manual_spread_correction(self, scan_idx: int, left_page: int, right_page: int):
        """Records dual page numbers on a spread image without splitting physical file."""
        row = scan_idx - 1
        if not hasattr(self, "live_detected_pages"):
            self.live_detected_pages = []
        while len(self.live_detected_pages) < scan_idx:
            self.live_detected_pages.append(None)
        self.live_detected_pages[row] = right_page

        # Clear errors for this scan
        if hasattr(self, "live_sequence_errors"):
            self.live_sequence_errors = [e for e in self.live_sequence_errors if e.get("scan_idx") != scan_idx]

        if row < self.table_live_pages.rowCount():
            self.table_live_pages.setItem(row, 1, QTableWidgetItem(f"{left_page} & {right_page} (Spread)"))
            st_item = QTableWidgetItem(f"[OK] Spread: Pages {left_page} & {right_page}")
            st_item.setForeground(QColor("#22c55e"))
            f = st_item.font()
            f.setBold(True)
            st_item.setFont(f)
            self.table_live_pages.setItem(row, 4, st_item)

        self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>Scan #{scan_idx} verified as Spread Pages {left_page} & {right_page}</span>")

        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        data_update = {
            "row": row,
            "scan_idx": scan_idx,
            "det_page": right_page,
            "exp_page": right_page,
            "raw_text": f"Spread Pages: {left_page} & {right_page}",
            "conf": 1.0,
            "status": f"Verified as Spread Pages {left_page} & {right_page}",
            "is_seq_valid": True,
            "seq_error_type": None,
            "total_exp": total_exp,
            "image_path": self.live_booklet_images[row] if row < len(self.live_booklet_images) else ""
        }
        if hasattr(self, "_live_page_data"):
            self._live_page_data[scan_idx] = data_update
        self._sync_compile_button_state()
        self.live_session_page_analyzed.emit(data_update)

    def replace_booklet_page(self, page_idx: int, new_image_path: str) -> dict:
        """
        Replaces a previously scanned incorrect/blurred page with a newly captured image:
        - In-place replacement at index (page_idx - 1), preserving total page count & order.
        - Re-runs OCR and page-number validation on the new image.
        - Updates booklet's draft on-the-go PDF with the corrected page.
        - Updates the live table and internal tracking structures.
        """
        row = page_idx - 1
        if not (0 <= row < len(self.live_booklet_images)):
            logger.warning(f"replace_booklet_page: index {page_idx} out of range (total {len(self.live_booklet_images)})")
            return {}

        # 1. In-place replacement
        self.live_booklet_images[row] = new_image_path
        if hasattr(self, "_live_session_pdf_images") and row < len(self._live_session_pdf_images):
            self._live_session_pdf_images[row] = new_image_path

        # 2. Re-run OCR & Sequence Validation
        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        skip_count = int(tpl.get("skip_pages", 1))
        prev_pages = [p for i, p in enumerate(getattr(self, "live_detected_pages", [])) if i < row and p is not None]

        seq_res = PageNumberValidator.validate_page_sequence_on_scan(
            image_input=new_image_path,
            scan_idx=page_idx,
            template_config=tpl,
            previous_detected_pages=prev_pages
        )

        det_page = seq_res.get("detected_page")
        if not hasattr(self, "live_detected_pages"):
            self.live_detected_pages = []
        while len(self.live_detected_pages) <= row:
            self.live_detected_pages.append(None)
        self.live_detected_pages[row] = det_page

        # Candidate barcode check if page 1
        if page_idx == 1 and bool(tpl.get("has_barcode", True)):
            try:
                bc_res = BarcodeReader.read_barcode_from_image(new_image_path, roi=tpl.get("barcode_dimensions"))
                if bc_res.get("success"):
                    self.live_candidate_barcode = bc_res.get("barcode")
                    self.lbl_live_status.setText(f"<b>Active Booklet:</b> {self.live_candidate_barcode}")
            except Exception:
                pass

        # 3. Update Sequence Errors
        if hasattr(self, "live_sequence_errors"):
            self.live_sequence_errors = [e for e in self.live_sequence_errors if e.get("scan_idx") != page_idx]
            if not seq_res.get("is_seq_valid", True):
                self.live_sequence_errors.append(seq_res)

        # 4. Update Live Table Row
        if row < self.table_live_pages.rowCount():
            self.table_live_pages.setItem(row, 1, QTableWidgetItem(str(det_page) if det_page is not None else "-"))
            self.table_live_pages.setItem(row, 2, QTableWidgetItem(seq_res.get("raw_text", "")))
            conf_val = seq_res.get("confidence", 0.0)
            self.table_live_pages.setItem(row, 3, QTableWidgetItem(f"{conf_val:.2f}" if conf_val > 0 else "-"))

            st_text = f"[OK] Replaced: Page {det_page}" if seq_res.get("is_seq_valid") else f"[!] {seq_res.get('status', 'Warning')}"
            st_item = QTableWidgetItem(st_text)
            if seq_res.get("is_seq_valid"):
                st_item.setForeground(QColor("#22c55e"))
            else:
                st_item.setForeground(QColor("#ef4444"))
            f = st_item.font()
            f.setBold(True)
            st_item.setFont(f)
            self.table_live_pages.setItem(row, 4, st_item)

        # 5. Cache page data
        if not hasattr(self, "_live_page_data"):
            self._live_page_data = {}
        seq_res["row"] = row
        seq_res["scan_idx"] = page_idx
        seq_res["image_path"] = new_image_path
        self._live_page_data[page_idx] = seq_res
        self._sync_compile_button_state()

        # 6. Rebuild draft PDF asynchronously with replaced page
        session_path = getattr(self, "_live_session_pdf_path", None)
        pdf_imgs = getattr(self, "_live_session_pdf_images", None) or self.live_booklet_images
        if session_path and pdf_imgs:
            try:
                bc_cfg = self._get_active_barcode_config()
                skip_bright = (
                    {p.processed_path for p in self.doc_manager.pages if getattr(p, "template_brightness_applied", False)}
                    if getattr(self, "doc_manager", None) else set()
                )
                pdf_worker = LivePdfWorker(
                    image_paths=list(pdf_imgs),
                    output_pdf_path=session_path,
                    row=row,
                    scan_idx=len(pdf_imgs),
                    template_config=tpl,
                    barcode_config=bc_cfg,
                    skip_brightness_paths=skip_bright
                )
                pdf_worker.pdf_completed.connect(self._on_live_pdf_completed)
                if not hasattr(self, '_active_pdf_workers'):
                    self._active_pdf_workers = []
                self._active_pdf_workers.append(pdf_worker)
                pdf_worker.finished.connect(
                    lambda: self._active_pdf_workers.remove(pdf_worker) if pdf_worker in self._active_pdf_workers else None
                )
                pdf_worker.start()
            except Exception as e:
                logger.warning(f"LivePdfWorker error on replace: {e}")

        # 7. Notify listeners & update UI
        self.live_session_page_analyzed.emit(seq_res)
        self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>[OK] Page {page_idx} replaced and re-validated!</span>")
        self._update_live_config_banner()
        win = self.window()
        if win and hasattr(win, "refresh_sidebar_pages"):
            win.refresh_sidebar_pages(select_last=False, incremental=False)
        if win and hasattr(win, "_sync_inline_preview_after_pages_changed"):
            win._sync_inline_preview_after_pages_changed()
        return seq_res

    def open_page_correction_workflow(self, target_page_idx: Optional[int] = None):
        """
        Launches the dedicated Page Correction Workflow Dialog.
        Allows the operator to select a page, capture from scanner, preview, accept, and finalize.
        """
        win = self.window()
        is_visible = (win and win.isVisible()) if win else self.isVisible()
        if getattr(self, "_correction_dialog_active", False) or getattr(self, "_suppress_dialogs", False) or not is_visible:
            return
        if not self.live_booklet_images:
            QMessageBox.information(self, "No Pages", "No scanned pages in the current booklet to correct.")
            return

        self._correction_dialog_active = True
        try:
            from czur_app.ui.booklet_completion_dialog import PageCorrectionWorkflowDialog

            tpl = self._get_active_template_config()
            bc_cfg = self._get_active_barcode_config()
            cand_bc = getattr(self, "live_candidate_barcode", "")
            mw = self.window() or self.parent()

            dlg = PageCorrectionWorkflowDialog(
                live_booklet_images=self.live_booklet_images,
                live_detected_pages=getattr(self, "live_detected_pages", []),
                live_sequence_errors=getattr(self, "live_sequence_errors", []),
                template_config=tpl,
                barcode_config=bc_cfg,
                candidate_barcode=cand_bc,
                main_window=mw,
                parent=self.window() or self
            )

            if target_page_idx is not None:
                c_idx = dlg.combo_page_select.findData(target_page_idx)
                if c_idx >= 0:
                    dlg.combo_page_select.setCurrentIndex(c_idx)

            if hasattr(dlg, "page_corrected"):
                dlg.page_corrected.connect(self.replace_booklet_page)
            elif hasattr(dlg, "page_replaced"):
                dlg.page_replaced.connect(self.replace_booklet_page)
            if hasattr(dlg, "page_deleted"):
                dlg.page_deleted.connect(lambda scan_idx: self.discard_page(scan_idx, sync_doc_manager=True))
            res = dlg.exec()
            if res == QDialog.DialogCode.Accepted:
                # Operator confirmed final booklet from the correction workflow -> finalize!
                self._compile_live_booklet(auto_finalize=True)
        finally:
            self._correction_dialog_active = False

    def _show_booklet_ocr_completion_dialog(self):
        """
        Displays the Answer Booklet Post-Scanning OCR Page Correction Dialog once all pages finish OCR.
        Shows all scanned pages with their detected numbers, visual indicators (Valid, Mismatch, Duplicate,
        Missing, Unreadable), high-resolution preview, and recapture/retake/replace capabilities.
        Allows confirming & generating PDF or staying in correction.
        """
        win = self.window()
        is_visible = (win and win.isVisible()) if win else self.isVisible()
        if getattr(self, "_completion_dialog_active", False) or getattr(self, "_suppress_dialogs", False) or not is_visible:
            return
        if not self.live_booklet_images:
            return

        self._completion_dialog_active = True
        try:
            from czur_app.ui.booklet_completion_dialog import (
                BookletCompletionDialog,
                PostScanningCorrectionDialog,
            )

            tpl = self._get_active_template_config()
            bc_cfg = self._get_active_barcode_config()
            scanned = len(self.live_booklet_images)
            total_exp = int(tpl.get("total_pages", scanned) or scanned)
            cand_bc = getattr(self, "live_candidate_barcode", "") or f"BOOKLET_{scanned}P"
            proj_name = self.combo_project_select.currentText() if hasattr(self, "combo_project_select") else ""
            paper_name = self.combo_paper_code.currentText() if hasattr(self, "combo_paper_code") else ""
            mw = getattr(self, "main_window", None) or (self.parent() if callable(getattr(self, "parent", None)) else None) or self.window()

            comp_dlg = BookletCompletionDialog(
                booklet_id=cand_bc,
                total_pages=total_exp,
                scanned_pages=scanned,
                sequence_errors=getattr(self, "live_sequence_errors", []),
                project_name=proj_name,
                paper_name=paper_name,
                parent=self.window() or self,
            )
            if comp_dlg.exec() != QDialog.DialogCode.Accepted:
                return
            if comp_dlg.chosen_action == "CONFIRM":
                self._compile_live_booklet(auto_finalize=True)
                return

            dlg = PostScanningCorrectionDialog(
                live_booklet_images=self.live_booklet_images,
                live_detected_pages=getattr(self, "live_detected_pages", []),
                live_sequence_errors=getattr(self, "live_sequence_errors", []),
                template_config=tpl,
                barcode_config=bc_cfg,
                candidate_barcode=cand_bc,
                project_name=proj_name,
                paper_name=paper_name,
                main_window=mw,
                parent=self.window() or self
            )
            dlg.page_replaced.connect(self.replace_booklet_page)
            if hasattr(dlg, "page_deleted"):
                dlg.page_deleted.connect(lambda scan_idx: self.discard_page(scan_idx, sync_doc_manager=True))
            res = dlg.exec()
            if res == QDialog.DialogCode.Accepted:
                if dlg.chosen_action == "CONFIRM":
                    self._compile_live_booklet(auto_finalize=True)
                elif dlg.chosen_action == "CORRECT":
                    pass
        finally:
            self._completion_dialog_active = False
            self._sync_compile_button_state()

    def discard_page(self, scan_idx: int, sync_doc_manager: bool = True):
        """Only discards the specified scanned page and updates the draft booklet without prompting for rescan."""
        self._remove_live_page(scan_idx, for_rescan=False, sync_doc_manager=sync_doc_manager)

    def discard_and_rescan_page(self, scan_idx: int, sync_doc_manager: bool = True):
        """Discards the specified scanned page and rebuilds the draft on-the-go PDF so operator can rescan."""
        self._remove_live_page(scan_idx, for_rescan=True, sync_doc_manager=sync_doc_manager)

    def _remove_live_page(self, scan_idx: int, for_rescan: bool = True, sync_doc_manager: bool = True):
        """Removes the specified scanned page from live state, gallery, and draft PDF."""
        row = scan_idx - 1
        if 0 <= row < len(self.live_booklet_images):
            self.live_booklet_images.pop(row)

        if hasattr(self, "_live_session_pdf_images") and 0 <= row < len(self._live_session_pdf_images):
            self._live_session_pdf_images.pop(row)

        if hasattr(self, "live_sequence_errors"):
            reindexed_errs = []
            for e in self.live_sequence_errors:
                e_idx = e.get("scan_idx")
                if e_idx == scan_idx:
                    continue
                if isinstance(e_idx, int) and e_idx > scan_idx:
                    e = dict(e)
                    e["scan_idx"] = e_idx - 1
                reindexed_errs.append(e)
            self.live_sequence_errors = reindexed_errs

        if hasattr(self, "_live_page_data") and isinstance(self._live_page_data, dict):
            new_page_data = {}
            for k, v in self._live_page_data.items():
                if k == scan_idx:
                    continue
                new_k = (k - 1) if (isinstance(k, int) and k > scan_idx) else k
                new_page_data[new_k] = v
            self._live_page_data = new_page_data

        if hasattr(self, "live_detected_pages") and 0 <= row < len(self.live_detected_pages):
            self.live_detected_pages.pop(row)
        if hasattr(self, "_live_page_data") and isinstance(self._live_page_data, dict):
            if not hasattr(self, "live_detected_pages"):
                self.live_detected_pages = []
            while len(self.live_detected_pages) < len(self.live_booklet_images):
                self.live_detected_pages.append(None)
            for k, v in self._live_page_data.items():
                if isinstance(k, int) and 1 <= k <= len(self.live_detected_pages) and isinstance(v, dict) and "det_page" in v:
                    self.live_detected_pages[k - 1] = None if v.get("is_skipped", False) else v.get("det_page")

        # Remove row from live table and re-index remaining rows if any
        if row < self.table_live_pages.rowCount():
            self.table_live_pages.removeRow(row)

        for r in range(self.table_live_pages.rowCount()):
            self.table_live_pages.setItem(r, 0, QTableWidgetItem(f"Page {r + 1}"))

        # If doc_manager still has this page in project gallery, remove it as well
        if sync_doc_manager and hasattr(self, "doc_manager") and self.doc_manager:
            if row < len(self.doc_manager.pages):
                self.doc_manager.delete_page(row)

        if hasattr(self, "_sync_compile_button_state"):
            self._sync_compile_button_state()
        elif hasattr(self, "btn_compile_live"):
            self.btn_compile_live.setEnabled(bool(self.live_booklet_images))
        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        cur_count = len(self.live_booklet_images)
        self.lbl_live_counter.setText(f"<b>Progress:</b> {cur_count} / {total_exp} Pages")
        if for_rescan:
            self.lbl_live_status.setText(f"<span style='color: #f59e0b; font-weight: bold;'>Page {scan_idx} discarded. Place correct page and scan.</span>")
        else:
            self.lbl_live_status.setText(f"<span style='color: #dc2626; font-weight: bold;'>Page {scan_idx} discarded.</span>")

        # Asynchronously regenerate the draft on-the-go PDF without the discarded page
        session_path = getattr(self, "_live_session_pdf_path", None)
        if session_path and hasattr(self, "_live_session_pdf_images"):
            if self._live_session_pdf_images:
                try:
                    bc_cfg = self._get_active_barcode_config()
                    skip_bright = (
                        {p.processed_path for p in self.doc_manager.pages if getattr(p, "template_brightness_applied", False)}
                        if getattr(self, "doc_manager", None) else set()
                    )
                    gen = getattr(self, "_live_booklet_generation", 0)
                    pdf_worker = LivePdfWorker(
                        image_paths=list(self._live_session_pdf_images),
                        output_pdf_path=session_path,
                        row=cur_count - 1,
                        scan_idx=cur_count,
                        template_config=tpl,
                        barcode_config=bc_cfg,
                        skip_brightness_paths=skip_bright
                    )
                    pdf_worker.pdf_completed.connect(lambda d, g=gen: self._on_live_pdf_completed(d, generation=g))
                    if not hasattr(self, '_active_pdf_workers'):
                        self._active_pdf_workers = []
                    self._active_pdf_workers.append(pdf_worker)
                    pdf_worker.finished.connect(
                        lambda: self._active_pdf_workers.remove(pdf_worker) if pdf_worker in self._active_pdf_workers else None
                    )
                    pdf_worker.start()
                except Exception as e:
                    self.lbl_live_pdf_status.setText(f"PDF re-slice error: {e}")
            else:
                try:
                    if os.path.exists(session_path):
                        os.remove(session_path)
                except Exception:
                    pass
                self.lbl_live_pdf_status.setText("Draft PDF cleared (0 pages remaining).")

        # Notify MainWindow
        win = self.window()
        if win and hasattr(win, "_clear_last_scan_fingerprint"):
            win._clear_last_scan_fingerprint()
        if win and for_rescan:
            win._pending_rescan_insert_idx = min(row, len(self.live_booklet_images))
            win._pending_rescan_page_num = scan_idx
        if hasattr(win, "lbl_banner_detail"):
            if for_rescan:
                win.lbl_banner_detail.setText(
                    f"<span style='color: #f59e0b; font-weight: bold;'>Page {scan_idx} Discarded:</span> "
                    f"Please place the correct page on the scanner ({cur_count}/{total_exp} scanned)."
                )
                if hasattr(win, "status_bar") and win.status_bar:
                    win.status_bar.showMessage(f"Page {scan_idx} discarded for rescan. Please capture the correct page.", 6000)
            else:
                win.lbl_banner_detail.setText(
                    f"<b>PDF On-The-Go:</b> <b style='color: #0f766e;'>{cur_count} / {total_exp}</b> pages scanned  •  "
                    f"<span style='color: #dc2626;'>Page {scan_idx} Discarded</span>"
                )
                if hasattr(win, "status_bar") and win.status_bar:
                    win.status_bar.showMessage(f"Page {scan_idx} discarded.", 4000)
            if hasattr(win, "btn_banner_correct"):
                win.btn_banner_correct.setVisible(False)
        if hasattr(win, "gallery_view") and win.gallery_view:
            win.gallery_view.refresh_gallery(select_last=False, incremental=False)
        if win and hasattr(win, "refresh_sidebar_pages"):
            win.refresh_sidebar_pages(select_last=False, incremental=False)
            if len(getattr(win.doc_manager, "pages", [])) > 0:
                next_sel = min(row, len(win.doc_manager.pages) - 1)
                if hasattr(win, "sidebar_page_list") and 0 <= next_sel < win.sidebar_page_list.count():
                    win.sidebar_page_list.setCurrentRow(next_sel)
                if getattr(win, "_inline_preview_idx", -1) >= 0:
                    win._inline_preview_idx = next_sel
        if win and hasattr(win, "_sync_inline_preview_after_pages_changed"):
            win._sync_inline_preview_after_pages_changed()

    def accept_page_warning(self, scan_idx: int):
        """Operator explicitly overrides and accepts warning without altering page image or PDF."""
        row = scan_idx - 1
        if hasattr(self, "live_sequence_errors"):
            self.live_sequence_errors = [e for e in self.live_sequence_errors if e.get("scan_idx") != scan_idx]

        if row < self.table_live_pages.rowCount():
            st_item = QTableWidgetItem("Accepted (Warning Overridden)")
            st_item.setForeground(QColor("#f59e0b"))
            self.table_live_pages.setItem(row, 4, st_item)

        self.lbl_live_status.setText(f"<span style='color: #f59e0b;'>Page {scan_idx} sequence warning accepted by operator</span>")

        win = self.window()
        if hasattr(win, "lbl_banner_detail"):
            tpl = self._get_active_template_config()
            total_exp = int(tpl.get("total_pages", 32))
            win.lbl_banner_detail.setText(
                f"<b>PDF On-The-Go:</b> {scan_idx} / {total_exp} pages scanned  •  "
                f"<span style='color: #f59e0b;'>Page {scan_idx} Warning Accepted</span>"
            )
            if hasattr(win, "btn_banner_correct"):
                win.btn_banner_correct.setVisible(False)
            win.status_bar.showMessage(f"Page {scan_idx} warning accepted. Ready for next scan.", 4000)
        self._sync_compile_button_state()

    def _append_page_to_live_pdf(self, image_path: str, row: int, scan_idx: int, sync: bool = False, defer: bool = False, insert_at_idx: Optional[int] = None):
        """
        Appends (or inserts) the newly scanned image to the accumulated image list and
        asynchronously regenerates the in-progress draft PDF in a background thread.
        Never blocks the camera feed or the scan shutter.
        """
        session_path = getattr(self, "_live_session_pdf_path", None)
        if not session_path:
            return

        # Add to session image list
        if not hasattr(self, "_live_session_pdf_images"):
            self._live_session_pdf_images = []
        if image_path not in self._live_session_pdf_images:
            if insert_at_idx is not None and 0 <= insert_at_idx < len(self._live_session_pdf_images):
                self._live_session_pdf_images.insert(insert_at_idx, image_path)
            else:
                self._live_session_pdf_images.append(image_path)

        pages_so_far = len(self._live_session_pdf_images)

        # Update PDF status column to "Writing..."
        if row < self.table_live_pages.rowCount():
            writing_item = QTableWidgetItem("[Writing] Writing...")
            writing_item.setForeground(QColor("#f59e0b"))
            self.table_live_pages.setItem(row, 5, writing_item)

        if defer:
            return

        # Update status bar
        self.lbl_live_pdf_status.setText(
            f"[Writing] Writing page {scan_idx} to PDF... ({pages_so_far} page(s) total)"
        )

        # If a background PDF compilation is already running, queue this update
        # so workers do not thrash CPU/disk or race to write the same destination PDF.
        if getattr(self, "_active_pdf_worker", None) is not None and self._active_pdf_worker.isRunning():
            self._live_pdf_compile_pending = True
            self._live_pdf_pending_meta = (row, scan_idx)
            return

        self._spawn_live_pdf_worker(row, scan_idx, sync=sync)

    def _spawn_live_pdf_worker(self, row: int, scan_idx: int, sync: bool = False):
        """Spawns a single LivePdfWorker for draft PDF compilation."""
        session_path = getattr(self, "_live_session_pdf_path", None)
        if not session_path:
            return

        try:
            tpl = self._get_active_template_config()
            bc_cfg = self._get_active_barcode_config()
            skip_bright = (
                {p.processed_path for p in self.doc_manager.pages if getattr(p, "template_brightness_applied", False)}
                if getattr(self, "doc_manager", None) else set()
            )

            # Launch LivePdfWorker
            gen = getattr(self, "_live_booklet_generation", 0)
            pdf_worker = LivePdfWorker(
                image_paths=list(self._live_session_pdf_images),
                output_pdf_path=session_path,
                row=row,
                scan_idx=scan_idx,
                template_config=tpl,
                barcode_config=bc_cfg,
                skip_brightness_paths=skip_bright
            )
            self._active_pdf_worker = pdf_worker
            pdf_worker.pdf_completed.connect(lambda d, g=gen: self._on_live_pdf_completed(d, generation=g))
            if not hasattr(self, '_active_pdf_workers'):
                self._active_pdf_workers = []
            self._active_pdf_workers.append(pdf_worker)
            pdf_worker.finished.connect(
                lambda: self._active_pdf_workers.remove(pdf_worker) if pdf_worker in self._active_pdf_workers else None
            )
            pdf_worker.start()

            # If synchronous execution requested or running in headless test, wait for completion
            is_headless_test = (
                QApplication.instance() is not None 
                and not any(w.isVisible() for w in QApplication.topLevelWidgets() if w.isWindow())
            )
            if sync or getattr(self, "_sync_pdf_mode", False) or is_headless_test:
                pdf_worker.wait()
        except Exception as e:
            if row < self.table_live_pages.rowCount():
                err_item = QTableWidgetItem("Error")
                err_item.setForeground(QColor("#ef4444"))
                err_item.setToolTip(str(e))
                self.table_live_pages.setItem(row, 5, err_item)
            self.lbl_live_pdf_status.setText(f"PDF worker error: {e}")

    def _on_live_pdf_completed(self, data: dict, generation: Optional[int] = None):
        """Callback from background LivePdfWorker when draft PDF compilation completes."""
        if generation is not None and generation != getattr(self, "_live_booklet_generation", 0):
            self._active_pdf_worker = None
            return
        row = data.get("row", 0)
        scan_idx = data.get("scan_idx", 0)
        pages_so_far = data.get("pages_so_far", 0)
        success = data.get("success", False)
        err = data.get("error", "")

        self._active_pdf_worker = None

        if row < self.table_live_pages.rowCount():
            if success:
                for r_idx in range(0, row + 1):
                    existing = self.table_live_pages.item(r_idx, 5)
                    if r_idx == row or (existing is not None and "[Writing]" in existing.text()):
                        ok_item = QTableWidgetItem(f"Written (p{r_idx + 1})")
                        ok_item.setForeground(QColor("#22c55e"))
                        self.table_live_pages.setItem(r_idx, 5, ok_item)
                self.lbl_live_pdf_status.setText(
                    f"PDF updated — {pages_so_far} page(s) written to draft PDF"
                )
            else:
                err_item = QTableWidgetItem("Write failed")
                err_item.setForeground(QColor("#ef4444"))
                if err:
                    err_item.setToolTip(err)
                self.table_live_pages.setItem(row, 5, err_item)
                self.lbl_live_pdf_status.setText(
                    f"Failed to write page {scan_idx} to PDF: {err or 'Check folder permissions'}"
                )

        # If more pages were queued while this compilation was active, trigger the next compilation
        if hasattr(self, "_sync_compile_button_state"):
            self._sync_compile_button_state()
        if getattr(self, "_live_pdf_compile_pending", False):
            self._live_pdf_compile_pending = False
            pending_row, pending_idx = getattr(self, "_live_pdf_pending_meta", (row, scan_idx))
            self._spawn_live_pdf_worker(pending_row, pending_idx)

    def _maybe_prompt_booklet_completion_when_clean(self):
        """Shows Booklet Completed popup only when expected pages are complete and zero unresolved errors remain."""
        if not getattr(self, "_live_session_active", False) or getattr(self, "_suppress_dialogs", False):
            return
        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32) or 32)
        if len(getattr(self, "live_booklet_images", []) or []) < total_exp:
            return
        unresolved = OSMScannerView._get_unresolved_pdf_creation_errors(
            self, include_visual_duplicates=False
        )
        if unresolved:
            self._sync_compile_button_state()
            return
        self._show_booklet_ocr_completion_dialog()

    def _auto_finalize_live_pdf(self):
        """Called automatically when all expected pages are scanned. Prompts completion dialog only if PDF has no errors."""
        if not getattr(self, "_live_session_active", False):
            return
        self._maybe_prompt_booklet_completion_when_clean()

    def _get_unresolved_pdf_creation_errors(self, include_visual_duplicates: bool = False) -> List[str]:
        """Returns descriptions of all unresolved sequence, OCR, duplicate, or write errors blocking PDF creation."""
        errors: List[str] = []
        seen_scan_idxs = set()

        raw_seq_errs = getattr(self, "live_sequence_errors", None)
        if isinstance(raw_seq_errs, (list, tuple)):
            for err in raw_seq_errs:
                if not isinstance(err, dict):
                    continue
                if err.get("is_seq_valid") is True:
                    continue
                s_idx = err.get("scan_idx")
                if s_idx is not None:
                    seen_scan_idxs.add(s_idx)
                status_txt = str(err.get("status") or err.get("seq_error_type") or "Sequence error").strip()
                prefix = f"Page {s_idx}: " if s_idx is not None else ""
                errors.append(f"{prefix}{status_txt}")

        table = getattr(self, "table_live_pages", None)
        live_data_map = getattr(self, "_live_page_data", None)
        if isinstance(table, QTableWidget):
            error_markers = ("✖", "[!]", "mismatch", "duplicate", "jump", "out of range", "undetected", "missing", "error")
            valid_markers = ("[ok]", "✔", "accepted (warning overridden)", "verified")
            for r in range(table.rowCount()):
                s_idx = r + 1
                if isinstance(live_data_map, dict):
                    cached = live_data_map.get(s_idx)
                    if isinstance(cached, dict) and cached.get("is_seq_valid") is True:
                        continue
                st_item = table.item(r, 4)
                st_txt = st_item.text().strip() if st_item else ""
                st_low = st_txt.lower()
                if st_txt and not any(tok in st_low for tok in valid_markers):
                    if s_idx not in seen_scan_idxs and any(tok in st_low for tok in error_markers):
                        seen_scan_idxs.add(s_idx)
                        errors.append(f"Page {s_idx}: {st_txt}")

        if include_visual_duplicates and callable(getattr(self, "_collect_duplicate_images_for_live_scan", None)):
            try:
                dups = self._collect_duplicate_images_for_live_scan(row=-1, det_page=None, is_visual=True)
                if isinstance(dups, list) and len(dups) >= 2:
                    errors.append(f"Duplicate pages detected ({len(dups)} conflicting page occurrences)")
            except Exception:
                pass

        return errors

    def _sync_compile_button_state(self):
        """Enables Finalize & Save PDF only when pages exist and zero unresolved booklet errors remain."""
        has_pages = bool(getattr(self, "live_booklet_images", None))
        unresolved = OSMScannerView._get_unresolved_pdf_creation_errors(self, include_visual_duplicates=False)
        can_compile = has_pages and (len(unresolved) == 0)
        btn = getattr(self, "btn_compile_live", None)
        if btn is not None:
            btn.setEnabled(can_compile)
            btn.setCursor(
                Qt.CursorShape.PointingHandCursor if can_compile else Qt.CursorShape.ForbiddenCursor
            )
            if not has_pages:
                btn.setToolTip("Finalize, stamp Unique Code and save the current booklet PDF")
            elif unresolved:
                btn.setToolTip(
                    f"Cannot create PDF while {len(unresolved)} error(s) remain: "
                    + "; ".join(unresolved[:3])
                )
            else:
                btn.setToolTip("Finalize, stamp Unique Code and save the current booklet PDF")
        try:
            win = self.window()
            if win is not None and win is not self and hasattr(win, "_update_finalize_button_state"):
                win._update_finalize_button_state()
        except Exception:
            pass

    def _compile_live_booklet(self, auto_finalize: bool = False, show_dialog: bool = True):
        """Finalizes the live booklet: stamps barcode, validates, saves final PDF, logs to DB."""
        if not self.live_booklet_images:
            if show_dialog:
                QMessageBox.warning(self, "No Pages", "No scanned pages in current booklet.")
            return False

        # Strict duplicate check across ALL pages before any compilation/finalization
        if show_dialog and not getattr(self, "_suppress_dialogs", False):
            remaining_dups = self._collect_duplicate_images_for_live_scan(
                row=-1, det_page=None, is_visual=True
            )
            if remaining_dups and len(remaining_dups) >= 2:
                first_dup = next((d for d in remaining_dups if d.get("is_duplicate")), remaining_dups[-1])
                dup_groups = len({d.get("dup_group_id") for d in remaining_dups if d.get("dup_group_id") is not None})
                dup_payload = {
                    "row": max(0, int(first_dup.get("scan_idx", 1)) - 1),
                    "scan_idx": int(first_dup.get("scan_idx", 1)),
                    "det_page": first_dup.get("detected_page"),
                    "exp_page": first_dup.get("scan_idx"),
                    "raw_text": "[Duplicate Check]",
                    "conf": 1.0,
                    "status": (
                        f"✖ Duplicate Pages Detected ({dup_groups} Page(s), {len(remaining_dups)} Occurrences) — "
                        "Resolve before finalizing PDF"
                    ),
                    "is_seq_valid": False,
                    "seq_error_type": "DUPLICATE",
                    "total_exp": len(self.live_booklet_images),
                    "image_path": first_dup.get("image_path", ""),
                    "duplicate_images": remaining_dups,
                }
                self.show_sequence_correction_dialog(dup_payload)
                # Abort compilation if duplicates still exist after user interaction
                post_dups = self._collect_duplicate_images_for_live_scan(row=-1, det_page=None, is_visual=True)
                if post_dups and len(post_dups) >= 2:
                    return False

        # Block PDF creation whenever any unresolved error remains in the booklet
        unresolved_errors = OSMScannerView._get_unresolved_pdf_creation_errors(
            self, include_visual_duplicates=False
        )
        if unresolved_errors:
            sync_fn = getattr(self, "_sync_compile_button_state", None)
            if callable(sync_fn):
                sync_fn()
            if show_dialog and not getattr(self, "_suppress_dialogs", False):
                err_lines = "\n• ".join(unresolved_errors[:6])
                if len(unresolved_errors) > 6:
                    err_lines += f"\n• ... and {len(unresolved_errors) - 6} more error(s)"
                QMessageBox.warning(
                    self,
                    "Cannot Create PDF — Unresolved Errors",
                    f"PDF creation is blocked because {len(unresolved_errors)} error(s) remain in this booklet:\n\n"
                    f"• {err_lines}\n\n"
                    "Please resolve all page, sequence, duplicate, or write errors before creating the PDF.",
                )
            return False

        # If manually requested and not auto_finalize, prompt completion & correction dialog first
        if not auto_finalize and show_dialog and not getattr(self, "_suppress_dialogs", False):
            self._show_booklet_ocr_completion_dialog()
            return

        # In 'after_booklet' mode, ensure booklet sequence is batch-verified before finalizing
        if self._get_ocr_validation_mode() == "after_booklet" and not getattr(self, "_booklet_batch_verified", False):
            self.verify_completed_booklet_sequence(auto_finalize=auto_finalize)
            return False

        out_dir = self._effective_output_base()
        proj_id = str(self.combo_project_select.currentData() or "1")
        paper_id_raw = self.combo_paper_code.currentData() if hasattr(self, 'combo_paper_code') else None
        paper_id = str(paper_id_raw or "1")

        bc_cfg = self._get_active_barcode_config()
        tpl = self._get_active_template_config()

        # Validate template configuration against live booklet images
        is_tpl_valid, tpl_err = PDFGenerator.validate_template_configuration(tpl, self.live_booklet_images, strict_page_count=True)
        if not is_tpl_valid:
            if show_dialog:
                QMessageBox.critical(self, "Template Configuration Error", f"Cannot create PDF for booklet:\n\n{tpl_err}")
            return False

        p_paper_id = self.db._resolve_project_paper_id(paper_id, project_id=proj_id)
        proj_dir = self._resolve_pdf_output_dir(out_dir, proj_id, p_paper_id)
        try:
            os.makedirs(proj_dir, exist_ok=True)
        except Exception as e:
            QMessageBox.critical(self, "Output Directory Error", f"Cannot create output directory:\n{proj_dir}\n\nError: {e}")
            return

        active_paper_code = self._get_active_paper_code()
        active_bundle_no = self._get_active_bundle_no() or ""
        if active_bundle_no:
            bundle_conflict = self._validate_bundle_number(active_bundle_no)
            if bundle_conflict:
                if show_dialog and not getattr(self, "_suppress_dialogs", False):
                    QMessageBox.warning(self, "Duplicate Bundle Number", bundle_conflict)
                return False
        start_serial = int(bc_cfg.get("SerialStart") or 1)
        booklet_id = self.live_candidate_barcode or f"BOOKLET_{len(self.live_booklet_images)}P"

        if active_paper_code or active_bundle_no:
            if hasattr(self.db, "generate_unique_composite_barcode"):
                final_bc, active_serial_no = self.db.generate_unique_composite_barcode(
                    paper_code=active_paper_code,
                    bundle_no=active_bundle_no,
                    barcode_config=bc_cfg,
                    fallback_id=booklet_id,
                    output_dir=proj_dir,
                )
            else:
                active_serial_no = (
                    self.db.get_next_barcode_serial(
                        paper_code=active_paper_code,
                        bundle_no=active_bundle_no,
                        start_serial=start_serial,
                    )
                    if hasattr(self.db, "get_next_barcode_serial") else start_serial
                )
                final_bc = BarcodeReader.format_composite_barcode(
                    paper_code=active_paper_code,
                    bundle_no=active_bundle_no,
                    serial_no=active_serial_no,
                    barcode_config=bc_cfg,
                    fallback_id=booklet_id,
                )
        else:
            active_serial_no = start_serial
            final_bc = BarcodeReader.format_composite_barcode(
                paper_code="",
                bundle_no="",
                serial_no=active_serial_no,
                barcode_config=bc_cfg,
                fallback_id=booklet_id,
            )

        # Use the session's draft PDF path if available, otherwise generate final path
        session_path = getattr(self, "_live_session_pdf_path", None)
        pdf_stem = BarcodeReader.sanitize_barcode_filename(final_bc)
        out_pdf_path = os.path.join(proj_dir, f"{pdf_stem}.pdf")
        disp_pdf_path = os.path.abspath(out_pdf_path)

        # If on-the-go images list is populated use it; otherwise use the booklet images directly
        images_to_finalize = getattr(self, "_live_session_pdf_images", None) or self.live_booklet_images

        # Update status
        self.lbl_live_pdf_status.setText(f"Finalizing PDF — stamping barcode '{final_bc}' onto all pages...")
        self.live_pdf_status_bar.setVisible(True)

        skip_bright = (
            {p.processed_path for p in self.doc_manager.pages if getattr(p, "template_brightness_applied", False)}
            if getattr(self, "doc_manager", None) else set()
        )

        success = PDFGenerator.assemble_pdf_from_images(
            image_paths=images_to_finalize,
            output_pdf_path=out_pdf_path,
            barcode_value=final_bc,
            stamp_barcode=True,
            inbuilt_barcode=self.live_candidate_barcode,
            template_config=tpl,
            barcode_config=bc_cfg,
            skip_brightness_paths=skip_bright,
            paper_code=active_paper_code,
            bundle_no=active_bundle_no,
            serial_no=active_serial_no
        )

        # Remove draft PDF if finalized to a different path
        if success and session_path and session_path != out_pdf_path:
            try:
                if os.path.exists(session_path):
                    os.remove(session_path)
            except Exception:
                pass

        if success:
            seq_errors = getattr(self, "live_sequence_errors", [])
            if seq_errors:
                seq_remarks = f"Sequence Warnings: {len(seq_errors)} error(s) ({', '.join(str(e.get('scan_idx')) for e in seq_errors[:3])})"
            else:
                seq_remarks = "Sequence: Verified OK per template configuration"

            barcode_to_match = self.live_candidate_barcode or final_bc
            active_user_id = self._get_active_user_id()

            rec_id = self.db.insert_pdf_record(
                pdf_name=f"{pdf_stem}.pdf",
                pdf_location=os.path.abspath(out_pdf_path),
                generated_barcode=final_bc,
                inbuilt_barcode=self.live_candidate_barcode,
                total_pages=len(images_to_finalize),
                status="pending",
                project_id=proj_id,
                projectpaperid=paper_id_raw,
                paper_id=paper_id_raw,
                project_paper_id=paper_id_raw,
                remarks=seq_remarks,
                bundle_no=active_bundle_no or None,
                user_id=active_user_id
            )

            # Reconcile physical script with Candidate Attendance & Enrollment Roster
            if rec_id and hasattr(self.db, "mark_candidate_scanned") and barcode_to_match:
                try:
                    self.db.mark_candidate_scanned(barcode_to_match, rec_id, proj_id)
                except Exception:
                    pass

            self._refresh_records()
            if hasattr(self, "_refresh_receive_copies_page"):
                try:
                    self._refresh_rc_receipts_table()
                    self._refresh_rc_bundles_table(receipt_id=getattr(self, "_rc_selected_receipt_id", None))
                except Exception:
                    pass
            self.lbl_live_pdf_status.setText(f"PDF finalized and saved: {disp_pdf_path}")
            finalized_pages_count = len(images_to_finalize)
            self.live_session_finalized.emit({
                "pdf_path": disp_pdf_path,
                "barcode": final_bc,
                "pages": finalized_pages_count
            })
            # Check if this bundle has now reached its full generated copy capacity
            bundle_completed_msg = None
            if active_bundle_no and hasattr(self.db, "validate_bundle_for_scanning"):
                try:
                    chk_res = self.db.validate_bundle_for_scanning(
                        active_bundle_no, proj_id, paper_id_raw, paper_code=active_paper_code
                    )
                    if isinstance(chk_res, tuple) and len(chk_res) >= 1 and isinstance(chk_res[0], str) and chk_res[0].strip():
                        bundle_completed_msg = chk_res[0].strip()
                except Exception:
                    pass
            # Clear gallery, sidebar thumbnails, and live booklet buffer immediately once PDF is created
            self._reset_live_booklet(keep_session_active=(bundle_completed_msg is None), sync_doc_manager=True)
            if bundle_completed_msg and hasattr(self, "txt_live_bundle_no"):
                self.txt_live_bundle_no.clear()
            if show_dialog and not getattr(self, "_suppress_dialogs", False):
                details_html = (
                    f"<b>File:</b> {disp_pdf_path}<br>"
                    f"<b>Pages:</b> {finalized_pages_count}<br>"
                    f"<b>Unique Code:</b> {final_bc}<br>"
                    f"<b>Paper Code:</b> {active_paper_code or '-'}<br>"
                    f"<b>Bundle No:</b> {active_bundle_no or '-'}"
                )
                info_dlg = StyledInfoDialog(
                    title="PDF Created",
                    headline="Booklet PDF Successfully Finalized!",
                    details_html=details_html,
                    ok_text="OK",
                    parent=self.window() or self,
                )
                info_dlg.exec()
        else:
            self.lbl_live_pdf_status.setText("PDF finalization failed. Check output folder and try again.")
            QMessageBox.critical(self, "Error", "Failed to assemble live booklet PDF.")

    def clear_all_session_pages(self, keep_session_active: Optional[bool] = None, sync_doc_manager: bool = True):
        """Clears all live booklet pages, OCR/sequence history, and draft PDF files from every place."""
        keep_active = getattr(self, "_live_session_active", False) if keep_session_active is None else keep_session_active
        self._reset_live_booklet(
            keep_session_active=keep_active,
            delete_draft_pdf=True,
            sync_doc_manager=sync_doc_manager,
        )

    def _reset_live_booklet(
        self,
        keep_session_active: bool = False,
        delete_draft_pdf: bool = False,
        sync_doc_manager: bool = False,
    ):
        """Resets current booklet table/images; optionally keeps the On-The-Go PDF session open for the next booklet."""
        # Invalidate callbacks from any pre-reset background OCR or PDF workers
        self._live_booklet_generation = getattr(self, "_live_booklet_generation", 0) + 1
        self._live_pdf_compile_pending = False
        self._active_pdf_worker = None

        # Gracefully wait for any running background worker threads to complete
        if hasattr(self, '_active_live_workers'):
            for w in list(self._active_live_workers):
                try:
                    if w.isRunning():
                        w.wait(2000)
                except Exception:
                    pass
            self._active_live_workers.clear()

        if hasattr(self, '_active_pdf_workers'):
            for pw in list(self._active_pdf_workers):
                try:
                    if pw.isRunning():
                        pw.wait(2000)
                except Exception:
                    pass
            self._active_pdf_workers.clear()

        old_draft_pdf = getattr(self, "_live_session_pdf_path", None)
        if delete_draft_pdf and old_draft_pdf:
            try:
                if os.path.exists(old_draft_pdf):
                    os.remove(old_draft_pdf)
            except Exception:
                pass

        self.live_booklet_images.clear()
        self.live_candidate_barcode = None
        if hasattr(self, "_pending_correction_queue"):
            self._pending_correction_queue.clear()
        self._live_dup_fingerprints = {}
        self._live_path_meta = {}
        self._pending_live_batches = {}
        self._live_spread_groups = {}
        win = self.window()
        if win and hasattr(win, "_pending_rescan_insert_idx"):
            win._pending_rescan_insert_idx = None
            win._pending_rescan_page_num = None
        self.live_detected_pages = []
        win = self.window()
        if win and hasattr(win, "_clear_last_scan_fingerprint"):
            win._clear_last_scan_fingerprint()
        self.live_sequence_errors = []
        self._live_page_data = {}
        self._booklet_batch_verified = False
        self.table_live_pages.setRowCount(0)
        self._live_session_pdf_images = []
        self._first_page_validated = False  # Reset first-page validation for new booklet

        if sync_doc_manager and hasattr(self, "doc_manager") and self.doc_manager:
            self.doc_manager.clear_project()
            win = self.window()
            if win and win is not self:
                if hasattr(win, "gallery_view") and win.gallery_view:
                    win.gallery_view.refresh_gallery()
                if hasattr(win, "refresh_sidebar_pages"):
                    win.refresh_sidebar_pages(select_last=False)
                if hasattr(win, "ocr_view") and win.ocr_view:
                    win.ocr_view.load_page(0)
                if hasattr(win, "page_turn_detector"):
                    win.page_turn_detector.reset()
                if hasattr(win, "_last_sequence_error_data"):
                    win._last_sequence_error_data = None
                if hasattr(win, "btn_banner_correct"):
                    win.btn_banner_correct.setVisible(False)

        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        self.lbl_live_counter.setText(f"<b>Progress:</b> 0 / {total_exp} Pages")

        if keep_session_active:
            self._live_session_active = True
            proj_id = str(self.combo_project_select.currentData() or "1")
            paper_id = str((self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None) or "1")
            p_paper_id = self.db._resolve_project_paper_id(paper_id, project_id=proj_id)
            out_dir = self._effective_output_base()
            proj_dir = self._resolve_pdf_output_dir(out_dir, proj_id, p_paper_id)
            self._live_session_pdf_dir = proj_dir
            self.lbl_live_status.setText("<b>Session Active</b> — Ready for next booklet (On-The-Go PDF)")
            self.live_pdf_status_bar.setVisible(True)
            self.lbl_live_pdf_status.setText("Ready for next booklet — scan page 1 to build PDF on the go...")
            self.lbl_live_pdf_path.setText(self._live_session_pdf_path)
            self._sync_compile_button_state()
            if hasattr(self, "btn_correct_page_live"):
                self.btn_correct_page_live.setEnabled(True)
            self._update_live_config_banner()
            return

        # Clear session state completely
        self._live_session_active = False
        self._live_session_pdf_path = None
        self.lbl_live_status.setText("<b>Booklet Status:</b> Idle — configure project and start a new session")

        # Hide PDF status bar
        self.live_pdf_status_bar.setVisible(False)

        # Keep finalize disabled while no pages exist
        self._sync_compile_button_state()
        if hasattr(self, "btn_correct_page_live"):
            self.btn_correct_page_live.setEnabled(True)

        # Refresh configuration banner
        self._update_live_config_banner()
        self.live_session_stopped.emit()

    # -------------------------------------------------------------
    # Records & Traceability
    # -------------------------------------------------------------
    def _refresh_records(self):
        if hasattr(self, "service_records"):
            self.service_records.refresh()

    def _search_records(self, query: str):
        self.service_records.set_search(query)

    def _populate_records_table(self, records: List[Dict[str, Any]]):
        self.service_records.set_data(records)

    def _render_records_table(self):
        """Renders the paginated slice of PDF records managed by TableService."""
        if not hasattr(self, "table_records") or not hasattr(self, "service_records"):
            return
        records = self.service_records.items
        self.table_records.setRowCount(0)
        start_idx = self.service_records.start_item if self.service_records.start_item > 0 else 1

        def _make_item(text: str) -> QTableWidgetItem:
            it = QTableWidgetItem(text)
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            return it

        for i, r in enumerate(records):
            row = self.table_records.rowCount()
            self.table_records.insertRow(row)

            # Continuous Serial Number based on current page slice (e.g. 1..10, 11..20)
            s_no = start_idx + i
            sno_item = _make_item(str(s_no))
            sno_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            sno_item.setData(Qt.ItemDataRole.UserRole, r.get("id"))
            self.table_records.setItem(row, 0, sno_item)

            self.table_records.setItem(row, 1, _make_item(str(r.get("pdf_name", ""))))
            self.table_records.setItem(row, 2, _make_item(str(r.get("generated_barcode", ""))))
            self.table_records.setItem(row, 3, _make_item(str(r.get("inbuilt_barcode") or "-")))
            self.table_records.setItem(row, 4, _make_item(str(r.get("bundle_no") or "-")))
            self.table_records.setItem(row, 5, _make_item(str(r.get("total_pages", ""))))

            if self.table_records.item(row, 1):
                self.table_records.item(row, 1).setData(Qt.ItemDataRole.UserRole, r.get("pdf_location", ""))

            # Server Sync Column
            sync_st = r.get("sync_status", 0)
            if sync_st == 1:
                sync_item = _make_item("Synced")
                sync_item.setForeground(QColor("#22c55e"))
                synced_at = r.get("synced_at")
                if synced_at:
                    sync_item.setToolTip(f"Successfully synced to server scripts on {synced_at}")
            elif sync_st == 2:
                sync_item = _make_item("Failed")
                sync_item.setForeground(QColor("#ef4444"))
                err = r.get("sync_error")
                if err:
                    sync_item.setToolTip(f"Sync error: {err}")
            else:
                sync_item = _make_item("Pending")
                sync_item.setForeground(QColor("#f59e0b"))
                sync_item.setToolTip("Waiting for background sync to server scripts table")
            self.table_records.setItem(row, 6, sync_item)

    def _open_sync_dialog(self):
        if getattr(self, "tab_db_sync", None):
            self.switch_to_page(self.tab_db_sync)
            return
        self._open_db_sync_dialog()

    def _build_records_pdf_preview_panel(self) -> QFrame:
        """Builds the Windows Explorer-style right-half PDF preview pane inside Audit Records."""
        panel = QFrame()
        panel.setObjectName("recordsPdfPreviewPanel")
        panel.setMinimumWidth(360)
        panel.setStyleSheet("""
            QFrame#recordsPdfPreviewPanel {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
            }
        """)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # Toolbar
        header = QFrame()
        header.setObjectName("recPdfToolbar")
        header.setStyleSheet("""
            QFrame#recPdfToolbar {
                background-color: #f8fafc;
                border: 1px solid #e2e8f0;
                border-radius: 6px;
            }
        """)
        tb = QHBoxLayout(header)
        tb.setContentsMargins(10, 5, 8, 5)
        tb.setSpacing(6)

        self.lbl_rec_pdf_title = QLabel("PDF Preview")
        self.lbl_rec_pdf_title.setStyleSheet("color: #0f172a; font-size: 12.5px; font-weight: 700; background: transparent;")
        tb.addWidget(self.lbl_rec_pdf_title)

        self.lbl_rec_pdf_meta = QLabel("")
        self.lbl_rec_pdf_meta.setStyleSheet("color: #64748b; font-size: 11px; background: transparent;")
        tb.addWidget(self.lbl_rec_pdf_meta)
        tb.addStretch()

        ctrl_style = """
            QPushButton {
                background-color: #ffffff;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 5px;
                padding: 3px 8px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                border-color: #94a3b8;
            }
            QPushButton:disabled {
                color: #94a3b8;
                background-color: #f8fafc;
            }
        """

        self.btn_rec_pdf_prev = QPushButton("‹")
        self.btn_rec_pdf_prev.setToolTip("Previous Page")
        self.btn_rec_pdf_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rec_pdf_prev.setStyleSheet(ctrl_style)
        self.btn_rec_pdf_prev.clicked.connect(lambda: self._step_records_pdf_page(-1))
        tb.addWidget(self.btn_rec_pdf_prev)

        self.lbl_rec_pdf_page_info = QLabel("0 / 0")
        self.lbl_rec_pdf_page_info.setStyleSheet("color: #334155; font-size: 11px; font-weight: 600; background: transparent;")
        tb.addWidget(self.lbl_rec_pdf_page_info)

        self.btn_rec_pdf_next = QPushButton("›")
        self.btn_rec_pdf_next.setToolTip("Next Page")
        self.btn_rec_pdf_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rec_pdf_next.setStyleSheet(ctrl_style)
        self.btn_rec_pdf_next.clicked.connect(lambda: self._step_records_pdf_page(1))
        tb.addWidget(self.btn_rec_pdf_next)

        self.btn_rec_pdf_zoom_out = QPushButton("-")
        self.btn_rec_pdf_zoom_out.setToolTip("Zoom Out")
        self.btn_rec_pdf_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rec_pdf_zoom_out.setStyleSheet(ctrl_style)
        self.btn_rec_pdf_zoom_out.clicked.connect(lambda: self._zoom_records_pdf(0.85))
        tb.addWidget(self.btn_rec_pdf_zoom_out)

        self.btn_rec_pdf_zoom_fit = QPushButton("Fit")
        self.btn_rec_pdf_zoom_fit.setToolTip("Fit to Width")
        self.btn_rec_pdf_zoom_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rec_pdf_zoom_fit.setStyleSheet(ctrl_style)
        self.btn_rec_pdf_zoom_fit.clicked.connect(self._fit_records_pdf)
        tb.addWidget(self.btn_rec_pdf_zoom_fit)

        self.btn_rec_pdf_zoom_in = QPushButton("+")
        self.btn_rec_pdf_zoom_in.setToolTip("Zoom In")
        self.btn_rec_pdf_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rec_pdf_zoom_in.setStyleSheet(ctrl_style)
        self.btn_rec_pdf_zoom_in.clicked.connect(lambda: self._zoom_records_pdf(1.18))
        tb.addWidget(self.btn_rec_pdf_zoom_in)

        self.btn_close_rec_pdf_preview = QPushButton("✕ Close")
        self.btn_close_rec_pdf_preview.setObjectName("btnCloseRecPdfPreview")
        self.btn_close_rec_pdf_preview.setToolTip("Close preview pane")
        self.btn_close_rec_pdf_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close_rec_pdf_preview.setStyleSheet("""
            QPushButton#btnCloseRecPdfPreview {
                background-color: #ef4444;
                color: #ffffff;
                border: none;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#btnCloseRecPdfPreview:hover {
                background-color: #dc2626;
            }
        """)
        self.btn_close_rec_pdf_preview.clicked.connect(self._close_records_pdf_preview)
        tb.addWidget(self.btn_close_rec_pdf_preview)

        layout.addWidget(header)

        self.lbl_rec_pdf_path = QLabel("")
        self.lbl_rec_pdf_path.setStyleSheet("color: #64748b; font-size: 10.5px; padding: 0 4px; background: transparent;")
        self.lbl_rec_pdf_path.setWordWrap(False)
        layout.addWidget(self.lbl_rec_pdf_path)

        self._records_pdf_path_loaded: Optional[str] = None
        if QPdfDocument is not None and QPdfView is not None:
            self._records_pdf_doc = QPdfDocument(panel)
            self.records_pdf_view = QPdfView(panel)
            self.records_pdf_view.setDocument(self._records_pdf_doc)
            self.records_pdf_view.setPageMode(QPdfView.PageMode.MultiPage)
            self.records_pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            try:
                nav = self.records_pdf_view.pageNavigator()
                nav.currentPageChanged.connect(lambda _p: self._update_records_pdf_page_label())
            except Exception:
                pass
            layout.addWidget(self.records_pdf_view, 1)
        else:
            self._records_pdf_doc = None
            self.records_pdf_view = None
            self.lbl_rec_pdf_fallback = QLabel("Select a PDF row to preview.")
            self.lbl_rec_pdf_fallback.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(self.lbl_rec_pdf_fallback, 1)

        return panel

    def _update_records_pdf_page_label(self):
        if not getattr(self, "_records_pdf_doc", None) or not getattr(self, "records_pdf_view", None):
            return
        total = max(0, self._records_pdf_doc.pageCount())
        curr = 0
        try:
            curr = self.records_pdf_view.pageNavigator().currentPage()
        except Exception:
            pass
        if total > 0:
            self.lbl_rec_pdf_page_info.setText(f"{curr + 1} / {total}")
            self.btn_rec_pdf_prev.setEnabled(curr > 0)
            self.btn_rec_pdf_next.setEnabled(curr < total - 1)
        else:
            self.lbl_rec_pdf_page_info.setText("0 / 0")
            self.btn_rec_pdf_prev.setEnabled(False)
            self.btn_rec_pdf_next.setEnabled(False)

    def _step_records_pdf_page(self, delta: int):
        if not getattr(self, "_records_pdf_doc", None) or not getattr(self, "records_pdf_view", None):
            return
        total = self._records_pdf_doc.pageCount()
        if total <= 0:
            return
        nav = self.records_pdf_view.pageNavigator()
        target = max(0, min(total - 1, nav.currentPage() + delta))
        from PyQt6.QtCore import QPointF
        nav.jump(target, QPointF(0, 0))
        self._update_records_pdf_page_label()

    def _zoom_records_pdf(self, factor: float):
        if not getattr(self, "records_pdf_view", None) or QPdfView is None:
            return
        curr_zoom = self.records_pdf_view.zoomFactor() or 1.0
        self.records_pdf_view.setZoomMode(QPdfView.ZoomMode.Custom)
        self.records_pdf_view.setZoomFactor(max(0.25, min(4.0, curr_zoom * factor)))

    def _fit_records_pdf(self):
        if not getattr(self, "records_pdf_view", None) or QPdfView is None:
            return
        self.records_pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)

    def _preview_record_pdf_inline(self, abs_target: str):
        """Loads the PDF into the half-right preview pane inside the application (Windows Explorer style)."""
        if not hasattr(self, "records_pdf_preview_panel"):
            return

        if getattr(self, "_records_pdf_doc", None) is not None and self.records_pdf_view is not None:
            try:
                self._records_pdf_doc.close()
            except Exception:
                pass
            old_buf = getattr(self, "_records_pdf_buffer", None)
            if old_buf is not None:
                try:
                    old_buf.close()
                except Exception:
                    pass
                self._records_pdf_buffer = None

            # Load via in-memory QBuffer so disk/UNC files are never locked by the viewer on Windows
            from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPointF
            with open(abs_target, "rb") as f_pdf:
                pdf_bytes = f_pdf.read()
            buf = QBuffer(self.records_pdf_preview_panel)
            buf.setData(QByteArray(pdf_bytes))
            buf.open(QIODevice.OpenModeFlag.ReadOnly)
            self._records_pdf_buffer = buf
            self._records_pdf_doc.load(buf)

            self._records_pdf_path_loaded = abs_target
            self.records_pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            total_pages = max(0, self._records_pdf_doc.pageCount())
            try:
                self.records_pdf_view.pageNavigator().jump(0, QPointF(0, 0))
            except Exception:
                pass
            self.lbl_rec_pdf_title.setText(os.path.basename(abs_target))
            self.lbl_rec_pdf_meta.setText(f"•  {total_pages} page(s)")
            self.lbl_rec_pdf_path.setText(abs_target)
            self.lbl_rec_pdf_path.setToolTip(abs_target)
            self._update_records_pdf_page_label()
        elif hasattr(self, "lbl_rec_pdf_fallback"):
            self._records_pdf_path_loaded = abs_target
            self.lbl_rec_pdf_title.setText(os.path.basename(abs_target))
            self.lbl_rec_pdf_path.setText(abs_target)
            self.lbl_rec_pdf_fallback.setText(f"Loaded: {abs_target}")

        was_hidden = not self.records_pdf_preview_panel.isVisible()
        self.records_pdf_preview_panel.setVisible(True)
        if hasattr(self, "table_records"):
            # Compact columns during split mode so PDF Name & Barcode remain readable
            self.table_records.setColumnHidden(3, True)
        if was_hidden and hasattr(self, "records_splitter"):
            total_w = max(self.records_splitter.width(), 960)
            left_w = int(total_w * 0.46)
            self.records_splitter.setSizes([left_w, total_w - left_w])

    def _close_records_pdf_preview(self):
        """Closes the right-half PDF preview pane and releases any open buffers."""
        self._records_pdf_path_loaded = None
        if getattr(self, "_records_pdf_doc", None) is not None:
            try:
                self._records_pdf_doc.close()
            except Exception:
                pass
        old_buf = getattr(self, "_records_pdf_buffer", None)
        if old_buf is not None:
            try:
                old_buf.close()
            except Exception:
                pass
            self._records_pdf_buffer = None
        if hasattr(self, "table_records"):
            self.table_records.setColumnHidden(3, False)
        if hasattr(self, "records_pdf_preview_panel"):
            self.records_pdf_preview_panel.setVisible(False)

    def _open_selected_pdf(self, from_double_click: bool = False):
        row = self.table_records.currentRow()
        if row >= 0:
            item = self.table_records.item(row, 1)
            pdf_path = item.data(Qt.ItemDataRole.UserRole) if item else None
            target_path = pdf_path
            if target_path and not os.path.exists(target_path):
                out_bases = [self.txt_config_output_folder.text().strip()]
                if target_path.lower().startswith("osm/") and hasattr(self, "db"):
                    m_pid = re.match(r"^osm/(\d+)/", target_path, re.IGNORECASE)
                    if m_pid:
                        try:
                            cfg_rec = self.db.get_project_configuration(int(m_pid.group(1)))
                            if cfg_rec and cfg_rec.get("output_folder"):
                                out_bases.append(str(cfg_rec["output_folder"]).strip())
                        except Exception:
                            pass
                cfg_drive = self._get_configured_output_drive()
                if cfg_drive:
                    out_bases.append(cfg_drive)
                net_base = os.environ.get("OSM_NETWORK_STORAGE_PATH", "").strip()
                if net_base:
                    out_bases.append(net_base)

                for out_base in out_bases:
                    if not out_base:
                        continue
                    norm_out = self._normalize_output_folder(out_base)
                    if target_path.lower().startswith("osm/"):
                        cands = []
                        idx = norm_out.lower().find("/osm")
                        if idx >= 0:
                            cands.append(f"{norm_out[:idx]}/{target_path}")
                        parent_base = os.path.dirname(norm_out.rstrip("/"))
                        cands.append(f"{parent_base}/{target_path}".replace("\\", "/"))
                        cands.append(f"{norm_out}/{target_path[4:]}".replace("\\", "/"))
                        cands.append(f"{norm_out}/{target_path}".replace("\\", "/"))
                        found = next((c for c in cands if c and os.path.exists(c)), None)
                        if found:
                            target_path = found
                            break
                    else:
                        cand = f"{norm_out}/{target_path}".replace("\\", "/")
                        if os.path.exists(cand):
                            target_path = cand
                            break

            if target_path and os.path.exists(target_path):
                abs_target = os.path.abspath(target_path)
                try:
                    self._preview_record_pdf_inline(abs_target)
                except Exception as e:
                    msg = f"Failed to preview PDF ({abs_target}): {e}"
                    if from_double_click:
                        win = self.window()
                        if hasattr(win, "status_bar") and win.status_bar:
                            win.status_bar.showMessage(msg, 4000)
                        elif hasattr(self, "status_bar") and self.status_bar:
                            self.status_bar.showMessage(msg, 4000)
                    else:
                        QMessageBox.warning(self, "Error Opening PDF", msg)
            else:
                msg = f"PDF file not found on disk: {pdf_path or 'No path specified'}"
                if from_double_click:
                    win = self.window()
                    if hasattr(win, "status_bar") and win.status_bar:
                        win.status_bar.showMessage(msg, 4000)
                    elif hasattr(self, "status_bar") and self.status_bar:
                        self.status_bar.showMessage(msg, 4000)
                else:
                    QMessageBox.warning(self, "Not Found", msg)

    # -------------------------------------------------------------
    # Dynamic Role & Permission Enforcement
    # -------------------------------------------------------------
    def apply_permissions(self):
        """
        Dynamically enables/disables UI components and sub-tabs based on the active user's permissions.
        """
        can_create_proj = auth_manager.has_any_permission("UPDATE_PROJECT", "CREATE_PROJECT")
        can_create_sub = auth_manager.has_any_permission("READ_PAPER", "CREATE_SUBJECT")
        can_create_paper = auth_manager.has_any_permission("READ_PAPER", "CREATE_PAPER")
        can_manage_templates = auth_manager.has_permission("MANAGE_TEMPLATES")
        can_manage_barcodes = auth_manager.has_any_permission("MANAGE_UNIQUE_CODES", "MANAGE_BARCODES")
        can_auto = auth_manager.has_permission("HOTFOLDER_AUTOMATION")
        can_gen_pdf = auth_manager.has_any_permission("CREATE_SCRIPT", "SCANNER_CONTROL")

        # Navigation Sidebar dynamic visibility (Only show nav buttons that are permitted)
        if hasattr(self, "sec_ops"):
            can_dash = auth_manager.has_any_permission("UPDATE_PROJECT", "READ_PROJECT", "CREATE_PROJECT")
            can_rec = auth_manager.has_any_permission("VIEW_REPORTS", "EXPORT_REPORTS", "READ_SCRIPT")
            can_masters = auth_manager.has_any_permission("MANAGE_TEMPLATES", "MANAGE_UNIQUE_CODES", "MANAGE_BARCODES", "READ_PAPER", "CREATE_PAPER", "CREATE_SUBJECT")

            self.btn_nav_config.setVisible(can_dash)
            self.btn_nav_records.setVisible(can_rec)
            # if hasattr(self, "btn_nav_triangulation"):
            #     self.btn_nav_triangulation.setVisible(can_rec or can_dash)
            if hasattr(self, "btn_nav_receive_copies"):
                self.btn_nav_receive_copies.setVisible(can_dash or can_rec or can_gen_pdf)

            has_any_ops = can_dash or can_rec or can_gen_pdf
            self.sec_ops.setVisible(has_any_ops)
            self.sec_masters.setVisible(can_masters)

            self.btn_nav_papers.setVisible(can_masters and can_create_paper)
            self.btn_nav_bc.setVisible(can_masters and can_manage_barcodes)
            self.btn_nav_tpl.setVisible(can_masters and auth_manager.has_permission("MANAGE_TEMPLATES"))

            # If current active page is not permitted, safely redirect to permitted default
            cur = self.stack_pages.currentWidget()
            if cur is None or not self.is_page_permitted(cur):
                fallback = self.get_default_permitted_page()
                if fallback:
                    self.switch_to_page(fallback)


        # Configuration Card
        if hasattr(self, "btn_new_project"):
            self.btn_new_project.setEnabled(can_create_proj)
        if hasattr(self, "btn_new_template"):
            self.btn_new_template.setEnabled(can_manage_templates)
        if hasattr(self, "btn_edit_template"):
            self.btn_edit_template.setEnabled(can_manage_templates)
        if hasattr(self, "btn_add_barcode"):
            self.btn_add_barcode.setEnabled(can_manage_barcodes)

        # Ingestion Actions
        if hasattr(self, "btn_gen_pdf_direct"):
            self.btn_gen_pdf_direct.setEnabled(can_gen_pdf)
        if hasattr(self, "btn_batch_mode"):
            self.btn_batch_mode.setEnabled(can_auto)
        if hasattr(self, "btn_start_batch"):
            self.btn_start_batch.setEnabled(can_auto)
        if hasattr(self, "btn_toggle_watcher"):
            self.btn_toggle_watcher.setEnabled(can_auto)

        # Safeguard: ensure active page in stacked pages is permitted for the active session
        if hasattr(self, "stack_pages"):
            cur = self.stack_pages.currentWidget()
            if cur is None or not self.is_page_permitted(cur):
                fallback = self.get_default_permitted_page()
                if fallback:
                    self.switch_to_page(fallback)
