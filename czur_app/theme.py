"""
CZUR App Modern Theme & Stylesheets
Provides high-end Dark Mode and Light Mode UI styling with rich typography, 
smooth gradients, crisp contrast, and instant theme switching.
"""

import pathlib
from typing import Optional
from PyQt6.QtCore import QObject, pyqtSignal, QSettings
from PyQt6.QtWidgets import QApplication

_ASSETS_DIR = (pathlib.Path(__file__).parent / "assets").resolve().as_posix()

_CHEVRON_DOWN_DARK = f"{_ASSETS_DIR}/chevron_down.svg"
_CHEVRON_DOWN_DARK_HOVER = f"{_ASSETS_DIR}/chevron_down_hover.svg"
_CHEVRON_DOWN_DARK_DISABLED = f"{_ASSETS_DIR}/chevron_down_disabled.svg"

_CHEVRON_DOWN_LIGHT = f"{_ASSETS_DIR}/chevron_down_light.svg"
_CHEVRON_DOWN_LIGHT_HOVER = f"{_ASSETS_DIR}/chevron_down_light_hover.svg"
_CHEVRON_DOWN_LIGHT_DISABLED = f"{_ASSETS_DIR}/chevron_down_light_disabled.svg"

CHEVRON_DOWN_DARK = _CHEVRON_DOWN_DARK
CHEVRON_DOWN_DARK_HOVER = _CHEVRON_DOWN_DARK_HOVER
CHEVRON_DOWN_DARK_DISABLED = _CHEVRON_DOWN_DARK_DISABLED
CHEVRON_DOWN_LIGHT = _CHEVRON_DOWN_LIGHT
CHEVRON_DOWN_LIGHT_HOVER = _CHEVRON_DOWN_LIGHT_HOVER
CHEVRON_DOWN_LIGHT_DISABLED = _CHEVRON_DOWN_LIGHT_DISABLED

_CHECKBOX_CHECKED = f"{_ASSETS_DIR}/checkbox_checked.svg"
_CHECKBOX_INDETERMINATE = f"{_ASSETS_DIR}/checkbox_indeterminate.svg"
_CHECKBOX_DISABLED = f"{_ASSETS_DIR}/checkbox_disabled.svg"
_RADIO_CHECKED = f"{_ASSETS_DIR}/radio_checked.svg"
_RADIO_DISABLED = f"{_ASSETS_DIR}/radio_disabled.svg"

