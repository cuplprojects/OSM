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
from PyQt6.QtGui import QPixmap, QImage, QColor, QFont, QValidator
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


class BlankZeroSpinBox(QSpinBox):
    """QSpinBox that displays empty text for 0 without a phantom space character, keeping left-to-right digit entry."""

    def textFromValue(self, val: int) -> str:
        return "" if val == 0 else str(val)

    def valueFromText(self, text: str) -> int:
        clean = (text or "").strip()
        return int(clean) if clean.isdigit() else 0

    def validate(self, text: str, pos: int):
        if not (text or "").strip():
            return (QValidator.State.Acceptable, "", 0)
        return super().validate(text, pos)


class BarcodeConfigDialog(QDialog):
    """
    Dialog for creating and editing Unique Code Configurations stamped on the first page of each copy.
    """
    def __init__(
        self,
        barcode_data: Optional[Dict[str, Any]] = None,
        parent=None,
        project_id: Optional[int] = None,
        paper_id: Optional[int] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Unique Code Generator & Stamp Setup")
        self.setWindowIcon(get_svg_icon(SVG_BARCODE, "#0f766e", 20))
        self.setMinimumWidth(600)
        self.barcode_data = barcode_data or {}
        self.saved_barcode_id: Optional[int] = None
        bd = self.barcode_data if isinstance(self.barcode_data, dict) else {}
        if project_id is not None:
            self._initial_project_id = int(project_id)
        else:
            raw_pid = bd.get("ProjectId") if bd.get("ProjectId") is not None else bd.get("project_id")
            self._initial_project_id = int(raw_pid) if raw_pid is not None else None

        if paper_id is not None:
            self._initial_paper_id = int(paper_id)
        else:
            raw_ppid = bd.get("ProjectPaperId")
            if raw_ppid is None:
                raw_ppid = bd.get("project_paper_id")
            if raw_ppid is None:
                raw_ppid = bd.get("PaperId")
            self._initial_paper_id = int(raw_ppid) if raw_ppid is not None else None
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
        title_lbl = QLabel("Unique Code First-Page Setup")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f766e;")
        sub_lbl = QLabel(
            "Configure Paper Code + Bundle No + Serial Number unique code format "
            "and stamp position on the first page of each copy."
        )
        sub_lbl.setStyleSheet("color: #64748b; font-size: 12px;")
        layout.addWidget(title_lbl)
        layout.addWidget(sub_lbl)

        # Form Group
        grp_form = QGroupBox("Unique Code Properties (Paper Code + Bundle No + Serial No)")
        form = QFormLayout(grp_form)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(12)

        self.txt_identifier = QLineEdit("")
        self.txt_identifier.setPlaceholderText("e.g. EXAM_UNIQUE_CODE")
        self.txt_identifier.textChanged.connect(self._update_preview)
        form.addRow("Rule Name / Identifier:*", self.txt_identifier)

        # Project -> Paper Code cascade (starts unselected on new rule)
        self.combo_project = QComboBox()
        self.combo_project.setToolTip("Select a Project first to filter available Paper Codes")
        self.combo_project.currentIndexChanged.connect(self._on_project_changed)
        form.addRow("Project:", self.combo_project)

        self.combo_paper_code = QComboBox()
        self.combo_paper_code.setToolTip("Paper Code belonging to the selected Project")
        self.combo_paper_code.currentIndexChanged.connect(self._update_preview)
        form.addRow("Paper Code:", self.combo_paper_code)

        # DB Columns Composition: Paper Code + Bundle No (starts unchecked on new rule)
        comp_row = QHBoxLayout()
        comp_row.setSpacing(18)
        self.chk_use_paper_code = QCheckBox("Paper Code")
        self.chk_use_paper_code.setChecked(False)
        self.chk_use_paper_code.setToolTip("Include active Paper Code (papers.PaperCode) in unique code")
        self.chk_use_paper_code.toggled.connect(self._on_composition_changed)
        comp_row.addWidget(self.chk_use_paper_code)

        self.chk_use_bundle_no = QCheckBox("Bundle No")
        self.chk_use_bundle_no.setChecked(False)
        self.chk_use_bundle_no.setToolTip("Include active Bundle Number (pdf_records.bundle_no) in unique code")
        self.chk_use_bundle_no.toggled.connect(self._on_composition_changed)
        comp_row.addWidget(self.chk_use_bundle_no)
        comp_row.addStretch()
        form.addRow("Unique Code DB Columns:*", comp_row)

        # Serial Digit & Serial Start Row (blank when 0 / unselected)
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

        serial_row.addWidget(QLabel("Serial Digit:*"))
        self.spin_serial_digits = BlankZeroSpinBox()
        self.spin_serial_digits.setRange(0, 8)
        self.spin_serial_digits.setValue(0)
        self.spin_serial_digits.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_serial_digits.setMinimumWidth(90)
        self.spin_serial_digits.setFixedHeight(34)
        self.spin_serial_digits.setStyleSheet(spin_style)
        self.spin_serial_digits.setToolTip("Zero-padded width for sequential booklet Serial Number (e.g. 5 -> 00001)")
        self.spin_serial_digits.valueChanged.connect(self._update_preview)
        serial_row.addWidget(self.spin_serial_digits)

        serial_row.addWidget(QLabel("Serial Start:*"))
        self.spin_serial_start = BlankZeroSpinBox()
        self.spin_serial_start.setRange(0, 999999)
        self.spin_serial_start.setValue(0)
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
        self.combo_position.addItem("-- Select Stamp Position --", None)
        for pos_label, pos_code in [
            ("Top-Right", "TOP_RIGHT"),
            ("Top-Left", "TOP_LEFT"),
            ("Bottom-Right", "BOTTOM_RIGHT"),
            ("Bottom-Left", "BOTTOM_LEFT"),
            ("Top-Center", "TOP_CENTER"),
            ("Bottom-Center", "BOTTOM_CENTER"),
        ]:
            self.combo_position.addItem(pos_label, pos_code)
        form.addRow("Stamp Position (First Page):*", self.combo_position)

        self.txt_format = QLineEdit("")
        self.txt_format.setPlaceholderText("{PAPER_CODE}{BUNDLE_NO}{SERIAL}")
        self.txt_format.setToolTip(
            "Unique code pattern stamped on the first page of each copy (no hyphens, no page number).\n"
            "Placeholders: {PAPER_CODE}, {BUNDLE_NO}, {SERIAL}"
        )
        self.txt_format.textChanged.connect(self._update_preview)
        form.addRow("Unique Code Pattern:", self.txt_format)

        layout.addWidget(grp_form)

        # Preview Card (Unique Code only — no barcode graphic)
        grp_preview = QGroupBox("Live Visual Unique Code Stamp Preview")
        preview_layout = QVBoxLayout(grp_preview)
        preview_layout.setContentsMargins(14, 14, 14, 14)

        self.lbl_preview_sample = QLabel("Enter fields above to preview Unique Code")
        self.lbl_preview_sample.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview_sample.setMinimumHeight(76)
        self.lbl_preview_sample.setStyleSheet(
            "background-color: #ffffff; color: #0f172a; border: 1.5px solid #94a3b8; "
            "border-radius: 6px; padding: 12px 20px; font-family: monospace; font-size: 20px; font-weight: 800; letter-spacing: 1px;"
        )
        preview_layout.addWidget(self.lbl_preview_sample)

        self.lbl_preview_text = QLabel("Unique Code Sample: -")
        self.lbl_preview_text.setStyleSheet("color: #0f766e; font-family: monospace; font-size: 12px; font-weight: bold;")
        self.lbl_preview_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_layout.addWidget(self.lbl_preview_text)

        layout.addWidget(grp_preview)

        # Action Buttons
        btn_box = QHBoxLayout()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Unique Code Configuration")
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
        return m.group(1) if m else ""

    def _build_default_pattern(self) -> str:
        sep = self._detect_pattern_separator()
        parts = []
        if self.chk_use_paper_code.isChecked():
            parts.append("{PAPER_CODE}")
        if self.chk_use_bundle_no.isChecked():
            parts.append("{BUNDLE_NO}")
        parts.append("{SERIAL}")
        return sep.join(parts)

    def _on_composition_changed(self):
        cur_pat = self.txt_format.text().strip()
        if (
            cur_pat
            or self.chk_use_paper_code.isChecked()
            or self.chk_use_bundle_no.isChecked()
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

        if "IncludePaperCode" in self.barcode_data:
            self.chk_use_paper_code.setChecked(bool(int(self.barcode_data.get("IncludePaperCode", 0))))
        if "IncludeBundleNo" in self.barcode_data:
            self.chk_use_bundle_no.setChecked(bool(int(self.barcode_data.get("IncludeBundleNo", 0))))
        if self.barcode_data.get("SerialDigits"):
            self.spin_serial_digits.setValue(max(1, min(8, int(self.barcode_data["SerialDigits"]))))
        if self.barcode_data.get("SerialStart"):
            self.spin_serial_start.setValue(max(1, int(self.barcode_data["SerialStart"])))

        pos = str(self.barcode_data.get("Position") or "").upper().replace("-", "_")
        if pos:
            idx_pos = self.combo_position.findData(pos)
            if idx_pos >= 0:
                self.combo_position.setCurrentIndex(idx_pos)

        fmt_val = str(self.barcode_data.get("CustomFormat") or "")
        if fmt_val and "{PREFIX}" not in fmt_val and "{BOOKLET_ID}" not in fmt_val:
            # Strip legacy page number suffix & hyphen separation if present only on edit fallback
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
        self.combo_project.addItem("-- Select Project --", None)
        for proj in projects:
            if isinstance(proj, dict) and proj.get("ProjectName"):
                self.combo_project.addItem(str(proj["ProjectName"]), proj.get("ProjectId"))

        if self._initial_project_id is not None:
            idx = self.combo_project.findData(self._initial_project_id)
            if idx < 0:
                for i in range(self.combo_project.count()):
                    d = self.combo_project.itemData(i)
                    if d is not None and str(d) == str(self._initial_project_id):
                        idx = i
                        break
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
        self.combo_paper_code.addItem("-- Select Paper Code --", None)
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
                if (
                    (proj_paper_id is not None and str(proj_paper_id) == str(self._initial_paper_id))
                    or (paper_id is not None and str(paper_id) == str(self._initial_paper_id))
                ):
                    matched_idx = self.combo_paper_code.count() - 1

        if proj_id is not None and self.combo_paper_code.count() == 1:
            self.combo_paper_code.setItemText(0, "(No Paper Codes mapped to project)")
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
        digits = self.spin_serial_digits.value() if hasattr(self, "spin_serial_digits") else 0
        start_num = self.spin_serial_start.value() if hasattr(self, "spin_serial_start") else 0
        selected_pc = self._get_selected_paper_code()
        sample_pc = (selected_pc or "CS101") if self.chk_use_paper_code.isChecked() else ""
        sample_bn = "01" if self.chk_use_bundle_no.isChecked() else ""
        sample_ser = f"{start_num:0{digits}d}" if digits > 0 and start_num > 0 else ""

        base_parts = [p for p in (sample_pc, sample_bn, sample_ser) if p]
        if not base_parts:
            self.lbl_preview_sample.setText("Enter fields above to preview Unique Code")
            self.lbl_preview_text.setText("Unique Code Sample: -")
            return

        sample_code = sep.join(base_parts)
        try:
            rendered_code = fmt.format(
                BARCODE=sample_code,
                PAPER_CODE=sample_pc,
                BUNDLE_NO=sample_bn,
                SERIAL=sample_ser,
                PREFIX="",
                BOOKLET_ID=sample_code,
                PAGE=1,
            ).strip("-_/")
        except Exception:
            rendered_code = sample_code
        if not rendered_code:
            rendered_code = sample_code

        self.lbl_preview_sample.setText(rendered_code)
        self.lbl_preview_text.setText(f"Unique Code Sample: {rendered_code}")

    def _save(self):
        text = self.txt_identifier.text().strip()
        pos_data = self.combo_position.currentData()
        inc_pc = self.chk_use_paper_code.isChecked()
        inc_bn = self.chk_use_bundle_no.isChecked()
        s_digits = self.spin_serial_digits.value()
        s_start = self.spin_serial_start.value()
        custom_fmt = self.txt_format.text().strip() or self._build_default_pattern()

        if not text:
            QMessageBox.warning(self, "Validation", "Rule Name / Identifier is required.")
            return
        if s_digits < 1:
            QMessageBox.warning(self, "Validation", "Please enter Serial Digit (1 to 8).")
            return
        if s_start < 1:
            QMessageBox.warning(self, "Validation", "Please enter Serial Start (1 or greater).")
            return
        if not pos_data:
            QMessageBox.warning(self, "Validation", "Please select Stamp Position (First Page).")
            return

        db = get_db_connection()
        try:
            existing_id = self.barcode_data.get("BarcodeId") if isinstance(self.barcode_data, dict) else None
            existing_id_int = int(existing_id) if existing_id else None

            try:
                existing_rules = db.get_barcodes() or []
            except Exception:
                existing_rules = []
            norm_name = text.casefold()
            for rule in existing_rules:
                if not isinstance(rule, dict):
                    continue
                rule_name = str(rule.get("BarcodeText") or rule.get("UniqueCodeRuleName") or "").strip()
                rule_id = rule.get("BarcodeId") or rule.get("UniqueCodeId")
                try:
                    rule_id_int = int(rule_id) if rule_id is not None else None
                except (TypeError, ValueError):
                    rule_id_int = None
                if rule_name.casefold() == norm_name and (existing_id_int is None or rule_id_int != existing_id_int):
                    QMessageBox.warning(
                        self,
                        "Duplicate Rule Name",
                        f"Unique Code rule '{text}' already exists. Please enter a different name.",
                    )
                    self.txt_identifier.setFocus()
                    return

            sel_proj_id = self.combo_project.currentData() if hasattr(self, "combo_project") else None
            pp_data = self.combo_paper_code.currentData() if hasattr(self, "combo_paper_code") else None
            if isinstance(pp_data, dict):
                sel_pp_id = pp_data.get("project_paper_id")
                sel_paper_code = str(pp_data.get("paper_code") or "")
            else:
                sel_pp_id = None
                sel_paper_code = ""

            if existing_id_int and sel_proj_id and sel_pp_id:
                val_fn = getattr(db, "validate_unique_code_for_project_paper", None)
                if callable(val_fn):
                    conflict_err = val_fn(existing_id_int, sel_proj_id, sel_pp_id)
                    if isinstance(conflict_err, str) and conflict_err:
                        QMessageBox.warning(self, "Unique Code Conflict", conflict_err)
                        return

            saved_id = db.save_barcode(
                barcode_text=text,
                barcode_type="UNIQUE_CODE",
                position=str(pos_data),
                custom_format=custom_fmt,
                barcode_id=existing_id_int,
                include_paper_code=inc_pc,
                include_bundle_no=inc_bn,
                serial_start=s_start,
                serial_digits=s_digits,
                project_id=sel_proj_id,
                project_paper_id=sel_pp_id,
            )
            self.saved_barcode_id = saved_id
            self.selected_project_id = sel_proj_id
            self.selected_project_paper_id = sel_pp_id
            self.selected_paper_code = sel_paper_code
            action_str = "updated" if existing_id_int else "saved"
            QMessageBox.information(self, "Success", f"Unique Code Configuration '{text}' {action_str} successfully!")
            self.accept()
        except ValueError as ve:
            QMessageBox.warning(self, "Duplicate Rule Name", str(ve))
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Failed to save unique code: {e}")
