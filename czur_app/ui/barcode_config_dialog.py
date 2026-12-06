"""
Barcode Configuration & Customization Manager for OSM Scanner
Allows users to define, customize, and preview barcodes to be incorporated on every page of scanned PDFs.
Supports:
- Code128, QR Code, DataMatrix, Code39 symbologies
- Custom prefixes and dynamic page pattern formats (e.g. {PREFIX}-{BOOKLET_ID}-P{PAGE:02d})
- Placement positions: TOP_RIGHT, TOP_LEFT, BOTTOM_RIGHT, BOTTOM_LEFT, TOP_CENTER, BOTTOM_CENTER
- Live dynamic barcode preview rendering
"""

import os
import io
import logging
from typing import Dict, Any, Optional

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QPixmap, QImage, QColor, QFont
from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QGroupBox, QFormLayout, QMessageBox, QFrame,
    QCheckBox, QSpinBox
)

try:
    import barcode
    from barcode.writer import ImageWriter
except ImportError:
    barcode = None
    ImageWriter = None

try:
    import qrcode
except ImportError:
    qrcode = None

from database.connection import get_db_connection
from czur_app.ui.icons import get_svg_icon, SVG_BARCODE, SVG_SAVE

logger = logging.getLogger("BarcodeConfigDialog")


