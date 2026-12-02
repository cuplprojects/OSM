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
_SPIN_ARROW_UP = f"{_ASSETS_DIR}/spin_arrow_up.svg"
_SPIN_ARROW_UP_HOVER = f"{_ASSETS_DIR}/spin_arrow_up_hover.svg"
_SPIN_ARROW_DOWN = f"{_ASSETS_DIR}/spin_arrow_down.svg"
_SPIN_ARROW_DOWN_HOVER = f"{_ASSETS_DIR}/spin_arrow_down_hover.svg"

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
    background-color: #0f766e;
    color: #ffffff;
}

QTabBar::tab:selected:hover {
    background-color: #0d655e;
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
    background-color: #0f766e;
    color: #ffffff;
    border: none;
    font-size: 14px;
    font-weight: bold;
    padding: 10px 24px;
    border-radius: 8px;
    min-height: 24px;
}

QPushButton#primaryButton:hover {
    background-color: #0d655e;
}

QPushButton#primaryButton:pressed {
    background-color: #065f46;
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
    background-color: #0d9488; /* Sky 600 */
    color: #ffffff;
    border: none;
    font-weight: bold;
    border-radius: 6px;
    padding: 8px 16px;
    min-height: 22px;
}

QPushButton#infoButton:hover {
    background-color: #065f46;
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
    border-color: #0d9488;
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
    border-color: #14b8a6;
    color: #14b8a6;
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
    border-color: #0d9488;
    color: #14b8a6;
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
    color: #14b8a6;
    border-color: #0d9488;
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
    border-color: #14b8a6;
}

QPushButton#miniResetBtn:pressed {
    background-color: #0f172a;
}

QPushButton#exportActionBtn {
    background-color: #0d9488;
    color: #ffffff;
    font-weight: 700;
    font-size: 12px;
    border: none;
    border-radius: 6px;
    padding: 8px 12px;
    min-height: 28px;
}

QPushButton#exportActionBtn:hover {
    background-color: #065f46;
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
    min-width: 200px;
    max-width: 225px;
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
    background-color: #0d9488;
    color: #ffffff;
    font-weight: 700;
}

/* Inputs & Combos */
QLineEdit, QTextEdit, QPlainTextEdit {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 10px;
    color: #f8fafc;
    selection-background-color: #0d9488;
    min-height: 24px;
}

QSpinBox, QDoubleSpinBox {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding-left: 6px;
    padding-right: 22px;
    font-size: 12.5px;
    font-weight: 600;
    color: #f8fafc;
    min-height: 26px;
}

QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1.5px solid #14b8a6;
    background-color: #0f172a;
}

QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 16px;
    height: 13px;
    border: none;
    background: transparent;
    margin-right: 4px;
    margin-top: 3px;
}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url(__SPIN_ARROW_UP__);
    width: 7px;
    height: 5px;
}

QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {
    image: url(__SPIN_ARROW_UP_HOVER__);
}

QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 16px;
    height: 13px;
    border: none;
    background: transparent;
    margin-right: 4px;
    margin-bottom: 3px;
}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url(__SPIN_ARROW_DOWN__);
    width: 7px;
    height: 5px;
}

QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {
    image: url(__SPIN_ARROW_DOWN_HOVER__);
}

QComboBox {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 28px 5px 10px;
    color: #f8fafc;
    selection-background-color: #0d9488;
    min-height: 26px;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border: 1px solid #14b8a6;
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
    selection-background-color: #0d9488;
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
    color: #14b8a6;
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
    color: #14b8a6;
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
    color: #14b8a6;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 7px 16px;
    font-size: 13px;
    font-weight: 700;
}

QPushButton#backNavBtn:hover {
    background-color: #0d655e;
    border-color: #14b8a6;
    color: #ffffff;
}

QPushButton#backNavBtn:pressed {
    background-color: #065f46;
    color: #ffffff;
}

QPushButton#tableActionBtn {
    background-color: #0d9488;
    color: #ffffff;
    font-size: 11px;
    font-weight: bold;
    border-radius: 4px;
    padding: 4px 10px;
    border: none;
}