# -----------------------------------------------------------------------------
# DARK THEME QSS (Deep Slate & Cyan/Sapphire)
# -----------------------------------------------------------------------------
_RAW_DARK_THEME_QSS = """
/* Global Window & Base */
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
    padding: 7px 14px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
    font-size: 12px;
}

QTabBar::tab:selected {
    background-color: #0284c7; /* Sky 600 */
    color: #ffffff;
}

QTabBar::tab:hover:!selected {
    background-color: #334155;
    color: #f1f5f9;
}

QTabBar::tab:disabled {
    background-color: #0b1120;
    color: #334155;
    border-color: #1e293b;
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
    font-weight: bold;
    border-radius: 6px;
    padding: 8px 16px;
    min-height: 22px;
}

QPushButton#accentButton:hover {
    background-color: #047857;
}

QPushButton#dangerButton {
    background-color: #dc2626; /* Red 600 */
    color: #ffffff;
    border: none;
    font-weight: bold;
    border-radius: 6px;
    padding: 8px 16px;
    min-height: 22px;
}

QPushButton#dangerButton:hover {
    background-color: #b91c1c;
}

QPushButton#infoButton {
    background-color: #0284c7; /* Sky 600 */
    color: #ffffff;
    border: none;
    font-weight: bold;
    border-radius: 6px;
    padding: 8px 16px;
    min-height: 22px;
}

QPushButton#infoButton:hover {
    background-color: #0369a1;
}

QPushButton#sidebarToggleBtn {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 0px;
    min-width: 36px;
    max-width: 36px;
    min-height: 36px;
    max-height: 36px;
}

QPushButton#sidebarToggleBtn:hover {
    background-color: #334155;
    border-color: #0284c7;
}

QPushButton#sidebarToggleBtn:pressed {
    background-color: #0f172a;
}

QPushButton#themeToggleBtn {

    background-color: #1e293b;
    color: #f1f5f9;
    border: 1px solid #475569;
    border-radius: 8px;
    padding: 6px 14px;
    font-weight: 600;
}

QPushButton#themeToggleBtn:hover {
    background-color: #334155;
    border-color: #38bdf8;
    color: #38bdf8;
}

QPushButton#collapsibleSectionBtn {
    background-color: #1e293b;
    color: #f1f5f9;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 700;
    text-align: left;
}

QPushButton#collapsibleSectionBtn:hover {
    background-color: #334155;
    border-color: #0284c7;
    color: #38bdf8;
}

QWidget#collapsibleContentCard {
    background-color: #0f172a;
    border: 1px solid #1e293b;
    border-top: none;
    border-bottom-left-radius: 6px;
    border-bottom-right-radius: 6px;
    margin-bottom: 4px;
}

QPushButton#advOptionsBtn {
    background: transparent;
    color: #94a3b8;
    border: 1px dashed #334155;
    border-radius: 4px;
    padding: 4px 8px;
    font-size: 11px;
    font-weight: 600;
    text-align: left;
}

QPushButton#advOptionsBtn:hover {
    background-color: #1e293b;
    color: #38bdf8;
    border-color: #0284c7;
}

QPushButton#miniResetBtn {
    background-color: transparent;
    border: 1px solid #334155;
    border-radius: 4px;
    padding: 0px;
    margin: 0px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
}

QPushButton#miniResetBtn:hover {
    background-color: #1e293b;
    border-color: #38bdf8;
}

QPushButton#miniResetBtn:pressed {
    background-color: #0f172a;
}

QPushButton#exportActionBtn {
    background-color: #0284c7;
    color: #ffffff;
    font-weight: 700;
    font-size: 12px;
    border: none;
    border-radius: 6px;
    padding: 8px 12px;
    min-height: 28px;
}

QPushButton#exportActionBtn:hover {
    background-color: #0369a1;
}

QPushButton#exportActionBtn:pressed {
    background-color: #0c4a6e;
}

/* OSM Left Navigation Sidebar */
QFrame#osmNavSidebar {
    background-color: #0f172a;
    border-right: 1px solid #1e293b;
    border-radius: 8px;
    padding: 6px;
    min-width: 220px;
    max-width: 250px;
}

QLabel#osmNavHeader {
    color: #64748b;
    font-size: 10px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 1px;
    padding: 8px 8px 4px 8px;
}

QPushButton#osmNavBtn {
    background-color: transparent;
    color: #94a3b8;
    border: none;
    border-radius: 6px;
    text-align: left;
    padding: 9px 12px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#osmNavBtn:hover {
    background-color: #1e293b;
    color: #f1f5f9;
}

QPushButton#osmNavBtn[active="true"] {
    background-color: #0284c7;
    color: #ffffff;
    font-weight: 700;
}

/* Inputs & Combos */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 10px;
    color: #f8fafc;
    selection-background-color: #0284c7;
    min-height: 24px;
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
    border: none;
    background: transparent;
}

QComboBox::down-arrow {
    image: url(__CHEVRON_DOWN__);
    width: 13px;
    height: 13px;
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

/* Group Boxes & Cards */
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

QFrame#cardFrame {
    background-color: #141e33;
    border: 1px solid #1e293b;
    border-radius: 8px;
    padding: 12px;
}

QFrame#statCard {
    background-color: #141e33;
    border: 1px solid #1e293b;
    border-radius: 8px;
    padding: 12px 16px;
}

QLabel#statCardValue {
    font-size: 22px;
    font-weight: 800;
    color: #38bdf8;
}

QLabel#statCardTitle {
    font-size: 11px;
    font-weight: 700;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

QPushButton#backNavBtn {
    background-color: #1e293b;
    color: #38bdf8;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 7px 16px;
    font-size: 13px;
    font-weight: 700;
}

QPushButton#backNavBtn:hover {
    background-color: #0284c7;
    border-color: #38bdf8;
    color: #ffffff;
}

QPushButton#backNavBtn:pressed {
    background-color: #0369a1;
    color: #ffffff;
}

QPushButton#tableActionBtn {
    background-color: #0284c7;
    color: #ffffff;
    font-size: 11px;
    font-weight: bold;
    border-radius: 4px;
    padding: 4px 10px;
    border: none;
}

QPushButton#tableActionBtn:hover {
    background-color: #0369a1;
}

QFrame#statusPill {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 12px;
    padding: 4px 12px;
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
    border: 1.5px solid #475569;
    border-radius: 4px;
}

QCheckBox::indicator:hover, QRadioButton::indicator:hover {
    border-color: #38bdf8;
}

QRadioButton::indicator {
    border-radius: 9px;
}

QCheckBox::indicator:checked {
    background-color: #0284c7;
    border-color: #38bdf8;
    image: url(__CHECKBOX_CHECKED__);
}

QCheckBox::indicator:indeterminate {
    background-color: #0284c7;
    border-color: #38bdf8;
    image: url(__CHECKBOX_INDETERMINATE__);
}

QCheckBox::indicator:disabled {
    background-color: #0f172a;
    border-color: #334155;
}

QCheckBox::indicator:checked:disabled {
    background-color: #1e293b;
    border-color: #334155;
    image: url(__CHECKBOX_DISABLED__);
}

QRadioButton::indicator:checked {
    background-color: #0284c7;
    border-color: #38bdf8;
    image: url(__RADIO_CHECKED__);
}

QRadioButton::indicator:checked:disabled {
    background-color: #1e293b;
    border-color: #334155;
    image: url(__RADIO_DISABLED__);
}

/* Labels */
QLabel {
    color: #cbd5e1;
}

QLabel#brandTitle {
    color: #38bdf8;
    font-size: 16px;
    font-weight: bold;
}

QLabel#sectionTitle {
    color: #f8fafc;
    font-size: 16px;
    font-weight: bold;
}

QLabel#subtleLabel {
    color: #94a3b8;
    font-size: 12px;
}

QLabel#infoBanner {
    background-color: #1e293b;
    color: #38bdf8;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 8px 12px;
}

QLabel#sidebarFieldLabel {
    font-weight: 600;
    font-size: 11px;
    color: #94a3b8;
}

QLabel#sidebarValueBadge {
    background-color: #1e293b;
    color: #38bdf8;
    border: 1px solid #334155;
    border-radius: 4px;
    padding: 2px 6px;
    font-weight: 700;
    font-size: 11px;
    min-width: 28px;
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

QScrollArea#sidebarScrollArea QScrollBar:horizontal {
    height: 0px;
    width: 0px;
    background: transparent;
    border: none;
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
    gridline-color: #1e293b;
    outline: none;
}

QHeaderView::section {
    background-color: #1e293b;
    color: #94a3b8;
    border: none;
    border-bottom: 1px solid #334155;
    border-right: 1px solid #334155;
    padding: 6px 10px;
    font-weight: 600;
}

QListWidget::item {
    padding: 8px;
    border-radius: 6px;
    margin: 2px 4px;
}

QListWidget::item:selected, QTableWidget::item:selected {
    background-color: #0284c7;
    color: #ffffff;
}

QListWidget::item:hover:!selected, QTableWidget::item:hover:!selected {
    background-color: #1e293b;
}

/* Progress Bar */
QProgressBar {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    text-align: center;
    color: #ffffff;
    font-weight: bold;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #10b981);
    border-radius: 5px;
}

/* Tooltips */
QToolTip {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #475569;
    padding: 6px 10px;
    border-radius: 4px;
}

/* Modal Dialogs & Message Boxes */
QMessageBox {
    background-color: #0f172a;
    color: #f8fafc;
}

QMessageBox QLabel {
    background-color: transparent;
    color: #f8fafc;
    font-size: 13px;
    min-height: 40px;
}

QMessageBox QPushButton {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 18px;
    font-size: 12px;
    font-weight: 600;
    min-width: 75px;
    min-height: 28px;
}

QMessageBox QPushButton:hover {
    background-color: #334155;
    border-color: #0284c7;
    color: #38bdf8;
}

QMessageBox QPushButton:pressed {
    background-color: #0284c7;
    color: #ffffff;
}
"""

