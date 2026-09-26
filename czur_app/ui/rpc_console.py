"""
CZUR Developer JSON-RPC Diagnostic Console
Allows real-time inspection, testing, and debugging of all CZUR SDK commands.
"""

import json
import time
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QTextEdit, QLineEdit, QSplitter, QGroupBox, QMessageBox
)

from ..czur_sdk_client import CZURSDKClient


class RPCConsoleWidget(QWidget):
    """
    Live JSON-RPC diagnostic terminal.
    """
    def __init__(self, sdk_client: CZURSDKClient, parent=None):
        super().__init__(parent)
        self.sdk_client = sdk_client

        self._setup_ui()
        self.sdk_client.rpc_response.connect(self._on_rpc_response)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Header
        header = QHBoxLayout()
        header.addWidget(QLabel("<b>CZUR SDK Command Console (JSON-RPC 2.0)</b>"))
        header.addStretch()
        
        self.btn_clear_log = QPushButton("Clear Console")
        self.btn_clear_log.clicked.connect(self._clear_logs)
        header.addWidget(self.btn_clear_log)
        layout.addLayout(header)

        # Quick Method Selection Bar
        quick_bar = QHBoxLayout()
        quick_bar.addWidget(QLabel("Preset Method:"))

        self.method_combo = QComboBox()
        methods = [
            ("system.ping", {}),
            ("system.info", {}),
            ("system.capabilities", {}),
            ("device.list", {}),
            ("auth.get_context", {}),
            ("twain.status", {}),
            ("twain.list", {}),
            ("capture.session.get", {}),
            ("storage.cleanup_temp", {})
        ]
        for name, params in methods:
            self.method_combo.addItem(name, params)
        self.method_combo.currentIndexChanged.connect(self._on_method_selected)
        quick_bar.addWidget(self.method_combo)

        self.btn_send = QPushButton("▶ Send RPC Request")
        self.btn_send.setObjectName("primaryButton")
        self.btn_send.clicked.connect(self._send_custom_rpc)
        quick_bar.addWidget(self.btn_send)

        quick_bar.addStretch()
        layout.addLayout(quick_bar)

        # Splitter: Request Editor on Left, Response Output on Right
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Request Box
        req_group = QGroupBox("Request (JSON)")
        req_layout = QVBoxLayout(req_group)
        self.req_edit = QTextEdit()
        self.req_edit.setFont(QFont("Consolas", 11))
        self.req_edit.setPlainText(json.dumps({"method": "system.ping", "params": {}}, indent=2))
        req_layout.addWidget(self.req_edit)
        splitter.addWidget(req_group)

        # Response Box
        resp_group = QGroupBox("Response Log")
        resp_layout = QVBoxLayout(resp_group)
        self.resp_edit = QTextEdit()
        self.resp_edit.setReadOnly(True)
        self.resp_edit.setFont(QFont("Consolas", 11))
        self.resp_edit.setPlaceholderText("Responses and event logs will appear here...")
        resp_layout.addWidget(self.resp_edit)
        splitter.addWidget(resp_group)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        layout.addWidget(splitter)

    def _on_method_selected(self, idx: int):
        method_name = self.method_combo.itemText(idx)
        params = self.method_combo.itemData(idx) or {}
        req_payload = {
            "method": method_name,
            "params": params
        }
        self.req_edit.setPlainText(json.dumps(req_payload, indent=2))

    def _send_custom_rpc(self):
        raw_text = self.req_edit.toPlainText().strip()
        try:
            payload = json.loads(raw_text)
            method = payload.get("method")
            params = payload.get("params", {})
            if not method:
                QMessageBox.warning(self, "Invalid JSON", "Request must contain a 'method' key.")
                return

            self._append_log(f"--> OUTGOING [{method}]:\n{json.dumps(payload, indent=2)}\n", color="#38bdf8")
            self.sdk_client.send_rpc(method, params)

        except Exception as e:
            QMessageBox.critical(self, "JSON Parse Error", f"Failed to parse request JSON:\n{e}")

    def _on_rpc_response(self, method: str, resp: dict):
        self._append_log(f"<-- INCOMING RESPONSE:\n{json.dumps(resp, indent=2)}\n", color="#4ade80")

    def _append_log(self, text: str, color: str = "#f8fafc"):
        self.resp_edit.setTextColor(QColor(color))
        self.resp_edit.append(text)
        self.resp_edit.append("-" * 40 + "\n")
        self.resp_edit.moveCursor(self.resp_edit.textCursor().MoveOperation.End)

    def _clear_logs(self):
        self.resp_edit.clear()
