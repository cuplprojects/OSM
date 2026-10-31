import os
import sys
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

app = QApplication.instance() or QApplication(sys.argv)

from czur_app.ui.database_sync_dialog import DatabaseSyncDialog
from czur_app.theme import theme_manager

# Dark theme is default
dlg = DatabaseSyncDialog()
dlg.resize(980, 700)
dlg.show()
app.processEvents()

# Grab dialog image
out_path = os.path.join(os.path.dirname(__file__), "db_sync_duplex_rendered.png")
dlg.grab().save(out_path)
print(f"Saved visual snapshot to {out_path}")
dlg.close()
