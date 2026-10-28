"""
OSM Scanner Studio - Database Status Dialog (Direct MySQL Mode Active)
"""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton
from database.db_config import DB_CONFIG


class DatabaseSyncDialog(QDialog):
    sync_completed = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MySQL Database Status")
        self.setMinimumSize(420, 240)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        lbl = QLabel(
            f"<h3>Direct MySQL Connection Active</h3>"
            f"<p>The application is operating directly with MySQL remote server.</p>"
            f"<b>Host:</b> {DB_CONFIG.get('host')}<br>"
            f"<b>Port:</b> {DB_CONFIG.get('port')}<br>"
            f"<b>Database:</b> {DB_CONFIG.get('database')}<br>"
            f"<b>User:</b> {DB_CONFIG.get('user')}<br><br>"
            f"<i>No local synchronization needed.</i>"
        )
        layout.addWidget(lbl)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)