# -----------------------------------------------------------------------------
# LIGHT THEME QSS (Modern Crisp Slate & Sapphire)
# -----------------------------------------------------------------------------
_RAW_LIGHT_THEME_QSS = """
/* Global Window & Base */
QMainWindow, QDialog, QWidget {
    background-color: #f8fafc; /* Slate 50 */
    color: #0f172a; /* Slate 900 */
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
    background-color: #ffffff;
    border-bottom: 1px solid #e2e8f0;
    padding: 6px 12px;
    spacing: 8px;
}

QStatusBar {
    background-color: #f1f5f9;
    color: #64748b;
    border-top: 1px solid #e2e8f0;
    font-size: 12px;
    padding: 4px 12px;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid #e2e8f0;
    background-color: #ffffff;
    border-radius: 8px;
}

QTabBar::tab {
    background-color: #e2e8f0;
    color: #475569;
    padding: 7px 14px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
    font-size: 12px;
}

QTabBar::tab:selected {
    background-color: #0284c7; /* Sky 600 */
    color: #ffffff;
}

QTabBar::tab:hover:!selected {
    background-color: #cbd5e1;
    color: #0f172a;
}

QTabBar::tab:disabled {
    background-color: #f1f5f9;
    color: #cbd5e1;
    border-color: #e2e8f0;
}


/* Push Buttons */
QPushButton {
    background-color: #ffffff;
    color: #1e293b;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
    min-height: 22px;
}

QPushButton:hover {
    background-color: #f1f5f9;
    border-color: #94a3b8;
}

QPushButton:pressed {
    background-color: #e2e8f0;
}

QPushButton:disabled {
    background-color: #f8fafc;
    color: #94a3b8;
    border-color: #e2e8f0;
}

/* Primary Action Buttons */
QPushButton#primaryButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #0ea5e9);
    color: #ffffff;
    border: none;
    font-size: 14px;
    font-weight: bold;
    padding: 10px 24px;
    border-radius: 8px;
    min-height: 24px;
}

QPushButton#primaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0369a1, stop:1 #0284c7);
}

QPushButton#primaryButton:pressed {
    background: #0284c7;
}

/* Secondary Accent Buttons */
QPushButton#accentButton {
    background-color: #059669; /* Emerald 600 */
    color: #ffffff;
    border: none;
    font-weight: bold;
    border-radius: 6px;
    padding: 8px 16px;
    min-height: 22px;
}

QPushButton#accentButton:hover {
    background-color: #047857;
}

QPushButton#dangerButton {
    background-color: #dc2626; /* Red 600 */
    color: #ffffff;
    border: none;
    font-weight: bold;
    border-radius: 6px;
    padding: 8px 16px;
    min-height: 22px;
}

QPushButton#dangerButton:hover {
    background-color: #b91c1c;
}

QPushButton#infoButton {
    background-color: #0284c7; /* Sky 600 */
    color: #ffffff;
    border: none;
    font-weight: bold;
    border-radius: 6px;
    padding: 8px 16px;
    min-height: 22px;
}

QPushButton#infoButton:hover {
    background-color: #0369a1;
}

QPushButton#sidebarToggleBtn {
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 0px;
    min-width: 36px;
    max-width: 36px;
    min-height: 36px;
    max-height: 36px;
}

QPushButton#sidebarToggleBtn:hover {
    background-color: #e0f2fe;
    border-color: #0284c7;
}

QPushButton#sidebarToggleBtn:pressed {
    background-color: #bae6fd;
}

QPushButton#themeToggleBtn {

    background-color: #ffffff;
    color: #1e293b;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 6px 14px;
    font-weight: 600;
}

QPushButton#themeToggleBtn:hover {
    background-color: #f1f5f9;
    border-color: #0284c7;
    color: #0284c7;
}

QPushButton#collapsibleSectionBtn {
    background-color: #f8fafc;
    color: #0f172a;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 700;
    text-align: left;
}

QPushButton#collapsibleSectionBtn:hover {
    background-color: #f1f5f9;
    border-color: #0284c7;
    color: #0284c7;
}

QWidget#collapsibleContentCard {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-top: none;
    border-bottom-left-radius: 6px;
    border-bottom-right-radius: 6px;
    margin-bottom: 4px;
}

QPushButton#advOptionsBtn {
    background: transparent;
    color: #64748b;
    border: 1px dashed #cbd5e1;
    border-radius: 4px;
    padding: 4px 8px;
    font-size: 11px;
    font-weight: 600;
    text-align: left;
}

QPushButton#advOptionsBtn:hover {
    background-color: #f8fafc;
    color: #0284c7;
    border-color: #0284c7;
}

QPushButton#miniResetBtn {
    background-color: transparent;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 0px;
    margin: 0px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
}

QPushButton#miniResetBtn:hover {
    background-color: #e0f2fe;
    border-color: #0284c7;
}

QPushButton#miniResetBtn:pressed {
    background-color: #bae6fd;
}

QPushButton#exportActionBtn {
    background-color: #0284c7;
    color: #ffffff;
    font-weight: 700;
    font-size: 12px;
    border: none;
    border-radius: 6px;
    padding: 8px 12px;
    min-height: 28px;
}

QPushButton#exportActionBtn:hover {
    background-color: #0369a1;
}

QPushButton#exportActionBtn:pressed {
    background-color: #0c4a6e;
}

/* OSM Left Navigation Sidebar */
QFrame#osmNavSidebar {
    background-color: #f8fafc;
    border-right: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 6px;
    min-width: 220px;
    max-width: 250px;
}

QLabel#osmNavHeader {
    color: #94a3b8;
    font-size: 10px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 1px;
    padding: 8px 8px 4px 8px;
}

QPushButton#osmNavBtn {
    background-color: transparent;
    color: #475569;
    border: none;
    border-radius: 6px;
    text-align: left;
    padding: 9px 12px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#osmNavBtn:hover {
    background-color: #f1f5f9;
    color: #0f172a;
}

QPushButton#osmNavBtn[active="true"] {
    background-color: #0284c7;
    color: #ffffff;
    font-weight: 700;
}

/* Inputs & Combos */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 10px;
    color: #0f172a;
    selection-background-color: #0284c7;
    min-height: 24px;
}

QComboBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5px 28px 5px 10px;
    color: #0f172a;
    selection-background-color: #0284c7;
    min-height: 26px;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #0284c7;
    background-color: #ffffff;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 28px;
    border: none;
    background: transparent;
}

QComboBox::down-arrow {
    image: url(__CHEVRON_DOWN_LIGHT__);
    width: 13px;
    height: 13px;
}

QComboBox::down-arrow:hover, QComboBox::down-arrow:focus {
    image: url(__CHEVRON_DOWN_LIGHT_HOVER__);
}

QComboBox::down-arrow:disabled {
    image: url(__CHEVRON_DOWN_LIGHT_DISABLED__);
}

QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    selection-background-color: #0284c7;
    selection-color: #ffffff;
    padding: 4px;
    outline: none;
}

/* Group Boxes & Cards */
QGroupBox {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    margin-top: 14px;
    padding: 16px 12px 12px 12px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    color: #0369a1;
    font-weight: 600;
}

QFrame#cardFrame {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 12px;
}

QFrame#statCard {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 12px 16px;
}

QLabel#statCardValue {
    font-size: 22px;
    font-weight: 800;
    color: #0284c7;
}

QLabel#statCardTitle {
    font-size: 11px;
    font-weight: 700;
    color: #64748b;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

QPushButton#backNavBtn {
    background-color: #e0f2fe;
    color: #0284c7;
    border: 1px solid #bae6fd;
    border-radius: 6px;
    padding: 7px 16px;
    font-size: 13px;
    font-weight: 700;
}

QPushButton#backNavBtn:hover {
    background-color: #0284c7;
    border-color: #0284c7;
    color: #ffffff;
}

QPushButton#backNavBtn:pressed {
    background-color: #0369a1;
    color: #ffffff;
}

QPushButton#tableActionBtn {
    background-color: #0284c7;
    color: #ffffff;
    font-size: 11px;
    font-weight: bold;
    border-radius: 4px;
    padding: 4px 10px;
    border: none;
}

QPushButton#tableActionBtn:hover {
    background-color: #0369a1;
}

QFrame#statusPill {
    background-color: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 12px;
    padding: 4px 12px;
}

/* Checkboxes & Radio Buttons */
QCheckBox, QRadioButton {
    spacing: 8px;
    color: #334155;
    min-height: 22px;
}

QCheckBox::indicator, QRadioButton::indicator {
    width: 18px;
    height: 18px;
    background-color: #ffffff;
    border: 1.5px solid #94a3b8;
    border-radius: 4px;
}

QCheckBox::indicator:hover, QRadioButton::indicator:hover {
    border-color: #0284c7;
}

QRadioButton::indicator {
    border-radius: 9px;
}

QCheckBox::indicator:checked {
    background-color: #0284c7;
    border-color: #0284c7;
    image: url(__CHECKBOX_CHECKED__);
}

QCheckBox::indicator:indeterminate {
    background-color: #0284c7;
    border-color: #0284c7;
    image: url(__CHECKBOX_INDETERMINATE__);
}

QCheckBox::indicator:disabled {
    background-color: #f1f5f9;
    border-color: #cbd5e1;
}

QCheckBox::indicator:checked:disabled {
    background-color: #e2e8f0;
    border-color: #cbd5e1;
    image: url(__CHECKBOX_DISABLED__);
}

QRadioButton::indicator:checked {
    background-color: #0284c7;
    border-color: #0284c7;
    image: url(__RADIO_CHECKED__);
}

QRadioButton::indicator:checked:disabled {
    background-color: #e2e8f0;
    border-color: #cbd5e1;
    image: url(__RADIO_DISABLED__);
}

/* Labels */
QLabel {
    color: #334155;
}

QLabel#brandTitle {
    color: #0284c7;
    font-size: 16px;
    font-weight: bold;
}

QLabel#sectionTitle {
    color: #0f172a;
    font-size: 16px;
    font-weight: bold;
}

QLabel#subtleLabel {
    color: #64748b;
    font-size: 12px;
}

QLabel#infoBanner {
    background-color: #f0f9ff;
    color: #0369a1;
    border: 1px solid #bae6fd;
    border-radius: 6px;
    padding: 8px 12px;
}

QLabel#sidebarFieldLabel {
    font-weight: 600;
    font-size: 11px;
    color: #475569;
}

QLabel#sidebarValueBadge {
    background-color: #e0f2fe;
    color: #0284c7;
    border: 1px solid #bae6fd;
    border-radius: 4px;
    padding: 2px 6px;
    font-weight: 700;
    font-size: 11px;
    min-width: 28px;
}

/* Scrollbars */
QScrollBar:vertical {
    background-color: #f1f5f9;
    width: 10px;
    margin: 0;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background-color: #cbd5e1;
    min-height: 25px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background-color: #94a3b8;
}

QScrollBar:horizontal {
    background-color: #f1f5f9;
    height: 10px;
    margin: 0;
    border-radius: 5px;
}

QScrollBar::handle:horizontal {
    background-color: #cbd5e1;
    min-width: 25px;
    border-radius: 5px;
}

QScrollBar::handle:horizontal:hover {
    background-color: #94a3b8;
}

QScrollArea#sidebarScrollArea QScrollBar:horizontal {
    height: 0px;
    width: 0px;
    background: transparent;
    border: none;
}

/* Sliders */
QSlider::groove:horizontal {
    height: 6px;
    background: #e2e8f0;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #0284c7;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #ffffff;
    border: 1px solid #94a3b8;
    width: 16px;
    margin-top: -5px;
    margin-bottom: -5px;
    border-radius: 8px;
}

/* List / Tree / Table Views */
QListWidget, QTreeWidget, QTableWidget {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    color: #0f172a;
    gridline-color: #f1f5f9;
    outline: none;
}

QHeaderView::section {
    background-color: #f8fafc;
    color: #475569;
    border: none;
    border-bottom: 1px solid #e2e8f0;
    border-right: 1px solid #e2e8f0;
    padding: 6px 10px;
    font-weight: 600;
}

QListWidget::item {
    padding: 8px;
    border-radius: 6px;
    margin: 2px 4px;
}

QListWidget::item:selected, QTableWidget::item:selected {
    background-color: #0284c7;
    color: #ffffff;
}

QListWidget::item:hover:!selected, QTableWidget::item:hover:!selected {
    background-color: #f1f5f9;
}

/* Progress Bar */
QProgressBar {
    background-color: #e2e8f0;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    text-align: center;
    color: #0f172a;
    font-weight: bold;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #10b981);
    border-radius: 5px;
}

/* Tooltips */
QToolTip {
    background-color: #0f172a;
    color: #f8fafc;
    border: 1px solid #334155;
    padding: 6px 10px;
    border-radius: 4px;
}

/* Modal Dialogs & Message Boxes */
QMessageBox {
    background-color: #ffffff;
    color: #0f172a;
}

QMessageBox QLabel {
    background-color: transparent;
    color: #0f172a;
    font-size: 13px;
    min-height: 40px;
}

QMessageBox QPushButton {
    background-color: #f1f5f9;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 18px;
    font-size: 12px;
    font-weight: 600;
    min-width: 75px;
    min-height: 28px;
}

QMessageBox QPushButton:hover {
    background-color: #e2e8f0;
    border-color: #0284c7;
    color: #0284c7;
}

QMessageBox QPushButton:pressed {
    background-color: #0284c7;
    color: #ffffff;
}
"""

