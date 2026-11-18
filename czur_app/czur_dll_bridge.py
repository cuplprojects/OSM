r"""
CZUR Native DLL Bridge - Direct C/C++ Binding to CZUR Provider & CV Libraries
Loads czcv_scan.dll, sdk_private_providers.dll from C:\Program Files\CZUR\sdk-open
"""

import ctypes
import json
import logging
import os
import sys
from typing import Dict, Any, Optional, List, Callable

logger = logging.getLogger("CZUR_DLL_Bridge")

DEFAULT_SDK_DIR = r"C:\Program Files\CZUR\sdk-open"


class CZURDLLBridge:
    """
    Direct Ctypes interface to native CZUR SDK provider and computer vision libraries.
    """
    def __init__(self, sdk_dir: str = DEFAULT_SDK_DIR):
        self.sdk_dir = sdk_dir
        self.is_loaded = False
        self.provider_dll = None
        self.auth_dll = None
        self.scan_dll = None
        self.ocr_dll = None
        self._action_cb_ref = None
        self._action_user_cb = None
        
        self._init_dlls()

    def _init_dlls(self):
        if not os.path.isdir(self.sdk_dir):
            logger.warning(f"CZUR SDK directory not found at: {self.sdk_dir}")
            return
            
        try:
            # Change directory to SDK dir so relative config references resolve
            old_cwd = os.getcwd()
            os.chdir(self.sdk_dir)
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(self.sdk_dir)
                
            prov_path = os.path.join(self.sdk_dir, "sdk_private_providers.dll")
            if os.path.exists(prov_path):
                self.provider_dll = ctypes.CDLL(prov_path)
                self._setup_provider_signatures()
                
            auth_path = os.path.join(self.sdk_dir, "sdk_private_auth_c_api.dll")
            if os.path.exists(auth_path):
                self.auth_dll = ctypes.CDLL(auth_path)
                
            scan_path = os.path.join(self.sdk_dir, "czcv_scan.dll")
            if os.path.exists(scan_path):
                self.scan_dll = ctypes.CDLL(scan_path)
                
            self.is_loaded = (self.provider_dll is not None)
            os.chdir(old_cwd)
            logger.info("CZUR Native DLLs loaded successfully.")
        except Exception as e:
            logger.error(f"Failed to load CZUR DLLs: {e}")
            self.is_loaded = False

    def _setup_provider_signatures(self):
        """Setup ctypes argtypes and restypes for JSON string exports."""
        json_funcs = [
            "czur_sdk_private_device_list_json",
            "czur_sdk_private_device_get_json",
            "czur_sdk_private_device_open_json",
            "czur_sdk_private_device_close_json",
            "czur_sdk_private_device_capture_json",
            "czur_sdk_private_video_start_json",
            "czur_sdk_private_video_stop_json",
            "czur_sdk_private_video_format_json",
            "czur_sdk_private_video_profile_json",
            "czur_sdk_private_capture_turn_detect_json",
            "czur_sdk_private_ocr_recognize_json",
            "czur_sdk_private_ocr_extract_text_json",
            "czur_sdk_private_ocr_get_json",
            "czur_sdk_private_ocr_cancel_json",
            "czur_sdk_private_recognition_barcode_detect_json",
            "czur_sdk_private_storage_cleanup_temp_json",
            "czur_sdk_private_twain_status_json",
            "czur_sdk_private_twain_list_json",
            "czur_sdk_private_twain_open_json",
            "czur_sdk_private_twain_close_json",
            "czur_sdk_private_twain_scan_json"
        ]
        
        for fname in json_funcs:
            if hasattr(self.provider_dll, fname):
                func = getattr(self.provider_dll, fname)
                func.argtypes = [ctypes.c_char_p]
                func.restype = ctypes.c_char_p

    def _call_json_func(self, func_name: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generic JSON invoker for provider DLL functions."""
        if not self.provider_dll or not hasattr(self.provider_dll, func_name):
            return {"code": -1, "message": f"DLL function {func_name} unavailable"}
            
        try:
            old_cwd = os.getcwd()
            os.chdir(self.sdk_dir)
            func = getattr(self.provider_dll, func_name)
            req_str = json.dumps(payload or {}).encode('utf-8')
            res_ptr = func(req_str)
            os.chdir(old_cwd)
            if res_ptr:
                res_str = res_ptr.decode('utf-8', errors='ignore')
                return json.loads(res_str)
            return {"code": -1, "message": "Null pointer returned from DLL"}
        except Exception as e:
            logger.error(f"Error calling {func_name}: {e}")
            return {"code": -1, "message": str(e)}

    # -------------------------------------------------------------
    # High-level Provider DLL Wrappers
    # -------------------------------------------------------------
    def list_devices(self) -> List[Dict[str, Any]]:
        """List all connected hardware devices via native direct provider."""
        res = self._call_json_func("czur_sdk_private_device_list_json", {})
        if res.get("code") == 0:
            return res.get("devices", [])
        return []

    def get_device(self, device_id: str) -> Dict[str, Any]:
        return self._call_json_func("czur_sdk_private_device_get_json", {"device_id": device_id})

    def open_device(self, device_id: str, resolution: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
        params = {"device_id": device_id}
        if resolution:
            params["resolution"] = resolution
        return self._call_json_func("czur_sdk_private_device_open_json", params)

    def close_device(self, device_id: str) -> Dict[str, Any]:
        return self._call_json_func("czur_sdk_private_device_close_json", {"device_id": device_id})

    def capture_image(self, device_id: str, output_path: Optional[str] = None) -> Dict[str, Any]:
        params = {"device_id": device_id}
        if output_path:
            params["output_path"] = output_path
        return self._call_json_func("czur_sdk_private_device_capture_json", params)

    def start_video(self, device_id: str, format_name: str = "mjpeg", stream_id: str = "czur_main_stream") -> Dict[str, Any]:
        return self._call_json_func(
            "czur_sdk_private_video_start_json",
            {"device_id": device_id, "stream_id": stream_id, "format": format_name},
        )

    def stop_video(self, device_id: str) -> Dict[str, Any]:
        return self._call_json_func("czur_sdk_private_video_stop_json", {"device_id": device_id})

    def register_action_event_callback(self, callback: Optional[Callable[[Dict[str, Any]], None]]) -> bool:
        """Register a native C callback for CZUR hardware button / hardgrab action events."""
        if not self.provider_dll or not hasattr(self.provider_dll, "czur_sdk_private_device_action_event_set_callback"):
            return False
        try:
            cb_type = ctypes.CFUNCTYPE(None, ctypes.c_char_p, ctypes.c_void_p)
            fn = self.provider_dll.czur_sdk_private_device_action_event_set_callback
            fn.argtypes = [cb_type, ctypes.c_void_p]
            fn.restype = None

            if callback is None:
                fn(ctypes.cast(None, cb_type), None)
                self._action_cb_ref = None
                self._action_user_cb = None
                return True

            self._action_user_cb = callback

            def _c_handler(json_bytes, _user_data):
                try:
                    raw = json_bytes.decode("utf-8", errors="ignore") if json_bytes else "{}"
                    payload = json.loads(raw) if raw.strip() else {}
                except Exception:
                    payload = {"raw": str(json_bytes)}
                cb = self._action_user_cb
                if cb:
                    try:
                        cb(payload)
                    except Exception as exc:
                        logger.error(f"Action event callback handler error: {exc}")

            self._action_cb_ref = cb_type(_c_handler)
            fn(self._action_cb_ref, None)
            logger.info("Registered CZUR native hardware action_event callback.")
            return True
        except Exception as e:
            logger.error(f"Failed to register action_event callback: {e}")
            return False

    def clear_action_event_callback(self) -> None:
        """Unregister the native CZUR hardware action event callback."""
        self.register_action_event_callback(None)

    def detect_barcode(self, image_path: str) -> Dict[str, Any]:
        return self._call_json_func("czur_sdk_private_recognition_barcode_detect_json", {"image_path": image_path})

    def get_twain_status(self) -> Dict[str, Any]:
        return self._call_json_func("czur_sdk_private_twain_status_json", {})

    def list_twain_sources(self) -> List[Dict[str, Any]]:
        res = self._call_json_func("czur_sdk_private_twain_list_json", {})
        return res.get("sources", [])
