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

import os
import subprocess
import sys
import threading
from typing import Dict, Any, List, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QThread
from PyQt6.QtGui import QIcon, QColor, QFont, QPixmap, QImage
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QSpinBox, QCheckBox, QTabWidget,
    QGroupBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QFileDialog, QMessageBox, QProgressBar, QTextEdit, QSplitter,
    QDialog, QFormLayout, QFrame, QScrollArea
)

from database.connection import get_db_connection
from services.file_loader import FileLoader
from services.barcode_reader import BarcodeReader
from services.page_number_validator import PageNumberValidator
from services.watcher import HotFolderWatcher
from utils.pdf_generator import PDFGenerator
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
        validate_pages: bool = True
    ):
        super().__init__()
        self.input_folder = input_folder
        self.output_folder = output_folder
        self.project_name = project_name
        self.barcode_prefix = barcode_prefix
        self.template_config = template_config
        self.barcode_config = barcode_config or {}
        self.validate_pages = validate_pages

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
                validate_page_numbers=self.validate_pages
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

class LiveScanPageWorker(QThread):
    page_analyzed = pyqtSignal(dict)

    def __init__(self, row: int, scan_idx: int, image_path: str, template_config: dict, skip_count: int, total_exp: int):
        super().__init__()
        self.row = row
        self.scan_idx = scan_idx
        self.image_path = image_path
        self.template_config = template_config
        self.skip_count = skip_count
        self.total_exp = total_exp

    def run(self):
        candidate_bc = None
        if self.scan_idx == 1 and bool(self.template_config.get("has_barcode", True)):
            try:
                bc_res = BarcodeReader.read_barcode_from_image(self.image_path, roi=self.template_config.get("barcode_dimensions"))
                if bc_res.get("success"):
                    candidate_bc = bc_res.get("barcode")
            except Exception:
                pass

        det_page = None
        raw_text = ""
        conf = 0.0
        status = "VALID"

        if self.scan_idx <= self.skip_count:
            status = "COVER_PAGE"
            raw_text = "[Cover / Index Page]"
        else:
            exp_p = self.scan_idx - self.skip_count
            try:
                ocr_res = PageNumberValidator.read_page_number_from_image(
                    self.image_path,
                    page_no_position=self.template_config.get("page_no_position"),
                    expected_page=exp_p
                )
                det_page = ocr_res.get("page_number")
                raw_text = ocr_res.get("raw_text", "")
                conf = ocr_res.get("confidence", 0.0)
                if det_page == exp_p:
                    status = f"✔ Page {det_page}"
                elif det_page is not None:
                    status = f"✖ Expected {exp_p}, got {det_page}"
                else:
                    status = "⚠ Undetected"
            except Exception as e:
                status = f"Error: {e}"

        self.page_analyzed.emit({
            "row": self.row,
            "scan_idx": self.scan_idx,
            "det_page": det_page,
            "raw_text": raw_text,
            "conf": conf,
            "status": status,
            "candidate_bc": candidate_bc,
            "total_exp": self.total_exp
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
    def __init__(self, parent=None):
        super().__init__(parent)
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
        db.save_paper_code(code, desc)
        self.accept()


class ProjectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create New Examination Project")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("e.g. TestProject_2A098090")
        self.txt_desc = QLineEdit()
        self.txt_desc.setPlaceholderText("e.g. Semester End Examination 2026")

        form.addRow("Project Name:*", self.txt_name)
        form.addRow("Description:", self.txt_desc)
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
        db.save_project(name, desc)
        self.accept()


# =============================================================================
# Main OSM Scanner View Widget
# =============================================================================
class OSMScannerView(QWidget):
    """
    Main integrated OSM Booklet Engine View for CZUR Scanner Suite.
    Provides complete project configuration, visual template creation,
    barcode stamping, batch digestion, live booklet assistant, and PDF audit records.
    """
    def __init__(self, doc_manager=None, parent=None):
        super().__init__(parent)
        self.doc_manager = doc_manager
        self.db = get_db_connection()
        self.watcher: Optional[HotFolderWatcher] = None
        self.batch_worker: Optional[BatchWorker] = None

        # Live Booklet State
        self.live_booklet_images: List[str] = []
        self.live_candidate_barcode: Optional[str] = None

        self._setup_ui()
        self._load_masters_data()
        self._load_saved_project_configuration()
        self._refresh_records()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # Main Tabs
        self.sub_tabs = QTabWidget()

        # Tab 1: Project Configuration (Primary Portal Match)
        self.tab_config = QWidget()
        self._setup_project_config_tab()
        self.sub_tabs.addTab(self.tab_config, "⚙ Project Dashboard")

        # Tab 2: Batch Processing & Hot Folder
        self.tab_batch = QWidget()
        self._setup_batch_tab()
        self.sub_tabs.addTab(self.tab_batch, "📂 Batch Processing & Hot Folder")

        # Tab 3: Live Booklet Scanning Mode
        self.tab_live = QWidget()
        self._setup_live_tab()
        self.sub_tabs.addTab(self.tab_live, "📸 Live Booklet Assistant")

        # Tab 4: PDF Audit Records
        self.tab_records = QWidget()
        self._setup_records_tab()
        self.sub_tabs.addTab(self.tab_records, "📊 PDF Records & Audit Trail")

        # Tab 5: Masters & Templates Manager
        self.tab_masters = QWidget()
        self._setup_masters_tab()
        self.sub_tabs.addTab(self.tab_masters, "🏷 Master Data Manager")

        layout.addWidget(self.sub_tabs)

    # -------------------------------------------------------------
    # Tab 1: Project Configuration Tab (Matching Requirements 1-4)
    # -------------------------------------------------------------
    def _setup_project_config_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        # Header Title Banner
        header_layout = QVBoxLayout()
        header_title = QLabel("⚙ Project Configuration & Booklet Digitization Dashboard")
        header_title.setStyleSheet("font-size: 18px; font-weight: bold; color: #f8fafc;")
        self.lbl_config_subtitle = QLabel("Configure settings for: TestProject_2A098090")
        self.lbl_config_subtitle.setStyleSheet("font-size: 13px; color: #94a3b8;")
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
        self.btn_new_project.clicked.connect(self._open_new_project_dialog)
        proj_row.addWidget(self.combo_project_select)
        proj_row.addWidget(self.btn_new_project)
        proj_row.addStretch()

        self.lbl_project_id_val = QLabel("20")
        self.lbl_project_id_val.setStyleSheet("font-weight: bold; color: #38bdf8; font-size: 14px;")

        card_details_layout.addRow("Project ID:", self.lbl_project_id_val)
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
        self.btn_add_barcode.setStyleSheet("background-color: #d97706; color: white; font-weight: bold;")
        self.btn_add_barcode.clicked.connect(self._open_barcode_editor_dialog)
        bc_row.addWidget(self.combo_barcode)
        bc_row.addWidget(self.btn_add_barcode)
        bc_row.addStretch()
        card_settings_layout.addRow("Barcode Stamp Rule (2):*", bc_row)

        # Subject Dropdown (Requirement 3)
        sub_row = QHBoxLayout()
        self.combo_subject = QComboBox()
        self.combo_subject.setMinimumWidth(340)
        self.btn_add_sub = QPushButton("➕ Add Subject")
        self.btn_add_sub.clicked.connect(self._open_new_subject_dialog)
        sub_row.addWidget(self.combo_subject)
        sub_row.addWidget(self.btn_add_sub)
        sub_row.addStretch()
        card_settings_layout.addRow("Subject Code (3):*", sub_row)

        # Paper Code Dropdown (Requirement 3)
        paper_row = QHBoxLayout()
        self.combo_paper_code = QComboBox()
        self.combo_paper_code.setMinimumWidth(340)
        self.btn_add_paper = QPushButton("➕ Add Paper")
        self.btn_add_paper.clicked.connect(self._open_new_paper_code_dialog)
        paper_row.addWidget(self.combo_paper_code)
        paper_row.addWidget(self.btn_add_paper)
        paper_row.addStretch()
        card_settings_layout.addRow("Paper Code (3):*", paper_row)

        # Template Dropdown + Visual Editor Buttons (Requirement 1, 3, 5a-5h)
        tpl_row = QHBoxLayout()
        self.combo_template = QComboBox()
        self.combo_template.setMinimumWidth(320)
        self.btn_edit_template = QPushButton("✏️ Edit Template")
        self.btn_edit_template.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 6px 12px;")
        self.btn_edit_template.setToolTip("Edit the currently selected template")
        self.btn_edit_template.clicked.connect(lambda: self._open_visual_template_dialog())

        self.btn_new_template = QPushButton("➕ New Template")
        self.btn_new_template.setStyleSheet("background-color: #059669; color: white; font-weight: bold; padding: 6px 12px;")
        self.btn_new_template.setToolTip("Create a new visual template definition")
        self.btn_new_template.clicked.connect(self._open_new_template_dialog)

        tpl_row.addWidget(self.combo_template, 1)
        tpl_row.addWidget(self.btn_edit_template)
        tpl_row.addWidget(self.btn_new_template)
        card_settings_layout.addRow("Select Template (1, 5):*", tpl_row)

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
        default_out = os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/")
        self.txt_config_output_folder = QLineEdit(default_out)
        self.btn_browse_config_out = QPushButton("📁 Browse")
        self.btn_browse_config_out.clicked.connect(lambda: self._browse_folder(self.txt_config_output_folder))
        out_row.addWidget(self.txt_config_output_folder)
        out_row.addWidget(self.btn_browse_config_out)
        card_settings_layout.addRow("Output Folder (3, 4):*", out_row)

        # OCR Checkboxes
        self.chk_enable_ocr_val = QCheckBox("🔍 Enable OCR Page Number Validation & Sequence Check")
        self.chk_enable_ocr_val.setChecked(True)
        card_settings_layout.addRow("", self.chk_enable_ocr_val)

        self.chk_enable_manual_correction = QCheckBox("✏ Enable Manual Correction for Failed OCR")
        self.chk_enable_manual_correction.setChecked(True)
        card_settings_layout.addRow("", self.chk_enable_manual_correction)

        # Info Callout Banner
        info_banner = QLabel("ℹ Selected barcode will be incorporated onto every page of the output PDF. Template crop margin and confidential blur mask will be applied automatically during PDF creation.")
        info_banner.setStyleSheet("background-color: #1e293b; color: #38bdf8; padding: 10px 14px; border-radius: 6px; font-style: italic;")
        info_banner.setWordWrap(True)
        card_settings_layout.addRow("", info_banner)

        # Required fields hint
        lbl_required = QLabel("* Required fields")
        lbl_required.setStyleSheet("color: #94a3b8; font-size: 11px;")
        card_settings_layout.addRow("", lbl_required)

        layout.addWidget(card_settings)

        # Action Buttons (Requirement 4)
        btn_bar = QHBoxLayout()
        btn_bar.setSpacing(12)

        self.btn_save_config = QPushButton("💾 Save Configuration")
        self.btn_save_config.setStyleSheet("background-color: #3b82f6; color: white; font-weight: bold; padding: 10px 20px; border-radius: 6px;")
        self.btn_save_config.clicked.connect(self._save_project_configuration)

        self.btn_gen_pdf_direct = QPushButton("🚀 [4] Create PDF & Save in Output Folder")
        self.btn_gen_pdf_direct.setStyleSheet("background-color: #10b981; color: white; font-weight: bold; padding: 10px 24px; border-radius: 6px; font-size: 13px;")
        self.btn_gen_pdf_direct.clicked.connect(self._generate_pdf_direct)

        self.btn_batch_mode = QPushButton("📂 Batch Ingestion & Hot Folder")
        self.btn_batch_mode.setStyleSheet("background-color: #64748b; color: white; padding: 10px 18px; border-radius: 6px;")
        self.btn_batch_mode.clicked.connect(self._jump_to_batch_and_run)

        btn_bar.addStretch()
        btn_bar.addWidget(self.btn_save_config)
        btn_bar.addWidget(self.btn_batch_mode)
        btn_bar.addWidget(self.btn_gen_pdf_direct)
        layout.addLayout(btn_bar)

        layout.addStretch()
        scroll.setWidget(container)

        tab_layout = QVBoxLayout(self.tab_config)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.addWidget(scroll)

    # -------------------------------------------------------------
    # Tab 2: Batch Processing UI
    # -------------------------------------------------------------
    def _setup_batch_tab(self):
        layout = QVBoxLayout(self.tab_batch)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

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
        self.txt_batch_output_folder = QLineEdit(os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/"))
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
        layout.addWidget(self.table_batch)

    # -------------------------------------------------------------
    # Tab 3: Live Booklet Scanning UI
    # -------------------------------------------------------------
    def _setup_live_tab(self):
        layout = QVBoxLayout(self.tab_live)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        info_card = QFrame()
        info_card.setStyleSheet("background-color: #1e293b; border-radius: 8px; padding: 12px;")
        ic_layout = QHBoxLayout(info_card)

        self.lbl_live_status = QLabel("<b>Booklet Status:</b> Idle (Waiting for capture)")
        self.lbl_live_status.setStyleSheet("font-size: 14px; color: #38bdf8;")
        ic_layout.addWidget(self.lbl_live_status)

        self.lbl_live_counter = QLabel("<b>Progress:</b> 0 / 32 Pages")
        self.lbl_live_counter.setStyleSheet("font-size: 14px; color: #e2e8f0;")
        ic_layout.addWidget(self.lbl_live_counter)

        ic_layout.addStretch()

        self.btn_compile_live = QPushButton("📑 Assemble Booklet PDF")
        self.btn_compile_live.setStyleSheet("background-color: #22c55e; color: black; font-weight: bold; padding: 6px 14px;")
        self.btn_compile_live.clicked.connect(self._compile_live_booklet)
        ic_layout.addWidget(self.btn_compile_live)

        self.btn_clear_live = QPushButton("🗑 Reset Booklet")
        self.btn_clear_live.setStyleSheet("background-color: #ef4444; color: white; padding: 6px 14px;")
        self.btn_clear_live.clicked.connect(self._reset_live_booklet)
        ic_layout.addWidget(self.btn_clear_live)

        layout.addWidget(info_card)

        # Scanned Pages Live Table
        self.table_live_pages = QTableWidget()
        self.table_live_pages.setColumnCount(5)
        self.table_live_pages.setHorizontalHeaderLabels([
            "Scan #", "Detected Page No", "Raw OCR Text", "Confidence", "Validation Status"
        ])
        self.table_live_pages.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_live_pages.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_live_pages.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table_live_pages)

    # -------------------------------------------------------------
    # Tab 4: PDF Audit Records & Traceability
    # -------------------------------------------------------------
    def _setup_records_tab(self):
        layout = QVBoxLayout(self.tab_records)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        # Search Bar
        search_row = QHBoxLayout()
        self.txt_search_records = QLineEdit()
        self.txt_search_records.setPlaceholderText("Search by Generated Barcode, PDF Name, or Inbuilt Barcode...")
        self.txt_search_records.textChanged.connect(self._search_records)
        search_row.addWidget(self.txt_search_records)

        btn_refresh = QPushButton("🔄 Refresh")
        btn_refresh.clicked.connect(self._refresh_records)
        search_row.addWidget(btn_refresh)

        btn_open = QPushButton("📂 Open PDF File")
        btn_open.clicked.connect(self._open_selected_pdf)
        search_row.addWidget(btn_open)

        layout.addLayout(search_row)

        # Table
        self.table_records = QTableWidget()
        self.table_records.setColumnCount(7)
        self.table_records.setHorizontalHeaderLabels([
            "ID", "PDF Name", "Generated Barcode", "Inbuilt Barcode", "Pages", "Status", "Timestamp"
        ])
        self.table_records.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_records.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_records.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table_records.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table_records.doubleClicked.connect(self._open_selected_pdf)
        layout.addWidget(self.table_records)

    # -------------------------------------------------------------
    # Tab 5: Masters & Template Manager
    # -------------------------------------------------------------
    def _setup_masters_tab(self):
        layout = QVBoxLayout(self.tab_masters)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        masters_subtabs = QTabWidget()

        # Subtab 1: Subjects
        tab_sub = QWidget()
        sub_layout = QVBoxLayout(tab_sub)

        self.table_subjects = QTableWidget()
        self.table_subjects.setColumnCount(4)
        self.table_subjects.setHorizontalHeaderLabels(["ID", "Subject Name", "Subject Code", "Status"])
        self.table_subjects.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        sub_layout.addWidget(self.table_subjects)
        masters_subtabs.addTab(tab_sub, "📚 Subjects Master")

        # Subtab 2: Paper Codes
        tab_papers = QWidget()
        papers_layout = QVBoxLayout(tab_papers)

        self.table_papers = QTableWidget()
        self.table_papers.setColumnCount(4)
        self.table_papers.setHorizontalHeaderLabels(["ID", "Paper Code", "Description / Name", "Status"])
        self.table_papers.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        papers_layout.addWidget(self.table_papers)
        masters_subtabs.addTab(tab_papers, "📄 Paper Codes Master")

        # Subtab 3: Barcodes
        tab_bc = QWidget()
        bc_layout = QVBoxLayout(tab_bc)
        bc_btn_row = QHBoxLayout()
        btn_new_bc = QPushButton("🏷 Configure / Add Barcode Rule")
        btn_new_bc.setStyleSheet("background-color: #d97706; color: white; font-weight: bold;")
        btn_new_bc.clicked.connect(self._open_barcode_editor_dialog)
        bc_btn_row.addWidget(btn_new_bc)
        bc_btn_row.addStretch()
        bc_layout.addLayout(bc_btn_row)

        self.table_barcodes = QTableWidget()
        self.table_barcodes.setColumnCount(6)
        self.table_barcodes.setHorizontalHeaderLabels([
            "ID", "Barcode Identifier", "Symbology", "Prefix", "Stamp Position", "Status"
        ])
        self.table_barcodes.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        bc_layout.addWidget(self.table_barcodes)
        masters_subtabs.addTab(tab_bc, "🏷 Barcodes Master")

        # Subtab 4: Templates
        tab_tpl = QWidget()
        tpl_layout = QVBoxLayout(tab_tpl)
        tpl_btn_row = QHBoxLayout()
        btn_new_tpl = QPushButton("➕ Launch Visual Template Creator")
        btn_new_tpl.setStyleSheet("background-color: #059669; color: white; font-weight: bold; padding: 6px 14px;")
        btn_new_tpl.clicked.connect(self._open_new_template_dialog)

        btn_edit_tpl = QPushButton("✏️ Edit Selected Template")
        btn_edit_tpl.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 6px 14px;")
        btn_edit_tpl.clicked.connect(self._edit_selected_table_template)

        btn_del_tpl = QPushButton("🗑️ Delete Template")
        btn_del_tpl.setStyleSheet("background-color: #dc2626; color: white; font-weight: bold; padding: 6px 14px;")
        btn_del_tpl.clicked.connect(self._delete_selected_table_template)

        tpl_btn_row.addWidget(btn_new_tpl)
        tpl_btn_row.addWidget(btn_edit_tpl)
        tpl_btn_row.addWidget(btn_del_tpl)
        tpl_btn_row.addStretch()
        tpl_layout.addLayout(tpl_btn_row)

        self.table_templates = QTableWidget()
        self.table_templates.setColumnCount(7)
        self.table_templates.setHorizontalHeaderLabels([
            "Template Name", "Total Pages", "Page Range", "Skip Pages", "Page No ROI", "Blur Area", "Actions"
        ])
        self.table_templates.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_templates.doubleClicked.connect(self._on_template_table_double_clicked)
        tpl_layout.addWidget(self.table_templates)
        masters_subtabs.addTab(tab_tpl, "📐 Templates Master")

        layout.addWidget(masters_subtabs)

    # -------------------------------------------------------------
    # Data Loading & Master Population
    # -------------------------------------------------------------
    def _load_masters_data(self):
        # 1. Projects
        projects = self.db.get_projects()
        self.combo_project_select.blockSignals(True)
        self.combo_project_select.clear()
        for p in projects:
            self.combo_project_select.addItem(p["ProjectName"], p["ProjectId"])
        self.combo_project_select.blockSignals(False)

        # 2. Subjects
        subjects = self.db.get_subjects()
        self.combo_subject.clear()
        self.table_subjects.setRowCount(0)
        for s in subjects:
            display_text = f"{s['SubName']} ({s['SubCode']})"
            self.combo_subject.addItem(display_text, s["SubjectId"])
            row = self.table_subjects.rowCount()
            self.table_subjects.insertRow(row)
            self.table_subjects.setItem(row, 0, QTableWidgetItem(str(s["SubjectId"])))
            self.table_subjects.setItem(row, 1, QTableWidgetItem(s["SubName"]))
            self.table_subjects.setItem(row, 2, QTableWidgetItem(s["SubCode"]))
            self.table_subjects.setItem(row, 3, QTableWidgetItem("Active" if s.get("Status") else "Inactive"))

        # 3. Templates
        templates = self.db.get_templates()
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
            self.table_templates.setItem(row, 4, QTableWidgetItem(str(t.get("page_no_position", ""))))
            self.table_templates.setItem(row, 5, QTableWidgetItem(str(t.get("blur_area") or "-")))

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
            self.table_templates.setCellWidget(row, 6, action_widget)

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

        # 5. Paper Codes
        paper_codes = self.db.get_paper_codes()
        self.combo_paper_code.clear()
        self.table_papers.setRowCount(0)
        for pc in paper_codes:
            display_text = f"{pc['PaperCode']} - {pc['PaperName']}"
            self.combo_paper_code.addItem(display_text, pc["PaperId"])
            row = self.table_papers.rowCount()
            self.table_papers.insertRow(row)
            self.table_papers.setItem(row, 0, QTableWidgetItem(str(pc["PaperId"])))
            self.table_papers.setItem(row, 1, QTableWidgetItem(pc["PaperCode"]))
            self.table_papers.setItem(row, 2, QTableWidgetItem(pc["PaperName"]))
            self.table_papers.setItem(row, 3, QTableWidgetItem("Active" if pc.get("Status") else "Inactive"))

    def _load_saved_project_configuration(self):
        curr_p_id = self.combo_project_select.currentData()
        cfg = self.db.get_project_configuration(curr_p_id)
        if not cfg:
            return

        # Set Project ID label & subtitle
        p_id = cfg.get("ProjectId", 1)
        p_name = cfg.get("ProjectName", "TestProject_2A098090")
        self.lbl_project_id_val.setText(str(p_id))
        self.lbl_config_subtitle.setText(f"Configure settings for: {p_name}")

        # Match Combos
        if cfg.get("SubjectId"):
            idx = self.combo_subject.findData(cfg["SubjectId"])
            if idx >= 0:
                self.combo_subject.setCurrentIndex(idx)

        if cfg.get("TemplateId"):
            idx = self.combo_template.findData(cfg["TemplateId"])
            if idx >= 0:
                self.combo_template.setCurrentIndex(idx)

        if cfg.get("BarcodeId"):
            idx = self.combo_barcode.findData(cfg["BarcodeId"])
            if idx >= 0:
                self.combo_barcode.setCurrentIndex(idx)

        if cfg.get("PaperId"):
            idx = self.combo_paper_code.findData(cfg["PaperId"])
            if idx >= 0:
                self.combo_paper_code.setCurrentIndex(idx)

        # Folders
        if cfg.get("input_folder"):
            self.txt_config_input_folder.setText(cfg["input_folder"])
            self.txt_batch_input_folder.setText(cfg["input_folder"])
        if cfg.get("output_folder"):
            self.txt_config_output_folder.setText(cfg["output_folder"])
            self.txt_batch_output_folder.setText(cfg["output_folder"])

        # Checkboxes
        self.chk_enable_ocr_val.setChecked(bool(cfg.get("enable_ocr_validation", 1)))
        self.chk_enable_manual_correction.setChecked(bool(cfg.get("enable_manual_correction", 1)))

    def _on_project_changed(self, idx: int):
        self._load_saved_project_configuration()

    def _save_project_configuration(self):
        curr_p_id = self.combo_project_select.currentData() or 1
        sub_id = self.combo_subject.currentData()
        tpl_id = self.combo_template.currentData()
        bc_id = self.combo_barcode.currentData()
        paper_id = self.combo_paper_code.currentData()
        in_dir = self.txt_config_input_folder.text().strip()
        out_dir = self.txt_config_output_folder.text().strip()

        if not in_dir or not out_dir:
            QMessageBox.warning(self, "Validation", "Input and Output folders are required.")
            return

        self.db.save_project_configuration({
            "project_id": curr_p_id,
            "subject_id": sub_id,
            "template_id": tpl_id,
            "barcode_id": bc_id,
            "paper_id": paper_id,
            "input_folder": in_dir,
            "output_folder": out_dir,
            "enable_ocr_validation": self.chk_enable_ocr_val.isChecked(),
            "enable_manual_correction": self.chk_enable_manual_correction.isChecked(),
        })

        # Sync batch tab folders
        self.txt_batch_input_folder.setText(in_dir)
        self.txt_batch_output_folder.setText(out_dir)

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
        dlg = PaperCodeDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            self._load_saved_project_configuration()

    def _open_new_project_dialog(self):
        dlg = ProjectDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._load_masters_data()
            self._load_saved_project_configuration()

    def _browse_folder(self, target_line_edit: QLineEdit):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", target_line_edit.text())
        if folder:
            target_line_edit.setText(folder.replace("\\", "/"))

    def _get_active_template_config(self) -> Dict[str, Any]:
        tpl_id = self.combo_template.currentData()
        if tpl_id:
            tpl = self.db.get_template_by_id(tpl_id)
            if tpl:
                return tpl
        return {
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
        """
        in_dir = self.txt_config_input_folder.text().strip()
        out_dir = self.txt_config_output_folder.text().strip()
        proj = self.combo_project_select.currentText() or "TestProject_2A098090"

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

        total = len(booklets)
        success_count = 0
        error_messages = []

        for b in booklets:
            success, msg, val_rep, pdf_rep = PDFGenerator.generate_pdf_per_folder_with_page_validation(
                input_folder=b["folder_path"],
                output_folder=out_dir,
                project_name=proj,
                barcode_prefix=pfx,
                template_config=tpl,
                barcode_config=bc_cfg,
                validate_page_numbers=val_pages
            )
            if success:
                success_count += 1
            else:
                error_messages.append(f"{b['booklet_name']}: {msg}")

        self._refresh_records()

        if success_count > 0 and len(error_messages) == 0:
            target_out = os.path.join(out_dir, proj)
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
                f"Generated {success_count}/{total} PDFs.\n\nIssues encountered:\n" + "\n".join(error_messages)
            )
        else:
            QMessageBox.critical(
                self,
                "Generation Failed",
                "Failed to generate PDF:\n\n" + "\n".join(error_messages)
            )

    # -------------------------------------------------------------
    # Batch Processing Actions
    # -------------------------------------------------------------
    def _run_batch(self):
        in_dir = self.txt_batch_input_folder.text().strip()
        out_dir = self.txt_batch_output_folder.text().strip()
        proj = self.combo_project_select.currentText() or "TestProject_2A098090"
        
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

        if not os.path.exists(in_dir):
            QMessageBox.critical(self, "Error", f"Input directory does not exist:\n{in_dir}")
            return

        self.table_batch.setRowCount(0)
        self.progress_batch.setValue(0)
        self.btn_start_batch.setEnabled(False)

        self.batch_worker = BatchWorker(
            input_folder=in_dir,
            output_folder=out_dir,
            project_name=proj,
            barcode_prefix=pfx,
            template_config=tpl,
            barcode_config=bc_cfg,
            validate_pages=val_pages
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
            proj = self.combo_project_select.currentText() or "TestProject_2A098090"
            bc_cfg = self._get_active_barcode_config()
            pfx = bc_cfg.get("Prefix", "EXAM2026")
            tpl = self._get_active_template_config()

            if not os.path.exists(in_dir):
                QMessageBox.critical(self, "Error", f"Input directory does not exist:\n{in_dir}")
                return

            self.watcher = HotFolderWatcher(
                input_folder=in_dir,
                output_folder=out_dir,
                project_name=proj,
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
    def on_live_scan_page_added(self, image_path: str):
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

        self.lbl_live_counter.setText(f"<b>Progress:</b> {scan_idx} / {total_exp} Pages")

        # Launch non-blocking background analysis thread
        worker = LiveScanPageWorker(row, scan_idx, image_path, tpl, skip_count, total_exp)
        worker.page_analyzed.connect(self._on_live_page_analyzed)
        if not hasattr(self, '_active_live_workers'):
            self._active_live_workers = []
        self._active_live_workers.append(worker)
        worker.finished.connect(lambda: self._active_live_workers.remove(worker) if worker in self._active_live_workers else None)
        worker.start()

    def _on_live_page_analyzed(self, data: dict):
        row = data["row"]
        det_page = data["det_page"]
        raw_text = data["raw_text"]
        conf = data["conf"]
        status = data["status"]
        candidate_bc = data["candidate_bc"]
        scan_idx = data["scan_idx"]
        total_exp = data["total_exp"]

        if candidate_bc:
            self.live_candidate_barcode = candidate_bc
            self.lbl_live_status.setText(f"<b>Active Booklet:</b> {self.live_candidate_barcode}")

        if row < self.table_live_pages.rowCount():
            self.table_live_pages.setItem(row, 1, QTableWidgetItem(str(det_page) if det_page else "-"))
            self.table_live_pages.setItem(row, 2, QTableWidgetItem(raw_text))
            self.table_live_pages.setItem(row, 3, QTableWidgetItem(f"{conf:.2f}" if conf > 0 else "-"))

            st_item = QTableWidgetItem(status)
            st_item.setForeground(QColor("#22c55e") if "✔" in status or status == "COVER_PAGE" else QColor("#ef4444"))
            self.table_live_pages.setItem(row, 4, st_item)

        if scan_idx >= total_exp:
            QMessageBox.information(
                self,
                "Booklet Complete",
                f"Reached total {total_exp} pages for current booklet!\nReady to assemble PDF."
            )

    def _compile_live_booklet(self):
        if not self.live_booklet_images:
            QMessageBox.warning(self, "No Pages", "No scanned pages in current booklet.")
            return

        out_dir = self.txt_config_output_folder.text().strip()
        proj = self.combo_project_select.currentText() or "TestProject_2A098090"
        
        bc_cfg = self._get_active_barcode_config()
        pfx = bc_cfg.get("Prefix", "EXAM2026")
        tpl = self._get_active_template_config()

        # Validate template configuration against live booklet images
        is_tpl_valid, tpl_err = PDFGenerator.validate_template_configuration(tpl, self.live_booklet_images, strict_page_count=True)
        if not is_tpl_valid:
            QMessageBox.critical(self, "Template Configuration Error", f"Cannot create PDF for booklet:\n\n{tpl_err}")
            return

        booklet_id = self.live_candidate_barcode or f"BOOKLET_{len(self.live_booklet_images)}P"
        final_bc = BarcodeReader.format_tracking_barcode(pfx, booklet_id)
        proj_dir = os.path.join(out_dir, proj)
        os.makedirs(proj_dir, exist_ok=True)
        out_pdf_path = os.path.join(proj_dir, f"{final_bc}.pdf")

        success = PDFGenerator.assemble_pdf_from_images(
            image_paths=self.live_booklet_images,
            output_pdf_path=out_pdf_path,
            barcode_value=final_bc,
            stamp_barcode=True,
            inbuilt_barcode=self.live_candidate_barcode,
            template_config=tpl,
            barcode_config=bc_cfg
        )

        if success:
            paper_id = self.combo_paper_code.currentData() if hasattr(self, 'combo_paper_code') else None
            self.db.insert_pdf_record(
                pdf_name=f"{final_bc}.pdf",
                pdf_location=os.path.abspath(out_pdf_path),
                generated_barcode=final_bc,
                inbuilt_barcode=self.live_candidate_barcode,
                total_pages=len(self.live_booklet_images),
                status="VALID",
                project_paper_id=paper_id
            )
            self._refresh_records()
            QMessageBox.information(self, "PDF Created", f"Successfully created and logged:\n{out_pdf_path}")
            self._reset_live_booklet()
        else:
            QMessageBox.critical(self, "Error", "Failed to assemble live booklet PDF.")

    def _reset_live_booklet(self):
        self.live_booklet_images.clear()
        self.live_candidate_barcode = None
        self.table_live_pages.setRowCount(0)
        tpl = self._get_active_template_config()
        self.lbl_live_counter.setText(f"<b>Progress:</b> 0 / {tpl.get('total_pages', 32)} Pages")
        self.lbl_live_status.setText("<b>Booklet Status:</b> Idle (Ready for page scans)")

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

            st = r.get("status", "VALID")
            st_item = QTableWidgetItem(st)
            st_item.setForeground(QColor("#22c55e") if st == "VALID" else QColor("#ef4444"))
            self.table_records.setItem(row, 5, st_item)

            self.table_records.setItem(row, 6, QTableWidgetItem(str(r.get("created_at", ""))))
            self.table_records.item(row, 1).setData(Qt.ItemDataRole.UserRole, r.get("pdf_location", ""))

    def _open_selected_pdf(self):
        row = self.table_records.currentRow()
        if row >= 0:
            item = self.table_records.item(row, 1)
            pdf_path = item.data(Qt.ItemDataRole.UserRole)
            if pdf_path and os.path.exists(pdf_path):
                if sys.platform == "win32":
                    os.startfile(pdf_path)
                elif sys.platform == "darwin":
                    subprocess.call(["open", pdf_path])
                else:
                    subprocess.call(["xdg-open", pdf_path])
            else:
                QMessageBox.warning(self, "Not Found", f"PDF file not found on disk: {pdf_path}")