QPushButton#tableActionBtn:hover {
    background-color: #065f46;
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
    border-color: #14b8a6;
}

QRadioButton::indicator {
    border-radius: 9px;
}

QCheckBox::indicator:checked {
    background-color: #0d9488;
    border-color: #14b8a6;
    image: url(__CHECKBOX_CHECKED__);
}

QCheckBox::indicator:indeterminate {
    background-color: #0d9488;
    border-color: #14b8a6;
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
    background-color: #0d9488;
    border-color: #14b8a6;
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
    color: #14b8a6;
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
    color: #14b8a6;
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
    color: #14b8a6;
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
    background: #0d9488;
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
    background-color: #0d9488;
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
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #10b981);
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
    border-color: #0d9488;
    color: #14b8a6;
}

QMessageBox QPushButton:pressed {
    background-color: #0d9488;
    color: #ffffff;
}
"""

# -----------------------------------------------------------------------------
# LIGHT THEME QSS (Modern Crisp Slate & Sapphire)
# -----------------------------------------------------------------------------
_RAW_LIGHT_THEME_QSS = """
/* Global Window & Base - OSM Web Surface */
QMainWindow, QDialog, QWidget {
    background-color: #ffffff; /* Clean Pure White Base */
    color: #111827; /* Text Primary */
    font-family: "Outfit", "Segoe UI", -apple-system, BlinkMacSystemFont, "Roboto", "Helvetica Neue", sans-serif;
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
    border-bottom: 1px solid #e2e8e6;
    padding: 6px 12px;
    spacing: 8px;
}

QStatusBar {
    background-color: #ffffff;
    color: #4b5563;
    border-top: 1px solid #e2e8e6;
    font-size: 12px;
    padding: 4px 12px;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid #e2e8e6;
    background-color: #ffffff;
    border-radius: 10px;
}

QTabBar::tab {
    background-color: #ffffff;
    color: #4b5563;
    padding: 8px 16px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
    font-size: 12px;
    border: 1px solid #e2e8e6;
    border-bottom: none;
}

QTabBar::tab:selected {
    background-color: #0f766e; /* Teal 700 */
    color: #ffffff;
    border-color: #0f766e;
    font-weight: 700;
}

QTabBar::tab:selected:hover {
    background-color: #0d655e;
    border-color: #0d655e;
}

QTabBar::tab:hover:!selected {
    background-color: #e2e8f0;
    color: #111827;
}

QTabBar::tab:disabled {
    background-color: #ffffff;
    color: #9ca3af;
    border-color: #e2e8e6;
}

/* Push Buttons */
QPushButton {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 600;
    min-height: 22px;
}

QPushButton:hover {
    background-color: #f0fdf4;
    border-color: #0d9488;
    color: #0f766e;
}

QPushButton:pressed {
    background-color: #ccfbf1;
}

QPushButton:disabled {
    background-color: #f3f4f6;
    color: #9ca3af;
    border-color: #e5e7eb;
}

/* Primary Action Buttons */
QPushButton#primaryButton {
    background-color: #0f766e;
    color: #ffffff;
    border: none;
    font-size: 11.5px;
    font-weight: 600;
    padding: 6px 14px;
    border-radius: 6px;
    min-height: 22px;
}

QPushButton#primaryButton:hover {
    background-color: #0d655e;
}

QPushButton#primaryButton:pressed {
    background-color: #065f46;
}

QPushButton#primaryButton:disabled {
    background-color: #cbd5e1;
    color: #94a3b8;
    border: 1px solid #cbd5e1;
}

/* Secondary Accent Buttons */
QPushButton#accentButton {
    background-color: #0f766e;
    color: #ffffff;
    border: none;
    font-size: 11.5px;
    font-weight: 600;
    border-radius: 6px;
    padding: 6px 14px;
    min-height: 22px;
}

QPushButton#accentButton:hover {
    background-color: #0d655e;
}

QPushButton#accentButton:pressed {
    background-color: #065f46;
}

QPushButton#accentButton:disabled {
    background-color: #0f766e;
    color: #ffffff;
}

