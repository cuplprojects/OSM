"""
Hardware and Camera Device Utility Module.
Handles DirectShow camera enumeration via Windows standard ctypes,
hardware classification (CZUR Scanner, Physical Webcam, Virtual Driver),
and dummy/standby frame detection (e.g. DroidCam standby screen, OBS disconnected).
"""

import logging
import sys
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("DeviceUtils")

# Known virtual camera drivers / fake software cameras
VIRTUAL_CAMERA_KEYWORDS = (
    "DROIDCAM",
    "OBS VIRTUAL",
    "OBS-CAMERA",
    "MANYCAM",
    "UNITY VIDEO CAPTURE",
    "VMIX",
    "XSPLIT",
    "EPOCCAM",
    "IRIUN",
    "VIRTUAL CAMERA",
    "SNAP CAMERA",
    "LOGI CAPTURE",
    "SPLASHTOP",
    "CYBERLINK WEBCAM",
    "NEWTEK NDI",
    "SPACEDESK",
)

# Known CZUR hardware scanner series keywords
CZUR_KEYWORDS = (
    "CZUR",
    "ET16",
    "ET18",
    "ET24",
    "AURA",
    "SHINE",
    "M3000",
    "LENS",
    "FANCY",
)


def get_directshow_device_names() -> List[str]:
    """
    Enumerate all DirectShow video input device friendly names on Windows
    using pure standard library ctypes (no pygrabber or external dependencies required).
    """
    if sys.platform != "win32":
        return []

    try:
        import ctypes
        from ctypes import POINTER, Structure, byref, c_ulong, c_ushort, c_void_p, cast, wintypes

        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)

        class GUID(Structure):
            _fields_ = [
                ("Data1", c_ulong),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        CLSID_SystemDeviceEnum = GUID(
            0x62BE5D10, 0x60EB, 0x11D0, (ctypes.c_ubyte * 8)(0xBD, 0x3B, 0x00, 0xA0, 0xC9, 0x11, 0xCE, 0x86)
        )
        IID_ICreateDevEnum = GUID(
            0x29840822, 0x5B84, 0x11D0, (ctypes.c_ubyte * 8)(0xBD, 0x3B, 0x00, 0xA0, 0xC9, 0x11, 0xCE, 0x86)
        )
        CLSID_VideoInputDeviceCategory = GUID(
            0x860BB310, 0x5D01, 0x11D0, (ctypes.c_ubyte * 8)(0xBD, 0x3B, 0x00, 0xA0, 0xC9, 0x11, 0xCE, 0x86)
        )
        IID_IPropertyBag = GUID(
            0x55272A00, 0x42CB, 0x11CE, (ctypes.c_ubyte * 8)(0x81, 0x35, 0x00, 0xAA, 0x00, 0x4B, 0xB8, 0x51)
        )

        class ICreateDevEnumVtbl(Structure):
            _fields_ = [
                ("QueryInterface", c_void_p),
                ("AddRef", c_void_p),
                ("Release", c_void_p),
                ("CreateClassEnumerator", ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, POINTER(GUID), POINTER(c_void_p), c_ulong)),
            ]

        class IEnumMonikerVtbl(Structure):
            _fields_ = [
                ("QueryInterface", c_void_p),
                ("AddRef", c_void_p),
                ("Release", c_void_p),
                ("Next", ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, c_ulong, POINTER(c_void_p), POINTER(c_ulong))),
                ("Skip", c_void_p),
                ("Reset", c_void_p),
                ("Clone", c_void_p),
            ]

        class IMonikerVtbl(Structure):
            _fields_ = [
                ("QueryInterface", c_void_p),
                ("AddRef", c_void_p),
                ("Release", c_void_p),
                ("GetClassID", c_void_p),
                ("IsDirty", c_void_p),
                ("Load", c_void_p),
                ("Save", c_void_p),
                ("GetSizeMax", c_void_p),
                ("BindToObject", ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, c_void_p, c_void_p, POINTER(GUID), POINTER(c_void_p))),
                ("BindToStorage", ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, c_void_p, c_void_p, POINTER(GUID), POINTER(c_void_p))),
            ]

        class PROPVARIANT(Structure):
            _fields_ = [
                ("vt", c_ushort),
                ("wReserved1", wintypes.WORD),
                ("wReserved2", wintypes.WORD),
                ("wReserved3", wintypes.WORD),
                ("bstrVal", c_void_p),
            ]

        class IPropertyBagVtbl(Structure):
            _fields_ = [
                ("QueryInterface", c_void_p),
                ("AddRef", c_void_p),
                ("Release", c_void_p),
                ("Read", ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, wintypes.LPCWSTR, POINTER(PROPVARIANT), c_void_p)),
                ("Write", c_void_p),
            ]

        device_names: List[str] = []
        pDevEnum = c_void_p()
        if (
            ole32.CoCreateInstance(byref(CLSID_SystemDeviceEnum), None, 1, byref(IID_ICreateDevEnum), byref(pDevEnum))
            == 0
            and pDevEnum
        ):
            devEnumVtbl = cast(cast(pDevEnum, POINTER(c_void_p)).contents, POINTER(ICreateDevEnumVtbl)).contents
            pEnum = c_void_p()
            if devEnumVtbl.CreateClassEnumerator(pDevEnum, byref(CLSID_VideoInputDeviceCategory), byref(pEnum), 0) == 0 and pEnum:
                enumVtbl = cast(cast(pEnum, POINTER(c_void_p)).contents, POINTER(IEnumMonikerVtbl)).contents
                pMoniker = c_void_p()
                fetched = c_ulong()
                while enumVtbl.Next(pEnum, 1, byref(pMoniker), byref(fetched)) == 0:
                    monVtbl = cast(cast(pMoniker, POINTER(c_void_p)).contents, POINTER(IMonikerVtbl)).contents
                    pPropBag = c_void_p()
                    if monVtbl.BindToStorage(pMoniker, None, None, byref(IID_IPropertyBag), byref(pPropBag)) == 0:
                        propVtbl = cast(cast(pPropBag, POINTER(c_void_p)).contents, POINTER(IPropertyBagVtbl)).contents
                        var = PROPVARIANT()
                        if propVtbl.Read(pPropBag, "FriendlyName", byref(var), None) == 0 and var.bstrVal:
                            name = ctypes.wstring_at(var.bstrVal)
                            if name:
                                device_names.append(name.strip())
                    # Release COM object references safely
                    try:
                        IUnknownRelease = ctypes.WINFUNCTYPE(c_ulong, c_void_p)
                        if pPropBag:
                            cast(cast(pPropBag, POINTER(c_void_p)).contents, POINTER(IPropertyBagVtbl)).contents.Release(pPropBag)
                        if pMoniker:
                            cast(cast(pMoniker, POINTER(c_void_p)).contents, POINTER(IMonikerVtbl)).contents.Release(pMoniker)
                    except Exception:
                        pass
        return device_names
    except Exception as e:
        logger.debug(f"DirectShow device enumeration error: {e}")
        return []


