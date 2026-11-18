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

import datetime
import os
import re
import subprocess
import sys
import threading
from typing import Dict, Any, List, Optional, Union, Tuple

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QThread
from PyQt6.QtGui import QIcon, QColor, QFont, QPixmap, QImage
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QSpinBox, QCheckBox, QTabWidget,
    QGroupBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QFileDialog, QMessageBox, QProgressBar, QTextEdit, QSplitter,
    QDialog, QFormLayout, QFrame, QScrollArea, QStackedWidget,
    QGraphicsDropShadowEffect
)

from database.connection import get_db_connection
from services.file_loader import FileLoader
from services.barcode_reader import BarcodeReader
from services.page_number_validator import PageNumberValidator
from services.watcher import HotFolderWatcher
from services.auth_manager import auth_manager
from utils.pdf_generator import PDFGenerator
from czur_app.czur_image_processor import CZURImageProcessor
from .visual_template_editor import VisualTemplateEditorDialog
from .barcode_config_dialog import BarcodeConfigDialog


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
        brightness: Optional[int] = None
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
                brightness=self.brightness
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
                    brightness=self.brightness
                )
                if success:
                    success_count += 1
                else:
                    error_messages.append(f"{b_name}: {msg}")

            norm_out = self.output_folder.replace("\\", "/").rstrip("/")
            expected_suffix = f"/{self.project_id}/{self.paper_id}/copies"
            if norm_out.endswith(expected_suffix) or norm_out.endswith("/copies"):
                target_out = norm_out
            else:
                target_out = os.path.join(
                    self.output_folder, str(self.project_id), str(self.paper_id or 1), "copies"
                ).replace("\\", "/")

            self.finished.emit(success_count, error_messages, target_out, self.template_config)
        except Exception as e:
            self.failed.emit(str(e))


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
                background-color: #0f172a;
                border: 1.5px solid #0284c7;
                border-radius: 16px;
            }
            QLabel {
                background: transparent;
                background-color: transparent;
                color: #f8fafc;
            }
        """)

        # Soft drop shadow
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setColor(QColor(0, 0, 0, 220))
        shadow.setOffset(0, 8)
        self.card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(24, 20, 24, 20)
        card_layout.setSpacing(14)

        # Header: Icon Badge + Titles + Percentage
        header_row = QHBoxLayout()
        header_row.setSpacing(14)

        # Circular Icon Badge
        self.icon_badge = QLabel("🚀")
        self.icon_badge.setFixedSize(46, 46)
        self.icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_badge.setStyleSheet("""
            background-color: #1e293b;
            border: 1px solid #334155;
            border-radius: 23px;
            font-size: 22px;
        """)
        header_row.addWidget(self.icon_badge)

        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(2)
        self.lbl_title = QLabel("Creating PDF Document...")
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #f8fafc; background: transparent;")

        self.lbl_subtitle = QLabel("Applying template crop margins, confidential blur mask & barcode.")
        self.lbl_subtitle.setStyleSheet("font-size: 11px; color: #94a3b8; background: transparent;")
        self.lbl_subtitle.setWordWrap(True)
        title_vbox.addWidget(self.lbl_title)
        title_vbox.addWidget(self.lbl_subtitle)
        header_row.addLayout(title_vbox, 1)

        # Percentage Pill
        self.lbl_pct = QLabel("0%")
        self.lbl_pct.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_pct.setStyleSheet("""
            background-color: #1e293b;
            color: #38bdf8;
            font-weight: 700;
            font-size: 12px;
            padding: 5px 12px;
            border-radius: 12px;
            border: 1px solid #334155;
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
                background-color: #1e293b;
                border: none;
                border-radius: 3px;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #38bdf8);
                border-radius: 3px;
            }
        """)
        card_layout.addWidget(self.progress_bar)

        # Status Pill Box
        status_box = QFrame()
        status_box.setStyleSheet("""
            QFrame {
                background-color: #141e33;
                border: 1px solid #1e293b;
                border-radius: 8px;
            }
        """)
        status_layout = QHBoxLayout(status_box)
        status_layout.setContentsMargins(12, 8, 12, 8)
        status_layout.setSpacing(8)

        lbl_step_icon = QLabel("⚙️")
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
        btn_save = QPushButton("💾 Save Subject")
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
        btn_save = QPushButton("💾 Save Paper Code")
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
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create New Examination Project")
        self.setMinimumWidth(440)
        self.created_project_id = None
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("e.g. TestProject_2A098090")
        self.txt_desc = QLineEdit()
        self.txt_desc.setPlaceholderText("e.g. Semester End Examination 2026")
        self.chk_active = QCheckBox("Active Project")
        self.chk_active.setChecked(True)

        form.addRow("Project Name:*", self.txt_name)
        form.addRow("Description:", self.txt_desc)
        form.addRow("Status:", self.chk_active)
        layout.addLayout(form)

        btn_box = QHBoxLayout()
        btn_save = QPushButton("💾 Save Project")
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
        desc = self.txt_desc.text().strip()
        if not name:
            QMessageBox.warning(self, "Validation", "Project Name is required.")
            return
        db = get_db_connection()
        self.created_project_id = db.save_project(name, desc, is_active=self.chk_active.isChecked())
        self.accept()


class OSMCollapsibleSection(QWidget):
    """
    Sleek collapsible accordion section for OSM Navigation Sidebar.
    """
    def __init__(self, title: str, parent=None, is_expanded: bool = True):
        super().__init__(parent)
        self.is_expanded = is_expanded
        self._title = title
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header Toggle Button
        self.toggle_btn = QPushButton(f"{'▼' if self.is_expanded else '▶'}  {self._title}")
        self.toggle_btn.setObjectName("collapsibleSectionBtn")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.clicked.connect(self.toggle)
        layout.addWidget(self.toggle_btn)

        # Content Card
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(6, 6, 6, 8)
        self.content_layout.setSpacing(4)
        self.content_widget.setVisible(self.is_expanded)
        self.content_widget.setObjectName("collapsibleContentCard")
        layout.addWidget(self.content_widget)

    def toggle(self):
        self.is_expanded = not self.is_expanded
        self.content_widget.setVisible(self.is_expanded)
        self.toggle_btn.setText(f"{'▼' if self.is_expanded else '▶'}  {self._title}")

    def addWidget(self, widget: QWidget):
        self.content_layout.addWidget(widget)

    def addLayout(self, l):
        self.content_layout.addLayout(l)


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
        self.db = get_db_connection()
        self.watcher: Optional[HotFolderWatcher] = None
        self.batch_worker: Optional[BatchWorker] = None

        # Live Booklet State
        self.live_booklet_images: List[str] = []
        self.live_candidate_barcode: Optional[str] = None
        self.live_detected_pages: List[int] = []
        self.live_sequence_errors: List[dict] = []

        # Live Scan Session State
        self._live_session_active: bool = False
        self._live_session_pdf_path: Optional[str] = None
        self._live_session_pdf_dir: Optional[str] = None
        self._live_session_pdf_filename: Optional[str] = None
        self._live_session_pdf_images: List[str] = []

        self._setup_ui()
        self._load_masters_data()
        self._load_saved_project_configuration()
        self._refresh_records()

    def _setup_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(10)

        # -------------------------------------------------------------
        # Left OSM Navigation Sidebar
        # -------------------------------------------------------------
        self.nav_sidebar = QFrame()
        self.nav_sidebar.setObjectName("osmNavSidebar")
        self.nav_sidebar.setFixedWidth(260)
        nav_layout = QVBoxLayout(self.nav_sidebar)
        nav_layout.setContentsMargins(6, 8, 6, 8)
        nav_layout.setSpacing(8)

        # Title / Section Header
        lbl_brand = QLabel("📚 OSM NAVIGATION")
        lbl_brand.setObjectName("osmNavHeader")
        nav_layout.addWidget(lbl_brand)

        # =========================================================
        # Section 1: Operations Hub (Collapsible Accordion)
        # =========================================================
        self.sec_ops = OSMCollapsibleSection("🚀 Operations Hub", parent=self.nav_sidebar, is_expanded=True)

        self.btn_nav_config = QPushButton("📊  Project Dashboard")
        self.btn_nav_config.setObjectName("osmNavBtn")
        self.btn_nav_config.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_config.clicked.connect(self._nav_to_project_dashboard)
        self.sec_ops.addWidget(self.btn_nav_config)

        self.btn_nav_batch = QPushButton("📁  Batch Hot Folder")
        self.btn_nav_batch.setObjectName("osmNavBtn")
        self.btn_nav_batch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_batch.clicked.connect(lambda: self.switch_to_page(self.tab_batch))
        self.sec_ops.addWidget(self.btn_nav_batch)

        self.btn_nav_live = QPushButton("📖  Live Booklet Scan")
        self.btn_nav_live.setObjectName("osmNavBtn")
        self.btn_nav_live.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_live.clicked.connect(lambda: self.switch_to_page(self.tab_live))
        self.sec_ops.addWidget(self.btn_nav_live)

        self.btn_nav_records = QPushButton("📑  PDF Audit Records")
        self.btn_nav_records.setObjectName("osmNavBtn")
        self.btn_nav_records.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_records.clicked.connect(lambda: self.switch_to_page(self.tab_records))
        self.sec_ops.addWidget(self.btn_nav_records)

        nav_layout.addWidget(self.sec_ops)

        # =========================================================
        # Section 2: Master Data Registry (Collapsible Accordion)
        # =========================================================
        self.sec_masters = OSMCollapsibleSection("🏷️ Master Registry", parent=self.nav_sidebar, is_expanded=True)

        self.btn_nav_papers = QPushButton("📄  Paper Codes Master")
        self.btn_nav_papers.setObjectName("osmNavBtn")
        self.btn_nav_papers.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_papers.clicked.connect(lambda: self.switch_to_page(self.tab_papers))
        self.sec_masters.addWidget(self.btn_nav_papers)

        self.btn_nav_bc = QPushButton("🏷  Barcodes Master")
        self.btn_nav_bc.setObjectName("osmNavBtn")
        self.btn_nav_bc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_bc.clicked.connect(lambda: self.switch_to_page(self.tab_bc))
        self.sec_masters.addWidget(self.btn_nav_bc)

        self.btn_nav_tpl = QPushButton("📐  Templates Master")
        self.btn_nav_tpl.setObjectName("osmNavBtn")
        self.btn_nav_tpl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_tpl.clicked.connect(lambda: self.switch_to_page(self.tab_tpl))
        self.sec_masters.addWidget(self.btn_nav_tpl)

        nav_layout.addWidget(self.sec_masters)
        nav_layout.addStretch()
        main_layout.addWidget(self.nav_sidebar)

        # -------------------------------------------------------------
        # Right Stacked Content Area
        # -------------------------------------------------------------
        self.stack_pages = QStackedWidget()

        # Page 1: Project Configuration
        self.tab_config = QWidget()
        self._setup_project_config_tab()
        self.stack_pages.addWidget(self.tab_config)

        # Page 2: Batch Processing & Hot Folder
        self.tab_batch = QWidget()
        self._setup_batch_tab()
        self.stack_pages.addWidget(self.tab_batch)

        # Page 3: Live Booklet Scanning Mode
        self.tab_live = QWidget()
        self._setup_live_tab()
        self.stack_pages.addWidget(self.tab_live)

        # Page 4: PDF Audit Records
        self.tab_records = QWidget()
        self._setup_records_tab()
        self.stack_pages.addWidget(self.tab_records)

        # Master Data Pages
        self._setup_masters_pages()
        self.stack_pages.addWidget(self.tab_papers)
        self.stack_pages.addWidget(self.tab_bc)
        self.stack_pages.addWidget(self.tab_tpl)

        self.tab_masters = self.tab_papers  # Alias for backward-compatibility

        main_layout.addWidget(self.stack_pages, 1)

        # Nav map for button highlights
        self._nav_btn_map = {
            self.btn_nav_config: self.tab_config,
            self.btn_nav_batch: self.tab_batch,
            self.btn_nav_live: self.tab_live,
            self.btn_nav_records: self.tab_records,
            self.btn_nav_papers: self.tab_papers,
            self.btn_nav_bc: self.tab_bc,
            self.btn_nav_tpl: self.tab_tpl,
        }

        # Sub_tabs compatibility reference
        self.sub_tabs = self

        # Initial selection
        self.switch_to_page(self.tab_config)

    def switch_to_page(self, widget: QWidget):
        """Switches the right content area to the target page and highlights the sidebar button."""
        if hasattr(self, "stack_pages"):
            current = self.stack_pages.currentWidget()
            if current and current != widget:
                self._previous_page = current
            self.stack_pages.setCurrentWidget(widget)

        for btn, page in getattr(self, "_nav_btn_map", {}).items():
            is_active = (page == widget)
            btn.setProperty("active", "true" if is_active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        # Refresh live config banner whenever user navigates to Live Scan tab
        if hasattr(self, "tab_live") and widget == self.tab_live:
            self._update_live_config_banner()

    def _create_page_top_bar(self, breadcrumb_html: str, back_tooltip: str = "Return to Dashboard") -> QFrame:
        """Helper to create a top navigation bar with a Back button and breadcrumb title."""
        top_bar = QFrame()
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(0, 0, 0, 4)
        top_layout.setSpacing(12)

        btn_back = QPushButton("← Back to Dashboard")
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

    # -------------------------------------------------------------
    # Tab 1: Project Dashboard & Configuration Stack
    # -------------------------------------------------------------
    def _setup_project_config_tab(self):
        """
        Creates a 2-level stacked workflow:
        1. Projects Overview Dashboard (KPI stats, search, projects grid with '⚙️ Configure' triggers)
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
        header_title = QLabel("📊 Project Management & Digitization Dashboard")
        header_title.setObjectName("sectionTitle")
        header_sub = QLabel("Select any project below to configure settings, barcode stamping, and booklet rules")
        header_sub.setObjectName("subtleLabel")
        header_text_layout.addWidget(header_title)
        header_text_layout.addWidget(header_sub)
        header_row.addLayout(header_text_layout)
        header_row.addStretch()

        btn_new_proj_top = QPushButton("➕ Create New Project")
        btn_new_proj_top.setObjectName("accentButton")
        btn_new_proj_top.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new_proj_top.clicked.connect(self._open_new_project_dialog)
        header_row.addWidget(btn_new_proj_top)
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

        # Search Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.txt_search_projects = QLineEdit()
        self.txt_search_projects.setPlaceholderText("🔍 Filter projects by name, code, subject, template...")
        self.txt_search_projects.textChanged.connect(lambda txt: self._filter_table(self.table_projects, txt))
        toolbar.addWidget(self.txt_search_projects, 1)

        btn_refresh_proj = QPushButton("🔄 Refresh")
        btn_refresh_proj.clicked.connect(self._load_projects_table)
        toolbar.addWidget(btn_refresh_proj)

        layout.addLayout(toolbar)

        # Projects Overview Table
        self.table_projects = QTableWidget()
        self.table_projects.setColumnCount(8)
        self.table_projects.setHorizontalHeaderLabels([
            "ID", "Project Name", "Paper Code", "Template", "Barcode Stamp Rule", "Output Directory", "Status", "Actions"
        ])
        self.table_projects.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_projects.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_projects.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_projects.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_projects.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.table_projects.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        self.table_projects.verticalHeader().setVisible(False)
        self.table_projects.setAlternatingRowColors(True)
        self.table_projects.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_projects.verticalHeader().setDefaultSectionSize(44)
        self.table_projects.doubleClicked.connect(self._on_project_table_double_clicked)
        layout.addWidget(self.table_projects, 1)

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

        self.btn_back_to_projects = QPushButton("← Back to Projects Dashboard")
        self.btn_back_to_projects.setObjectName("backNavBtn")
        self.btn_back_to_projects.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back_to_projects.clicked.connect(self.back_to_projects_dashboard)
        top_layout.addWidget(self.btn_back_to_projects)

        self.lbl_config_breadcrumb = QLabel("📁 Projects / ⚙ <b>Configuration Settings</b>")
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
        header_title = QLabel("⚙ Project Configuration & Booklet Digitization")
        header_title.setObjectName("sectionTitle")
        self.lbl_config_subtitle = QLabel("Configure settings for selected project")
        self.lbl_config_subtitle.setObjectName("subtleLabel")
        header_layout.addWidget(header_title)
        header_layout.addWidget(self.lbl_config_subtitle)
        layout.addLayout(header_layout)

        # 1. Project Details Card
        card_details = QGroupBox("📄 Project Details")
        card_details_layout = QFormLayout(card_details)
        card_details_layout.setContentsMargins(16, 20, 16, 16)
        card_details_layout.setSpacing(12)

        proj_row = QHBoxLayout()
        self.combo_project_select = QComboBox()
        self.combo_project_select.setMinimumWidth(320)
        self.combo_project_select.currentIndexChanged.connect(self._on_project_changed)
        self.btn_new_project = QPushButton("➕ New Project")
        self.btn_new_project.setObjectName("accentButton")
        self.btn_new_project.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new_project.clicked.connect(self._open_new_project_dialog)
        proj_row.addWidget(self.combo_project_select)
        proj_row.addWidget(self.btn_new_project)
        proj_row.addStretch()

        card_details_layout.addRow("Select Project:*", proj_row)
        layout.addWidget(card_details)

        # 2. Configuration Settings Card (Requirements 2, 3, 5)
        card_settings = QGroupBox("🔧 Configuration Settings & Target Profiles")
        card_settings_layout = QFormLayout(card_settings)
        card_settings_layout.setContentsMargins(16, 20, 16, 16)
        card_settings_layout.setSpacing(14)

        # Barcode Dropdown + Incorporator Setup (Requirement 2 & 3)
        bc_row = QHBoxLayout()
        self.combo_barcode = QComboBox()
        self.combo_barcode.setMinimumWidth(340)
        self.btn_add_barcode = QPushButton("🏷 Setup Barcode Rule")
        self.btn_add_barcode.setObjectName("accentButton")
        self.btn_add_barcode.clicked.connect(self._open_barcode_editor_dialog)
        bc_row.addWidget(self.combo_barcode)
        bc_row.addWidget(self.btn_add_barcode)
        bc_row.addStretch()
        card_settings_layout.addRow("Barcode Stamp Rule (2):*", bc_row)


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
        self.btn_edit_template = QPushButton("✏️ Edit Template")
        self.btn_edit_template.setObjectName("infoButton")
        self.btn_edit_template.setToolTip("Edit the currently selected template")
        self.btn_edit_template.clicked.connect(lambda: self._open_visual_template_dialog())

        self.btn_new_template = QPushButton("➕ New Template")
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

        self.spin_config_brightness = QSpinBox()
        self.spin_config_brightness.setRange(-100, 100)
        self.spin_config_brightness.setValue(0)

        # Input Folder (Requirement 3)
        in_row = QHBoxLayout()
        default_in = os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/")
        self.txt_config_input_folder = QLineEdit(default_in)
        self.btn_browse_config_in = QPushButton("📁 Browse")
        self.btn_browse_config_in.clicked.connect(lambda: self._browse_folder(self.txt_config_input_folder))
        in_row.addWidget(self.txt_config_input_folder)
        in_row.addWidget(self.btn_browse_config_in)
        card_settings_layout.addRow("Input Folder (3):*", in_row)

        # Output Folder (Requirement 3 & 4)
        out_row = QHBoxLayout()
        default_out = "OSM/1/1/copies"
        self.txt_config_output_folder = QLineEdit(default_out)
        self.btn_browse_config_out = QPushButton("📁 Browse")
        self.btn_browse_config_out.clicked.connect(lambda: self._browse_folder(self.txt_config_output_folder))
        out_row.addWidget(self.txt_config_output_folder)
        out_row.addWidget(self.btn_browse_config_out)
        card_settings_layout.addRow("Output Folder (3, 4):*", out_row)

        # OCR Checkboxes
        self.chk_enable_ocr_val = QCheckBox("🔍 Enable Sequence OCR (Page Number Verification)")
        self.chk_enable_ocr_val.setChecked(True)
        self.chk_enable_ocr_val.setToolTip("Uncheck to turn Sequence OCR OFF for continuous, uninterrupted scanning without page number checks.")
        self.chk_enable_ocr_val.toggled.connect(self._on_ocr_val_toggled)
        card_settings_layout.addRow("", self.chk_enable_ocr_val)

        self.chk_enable_manual_correction = QCheckBox("✏ Enable Manual Correction for Failed OCR")
        self.chk_enable_manual_correction.setChecked(True)
        card_settings_layout.addRow("", self.chk_enable_manual_correction)

        # Page Capture Format (Single Page vs Two Pages in One Image)
        layout_box = QVBoxLayout()
        layout_box.setSpacing(4)

        self.combo_page_layout = QComboBox()
        self.combo_page_layout.setMinimumHeight(32)
        self.combo_page_layout.addItem("📄 Single Page (1 Page per Scan / Image)", "single")
        self.combo_page_layout.addItem("📖 Two Pages in One Image (Facing Pages Spread / Booklet)", "facing_spread")
        self.combo_page_layout.currentIndexChanged.connect(self._on_page_layout_changed)
        layout_box.addWidget(self.combo_page_layout)

        # Facing Spread Options Container
        self.facing_options_container = QWidget()
        facing_opt_layout = QVBoxLayout(self.facing_options_container)
        facing_opt_layout.setContentsMargins(4, 2, 4, 2)
        facing_opt_layout.setSpacing(4)

        self.chk_auto_split_facing = QCheckBox("✂ Auto-Split Spread into 2 Individual Pages in Output PDF")
        self.chk_auto_split_facing.setChecked(True)
        self.chk_auto_split_facing.setToolTip("Automatically splits open booklet spreads into Left Page and Right Page so each page is individually validated and added to the PDF.")
        facing_opt_layout.addWidget(self.chk_auto_split_facing)

        self.chk_first_spread_cover = QCheckBox("📑 First Opening: Inside Cover on Left (No #) + Page 1 on Right")
        self.chk_first_spread_cover.setChecked(True)
        self.chk_first_spread_cover.setToolTip("Enables automatic handling for answer booklets where the first spread has student instructions on the left and Page 1 on the right.")
        facing_opt_layout.addWidget(self.chk_first_spread_cover)

        layout_box.addWidget(self.facing_options_container)
        self.facing_options_container.setVisible(False)

        card_settings_layout.addRow("Page Capture Format:*", layout_box)

        # Info Callout Banner
        info_banner = QLabel("ℹ Selected barcode will be incorporated onto every page of the output PDF. Template crop margin and confidential blur mask will be applied automatically during PDF creation.")
        info_banner.setObjectName("infoBanner")
        info_banner.setWordWrap(True)
        card_settings_layout.addRow("", info_banner)

        # Required fields hint
        lbl_required = QLabel("* Required fields")
        lbl_required.setObjectName("subtleLabel")
        card_settings_layout.addRow("", lbl_required)

        layout.addWidget(card_settings)

        # Inline Direct PDF Loader Widget
        self.direct_pdf_loader = QWidget()
        loader_box = QVBoxLayout(self.direct_pdf_loader)
        loader_box.setContentsMargins(14, 12, 14, 12)
        loader_box.setSpacing(6)
        self.direct_pdf_loader.setStyleSheet(
            "background-color: #141e33; border: 1px solid #0284c7; border-radius: 8px;"
        )
        self.lbl_direct_pdf_status = QLabel("⏳ <b>Creating PDF Document...</b> Applying template crop, blur mask & barcode stamping.")
        self.lbl_direct_pdf_status.setStyleSheet("color: #38bdf8; font-size: 13px;")
        self.progress_direct_pdf = QProgressBar()
        self.progress_direct_pdf.setFixedHeight(8)
        self.progress_direct_pdf.setRange(0, 0)
        self.progress_direct_pdf.setStyleSheet(
            "QProgressBar { background-color: #1e293b; border: none; border-radius: 4px; } "
            "QProgressBar::chunk { background-color: #0284c7; border-radius: 4px; }"
        )
        loader_box.addWidget(self.lbl_direct_pdf_status)
        loader_box.addWidget(self.progress_direct_pdf)
        self.direct_pdf_loader.setVisible(False)
        layout.addWidget(self.direct_pdf_loader)

        # Action Buttons (Requirement 4)
        btn_bar = QHBoxLayout()
        btn_bar.setSpacing(12)

        btn_back_bottom = QPushButton("← Back to Projects")
        btn_back_bottom.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_back_bottom.clicked.connect(self.back_to_projects_dashboard)

        self.btn_save_config = QPushButton("💾 Save Configuration")
        self.btn_save_config.setObjectName("infoButton")
        self.btn_save_config.clicked.connect(self._save_project_configuration)

        self.btn_start_project_scan = QPushButton("📸 Start Scanning (PDF On-The-Go)")
        self.btn_start_project_scan.setObjectName("primaryButton")
        self.btn_start_project_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_project_scan.setToolTip("Save configuration and start scanning immediately, creating PDF on the go")
        self.btn_start_project_scan.clicked.connect(self._on_start_scanning_from_config)

        self.btn_gen_pdf_direct = QPushButton("🚀 [4] Create PDF && Save in Output Folder")
        self.btn_gen_pdf_direct.setObjectName("accentButton")
        self.btn_gen_pdf_direct.clicked.connect(self._generate_pdf_direct)

        self.btn_batch_mode = QPushButton("📂 Batch Ingestion & Hot Folder")
        self.btn_batch_mode.clicked.connect(self._jump_to_batch_and_run)

        btn_bar.addWidget(btn_back_bottom)
        btn_bar.addStretch()
        btn_bar.addWidget(self.btn_save_config)
        btn_bar.addWidget(self.btn_start_project_scan)
        btn_bar.addWidget(self.btn_batch_mode)
        btn_bar.addWidget(self.btn_gen_pdf_direct)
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

        # Top Navigation Bar with Back Button
        top_bar = self._create_page_top_bar("📁 Projects / ⚡ <b>Batch Validation & Hot-Folder Watcher</b>")
        self.btn_batch_back = top_bar.findChild(QPushButton)
        layout.addWidget(top_bar)

        # Folder Selectors
        folders_group = QGroupBox("Directory Setup & Target Profile")
        f_layout = QFormLayout(folders_group)

        in_row = QHBoxLayout()
        self.txt_batch_input_folder = QLineEdit(os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/"))
        self.btn_browse_in = QPushButton("📁 Browse...")
        self.btn_browse_in.clicked.connect(lambda: self._browse_folder(self.txt_batch_input_folder))
        in_row.addWidget(self.txt_batch_input_folder)
        in_row.addWidget(self.btn_browse_in)
        f_layout.addRow("Input Scans Folder:", in_row)

        out_row = QHBoxLayout()
        self.txt_batch_output_folder = QLineEdit("OSM/1/1/copies")
        self.btn_browse_out = QPushButton("📁 Browse...")
        self.btn_browse_out.clicked.connect(lambda: self._browse_folder(self.txt_batch_output_folder))
        out_row.addWidget(self.txt_batch_output_folder)
        out_row.addWidget(self.btn_browse_out)
        f_layout.addRow("Output PDFs Folder:", out_row)

        layout.addWidget(folders_group)

        # Actions & Watcher Controls
        ctrl_layout = QHBoxLayout()

        self.btn_start_batch = QPushButton("▶ Run Batch Validation & PDF Generation")
        self.btn_start_batch.setObjectName("primaryButton")
        self.btn_start_batch.setFixedHeight(38)
        self.btn_start_batch.clicked.connect(self._run_batch)
        ctrl_layout.addWidget(self.btn_start_batch)

        self.btn_toggle_watcher = QPushButton("⚡ Start Automated Hot-Folder Watcher")
        self.btn_toggle_watcher.setFixedHeight(38)
        self.btn_toggle_watcher.setStyleSheet("background-color: #0d9488; color: white; font-weight: bold;")
        self.btn_toggle_watcher.clicked.connect(self._toggle_watcher)
        ctrl_layout.addWidget(self.btn_toggle_watcher)

        layout.addLayout(ctrl_layout)

        # Progress bar
        self.progress_batch = QProgressBar()
        self.progress_batch.setValue(0)
        self.progress_batch.setFixedHeight(20)
        self.progress_batch.setTextVisible(True)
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

        # Top Navigation Bar with Back Button
        top_bar = self._create_page_top_bar("📁 Projects / 📖 <b>Live Booklet Scanning Assistant</b>")
        self.btn_live_back = top_bar.findChild(QPushButton)
        layout.addWidget(top_bar)

        # ─────────────────────────────────────────────────────────
        # Step 1: Configuration Status Banner
        # ─────────────────────────────────────────────────────────
        self.live_config_banner = QFrame()
        self.live_config_banner.setObjectName("liveConfigBanner")
        self.live_config_banner.setStyleSheet("""
            QFrame#liveConfigBanner {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #0f172a, stop:1 #1e293b);
                border: 1.5px solid #334155;
                border-radius: 10px;
                padding: 2px;
            }
        """)
        banner_layout = QHBoxLayout(self.live_config_banner)
        banner_layout.setContentsMargins(14, 10, 14, 10)
        banner_layout.setSpacing(12)

        # Status Indicator Dot
        self.lbl_cfg_dot = QLabel("●")
        self.lbl_cfg_dot.setFixedWidth(16)
        self.lbl_cfg_dot.setStyleSheet("color: #ef4444; font-size: 18px; background: transparent;")
        banner_layout.addWidget(self.lbl_cfg_dot)

        # Config Info Text
        cfg_info_col = QVBoxLayout()
        cfg_info_col.setSpacing(2)
        self.lbl_cfg_status_title = QLabel("⚙ Step 1: Configure Project First")
        self.lbl_cfg_status_title.setStyleSheet(
            "font-weight: 700; font-size: 13px; color: #f8fafc; background: transparent;"
        )
        self.lbl_cfg_status_detail = QLabel("No project configured. Select a project and configure settings before scanning.")
        self.lbl_cfg_status_detail.setStyleSheet(
            "font-size: 11px; color: #94a3b8; background: transparent;"
        )
        self.lbl_cfg_status_detail.setWordWrap(True)
        cfg_info_col.addWidget(self.lbl_cfg_status_title)
        cfg_info_col.addWidget(self.lbl_cfg_status_detail)
        banner_layout.addLayout(cfg_info_col, 1)

        # Quick-action buttons
        self.btn_live_configure = QPushButton("⚙️ Configure Project")
        self.btn_live_configure.setObjectName("infoButton")
        self.btn_live_configure.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_live_configure.clicked.connect(self._nav_to_project_dashboard)
        banner_layout.addWidget(self.btn_live_configure)

        self.btn_start_scan_session = QPushButton("▶  Start Scanning Session")
        self.btn_start_scan_session.setObjectName("primaryButton")
        self.btn_start_scan_session.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_scan_session.setEnabled(False)
        self.btn_start_scan_session.clicked.connect(self._start_live_scan_session)
        banner_layout.addWidget(self.btn_start_scan_session)

        self.btn_stop_scan_session = QPushButton("⏹  Stop Session")
        self.btn_stop_scan_session.setObjectName("dangerButton")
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
                background-color: #0c1628;
                border: 1px solid #0284c7;
                border-radius: 8px;
            }
        """)
        pdf_status_layout = QHBoxLayout(self.live_pdf_status_bar)
        pdf_status_layout.setContentsMargins(12, 7, 12, 7)
        pdf_status_layout.setSpacing(10)

        lbl_pdf_icon = QLabel("📄")
        lbl_pdf_icon.setStyleSheet("background: transparent; font-size: 16px;")
        pdf_status_layout.addWidget(lbl_pdf_icon)

        self.lbl_live_pdf_status = QLabel("PDF not started — begin scanning to create PDF on the go.")
        self.lbl_live_pdf_status.setStyleSheet(
            "color: #38bdf8; font-size: 12px; font-weight: 500; background: transparent;"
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

        ic_layout.addStretch()

        self.btn_compile_live = QPushButton("📑 Finalize & Save PDF")
        self.btn_compile_live.setObjectName("accentButton")
        self.btn_compile_live.setEnabled(False)
        self.btn_compile_live.setToolTip("Finalize, stamp barcode and save the current booklet PDF")
        self.btn_compile_live.clicked.connect(self._compile_live_booklet)
        ic_layout.addWidget(self.btn_compile_live)

        self.btn_clear_live = QPushButton("🗑 Reset Booklet")
        self.btn_clear_live.setObjectName("dangerButton")
        self.btn_clear_live.clicked.connect(self._reset_live_booklet)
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
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        # Top Navigation Bar with Back Button
        top_bar = self._create_page_top_bar("📁 Projects / 📑 <b>PDF Audit Records & Synchronized Booklets</b>")
        self.btn_records_back = top_bar.findChild(QPushButton)
        layout.addWidget(top_bar)

        # Search Bar
        search_row = QHBoxLayout()
        self.txt_search_records = QLineEdit()
        self.txt_search_records.setPlaceholderText("Search by Generated Barcode, PDF Name, or Inbuilt Barcode...")
        self.txt_search_records.textChanged.connect(self._search_records)
        search_row.addWidget(self.txt_search_records, 1)

        btn_refresh = QPushButton("🔄 Refresh")
        btn_refresh.clicked.connect(self._refresh_records)
        search_row.addWidget(btn_refresh)

        btn_sync = QPushButton("🔄 Sync with Server")
        btn_sync.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 4px 10px; border-radius: 4px;")
        btn_sync.clicked.connect(self._open_sync_dialog)
        search_row.addWidget(btn_sync)

        btn_open = QPushButton("📂 Open PDF File")
        btn_open.setObjectName("infoButton")
        btn_open.clicked.connect(self._open_selected_pdf)
        search_row.addWidget(btn_open)

        layout.addLayout(search_row)

        # Table
        self.table_records = QTableWidget()
        self.table_records.setColumnCount(8)
        self.table_records.setHorizontalHeaderLabels([
            "ID", "PDF Name", "Generated Barcode", "Inbuilt Barcode", "Pages", "Status", "Timestamp", "Server Sync"
        ])
        self.table_records.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_records.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_records.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table_records.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table_records.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        self.table_records.verticalHeader().setVisible(False)
        self.table_records.setAlternatingRowColors(True)
        self.table_records.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_records.verticalHeader().setDefaultSectionSize(40)
        self.table_records.doubleClicked.connect(self._open_selected_pdf)
        layout.addWidget(self.table_records)

    # -------------------------------------------------------------
    # Master Data Pages (Subjects, Paper Codes, Barcodes, Templates)
    # -------------------------------------------------------------
    def _setup_masters_pages(self):
        # 1. Subjects Page
        self.tab_sub = QWidget()
        sub_layout = QVBoxLayout(self.tab_sub)
        sub_layout.setContentsMargins(14, 14, 14, 14)
        sub_layout.setSpacing(10)

        top_bar_sub = self._create_page_top_bar("📚 Masters / <b>Subjects Registry</b>")
        sub_layout.addWidget(top_bar_sub)

        sub_toolbar = QHBoxLayout()
        self.txt_search_subjects = QLineEdit()
        self.txt_search_subjects.setPlaceholderText("🔍 Filter subjects by name or code...")
        self.txt_search_subjects.textChanged.connect(lambda txt: self._filter_table(self.table_subjects, txt))
        sub_toolbar.addWidget(self.txt_search_subjects, 1)

        btn_new_sub = QPushButton("➕ Add Subject")
        btn_new_sub.setObjectName("accentButton")
        btn_new_sub.clicked.connect(self._open_new_subject_dialog)
        sub_toolbar.addWidget(btn_new_sub)

        btn_ref_sub = QPushButton("🔄 Refresh")
        btn_ref_sub.clicked.connect(self._load_masters_data)
        sub_toolbar.addWidget(btn_ref_sub)
        sub_layout.addLayout(sub_toolbar)

        self.table_subjects = QTableWidget()
        self.table_subjects.setColumnCount(4)
        self.table_subjects.setHorizontalHeaderLabels(["ID", "Subject Name", "Subject Code", "Status"])
        self.table_subjects.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_subjects.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_subjects.verticalHeader().setVisible(False)
        self.table_subjects.setAlternatingRowColors(True)
        self.table_subjects.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_subjects.verticalHeader().setDefaultSectionSize(40)
        sub_layout.addWidget(self.table_subjects)

        # 2. Paper Codes Page
        self.tab_papers = QWidget()
        papers_layout = QVBoxLayout(self.tab_papers)
        papers_layout.setContentsMargins(14, 14, 14, 14)
        papers_layout.setSpacing(10)

        top_bar_papers = self._create_page_top_bar("📑 Masters / <b>Paper Codes Registry</b>")
        papers_layout.addWidget(top_bar_papers)

        paper_toolbar = QHBoxLayout()
        self.txt_search_papers = QLineEdit()
        self.txt_search_papers.setPlaceholderText("🔍 Filter paper codes by code or description...")
        self.txt_search_papers.textChanged.connect(lambda txt: self._filter_table(self.table_papers, txt))
        paper_toolbar.addWidget(self.txt_search_papers, 1)

        btn_ref_papers = QPushButton("🔄 Refresh")
        btn_ref_papers.clicked.connect(self._load_masters_data)
        paper_toolbar.addWidget(btn_ref_papers)
        papers_layout.addLayout(paper_toolbar)

        self.table_papers = QTableWidget()
        self.table_papers.setColumnCount(4)
        self.table_papers.setHorizontalHeaderLabels(["ID", "Paper Code", "Description / Name", "Status"])
        self.table_papers.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_papers.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_papers.verticalHeader().setVisible(False)
        self.table_papers.setAlternatingRowColors(True)
        self.table_papers.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_papers.verticalHeader().setDefaultSectionSize(40)
        papers_layout.addWidget(self.table_papers)

        # 3. Barcodes Page
        self.tab_bc = QWidget()
        bc_layout = QVBoxLayout(self.tab_bc)
        bc_layout.setContentsMargins(14, 14, 14, 14)
        bc_layout.setSpacing(10)

        top_bar_bc = self._create_page_top_bar("🏷 Masters / <b>Barcode Rules & Specifications</b>")
        bc_layout.addWidget(top_bar_bc)

        bc_toolbar = QHBoxLayout()
        self.txt_search_barcodes = QLineEdit()
        self.txt_search_barcodes.setPlaceholderText("🔍 Filter barcode rules...")
        self.txt_search_barcodes.textChanged.connect(lambda txt: self._filter_table(self.table_barcodes, txt))
        bc_toolbar.addWidget(self.txt_search_barcodes, 1)

        btn_new_bc = QPushButton("➕ Setup Barcode Rule")
        btn_new_bc.setObjectName("accentButton")
        btn_new_bc.clicked.connect(self._open_barcode_editor_dialog)
        bc_toolbar.addWidget(btn_new_bc)

        btn_ref_bc = QPushButton("🔄 Refresh")
        btn_ref_bc.clicked.connect(self._load_masters_data)
        bc_toolbar.addWidget(btn_ref_bc)
        bc_layout.addLayout(bc_toolbar)

        self.table_barcodes = QTableWidget()
        self.table_barcodes.setColumnCount(6)
        self.table_barcodes.setHorizontalHeaderLabels([
            "ID", "Barcode Identifier", "Symbology", "Prefix", "Stamp Position", "Status"
        ])
        self.table_barcodes.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_barcodes.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_barcodes.verticalHeader().setVisible(False)
        self.table_barcodes.setAlternatingRowColors(True)
        self.table_barcodes.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_barcodes.verticalHeader().setDefaultSectionSize(40)
        bc_layout.addWidget(self.table_barcodes)

        # 4. Templates Page
        self.tab_tpl = QWidget()
        tpl_layout = QVBoxLayout(self.tab_tpl)
        tpl_layout.setContentsMargins(14, 14, 14, 14)
        tpl_layout.setSpacing(10)

        top_bar_tpl = self._create_page_top_bar("📐 Masters / <b>Visual Templates Registry</b>")
        tpl_layout.addWidget(top_bar_tpl)

        tpl_toolbar = QHBoxLayout()
        self.txt_search_templates = QLineEdit()
        self.txt_search_templates.setPlaceholderText("🔍 Filter templates...")
        self.txt_search_templates.textChanged.connect(lambda txt: self._filter_table(self.table_templates, txt))
        tpl_toolbar.addWidget(self.txt_search_templates, 1)

        btn_new_tpl = QPushButton("➕ Visual Template Creator")
        btn_new_tpl.setObjectName("accentButton")
        btn_new_tpl.clicked.connect(self._open_new_template_dialog)
        tpl_toolbar.addWidget(btn_new_tpl)

        btn_edit_tpl = QPushButton("✏️ Edit Selected")
        btn_edit_tpl.setObjectName("infoButton")
        btn_edit_tpl.clicked.connect(self._edit_selected_table_template)
        tpl_toolbar.addWidget(btn_edit_tpl)

        btn_del_tpl = QPushButton("🗑️ Delete")
        btn_del_tpl.setObjectName("dangerButton")
        btn_del_tpl.clicked.connect(self._delete_selected_table_template)
        tpl_toolbar.addWidget(btn_del_tpl)

        btn_ref_tpl = QPushButton("🔄 Refresh")
        btn_ref_tpl.clicked.connect(self._load_masters_data)
        tpl_toolbar.addWidget(btn_ref_tpl)
        tpl_layout.addLayout(tpl_toolbar)

        self.table_templates = QTableWidget()
        self.table_templates.setColumnCount(8)
        self.table_templates.setHorizontalHeaderLabels([
            "Template Name", "Total Pages", "Page Range", "Skip Pages", "DPI / Quality", "Page No ROI", "Blur Area", "Actions"
        ])
        self.table_templates.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_templates.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_templates.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_templates.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_templates.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table_templates.verticalHeader().setVisible(False)
        self.table_templates.setAlternatingRowColors(True)
        self.table_templates.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_templates.verticalHeader().setDefaultSectionSize(40)
        self.table_templates.doubleClicked.connect(self._on_template_table_double_clicked)
        tpl_layout.addWidget(self.table_templates)

    # -------------------------------------------------------------
    # Data Loading & Master Population
    # -------------------------------------------------------------
    def _load_projects(self):
        """Reloads projects, paper codes, and master tables from database."""
        self._load_masters_data()

    def _load_masters_data(self):
        # 1. Projects
        projects = self.db.get_projects(active_only=False)
        self.combo_project_select.blockSignals(True)
        self.combo_project_select.clear()
        for p in projects:
            status_suffix = "" if bool(p.get("IsActive", p.get("Status", 1))) else " (Inactive)"
            self.combo_project_select.addItem(f"{p['ProjectName']}{status_suffix}", p["ProjectId"])
        self.combo_project_select.blockSignals(False)

        # Populate Projects Overview Table & Stats
        self._load_projects_table()

        # 2. Subjects
        subjects = self.db.get_subjects()
        self.table_subjects.setRowCount(0)
        for s in subjects:
            row = self.table_subjects.rowCount()
            self.table_subjects.insertRow(row)
            self.table_subjects.setItem(row, 0, QTableWidgetItem(str(s["SubjectId"])))
            self.table_subjects.setItem(row, 1, QTableWidgetItem(s["SubName"]))
            self.table_subjects.setItem(row, 2, QTableWidgetItem(s["SubCode"]))
            self.table_subjects.setItem(row, 3, QTableWidgetItem("Active" if s.get("Status") else "Inactive"))

        # 3. Templates & Page Count Selector
        templates = self.db.get_templates()
        self.combo_template.blockSignals(True)
        self.combo_template.clear()
        self.table_templates.setRowCount(0)
        for t in templates:
            display_text = f"{t['template_name']} (Total: {t['total_pages']}, Range: {t.get('page_range', '1-'+str(t['total_pages']))})"
            self.combo_template.addItem(display_text, t["template_id"])
            row = self.table_templates.rowCount()
            self.table_templates.insertRow(row)

            # Store template_id in UserRole of the name item
            name_item = QTableWidgetItem(t["template_name"])
            name_item.setData(Qt.ItemDataRole.UserRole, t["template_id"])

            self.table_templates.setItem(row, 0, name_item)
            self.table_templates.setItem(row, 1, QTableWidgetItem(str(t["total_pages"])))
            self.table_templates.setItem(row, 2, QTableWidgetItem(str(t.get("page_range", ""))))
            self.table_templates.setItem(row, 3, QTableWidgetItem(str(t.get("skip_pages", 0))))
            self.table_templates.setItem(row, 4, QTableWidgetItem(f"{t.get('dpi', 300)} DPI / {t.get('quality', 90)}%"))
            has_pno = bool(t.get("has_page_number", True))
            pno_pos = str(t.get("page_no_position", "") or "")
            pno_display = pno_pos if has_pno else "❌ Not Available"
            self.table_templates.setItem(row, 5, QTableWidgetItem(pno_display))
            self.table_templates.setItem(row, 6, QTableWidgetItem(str(t.get("blur_area") or "-")))

            # Inline Action Buttons in table
            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 2, 4, 2)
            action_layout.setSpacing(6)

            btn_row_edit = QPushButton("✏️ Edit")
            btn_row_edit.setStyleSheet("background-color: #0284c7; color: white; padding: 2px 8px; font-size: 11px; border-radius: 3px;")
            tpl_data_copy = dict(t)
            btn_row_edit.clicked.connect(lambda _, t_data=tpl_data_copy: self._open_visual_template_dialog(t_data))

            btn_row_del = QPushButton("🗑️")
            btn_row_del.setStyleSheet("background-color: #dc2626; color: white; padding: 2px 6px; font-size: 11px; border-radius: 3px;")
            btn_row_del.setToolTip("Delete this template")
            t_id = t["template_id"]
            t_name = t["template_name"]
            btn_row_del.clicked.connect(lambda _, tid=t_id, tn=t_name: self._confirm_delete_template(tid, tn))

            action_layout.addWidget(btn_row_edit)
            action_layout.addWidget(btn_row_del)
            self.table_templates.setCellWidget(row, 7, action_widget)

        self.combo_template.blockSignals(False)
        if self.combo_template.currentIndex() >= 0:
            self._on_template_selection_changed(self.combo_template.currentIndex())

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
                self.combo_page_count_selector.addItem(f"📖 {p} Pages Booklet", p)
            self.combo_page_count_selector.blockSignals(False)
            self._is_syncing_page_count = False

        # 4. Barcodes
        barcodes = self.db.get_barcodes()
        self.combo_barcode.clear()
        self.table_barcodes.setRowCount(0)
        for b in barcodes:
            pos = b.get("Position", "TOP_RIGHT")
            display_text = f"{b['BarcodeText']} ({b['BarcodeType']}, Stamp: {pos})"
            self.combo_barcode.addItem(display_text, b["BarcodeId"])
            row = self.table_barcodes.rowCount()
            self.table_barcodes.insertRow(row)
            self.table_barcodes.setItem(row, 0, QTableWidgetItem(str(b["BarcodeId"])))
            self.table_barcodes.setItem(row, 1, QTableWidgetItem(b["BarcodeText"]))
            self.table_barcodes.setItem(row, 2, QTableWidgetItem(b["BarcodeType"]))
            self.table_barcodes.setItem(row, 3, QTableWidgetItem(b.get("Prefix", "EXAM")))
            self.table_barcodes.setItem(row, 4, QTableWidgetItem(str(pos)))
            self.table_barcodes.setItem(row, 5, QTableWidgetItem("Active" if b.get("Status") else "Inactive"))

        # 5. Paper Codes (Populates dropdown with Project Papers mapping PaperId to Papers)
        curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else None
        self._load_project_papers_dropdown(curr_p_id)

        paper_codes = self.db.get_paper_codes()
        self.table_papers.setRowCount(0)
        for pc in paper_codes:
            row = self.table_papers.rowCount()
            self.table_papers.insertRow(row)
            self.table_papers.setItem(row, 0, QTableWidgetItem(str(pc["PaperId"])))
            self.table_papers.setItem(row, 1, QTableWidgetItem(pc["PaperCode"]))
            self.table_papers.setItem(row, 2, QTableWidgetItem(pc["PaperName"]))
            self.table_papers.setItem(row, 3, QTableWidgetItem("Active" if pc.get("Status") else "Inactive"))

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

    def _load_projects_table(self):
        """Populates the Projects Overview table with enriched metadata and action buttons."""
        if not hasattr(self, "table_projects"):
            return

        projects_data = self.db.get_all_projects_with_details()
        self.table_projects.setRowCount(0)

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

        for p in projects_data:
            row = self.table_projects.rowCount()
            self.table_projects.insertRow(row)

            # Col 0: ID
            p_id = p.get("ProjectId")
            item_id = QTableWidgetItem(f"#{p_id}")
            item_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_projects.setItem(row, 0, item_id)

            # Col 1: Project Name
            item_name = QTableWidgetItem(f"📁  {p.get('ProjectName', 'Untitled')}")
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

            # Col 5: Output Directory
            curr_pp = p.get("ProjectPaperId") or p.get("PaperId") or 1
            default_p_out = f"OSM/{p_id}/{curr_pp}/copies"
            raw_out = str(p.get("output_folder") or "")
            if not raw_out or "server/osm" in raw_out.lower():
                out_folder = default_p_out
            else:
                out_folder = self.db.format_relative_db_path(raw_out)
            item_out = QTableWidgetItem(out_folder)
            item_out.setToolTip(out_folder)
            self.table_projects.setItem(row, 5, item_out)

            # Col 6: Status (Interactive Toggle Badge)
            is_active = bool(p.get("IsActive", p.get("Status", 1)))
            btn_status = QPushButton("● ACTIVE" if is_active else "○ INACTIVE")
            btn_status.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_status.setToolTip("Click to toggle Active / Inactive status")
            if is_active:
                btn_status.setStyleSheet("""
                    QPushButton {
                        background-color: #064e3b;
                        color: #34d399;
                        border: 1px solid #059669;
                        border-radius: 12px;
                        font-weight: 800;
                        font-size: 11px;
                        padding: 3px 12px;
                    }
                    QPushButton:hover {
                        background-color: #047857;
                        color: #ffffff;
                    }
                """)
            else:
                btn_status.setStyleSheet("""
                    QPushButton {
                        background-color: #451a1a;
                        color: #f87171;
                        border: 1px solid #dc2626;
                        border-radius: 12px;
                        font-weight: 800;
                        font-size: 11px;
                        padding: 3px 12px;
                    }
                    QPushButton:hover {
                        background-color: #991b1b;
                        color: #ffffff;
                    }
                """)
            btn_status.clicked.connect(lambda _, target_id=p_id, cur_st=is_active: self._toggle_project_status(target_id, not cur_st))

            status_container = QWidget()
            status_container.setStyleSheet("background: transparent;")
            sc_layout = QHBoxLayout(status_container)
            sc_layout.setContentsMargins(4, 3, 4, 3)
            sc_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sc_layout.addWidget(btn_status)
            self.table_projects.setCellWidget(row, 6, status_container)

            # Col 7: Actions (Configure Button)
            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 3, 4, 3)
            action_layout.setSpacing(4)

            btn_cfg = QPushButton("⚙️ Configure")
            btn_cfg.setObjectName("tableActionBtn")
            btn_cfg.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_cfg.setToolTip(f"Open and configure settings for {p.get('ProjectName')}")
            btn_cfg.clicked.connect(lambda _, target_id=p_id: self.open_project_configuration(target_id))

            action_layout.addWidget(btn_cfg)
            self.table_projects.setCellWidget(row, 7, action_widget)

    def _toggle_project_status(self, project_id: int, new_status: bool):
        """Toggles a project between Active and Inactive."""
        success = self.db.update_project_status(project_id, new_status)
        if success:
            self._load_masters_data()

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
        if idx >= 0:
            self.combo_project_select.blockSignals(True)
            self.combo_project_select.setCurrentIndex(idx)
            self.combo_project_select.blockSignals(False)

        self._load_saved_project_configuration()

        p_name = self.combo_project_select.currentText()
        if hasattr(self, "lbl_config_breadcrumb"):
            self.lbl_config_breadcrumb.setText(f"📁 Projects / ⚙ <b>{p_name}</b> - Configuration")

        if hasattr(self, "project_stack"):
            self.project_stack.setCurrentIndex(1)

    def back_to_projects_dashboard(self):
        """Returns back to the projects dashboard overview."""
        self._load_projects_table()
        if hasattr(self, "project_stack"):
            self.project_stack.setCurrentIndex(0)

    def _compute_default_output_folder(self, project_id: Any = None, paper_id: Any = None, current_text: Optional[str] = None) -> str:
        """
        Computes dynamic standard output folder: OSM/{project_id}/{paper_id}/copies.
        Ensures folder structure follows the standard relative format.
        """
        p_id = str(project_id or (self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else 1) or 1)
        pp_id = str(paper_id or (self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else 1) or 1)
        
        raw_text = current_text if current_text is not None else (self.txt_config_output_folder.text().strip() if hasattr(self, "txt_config_output_folder") else "")
        raw_norm = (raw_text or "OSM").replace("\\", "/").rstrip("/")
        
        # Strip existing /{pid}/{paperid}/copies, /test, /copies, etc. from base
        base = re.sub(r"/test$", "", raw_norm, flags=re.IGNORECASE)
        base = re.sub(r"/\d+/\d+/copies$", "", base, flags=re.IGNORECASE)
        base = re.sub(r"/copies$", "", base, flags=re.IGNORECASE)
        base = self.db.format_relative_db_path(base) if hasattr(self, "db") else "OSM"
        if not base or base.strip() == "" or "server/osm" in base.lower():
            base = "OSM"
            
        if base == "OSM" or base.startswith("OSM"):
            return f"OSM/{p_id}/{pp_id}/copies"
        return f"{base}/{p_id}/{pp_id}/copies"

    def _on_paper_code_selection_changed(self, idx: int):
        """Updates Output Folder field when selected Paper Code changes."""
        curr_p_id = self.combo_project_select.currentData() if hasattr(self, "combo_project_select") else 1
        curr_paper_id = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else 1
        new_path = self._compute_default_output_folder(project_id=curr_p_id, paper_id=curr_paper_id)
        if hasattr(self, "txt_config_output_folder"):
            self.txt_config_output_folder.setText(new_path)
        if hasattr(self, "txt_batch_output_folder"):
            self.txt_batch_output_folder.setText(new_path)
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
            self.lbl_config_breadcrumb.setText(f"📁 Projects / ⚙ <b>{p_name}</b> - Configuration")

        if not cfg:
            curr_paper_id = self.combo_paper_code.currentData() or 1
            default_out = self._compute_default_output_folder(project_id=curr_p_id, paper_id=curr_paper_id)
            self.txt_config_output_folder.setText(default_out)
            self.txt_batch_output_folder.setText(default_out)
            return

        # Match Combos
        if cfg.get("TemplateId"):
            idx = self.combo_template.findData(cfg["TemplateId"])
            if idx >= 0:
                self.combo_template.setCurrentIndex(idx)
        elif self.combo_template.count() > 0:
            self.combo_template.setCurrentIndex(0)
        self._on_template_selection_changed(self.combo_template.currentIndex())

        if cfg.get("BarcodeId"):
            idx = self.combo_barcode.findData(cfg["BarcodeId"])
            if idx >= 0:
                self.combo_barcode.setCurrentIndex(idx)

        pap_val = cfg.get("ProjectPaperId") or cfg.get("PaperId")
        if pap_val:
            idx = self.combo_paper_code.findData(pap_val)
            if idx >= 0:
                self.combo_paper_code.blockSignals(True)
                self.combo_paper_code.setCurrentIndex(idx)
                self.combo_paper_code.blockSignals(False)

        # Folders
        if cfg.get("input_folder"):
            self.txt_config_input_folder.setText(cfg["input_folder"])
            self.txt_batch_input_folder.setText(cfg["input_folder"])

        saved_out = (cfg.get("output_folder") or "").strip()
        curr_paper_id = self.combo_paper_code.currentData() or 1
        if not saved_out or "server/osm" in saved_out.lower():
            resolved_out = self._compute_default_output_folder(project_id=curr_p_id, paper_id=curr_paper_id)
        elif not saved_out.endswith("/copies"):
            resolved_out = self._compute_default_output_folder(project_id=curr_p_id, paper_id=curr_paper_id, current_text=saved_out)
        else:
            resolved_out = self.db.format_relative_db_path(saved_out)

        self.txt_config_output_folder.setText(resolved_out)
        self.txt_batch_output_folder.setText(resolved_out)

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

        has_pno_raw = tpl.get("has_page_number", 1)
        has_pno = False if (has_pno_raw is False or has_pno_raw == 0 or str(has_pno_raw).strip() == "0") else True
        if hasattr(self, "chk_enable_ocr_val"):
            self.chk_enable_ocr_val.blockSignals(True)
            self.chk_enable_ocr_val.setChecked(has_pno)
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
        if hasattr(self, "facing_options_container"):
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
        self._load_project_papers_dropdown(curr_p_id)
        self._load_saved_project_configuration()
        self._update_live_config_banner()

    def _on_page_layout_changed(self, index: int):
        is_facing = (self.combo_page_layout.currentData() == "facing_spread") if hasattr(self, "combo_page_layout") else False
        if hasattr(self, "facing_options_container"):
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
        if win and hasattr(win, "combo_scan_mode"):
            target_mode = "book" if is_facing else "single"
            idx_m = win.combo_scan_mode.findData(target_mode)
            if idx_m >= 0 and win.combo_scan_mode.currentIndex() != idx_m:
                win.combo_scan_mode.blockSignals(True)
                win.combo_scan_mode.setCurrentIndex(idx_m)
                win.combo_scan_mode.blockSignals(False)

    def _on_ocr_val_toggled(self, is_enabled: bool):
        """Notifies MainWindow and refreshes banners when Sequence OCR is toggled."""
        win = self.window()
        if not win or not hasattr(win, "_update_ocr_toggle_ui"):
            p = self.parent()
            while p:
                if hasattr(p, "_update_ocr_toggle_ui"):
                    win = p
                    break
                p = p.parent()
        if win and hasattr(win, "_update_ocr_toggle_ui"):
            win._update_ocr_toggle_ui(is_enabled)
        self._update_live_config_banner()

    def _save_project_configuration(self):
        curr_p_id = self.combo_project_select.currentData() or 1
        tpl_id = self.combo_template.currentData()
        bc_id = self.combo_barcode.currentData()
        proj_paper_id = self.combo_paper_code.currentData()
        in_dir = self.txt_config_input_folder.text().strip()
        out_dir = self.txt_config_output_folder.text().strip()

        if not in_dir or not out_dir:
            QMessageBox.warning(self, "Validation", "Input and Output folders are required.")
            return

        norm_out = self.db.format_relative_db_path(out_dir) if out_dir else f"OSM/{curr_p_id}/{proj_paper_id}/copies"

        is_facing = (self.combo_page_layout.currentData() == "facing_spread") if hasattr(self, "combo_page_layout") else False
        self.db.save_project_configuration({
            "project_id": curr_p_id,
            "template_id": tpl_id,
            "barcode_id": bc_id,
            "project_paper_id": proj_paper_id,
            "paper_id": proj_paper_id,
            "input_folder": in_dir,
            "output_folder": norm_out,
            "enable_ocr_validation": self.chk_enable_ocr_val.isChecked(),
            "enable_manual_correction": self.chk_enable_manual_correction.isChecked(),
            "pages_per_image": 2 if is_facing else 1,
            "page_layout": "facing_spread" if is_facing else "single",
            "auto_split_facing": self.chk_auto_split_facing.isChecked() if (is_facing and hasattr(self, "chk_auto_split_facing")) else False,
            "first_spread_inside_cover": self.chk_first_spread_cover.isChecked() if (is_facing and hasattr(self, "chk_first_spread_cover")) else False,
        })

        # Sync batch tab folders and text
        self.txt_config_output_folder.setText(norm_out)
        self.txt_batch_input_folder.setText(in_dir)
        self.txt_batch_output_folder.setText(norm_out)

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
    def _open_visual_template_dialog(self, template_data: Optional[Dict[str, Any]] = None):
        if template_data is None:
            tpl_id = self.combo_template.currentData()
            template_data = self.db.get_template_by_id(tpl_id) if tpl_id else None
        dlg = VisualTemplateEditorDialog(template_data=template_data, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            self._load_saved_project_configuration()

    def _open_new_template_dialog(self):
        dlg = VisualTemplateEditorDialog(template_data=None, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            self._load_saved_project_configuration()

    def _edit_selected_table_template(self):
        curr_row = self.table_templates.currentRow()
        if curr_row < 0:
            QMessageBox.information(self, "Edit Template", "Please select a template from the table first.")
            return
        tpl_name_item = self.table_templates.item(curr_row, 0)
        if tpl_name_item:
            tpl_id = tpl_name_item.data(Qt.ItemDataRole.UserRole)
            if tpl_id:
                tpl = self.db.get_template_by_id(int(tpl_id))
                if tpl:
                    self._open_visual_template_dialog(tpl)

    def _on_template_table_double_clicked(self, index):
        row = index.row()
        tpl_name_item = self.table_templates.item(row, 0)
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
        curr_row = self.table_templates.currentRow()
        if curr_row < 0:
            QMessageBox.information(self, "Delete Template", "Please select a template from the table first.")
            return
        tpl_name_item = self.table_templates.item(curr_row, 0)
        if tpl_name_item:
            tpl_id = tpl_name_item.data(Qt.ItemDataRole.UserRole)
            tpl_name = tpl_name_item.text()
            if tpl_id:
                self._confirm_delete_template(int(tpl_id), tpl_name)

    def _open_barcode_editor_dialog(self):
        bc_id = self.combo_barcode.currentData()
        active_bc = None
        if bc_id:
            for b in self.db.get_barcodes():
                if b["BarcodeId"] == bc_id:
                    active_bc = b
                    break
        dlg = BarcodeConfigDialog(barcode_data=active_bc, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            self._load_saved_project_configuration()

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
        dlg = ProjectDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            if getattr(dlg, "created_project_id", None):
                self.open_project_configuration(dlg.created_project_id)
            else:
                self._load_saved_project_configuration()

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
            "BarcodeText": "EXAM_STD",
            "BarcodeType": "Code 128",
            "Prefix": "EXAM2026",
            "Position": "TOP_RIGHT",
            "CustomFormat": "{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}"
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
        out_dir = self.txt_config_output_folder.text().strip()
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
        self.btn_batch_mode.setEnabled(True)

    def _on_direct_pdf_finished(self, success_count: int, error_messages: list, target_out: str, tpl: dict):
        self._reset_direct_pdf_ui()
        self._refresh_records()

        bc_cfg = self._get_active_barcode_config()
        if success_count > 0 and len(error_messages) == 0:
            QMessageBox.information(
                self,
                "PDF Generation Success",
                f"✅ Successfully created {success_count} PDF(s) in:\n{target_out}\n\n"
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
            brightness=cfg_brightness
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
        status = "✔ VALID" if data["success"] else "✖ FAILED"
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
            f"Batch processing completed!\n\n✔ Successful Booklets: {valid}\n✖ Quarantined / Failed: {failed}"
        )

    # -------------------------------------------------------------
    # Hot Folder Automation Watcher
    # -------------------------------------------------------------
    def _toggle_watcher(self):
        if self.watcher and self.watcher.is_alive():
            self.watcher.stop()
            self.watcher = None
            self.btn_toggle_watcher.setText("⚡ Start Automated Hot-Folder Watcher")
            self.btn_toggle_watcher.setStyleSheet("background-color: #0d9488; color: white; font-weight: bold;")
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
            self.btn_toggle_watcher.setText("⏹ Stop Automated Hot-Folder Watcher")
            self.btn_toggle_watcher.setStyleSheet("background-color: #ef4444; color: white; font-weight: bold;")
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
            # Session is running — lock banner to active state
            self.lbl_cfg_dot.setStyleSheet("color: #22c55e; font-size: 18px; background: transparent;")
            self.live_config_banner.setStyleSheet("""
                QFrame#liveConfigBanner {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #052e16, stop:1 #14532d);
                    border: 1.5px solid #16a34a;
                    border-radius: 10px;
                }
            """)
            pages_scanned = len(self.live_booklet_images)
            tpl = self._get_active_template_config()
            total_exp = int(tpl.get("total_pages", 32))
            self.lbl_cfg_status_title.setText(f"🟢 Scanning Session Active — {pages_scanned} / {total_exp} pages scanned")
            self.lbl_cfg_status_detail.setText(
                f"Project: {proj_name}  |  Output: {out_dir}"
            )
            self.btn_start_scan_session.setVisible(False)
            self.btn_stop_scan_session.setVisible(True)
            self.btn_live_configure.setEnabled(False)
        elif is_configured:
            self.lbl_cfg_dot.setStyleSheet("color: #22c55e; font-size: 18px; background: transparent;")
            self.live_config_banner.setStyleSheet("""
                QFrame#liveConfigBanner {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #0f172a, stop:1 #1e293b);
                    border: 1.5px solid #16a34a;
                    border-radius: 10px;
                }
            """)
            paper_text = self.combo_paper_code.currentText() if hasattr(self, "combo_paper_code") else ""
            tpl_text = self.combo_template.currentText() if hasattr(self, "combo_template") else ""
            self.lbl_cfg_status_title.setText("✅ Step 1: Project Configured — Ready to Scan")
            self.lbl_cfg_status_detail.setText(
                f"Project: {proj_name}  |  Paper: {paper_text}  |  Template: {tpl_text[:40]}  |  Output: {out_dir}"
            )
            self.btn_start_scan_session.setEnabled(True)
            self.btn_start_scan_session.setVisible(True)
            self.btn_stop_scan_session.setVisible(False)
            self.btn_live_configure.setEnabled(True)
        else:
            self.lbl_cfg_dot.setStyleSheet("color: #ef4444; font-size: 18px; background: transparent;")
            self.live_config_banner.setStyleSheet("""
                QFrame#liveConfigBanner {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #0f172a, stop:1 #1e293b);
                    border: 1.5px solid #334155;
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
            self.lbl_cfg_status_title.setText("⚙ Step 1: Configure Project Before Scanning")
            self.lbl_cfg_status_detail.setText(
                f"⚠ Missing: {', '.join(missing)}. Click 'Configure Project' to set up."
            )
            self.btn_start_scan_session.setEnabled(False)
            self.btn_start_scan_session.setVisible(True)
            self.btn_stop_scan_session.setVisible(False)
            self.btn_live_configure.setEnabled(True)

    def _on_start_scanning_from_config(self):
        """Saves current configuration, verifies it, and initiates on-the-go scanning session."""
        self._save_project_configuration()
        if not self._check_scan_configuration():
            return
        self.switch_to_page(self.tab_live)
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
            return False, "No barcode rule selected. Please configure a barcode stamping rule."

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
                f"⚙️ Project Configuration Required:\n\n{err_msg}\n\nPlease configure project settings before scanning."
            )
            self._nav_to_project_dashboard()
            return False
        return True

    def _start_live_scan_session(self):
        """
        Validates configuration and initialises a live scan session.
        The session tracks scanned pages and builds a PDF on the go.
        """
        if not self._check_scan_configuration():
            return

        # Determine output PDF path for this session
        out_dir = self.txt_config_output_folder.text().strip()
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

        norm_out = out_dir.replace("\\", "/").rstrip("/")
        expected_suffix = f"/{proj_id}/{p_paper_id}/copies"
        if norm_out.endswith(expected_suffix) or norm_out.endswith("/copies"):
            proj_dir = norm_out
        else:
            proj_dir = os.path.join(out_dir, str(proj_id), str(p_paper_id), "copies").replace("\\", "/")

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
        self.live_candidate_barcode = None
        self.table_live_pages.setRowCount(0)

        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        self.lbl_live_counter.setText(f"<b>Progress:</b> 0 / {total_exp} Pages")
        self.lbl_live_status.setText("🟢 <b>Session Active</b> — Scan pages to build PDF on the go")

        # Show PDF status bar
        self.live_pdf_status_bar.setVisible(True)
        self.lbl_live_pdf_status.setText("⏳ Waiting for first scan to start PDF creation...")
        self.lbl_live_pdf_path.setText(self._live_session_pdf_path)

        # Enable finalize button now that session is active
        self.btn_compile_live.setEnabled(True)

        # Update banner to session-active state
        self._update_live_config_banner()

        # Emit session started signal
        self.live_session_started.emit({
            "project_id": proj_id,
            "project_name": proj_name,
            "paper_id": str(p_paper_id),
            "paper_name": self.combo_paper_code.currentText() if hasattr(self, "combo_paper_code") else str(p_paper_id),
            "total_pages": total_exp,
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
        reply = QMessageBox.question(
            self, "Stop Session",
            "Stop the current scanning session?\n\nScanned pages will be kept. You can still finalize the PDF manually.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._live_session_active = False
        self.lbl_live_status.setText("⏸ <b>Session Stopped</b> — Click 'Finalize & Save PDF' to complete")
        self._update_live_config_banner()
        self.live_session_stopped.emit()

    def on_live_scan_page_added(self, image_path: str):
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
            self.lbl_live_status.setText(f"⚠️ <b>Configuration Error:</b> {err_msg}")
            QMessageBox.warning(
                self, "Scan Configuration Error",
                f"Configuration check failed during scan:\n{err_msg}\n\nPDF was not updated for this page."
            )
            return

        # Automatic 2-page facing spread detection & splitting
        if getattr(self, "chk_auto_split_facing", None) and self.chk_auto_split_facing.isChecked():
            if cv2 is not None and os.path.exists(image_path):
                try:
                    img = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
                    if img is not None:
                        h_p, w_p = img.shape[:2]
                        if w_p > 1.15 * h_p:
                            # Spread detected: split into individual Left Page and Right Page
                            left_img, right_img = CZURImageProcessor.split_facing_pages(img)
                            base, ext = os.path.splitext(image_path)
                            left_path = f"{base}_pL{ext}"
                            right_path = f"{base}_pR{ext}"
                            cv2.imwrite(left_path, left_img)
                            cv2.imwrite(right_path, right_img)
                            # Ingest Left Page then Right Page sequentially
                            self.on_live_scan_page_added(left_path)
                            self.on_live_scan_page_added(right_path)
                            return
                except Exception as e:
                    logger.warning(f"Auto-split facing spread check error: {e}")

        self.live_booklet_images.append(image_path)
        scan_idx = len(self.live_booklet_images)
        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        skip_count = int(tpl.get("skip_pages", 1))

        row = self.table_live_pages.rowCount()
        self.table_live_pages.insertRow(row)
        self.table_live_pages.setItem(row, 0, QTableWidgetItem(f"Page {scan_idx}"))
        self.table_live_pages.setItem(row, 1, QTableWidgetItem("..."))
        self.table_live_pages.setItem(row, 2, QTableWidgetItem("Analyzing page in background..."))
        self.table_live_pages.setItem(row, 3, QTableWidgetItem("-"))

        st_item = QTableWidgetItem("⏳ Verifying...")
        st_item.setForeground(QColor("#38bdf8"))
        self.table_live_pages.setItem(row, 4, st_item)

        pdf_item = QTableWidgetItem("✍ Writing...")
        pdf_item.setForeground(QColor("#f59e0b"))
        self.table_live_pages.setItem(row, 5, pdf_item)

        self.lbl_live_counter.setText(f"<b>Progress:</b> {scan_idx} / {total_exp} Pages")

        # Update banner progress
        self._update_live_config_banner()

        # Build PDF on the go asynchronously in background (zero UI freeze)
        self._append_page_to_live_pdf(image_path, row, scan_idx)

        # Notify listeners
        self.live_session_page_added.emit({
            "page_idx": scan_idx,
            "total_pages": total_exp,
            "image_path": image_path,
            "pdf_path": getattr(self, "_live_session_pdf_path", "")
        })

        # Check if Sequence OCR is enabled
        enable_ocr = True
        if hasattr(self, "chk_enable_ocr_val"):
            enable_ocr = self.chk_enable_ocr_val.isChecked()

        if not enable_ocr:
            # Check barcode on scan #1 if barcode is configured
            candidate_bc = None
            if scan_idx == 1 and bool(tpl.get("has_barcode", True)):
                try:
                    bc_res = BarcodeReader.read_barcode_from_image(image_path, roi=tpl.get("barcode_dimensions"))
                    if bc_res.get("success"):
                        candidate_bc = bc_res.get("barcode")
                        self.live_candidate_barcode = candidate_bc
                        self.lbl_live_status.setText(f"🟢 <b>Active Booklet:</b> {self.live_candidate_barcode}")
                except Exception:
                    pass

            # Sequence OCR is turned OFF: bypass OCR analysis completely
            data = {
                "row": row,
                "scan_idx": scan_idx,
                "det_page": scan_idx,
                "exp_page": scan_idx,
                "raw_text": "[Sequence OCR: OFF]",
                "conf": 1.0,
                "status": f"✔ Page {scan_idx} (Sequence OCR Off)",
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
                st_item = QTableWidgetItem(f"✔ Page {scan_idx} (OCR Off)")
                st_item.setForeground(QColor("#22c55e"))
                self.table_live_pages.setItem(row, 4, st_item)

            self.lbl_live_status.setText(
                f"<span style='color: #22c55e;'>✔ Page {scan_idx} Saved:</span> Sequence OCR Off"
            )
            if not hasattr(self, "_live_page_data"):
                self._live_page_data = {}
            self._live_page_data[scan_idx] = data
            self.live_session_page_analyzed.emit(data)

            if scan_idx >= total_exp and getattr(self, "_live_session_active", False):
                self.lbl_live_status.setText(f"✅ <b>All {total_exp} pages scanned!</b> Finalizing PDF...")
                QTimer.singleShot(800, self._auto_finalize_live_pdf)
            return

        # Launch non-blocking background analysis thread with sequence history
        prev_pages = list(getattr(self, "live_detected_pages", []))
        worker = LiveScanPageWorker(
            row=row,
            scan_idx=scan_idx,
            image_path=image_path,
            template_config=tpl,
            skip_count=skip_count,
            total_exp=total_exp,
            previous_detected_pages=prev_pages
        )
        worker.page_analyzed.connect(self._on_live_page_analyzed)
        if not hasattr(self, '_active_live_workers'):
            self._active_live_workers = []
        self._active_live_workers.append(worker)
        worker.finished.connect(lambda: self._active_live_workers.remove(worker) if worker in self._active_live_workers else None)
        worker.start()

    def _on_live_page_analyzed(self, data: dict):
        row = data["row"]
        det_page = data.get("det_page")
        raw_text = data.get("raw_text", "")
        conf = data.get("conf", 0.0)
        status = data.get("status", "")
        is_seq_valid = data.get("is_seq_valid", True)
        seq_error_type = data.get("seq_error_type")
        candidate_bc = data.get("candidate_bc")
        scan_idx = data.get("scan_idx", 1)
        total_exp = data.get("total_exp", 32)
        is_skipped = data.get("is_skipped", False)

        if candidate_bc:
            self.live_candidate_barcode = candidate_bc
            self.lbl_live_status.setText(f"🟢 <b>Active Booklet:</b> {self.live_candidate_barcode}")

        # Track detected page numbers and sequence warnings
        if det_page is not None and not is_skipped:
            if not hasattr(self, "live_detected_pages"):
                self.live_detected_pages = []
            self.live_detected_pages.append(det_page)

        if not is_seq_valid and seq_error_type:
            if not hasattr(self, "live_sequence_errors"):
                self.live_sequence_errors = []
            self.live_sequence_errors.append(data)
            self.lbl_live_status.setText(
                f"<span style='color: #ef4444; font-weight: bold;'>⚠️ Page {scan_idx} Sequence Error:</span> {status}"
            )
        else:
            self.lbl_live_status.setText(
                f"<span style='color: #22c55e;'>✔ Page {scan_idx} Verified:</span> {status}"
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

        # Notify MainWindow and other listeners of sequence analysis result
        self.live_session_page_analyzed.emit(data)

        if scan_idx >= total_exp and getattr(self, "_live_session_active", False):
            # Auto-notify that all pages are in; prompt finalize
            self.lbl_live_status.setText(f"✅ <b>All {total_exp} pages scanned!</b> Finalizing PDF...")
            # Auto-finalize after a short delay
            QTimer.singleShot(800, self._auto_finalize_live_pdf)

    def _on_live_table_row_double_clicked(self, index):
        """Allows double-clicking any row in the live table to open the correction dialog."""
        row = index.row()
        scan_idx = row + 1
        if hasattr(self, "_live_page_data") and scan_idx in self._live_page_data:
            data = self._live_page_data[scan_idx]
            self.show_sequence_correction_dialog(data, parent=self.window() or self)
        elif 0 <= row < len(self.live_booklet_images):
            tpl = self._get_active_template_config()
            data = {
                "row": row,
                "scan_idx": scan_idx,
                "total_exp": int(tpl.get("total_pages", 32)),
                "exp_page": scan_idx,
                "det_page": self.live_detected_pages[row] if hasattr(self, "live_detected_pages") and row < len(self.live_detected_pages) else None,
                "raw_text": "",
                "conf": 0.0,
                "status": "Review page",
                "seq_error_type": "REVIEW",
                "image_path": self.live_booklet_images[row]
            }
            self.show_sequence_correction_dialog(data, parent=self.window() or self)

    def show_sequence_correction_dialog(self, data: dict, parent: Optional[QWidget] = None):
        """Displays interactive sequence correction dialog with document image for manual verification."""
        if getattr(self, "_correction_dialog_active", False):
            return
        self._correction_dialog_active = True
        try:
            from czur_app.ui.sequence_correction_dialog import SequenceCorrectionDialog

            tpl = self._get_active_template_config()
            pno_roi = tpl.get("page_no_position")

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
                parent=dialog_parent
            )
            res = dlg.exec()
            if res == QDialog.DialogCode.Accepted:
                scan_idx = data.get("scan_idx", 1)
                if dlg.result_action == "CORRECT":
                    self.apply_manual_page_correction(scan_idx, dlg.corrected_page_number)
                elif dlg.result_action == "SPLIT":
                    self.split_and_apply_two_pages(scan_idx, dlg.split_left_page, dlg.split_right_page)
                elif dlg.result_action == "CORRECT_SPREAD":
                    self.apply_manual_spread_correction(scan_idx, dlg.split_left_page, dlg.split_right_page)
                elif dlg.result_action == "RESCAN":
                    self.discard_and_rescan_page(scan_idx)
                elif dlg.result_action == "IGNORE":
                    self.accept_page_warning(scan_idx)
        finally:
            self._correction_dialog_active = False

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
            st_item = QTableWidgetItem(f"✔ Corrected: Page {corrected_page}")
            st_item.setForeground(QColor("#22c55e"))
            f = st_item.font()
            f.setBold(True)
            st_item.setFont(f)
            self.table_live_pages.setItem(row, 4, st_item)

        self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>✔ Page {scan_idx} manually corrected to Page {corrected_page}</span>")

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
            "status": f"✔ Manually corrected to Page {corrected_page}",
            "is_seq_valid": True,
            "seq_error_type": None,
            "total_exp": total_exp,
            "image_path": self.live_booklet_images[row] if row < len(self.live_booklet_images) else ""
        }
        if hasattr(self, "_live_page_data"):
            self._live_page_data[scan_idx] = data_update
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
                st_l = QTableWidgetItem("✔ Inside Cover (Skipped)")
                st_l.setForeground(QColor("#38bdf8"))
                self.table_live_pages.setItem(row, 4, st_l)
            else:
                self.table_live_pages.setItem(row, 1, QTableWidgetItem(f"{left_page} (Split L)"))
                self.table_live_pages.setItem(row, 2, QTableWidgetItem(f"Facing Spread Left -> Page {left_page}"))
                st_l = QTableWidgetItem(f"✔ Page {left_page} (Split)")
                st_l.setForeground(QColor("#22c55e"))
                self.table_live_pages.setItem(row, 4, st_l)

            # Insert new row for Right Page
            self.table_live_pages.insertRow(row + 1)
            self.table_live_pages.setItem(row + 1, 0, QTableWidgetItem(f"Page {row + 2}"))
            self.table_live_pages.setItem(row + 1, 1, QTableWidgetItem(f"{right_page} (Split R)"))
            self.table_live_pages.setItem(row + 1, 2, QTableWidgetItem(f"Facing Spread Right -> Page {right_page}"))
            self.table_live_pages.setItem(row + 1, 3, QTableWidgetItem("-"))
            st_r = QTableWidgetItem(f"✔ Page {right_page} (Split)")
            st_r.setForeground(QColor("#22c55e"))
            self.table_live_pages.setItem(row + 1, 4, st_r)
            self.table_live_pages.setItem(row + 1, 5, QTableWidgetItem("✔ Included"))

            # Re-index remaining rows
            for r in range(self.table_live_pages.rowCount()):
                self.table_live_pages.setItem(r, 0, QTableWidgetItem(f"Page {r + 1}"))

            tpl = self._get_active_template_config()
            total_exp = int(tpl.get("total_pages", 32))
            cur_count = len(self.live_booklet_images)
            self.lbl_live_counter.setText(f"<b>Progress:</b> {cur_count} / {total_exp} Pages")
            if left_page == 0:
                self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>✔ Spread split into Inside Cover and Page {right_page}!</span>")
            else:
                self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>✔ Spread split into Page {left_page} and Page {right_page}!</span>")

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
                "status": f"✔ Split into Pages {left_page} & {right_page}",
                "is_seq_valid": True,
                "seq_error_type": None,
                "total_exp": total_exp,
                "image_path": left_path
            }
            if hasattr(self, "_live_page_data"):
                self._live_page_data[scan_idx] = data_update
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
            st_item = QTableWidgetItem(f"✔ Spread: Pages {left_page} & {right_page}")
            st_item.setForeground(QColor("#22c55e"))
            f = st_item.font()
            f.setBold(True)
            st_item.setFont(f)
            self.table_live_pages.setItem(row, 4, st_item)

        self.lbl_live_status.setText(f"<span style='color: #22c55e; font-weight: bold;'>✔ Scan #{scan_idx} verified as Spread Pages {left_page} & {right_page}</span>")

        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        data_update = {
            "row": row,
            "scan_idx": scan_idx,
            "det_page": right_page,
            "exp_page": right_page,
            "raw_text": f"Spread Pages: {left_page} & {right_page}",
            "conf": 1.0,
            "status": f"✔ Verified as Spread Pages {left_page} & {right_page}",
            "is_seq_valid": True,
            "seq_error_type": None,
            "total_exp": total_exp,
            "image_path": self.live_booklet_images[row] if row < len(self.live_booklet_images) else ""
        }
        if hasattr(self, "_live_page_data"):
            self._live_page_data[scan_idx] = data_update
        self.live_session_page_analyzed.emit(data_update)

    def discard_and_rescan_page(self, scan_idx: int):
        """Discards the specified scanned page and rebuilds the draft on-the-go PDF so operator can rescan."""
        row = scan_idx - 1
        if 0 <= row < len(self.live_booklet_images):
            self.live_booklet_images.pop(row)

        if hasattr(self, "_live_session_pdf_images") and 0 <= row < len(self._live_session_pdf_images):
            self._live_session_pdf_images.pop(row)

        if hasattr(self, "live_detected_pages") and 0 <= row < len(self.live_detected_pages):
            self.live_detected_pages.pop(row)

        if hasattr(self, "live_sequence_errors"):
            self.live_sequence_errors = [e for e in self.live_sequence_errors if e.get("scan_idx") != scan_idx]

        if hasattr(self, "_live_page_data") and scan_idx in self._live_page_data:
            del self._live_page_data[scan_idx]

        # Remove row from live table and re-index remaining rows if any
        if row < self.table_live_pages.rowCount():
            self.table_live_pages.removeRow(row)

        for r in range(self.table_live_pages.rowCount()):
            self.table_live_pages.setItem(r, 0, QTableWidgetItem(f"Page {r + 1}"))

        # If doc_manager has this page in project gallery, remove it as well
        if hasattr(self, "doc_manager") and self.doc_manager:
            if row < len(self.doc_manager.pages):
                self.doc_manager.delete_page(row)

        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        cur_count = len(self.live_booklet_images)
        self.lbl_live_counter.setText(f"<b>Progress:</b> {cur_count} / {total_exp} Pages")
        self.lbl_live_status.setText(f"<span style='color: #f59e0b; font-weight: bold;'>🔄 Page {scan_idx} discarded. Place correct page and scan.</span>")

        # Asynchronously regenerate the draft on-the-go PDF without the discarded page
        session_path = getattr(self, "_live_session_pdf_path", None)
        if session_path and hasattr(self, "_live_session_pdf_images") and self._live_session_pdf_images:
            try:
                bc_cfg = self._get_active_barcode_config()
                skip_bright = (
                    {p.processed_path for p in self.doc_manager.pages if getattr(p, "template_brightness_applied", False)}
                    if getattr(self, "doc_manager", None) else set()
                )
                pdf_worker = LivePdfWorker(
                    image_paths=list(self._live_session_pdf_images),
                    output_pdf_path=session_path,
                    row=cur_count - 1,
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
                self.lbl_live_pdf_status.setText(f"⚠ PDF re-slice error: {e}")

        # Notify MainWindow
        win = self.window()
        if hasattr(win, "lbl_banner_detail"):
            win.lbl_banner_detail.setText(
                f"<span style='color: #f59e0b; font-weight: bold;'>🔄 Page {scan_idx} Discarded:</span> "
                f"Please place the correct page on the scanner ({cur_count}/{total_exp} scanned)."
            )
            if hasattr(win, "btn_banner_correct"):
                win.btn_banner_correct.setVisible(False)
            win.status_bar.showMessage(f"🔄 Page {scan_idx} discarded for rescan. Please capture the correct page.", 6000)
        if hasattr(win, "gallery_view"):
            win.gallery_view.refresh_gallery(select_last=True)

    def accept_page_warning(self, scan_idx: int):
        """Operator explicitly overrides and accepts warning without altering page image or PDF."""
        row = scan_idx - 1
        if hasattr(self, "live_sequence_errors"):
            self.live_sequence_errors = [e for e in self.live_sequence_errors if e.get("scan_idx") != scan_idx]

        if row < self.table_live_pages.rowCount():
            st_item = QTableWidgetItem("⚠ Accepted (Warning Overridden)")
            st_item.setForeground(QColor("#f59e0b"))
            self.table_live_pages.setItem(row, 4, st_item)

        self.lbl_live_status.setText(f"<span style='color: #f59e0b;'>⚠ Page {scan_idx} sequence warning accepted by operator</span>")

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
            win.status_bar.showMessage(f"⚠ Page {scan_idx} warning accepted. Ready for next scan.", 4000)

    def _append_page_to_live_pdf(self, image_path: str, row: int, scan_idx: int, sync: bool = False):
        """
        Appends the newly scanned image to the accumulated image list and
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
            self._live_session_pdf_images.append(image_path)

        pages_so_far = len(self._live_session_pdf_images)

        # Update PDF status column to "Writing..."
        if row < self.table_live_pages.rowCount():
            writing_item = QTableWidgetItem("✍ Writing...")
            writing_item.setForeground(QColor("#f59e0b"))
            self.table_live_pages.setItem(row, 5, writing_item)

        # Update status bar
        self.lbl_live_pdf_status.setText(
            f"✍ Writing page {scan_idx} to PDF... ({pages_so_far} page(s) total)"
        )

        try:
            tpl = self._get_active_template_config()
            bc_cfg = self._get_active_barcode_config()
            skip_bright = (
                {p.processed_path for p in self.doc_manager.pages if getattr(p, "template_brightness_applied", False)}
                if getattr(self, "doc_manager", None) else set()
            )

            # Launch LivePdfWorker
            pdf_worker = LivePdfWorker(
                image_paths=self._live_session_pdf_images,
                output_pdf_path=session_path,
                row=row,
                scan_idx=scan_idx,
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

            # If synchronous execution requested or running in headless test, wait for completion
            if sync or getattr(self, "_sync_pdf_mode", False) or not self.isVisible():
                pdf_worker.wait()
        except Exception as e:
            if row < self.table_live_pages.rowCount():
                err_item = QTableWidgetItem("⚠ Error")
                err_item.setForeground(QColor("#ef4444"))
                err_item.setToolTip(str(e))
                self.table_live_pages.setItem(row, 5, err_item)
            self.lbl_live_pdf_status.setText(f"⚠ PDF worker error: {e}")

    def _on_live_pdf_completed(self, data: dict):
        """Callback from background LivePdfWorker when draft PDF compilation completes."""
        row = data.get("row", 0)
        scan_idx = data.get("scan_idx", 0)
        pages_so_far = data.get("pages_so_far", 0)
        success = data.get("success", False)
        err = data.get("error", "")

        if row < self.table_live_pages.rowCount():
            if success:
                ok_item = QTableWidgetItem(f"🟢 Written (p{scan_idx})")
                ok_item.setForeground(QColor("#22c55e"))
                self.table_live_pages.setItem(row, 5, ok_item)
                self.lbl_live_pdf_status.setText(
                    f"🟢 PDF updated — {pages_so_far} page(s) written to draft PDF"
                )
            else:
                err_item = QTableWidgetItem("⚠ Write failed")
                err_item.setForeground(QColor("#ef4444"))
                if err:
                    err_item.setToolTip(err)
                self.table_live_pages.setItem(row, 5, err_item)
                self.lbl_live_pdf_status.setText(
                    f"⚠ Failed to write page {scan_idx} to PDF: {err or 'Check folder permissions'}"
                )

    def _auto_finalize_live_pdf(self):
        """Called automatically when all expected pages are scanned. Prompts the user to finalize."""
        if not getattr(self, "_live_session_active", False):
            return
        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        seq_errors = getattr(self, "live_sequence_errors", [])
        if seq_errors:
            err_items = "\n".join(f"  • Scan {e.get('scan_idx')}: {e.get('status')}" for e in seq_errors[:5])
            if len(seq_errors) > 5:
                err_items += f"\n  • ... and {len(seq_errors) - 5} more warning(s)"
            prompt_msg = (
                f"All {total_exp} pages have been scanned into draft PDF, but page sequence warnings were detected:\n\n"
                f"{err_items}\n\n"
                "Do you want to finalize this PDF now, or review/rescan pages first?"
            )
            title = "⚠️ Sequence Warnings Detected"
        else:
            prompt_msg = (
                f"All {total_exp} pages have been scanned and sequence is verified according to configuration!\n\n"
                "Finalize now? This will:\n"
                "  • Stamp the tracking barcode onto every page\n"
                "  • Validate the complete booklet\n"
                "  • Save the final PDF and log to audit records\n\n"
                "Click Yes to finalize, or No to review first."
            )
            title = "📑 All Pages Scanned (Sequence Verified)"

        reply = QMessageBox.question(
            self,
            title,
            prompt_msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._compile_live_booklet(auto_finalize=True)

    def _compile_live_booklet(self, auto_finalize: bool = False, show_dialog: bool = True):
        """Finalizes the live booklet: stamps barcode, validates, saves final PDF, logs to DB."""
        if not self.live_booklet_images:
            if show_dialog:
                QMessageBox.warning(self, "No Pages", "No scanned pages in current booklet.")
            return

        out_dir = self.txt_config_output_folder.text().strip()
        proj_id = str(self.combo_project_select.currentData() or "1")
        paper_id_raw = self.combo_paper_code.currentData() if hasattr(self, 'combo_paper_code') else None
        paper_id = str(paper_id_raw or "1")

        bc_cfg = self._get_active_barcode_config()
        pfx = bc_cfg.get("Prefix", "EXAM2026")
        tpl = self._get_active_template_config()

        # Validate template configuration against live booklet images
        is_tpl_valid, tpl_err = PDFGenerator.validate_template_configuration(tpl, self.live_booklet_images, strict_page_count=True)
        if not is_tpl_valid:
            if show_dialog:
                QMessageBox.critical(self, "Template Configuration Error", f"Cannot create PDF for booklet:\n\n{tpl_err}")
            return False

        booklet_id = self.live_candidate_barcode or f"BOOKLET_{len(self.live_booklet_images)}P"
        final_bc = BarcodeReader.format_tracking_barcode(pfx, booklet_id)
        p_paper_id = self.db._resolve_project_paper_id(paper_id, project_id=proj_id)
        norm_out = out_dir.replace("\\", "/").rstrip("/")
        expected_suffix = f"/{proj_id}/{p_paper_id}/copies"
        if norm_out.endswith(expected_suffix) or norm_out.endswith("/copies"):
            proj_dir = norm_out
        else:
            proj_dir = os.path.join(out_dir, str(proj_id), str(p_paper_id), "copies").replace("\\", "/")
        try:
            os.makedirs(proj_dir, exist_ok=True)
        except Exception as e:
            QMessageBox.critical(self, "Output Directory Error", f"Cannot create output directory:\n{proj_dir}\n\nError: {e}")
            return

        # Use the session's draft PDF path if available, otherwise generate final path
        session_path = getattr(self, "_live_session_pdf_path", None)
        out_pdf_path = os.path.join(proj_dir, f"{final_bc}.pdf")

        # If on-the-go images list is populated use it; otherwise use the booklet images directly
        images_to_finalize = getattr(self, "_live_session_pdf_images", None) or self.live_booklet_images

        # Update status
        self.lbl_live_pdf_status.setText(f"⏳ Finalizing PDF — stamping barcode '{final_bc}' onto all pages...")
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
            skip_brightness_paths=skip_bright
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

            self.db.insert_pdf_record(
                pdf_name=f"{final_bc}.pdf",
                pdf_location=os.path.abspath(out_pdf_path),
                generated_barcode=final_bc,
                inbuilt_barcode=self.live_candidate_barcode,
                total_pages=len(images_to_finalize),
                status="pending",
                project_id=proj_id,
                projectpaperid=paper_id_raw,
                paper_id=paper_id_raw,
                project_paper_id=paper_id_raw,
                remarks=seq_remarks
            )
            self._refresh_records()
            self.lbl_live_pdf_status.setText(f"✅ PDF finalized and saved: {out_pdf_path}")
            self.live_session_finalized.emit({
                "pdf_path": os.path.abspath(out_pdf_path),
                "barcode": final_bc,
                "pages": len(images_to_finalize)
            })
            if show_dialog:
                QMessageBox.information(
                    self, "PDF Created",
                    f"✅ Booklet PDF successfully finalized!\n\n"
                    f"File: {out_pdf_path}\n"
                    f"Pages: {len(images_to_finalize)}\n"
                    f"Barcode: {final_bc}\n"
                    f"Sequence Status: {seq_remarks}\n\n"
                    "The record has been logged to PDF Audit Records."
                )
            self._reset_live_booklet(keep_session_active=True)
        else:
            self.lbl_live_pdf_status.setText("⚠ PDF finalization failed. Check output folder and try again.")
            QMessageBox.critical(self, "Error", "Failed to assemble live booklet PDF.")

    def _reset_live_booklet(self, keep_session_active: bool = False):
        """Resets current booklet table/images; optionally keeps the On-The-Go PDF session open for the next booklet."""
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

        self.live_booklet_images.clear()
        self.live_candidate_barcode = None
        self.live_detected_pages = []
        self.live_sequence_errors = []
        self.table_live_pages.setRowCount(0)
        self._live_session_pdf_images = []

        tpl = self._get_active_template_config()
        total_exp = int(tpl.get("total_pages", 32))
        self.lbl_live_counter.setText(f"<b>Progress:</b> 0 / {total_exp} Pages")

        if keep_session_active:
            self._live_session_active = True
            proj_id = str(self.combo_project_select.currentData() or "1")
            paper_id = str((self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None) or "1")
            p_paper_id = self.db._resolve_project_paper_id(paper_id, project_id=proj_id)
            out_dir = self.txt_config_output_folder.text().strip()
            norm_out = out_dir.replace("\\", "/").rstrip("/")
            expected_suffix = f"/{proj_id}/{p_paper_id}/copies"
            if norm_out.endswith(expected_suffix) or norm_out.endswith("/copies"):
                proj_dir = norm_out
            else:
                proj_dir = os.path.join(out_dir, str(proj_id), str(p_paper_id), "copies").replace("\\", "/")
            ts_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            self._live_session_pdf_path = os.path.join(proj_dir, f"LIVE_{ts_str}.pdf").replace("\\", "/")
            self.lbl_live_status.setText("🟢 <b>Session Active</b> — Ready for next booklet (On-The-Go PDF)")
            self.live_pdf_status_bar.setVisible(True)
            self.lbl_live_pdf_status.setText("⏳ Ready for next booklet — scan page 1 to build PDF on the go...")
            self.lbl_live_pdf_path.setText(self._live_session_pdf_path)
            self.btn_compile_live.setEnabled(True)
            self._update_live_config_banner()
            return

        # Clear session state completely
        self._live_session_active = False
        self._live_session_pdf_path = None
        self.lbl_live_status.setText("<b>Booklet Status:</b> Idle — configure project and start a new session")

        # Hide PDF status bar
        self.live_pdf_status_bar.setVisible(False)

        # Disable finalize button
        self.btn_compile_live.setEnabled(False)

        # Refresh configuration banner
        self._update_live_config_banner()
        self.live_session_stopped.emit()

    # -------------------------------------------------------------
    # Records & Traceability
    # -------------------------------------------------------------
    def _refresh_records(self):
        records = self.db.get_pdf_records(limit=200)
        self._populate_records_table(records)

    def _search_records(self, query: str):
        query = query.strip()
        records = self.db.get_pdf_records(limit=200, search_query=query if query else None)
        self._populate_records_table(records)

    def _populate_records_table(self, records: List[Dict[str, Any]]):
        self.table_records.setRowCount(0)
        for r in records:
            row = self.table_records.rowCount()
            self.table_records.insertRow(row)

            self.table_records.setItem(row, 0, QTableWidgetItem(str(r.get("id", ""))))
            self.table_records.setItem(row, 1, QTableWidgetItem(str(r.get("pdf_name", ""))))
            self.table_records.setItem(row, 2, QTableWidgetItem(str(r.get("generated_barcode", ""))))
            self.table_records.setItem(row, 3, QTableWidgetItem(str(r.get("inbuilt_barcode") or "-")))
            self.table_records.setItem(row, 4, QTableWidgetItem(str(r.get("total_pages", ""))))

            st = r.get("status") or "pending"
            st_item = QTableWidgetItem(st)
            if st.lower() == "valid":
                st_item.setForeground(QColor("#22c55e"))
            elif st.lower() == "pending":
                st_item.setForeground(QColor("#f59e0b"))
            else:
                st_item.setForeground(QColor("#ef4444"))
            self.table_records.setItem(row, 5, st_item)

            self.table_records.setItem(row, 6, QTableWidgetItem(str(r.get("created_at", ""))))
            self.table_records.item(row, 1).setData(Qt.ItemDataRole.UserRole, r.get("pdf_location", ""))

            # Server Sync Column
            sync_st = r.get("sync_status", 0)
            if sync_st == 1:
                sync_item = QTableWidgetItem("✓ Synced")
                sync_item.setForeground(QColor("#22c55e"))
                synced_at = r.get("synced_at")
                if synced_at:
                    sync_item.setToolTip(f"Successfully synced to server scripts on {synced_at}")
            elif sync_st == 2:
                sync_item = QTableWidgetItem("❌ Failed")
                sync_item.setForeground(QColor("#ef4444"))
                err = r.get("sync_error")
                if err:
                    sync_item.setToolTip(f"Sync error: {err}")
            else:
                sync_item = QTableWidgetItem("⏳ Pending")
                sync_item.setForeground(QColor("#f59e0b"))
                sync_item.setToolTip("Waiting for background sync to server scripts table")
            self.table_records.setItem(row, 7, sync_item)

    def _open_sync_dialog(self):
        from czur_app.ui.database_sync_dialog import DatabaseSyncDialog
        dlg = DatabaseSyncDialog(self)
        dlg.sync_completed.connect(self._refresh_records)
        dlg.exec()

    def _open_selected_pdf(self):
        row = self.table_records.currentRow()
        if row >= 0:
            item = self.table_records.item(row, 1)
            pdf_path = item.data(Qt.ItemDataRole.UserRole)
            target_path = pdf_path
            if target_path and not os.path.exists(target_path):
                out_base = self.txt_config_output_folder.text().strip()
                if target_path.lower().startswith("osm/"):
                    norm_out = out_base.replace("\\", "/")
                    idx = norm_out.lower().find("/osm")
                    cand0 = ""
                    if idx >= 0:
                        cand0 = f"{norm_out[:idx]}/{target_path}".replace("\\", "/")
                    parent_base = os.path.dirname(out_base.rstrip("/\\"))
                    cand1 = os.path.join(parent_base, target_path).replace("\\", "/")
                    cand2 = os.path.join(out_base, target_path[4:]).replace("\\", "/")
                    if cand0 and os.path.exists(cand0):
                        target_path = cand0
                    elif os.path.exists(cand1):
                        target_path = cand1
                    elif os.path.exists(cand2):
                        target_path = cand2
                else:
                    cand = os.path.join(out_base, target_path).replace("\\", "/")
                    if os.path.exists(cand):
                        target_path = cand

            if target_path and os.path.exists(target_path):
                if sys.platform == "win32":
                    os.startfile(target_path)
                elif sys.platform == "darwin":
                    subprocess.call(["open", target_path])
                else:
                    subprocess.call(["xdg-open", target_path])
            else:
                QMessageBox.warning(self, "Not Found", f"PDF file not found on disk: {pdf_path}")

    # -------------------------------------------------------------
    # Dynamic Role & Permission Enforcement
    # -------------------------------------------------------------
    def apply_permissions(self):
        """
        Dynamically enables/disables UI components and sub-tabs based on the active user's permissions.
        """
        can_create_proj = auth_manager.has_permission("CREATE_PROJECT")
        can_create_sub = auth_manager.has_permission("CREATE_SUBJECT")
        can_create_paper = auth_manager.has_permission("CREATE_PAPER")
        can_manage_templates = auth_manager.has_permission("MANAGE_TEMPLATES")
        can_manage_barcodes = auth_manager.has_permission("MANAGE_BARCODES")
        can_auto = auth_manager.has_permission("HOTFOLDER_AUTOMATION")
        can_gen_pdf = auth_manager.has_any_permission("CREATE_SCRIPT", "SCANNER_CONTROL")

        # Navigation Sidebar dynamic visibility (Only show nav buttons that are permitted)
        if hasattr(self, "sec_ops"):
            can_dash = auth_manager.has_any_permission("READ_PROJECT", "CREATE_PROJECT", "UPDATE_PROJECT")
            can_batch = auth_manager.has_any_permission("HOTFOLDER_AUTOMATION", "CREATE_SCRIPT")
            can_live = auth_manager.has_any_permission("LIVE_ASSISTANT", "CREATE_SCRIPT", "SCANNER_CONTROL")
            can_rec = auth_manager.has_any_permission("VIEW_REPORTS", "EXPORT_REPORTS", "READ_SCRIPT")
            can_masters = auth_manager.has_any_permission("MANAGE_TEMPLATES", "MANAGE_BARCODES", "CREATE_PAPER", "CREATE_SUBJECT")

            self.btn_nav_config.setVisible(can_dash)
            self.btn_nav_batch.setVisible(can_batch)
            self.btn_nav_live.setVisible(can_live)
            self.btn_nav_records.setVisible(can_rec)

            has_any_ops = can_dash or can_batch or can_live or can_rec
            self.sec_ops.setVisible(has_any_ops)
            self.sec_masters.setVisible(can_masters)

            self.btn_nav_papers.setVisible(can_masters and auth_manager.has_permission("CREATE_PAPER"))
            self.btn_nav_bc.setVisible(can_masters and auth_manager.has_permission("MANAGE_BARCODES"))
            self.btn_nav_tpl.setVisible(can_masters and auth_manager.has_permission("MANAGE_TEMPLATES"))

            # If current active page is hidden, switch to first visible
            cur = self.stack_pages.currentWidget()
            cur_btn = next((b for b, p in getattr(self, "_nav_btn_map", {}).items() if p == cur), None)
            if cur_btn is None or not cur_btn.isVisible():
                for btn, p in getattr(self, "_nav_btn_map", {}).items():
                    if btn.isVisible():
                        self.switch_to_page(p)
                        break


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


