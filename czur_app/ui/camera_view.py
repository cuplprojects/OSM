"""
CZUR Live Camera Preview Widget
Provides high-performance frame rendering, grid overlays, book center lines,
detected document bounds, zoom/pan, and capture flash animations.
"""

import os
import time
from typing import Dict, Any, Optional

try:
    import numpy as np
except ImportError:
    np = None

from PyQt6.QtCore import Qt, QRectF, QPointF, pyqtSignal, QTimer
from PyQt6.QtGui import (
    QPainter, QPixmap, QImage, QColor, QPen, QBrush, QFont, QLinearGradient
)
from PyQt6.QtWidgets import QWidget


class CameraPreviewWidget(QWidget):
    """
    Renders the live video feed from CZUR device with real-time overlays.
    """
    snapshot_requested = pyqtSignal()
    image_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 360)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._pixmap: Optional[QPixmap] = None
        self._frame_meta: Dict[str, Any] = {}
        
        # Overlays
        self.show_grid = True
        self.show_center_line = True
        self.show_detected_bounds = True
        self.show_info_overlay = True

        # FPS & Performance
        self._frame_count = 0
        self._last_fps_time = time.time()
        self._current_fps = 0.0
        self._latency_ms = 0.0

        # Illumination & Brightness Quality
        self._current_brightness: float = 0.0
        self._min_brightness_threshold: float = 22.0
        self._block_low_light: bool = True
        self._brightness_adjustment: int = 0
        self._hand_detected: bool = False

        # Flash animation on capture
        self._flash_opacity = 0.0
        self._flash_timer = QTimer(self)
        self._flash_timer.setInterval(25)
        self._flash_timer.timeout.connect(self._update_flash)

        # Scanned Image Preview at time of scanning
        self._scanned_preview_pixmap: Optional[QPixmap] = None
        self._scanned_page_num: int = 0
        self._is_showing_scan_preview: bool = False
        self._scan_preview_timer = QTimer(self)
        self._scan_preview_timer.setSingleShot(True)
        self._scan_preview_timer.timeout.connect(self._hide_scanned_preview)
        self._last_scanned_thumb: Optional[QPixmap] = None

        # Pan & Zoom
        self._zoom = 1.0
        self._pan_offset = QPointF(0, 0)
        self._is_panning = False
        self._last_mouse_pos = QPointF(0, 0)

        # Orientation & Rotation settings
        self._orientation: str = "auto"      # "auto", "portrait", or "landscape"
        self._manual_rotation: int = 0       # 0, 90, 180, 270

    def set_orientation(self, orientation: str):
        """Set preview target orientation ('portrait', 'landscape', or 'auto')."""
        norm = str(orientation).lower().strip() if orientation else "auto"
        if norm not in ("portrait", "landscape", "auto"):
            norm = "auto"
        if self._orientation != norm:
            self._orientation = norm
            self.update()

    def get_orientation(self) -> str:
        return self._orientation

    def set_brightness_adjustment(self, val: int):
        """Sets brightness adjustment offset (-100 to +100)."""
        self._brightness_adjustment = max(-100, min(100, int(val)))
        self.update()

    def get_brightness_adjustment(self) -> int:
        return self._brightness_adjustment

    def rotate_view(self, delta: int = 90):
        """Rotate live camera preview by delta angle (default 90°)."""
        self._manual_rotation = (self._manual_rotation + delta) % 360
        self.update()

    def update_frame(self, frame_bytes: bytes, meta: Optional[Dict[str, Any]] = None):
        """Update viewport with new JPEG bytes frame."""
        pix = QPixmap()
        if pix.loadFromData(frame_bytes, "JPG"):
            self._pixmap = pix
            if meta:
                self._frame_meta = meta
                if "brightness" in meta:
                    self._current_brightness = float(meta["brightness"])

            # Calculate FPS
            self._frame_count += 1
            now = time.time()
            if now - self._last_fps_time >= 1.0:
                self._current_fps = self._frame_count / (now - self._last_fps_time)
                self._frame_count = 0
                self._last_fps_time = now

            self.update()

    def trigger_flash(self):
        """Trigger shutter flash animation."""
        self._flash_opacity = 0.8
        self._flash_timer.start()
        self.update()

    def _update_flash(self):
        self._flash_opacity -= 0.1
        if self._flash_opacity <= 0:
            self._flash_opacity = 0.0
            self._flash_timer.stop()
        self.update()

    def show_scanned_preview(self, img_or_path, page_num: int = 1, duration_ms: int = 2200):
        """Triggers capture flash animation while keeping camera feed live and unblocked."""
        self.trigger_flash()

    def _hide_scanned_preview(self):
        self._is_showing_scan_preview = False
        self.update()

    def set_latency(self, latency_ms: float):
        self._latency_ms = latency_ms

    def set_hand_detected(self, detected: bool):
        """Update hand presence state and repaint viewport if changed."""
        flag = bool(detected)
        if self._hand_detected != flag:
            self._hand_detected = flag
            self.update()

    def clear_frame(self):
        self._pixmap = None
        self._frame_meta = {}
        self._current_fps = 0.0
        self._current_brightness = 0.0
        self._hand_detected = False
        self.update()

    def reset_view(self):
        self._zoom = 1.0
        self._pan_offset = QPointF(0, 0)
        self.update()


    def wheelEvent(self, event):
        """Zoom in / out on mouse wheel."""
        delta = event.angleDelta().y()
        if delta > 0:
            self._zoom = min(4.0, self._zoom * 1.15)
        elif delta < 0:
            self._zoom = max(0.5, self._zoom / 1.15)
        self.update()

    def mousePressEvent(self, event):
        self.image_clicked.emit()
        if self._is_showing_scan_preview:
            self._hide_scanned_preview()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_panning = True
            self._last_mouse_pos = event.position()

    def mouseMoveEvent(self, event):
        if self._is_panning:
            delta = event.position() - self._last_mouse_pos
            self._pan_offset += delta
            self._last_mouse_pos = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_panning = False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        rect = self.rect()

        # Background
        painter.fillRect(rect, QColor("#090d16"))

        if self._pixmap and not self._pixmap.isNull():
            pw = self._pixmap.width()
            ph = self._pixmap.height()

            # Determine rotation needed to match target orientation
            rot_angle = self._manual_rotation % 360
            if self._orientation == "portrait" and pw > ph:
                rot_angle = (rot_angle + 90) % 360
            elif self._orientation == "landscape" and ph > pw:
                rot_angle = (rot_angle + 90) % 360

            is_transposed = (rot_angle in (90, 270))
            eff_w = ph if is_transposed else pw
            eff_h = pw if is_transposed else ph

            # Calculate scaled image rectangle (Fit to widget)
            scale = min(rect.width() / eff_w, rect.height() / eff_h) * self._zoom
            draw_w = eff_w * scale
            draw_h = eff_h * scale
            draw_x = (rect.width() - draw_w) / 2.0 + self._pan_offset.x()
            draw_y = (rect.height() - draw_h) / 2.0 + self._pan_offset.y()
            target_rect = QRectF(draw_x, draw_y, draw_w, draw_h)

            # Draw frame
            if rot_angle != 0:
                painter.save()
                center = target_rect.center()
                painter.translate(center)
                painter.rotate(rot_angle)
                orig_draw_w = pw * scale
                orig_draw_h = ph * scale
                painter.drawPixmap(
                    QRectF(-orig_draw_w / 2.0, -orig_draw_h / 2.0, orig_draw_w, orig_draw_h).toRect(),
                    self._pixmap
                )
                painter.restore()
            else:
                painter.drawPixmap(target_rect.toRect(), self._pixmap)

            # Apply live brightness adjustment preview overlay if non-zero (contrast & text preserving)
            if self._brightness_adjustment > 0:
                painter.save()
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SoftLight)
                alpha = int(min(180, (self._brightness_adjustment / 100.0) * 160))
                painter.fillRect(target_rect.toRect(), QColor(255, 255, 255, alpha))
                painter.restore()
            elif self._brightness_adjustment < 0:
                painter.save()
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
                alpha = int(min(180, (abs(self._brightness_adjustment) / 100.0) * 140))
                painter.fillRect(target_rect.toRect(), QColor(70, 70, 70, alpha))
                painter.restore()

            # Draw Overlays on top of the image
            if self.show_grid:
                self._draw_grid(painter, target_rect)

            if self.show_center_line:
                self._draw_center_line(painter, target_rect)

            if self.show_detected_bounds:
                self._draw_detected_bounds(painter, target_rect, pw, ph)

            # Prominent Low-Light Warning Alert Banner
            has_low_light = self._block_low_light and self._current_brightness < self._min_brightness_threshold
            if has_low_light:
                self._draw_low_light_warning(painter, rect)

            # Prominent Hand Detected Alert Banner
            if getattr(self, "_hand_detected", False):
                y_offset = 60.0 if has_low_light else 16.0
                self._draw_hand_warning(painter, rect, y_offset=y_offset)

        else:
            # Standby / No Signal placeholder
            self._draw_standby_placeholder(painter, rect)

        # Info HUD Badge (FPS, Resolution, Latency, Illumination)
        if self.show_info_overlay:
            self._draw_hud_overlay(painter, rect)

        # Shutter Flash
        if self._flash_opacity > 0:
            flash_color = QColor(255, 255, 255, int(255 * self._flash_opacity))
            painter.fillRect(rect, flash_color)

    def _draw_standby_placeholder(self, painter: QPainter, rect):
        painter.setPen(QPen(QColor("#475569"), 2))
        painter.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        text = "CZUR Scanner Preview Standby\nConnecting to Device Stream..."
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_grid(self, painter: QPainter, rect: QRectF):
        pen = QPen(QColor(255, 255, 255, 40), 1, Qt.PenStyle.DashLine)
        painter.setPen(pen)

        # Rule of thirds
        w3 = rect.width() / 3.0
        h3 = rect.height() / 3.0

        painter.drawLine(QPointF(rect.left() + w3, rect.top()), QPointF(rect.left() + w3, rect.bottom()))
        painter.drawLine(QPointF(rect.left() + 2 * w3, rect.top()), QPointF(rect.left() + 2 * w3, rect.bottom()))
        painter.drawLine(QPointF(rect.left(), rect.top() + h3), QPointF(rect.right(), rect.top() + h3))
        painter.drawLine(QPointF(rect.left(), rect.top() + 2 * h3), QPointF(rect.right(), rect.top() + 2 * h3))

    def _draw_center_line(self, painter: QPainter, rect: QRectF):
        """Draws glowing book spine alignment center line."""
        mid_x = rect.center().x()
        pen = QPen(QColor("#06b6d4"), 2)  # Cyan
        painter.setPen(pen)
        painter.drawLine(QPointF(mid_x, rect.top()), QPointF(mid_x, rect.bottom()))

        # Draw top and bottom marker diamonds
        painter.setBrush(QBrush(QColor("#38bdf8")))
        painter.drawEllipse(QPointF(mid_x, rect.top() + 10), 4, 4)
        painter.drawEllipse(QPointF(mid_x, rect.bottom() - 10), 4, 4)

    def _draw_detected_bounds(self, painter: QPainter, rect: QRectF, orig_w: int, orig_h: int):
        """Draws bounding box or corner points detected by CZUR algorithms."""
        detected = self._frame_meta.get("detected_rects", [])
        if not detected:
            return

        pen = QPen(QColor("#22c55e"), 2)  # Emerald green
        painter.setPen(pen)
        painter.setBrush(QBrush(QColor(34, 197, 94, 25)))

        sx = rect.width() / orig_w
        sy = rect.height() / orig_h

        for r in detected:
            x = rect.left() + r.get("x", 0) * sx
            y = rect.top() + r.get("y", 0) * sy
            w = r.get("w", 0) * sx
            h = r.get("h", 0) * sy
            painter.drawRoundedRect(QRectF(x, y, w, h), 4, 4)

    def _draw_hud_overlay(self, painter: QPainter, rect):
        """Draws sleek floating status badge at top-left corner."""
        badge_rect = QRectF(16, 16, 235, 108)
        painter.setBrush(QBrush(QColor(15, 23, 42, 210)))  # Semi-transparent dark
        painter.setPen(QPen(QColor("#334155"), 1))
        painter.drawRoundedRect(badge_rect, 8, 8)

        # Dot indicator
        is_low_light = (self._current_brightness < self._min_brightness_threshold) if self._pixmap else False
        dot_color = QColor("#ef4444") if is_low_light else (QColor("#22c55e") if self._pixmap else QColor("#eab308"))
        painter.setBrush(QBrush(dot_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(30, 32), 5, 5)

        # Labels
        painter.setPen(QPen(QColor("#f8fafc")))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        status_txt = "LIVE STREAM" if self._pixmap else "WAITING DEVICE"
        if self._pixmap and getattr(self, "_hand_detected", False):
            status_txt += " (Hand Detected)"
        painter.drawText(42, 36, status_txt)

        painter.setFont(QFont("Segoe UI", 9))
        painter.setPen(QPen(QColor("#94a3b8")))
        res_text = f"{self._pixmap.width()}x{self._pixmap.height()}" if self._pixmap else "N/A"
        fps_text = f"{self._current_fps:.1f} FPS"
        lat_text = f"{self._latency_ms:.0f}ms" if self._latency_ms > 0 else "--"
        painter.drawText(30, 54, f"Res: {res_text} | {fps_text}")
        painter.drawText(30, 70, f"Ping: {lat_text} | Zoom: {int(self._zoom * 100)}%")

        # Illumination Level & Glare Telemetry
        if self._pixmap:
            has_glare = bool(self._last_meta.get("has_excessive_glare", False)) if hasattr(self, "_last_meta") and self._last_meta else False
            glare_pct = float(self._last_meta.get("glare_pct", 0.0)) if hasattr(self, "_last_meta") and self._last_meta else 0.0
            if is_low_light:
                light_color = QColor("#f87171")
                status_desc = "Too Dark"
            elif has_glare:
                light_color = QColor("#fbbf24")
                status_desc = f"Glare {glare_pct:.1f}%"
            else:
                light_color = QColor("#4ade80")
                status_desc = "Good Light"

            painter.setPen(QPen(light_color))
            adj_str = f" | Adj: {self._brightness_adjustment:+d}" if self._brightness_adjustment != 0 else ""
            painter.drawText(30, 86, f"Illumination: {self._current_brightness:.1f}% ({status_desc}){adj_str}")

        # Scan Orientation indicator
        painter.setPen(QPen(QColor("#38bdf8")))
        painter.drawText(30, 102, f"Target: {self._orientation.upper()}")

    def _draw_low_light_warning(self, painter: QPainter, rect):
        """Draws prominent warning indicator banner when lighting is too dark to capture."""
        banner_w = min(470.0, rect.width() - 32.0)
        banner_h = 38.0
        banner_x = (rect.width() - banner_w) / 2.0
        banner_y = 16.0
        banner_rect = QRectF(banner_x, banner_y, banner_w, banner_h)

        # High-contrast crimson alert banner
        painter.setBrush(QBrush(QColor(185, 28, 28, 230)))
        painter.setPen(QPen(QColor("#fca5a5"), 1.5))
        painter.drawRoundedRect(banner_rect, 6, 6)

        painter.setPen(QPen(QColor("#ffffff")))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        msg = f"INSUFFICIENT LIGHT ({self._current_brightness:.1f}% < {self._min_brightness_threshold:.0f}%) — SCAN CAPTURE BLOCKED"
        painter.drawText(banner_rect, Qt.AlignmentFlag.AlignCenter, msg)

    def _draw_hand_warning(self, painter: QPainter, rect, y_offset: float = 16.0):
        """Draws prominent warning indicator banner when a hand is detected resting on the document."""
        banner_w = min(540.0, rect.width() - 32.0)
        banner_h = 38.0
        banner_x = (rect.width() - banner_w) / 2.0
        banner_y = y_offset
        banner_rect = QRectF(banner_x, banner_y, banner_w, banner_h)

        # High-contrast amber/orange alert banner
        painter.setBrush(QBrush(QColor(217, 119, 6, 235)))
        painter.setPen(QPen(QColor("#fde68a"), 1.5))
        painter.drawRoundedRect(banner_rect, 6, 6)

        painter.setPen(QPen(QColor("#ffffff")))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        msg = "HAND DETECTED ON DOCUMENT — REMOVE HAND TO AUTO-SCAN"
        painter.drawText(banner_rect, Qt.AlignmentFlag.AlignCenter, msg)