def is_dummy_or_standby_frame(frame: Any) -> bool:
    """
    Checks if an image frame is a solid flat dummy pattern or standby placeholder
    (such as DroidCam's solid blue screen, OBS disconnected screen, or flat blank canvas).
    A real optical camera frame invariably contains sensor noise and spatial luminance variance.
    Returns True if the frame has near-zero spatial standard deviation (< 1.0).
    """
    if frame is None:
        return True
    try:
        import numpy as np
        if not isinstance(frame, np.ndarray) or frame.size == 0:
            return True
        # Fast downsampled check on an 8x8 grid
        small = frame[::8, ::8]
        if small.ndim == 3:
            std_b = float(small[:, :, 0].std())
            std_g = float(small[:, :, 1].std())
            std_r = float(small[:, :, 2].std())
            max_std = max(std_b, std_g, std_r)
        else:
            max_std = float(small.std())
        return max_std < 1.0
    except Exception:
        return False


def classify_camera_devices(dshow_names: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Enumerates and categorizes all available video devices on this computer into:
    - czur_devices: Genuine CZUR hardware document scanners
    - physical_webcams: Physical USB or integrated webcams
    - virtual_cameras: Virtual camera software drivers (e.g. DroidCam, OBS Virtual Cam)

    Returns a structured dictionary with device classifications and detection summary.
    """
    if dshow_names is None:
        dshow_names = get_directshow_device_names()

    czur_devices: List[Dict[str, Any]] = []
    physical_webcams: List[Dict[str, Any]] = []
    virtual_cameras: List[Dict[str, Any]] = []

    for idx, name in enumerate(dshow_names):
        uname = name.upper()
        info = {
            "name": name,
            "index": idx,
            "type": "direct_cv",
            "width": 1920,
            "height": 1080,
            "is_czur": False,
            "is_virtual": False,
        }

        if any(k in uname for k in CZUR_KEYWORDS):
            info["is_czur"] = True
            czur_devices.append(info)
        elif any(k in uname for k in VIRTUAL_CAMERA_KEYWORDS):
            info["is_virtual"] = True
            virtual_cameras.append(info)
        else:
            physical_webcams.append(info)

    has_physical_camera = bool(czur_devices or physical_webcams)
    primary_device = None
    if czur_devices:
        primary_device = czur_devices[0]
    elif physical_webcams:
        primary_device = physical_webcams[0]

    return {
        "all_names": dshow_names,
        "czur_devices": czur_devices,
        "physical_webcams": physical_webcams,
        "virtual_cameras": virtual_cameras,
        "has_physical_camera": has_physical_camera,
        "primary_device": primary_device,
    }
