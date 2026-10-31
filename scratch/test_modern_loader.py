import sys
import os
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QProgressBar, QGraphicsDropShadowEffect, QWidget, QFrame
)
from PyQt6.QtCore import Qt, QTimer, QPoint
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QBrush

class ModernPDFLoaderDialog(QDialog):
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
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #f8fafc;")

        self.lbl_subtitle = QLabel("Applying template crop margins, confidential blur mask & barcode.")
        self.lbl_subtitle.setStyleSheet("font-size: 11px; color: #94a3b8;")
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
        self.progress_bar.setTextVisible(False)  # Clean modern line without ugly centered text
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

    def set_status(self, text: str, current: int = None, total: int = None):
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

if __name__ == "__main__":
    app = QApplication(sys.argv)
    dlg = ModernPDFLoaderDialog()
    dlg.set_status("Processing booklet 1/5: '2026_02_27_15_58_27'...\nApplying confidential blur mask & barcode stamping.", 1, 5)
    dlg.show()
    app.processEvents()

    pixmap = dlg.grab()
    out_dir = r"C:\Users\Sarvagya Singh\.gemini\antigravity-ide\brain\b8f8917a-50fb-40f1-8bea-190454a00004\scratch"
    out_path = os.path.join(out_dir, "modern_loader_preview.png")
    pixmap.save(out_path)
    print("Preview saved:", out_path)