DARK_THEME_QSS = _RAW_DARK_THEME_QSS.replace(
    "__CHEVRON_DOWN__", _CHEVRON_DOWN_DARK
).replace(
    "__CHEVRON_DOWN_HOVER__", _CHEVRON_DOWN_DARK_HOVER
).replace(
    "__CHEVRON_DOWN_DISABLED__", _CHEVRON_DOWN_DARK_DISABLED
).replace(
    "__CHECKBOX_CHECKED__", _CHECKBOX_CHECKED
).replace(
    "__CHECKBOX_INDETERMINATE__", _CHECKBOX_INDETERMINATE
).replace(
    "__CHECKBOX_DISABLED__", _CHECKBOX_DISABLED
).replace(
    "__RADIO_CHECKED__", _RADIO_CHECKED
).replace(
    "__RADIO_DISABLED__", _RADIO_DISABLED
)

LIGHT_THEME_QSS = _RAW_LIGHT_THEME_QSS.replace(
    "__CHEVRON_DOWN_LIGHT__", _CHEVRON_DOWN_LIGHT
).replace(
    "__CHEVRON_DOWN_LIGHT_HOVER__", _CHEVRON_DOWN_LIGHT_HOVER
).replace(
    "__CHEVRON_DOWN_LIGHT_DISABLED__", _CHEVRON_DOWN_LIGHT_DISABLED
).replace(
    "__CHECKBOX_CHECKED__", _CHECKBOX_CHECKED
).replace(
    "__CHECKBOX_INDETERMINATE__", _CHECKBOX_INDETERMINATE
).replace(
    "__CHECKBOX_DISABLED__", _CHECKBOX_DISABLED
).replace(
    "__RADIO_CHECKED__", _RADIO_CHECKED
).replace(
    "__RADIO_DISABLED__", _RADIO_DISABLED
)