QPushButton#secondaryAccentButton {
    background-color: #ffffff;
    color: #0f766e;
    border: 1px solid #0f766e;
    font-weight: 600;
    font-size: 11.5px;
    border-radius: 6px;
    padding: 6px 14px;
    min-height: 22px;
}

QPushButton#secondaryAccentButton:hover {
    background-color: #f0fdf4;
    border-color: #0d9488;
    color: #0d9488;
}

QPushButton#secondaryAccentButton:pressed {
    background-color: #ccfbf1;
}

QPushButton#dangerButton {
    background-color: #dc2626;
    color: #ffffff;
    border: none;
    font-size: 11.5px;
    font-weight: 600;
    border-radius: 6px;
    padding: 6px 14px;
    min-height: 22px;
}

QPushButton#dangerButton:hover {
    background-color: #b91c1c;
}

QPushButton#dangerButton:pressed {
    background-color: #991b1b;
}

QPushButton#dangerButton:disabled {
    background-color: #fca5a5;
    color: #ffffff;
}

QPushButton#infoButton {
    background-color: #0f766e;
    color: #ffffff;
    border: none;
    font-size: 11.5px;
    font-weight: 600;
    border-radius: 6px;
    padding: 6px 14px;
    min-height: 22px;
}

QPushButton#infoButton:hover {
    background-color: #0d655e;
}

QPushButton#infoButton:pressed {
    background-color: #065f46;
}

QPushButton#infoButton:disabled {
    background-color: #0f766e;
    color: #ffffff;
}

QPushButton#tableEditBtn {
    background-color: #ecfdf5;
    color: #065f46;
    border: 1px solid #a7f3d0;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}

QPushButton#tableEditBtn:hover {
    background-color: #d1fae5;
    border-color: #34d399;
    color: #042f2e;
}

QPushButton#tableDelBtn {
    background-color: #fef2f2;
    color: #dc2626;
    border: 1px solid #fecaca;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}

QPushButton#tableDelBtn:hover {
    background-color: #fee2e2;
    border-color: #f87171;
    color: #991b1b;
}

QPushButton#sidebarToggleBtn {
    background-color: #ffffff;
    border: 1px solid #e2e8e6;
    border-radius: 8px;
    padding: 0px;
    min-width: 34px;
    max-width: 34px;
    min-height: 34px;
    max-height: 34px;
}

QPushButton#sidebarToggleBtn:hover {
    background-color: #f0fdf4;
    border-color: #0d9488;
}

QPushButton#sidebarToggleBtn:pressed {
    background-color: #ccfbf1;
}

QPushButton#themeToggleBtn {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    border-radius: 8px;
    padding: 6px 14px;
    font-weight: 600;
}

QPushButton#themeToggleBtn:hover {
    background-color: #f0fdf4;
    border-color: #0f766e;
    color: #0f766e;
}

QPushButton#collapsibleSectionBtn {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #e2e8e6;
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 11.5px;
    font-weight: 700;
    text-align: left;
}

QPushButton#collapsibleSectionBtn:hover {
    background-color: #f0fdf4;
    border-color: #0f766e;
    color: #0f766e;
}

QWidget#collapsibleContentCard {
    background-color: #ffffff;
    border: 1px solid #e2e8e6;
    border-top: none;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
    margin-bottom: 4px;
}

QPushButton#advOptionsBtn {
    background: transparent;
    color: #4b5563;
    border: 1px dashed #cbd5e1;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 11px;
    font-weight: 600;
    text-align: left;
}

QPushButton#advOptionsBtn:hover {
    background-color: #f0fdf4;
    color: #0f766e;
    border-color: #0d9488;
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
    background-color: #f0fdf4;
    border-color: #0f766e;
}

QPushButton#miniResetBtn:pressed {
    background-color: #ccfbf1;
}

QPushButton#exportActionBtn {
    background-color: #0f766e;
    color: #ffffff;
    font-weight: 600;
    font-size: 11.5px;
    border: none;
    border-radius: 6px;
    padding: 6px 14px;
    min-height: 22px;
}