class BarcodeConfigDialog(QDialog):
    """
    Dialog for creating and editing Barcode Configurations to stamp on every page.
    """
    def __init__(
        self,
        barcode_data: Optional[Dict[str, Any]] = None,
        parent=None,
        project_id: Optional[int] = None,
        paper_id: Optional[int] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Barcode Generator & Incorporator Setup")
        self.setWindowIcon(get_svg_icon(SVG_BARCODE, "#0f766e", 20))
        self.setMinimumWidth(600)
        self.barcode_data = barcode_data or {}
        self.saved_barcode_id: Optional[int] = None
        self._initial_project_id: Optional[int] = project_id
        self._initial_paper_id: Optional[int] = paper_id
        self.selected_project_id: Optional[int] = None
        self.selected_project_paper_id: Optional[int] = None
        self.selected_paper_code: str = ""

        self._setup_ui()
        self._load_initial_data()
        self._load_projects_dropdown()
        self._update_preview()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        # Header
        title_lbl = QLabel("Barcode Page Incorporation Setup")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f766e;")
        sub_lbl = QLabel("Configure barcode symbology, Paper Code + Bundle No + Serial Number format, and stamp position on every booklet page.")
        sub_lbl.setStyleSheet("color: #64748b; font-size: 12px;")
        layout.addWidget(title_lbl)
        layout.addWidget(sub_lbl)

        # Form Group
        grp_form = QGroupBox("Barcode Properties (Paper Code + Bundle No + Serial No)")
        form = QFormLayout(grp_form)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(12)

        self.txt_identifier = QLineEdit("PAPER_BUNDLE_SERIAL_STD")
        self.txt_identifier.setPlaceholderText("e.g. PAPER_BUNDLE_SERIAL_STD")
        self.txt_identifier.textChanged.connect(self._update_preview)
        form.addRow("Rule Name / Identifier:*", self.txt_identifier)

        self.combo_type = QComboBox()
        self.combo_type.addItems(["Code 128", "QR Code", "Code 39", "EAN-13"])
        self.combo_type.currentIndexChanged.connect(self._update_preview)
        form.addRow("Barcode Symbology:*", self.combo_type)

        # Project -> Paper Code cascade (mirrors Project Configuration)
        self.combo_project = QComboBox()
        self.combo_project.setToolTip("Select a Project first to filter available Paper Codes")
        self.combo_project.currentIndexChanged.connect(self._on_project_changed)
        form.addRow("Project:", self.combo_project)

        self.combo_paper_code = QComboBox()
        self.combo_paper_code.setToolTip("Paper Code belonging to the selected Project")
        self.combo_paper_code.currentIndexChanged.connect(self._update_preview)
        form.addRow("Paper Code:", self.combo_paper_code)

        # DB Columns Composition: Paper Code + Bundle No
        comp_row = QHBoxLayout()
        comp_row.setSpacing(18)
        self.chk_use_paper_code = QCheckBox("Paper Code")
        self.chk_use_paper_code.setChecked(True)
        self.chk_use_paper_code.setToolTip("Include active Paper Code (papers.PaperCode) in generated barcode")
        self.chk_use_paper_code.toggled.connect(self._on_composition_changed)
        comp_row.addWidget(self.chk_use_paper_code)

        self.chk_use_bundle_no = QCheckBox("Bundle No")
        self.chk_use_bundle_no.setChecked(True)
        self.chk_use_bundle_no.setToolTip("Include active Bundle Number (pdf_records.bundle_no) in generated barcode")
        self.chk_use_bundle_no.toggled.connect(self._on_composition_changed)
        comp_row.addWidget(self.chk_use_bundle_no)
        comp_row.addStretch()
        form.addRow("Barcode DB Columns:*", comp_row)

        # Serial Digit & Serial Start Row (generous widths + explicit padding so numbers never clip)
        serial_row = QHBoxLayout()
        serial_row.setSpacing(12)
        spin_style = """
            QSpinBox {
                background-color: #ffffff;
                color: #111827;
                border: 1.5px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 24px 4px 8px;
                font-size: 13px;
                font-weight: 600;
            }
            QSpinBox:focus {
                border-color: #0f766e;
            }
        """

        serial_row.addWidget(QLabel("Serial Digit:"))
        self.spin_serial_digits = QSpinBox()
        self.spin_serial_digits.setRange(1, 8)
        self.spin_serial_digits.setValue(3)
        self.spin_serial_digits.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_serial_digits.setMinimumWidth(90)
        self.spin_serial_digits.setFixedHeight(34)
        self.spin_serial_digits.setStyleSheet(spin_style)
        self.spin_serial_digits.setToolTip("Zero-padded width for sequential booklet Serial Number (e.g. 3 -> 001)")
        self.spin_serial_digits.valueChanged.connect(self._update_preview)
        serial_row.addWidget(self.spin_serial_digits)

        serial_row.addWidget(QLabel("Serial Start:"))
        self.spin_serial_start = QSpinBox()
        self.spin_serial_start.setRange(1, 999999)
        self.spin_serial_start.setValue(1)
        self.spin_serial_start.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_serial_start.setMinimumWidth(105)
        self.spin_serial_start.setFixedHeight(34)
        self.spin_serial_start.setStyleSheet(spin_style)
        self.spin_serial_start.setToolTip("Starting sequential Serial Number per Paper Code + Bundle Number")
        self.spin_serial_start.valueChanged.connect(self._update_preview)
        serial_row.addWidget(self.spin_serial_start)
        serial_row.addStretch()
        form.addRow("Serial Number:", serial_row)

        self.combo_position = QComboBox()
        self.combo_position.addItems([
            "Top-Right (Default)",
            "Top-Left",
            "Bottom-Right",
            "Bottom-Left",
            "Top-Center",
            "Bottom-Center"
        ])
        form.addRow("Stamp Position on Every Page:*", self.combo_position)

        self.txt_format = QLineEdit("{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}")
        self.txt_format.setToolTip(
            "Dynamic page stamping pattern.\n"
            "Placeholders: {PAPER_CODE}, {BUNDLE_NO}, {SERIAL}, {BARCODE}, {PAGE:02d}"
        )
        self.txt_format.textChanged.connect(self._update_preview)
        form.addRow("Page Stamping Pattern:", self.txt_format)

        layout.addWidget(grp_form)

        # Preview Card
        grp_preview = QGroupBox("Live Visual Barcode Stamp Preview")
        preview_layout = QVBoxLayout(grp_preview)
        preview_layout.setContentsMargins(14, 14, 14, 14)

        self.lbl_preview_sample = QLabel()
        self.lbl_preview_sample.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview_sample.setMinimumHeight(110)
        self.lbl_preview_sample.setStyleSheet("background-color: #ffffff; border-radius: 6px; padding: 10px;")
        preview_layout.addWidget(self.lbl_preview_sample)

        self.lbl_preview_text = QLabel("Rendered text: EXAM2026-B1001-P01")
        self.lbl_preview_text.setStyleSheet("color: #0f766e; font-family: monospace; font-size: 12px; font-weight: bold;")
        self.lbl_preview_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_layout.addWidget(self.lbl_preview_text)

        layout.addWidget(grp_preview)

        # Action Buttons
        btn_box = QHBoxLayout()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Barcode Configuration")
        self.btn_save.setIcon(get_svg_icon(SVG_SAVE, "#ffffff", 16))
        self.btn_save.setStyleSheet("background-color: #10b981; color: white; font-weight: bold; padding: 8px 18px;")
        self.btn_save.clicked.connect(self._save)

        btn_box.addStretch()
        btn_box.addWidget(self.btn_cancel)
        btn_box.addWidget(self.btn_save)
        layout.addLayout(btn_box)

    def _detect_pattern_separator(self, pattern: str = "") -> str:
        import re as _re
        pat = pattern or (self.txt_format.text().strip() if hasattr(self, "txt_format") else "")
        m = _re.search(r"\{(?:PAPER_CODE|BUNDLE_NO)\}([^{A-Za-z0-9]*)\{(?:BUNDLE_NO|SERIAL)\}", pat)
        return m.group(1) if m else "-"

    def _build_default_pattern(self) -> str:
        sep = self._detect_pattern_separator()
        parts = []
        if self.chk_use_paper_code.isChecked():
            parts.append("{PAPER_CODE}")
        if self.chk_use_bundle_no.isChecked():
            parts.append("{BUNDLE_NO}")
        parts.append("{SERIAL}")
        return sep.join(parts) + f"{sep or '-'}P{{PAGE:02d}}"

    def _on_composition_changed(self):
        cur_pat = self.txt_format.text().strip()
        if (
            not cur_pat
            or "{PAPER_CODE}" in cur_pat
            or "{BUNDLE_NO}" in cur_pat
            or "{SERIAL}" in cur_pat
            or "{PREFIX}" in cur_pat
            or "{BOOKLET_ID}" in cur_pat
        ):
            self.txt_format.blockSignals(True)
            self.txt_format.setText(self._build_default_pattern())
            self.txt_format.blockSignals(False)
        self._update_preview()

    def _load_initial_data(self):
        if not self.barcode_data:
            return
        if self.barcode_data.get("BarcodeText"):
            self.txt_identifier.setText(str(self.barcode_data["BarcodeText"]))

        b_type = str(self.barcode_data.get("BarcodeType", "Code 128"))
        idx = self.combo_type.findText(b_type)
        if idx >= 0:
            self.combo_type.setCurrentIndex(idx)

        if "IncludePaperCode" in self.barcode_data:
            self.chk_use_paper_code.setChecked(bool(int(self.barcode_data.get("IncludePaperCode", 1))))
        if "IncludeBundleNo" in self.barcode_data:
            self.chk_use_bundle_no.setChecked(bool(int(self.barcode_data.get("IncludeBundleNo", 1))))
        if self.barcode_data.get("SerialDigits"):
            self.spin_serial_digits.setValue(max(1, min(8, int(self.barcode_data["SerialDigits"]))))
        if self.barcode_data.get("SerialStart"):
            self.spin_serial_start.setValue(max(1, int(self.barcode_data["SerialStart"])))

        pos = str(self.barcode_data.get("Position", "TOP_RIGHT"))
        for i in range(self.combo_position.count()):
            if pos.lower() in self.combo_position.itemText(i).lower().replace("-", "_"):
                self.combo_position.setCurrentIndex(i)
                break

        fmt_val = str(self.barcode_data.get("CustomFormat") or "")
        if fmt_val and "{PREFIX}" not in fmt_val and "{BOOKLET_ID}" not in fmt_val:
            self.txt_format.setText(fmt_val)
        else:
            self.txt_format.setText(self._build_default_pattern())

    def _load_projects_dropdown(self):
        """Populate Project selector from database and cascade to Paper Code selector."""
        if not hasattr(self, "combo_project"):
            return
        projects = []
        try:
            db = get_db_connection()
            res = db.get_projects(active_only=True)
            if isinstance(res, list):
                projects = res
        except Exception as e:
            logger.warning(f"Failed to load projects for BarcodeConfigDialog: {e}")

        self.combo_project.blockSignals(True)
        self.combo_project.clear()
        for proj in projects:
            if isinstance(proj, dict) and proj.get("ProjectName"):
                self.combo_project.addItem(str(proj["ProjectName"]), proj.get("ProjectId"))

        if self._initial_project_id is not None:
            idx = self.combo_project.findData(self._initial_project_id)
            if idx >= 0:
                self.combo_project.setCurrentIndex(idx)
        self.combo_project.blockSignals(False)

        self._on_project_changed()

    def _on_project_changed(self):
        """Filter Paper Code selector by the currently selected Project."""
        if not hasattr(self, "combo_paper_code"):
            return
        proj_id = self.combo_project.currentData() if hasattr(self, "combo_project") else None
        project_papers = []
        if proj_id is not None:
            try:
                db = get_db_connection()
                res = db.get_project_papers(proj_id)
                if isinstance(res, list):
                    project_papers = res
            except Exception as e:
                logger.warning(f"Failed to load project papers for project_id={proj_id}: {e}")

        self.combo_paper_code.blockSignals(True)
        self.combo_paper_code.clear()
        matched_idx = -1
        for pp in project_papers:
            if not isinstance(pp, dict):
                continue
            code = str(pp.get("PaperCode") or f"Paper #{pp.get('PaperId')}")
            name = str(pp.get("PaperName") or "")
            display_text = f"{code} - {name}" if name else code
            proj_paper_id = pp.get("ProjectPaperId") or pp.get("Id")
            paper_id = pp.get("PaperId")
            self.combo_paper_code.addItem(
                display_text,
                {
                    "project_paper_id": proj_paper_id,
                    "paper_id": paper_id,
                    "paper_code": code,
                },
            )
            if self._initial_paper_id is not None and matched_idx < 0:
                if proj_paper_id == self._initial_paper_id or paper_id == self._initial_paper_id:
                    matched_idx = self.combo_paper_code.count() - 1

        if self.combo_paper_code.count() == 0 and self.combo_project.count() > 0:
            self.combo_paper_code.addItem("(No Paper Codes mapped to project)", None)
        elif matched_idx >= 0:
            self.combo_paper_code.setCurrentIndex(matched_idx)
            self._initial_paper_id = None

        self.combo_paper_code.blockSignals(False)
        self._update_preview()

    def _get_selected_paper_code(self) -> str:
        if not hasattr(self, "combo_paper_code"):
            return ""
        data = self.combo_paper_code.currentData()
        if isinstance(data, dict):
            return str(data.get("paper_code") or "").strip()
        return ""

    def _update_preview(self):
        fmt = (self.txt_format.text().strip() if hasattr(self, "txt_format") else "") or self._build_default_pattern()
        sep = self._detect_pattern_separator(fmt)
        digits = self.spin_serial_digits.value() if hasattr(self, "spin_serial_digits") else 3
        start_num = self.spin_serial_start.value() if hasattr(self, "spin_serial_start") else 1
        selected_pc = self._get_selected_paper_code()
        sample_pc = (selected_pc or "CS101") if self.chk_use_paper_code.isChecked() else ""
        sample_bn = "BND01" if self.chk_use_bundle_no.isChecked() else ""
        sample_ser = f"{start_num:0{digits}d}"

        base_parts = [p for p in (sample_pc, sample_bn, sample_ser) if p]
        sample_barcode = sep.join(base_parts) if base_parts else f"BOOKLET{start_num}"
        b_type = self.combo_type.currentText()

        try:
            rendered_code = fmt.format(
                BARCODE=sample_barcode,
                PAPER_CODE=sample_pc,
                BUNDLE_NO=sample_bn,
                SERIAL=sample_ser,
                PREFIX="",
                BOOKLET_ID=sample_barcode,
                PAGE=1
            ).strip("-_/")
        except Exception:
            rendered_code = f"{sample_barcode}-P01"
        if not rendered_code:
            rendered_code = f"{sample_barcode}-P01"

        self.lbl_preview_text.setText(f"Booklet Barcode: {sample_barcode}   |   Page Stamp Sample: {rendered_code}")

        # Render QPixmap
        pix = self._render_barcode_pixmap(rendered_code, b_type)
        if pix:
            self.lbl_preview_sample.setPixmap(pix.scaled(
                360, 90, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            ))
        else:
            self.lbl_preview_sample.setText(f"[{b_type}] {rendered_code}")

    def _render_barcode_pixmap(self, code_text: str, b_type: str) -> Optional[QPixmap]:
        if "QR" in b_type and qrcode is not None:
            try:
                qr = qrcode.QRCode(box_size=4, border=1)
                qr.add_data(code_text)
                qr.make(fit=True)
                img = qr.make_image(fill_color="black", back_color="white")
                buf = io.BytesIO()
                img.save(buf)
                q_pix = QPixmap()
                q_pix.loadFromData(buf.getvalue())
                return q_pix
            except Exception as e:
                logger.warning(f"QR preview failed: {e}")

        if barcode is not None and ImageWriter is not None:
            try:
                code_class = barcode.get_barcode_class('code128')
                bc = code_class(code_text, writer=ImageWriter())
                buf = io.BytesIO()
                bc.write(buf, options={"module_height": 12.0, "font_size": 9, "text_distance": 4.0, "quiet_zone": 2.0})
                q_pix = QPixmap()
                q_pix.loadFromData(buf.getvalue())
                return q_pix
            except Exception as e:
                logger.warning(f"1D Barcode preview failed: {e}")

        return None

    def _save(self):
        text = self.txt_identifier.text().strip()
        b_type = self.combo_type.currentText()
        pos_raw = self.combo_position.currentText().split()[0].upper().replace("-", "_")
        custom_fmt = self.txt_format.text().strip() or self._build_default_pattern()
        inc_pc = self.chk_use_paper_code.isChecked()
        inc_bn = self.chk_use_bundle_no.isChecked()
        s_digits = self.spin_serial_digits.value()
        s_start = self.spin_serial_start.value()

        if not text:
            QMessageBox.warning(self, "Validation", "Rule Name / Identifier is required.")
            return

        db = get_db_connection()
        try:
            existing_id = self.barcode_data.get("BarcodeId") if isinstance(self.barcode_data, dict) else None
            saved_id = db.save_barcode(
                barcode_text=text,
                barcode_type=b_type,
                position=pos_raw,
                custom_format=custom_fmt,
                barcode_id=int(existing_id) if existing_id else None,
                include_paper_code=inc_pc,
                include_bundle_no=inc_bn,
                serial_start=s_start,
                serial_digits=s_digits,
            )
            self.saved_barcode_id = saved_id
            self.selected_project_id = self.combo_project.currentData() if hasattr(self, "combo_project") else None
            pp_data = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
            if isinstance(pp_data, dict):
                self.selected_project_paper_id = pp_data.get("project_paper_id")
                self.selected_paper_code = str(pp_data.get("paper_code") or "")
            else:
                self.selected_project_paper_id = None
                self.selected_paper_code = ""
            action_str = "updated" if existing_id else "saved"
            QMessageBox.information(self, "Success", f"Barcode Configuration '{text}' {action_str} successfully (ID: {saved_id})!")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Failed to save barcode: {e}")
