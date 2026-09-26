"""
CZUR App Modern Theme & Stylesheets
High-end dark mode UI styling with cyan/blue accents and glassmorphism elements
"""

import pathlib

_ASSETS_DIR = (pathlib.Path(__file__).parent / "assets").resolve().as_posix()
_CHEVRON_DOWN = f"{_ASSETS_DIR}/chevron_down.svg"
_CHEVRON_DOWN_HOVER = f"{_ASSETS_DIR}/chevron_down_hover.svg"
_CHEVRON_DOWN_DISABLED = f"{_ASSETS_DIR}/chevron_down_disabled.svg"

_RAW_DARK_THEME_QSS = """
/* Global Window & Typography */
QMainWindow, QDialog, QWidget {
    background-color: #0f172a; /* Slate 900 */
    color: #f8fafc; /* Slate 50 */
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Roboto", "Helvetica Neue", sans-serif;
    font-size: 13px;
}

/* Scroll Areas */
QScrollArea {
    background-color: transparent;
    border: none;
}

QScrollArea > QWidget > QWidget {
    background-color: transparent;
}

/* Toolbars & Status Bar */
QToolBar {
    background-color: #1e293b; /* Slate 800 */
    border-bottom: 1px solid #334155;
    padding: 6px 12px;
    spacing: 8px;
}

QStatusBar {
    background-color: #090d16;
    color: #94a3b8;
    border-top: 1px solid #1e293b;
    font-size: 12px;
    padding: 4px 12px;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid #1e293b;
    background-color: #0f172a;
    border-radius: 8px;
}

QTabBar::tab {
    background-color: #1e293b;
    color: #94a3b8;
    padding: 10px 20px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #0284c7; /* Sky 600 */
    color: #ffffff;
}

QTabBar::tab:hover:!selected {
    background-color: #334155;
    color: #f1f5f9;
}

/* Push Buttons */
QPushButton {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
    min-height: 22px;
}

QPushButton:hover {
    background-color: #334155;
    border-color: #475569;
}

QPushButton:pressed {
    background-color: #0f172a;
}

QPushButton:disabled {
    background-color: #1e293b;
    color: #475569;
    border-color: #1e293b;
}

/* Primary Action Buttons */
QPushButton#primaryButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #06b6d4);
    color: #ffffff;
    border: none;
    font-size: 14px;
    font-weight: bold;
    padding: 10px 24px;
    border-radius: 8px;
    min-height: 24px;
}

QPushButton#primaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0369a1, stop:1 #0891b2);
}

QPushButton#primaryButton:pressed {
    background: #0284c7;
}

/* Secondary Accent Buttons */
QPushButton#accentButton {
    background-color: #059669; /* Emerald 600 */
    color: #ffffff;
    border: none;
    border-radius: 6px;
    min-height: 22px;
}

QPushButton#accentButton:hover {
    background-color: #047857;
}

QPushButton#dangerButton {
    background-color: #dc2626; /* Red 600 */
    color: #ffffff;
    border: none;
    border-radius: 6px;
    min-height: 22px;
}

QPushButton#dangerButton:hover {
    background-color: #b91c1c;
}

/* Inputs & Combos */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 10px;
    color: #f8fafc;
    selection-background-color: #0284c7;
    min-height: 22px;
}

QComboBox {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 28px 5px 10px;
    color: #f8fafc;
    selection-background-color: #0284c7;
    min-height: 26px;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #38bdf8;
    background-color: #0f172a;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 28px;
    border-left: 1px solid #334155;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}

QComboBox::down-arrow {
    image: url(__CHEVRON_DOWN__);
    width: 12px;
    height: 12px;
}

QComboBox::down-arrow:hover, QComboBox::down-arrow:focus {
    image: url(__CHEVRON_DOWN_HOVER__);
}

QComboBox::down-arrow:disabled {
    image: url(__CHEVRON_DOWN_DISABLED__);
}

QComboBox QAbstractItemView {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #334155;
    selection-background-color: #0284c7;
    padding: 4px;
    outline: none;
}

/* Group Boxes */
QGroupBox {
    background-color: #141e33;
    border: 1px solid #1e293b;
    border-radius: 8px;
    margin-top: 14px;
    padding: 16px 12px 12px 12px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    color: #38bdf8;
    font-weight: 600;
}

/* Checkboxes & Radio Buttons */
QCheckBox, QRadioButton {
    spacing: 8px;
    color: #cbd5e1;
    min-height: 22px;
}

QCheckBox::indicator, QRadioButton::indicator {
    width: 18px;
    height: 18px;
    background-color: #1e293b;
    border: 1px solid #475569;
    border-radius: 4px;
}

QRadioButton::indicator {
    border-radius: 9px;
}

QCheckBox::indicator:checked, QRadioButton::indicator:checked {
    background-color: #0284c7;
    border-color: #38bdf8;
}

/* Labels */
QLabel {
    color: #cbd5e1;
}

/* Scrollbars */
QScrollBar:vertical {
    background-color: #0f172a;
    width: 10px;
    margin: 0;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background-color: #334155;
    min-height: 25px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background-color: #475569;
}

QScrollBar:horizontal {
    background-color: #0f172a;
    height: 10px;
    margin: 0;
    border-radius: 5px;
}

QScrollBar::handle:horizontal {
    background-color: #334155;
    min-width: 25px;
    border-radius: 5px;
}

QScrollBar::handle:horizontal:hover {
    background-color: #475569;
}

/* Sliders */
QSlider::groove:horizontal {
    height: 6px;
    background: #334155;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #0284c7;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #f8fafc;
    width: 16px;
    margin-top: -5px;
    margin-bottom: -5px;
    border-radius: 8px;
}

/* List / Tree / Table Views */
QListWidget, QTreeWidget, QTableWidget {
    background-color: #141e33;
    border: 1px solid #1e293b;
    border-radius: 8px;
    color: #f8fafc;
    outline: none;
}

QListWidget::item {
    padding: 8px;
    border-radius: 6px;
    margin: 2px 4px;
}

QListWidget::item:selected {
    background-color: #0284c7;
    color: #ffffff;
}

QListWidget::item:hover:!selected {
    background-color: #1e293b;
}

/* Tooltips */
QToolTip {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #475569;
    padding: 6px 10px;
    border-radius: 4px;
}
"""

DARK_THEME_QSS = _RAW_DARK_THEME_QSS.replace(
    "__CHEVRON_DOWN__", _CHEVRON_DOWN
).replace(
    "__CHEVRON_DOWN_HOVER__", _CHEVRON_DOWN_HOVER
).replace(
    "__CHEVRON_DOWN_DISABLED__", _CHEVRON_DOWN_DISABLED
)