QPushButton#exportActionBtn:hover {
    background-color: #0d655e;
}

QPushButton#exportActionBtn:pressed {
    background-color: #065f46;
}

/* OSM Left Navigation Sidebar */
QFrame#osmNavSidebar {
    background-color: #ffffff;
    border-right: 1px solid #e2e8e6;
    border-radius: 10px;
    padding: 6px;
    min-width: 200px;
    max-width: 225px;
}

QLabel#osmNavHeader {
    color: #0f766e;
    font-size: 11px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 1px;
    padding: 6px 6px 3px 6px;
}

QPushButton#osmNavBtn {
    background-color: transparent;
    color: #4b5563;
    border: none;
    border-radius: 8px;
    text-align: left;
    padding: 7px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton#osmNavBtn:hover {
    background-color: #f0fdf4;
    color: #0f766e;
}

QPushButton#osmNavBtn[active="true"] {
    background-color: #0f766e;
    color: #ffffff;
    font-weight: 700;
}

QPushButton#osmNavBtn[active="true"]:hover {
    background-color: #0d655e;
    color: #ffffff;
}

/* Inputs & Combos */
QLineEdit, QTextEdit, QPlainTextEdit {
    background-color: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 8px;
    padding: 6px 10px;
    color: #111827;
    selection-background-color: #0f766e;
    min-height: 24px;
}

QSpinBox, QDoubleSpinBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding-left: 6px;
    padding-right: 22px;
    font-size: 12.5px;
    font-weight: 600;
    color: #1e293b;
    min-height: 26px;
}

QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1.5px solid #0f766e;
    background-color: #ffffff;
}

QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 16px;
    height: 13px;
    border: none;
    background: transparent;
    margin-right: 4px;
    margin-top: 3px;
}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url(__SPIN_ARROW_UP__);
    width: 7px;
    height: 5px;
}

QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {
    image: url(__SPIN_ARROW_UP_HOVER__);
}

QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 16px;
    height: 13px;
    border: none;
    background: transparent;
    margin-right: 4px;
    margin-bottom: 3px;
}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url(__SPIN_ARROW_DOWN__);
    width: 7px;
    height: 5px;
}

QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {
    image: url(__SPIN_ARROW_DOWN_HOVER__);
}

QComboBox {
    background-color: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 8px;
    padding: 5px 28px 5px 10px;
    color: #111827;
    selection-background-color: #0f766e;
    min-height: 26px;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border: 2px solid #0d9488;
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
    color: #111827;
    border: 1px solid #e2e8e6;
    border-radius: 8px;
    selection-background-color: #0f766e;
    selection-color: #ffffff;
    padding: 4px;
    outline: none;
}

/* Group Boxes & Cards */
QGroupBox {
    background-color: #ffffff;
    border: 1px solid #e2e8e6;
    border-radius: 10px;
    margin-top: 14px;
    padding: 16px 12px 12px 12px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    color: #0f766e;
    font-weight: 700;
}

QFrame#cardFrame {
    background-color: #ffffff;
    border: 1px solid #e2e8e6;
    border-radius: 10px;
    padding: 14px;
}

QFrame#statCard {
    background-color: #ffffff;
    border: 1px solid #e2e8e6;
    border-radius: 10px;
    padding: 14px 18px;
}

QLabel#statCardValue {
    font-size: 24px;
    font-weight: 800;
    color: #0f766e;
}

QLabel#statCardTitle {
    font-size: 11px;
    font-weight: 700;
    color: #6b7280;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

QPushButton#backNavBtn {
    background-color: #f0fdf4;
    color: #0f766e;
    border: 1px solid #a7f3d0;
    border-radius: 8px;
    padding: 7px 16px;
    font-size: 13px;
    font-weight: 700;
}

QPushButton#backNavBtn:hover {
    background-color: #0f766e;
    border-color: #0f766e;
    color: #ffffff;
}

QPushButton#backNavBtn:pressed {
    background-color: #065f46;
    color: #ffffff;
}

