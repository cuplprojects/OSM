"""
USB Press-and-Scan Button & Foot Pedal Configuration Service.

Supports:
1. Configurable USB HID keyboard / foot-pedal / presenter buttons (via Qt & Windows Raw Input)
2. Non-keyboard USB HID Consumer Control & Vendor/Button devices (via Windows WM_INPUT)
3. CZUR scanner hardware button / hardgrab events (via CZUR SDK & Native DLL callback)
4. Interactive "Press Button to Configure" learning mode with hardware debounce
"""

import ctypes
import logging
import sys
import time
from typing import Any, Dict, Optional

from PyQt6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, QSettings, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QTextEdit,
    QWidget,
)

logger = logging.getLogger("USB_Button")

WM_INPUT = 0x00FF
RIM_TYPEKEYBOARD = 1
RIM_TYPEHID = 2
RID_INPUT = 0x10000003
RIDEV_INPUTSINK = 0x00000100
RIDEV_REMOVE = 0x00000001
RIDI_DEVICENAME = 0x20000007
RI_KEY_BREAK = 0x0001

DEFAULT_SCAN_KEYS = {"Space", "Return", "Enter", "F12", "Print"}

# Windows Virtual Key code -> human-readable Qt key name mapping for common USB buttons
VK_TO_NAME: Dict[int, str] = {
    0x0D: "Return",
    0x20: "Space",
    0x21: "PgUp",
    0x22: "PgDown",
    0x2C: "Print",
    0x70: "F1",
    0x71: "F2",
    0x72: "F3",
    0x73: "F4",
    0x74: "F5",
    0x75: "F6",
    0x76: "F7",
    0x77: "F8",
    0x78: "F9",
    0x79: "F10",
    0x7A: "F11",
    0x7B: "F12",
    0x7C: "F13",
    0x7D: "F14",
    0x7E: "F15",
    0x7F: "F16",
    0x80: "F17",
    0x81: "F18",
    0x82: "F19",
    0x83: "F20",
    0x84: "F21",
    0x85: "F22",
    0x86: "F23",
    0x87: "F24",
    0xAE: "Volume Down",
    0xAF: "Volume Up",
    0xAD: "Volume Mute",
    0xB0: "Media Next",
    0xB1: "Media Previous",
    0xB2: "Media Stop",
    0xB3: "Media Play",
    0xAC: "Home Page",
}

if sys.platform == "win32":
    from ctypes import wintypes

    class RAWINPUTDEVICE(ctypes.Structure):
        _fields_ = [
            ("usUsagePage", wintypes.USHORT),
            ("usUsage", wintypes.USHORT),
            ("dwFlags", wintypes.DWORD),
            ("hwndTarget", wintypes.HWND),
        ]

    class RAWINPUTHEADER(ctypes.Structure):
        _fields_ = [
            ("dwType", wintypes.DWORD),
            ("dwSize", wintypes.DWORD),
            ("hDevice", wintypes.HANDLE),
            ("wParam", wintypes.WPARAM),
        ]

    class RAWKEYBOARD(ctypes.Structure):
        _fields_ = [
            ("MakeCode", wintypes.USHORT),
            ("Flags", wintypes.USHORT),
            ("Reserved", wintypes.USHORT),
            ("VKey", wintypes.USHORT),
            ("Message", wintypes.UINT),
            ("ExtraInformation", wintypes.ULONG),
        ]

    class RAWHID_HEADER(ctypes.Structure):
        _fields_ = [
            ("dwSizeHid", wintypes.DWORD),
            ("dwCount", wintypes.DWORD),
        ]

    _user32 = ctypes.windll.user32
    _user32.RegisterRawInputDevices.argtypes = [
        ctypes.POINTER(RAWINPUTDEVICE),
        wintypes.UINT,
        wintypes.UINT,
    ]
    _user32.RegisterRawInputDevices.restype = wintypes.BOOL

    _user32.GetRawInputData.argtypes = [
        wintypes.HANDLE,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.UINT),
        wintypes.UINT,
    ]
    _user32.GetRawInputData.restype = wintypes.UINT

    _user32.GetRawInputDeviceInfoW.argtypes = [
        wintypes.HANDLE,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.UINT),
    ]
    _user32.GetRawInputDeviceInfoW.restype = wintypes.UINT


def _normalize_key_name(name: str) -> str:
    """Normalize key names across Qt and Windows VK representations."""
    n = (name or "").strip()
    aliases = {
        " ": "Space",
        "Spacebar": "Space",
        "Enter": "Return",
        "PageUp": "PgUp",
        "PageDown": "PgDown",
        "PrintScreen": "Print",
        "PrtSc": "Print",
    }
    return aliases.get(n, n)