class ThemeManager(QObject):
    """
    Manages application-wide theme switching (Dark / Light) with persistent preference saving.
    """
    theme_changed = pyqtSignal(str)

    THEME_DARK = "dark"
    THEME_LIGHT = "light"

    def __init__(self):
        super().__init__()
        self._settings = QSettings("CZUR_OSM", "ScannerStudio")
        self._current_theme = self._settings.value("app_theme", self.THEME_DARK)

    @property
    def current_theme(self) -> str:
        return self._current_theme

    @property
    def is_dark(self) -> bool:
        return self._current_theme == self.THEME_DARK

    def get_theme_qss(self, theme_name: Optional[str] = None) -> str:
        theme = theme_name or self._current_theme
        if theme == self.THEME_LIGHT:
            return LIGHT_THEME_QSS
        return DARK_THEME_QSS

    def apply_theme(self, theme_name: str, app: Optional[QApplication] = None):
        """Applies theme stylesheet to the Qt Application instance."""
        if theme_name not in (self.THEME_DARK, self.THEME_LIGHT):
            theme_name = self.THEME_DARK

        self._current_theme = theme_name
        self._settings.setValue("app_theme", theme_name)

        target_app = app or QApplication.instance()
        if target_app:
            target_app.setStyleSheet(self.get_theme_qss(theme_name))

        self.theme_changed.emit(theme_name)

    def toggle_theme(self, app: Optional[QApplication] = None) -> str:
        """Toggles between Dark and Light mode."""
        new_theme = self.THEME_LIGHT if self.is_dark else self.THEME_DARK
        self.apply_theme(new_theme, app)
        return new_theme


# Global singleton
theme_manager = ThemeManager()
