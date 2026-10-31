import sys
import os
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from PyQt6.QtWidgets import QApplication
from czur_app.document_manager import DocumentManager
from czur_app.ui.osm_scanner_view import OSMScannerView, PDFProcessingLoaderDialog
from czur_app.theme import DARK_THEME_QSS

def render_loader_snapshot():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(DARK_THEME_QSS)

    dm = DocumentManager()
    view = OSMScannerView(dm)
    view.resize(1280, 840)
    view.show()

    # Open project 1 configuration
    view.open_project_configuration(1)
    app.processEvents()

    # Simulate loading state on the view
    view.btn_gen_pdf_direct.setEnabled(False)
    view.btn_gen_pdf_direct.setText("⏳ Generating PDF... Please wait")
    view.btn_save_config.setEnabled(False)
    view.btn_batch_mode.setEnabled(False)

    view.direct_pdf_loader.setVisible(True)
    view.progress_direct_pdf.setRange(0, 10)
    view.progress_direct_pdf.setValue(4)
    view.lbl_direct_pdf_status.setText("⏳ <b>Creating PDF Document...</b> Processing 'Booklet_01' (4/10) — applying blur mask & barcode stamping.")

    # Show loader dialog centered
    loader_dlg = PDFProcessingLoaderDialog(view, title="Creating PDF Document")
    loader_dlg.set_status("Processing booklet 4/10: 'Booklet_01'...\nApplying confidential blur mask, sequence validation & barcode stamping.", 4, 10)
    loader_dlg.show()
    loader_dlg.raise_()

    app.processEvents()
    time.sleep(0.3)
    app.processEvents()

    pixmap = view.grab()
    out_dir = r"C:\Users\Sarvagya Singh\.gemini\antigravity-ide\brain\b8f8917a-50fb-40f1-8bea-190454a00004\scratch"
    out_path = os.path.join(out_dir, "pdf_loader_rendered.png")
    pixmap.save(out_path)
    print("Loader snapshot saved:", out_path)

    # Also grab the dialog directly
    dlg_pixmap = loader_dlg.grab()
    dlg_out_path = os.path.join(out_dir, "pdf_loader_dialog_rendered.png")
    dlg_pixmap.save(dlg_out_path)
    print("Dialog snapshot saved:", dlg_out_path)

if __name__ == "__main__":
    render_loader_snapshot()