def _qt_event_to_key_name(event) -> str:
    """Convert a QKeyEvent into a normalized portable key name."""
    key = event.key()
    special = {
        Qt.Key.Key_Space: "Space",
        Qt.Key.Key_Return: "Return",
        Qt.Key.Key_Enter: "Return",
        Qt.Key.Key_PageUp: "PgUp",
        Qt.Key.Key_PageDown: "PgDown",
        Qt.Key.Key_Print: "Print",
        Qt.Key.Key_VolumeUp: "Volume Up",
        Qt.Key.Key_VolumeDown: "Volume Down",
        Qt.Key.Key_VolumeMute: "Volume Mute",
        Qt.Key.Key_MediaPlay: "Media Play",
        Qt.Key.Key_MediaStop: "Media Stop",
        Qt.Key.Key_MediaNext: "Media Next",
        Qt.Key.Key_MediaPrevious: "Media Previous",
    }
    if key in special:
        return special[key]
    for i in range(1, 25):
        if key == getattr(Qt.Key, f"Key_F{i}", None):
            return f"F{i}"
    seq = QKeySequence(key).toString()
    return _normalize_key_name(seq)


def _is_text_input_focused() -> bool:
    """Return True if focus is currently inside an editable text field."""
    w = QApplication.focusWidget()
    if w is None:
        return False
    if isinstance(w, (QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox)):
        return True
    if isinstance(w, QComboBox) and w.isEditable():
        return True
    return False


def _is_dedicated_hardware_key(key_name: str) -> bool:
    """Keys that are safe to treat as hardware triggers even when a form widget has focus."""
    k = _normalize_key_name(key_name)
    if k.startswith("F") and k[1:].isdigit():
        return True
    return k in {"Print", "Volume Up", "Volume Down", "Volume Mute", "Media Play", "Media Stop"}


class _RawInputNativeFilter(QAbstractNativeEventFilter):
    """Qt native event filter receiving Windows WM_INPUT USB HID events."""

    def __init__(self, manager: "USBButtonManager"):
        super().__init__()
        self._manager = manager

    def nativeEventFilter(self, eventType, message):
        if sys.platform == "win32" and eventType == b"windows_generic_MSG":
            try:
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == WM_INPUT:
                    self._manager._process_wm_input(msg.lParam)
            except Exception as e:
                logger.debug(f"WM_INPUT parse error: {e}")
        return False, 0


class _RawInputReceiver:
    """Manages Windows Raw Input device registration on a hidden plain QWidget."""

    def __init__(self, manager: "USBButtonManager"):
        self._manager = manager
        self._widget = QWidget(None)
        self._widget.setFixedSize(1, 1)
        self._filter = _RawInputNativeFilter(manager)
        self._registered = False
        app = QApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self._filter)

    def register_devices(self, global_sink: bool = False) -> bool:
        if sys.platform != "win32":
            return False
        try:
            hwnd = int(self._widget.winId())
            flags = RIDEV_INPUTSINK if global_sink else 0
            devices = (RAWINPUTDEVICE * 4)(
                # Generic Desktop: Keyboard (USB keyboard/foot-pedal/button)
                RAWINPUTDEVICE(0x01, 0x06, flags, hwnd),
                # Consumer Control (media/presenter/USB button)
                RAWINPUTDEVICE(0x0C, 0x01, flags, hwnd),
                # Generic Desktop: Joystick & Gamepad (industrial USB button boxes)
                RAWINPUTDEVICE(0x01, 0x04, flags, hwnd),
                RAWINPUTDEVICE(0x01, 0x05, flags, hwnd),
            )
            ok = _user32.RegisterRawInputDevices(
                devices, 4, ctypes.sizeof(RAWINPUTDEVICE)
            )
            self._registered = bool(ok)
            if not ok:
                err = ctypes.GetLastError()
                logger.debug(f"RegisterRawInputDevices failed (err={err})")
            return self._registered
        except Exception as e:
            logger.debug(f"RawInput registration skipped: {e}")
            return False

    def unregister_devices(self) -> None:
        if sys.platform != "win32" or not self._registered:
            return
        try:
            devices = (RAWINPUTDEVICE * 4)(
                RAWINPUTDEVICE(0x01, 0x06, RIDEV_REMOVE, None),
                RAWINPUTDEVICE(0x0C, 0x01, RIDEV_REMOVE, None),
                RAWINPUTDEVICE(0x01, 0x04, RIDEV_REMOVE, None),
                RAWINPUTDEVICE(0x01, 0x05, RIDEV_REMOVE, None),
            )
            _user32.RegisterRawInputDevices(
                devices, 4, ctypes.sizeof(RAWINPUTDEVICE)
            )
            self._registered = False
        except Exception:
            pass

    def deleteLater(self) -> None:
        self.unregister_devices()
        app = QApplication.instance()
        if app is not None:
            try:
                app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
        if self._widget is not None:
            self._widget.deleteLater()
            self._widget = None