QPushButton#tableActionBtn {
    background-color: #0f766e;
    color: #ffffff;
    font-size: 11px;
    font-weight: bold;
    border-radius: 6px;
    padding: 5px 12px;
    border: none;
}

QPushButton#tableActionBtn:hover {
    background-color: #065f46;
}

QFrame#statusPill {
    background-color: #f0fdf4;
    border: 1px solid #ccfbf1;
    border-radius: 14px;
    padding: 4px 12px;
}

/* Checkboxes & Radio Buttons */
QCheckBox, QRadioButton {
    spacing: 8px;
    color: #374151;
    min-height: 22px;
}

QCheckBox::indicator, QRadioButton::indicator {
    width: 18px;
    height: 18px;
    background-color: #ffffff;
    border: 1.5px solid #9ca3af;
    border-radius: 4px;
}

QCheckBox::indicator:hover, QRadioButton::indicator:hover {
    border-color: #0d9488;
}

QRadioButton::indicator {
    border-radius: 9px;
}

QCheckBox::indicator:checked {
    background-color: #0f766e;
    border-color: #0f766e;
    image: url(__CHECKBOX_CHECKED__);
}

QCheckBox::indicator:indeterminate {
    background-color: #0f766e;
    border-color: #0f766e;
    image: url(__CHECKBOX_INDETERMINATE__);
}

QCheckBox::indicator:disabled {
    background-color: #f3f4f6;
    border-color: #d1d5db;
}

QCheckBox::indicator:checked:disabled {
    background-color: #e5e7eb;
    border-color: #d1d5db;
    image: url(__CHECKBOX_DISABLED__);
}

QRadioButton::indicator:checked {
    background-color: #0f766e;
    border-color: #0f766e;
    image: url(__RADIO_CHECKED__);
}

QRadioButton::indicator:checked:disabled {
    background-color: #e5e7eb;
    border-color: #d1d5db;
    image: url(__RADIO_DISABLED__);
}

/* Labels */
QLabel {
    color: #111827;
}

QLabel#brandTitle {
    color: #0f766e;
    font-size: 16px;
    font-weight: bold;
}

QLabel#sectionTitle {
    color: #111827;
    font-size: 16px;
    font-weight: bold;
}

QLabel#subtleLabel {
    color: #6b7280;
    font-size: 12px;
}

QLabel#infoBanner {
    background-color: #f0fdf4;
    color: #042f2e;
    border: 1px solid #ccfbf1;
    border-radius: 8px;
    padding: 8px 12px;
}

QLabel#sidebarFieldLabel {
    font-weight: 600;
    font-size: 11px;
    color: #4b5563;
}

QLabel#sidebarValueBadge {
    background-color: #f0fdf4;
    color: #0f766e;
    border: 1px solid #ccfbf1;
    border-radius: 6px;
    padding: 2px 8px;
    font-weight: 700;
    font-size: 11px;
    min-width: 28px;
}

/* Scrollbars */
QScrollBar:vertical {
    background-color: transparent;
    width: 6px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background-color: #cbd5e1;
    min-height: 25px;
    border-radius: 3px;
}

QScrollBar::handle:vertical:hover {
    background-color: #9ca3af;
}

QScrollBar:horizontal {
    background-color: transparent;
    height: 6px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background-color: #cbd5e1;
    min-width: 25px;
    border-radius: 3px;
}

QScrollBar::handle:horizontal:hover {
    background-color: #9ca3af;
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
    background: #e2e8e6;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #0d9488;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #ffffff;
    border: 2px solid #0f766e;
    width: 16px;
    margin-top: -5px;
    margin-bottom: -5px;
    border-radius: 8px;
}

/* List / Tree / Table Views */
QListWidget, QTreeWidget, QTableWidget, QTableView {
    background-color: #ffffff;
    alternate-background-color: #ffffff;
    border: 1px solid #e2e8e6;
    border-radius: 10px;
    color: #111827;
    gridline-color: #f1f5f9;
    outline: none;
    selection-background-color: #f1f5f9;
    selection-color: #0f172a;
}

