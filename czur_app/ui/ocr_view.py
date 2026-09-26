import os
from typing import Optional, Dict, Any

from PyQt6.QtCore import Qt, pyqtSignal, QThread
from PyQt6.QtGui import QPixmap, QImage, QColor, QPainter, QPen, QTextCursor, QTextCharFormat, QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTextEdit, QLineEdit, QSplitter, QProgressBar, QMessageBox,
    QApplication, QFileDialog
)

from ..document_manager import DocumentManager, ScannedPage
from ..czur_ocr_engine import CZUROCREngine


class OCRThread(QThread):
    ocr_finished = pyqtSignal(dict, int)
    ocr_error = pyqtSignal(str, int)

    def __init__(self, ocr_engine: CZUROCREngine, image_path: str, page_idx: int, parent=None):
        super().__init__(parent)
        self.ocr_engine = ocr_engine
        self.image_path = image_path
        self.page_idx = page_idx

    def run(self):
        try:
            res = self.ocr_engine.recognize_text(self.image_path)
            self.ocr_finished.emit(res, self.page_idx)
        except Exception as e:
            self.ocr_error.emit(str(e), self.page_idx)


class OCRInspectorWidget(QWidget):
    """
    Split view showing scanned image and OCR text layer with search and export.
    """
    def __init__(self, doc_manager: DocumentManager, parent=None):
        super().__init__(parent)
        self.doc_manager = doc_manager
        self.ocr_engine = CZUROCREngine(['en'])
        self.current_page_idx = -1
        self._ocr_thread: Optional[OCRThread] = None

        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # Top Bar
        top_bar = QHBoxLayout()
        self.lbl_title = QLabel("<b>OCR Text Recognition & Extraction</b>")
        self.lbl_title.setStyleSheet("font-size: 14px; color: #38bdf8;")
        top_bar.addWidget(self.lbl_title)

        top_bar.addSpacing(20)

        # Search Box
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Find in text...")
        self.search_box.textChanged.connect(self._on_search_text)
        self.search_box.setFixedWidth(200)
        top_bar.addWidget(self.search_box)

        # OCR Run Button
        self.btn_run_ocr = QPushButton("⚡ Re-Run OCR on Current Page")
        self.btn_run_ocr.setObjectName("primaryButton")
        self.btn_run_ocr.clicked.connect(self._run_ocr_current)
        top_bar.addWidget(self.btn_run_ocr)

        top_bar.addStretch()

        # Copy & Export Buttons
        self.btn_copy = QPushButton("📋 Copy Text")
        self.btn_copy.clicked.connect(self._copy_to_clipboard)
        top_bar.addWidget(self.btn_copy)

        self.btn_export_txt = QPushButton("💾 Save as .TXT")
        self.btn_export_txt.clicked.connect(self._export_txt)
        top_bar.addWidget(self.btn_export_txt)

        self.btn_export_docx = QPushButton("📄 Save as .DOCX")
        self.btn_export_docx.clicked.connect(self._export_docx)
        top_bar.addWidget(self.btn_export_docx)

        main_layout.addLayout(top_bar)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(4)
        main_layout.addWidget(self.progress_bar)

        # Main Splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Left: Image Viewer
        self.image_lbl = QLabel()
        self.image_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_lbl.setStyleSheet("background-color: #090d16; border-radius: 8px;")
        splitter.addWidget(self.image_lbl)

        # Right: Text Editor
        self.text_edit = QTextEdit()
        self.text_edit.setPlaceholderText("OCR text will appear here after recognition...")
        self.text_edit.setFont(QFont("Consolas", 11))
        splitter.addWidget(self.text_edit)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)

        main_layout.addWidget(splitter)

    def load_page(self, page_index: int):
        """Loads page for inspection and triggers OCR if not already done."""
        if 0 <= page_index < len(self.doc_manager.pages):
            self.current_page_idx = page_index
            page = self.doc_manager.pages[page_index]
            self.lbl_title.setText(f"<b>OCR Text Recognition - Page {page.page_num}</b>")

            # Load image
            img = page.get_display_image()
            if img is not None:
                h, w, ch = img.shape
                qimg = QImage(img.data, w, h, ch * w, QImage.Format.Format_BGR888)
                pix = QPixmap.fromImage(qimg).scaled(500, 700, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                self.image_lbl.setPixmap(pix)

            # Check if OCR already extracted
            if page.ocr_data and page.ocr_data.get("full_text"):
                self.text_edit.setPlainText(page.ocr_data["full_text"])
            else:
                self._run_ocr_current()

    def _run_ocr_current(self):
        if not (0 <= self.current_page_idx < len(self.doc_manager.pages)):
            return

        page = self.doc_manager.pages[self.current_page_idx]
        self.progress_bar.setVisible(True)
        self.btn_run_ocr.setEnabled(False)
        self.text_edit.setPlaceholderText("Extracting OCR text from document, please wait...")

        target_path = page.processed_path if (os.path.exists(page.processed_path) and os.path.getsize(page.processed_path) > 0) else page.raw_path

        if self._ocr_thread and self._ocr_thread.isRunning():
            self._ocr_thread.terminate()
            self._ocr_thread.wait()

        self._ocr_thread = OCRThread(self.ocr_engine, target_path, self.current_page_idx, self)
        self._ocr_thread.ocr_finished.connect(self._on_ocr_finished)
        self._ocr_thread.ocr_error.connect(self._on_ocr_error)
        self._ocr_thread.start()

    def _on_ocr_finished(self, res: dict, page_idx: int):
        self.progress_bar.setVisible(False)
        self.btn_run_ocr.setEnabled(True)
        
        if 0 <= page_idx < len(self.doc_manager.pages):
            page = self.doc_manager.pages[page_idx]
            page.ocr_data = res
            if page_idx == self.current_page_idx:
                full_text = res.get("full_text", "")
                if full_text:
                    self.text_edit.setPlainText(full_text)
                else:
                    self.text_edit.setPlaceholderText("No text detected on this page.")

    def _on_ocr_error(self, err_msg: str, page_idx: int):
        self.progress_bar.setVisible(False)
        self.btn_run_ocr.setEnabled(True)
        if page_idx == self.current_page_idx:
            self.text_edit.setPlainText(f"OCR Error: {err_msg}")

    def _on_search_text(self, query: str):
        if not query:
            cursor = self.text_edit.textCursor()
            cursor.clearSelection()
            self.text_edit.setTextCursor(cursor)
            return

        document = self.text_edit.document()
        cursor = QTextCursor(document)
        format_match = QTextCharFormat()
        format_match.setBackground(QColor("#0284c7"))
        format_match.setForeground(QColor("#ffffff"))

        # Highlight search
        while not cursor.isNull() and not cursor.atEnd():
            cursor = document.find(query, cursor)
            if not cursor.isNull():
                cursor.mergeCharFormat(format_match)

    def _copy_to_clipboard(self):
        text = self.text_edit.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            QMessageBox.information(self, "Copied", "Text copied to clipboard.")

    def _export_txt(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Text File", "Scanned_Text.txt", "Text Files (*.txt)")
        if path:
            self.doc_manager.export_text(path)
            QMessageBox.information(self, "Exported", f"Saved successfully to:\n{path}")

    def _export_docx(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Word Document", "Scanned_Document.docx", "Word Documents (*.docx)")
        if path:
            self.doc_manager.export_docx(path)
            QMessageBox.information(self, "Exported", f"Saved Word document to:\n{path}")
