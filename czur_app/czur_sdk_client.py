"""
CZUR SDK Client - WebSocket JSON-RPC & Video Stream Manager
Communicates with CZUR Open SDK daemon (ports 17090 / 17091)
"""

import asyncio
import json
import logging
import threading
import time
from typing import Callable, Dict, Any, List, Optional
import urllib.parse

try:
    import websockets
except ImportError:
    websockets = None

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from PyQt6.QtCore import QObject, pyqtSignal

logger = logging.getLogger("CZUR_SDK_Client")


class CZURSDKClient(QObject):
    """
    Thread-safe client for the CZUR Open SDK Daemon.
    Emits PyQt signals for UI updates.
    """
    # Signals
    connected = pyqtSignal(bool, str)          # (is_connected, host_info)
    auth_status = pyqtSignal(bool, str)        # (is_authenticated, message)
    devices_updated = pyqtSignal(list)         # (device_list)
    device_state_changed = pyqtSignal(str, str) # (device_id, state: opened/closed/error)
    frame_received = pyqtSignal(bytes, dict)   # (jpeg_bytes, frame_meta)
    capture_completed = pyqtSignal(dict)       # (capture_result)
    hardware_button_pressed = pyqtSignal(dict) # (hardware_event_dict)
    ocr_completed = pyqtSignal(dict)           # (ocr_result)
    rpc_response = pyqtSignal(str, dict)       # (method, response_dict)
    error_occurred = pyqtSignal(str, str)      # (category, error_message)
    ping_updated = pyqtSignal(float)           # (latency_ms)

    def __init__(self, host: str = "127.0.0.1", cmd_port: int = 17090, video_port: int = 17091):
        super().__init__()
        self.host = host
        self.cmd_port = cmd_port
        self.video_port = video_port
        
        self.cmd_ws_url = f"ws://{host}:{cmd_port}"
        self.video_ws_url = f"ws://{host}:{video_port}"
        
        self.api_token: str = ""
        self.session_token: str = ""
        self.auth_context: Dict[str, Any] = {}
        
        self.opened_device_id: Optional[str] = None
        self.active_stream_id: Optional[str] = None
        self.is_video_running: bool = False
        
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._cmd_ws = None
        self._video_ws = None
        self._is_running = False
        self._ready_event = threading.Event()
        
        self._pending_requests: Dict[str, asyncio.Future] = {}
        self._req_counter = 1
        self._lock = threading.Lock()
        
        # Local direct camera fallback
        self._cv_capture = None
        self._cv_running = False
        self._cv_thread = None

    def _is_ws_open(self, ws) -> bool:
        """Compatibility check for various websockets library versions."""
        if ws is None:
            return False
        try:
            if hasattr(ws, 'state'):
                return "OPEN" in str(ws.state).upper()
            if hasattr(ws, 'open'):
                return bool(ws.open)
            if hasattr(ws, 'closed'):
                return not bool(ws.closed)
        except Exception:
            pass
        return True

    def start(self):
        """Start the background async worker thread."""
        if self._thread and self._thread.is_alive():
            return
        self._is_running = True
        self._ready_event.clear()
        self._thread = threading.Thread(target=self._run_event_loop, daemon=True, name="CZUR_SDK_Worker")
        self._thread.start()
        # Wait up to 1 second for event loop to initialize
        self._ready_event.wait(timeout=1.0)

    def stop(self):
        """Stop all background connections and tasks cleanly."""
        self._is_running = False
        self.stop_cv_camera()
        if self._loop and self._loop.is_running():
            def _cancel_and_stop():
                try:
                    for task in asyncio.all_tasks(self._loop):
                        task.cancel()
                except Exception:
                    pass
                self._loop.stop()
            self._loop.call_soon_threadsafe(_cancel_and_stop)

    def _run_event_loop(self):
        """Target for background thread."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._ready_event.set()
        self._loop.create_task(self._cmd_client_loop())
        try:
            self._loop.run_forever()
        except Exception as e:
            logger.error(f"Event loop error: {e}")
        finally:
            try:
                # Cancel pending tasks
                pending = asyncio.all_tasks(self._loop)
                for task in pending:
                    task.cancel()
                if pending:
                    self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:
                pass
            self._loop.close()

    async def _cmd_client_loop(self):
        """Main connection and message dispatch loop for command lane."""
        while self._is_running:
            try:
                logger.info(f"Connecting to CZUR Command WS: {self.cmd_ws_url}")
                async with websockets.connect(self.cmd_ws_url, ping_interval=10, ping_timeout=5) as ws:
                    self._cmd_ws = ws
                    try:
                        self.connected.emit(True, f"Connected to {self.cmd_ws_url}")
                    except (RuntimeError, Exception):
                        pass
                    
                    # Spawn dedicated reader task to avoid deadlocks
                    reader_task = asyncio.create_task(self._cmd_reader(ws))
                    
                    # Run initial ping and capabilities check
                    await self._send_ping_internal()
                    await self._fetch_capabilities_internal()
                    
                    if self.api_token:
                        await self._authenticate_internal(self.api_token)
                    
                    # Wait for reader task to complete or connection to drop
                    await reader_task
                            
            except asyncio.CancelledError:
                break
            except Exception as e:
                try:
                    self.connected.emit(False, str(e))
                except (RuntimeError, Exception):
                    pass
                self._cmd_ws = None
                try:
                    await asyncio.sleep(10)
                except asyncio.CancelledError:
                    break


    async def _cmd_reader(self, ws):
        """Dedicated reader loop that processes all incoming messages."""
        try:
            async for raw_msg in ws:
                try:
                    msg = json.loads(raw_msg)
                    self._handle_cmd_message(msg)
                except Exception as e:
                    logger.error(f"Failed to parse WS msg: {e}")
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(f"Command WS reader dropped: {e}")

    def _handle_cmd_message(self, msg: Dict[str, Any]):
        """Dispatch incoming JSON-RPC response or notification."""
        req_id = str(msg.get("id") or msg.get("request_id") or "")
        method = msg.get("method", "")
        
        # Check if matching pending future
        if req_id and req_id in self._pending_requests:
            future = self._pending_requests.pop(req_id)
            if not future.done():
                future.set_result(msg)
        
        # Emit general signal
        self.rpc_response.emit(method, msg)
        
        # Check event notifications
        event_name = msg.get("event")
        if event_name:
            self._handle_event_notification(event_name, msg.get("payload", {}))

    def _handle_event_notification(self, event: str, payload: Dict[str, Any]):
        logger.info(f"Received event: {event}")
        if event == "device.status_changed":
            self.get_device_list()
        elif event in ("capture.hardgrab_detected", "capture.hardgrab"):
            logger.info("Hardware grab (manual button / pedal) event received!")
            self.hardware_button_pressed.emit(payload)
            self.capture_completed.emit(payload)
        elif event == "capture.turn_detected":
            logger.info("Hardware page-turn event received!")
            self.hardware_button_pressed.emit(payload)
            self.capture_completed.emit(payload)
        elif event == "capture.completed":
            self.capture_completed.emit(payload)

    # -------------------------------------------------------------
    # Async RPC Helper
    # -------------------------------------------------------------
    def send_rpc(self, method: str, params: Optional[Dict[str, Any]] = None) -> Optional[asyncio.Future]:
        """Thread-safe RPC dispatch returning a future."""
        if not self._loop or not self._loop.is_running():
            logger.warning(f"Cannot send RPC '{method}': Event loop is not running.")
            return None
        
        return asyncio.run_coroutine_threadsafe(self._send_rpc_coro(method, params), self._loop)

    async def _send_rpc_coro(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self._is_ws_open(self._cmd_ws):
            raise ConnectionError("Command WebSocket not connected.")
        
        with self._lock:
            req_id = str(self._req_counter)
            self._req_counter += 1
            
        msg = {
            "jsonrpc": "2.0",
            "id": req_id,
            "request_id": req_id,
            "method": method,
            "params": params or {}
        }
        
        future = self._loop.create_future()
        self._pending_requests[req_id] = future
        
        await self._cmd_ws.send(json.dumps(msg))
        
        try:
            res = await asyncio.wait_for(future, timeout=10.0)
            return res
        except asyncio.TimeoutError:
            self._pending_requests.pop(req_id, None)
            raise TimeoutError(f"RPC call '{method}' timed out.")

    # -------------------------------------------------------------
    # High-level SDK Methods
    # -------------------------------------------------------------
    def ping(self, callback: Optional[Callable[[float], None]] = None):
        """Measure ping latency to the CZUR SDK daemon."""
        def _on_done(fut):
            try:
                res = fut.result()
                if not res:
                    return
                pong = res.get("data", {}).get("pong", False)
                ts = res.get("ts", 0)
                lat = max(1.0, (time.time() - (ts if ts > 1e9 else time.time())) * 1000)
                self.ping_updated.emit(lat)
                if callback:
                    callback(lat)
            except Exception as e:
                self.error_occurred.emit("ping", str(e))
                
        f = self.send_rpc("system.ping")
        if f:
            f.add_done_callback(_on_done)

    async def _send_ping_internal(self):
        t0 = time.time()
        try:
            res = await self._send_rpc_coro("system.ping")
            lat = max(1.0, (time.time() - t0) * 1000)
            self.ping_updated.emit(lat)
        except Exception as e:
            logger.warning(f"Ping failed: {e}")

    async def _fetch_capabilities_internal(self):
        try:
            res = await self._send_rpc_coro("system.capabilities")
            logger.info("System capabilities fetched successfully.")
        except Exception as e:
            logger.warning(f"Capabilities fetch failed: {e}")

    def authenticate(self, token: str, callback: Optional[Callable[[bool, str], None]] = None):
        """Create an authenticated session on the CZUR SDK daemon."""
        self.api_token = token
        def _on_done(fut):
            try:
                res = fut.result()
                if not res:
                    return
                code = res.get("code", -1)
                msg = res.get("message", "unknown")
                if code == 0:
                    data = res.get("data", {})
                    self.session_token = data.get("session_token", "")
                    self.auth_context = data.get("auth_context", {})
                    self.auth_status.emit(True, f"Authenticated (Session TTL: {data.get('expires_in', 0)}s)")
                    if callback:
                        callback(True, "Authentication successful")
                    self.get_device_list()
                else:
                    self.auth_status.emit(False, f"Auth failed: {msg} (code {code})")
                    if callback:
                        callback(False, msg)
            except Exception as e:
                self.auth_status.emit(False, str(e))
                if callback:
                    callback(False, str(e))

        f = self.send_rpc("auth.create_session", {"token": token})
        if f:
            f.add_done_callback(_on_done)

    async def _authenticate_internal(self, token: str):
        try:
            res = await self._send_rpc_coro("auth.create_session", {"token": token})
            if res.get("code") == 0:
                data = res.get("data", {})
                self.session_token = data.get("session_token", "")
                self.auth_context = data.get("auth_context", {})
                self.auth_status.emit(True, "Session established")
        except Exception as e:
            logger.warning(f"Auth failed: {e}")

    def get_device_list(self, callback: Optional[Callable[[List[Dict]], None]] = None):
        """Fetch list of connected CZUR and camera devices."""
        def _on_done(fut):
            try:
                res = fut.result()
                if not res:
                    return
                data = res.get("data", {})
                devices = data.get("devices", []) if isinstance(data, dict) else []
                self.devices_updated.emit(devices)
                if callback:
                    callback(devices)
            except Exception as e:
                self.error_occurred.emit("device.list", str(e))
                if callback:
                    callback([])

        f = self.send_rpc("device.list")
        if f:
            f.add_done_callback(_on_done)

    def open_device(self, device_id: str, resolution: Optional[Dict[str, int]] = None, callback: Optional[Callable[[bool, str], None]] = None):
        """Open a CZUR device for scanning / streaming."""
        params = {"device_id": device_id}
        if resolution:
            params["resolution"] = resolution
            
        def _on_done(fut):
            try:
                res = fut.result()
                if not res:
                    return
                if res.get("code") == 0:
                    self.opened_device_id = device_id
                    self.device_state_changed.emit(device_id, "opened")
                    if callback:
                        callback(True, "Device opened successfully")
                else:
                    msg = res.get("message", "failed to open device")
                    self.device_state_changed.emit(device_id, "error")
                    if callback:
                        callback(False, msg)
            except Exception as e:
                self.device_state_changed.emit(device_id, "error")
                if callback:
                    callback(False, str(e))

        f = self.send_rpc("device.open", params)
        if f:
            f.add_done_callback(_on_done)

    def close_device(self, device_id: Optional[str] = None, callback: Optional[Callable[[bool, str], None]] = None):
        """Close opened device handle."""
        dev_id = device_id or self.opened_device_id
        if not dev_id:
            if callback:
                callback(True, "No device to close")
            return
            
        def _on_done(fut):
            try:
                res = fut.result()
                self.opened_device_id = None
                self.device_state_changed.emit(dev_id, "closed")
                if callback:
                    callback(True, "Device closed")
            except Exception as e:
                self.error_occurred.emit("device.close", str(e))
                if callback:
                    callback(False, str(e))

        f = self.send_rpc("device.close", {"device_id": dev_id})
        if f:
            f.add_done_callback(_on_done)

    # -------------------------------------------------------------
    # Video Streaming via WebSocket (Port 17091)
    # -------------------------------------------------------------
    def start_video_stream(self, device_id: str, format_preset: str = "mjpeg", resolution: Optional[Dict[str, int]] = None):
        """Start video stream over the Video WS lane (17091)."""
        params = {
            "device_id": device_id,
            "format": format_preset
        }
        if resolution:
            params.update(resolution)
            
        def _on_started(fut):
            try:
                res = fut.result()
                if not res:
                    return
                if res.get("code") == 0:
                    data = res.get("data", {})
                    stream_id = data.get("stream_id")
                    stream_session_token = data.get("session_token", self.session_token)
                    self.active_stream_id = stream_id
                    self.is_video_running = True
                    # Connect to Video WebSocket
                    asyncio.run_coroutine_threadsafe(
                        self._connect_video_ws(stream_session_token, stream_id),
                        self._loop
                    )
                else:
                    self.error_occurred.emit("video.start", res.get("message", "Failed to start stream"))
            except Exception as e:
                self.error_occurred.emit("video.start", str(e))

        f = self.send_rpc("video.start", params)
        if f:
            f.add_done_callback(_on_started)

    async def _connect_video_ws(self, session_token: str, stream_id: str):
        """Connect to Video WebSocket and stream JPEG frames."""
        query = urllib.parse.urlencode({"session_token": session_token, "stream_id": stream_id})
        url = f"{self.video_ws_url}?{query}"
        logger.info(f"Connecting to Video WS: {url}")
        
        last_meta = {}
        try:
            async with websockets.connect(url, ping_interval=10, ping_timeout=5) as vws:
                self._video_ws = vws
                async for raw_frame in vws:
                    if not self.is_video_running:
                        break
                    if isinstance(raw_frame, str):
                        try:
                            meta = json.loads(raw_frame)
                            if meta.get("event") == "stream.frame_meta":
                                last_meta = meta.get("payload", {})
                        except Exception:
                            pass
                    elif isinstance(raw_frame, bytes):
                        self.frame_received.emit(raw_frame, last_meta)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(f"Video WS disconnected: {e}")
        finally:
            self._video_ws = None

    def stop_video_stream(self, device_id: Optional[str] = None):
        """Stop video stream."""
        self.is_video_running = False
        dev_id = device_id or self.opened_device_id
        if dev_id:
            self.send_rpc("video.stop", {"device_id": dev_id})

    # -------------------------------------------------------------
    # Capture & Image Operations
    # -------------------------------------------------------------
    def capture_image(self, device_id: Optional[str] = None, options: Optional[Dict[str, Any]] = None, callback: Optional[Callable[[Dict], None]] = None):
        """Trigger capture of a high-resolution still image."""
        dev_id = device_id or self.opened_device_id
        params = {"device_id": dev_id}
        if options:
            params.update(options)
            
        def _on_done(fut):
            try:
                res = fut.result()
                if not res:
                    return
                self.capture_completed.emit(res)
                if callback:
                    callback(res)
            except Exception as e:
                self.error_occurred.emit("capture.take", str(e))

        f = self.send_rpc("capture.take", params)
        if f:
            f.add_done_callback(_on_done)

    def process_image(self, input_path: str, output_path: str, pipeline_params: Dict[str, Any], callback: Optional[Callable[[Dict], None]] = None):
        """Run image dewarping, flattening, or color enhancement."""
        params = {
            "input_path": input_path,
            "output_path": output_path,
            "pipeline": pipeline_params
        }
        def _on_done(fut):
            try:
                res = fut.result()
                if callback:
                    callback(res)
            except Exception as e:
                self.error_occurred.emit("image.process", str(e))

        f = self.send_rpc("image.process", params)
        if f:
            f.add_done_callback(_on_done)

    def ocr_recognize(self, image_path: str, lang: str = "en", callback: Optional[Callable[[Dict], None]] = None):
        """Run OCR on captured image."""
        params = {"image_path": image_path, "lang": lang}
        def _on_done(fut):
            try:
                res = fut.result()
                if not res:
                    return
                self.ocr_completed.emit(res)
                if callback:
                    callback(res)
            except Exception as e:
                self.error_occurred.emit("ocr.recognize", str(e))

        f = self.send_rpc("ocr.recognize", params)
        if f:
            f.add_done_callback(_on_done)

    # -------------------------------------------------------------
    # Direct Camera Fallback (DirectShow / OpenCV)
    # -------------------------------------------------------------
    def start_cv_camera(self, camera_index: int = 0, width: int = 1920, height: int = 1080):
        """Start local OpenCV DirectShow camera capture if SDK daemon is not used."""
        if self._cv_running:
            self.stop_cv_camera()
            time.sleep(0.1)
        self._cv_running = True
        self._cv_thread = threading.Thread(target=self._cv_camera_loop, args=(camera_index, width, height), daemon=True)
        self._cv_thread.start()

    def stop_cv_camera(self):
        self._cv_running = False
        if self._cv_capture:
            try:
                self._cv_capture.release()
            except Exception:
                pass
            self._cv_capture = None
        if self._cv_thread and self._cv_thread.is_alive():
            try:
                self._cv_thread.join(timeout=0.5)
            except Exception:
                pass
            self._cv_thread = None


    def _cv_camera_loop(self, camera_index: int, width: int, height: int):
        if cv2 is None:
            logger.error("OpenCV is not installed for fallback capture.")
            return
            
        logger.info(f"Opening DirectShow camera index {camera_index} (target {width}x{height})")
        cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
        
        # Configure MJPG pixel format for CZUR scanner hardware HD streaming
        try:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        except Exception:
            pass
            
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        # Reduce internal buffer lag
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass

        self._cv_capture = cap
        
        if not cap.isOpened():
            logger.error(f"Failed to open camera index {camera_index}")
            try:
                self.error_occurred.emit("camera", f"Failed to open Camera {camera_index}")
            except Exception:
                pass
            self._cv_running = False
            self._cv_capture = None
            return

        consecutive_failures = 0
        while self._cv_running and cap.isOpened():
            ret, frame = cap.read()
            if ret and frame is not None:
                consecutive_failures = 0
                self.last_raw_frame = frame
                _, buffer = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                jpeg_bytes = buffer.tobytes()
                h, w = frame.shape[:2]
                meta = {"width": w, "height": h, "source": "direct_cv", "index": camera_index, "raw_frame": frame}
                self.frame_received.emit(jpeg_bytes, meta)
            else:
                consecutive_failures += 1
                if consecutive_failures > 50:
                    logger.warning(f"Camera index {camera_index} failed to provide frames.")
                    time.sleep(0.1)
                else:
                    time.sleep(0.02)
            time.sleep(0.005)
            
        try:
            cap.release()
        except Exception:
            pass
        self._cv_capture = None