QHeaderView::section {
    background-color: #ffffff;
    color: #4b5563;
    border: none;
    border-bottom: 1px solid #cbd5e1;
    border-right: 1px solid #e2e8f0;
    padding: 8px 10px;
    font-weight: 700;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

QListWidget::item {
    padding: 8px;
    border-radius: 6px;
    margin: 2px 4px;
}

QListWidget::item:selected {
    background-color: #0f766e;
    color: #ffffff;
}

QListWidget::item:hover:!selected {
    background-color: #f0fdf4;
}

QTableWidget::item:selected, QTableView::item:selected {
    background-color: #f1f5f9;
}

QTableWidget::item:selected:hover, QTableView::item:selected:hover {
    background-color: #e2e8f0;
}

QTableWidget::item:hover:!selected, QTableView::item:hover:!selected {
    background-color: #f8fafc;
}

/* Progress Bar */
QProgressBar {
    background-color: #e2e8e6;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    text-align: center;
    color: #111827;
    font-weight: bold;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #10b981);
    border-radius: 7px;
}

/* Tooltips */
QToolTip {
    background-color: #042f2e;
    color: #f0fdf4;
    border: 1px solid #0f766e;
    padding: 6px 10px;
    border-radius: 6px;
}

/* Modal Dialogs & Message Boxes */
QMessageBox {
    background-color: #ffffff;
    color: #111827;
}

QMessageBox QLabel {
    background-color: transparent;
    color: #111827;
    font-size: 13px;
    min-height: 40px;
}

QMessageBox QPushButton {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    border-radius: 6px;
    padding: 6px 18px;
    font-size: 12px;
    font-weight: 600;
    min-width: 75px;
    min-height: 28px;
}

QMessageBox QPushButton:hover {
    background-color: #f0fdf4;
    border-color: #0f766e;
    color: #0f766e;
}

QMessageBox QPushButton:pressed {
    background-color: #0f766e;
    color: #ffffff;
}
"""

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
).replace(
    "__SPIN_ARROW_UP__", _SPIN_ARROW_UP
).replace(
    "__SPIN_ARROW_UP_HOVER__", _SPIN_ARROW_UP_HOVER
).replace(
    "__SPIN_ARROW_DOWN__", _SPIN_ARROW_DOWN
).replace(
    "__SPIN_ARROW_DOWN_HOVER__", _SPIN_ARROW_DOWN_HOVER
)

# Dark theme is aliased to Light theme to permanently enforce the Teal & White OSM Web aesthetic
_RAW_DARK_THEME_QSS = _RAW_LIGHT_THEME_QSS
DARK_THEME_QSS = LIGHT_THEME_QSS


class ThemeManager(QObject):
    """
    Manages application-wide theme switching (Light mode enforced to match OSM Web).
    """
    theme_changed = pyqtSignal(str)

    THEME_DARK = "light"  # Permanently light
    THEME_LIGHT = "light"

    def __init__(self):
        super().__init__()
        self._settings = QSettings("CZUR_OSM", "ScannerStudio")
        # Ensure Windows registry is updated to light mode
        self._settings.setValue("app_theme", self.THEME_LIGHT)
        self._current_theme = self.THEME_LIGHT

    @property
    def current_theme(self) -> str:
        return self.THEME_LIGHT

    @property
    def is_dark(self) -> bool:
        return False

    def get_theme_qss(self, theme_name: Optional[str] = None) -> str:
        return LIGHT_THEME_QSS

    def apply_theme(self, theme_name: str = "light", app: Optional[QApplication] = None):
        """Applies theme stylesheet to the Qt Application instance."""
        self._current_theme = self.THEME_LIGHT
        self._settings.setValue("app_theme", self.THEME_LIGHT)

        target_app = app or QApplication.instance()
        if target_app:
            target_app.setStyleSheet(LIGHT_THEME_QSS)

        self.theme_changed.emit(self.THEME_LIGHT)

    def toggle_theme(self, app: Optional[QApplication] = None) -> str:
        """Enforces clean light theme."""
        self.apply_theme(self.THEME_LIGHT, app)
        return self.THEME_LIGHT


# Global singleton
theme_manager = ThemeManager()
