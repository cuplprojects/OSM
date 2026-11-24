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
    QLineEdit, QComboBox, QGroupBox, QFormLayout, QMessageBox, QFrame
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
    def __init__(self, barcode_data: Optional[Dict[str, Any]] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Barcode Generator & Incorporator Setup")
        self.setWindowIcon(get_svg_icon(SVG_BARCODE, "#38bdf8", 20))
        self.setMinimumWidth(560)
        self.barcode_data = barcode_data or {}

        self._setup_ui()
        self._load_initial_data()
        self._update_preview()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        # Header
        title_lbl = QLabel("Barcode Page Incorporation Setup")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #38bdf8;")
        sub_lbl = QLabel("Configure the barcode symbology, prefix, and location to stamp on every booklet page.")
        sub_lbl.setStyleSheet("color: #94a3b8; font-size: 12px;")
        layout.addWidget(title_lbl)
        layout.addWidget(sub_lbl)

        # Form Group
        grp_form = QGroupBox("Barcode Properties")
        form = QFormLayout(grp_form)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(12)

        self.txt_identifier = QLineEdit("EXAM_BOOKLET_BC")
        self.txt_identifier.setPlaceholderText("e.g. EXAM_STD_CODE128 or 123")
        self.txt_identifier.textChanged.connect(self._update_preview)
        form.addRow("Identifier / Text:*", self.txt_identifier)

        self.combo_type = QComboBox()
        self.combo_type.addItems(["Code 128", "QR Code", "Code 39", "EAN-13"])
        self.combo_type.currentIndexChanged.connect(self._update_preview)
        form.addRow("Barcode Symbology:*", self.combo_type)

        self.txt_prefix = QLineEdit("EXAM2026")
        self.txt_prefix.setPlaceholderText("e.g. EXAM2026 or CS201")
        self.txt_prefix.textChanged.connect(self._update_preview)
        form.addRow("Barcode Prefix:", self.txt_prefix)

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

        self.txt_format = QLineEdit("{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}")
        self.txt_format.setToolTip("Dynamic formatting template. Placeholders: {PREFIX}, {BOOKLET_ID}, {PAGE:02d}")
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
        self.lbl_preview_text.setStyleSheet("color: #38bdf8; font-family: monospace; font-size: 12px; font-weight: bold;")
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

    def _load_initial_data(self):
        if not self.barcode_data:
            return
        if self.barcode_data.get("BarcodeText"):
            self.txt_identifier.setText(str(self.barcode_data["BarcodeText"]))
        if self.barcode_data.get("Prefix"):
            self.txt_prefix.setText(str(self.barcode_data["Prefix"]))
        
        b_type = str(self.barcode_data.get("BarcodeType", "Code 128"))
        idx = self.combo_type.findText(b_type)
        if idx >= 0:
            self.combo_type.setCurrentIndex(idx)

        pos = str(self.barcode_data.get("Position", "TOP_RIGHT"))
        for i in range(self.combo_position.count()):
            if pos.lower() in self.combo_position.itemText(i).lower().replace("-", "_"):
                self.combo_position.setCurrentIndex(i)
                break

        if self.barcode_data.get("CustomFormat"):
            self.txt_format.setText(str(self.barcode_data["CustomFormat"]))

    def _update_preview(self):
        prefix = self.txt_prefix.text().strip() or "EXAM2026"
        sample_booklet = "B1001"
        fmt = self.txt_format.text().strip() or "{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}"
        b_type = self.combo_type.currentText()

        try:
            rendered_code = fmt.format(PREFIX=prefix, BOOKLET_ID=sample_booklet, PAGE=1)
        except Exception:
            rendered_code = f"{prefix}-{sample_booklet}-P01"

        self.lbl_preview_text.setText(f"Sample Stamped String: {rendered_code}")

        # Render QPixmap
        pix = self._render_barcode_pixmap(rendered_code, b_type)
        if pix:
            self.lbl_preview_sample.setPixmap(pix.scaled(
                340, 90, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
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
                img.save(buf, format="PNG")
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
        prefix = self.txt_prefix.text().strip() or "EXAM"
        pos_raw = self.combo_position.currentText().split()[0].upper().replace("-", "_")
        custom_fmt = self.txt_format.text().strip() or "{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}"

        if not text:
            QMessageBox.warning(self, "Validation", "Barcode Identifier is required.")
            return

        db = get_db_connection()
        try:
            saved_id = db.save_barcode(
                barcode_text=text,
                barcode_type=b_type,
                prefix=prefix,
                position=pos_raw,
                custom_format=custom_fmt
            )
            QMessageBox.information(self, "Success", f"Barcode Configuration '{text}' saved successfully (ID: {saved_id})!")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Failed to save barcode: {e}")