class USBButtonManager(QObject):
    """
    Unified manager for USB press-and-scan buttons, foot pedals, and CZUR hardware triggers.
    """

    scan_triggered = pyqtSignal(dict)
    button_learned = pyqtSignal(dict)
    status_changed = pyqtSignal(str)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._settings = QSettings("OSM", "CZUR_Scanner")
        self._raw_receiver: Optional[_RawInputReceiver] = None
        self._started = False
        self._learning = False
        self._last_trigger_ts = 0.0
        self._down_vks: set[int] = set()

        self.enabled: bool = True
        self.configured_key: str = "F12"
        self.allow_default_keys: bool = True
        self.global_capture: bool = False
        self.bound_device_id: str = ""
        self.bound_hid_hex: str = ""
        self.cooldown_ms: int = 350

        self.reload_settings()

    def reload_settings(self) -> None:
        self._settings.sync()
        self.enabled = bool(int(self._settings.value("usb_button_enabled", 1)))
        self.configured_key = _normalize_key_name(
            str(self._settings.value("usb_button_key", "F12"))
        )
        self.allow_default_keys = bool(int(self._settings.value("usb_button_default_keys", 1)))
        self.global_capture = bool(int(self._settings.value("usb_button_global", 0)))
        self.bound_device_id = str(self._settings.value("usb_button_device_id", "") or "").strip()
        self.bound_hid_hex = str(self._settings.value("usb_button_hid_hex", "") or "").strip().lower()
        self.cooldown_ms = max(100, int(self._settings.value("usb_button_cooldown_ms", 350)))

        if self._started and self._raw_receiver is not None:
            self._raw_receiver.unregister_devices()
            if self.enabled or self._learning:
                self._raw_receiver.register_devices(global_sink=self.global_capture)

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        if sys.platform == "win32" and app is not None:
            # Skip Raw Input in offscreen/headless test environments
            if app.platformName().lower() != "offscreen":
                self._raw_receiver = _RawInputReceiver(self)
                if self.enabled:
                    self._raw_receiver.register_devices(global_sink=self.global_capture)

    def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        app = QApplication.instance()
        if app is not None:
            try:
                app.removeEventFilter(self)
            except Exception:
                pass
        if self._raw_receiver is not None:
            self._raw_receiver.unregister_devices()
            self._raw_receiver.deleteLater()
            self._raw_receiver = None

    def start_learning(self) -> None:
        """Enter interactive mode to capture the next physical USB button press."""
        self._learning = True
        if self._raw_receiver is not None:
            self._raw_receiver.unregister_devices()
            self._raw_receiver.register_devices(global_sink=False)
        self.status_changed.emit("Waiting for USB button press...")

    def stop_learning(self) -> None:
        self._learning = False
        if self._raw_receiver is not None and self._started:
            self._raw_receiver.unregister_devices()
            if self.enabled:
                self._raw_receiver.register_devices(global_sink=self.global_capture)

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.KeyPress and not event.isAutoRepeat():
            key_name = _qt_event_to_key_name(event)
            if not key_name:
                return super().eventFilter(obj, event)

            if self._learning:
                # Ignore bare modifier keys while learning
                if event.key() not in (
                    Qt.Key.Key_Shift,
                    Qt.Key.Key_Control,
                    Qt.Key.Key_Alt,
                    Qt.Key.Key_Meta,
                ):
                    self._learning = False
                    self.button_learned.emit({
                        "source": "qt_key",
                        "key_name": key_name,
                        "device_id": "",
                        "hid_hex": "",
                    })
                    return True

            if self.enabled and self._matches_key(key_name):
                if _is_text_input_focused() and not _is_dedicated_hardware_key(key_name):
                    return super().eventFilter(obj, event)
                if self._try_emit_scan({"source": "usb_key", "key": key_name}):
                    return True

        return super().eventFilter(obj, event)

    def _matches_key(self, key_name: str) -> bool:
        k = _normalize_key_name(key_name)
        if not k:
            return False
        if self.configured_key and k == _normalize_key_name(self.configured_key):
            return True
        if self.allow_default_keys and k in {_normalize_key_name(x) for x in DEFAULT_SCAN_KEYS}:
            return True
        return False

    def _try_emit_scan(self, payload: Dict[str, Any]) -> bool:
        now = time.monotonic()
        if (now - self._last_trigger_ts) * 1000.0 < self.cooldown_ms:
            return False
        self._last_trigger_ts = now
        logger.info(f"USB/Hardware scan triggered: {payload}")
        self.scan_triggered.emit(payload)
        return True

    def handle_czur_event(self, payload: Dict[str, Any]) -> None:
        """Handle hardware button / hardgrab event from CZUR SDK or Native DLL."""
        if not self.enabled:
            return
        data = dict(payload or {})
        data.setdefault("source", "czur_hardware")
        self._try_emit_scan(data)

    def _get_raw_device_name(self, h_device) -> str:
        if sys.platform != "win32" or not h_device:
            return ""
        try:
            size = ctypes.c_uint(0)
            _user32.GetRawInputDeviceInfoW(
                h_device, RIDI_DEVICENAME, None, ctypes.byref(size)
            )
            if size.value > 0:
                buf = ctypes.create_unicode_buffer(size.value)
                res = _user32.GetRawInputDeviceInfoW(
                    h_device, RIDI_DEVICENAME, buf, ctypes.byref(size)
                )
                if res != 0xFFFFFFFF:
                    return buf.value
        except Exception:
            pass
        return ""

    def _process_wm_input(self, lparam: int) -> None:
        if sys.platform != "win32":
            return
        size = ctypes.c_uint(0)
        hdr_size = ctypes.sizeof(RAWINPUTHEADER)
        _user32.GetRawInputData(
            lparam, RID_INPUT, None, ctypes.byref(size), hdr_size
        )
        if size.value < hdr_size:
            return
        buf = (ctypes.c_ubyte * size.value)()
        written = _user32.GetRawInputData(
            lparam, RID_INPUT, buf, ctypes.byref(size), hdr_size
        )
        if written == 0xFFFFFFFF or written < hdr_size:
            return

        header = RAWINPUTHEADER.from_buffer_copy(bytes(buf[:hdr_size]))
        dev_name = self._get_raw_device_name(header.hDevice)

        if header.dwType == RIM_TYPEKEYBOARD and size.value >= hdr_size + ctypes.sizeof(RAWKEYBOARD):
            kb = RAWKEYBOARD.from_buffer_copy(
                bytes(buf[hdr_size : hdr_size + ctypes.sizeof(RAWKEYBOARD)])
            )
            vk = int(kb.VKey)
            is_break = bool(kb.Flags & RI_KEY_BREAK)
            if is_break:
                self._down_vks.discard(vk)
                return
            if vk in self._down_vks:
                return  # Ignore key auto-repeat while button is held
            self._down_vks.add(vk)

            key_name = VK_TO_NAME.get(vk)
            if not key_name and 0x30 <= vk <= 0x5A:
                key_name = chr(vk)
            key_name = _normalize_key_name(key_name or f"VK_{vk:#04x}")

            if self._learning:
                if vk not in (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C):
                    self._learning = False
                    self.button_learned.emit({
                        "source": "raw_keyboard",
                        "key_name": key_name,
                        "vk": vk,
                        "device_id": dev_name,
                        "hid_hex": "",
                    })
                return

            if not self.enabled:
                return

            # If a specific USB device is bound, require device match for Raw Input global trigger
            if self.bound_device_id and self.bound_device_id.lower() not in dev_name.lower():
                return

            if self.global_capture and self._matches_key(key_name):
                app = QApplication.instance()
                if app is not None and app.activeWindow() is None:
                    # Only trigger from WM_INPUT when app is in background;
                    # foreground presses are handled by eventFilter to avoid focus collisions.
                    self._try_emit_scan({
                        "source": "usb_raw_global",
                        "key": key_name,
                        "device_id": dev_name,
                    })

        elif header.dwType == RIM_TYPEHID and size.value > hdr_size + ctypes.sizeof(RAWHID_HEADER):
            rh = RAWHID_HEADER.from_buffer_copy(
                bytes(buf[hdr_size : hdr_size + ctypes.sizeof(RAWHID_HEADER)])
            )
            data_offset = hdr_size + ctypes.sizeof(RAWHID_HEADER)
            total_bytes = min(int(rh.dwSizeHid) * int(rh.dwCount), size.value - data_offset)
            if total_bytes <= 0:
                return
            raw_bytes = bytes(buf[data_offset : data_offset + total_bytes])
            # Ignore all-zero release reports
            if not any(raw_bytes):
                return
            hid_hex = raw_bytes.hex()

            if self._learning:
                self._learning = False
                self.button_learned.emit({
                    "source": "raw_hid",
                    "key_name": f"HID:{hid_hex[:12]}",
                    "device_id": dev_name,
                    "hid_hex": hid_hex,
                })
                return

            if not self.enabled:
                return

            if self.bound_hid_hex and hid_hex == self.bound_hid_hex:
                if not self.bound_device_id or self.bound_device_id.lower() in dev_name.lower():
                    self._try_emit_scan({
                        "source": "usb_hid",
                        "hid_hex": hid_hex,
                        "device_id": dev_name,
                    })

