"""
CZUR Image Processing Suite
Includes: Flattening/Dewarping, Finger Erase, Color Filters, Auto Deskew/Crop, Facing Page Split
"""

import logging
import math
import os
import re
import threading
import time
from typing import Tuple, Optional, List, Dict, Any

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

try:
    from PIL import Image, ImageEnhance
except ImportError:
    Image = None

logger = logging.getLogger("CZUR_Image_Processor")


class ColorMode:
    ORIGINAL = "original"
    COLOR_ENHANCED = "color_enhanced"
    DOCUMENT_BW = "document_bw"
    GRAYSCALE = "grayscale"
    STAMP_PRESERVE = "stamp_preserve"
    RAW = "raw_camera"
    # Aliases
    SCAN_QUALITY = "color_enhanced"
    DOCUMENT_COLOR = "color_enhanced"


class CZURImageProcessor:
    """
    Image enhancement and book scanning processor with brightness measurement
    and template-driven automatic orientation correction.
    """
    _enhance_lut_cache: Dict[Tuple[bool, bool], Tuple[Any, Any, Any]] = {}
    _flatten_map_cache: Dict[Tuple[int, int, float], Tuple[Any, Any]] = {}
    _cache_lock = threading.Lock()

    @classmethod
    def _get_enhance_luts(cls, gentle_mode: bool, boost_color: bool):
        """Returns cached uint8 LUTs for fast SIMD HSV tone mapping."""
        key = (bool(gentle_mode), bool(boost_color))
        with cls._cache_lock:
            cached = cls._enhance_lut_cache.get(key)
            if cached is not None:
                return cached

            v_hi = 225.0 if not gentle_mode else 234.0
            v_lo = 195.0 if not gentle_mode else 210.0
            power = 1.32 if not gentle_mode else 1.18
            text_ceiling = 175.0 if not gentle_mode else 160.0
            text_target = 140.0 if not gentle_mode else 142.0
            v_arr = np.arange(256, dtype=np.float32)

            v_lut = v_arr.copy()
            v_lut[int(v_hi):] = 255.0
            t = np.clip((v_arr - v_lo) / max(1.0, (v_hi - v_lo)), 0.0, 1.0)
            ts = t * t * (3.0 - 2.0 * t)
            trans_idx = (v_arr >= v_lo) & (v_arr < v_hi)
            v_lut[trans_idx] = v_arr[trans_idx] + ts[trans_idx] * (255.0 - v_arr[trans_idx])
            dark_n = int(text_ceiling)
            v_lut[:dark_n] = np.clip((v_arr[:dark_n] / text_ceiling) ** power * text_target, 0, 255)

            s_scale_lut = np.full(256, 255, dtype=np.uint8)
            s_scale_lut[trans_idx] = np.clip((1.0 - ts[trans_idx] * 0.90) * 255.0, 0, 255).astype(np.uint8)

            s_ink_lut = np.clip(
                np.arange(256, dtype=np.float32) * (1.10 if boost_color else 1.0), 0, 255
            ).astype(np.uint8)

            res = (np.clip(v_lut, 0, 255).astype(np.uint8), s_scale_lut, s_ink_lut)
            cls._enhance_lut_cache[key] = res
            return res

    @classmethod
    def _get_flatten_maps(cls, h: int, w: int, curve_factor: float = 0.08):
        """Returns cached fixed-point (CV_16SC2) cylindrical dewarping remap tables."""
        key = (h, w, float(curve_factor))
        with cls._cache_lock:
            cached = cls._flatten_map_cache.get(key)
            if cached is not None:
                return cached

        mid_x = float(w) / 2.0
        x_indices = np.arange(w, dtype=np.float32)
        norm_x = (x_indices - mid_x) / mid_x
        dy_row = (curve_factor * (1.0 - norm_x * norm_x) * (float(h) * 0.08) * 0.5).astype(np.float32)
        y_indices = np.arange(h, dtype=np.float32)
        direction_col = np.where(y_indices < float(h) / 2.0, 1.0, -1.0).astype(np.float32)

        map_x = np.broadcast_to(x_indices[None, :], (h, w))
        map_y = np.clip(y_indices[:, None] + direction_col[:, None] * dy_row[None, :], 0.0, float(h - 1)).astype(np.float32)
        map1, map2 = cv2.convertMaps(map_x, map_y, cv2.CV_16SC2)

        with cls._cache_lock:
            if len(cls._flatten_map_cache) >= 12:
                cls._flatten_map_cache.pop(next(iter(cls._flatten_map_cache)))
            cls._flatten_map_cache[key] = (map1, map2)
        return map1, map2

    @staticmethod
    def calculate_brightness(img: "np.ndarray") -> float:
        """
        Calculates average frame luminance as a percentage from 0.0% to 100.0%.
        Utilizes sub-sampled nearest-neighbor evaluation for high real-time FPS throughput (<0.2ms).
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return 0.0

        h, w = img.shape[:2]
        if w > 320 or h > 240:
            scale = 320.0 / max(w, 1)
            target_h = max(1, int(h * scale))
            sub = cv2.resize(img, (320, target_h), interpolation=cv2.INTER_NEAREST)
        else:
            sub = img

        if len(sub.shape) == 3:
            gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)
        else:
            gray = sub

        mean_lum = float(np.mean(gray))
        return round((mean_lum / 255.0) * 100.0, 1)

    @staticmethod
    def detect_glare_and_telemetry(img: "np.ndarray") -> Dict[str, Any]:
        """
        Optical Illumination & Glare Telemetry:
        Evaluates ambient illumination and detects specular reflection/glare hot spots
        caused by glossy answer booklet paper or overhead examination desk lamps.
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return {
                "luminance_pct": 0.0,
                "glare_pct": 0.0,
                "has_excessive_glare": False,
                "has_low_light": True,
                "has_obstruction": False,
                "status": "NO_FEED"
            }

        h, w = img.shape[:2]
        scale = 320.0 / max(w, 1) if w > 320 else 1.0
        target_h = max(1, int(h * scale))
        sub = cv2.resize(img, (320, target_h), interpolation=cv2.INTER_NEAREST) if scale < 1.0 else img

        if len(sub.shape) == 3:
            gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)
            b, g, r = cv2.split(sub)
            glare_mask = (b >= 250) & (g >= 250) & (r >= 250)
        else:
            gray = sub
            glare_mask = (gray >= 252)

        mean_lum = float(np.mean(gray))
        lum_pct = round((mean_lum / 255.0) * 100.0, 1)

        total_px = float(sub.shape[0] * sub.shape[1])
        glare_px = float(np.count_nonzero(glare_mask))
        glare_pct = round((glare_px / max(1.0, total_px)) * 100.0, 2)

        has_glare = glare_pct >= 4.5
        has_low = lum_pct < 22.0
        has_obs = lum_pct < 8.0 or (lum_pct < 25.0 and float(np.std(gray)) < 3.0)

        if has_obs:
            status = "OBSTRUCTED"
        elif has_glare:
            status = "GLARE_WARNING"
        elif has_low:
            status = "LOW_LIGHT"
        else:
            status = "OPTIMAL"

        return {
            "luminance_pct": lum_pct,
            "glare_pct": glare_pct,
            "has_excessive_glare": has_glare,
            "has_low_light": has_low,
            "has_obstruction": has_obs,
            "status": status
        }

    @staticmethod
    def adjust_brightness_contrast(
        img: "np.ndarray",
        brightness: int = 0,
        contrast: float = 1.0
    ) -> "np.ndarray":
        """
        Adjusts brightness and contrast using a non-linear highlight-preserving tone curve (LUT).
        - brightness: integer offset from -100 to +100 (0 = neutral).
          Positive values lift shadows and midtones smoothly without blowing out white highlights.
          Negative values deepen midtones and text strokes to recover overexposed/washed-out documents.
        - contrast: float multiplier (1.0 = neutral). Adjusts dynamic range centered around midtones.
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img
        if brightness == 0 and abs(contrast - 1.0) < 1e-3:
            return img

        b = max(-100, min(100, int(brightness)))
        c = max(0.1, min(3.0, float(contrast)))

        # Build 256-element tone-mapping LUT (<0.1ms execution)
        x = np.arange(256, dtype=np.float32)

        # 1. Contrast adjustment centered at 128
        if abs(c - 1.0) >= 1e-3:
            x = (x - 128.0) * c + 128.0
            x = np.clip(x, 0.0, 255.0)

        # 2. Non-linear brightness curve (protects highlights from bleaching)
        if b != 0:
            norm = x / 255.0
            if b > 0:
                # Soft gamma curve lifts midtones and shadows while maintaining 255 ceiling
                gamma = 1.0 - (b / 100.0) * 0.65
                norm = np.power(norm, max(0.2, gamma))
            else:
                # Deepens midtones and faint text strokes to restore washed-out scans
                gamma = 1.0 + (abs(b) / 100.0) * 1.5
                norm = np.power(norm, gamma)
            x = norm * 255.0

        lut = np.clip(np.round(x), 0, 255).astype(np.uint8)
        return cv2.LUT(img, lut)

    @staticmethod
    def scale_image_dpi(
        img: "np.ndarray",
        target_dpi: int = 300,
        base_dpi: int = 300
    ) -> "np.ndarray":
        """
        Scales an image proportionally to match a target DPI relative to base DPI.
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img
        if target_dpi <= 0 or base_dpi <= 0 or target_dpi == base_dpi:
            return img
        scale = float(target_dpi) / float(base_dpi)
        new_w = max(1, int(img.shape[1] * scale))
        new_h = max(1, int(img.shape[0] * scale))
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
        return cv2.resize(img, (new_w, new_h), interpolation=interp)


    @staticmethod
    def auto_rotate_by_template(
        img: "np.ndarray",
        template_config: Optional[Dict[str, Any]] = None,
        default_canvas_size: Tuple[int, int] = (2400, 3200)
    ) -> Tuple["np.ndarray", int]:
        """
        Detects document orientation relative to the template's designated feature positions
        (Candidate Barcode ROI and Page Number ROI).
        Rotates image automatically to upright orientation (0°, 90°, 180°, or 270°).

        Returns:
            (oriented_image, rotation_angle_deg) where rotation_angle_deg is in [0, 90, 180, 270].
        """
        if img is None or img.size == 0 or not template_config or cv2 is None or np is None:
            return img, 0

        h, w = img.shape[:2]

        # Determine reference canvas dimensions
        p_dim_str = str(template_config.get("page_dimension") or "")
        dim_match = re.search(r'(\d+)x(\d+)', p_dim_str)
        if dim_match:
            tpl_w, tpl_h = int(dim_match.group(1)), int(dim_match.group(2))
        else:
            tpl_w, tpl_h = default_canvas_size

        # -------------------------------------------------------------
        # Technique 1: Barcode Position Alignment (Optimized with Proxy)
        # -------------------------------------------------------------
        bc_roi_str = template_config.get("barcode_dimensions")
        has_barcode = bool(template_config.get("has_barcode", True))
        
        try:
            from services.barcode_reader import BarcodeReader
            parsed_bc_roi = BarcodeReader.parse_roi(bc_roi_str) if bc_roi_str else None
        except Exception:
            parsed_bc_roi = None

        bc_pos_val = template_config.get("barcode_position") or template_config.get("barcode_availability")
        if has_barcode and (parsed_bc_roi or bc_pos_val):
            try:
                from services.barcode_reader import BarcodeReader
                # Fast downscaled proxy for barcode detection (10x faster than full 4K decoding)
                max_dim = max(h, w)
                if max_dim > 1000:
                    scale = 1000.0 / float(max_dim)
                    proxy = cv2.resize(img, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
                    inv_scale = 1.0 / scale
                else:
                    proxy = img
                    inv_scale = 1.0

                barcode_matches = BarcodeReader._decode_frame(proxy)
                if barcode_matches:
                    bc = barcode_matches[0]
                    bx, by, bw_d, bh_d = bc["rect"]
                    bc_cx = (bx + bw_d / 2.0) * inv_scale
                    bc_cy = (by + bh_d / 2.0) * inv_scale

                    if parsed_bc_roi:
                        tx, ty, tw, th = parsed_bc_roi
                        target_norm_x = (tx + tw / 2.0) / float(tpl_w)
                        target_norm_y = (ty + th / 2.0) / float(tpl_h)
                    else:
                        avail = str(bc_pos_val or "top-right").lower()
                        target_norm_x = 0.8 if "right" in avail else (0.2 if "left" in avail else 0.5)
                        target_norm_y = 0.85 if "bottom" in avail else 0.15

                    candidates = [
                        (0, bc_cx / float(w), bc_cy / float(h)),
                        (90, (float(h) - bc_cy) / float(h), bc_cx / float(w)),
                        (180, (float(w) - bc_cx) / float(w), (float(h) - bc_cy) / float(h)),
                        (270, bc_cy / float(h), (float(w) - bc_cx) / float(w))
                    ]

                    best_angle = 0
                    min_dist_sq = float("inf")
                    for angle, nx, ny in candidates:
                        dist_sq = (nx - target_norm_x) ** 2 + (ny - target_norm_y) ** 2
                        if dist_sq < min_dist_sq:
                            min_dist_sq = dist_sq
                            best_angle = angle

                    if best_angle != 0:
                        logger.info(f"Auto-rotated {best_angle}° based on template barcode position alignment.")
                        if best_angle == 90:
                            return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE), 90
                        elif best_angle == 180:
                            return cv2.rotate(img, cv2.ROTATE_180), 180
                        elif best_angle == 270:
                            return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
            except Exception as e:
                logger.warning(f"Barcode template rotation check failed: {e}")

        # -------------------------------------------------------------
        # Technique 2: Page Number OCR Alignment (Disabled)
        # Note: Overhead document scanners have fixed camera orientation.
        # Running speculative OCR to rotate 180° caused random inverted flips
        # when noise or header text matched digit OCR. Orientation is strictly
        # controlled by camera mount or explicit manual operator rotation.
        # -------------------------------------------------------------
        return img, 0

    @staticmethod
    def auto_rotate_for_template(
        img: "np.ndarray",
        template_config: Optional[Dict[str, Any]] = None,
        target_page_num: Optional[int] = None,
        default_canvas_size: Tuple[int, int] = (2400, 3200),
    ) -> "np.ndarray":
        """Convenience wrapper aligning image orientation to the template and returning the image."""
        oriented, _ = CZURImageProcessor.auto_rotate_by_template(
            img,
            template_config=template_config,
            default_canvas_size=default_canvas_size,
        )
        return oriented

    @staticmethod
    def enforce_orientation(img: "np.ndarray", orientation: str = "auto") -> "np.ndarray":
        """
        Adjusts image orientation to match target orientation ('portrait', 'landscape', or 'auto').
        - 'portrait': ensures height >= width. If image is landscape (width > height), rotates 90° clockwise.
        - 'landscape': ensures width >= height. If image is portrait (height > width), rotates 90° clockwise.
        - 'auto' / 'original' / 'as_clicked': leaves image orientation unchanged (as it was captured/clicked).
        """
        if img is None or orientation in (None, "", "auto", "original", "as-is", "as_clicked"):
            return img
        if cv2 is None:
            return img

        h, w = img.shape[:2]
        norm_orient = str(orientation).strip().lower()
        if norm_orient in ("auto", "original", "as-is", "as_clicked"):
            return img
        elif norm_orient == "portrait" and w > h:
            return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
        elif norm_orient == "landscape" and h > w:
            return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
        return img

    @staticmethod
    def process_scanned_image(
        image_input,
        color_mode: str = ColorMode.COLOR_ENHANCED,
        remove_fingers: bool = True,
        auto_deskew: bool = True,
        auto_crop: bool = True,
        flatten_curve: bool = False,
        template_config: Optional[Dict[str, Any]] = None,
        auto_rotate_template: bool = False,
        orientation: str = "auto",
        brightness: int = 0,
        target_dpi: Optional[int] = None
    ):
        """
        Main processing pipeline for a single captured page.
        Input can be file path (str) or numpy ndarray (BGR).
        Returns processed numpy ndarray (BGR).
        """
        if cv2 is None or np is None:
            raise RuntimeError("OpenCV (cv2) and numpy are required for image processing.")

        if isinstance(image_input, str):
            img = cv2.imread(image_input)
            if img is None:
                # Handle unicode paths
                img = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(image_input, np.ndarray):
            img = image_input.copy()
        else:
            raise ValueError("Unsupported image input type")

        if img is None:
            raise ValueError("Failed to load image for processing")

        # Step 0a: Target Orientation Pre-alignment (Portrait / Landscape)
        if orientation and orientation != "auto":
            img = CZURImageProcessor.enforce_orientation(img, orientation)

        # Step 0b: Template-Driven Auto-Orientation (0°, 90°, 180°, 270°)
        if auto_rotate_template and template_config:
            img, _ = CZURImageProcessor.auto_rotate_by_template(img, template_config)

        # Step 1: Finger / Thumb Removal (if enabled)
        if remove_fingers:
            img = CZURImageProcessor.remove_finger_cots(img)

        # Step 2: Book Curve Flattening (if enabled)
        if flatten_curve:
            img = CZURImageProcessor.flatten_book_curve(img)

        # Step 3: Auto Deskew (if enabled)
        if auto_deskew:
            img = CZURImageProcessor.auto_deskew_image(img)

        # Step 4: Auto Crop Borders (if enabled)
        if auto_crop:
            img = CZURImageProcessor.auto_crop_page(img)

        # Step 5: Enforce final target orientation (ensures deskew/crop didn't alter aspect ratio)
        if orientation and orientation != "auto":
            img = CZURImageProcessor.enforce_orientation(img, orientation)

        # Step 6: Color Filter Pipeline
        img = CZURImageProcessor.apply_color_filter(img, color_mode)

        # Step 7: Brightness & Contrast Adjustment
        if brightness != 0:
            img = CZURImageProcessor.adjust_brightness_contrast(img, brightness=brightness)

        # Step 8: Optional Target DPI Rescaling
        if target_dpi and target_dpi > 0 and target_dpi != 300:
            img = CZURImageProcessor.scale_image_dpi(img, target_dpi=target_dpi, base_dpi=300)

        return img

    # Direct compatibility alias for document scan processing
    process_document_image = process_scanned_image

    # -------------------------------------------------------------
    # Document Scan Quality Enhancement & Color Filters
    # -------------------------------------------------------------
    @staticmethod
    def enhance_document_color(
        img: "np.ndarray",
        white_level: int = 218,
        black_level: int = 20,
        boost_color: bool = True,
        sharpen: bool = True,
        gentle_mode: bool = False
    ) -> "np.ndarray":
        """
        CZUR Commercial In-Built Scanner Quality Enhancement Pipeline (High-Clarity Document Processing):
        1. Estimates neutral luminance background illumination using morphological spatial filter.
           Uses a single-channel illumination map across BGR channels to completely eliminate chromatic
           divergence, orange tones, green halos, and color fringing.
        2. Neutralizes shadows and ambient lighting gradients via neutral 3-channel division.
           Preserves 100% of authentic original color ratios without any orange or yellow color shifts.
        3. Levels paper background to pristine clean 255 pure white across the entire page, eliminating
           all dingy gray shadows, paper wrinkles, and background noise.
        4. Deepens dark text strokes, Hindi/English characters, OMR bubble outlines, and table grid lines
           for maximum legibility and high contrast.
        5. Preserves authentic ink colors (pink headers, red seals, blue signatures) with vibrant clarity.
        6. Applies high-clarity edge-preserving unsharp masking for razor-sharp readability without noise ringing.
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img

        if len(img.shape) == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

        h, w = img.shape[:2]

        # Multi-scale acceleration: stride + 400px proxy keeps low-frequency illumination estimation <5ms
        max_dim = max(h, w)
        if max_dim > 800:
            step = max(1, max_dim // 800)
            img_sub = img[::step, ::step]
        else:
            img_sub = img

        sh_s, sw_s = img_sub.shape[:2]
        scale = 400.0 / max(sh_s, sw_s) if max(sh_s, sw_s) > 400 else 1.0
        if scale < 1.0:
            small = cv2.resize(img_sub, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        else:
            small = img_sub.copy()

        # Protect flat synthetic frames / uniform calibration textures
        if float(np.std(small)) < 4.0:
            return img

        sh, sw = small.shape[:2]
        min_sm = max(3, min(sh, sw))
        # 1. Multi-channel illumination estimation in one 3-channel SIMD pass
        k_size = max(15, (min_sm // 16) | 1)
        if k_size >= min_sm:
            k_size = max(3, (min_sm - 1) | 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k_size, k_size))
        k_med = min(13, max(3, (min_sm - 1) | 1))
        k_blur = min(15, max(3, (min_sm - 1) | 1))

        bg_sm = cv2.dilate(small, kernel)
        bg_sm = cv2.medianBlur(bg_sm, k_med)
        bg_sm = cv2.GaussianBlur(bg_sm, (k_blur, k_blur), 0)
        np.maximum(bg_sm, 25, out=bg_sm)
        bg_full = cv2.resize(bg_sm, (w, h), interpolation=cv2.INTER_LINEAR)

        # Divide directly in uint8 3-channel SIMD to neutralize ambient casts & shadows
        norm = cv2.divide(img, bg_full, scale=255.0, dtype=cv2.CV_8U)

        # 2. Fast SIMD LUT tone mapping in uint8 HSV (avoids 4x float32 conversion & boolean scatter)
        v_lut, s_scale_lut, s_ink_lut = CZURImageProcessor._get_enhance_luts(gentle_mode, boost_color)
        hsv = cv2.cvtColor(norm, cv2.COLOR_BGR2HSV)
        h_c, s_c, v_c = cv2.split(hsv)

        v_hi = 225 if not gentle_mode else 234
        v_lo = 195 if not gentle_mode else 210
        s_th = 42 if not gentle_mode else 34
        text_ceiling = 174 if not gentle_mode else 159

        # Neutralize low-saturation warm amber/yellow paper tint without touching colored ink
        mask_warm = cv2.inRange(hsv, (10, 0, 185), (36, 55, 255))
        mask_low_s = cv2.compare(s_c, s_th, cv2.CMP_LT)
        mask_pure = cv2.bitwise_and(mask_low_s, cv2.compare(v_c, v_hi, cv2.CMP_GE))
        mask_trans = cv2.bitwise_and(mask_low_s, cv2.inRange(v_c, v_lo, v_hi - 1))
        mask_dark_mid_s = cv2.inRange(hsv, (0, s_th, 0), (180, 74, text_ceiling))
        mask_v_map = cv2.bitwise_or(mask_low_s, mask_dark_mid_s)

        v_mapped = cv2.LUT(v_c, v_lut)
        s_scale = cv2.LUT(v_c, s_scale_lut)

        # Authentic ink saturation boost (only when boost_color=True)
        if boost_color:
            s_ink = cv2.LUT(s_c, s_ink_lut)
            mask_ink_h = cv2.bitwise_or(cv2.compare(h_c, 8, cv2.CMP_LT), cv2.compare(h_c, 40, cv2.CMP_GE))
            mask_ink_s = cv2.bitwise_or(
                cv2.compare(s_c, 45, cv2.CMP_GE),
                cv2.bitwise_and(cv2.compare(s_c, 25, cv2.CMP_GE), cv2.compare(v_c, 205, cv2.CMP_LT))
            )
            mask_ink = cv2.bitwise_and(mask_ink_h, mask_ink_s)
            cv2.copyTo(s_ink, mask_ink, s_c)

        # Smooth transition saturation attenuation on near-white shaded paper
        s_att = cv2.multiply(s_c, s_scale, scale=1.0 / 255.0)
        cv2.copyTo(s_att, mask_trans, s_c)

        # Apply dark-stroke deepening + paper transition + pure paper V mapping
        cv2.copyTo(v_mapped, mask_v_map, v_c)

        # Force pure paper and warm amber stains to pristine 255 white / 0 saturation
        mask_pure_or_warm = cv2.bitwise_or(mask_pure, mask_warm)
        cv2.bitwise_or(v_c, mask_pure_or_warm, dst=v_c)
        cv2.bitwise_and(s_c, cv2.bitwise_not(mask_pure_or_warm), dst=s_c)

        clean = cv2.cvtColor(cv2.merge([h_c, s_c, v_c]), cv2.COLOR_HSV2BGR)

        # 3. High-clarity unsharp masking (cv2.addWeighted saturates uint8 natively)
        if sharpen:
            amount = 1.40 if not gentle_mode else 1.25
            sigma = 1.3 if not gentle_mode else 1.0
            blurred = cv2.GaussianBlur(clean, (0, 0), sigmaX=sigma)
            clean = cv2.addWeighted(clean, amount, blurred, 1.0 - amount, 0)

        return clean

    @staticmethod
    def apply_color_filter(img: "np.ndarray", mode: str) -> "np.ndarray":
        if mode in ("raw_camera", "raw_sensor", "unprocessed"):
            return img

        elif mode == ColorMode.ORIGINAL:
            # Authentic Natural Color Scan Processing:
            # Preserves 100% natural ink colors, subtle paper tones, and authentic contrast
            # with gentle illumination leveling and zero white-point bleaching
            return CZURImageProcessor.enhance_document_color(
                img,
                boost_color=False,
                sharpen=True,
                gentle_mode=True
            )

        elif mode in (ColorMode.COLOR_ENHANCED, "scan_quality", "clean_color"):
            # Professional Scanner Quality: Pristine white paper background, shadow elimination,
            # and high-contrast, stroke-deepened ink legibility
            return CZURImageProcessor.enhance_document_color(
                img,
                boost_color=True,
                sharpen=True,
                gentle_mode=False
            )

        elif mode == ColorMode.GRAYSCALE:
            enhanced = CZURImageProcessor.enhance_document_color(img, boost_color=False, sharpen=True, gentle_mode=False)
            gray = cv2.cvtColor(enhanced, cv2.COLOR_BGR2GRAY)
            # Enhance grayscale contrast
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            gray = clahe.apply(gray)
            return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

        elif mode == ColorMode.DOCUMENT_BW:
            # Clean B&W document binarization with full shadow removal and stroke preservation
            enhanced = CZURImageProcessor.enhance_document_color(img, boost_color=False, sharpen=True, gentle_mode=False)
            gray = cv2.cvtColor(enhanced, cv2.COLOR_BGR2GRAY)
            bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 10)
            return cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)

        elif mode == ColorMode.STAMP_PRESERVE:
            # Preserves red / blue stamps while making document text clean B&W
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            lower_red1 = np.array([0, 70, 50])
            upper_red1 = np.array([10, 255, 255])
            lower_red2 = np.array([170, 70, 50])
            upper_red2 = np.array([180, 255, 255])
            mask_r1 = cv2.inRange(hsv, lower_red1, upper_red1)
            mask_r2 = cv2.inRange(hsv, lower_red2, upper_red2)
            stamp_mask = cv2.bitwise_or(mask_r1, mask_r2)

            enhanced = CZURImageProcessor.enhance_document_color(img, boost_color=False, sharpen=True, gentle_mode=False)
            gray = cv2.cvtColor(enhanced, cv2.COLOR_BGR2GRAY)
            bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 10)
            base_bw = cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)

            result = base_bw.copy()
            stamp_indices = np.where(stamp_mask > 0)
            result[stamp_indices] = img[stamp_indices]
            return result

        return img

    # -------------------------------------------------------------
    # Finger / Thumb Cot Removal
    # -------------------------------------------------------------
    @staticmethod
    def remove_finger_cots(img: "np.ndarray") -> "np.ndarray":
        """
        Detects finger cots (standard CZUR yellow/orange silicone tips) or fingers
        near page borders and inpaints them with local background.
        Optimized with fast-path margin check to skip when no fingers exist.
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img

        h, w = img.shape[:2]
        margin_x = int(w * 0.22)
        margin_y = int(h * 0.15)

        # Fast proxy check: downsample to check if finger candidate pixels exist in margins
        max_dim = max(h, w)
        if max_dim > 400:
            scale_p = 400.0 / float(max_dim)
            small_p = cv2.resize(img, (0, 0), fx=scale_p, fy=scale_p, interpolation=cv2.INTER_LINEAR)
        else:
            scale_p = 1.0
            small_p = img

        sh, sw = small_p.shape[:2]
        sm_x = int(sw * 0.22)
        sm_y = int(sh * 0.15)

        hsv_s = cv2.cvtColor(small_p, cv2.COLOR_BGR2HSV)
        lower_yellow = np.array([18, 90, 90])
        upper_yellow = np.array([35, 255, 255])
        yellow_mask_s = cv2.inRange(hsv_s, lower_yellow, upper_yellow)

        lower_skin = np.array([0, 30, 60])
        upper_skin = np.array([20, 180, 255])
        skin_mask_s = cv2.inRange(hsv_s, lower_skin, upper_skin)
        finger_mask_s = cv2.bitwise_or(yellow_mask_s, skin_mask_s)

        border_mask_s = np.zeros((sh, sw), dtype=np.uint8)
        border_mask_s[:, :sm_x] = 255
        border_mask_s[:, sw - sm_x:] = 255
        border_mask_s[:sm_y, :] = 255
        border_mask_s[sh - sm_y:, :] = 255

        valid_s = cv2.bitwise_and(finger_mask_s, border_mask_s)
        # Fast exit if under 15 candidate pixels in the downscaled margin
        if cv2.countNonZero(valid_s) < 15:
            return img

        # Candidate pixels found — proceed with full resolution mask & inpainting
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        yellow_mask = cv2.inRange(hsv, lower_yellow, upper_yellow)
        skin_mask = cv2.inRange(hsv, lower_skin, upper_skin)
        finger_mask = cv2.bitwise_or(yellow_mask, skin_mask)

        border_mask = np.zeros((h, w), dtype=np.uint8)
        border_mask[:, :margin_x] = 255
        border_mask[:, w - margin_x:] = 255
        border_mask[:margin_y, :] = 255
        border_mask[h - margin_y:, :] = 255

        valid_finger_mask = cv2.bitwise_and(finger_mask, border_mask)

        # Morphological filter to remove isolated noise pixels
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        valid_opened = cv2.morphologyEx(valid_finger_mask, cv2.MORPH_OPEN, kernel)
        valid_finger_mask = cv2.dilate(valid_opened, kernel, iterations=2)

        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(valid_finger_mask)
        inpaint_mask = np.zeros((h, w), dtype=np.uint8)
        gray_full = None
        edges_full = None
        ycrcb_full = None

        for i in range(1, num_labels):
            area = stats[i, cv2.CC_STAT_AREA]
            if 300 < area < (w * h * 0.08):
                # Verify real skin/cot vs printed pink/red OMR bubbles & form lines near margins
                x, y, wb, hb = [int(stats[i, k]) for k in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP, cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT)]
                roi_blob = (labels[y:y + hb, x:x + wb] == i)
                core_mask = (valid_opened[y:y + hb, x:x + wb] > 0) & roi_blob
                core_area = int(np.count_nonzero(core_mask))
                if core_area < 250:
                    continue
                cot_frac = float(np.mean(yellow_mask[y:y + hb, x:x + wb][core_mask] > 0))
                if cot_frac < 0.30:
                    if gray_full is None:
                        gray_full = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                        edges_full = cv2.Canny(gray_full, 50, 150)
                        ycrcb_full = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
                    roi_ycrcb = ycrcb_full[y:y + hb, x:x + wb]
                    cr = roi_ycrcb[:, :, 1][core_mask].astype(np.int16)
                    cb = roi_ycrcb[:, :, 2][core_mask].astype(np.int16)
                    skin_chroma_frac = float(np.mean(((cr - cb) >= 18) & (cr >= 136) & (cb <= 125)))
                    if skin_chroma_frac < 0.35:
                        continue
                    edge_dens = float(np.mean(edges_full[y:y + hb, x:x + wb][core_mask] > 0))
                    if edge_dens >= 0.14:
                        continue
                inpaint_mask[labels == i] = 255

        if np.count_nonzero(inpaint_mask) > 0:
            return cv2.inpaint(img, inpaint_mask, inpaintRadius=4, flags=cv2.INPAINT_TELEA)

        return img

    # -------------------------------------------------------------
    # Book Curve Flattening / Dewarping
    # -------------------------------------------------------------
    @staticmethod
    def flatten_book_curve(img: "np.ndarray") -> "np.ndarray":
        """
        Cylindrical book dewarping using cached fixed-point remap tables.
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img
        h, w = img.shape[:2]
        if h < 2 or w < 2:
            return img

        map1, map2 = CZURImageProcessor._get_flatten_maps(h, w, curve_factor=0.08)
        return cv2.remap(img, map1, map2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    # -------------------------------------------------------------
    # Auto Deskew
    # -------------------------------------------------------------
    @staticmethod
    def auto_deskew_image(img: "np.ndarray") -> "np.ndarray":
        """
        Detect text line slant angle and rotate image to be perfectly horizontal.
        Optimized with downsampled proxy estimation (5x faster, sub-pixel accuracy).
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img

        h, w = img.shape[:2]
        max_dim = max(h, w)
        if max_dim > 700:
            scale = 700.0 / float(max_dim)
            small = cv2.resize(img, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
        else:
            scale = 1.0
            small = img

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 8)

        coords = np.column_stack(np.where(thresh > 0))
        if len(coords) < 60:
            return img

        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        elif angle > 45:
            angle = 90 - angle
        else:
            angle = -angle

        # If angle is negligible (< 0.2 deg) or an outlier (> 25 deg), do not rotate
        if abs(angle) < 0.2 or abs(angle) > 25.0:
            return img

        center = (w // 2, h // 2)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(img, matrix, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return rotated

    @staticmethod
    def _compute_paper_foreground_mask(small_bgr: "np.ndarray") -> "np.ndarray":
        """
        Builds a binary foreground mask separating light/printed paper sheets from both
        black scanning mats and warm wooden tabletop backgrounds.
        """
        gray = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        otsu_val, otsu_mask = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        b_ch, g_ch, r_ch = cv2.split(small_bgr)
        hsv = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2HSV)
        sat = hsv[:, :, 1]
        val = hsv[:, :, 2]

        warm_diff = r_ch.astype(np.int16) - b_ch.astype(np.int16)
        border_band = np.concatenate([
            gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]
        ])
        border_med = float(np.median(border_band)) if border_band.size else float(np.median(gray))

        is_wood_or_dark_bg = (border_med < 155.0)
        if is_wood_or_dark_bg:
            warm_wood = (warm_diff > 24) & (sat > 45) & (val < 185)
            paper_min_v = max(int(otsu_val), int(min(155.0, border_med + 22.0)))
            paper_mask = ((val >= paper_min_v) | ((sat <= 55) & (val >= 115))) & (~warm_wood)
            mask = np.where(paper_mask, np.uint8(255), np.uint8(0))
        else:
            mask = otsu_mask

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
        return mask

    @staticmethod
    def _measure_document_presence(img: "np.ndarray") -> Tuple[bool, float, Optional[Tuple[int, int, int, int]]]:
        """
        Determines whether a frame/half contains an actual document/booklet page vs empty background.
        Returns (has_document, doc_area_ratio, (x1, y1, x2, y2) in original coords).
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return False, 0.0, None

        h, w = img.shape[:2]
        if h < 20 or w < 20:
            return False, 0.0, None

        max_dim = max(h, w)
        scale = 400.0 / float(max_dim) if max_dim > 400 else 1.0
        small = cv2.resize(img, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR) if scale < 1.0 else img
        sh, sw = small.shape[:2]
        small_area = float(sh * sw)

        mask = CZURImageProcessor._compute_paper_foreground_mask(small)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return False, 0.0, None

        max_c = max(contours, key=cv2.contourArea)
        area_ratio = float(cv2.contourArea(max_c)) / small_area
        if area_ratio < 0.16:
            return False, area_ratio, None

        c_mask = np.zeros((sh, sw), dtype=np.uint8)
        cv2.drawContours(c_mask, [max_c], -1, 255, -1)
        b_ch, g_ch, r_ch = cv2.split(small)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        val_in = hsv[:, :, 2][c_mask > 0]
        sat_in = hsv[:, :, 1][c_mask > 0]
        warm_in = (r_ch.astype(np.int16) - b_ch.astype(np.int16))[c_mask > 0]

        mean_v = float(np.mean(val_in)) if val_in.size else 0.0
        warm_frac = float(np.mean((warm_in > 28) & (sat_in > 55) & (val_in < 180))) if warm_in.size else 0.0
        if warm_frac > 0.65 and mean_v < 155.0:
            return False, area_ratio, None
        if mean_v < 85.0:
            return False, area_ratio, None

        sx, sy, scw, sch = cv2.boundingRect(max_c)
        inv = 1.0 / scale
        return True, area_ratio, (int(sx * inv), int(sy * inv), int((sx + scw) * inv), int((sy + sch) * inv))

    # -------------------------------------------------------------
    # Auto Crop Page (Paper vs Black Mat / Wooden Desk)
    # -------------------------------------------------------------
    @staticmethod
    def auto_crop_page(img: "np.ndarray", margin: int = 15) -> "np.ndarray":
        """
        Find document bounding box against black scanning mat or wooden table background and crop.
        Optimized via downsampled proxy contour detection.
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img

        h, w = img.shape[:2]
        max_dim = max(h, w)
        if max_dim > 600:
            scale = 600.0 / float(max_dim)
            small = cv2.resize(img, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
        else:
            scale = 1.0
            small = img

        mask = CZURImageProcessor._compute_paper_foreground_mask(small)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return img

        max_contour = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(max_contour)
        if area < (small.shape[0] * small.shape[1] * 0.08):
            return img

        sx, sy, scw, sch = cv2.boundingRect(max_contour)
        inv = 1.0 / scale
        x1 = max(0, int(sx * inv) - margin)
        y1 = max(0, int(sy * inv) - margin)
        x2 = min(w, int((sx + scw) * inv) + margin)
        y2 = min(h, int((sy + sch) * inv) + margin)

        if (x2 - x1) < (w * 0.22) or (y2 - y1) < (h * 0.28):
            return img

        return img[y1:y2, x1:x2]

    # -------------------------------------------------------------
    # Split Facing Book Pages (Left & Right) with Empty-Half Filtering
    # -------------------------------------------------------------
    @staticmethod
    def split_facing_pages(img: "np.ndarray") -> Tuple["np.ndarray", "np.ndarray"]:
        """
        Splits an open book capture into Left Page and Right Page along the center partition.
        """
        h, w = img.shape[:2]
        mid_x = w // 2

        # Left page: [0 : mid_x]
        left_img = img[:, :mid_x]
        # Right page: [mid_x : w]
        right_img = img[:, mid_x:]

        left_clean = CZURImageProcessor.auto_crop_page(left_img)
        right_clean = CZURImageProcessor.auto_crop_page(right_img)

        return left_clean, right_clean

    @staticmethod
    def select_populated_split_halves(
        img: "np.ndarray",
        crop_background: bool = True,
    ) -> List[Tuple[str, "np.ndarray"]]:
        """
        Splits frame along the center vertical partition into Left & Right halves, crops
        background on each populated half, and discards an empty table/mat half when only
        one flat/cover page is placed on a single side of the divider.
        """
        if img is None or img.size == 0:
            return []
        h, w = img.shape[:2]
        mid_x = w // 2
        left_raw = img[:, :mid_x]
        right_raw = img[:, mid_x:]

        has_l, ratio_l, _ = CZURImageProcessor._measure_document_presence(left_raw)
        has_r, ratio_r, _ = CZURImageProcessor._measure_document_presence(right_raw)

        if has_l and not has_r:
            return [("left", CZURImageProcessor.auto_crop_page(left_raw) if crop_background else left_raw)]
        if has_r and not has_l:
            return [("right", CZURImageProcessor.auto_crop_page(right_raw) if crop_background else right_raw)]
        if has_l and has_r:
            if ratio_l >= 0.40 and ratio_r < 0.20:
                return [("left", CZURImageProcessor.auto_crop_page(left_raw) if crop_background else left_raw)]
            if ratio_r >= 0.40 and ratio_l < 0.20:
                return [("right", CZURImageProcessor.auto_crop_page(right_raw) if crop_background else right_raw)]
            return [
                ("left", CZURImageProcessor.auto_crop_page(left_raw) if crop_background else left_raw),
                ("right", CZURImageProcessor.auto_crop_page(right_raw) if crop_background else right_raw),
            ]

        return [
            ("left", CZURImageProcessor.auto_crop_page(left_raw) if crop_background else left_raw),
            ("right", CZURImageProcessor.auto_crop_page(right_raw) if crop_background else right_raw),
        ]

    # -------------------------------------------------------------
    # Image Clarity & Audio Beep Utilities
    # -------------------------------------------------------------
    @staticmethod
    def calculate_clarity(img: "np.ndarray") -> float:
        """
        Calculates image sharpness and clarity using variance of Laplacian.
        Higher values indicate sharp, in-focus frames without motion blur.
        """
        if img is None or cv2 is None:
            return 0.0
        h, w = img.shape[:2]
        if h < 20 or w < 20:
            return 0.0
        # Use center 70% to measure document focus without scanner border noise
        crop = img[int(h * 0.15):int(h * 0.85), int(w * 0.15):int(w * 0.85)]
        if crop.size == 0:
            crop = img
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if len(crop.shape) == 3 else crop
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())

    @staticmethod
    def play_scan_beep(frequency: int = 1200, duration_ms: int = 120):
        """
        Plays an audible confirmation beep on document scan in a non-blocking background thread.
        Uses Windows native winsound.Beep with fallback to QApplication.beep().
        """
        def _beep():
            try:
                import winsound
                winsound.Beep(frequency, duration_ms)
            except Exception:
                try:
                    from PyQt6.QtWidgets import QApplication
                    QApplication.beep()
                except Exception:
                    pass

        threading.Thread(target=_beep, daemon=True).start()

    # -------------------------------------------------------------
    # Auto Page-Turn & Hand Detection
    # -------------------------------------------------------------
    @staticmethod
    def detect_hand_present(frame: "np.ndarray", min_blob_px: int = 500) -> Tuple[bool, str, int]:
        """
        Intelligent Hand & Finger Detection for Auto-Scan.
        Detects if a human hand, fingers, or silicone finger cots are resting on or
        obstructing the document area.

        Uses dual-color space analysis (YCrCb chrominance difference + HSV skin/cot range),
        document envelope localization, and margin filtering to prevent false positives on:
        - Polished wooden tables / dark background desks
        - Printed pink/red ruled lines and watermark stamps
        - Handwriting and text

        Returns:
            (hand_detected: bool, description: str, max_blob_area: int)
        """
        if frame is None or frame.size == 0 or cv2 is None or np is None:
            return False, "No frame", 0

        h, w = frame.shape[:2]
        # Fast 320x240 proxy for real-time responsiveness (<2ms)
        sh, sw = 240, 320
        small = cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_LINEAR)

        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        ycrcb = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)

        # 1. Document presence check in central scanning zone (central 70% of frame):
        # Booklets and paper sheets have high luminance and low-to-moderate saturation
        paper_mask = (hsv[:, :, 2] >= 105) & (hsv[:, :, 1] <= 85)
        cx1, cx2 = int(0.15 * sw), int(0.85 * sw)  # x in [48, 272]
        cy1, cy2 = int(0.12 * sh), int(0.88 * sh)  # y in [28, 211]
        center_paper = paper_mask[cy1:cy2, cx1:cx2]
        center_paper_ratio = np.count_nonzero(center_paper) / float(center_paper.size)

        # If no document is placed on the scanning bed (< 30% paper in center), no hand on document
        has_document = (center_paper_ratio >= 0.30)
        if not has_document:
            return False, "No document on scanning bed", 0

        # Build document envelope
        k_doc = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
        p_closed = cv2.morphologyEx(paper_mask.astype(np.uint8) * 255, cv2.MORPH_CLOSE, k_doc)
        contours, _ = cv2.findContours(p_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        doc_mask = np.zeros((sh, sw), dtype=np.uint8)
        large_c = [c for c in contours if cv2.contourArea(c) > (sw * sh * 0.10)]
        if large_c:
            all_pts = np.vstack(large_c)
            hull = cv2.convexHull(all_pts)
            cv2.drawContours(doc_mask, [hull], -1, 255, -1)
        else:
            doc_mask[cy1:cy2, cx1:cx2] = 255

        # 2. Human skin chrominance isolation in YCrCb:
        # Human skin has strong red chrominance excess over blue: Cr >= 138 and (Cr - Cb) >= 20
        Cr = ycrcb[:, :, 1].astype(np.int16)
        Cb = ycrcb[:, :, 2].astype(np.int16)
        skin_diff = (Cr - Cb) >= 20
        skin_range = (Cr >= 138) & (Cr <= 178) & (Cb >= 80) & (Cb <= 122)
        skin_ycrcb = (skin_diff & skin_range).astype(np.uint8) * 255

        # Skin hue range in HSV (0-24 deg and 172-180 deg)
        m_hsv1 = cv2.inRange(hsv, np.array([0, 48, 48], dtype=np.uint8), np.array([24, 245, 245], dtype=np.uint8))
        m_hsv2 = cv2.inRange(hsv, np.array([172, 48, 48], dtype=np.uint8), np.array([180, 245, 245], dtype=np.uint8))
        m_hsv = cv2.bitwise_or(m_hsv1, m_hsv2)
        skin = cv2.bitwise_and(skin_ycrcb, m_hsv)

        # CZUR silicone finger cot mask (standard yellow/orange tips)
        m_cot = cv2.inRange(hsv, np.array([18, 90, 90], dtype=np.uint8), np.array([35, 255, 255], dtype=np.uint8))
        hand_candidates = cv2.bitwise_or(skin, m_cot)

        # Morphological opening (7x7 ellipse) completely removes printed ruled lines, handwriting, stamps
        kernel_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        opened = cv2.morphologyEx(hand_candidates, cv2.MORPH_OPEN, kernel_open)

        # Morphological closing (9x9 ellipse) joins palm and finger contours into a solid cluster
        kernel_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        closed = cv2.morphologyEx(opened, cv2.MORPH_CLOSE, kernel_close)

        num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(closed)
        max_hand_blob = 0
        margin_x = int(0.14 * sw)  # 45 px outer margin
        edges = None
        lap_map = None

        for i in range(1, num_labels):
            area = stats[i, cv2.CC_STAT_AREA]
            if area < min_blob_px:
                continue
            x = stats[i, cv2.CC_STAT_LEFT]
            y = stats[i, cv2.CC_STAT_TOP]
            w_box = stats[i, cv2.CC_STAT_WIDTH]
            h_box = stats[i, cv2.CC_STAT_HEIGHT]
            cx, cy = centroids[i]

            # Rule A: Ignore static outer margin strips (e.g. wooden table visible on left/right frame borders)
            is_left_margin_strip = (x <= 6) and ((x + w_box) < (margin_x + 10))
            is_right_margin_strip = ((x + w_box) >= (sw - 6)) and (x > (sw - margin_x - 10))
            if is_left_margin_strip or is_right_margin_strip:
                continue

            # Rule B: Centroid must be inside the active document scanning zone
            if cx < margin_x or cx > (sw - margin_x):
                continue

            # Rule C: Overlap with document area
            blob_mask = (labels == i)
            overlap_px = np.count_nonzero(blob_mask & (doc_mask > 0))
            if overlap_px < 600 or (overlap_px / float(area)) < 0.40:
                continue

            # Rule D: Reject high-frequency printed form/OMR bubble grids whose pink/red ink
            # sits in skin chroma range (e.g. VKSU OMR sheets) but lacks smooth skin interior.
            cot_overlap = np.count_nonzero(blob_mask & (m_cot > 0))
            if cot_overlap < (0.30 * area):
                if edges is None:
                    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                    edges = cv2.Canny(gray, 50, 150)
                    lap_map = cv2.Laplacian(gray, cv2.CV_64F)
                blob_u8 = blob_mask.astype(np.uint8) * 255
                interior = cv2.erode(blob_u8, np.ones((5, 5), dtype=np.uint8)) > 0
                if np.count_nonzero(interior) < 40:
                    interior = cv2.erode(blob_u8, np.ones((3, 3), dtype=np.uint8)) > 0
                if np.any(interior):
                    int_edge_dens = float(np.mean(edges[interior] > 0))
                    int_lap_var = float(np.var(lap_map[interior]))
                    if int_edge_dens >= 0.20 or (int_edge_dens >= 0.15 and int_lap_var >= 3500.0):
                        continue

            if area > max_hand_blob:
                max_hand_blob = area

        hand_detected = (max_hand_blob >= min_blob_px)
        ratio = max_hand_blob / float(sw * sh)
        desc = f"Hand/fingers on page ({ratio * 100:.1f}%)" if hand_detected else "No hands on document"
        return hand_detected, desc, max_hand_blob

    @staticmethod
    def detect_object_or_hand(frame: "np.ndarray") -> Tuple[bool, str, str, int]:
        """
        Detects if ANY human hand/fingers OR solid foreign object (e.g. phone, pen,
        wallet, mug, dark obstruction) is resting on or covering the document.

        Returns:
            (detected: bool, kind: str ['hand' | 'object' | 'none'], description: str, area_px: int)
        """
        if frame is None or frame.size == 0 or cv2 is None or np is None:
            return False, "none", "No frame", 0

        # 1. Standard hand / finger / silicone cot check
        has_hand, hand_desc, hand_area = CZURImageProcessor.detect_hand_present(frame)
        if has_hand:
            return True, "hand", hand_desc, int(hand_area)

        sh, sw = 240, 320
        small = cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_LINEAR)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        ycrcb = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)

        cx1, cx2 = int(0.15 * sw), int(0.85 * sw)
        cy1, cy2 = int(0.12 * sh), int(0.88 * sh)

        # 2. Large hand/arm covering most of the scan bed (only when < 30% paper remains visible)
        paper_mask = (hsv[:, :, 2] >= 105) & (hsv[:, :, 1] <= 85)
        center_paper_ratio = np.count_nonzero(paper_mask[cy1:cy2, cx1:cx2]) / float((cy2 - cy1) * (cx2 - cx1))

        if center_paper_ratio < 0.30:
            Cr = ycrcb[:, :, 1].astype(np.int16)
            Cb = ycrcb[:, :, 2].astype(np.int16)
            skin_ycrcb = ((Cr - Cb) >= 20) & (Cr >= 138) & (Cr <= 178) & (Cb >= 80) & (Cb <= 122)
            m_hsv1 = cv2.inRange(hsv, np.array([0, 48, 48], dtype=np.uint8), np.array([24, 245, 245], dtype=np.uint8))
            m_hsv2 = cv2.inRange(hsv, np.array([172, 48, 48], dtype=np.uint8), np.array([180, 245, 245], dtype=np.uint8))
            skin = (skin_ycrcb.astype(np.uint8) * 255) & cv2.bitwise_or(m_hsv1, m_hsv2)
            skin_opened = cv2.morphologyEx(skin, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
            center_skin_mask = skin_opened[cy1:cy2, cx1:cx2] > 0
            center_skin = int(np.count_nonzero(center_skin_mask))
            if center_skin >= 1200:
                gray_c = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)[cy1:cy2, cx1:cx2]
                edges_c = cv2.Canny(gray_c, 50, 150)
                if float(np.mean(edges_c[center_skin_mask] > 0)) < 0.22:
                    return True, "hand", f"Hand/object detected over scan area ({center_skin} px)", center_skin

        # 3. Solid foreign object resting inside document area (phones, pens, erasers, cards, etc.)
        if center_paper_ratio < 0.25:
            return False, "none", "No document on scanning bed", 0

        k_doc = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
        p_closed = cv2.morphologyEx(paper_mask.astype(np.uint8) * 255, cv2.MORPH_CLOSE, k_doc)
        contours, _ = cv2.findContours(p_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        doc_mask = np.zeros((sh, sw), dtype=np.uint8)
        large_c = [c for c in contours if cv2.contourArea(c) > (sw * sh * 0.10)]
        if large_c:
            # Draw actual external paper contours (fills interior object holes without bridging outer V-notches)
            cv2.drawContours(doc_mask, large_c, -1, 255, -1)
        else:
            doc_mask[cy1:cy2, cx1:cx2] = 255

        doc_eroded = cv2.erode(doc_mask, cv2.getStructuringElement(cv2.MORPH_RECT, (13, 13)))
        non_paper = (~paper_mask) & (doc_eroded > 0)
        # 11x11 morphological opening strips thin ruled lines, handwriting, and small stamps while preserving solid objects
        k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
        opened = cv2.morphologyEx(non_paper.astype(np.uint8) * 255, cv2.MORPH_OPEN, k_open)

        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(opened)
        max_obj_blob = 0
        for i in range(1, num_labels):
            area = int(stats[i, cv2.CC_STAT_AREA])
            w_box = int(stats[i, cv2.CC_STAT_WIDTH])
            h_box = int(stats[i, cv2.CC_STAT_HEIGHT])
            if area >= 450 and min(w_box, h_box) >= 14 and area > max_obj_blob:
                max_obj_blob = area

        if max_obj_blob > 0:
            ratio = max_obj_blob / float(sw * sh)
            return True, "object", f"Foreign object on document ({ratio * 100:.1f}%)", max_obj_blob

        return False, "none", "Document clear", 0

    @staticmethod
    def detect_page_turn_event(prev_frame: "np.ndarray", curr_frame: "np.ndarray", threshold: float = 0.12) -> bool:
        """
        Detects if a frame difference exceeds motion threshold.
        """
        if prev_frame is None or curr_frame is None or cv2 is None:
            return False

        gray1 = cv2.cvtColor(cv2.resize(prev_frame, (320, 240)), cv2.COLOR_BGR2GRAY)
        gray2 = cv2.cvtColor(cv2.resize(curr_frame, (320, 240)), cv2.COLOR_BGR2GRAY)

        diff = cv2.absdiff(gray1, gray2)
        non_zero_ratio = np.count_nonzero(diff > 30) / float(gray1.size)
        return non_zero_ratio > threshold


    @staticmethod
    def compute_frame_fingerprint(frame: "np.ndarray") -> Optional["np.ndarray"]:
        """Computes a lightweight blurred grayscale fingerprint for duplicate-scan detection."""
        if frame is None or cv2 is None or np is None:
            return None
        try:
            small = cv2.resize(frame, (320, 240))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            return cv2.GaussianBlur(gray, (3, 3), 0)
        except Exception:
            return None

    @staticmethod
    def are_fingerprints_duplicate(
        fp_a: Optional["np.ndarray"],
        fp_b: Optional["np.ndarray"],
        change_threshold: float = 0.02,
        diff_threshold: int = 25,
    ) -> Tuple[bool, float]:
        """Compares two precomputed frame fingerprints for visual duplicate detection."""
        if fp_a is None or fp_b is None or cv2 is None or np is None:
            return False, 1.0
        if fp_a.shape != fp_b.shape:
            return False, 1.0

        mean_delta = float(np.mean(fp_a)) - float(np.mean(fp_b))
        clamped_delta = max(-20.0, min(20.0, mean_delta))
        adj_a = np.clip(fp_a.astype(np.int16) - int(round(clamped_delta)), 0, 255).astype(np.uint8)

        page_diff = cv2.absdiff(adj_a, fp_b)
        change_ratio = float(np.count_nonzero(page_diff > diff_threshold)) / float(fp_a.size)
        if change_ratio < change_threshold:
            return True, change_ratio

        # Shift- & border-crop-tolerant structural check for real overhead camera re-scans
        if change_threshold <= 0.10:
            try:
                h, w = fp_a.shape[:2]
                pad_y = max(6, min(14, h // 16))
                pad_x = max(6, min(16, w // 18))
                if h > pad_y * 2 + 16 and w > pad_x * 2 + 16:
                    blur_a = cv2.GaussianBlur(fp_a, (7, 7), 0)
                    blur_b = cv2.GaussianBlur(fp_b, (7, 7), 0)
                    tmpl = blur_a[pad_y:h - pad_y, pad_x:w - pad_x]
                    if float(np.std(tmpl)) >= 4.0 and float(np.std(blur_b)) >= 4.0:
                        res = cv2.matchTemplate(blur_b, tmpl, cv2.TM_CCOEFF_NORMED)
                        _, max_corr, _, max_loc = cv2.minMaxLoc(res)
                        if max_corr >= 0.90:
                            mx, my = max_loc
                            roi_b = blur_b[my:my + tmpl.shape[0], mx:mx + tmpl.shape[1]]
                            d_mean = max(-20.0, min(20.0, float(np.mean(tmpl)) - float(np.mean(roi_b))))
                            adj_t = np.clip(tmpl.astype(np.int16) - int(round(d_mean)), 0, 255).astype(np.uint8)
                            aligned_diff = cv2.absdiff(adj_t, roi_b)
                            aligned_ratio = float(np.count_nonzero(aligned_diff > max(diff_threshold, 25))) / float(tmpl.size)
                            if aligned_ratio < 0.06:
                                return True, min(change_ratio, aligned_ratio)
            except Exception:
                pass

        return False, change_ratio

    @staticmethod
    def is_duplicate_scan_frame(
        curr_frame: "np.ndarray",
        prev_fingerprint: Optional["np.ndarray"],
        change_threshold: float = 0.02,
        diff_threshold: int = 25,
    ) -> Tuple[bool, float]:
        """
        Detects whether curr_frame depicts the same untouched page as prev_fingerprint.
        Returns (is_duplicate, change_ratio).
        """
        if curr_frame is None or prev_fingerprint is None or cv2 is None or np is None:
            return False, 1.0
        curr_fp = CZURImageProcessor.compute_frame_fingerprint(curr_frame)
        return CZURImageProcessor.are_fingerprints_duplicate(
            curr_fp,
            prev_fingerprint,
            change_threshold=change_threshold,
            diff_threshold=diff_threshold,
        )

    @staticmethod
    def _load_image_for_fingerprint(path: str) -> Optional["np.ndarray"]:
        """Loads an image path safely (including non-ASCII paths) for fingerprint extraction."""
        if not path or not os.path.exists(path) or cv2 is None or np is None:
            return None
        try:
            img = cv2.imread(path)
            if img is None:
                data = np.fromfile(path, dtype=np.uint8)
                img = cv2.imdecode(data, cv2.IMREAD_COLOR)
            return img
        except Exception:
            return None

    @staticmethod
    def _infer_side_and_stem(image_path: str, explicit_side: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
        """Infers facing-spread side ('left'/'right') and shared spread stem from filename/metadata."""
        side = explicit_side if explicit_side in ("left", "right") else None
        stem = None
        if image_path:
            base = os.path.splitext(os.path.basename(image_path))[0]
            lower = base.lower()
            for suf, inferred in (("_left", "left"), ("_right", "right"), ("_pl", "left"), ("_pr", "right")):
                if lower.endswith(suf):
                    if side is None:
                        side = inferred
                    stem = base[: -len(suf)]
                    if stem.lower().startswith("proc_") or stem.lower().startswith("raw_"):
                        stem = stem.split("_", 1)[1]
                    break
        return side, stem

    @staticmethod
    def collect_all_duplicate_entries(
        records: List[Dict[str, Any]],
        force_link_pairs: Optional[List[Tuple[int, int]]] = None,
        change_threshold: float = 0.02,
        spread_pairs: Optional[List[Tuple[int, int]]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Clusters all duplicate pages across an entire scan list by BOTH detected page numbers
        and visual frame fingerprints (covering Book/Facing Spread splits, single pages, and
        multi-copy duplicates).

        Returns a flat ordered list grouping each duplicated page's Original first followed by
        all of its duplicate occurrences (`is_original`, `is_duplicate`, `dup_group_id`, ...).
        """
        n = len(records)
        if n < 2:
            return []

        sides: List[Optional[str]] = []
        stems: List[Optional[str]] = []
        for rec in records:
            s_val, st_val = CZURImageProcessor._infer_side_and_stem(
                str(rec.get("image_path") or ""),
                explicit_side=rec.get("page_side"),
            )
            sides.append(s_val)
            stems.append(rec.get("spread_stem") or st_val)

        parent = list(range(n))

        def _find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def _union(a: int, b: int) -> None:
            ra, rb = _find(a), _find(b)
            if ra != rb:
                if ra < rb:
                    parent[rb] = ra
                else:
                    parent[ra] = rb

        def _sides_compatible_for_visual_match(ia: int, ib: int) -> bool:
            if stems[ia] and stems[ia] == stems[ib]:
                return False
            if sides[ia] and sides[ib] and sides[ia] != sides[ib]:
                return False
            return True

        # 1. Explicit caller links (e.g., paired full-spread halves or immediate frame guard)
        for pair in (force_link_pairs or []):
            if isinstance(pair, (tuple, list)) and len(pair) == 2:
                ia, ib = int(pair[0]), int(pair[1])
                if 0 <= ia < n and 0 <= ib < n and ia != ib and _sides_compatible_for_visual_match(ia, ib):
                    _union(ia, ib)

        # Precompute/cache visual fingerprints for all records so OCR matches can also verify visual similarity
        fps: List[Optional["np.ndarray"]] = []
        for rec in records:
            fp = rec.get("fingerprint")
            if fp is None:
                src_path = str(rec.get("fp_path") or rec.get("image_path") or "").strip()
                img = CZURImageProcessor._load_image_for_fingerprint(src_path)
                if img is not None:
                    fp = CZURImageProcessor.compute_frame_fingerprint(img)
                    rec["fingerprint"] = fp
            fps.append(fp)

        # 2. OCR Detected Page Number grouping (only when sides match and images are visually consistent,
        #    preventing false duplicates when OCR misreads distinct pages e.g. '16'->'6' and '8'->'6')
        by_det_page: Dict[int, List[int]] = {}
        for i, rec in enumerate(records):
            det_p = rec.get("detected_page")
            if det_p is not None:
                try:
                    dp_int = int(det_p)
                except (TypeError, ValueError):
                    dp_int = None
                if dp_int is not None:
                    by_det_page.setdefault(dp_int, []).append(i)
        for indices in by_det_page.values():
            if len(indices) >= 2:
                for pos_a in range(len(indices)):
                    ia = indices[pos_a]
                    for pos_b in range(pos_a + 1, len(indices)):
                        ib = indices[pos_b]
                        if not _sides_compatible_for_visual_match(ia, ib):
                            continue
                        fp_a, fp_b = fps[ia], fps[ib]
                        if fp_a is not None and fp_b is not None:
                            is_vis_compat, _ = CZURImageProcessor.are_fingerprints_duplicate(
                                fp_a, fp_b, change_threshold=0.08
                            )
                            if not is_vis_compat:
                                continue
                        _union(ia, ib)

        # 3. Visual fingerprint matching across all records

        for i in range(n):
            fp_i = fps[i]
            if fp_i is None:
                continue
            det_i = records[i].get("detected_page")
            for j in range(i + 1, n):
                if _find(i) == _find(j):
                    continue
                if not _sides_compatible_for_visual_match(i, j):
                    continue
                det_j = records[j].get("detected_page")
                # Never visually merge two pages whose OCR-detected page numbers explicitly differ,
                # or a skipped cover page (det=None) with a numbered content page.
                if det_i is not None and det_j is not None and str(det_i) != str(det_j):
                    continue
                if bool(records[i].get("is_cover", False)) != bool(records[j].get("is_cover", False)):
                    if (det_i is None and det_j is not None) or (det_j is None and det_i is not None):
                        continue
                fp_j = fps[j]
                if fp_j is None:
                    continue
                is_match, _ = CZURImageProcessor.are_fingerprints_duplicate(
                    fp_i, fp_j, change_threshold=change_threshold
                )
                if is_match:
                    _union(i, j)

        # 3b. Companion spread linking across ALL spread pairs: if either Left or Right half
        #     matched another spread (via OCR or visual fingerprint), pair their companion halves
        #     unless their OCR page numbers explicitly conflict.
        stem_to_indices: Dict[str, List[int]] = {}
        for i, st in enumerate(stems):
            if st:
                stem_to_indices.setdefault(st, []).append(i)
        all_spread_pairs: List[Tuple[int, int]] = []
        seen_sp: set = set()

        def _add_sp(idx0: int, idx1: int) -> None:
            if not (0 <= idx0 < n and 0 <= idx1 < n) or idx0 == idx1:
                return
            if sides[idx0] == "right" and sides[idx1] == "left":
                idx0, idx1 = idx1, idx0
            key = (idx0, idx1)
            if key not in seen_sp:
                seen_sp.add(key)
                all_spread_pairs.append(key)

        for sp in (spread_pairs or []):
            if isinstance(sp, (tuple, list)) and len(sp) == 2:
                _add_sp(int(sp[0]), int(sp[1]))
        for idxs in stem_to_indices.values():
            if len(idxs) == 2:
                _add_sp(idxs[0], idxs[1])

        if len(all_spread_pairs) >= 2:
            def _can_link_companion(ia: int, ib: int) -> bool:
                if not _sides_compatible_for_visual_match(ia, ib):
                    return False
                da, db = records[ia].get("detected_page"), records[ib].get("detected_page")
                if da is not None and db is not None and str(da) != str(db):
                    fp_a, fp_b = fps[ia], fps[ib]
                    if fp_a is not None and fp_b is not None:
                        vis_ok, _ = CZURImageProcessor.are_fingerprints_duplicate(
                            fp_a, fp_b, change_threshold=0.08
                        )
                        return bool(vis_ok)
                    return False
                return True

            for idx_a in range(len(all_spread_pairs)):
                a0, a1 = all_spread_pairs[idx_a]
                for idx_b in range(idx_a + 1, len(all_spread_pairs)):
                    b0, b1 = all_spread_pairs[idx_b]
                    if _find(a0) == _find(b0) and _can_link_companion(a1, b1):
                        _union(a1, b1)
                    elif _find(a1) == _find(b1) and _can_link_companion(a0, b0):
                        _union(a0, b0)

        # 4. Assemble connected components of size >= 2:
        #    Keep pre-existing (non-current) scan as Original even if a new scan was inserted at a lower index.
        clusters: Dict[int, List[int]] = {}
        for i in range(n):
            clusters.setdefault(_find(i), []).append(i)

        dup_clusters = [
            sorted(
                idxs,
                key=lambda idx: (
                    1 if bool(records[idx].get("is_current", False)) else 0,
                    int(records[idx].get("scan_idx", idx + 1)),
                ),
            )
            for idxs in clusters.values() if len(idxs) >= 2
        ]
        dup_clusters.sort(key=lambda idxs: int(records[idxs[0]].get("scan_idx", idxs[0] + 1)))

        result: List[Dict[str, Any]] = []
        for g_idx, comp in enumerate(dup_clusters, start=1):
            group_page = None
            for idx_r in comp:
                dp = records[idx_r].get("detected_page")
                if dp is not None:
                    group_page = dp
                    break
            group_label = f"Page {group_page}" if group_page is not None else f"Duplicate Group #{g_idx}"

            orig_s_idx = int(records[comp[0]].get("scan_idx", comp[0] + 1))
            for pos, idx_r in enumerate(comp):
                rec = records[idx_r]
                s_idx = int(rec.get("scan_idx", idx_r + 1))
                is_orig = (pos == 0)
                is_curr = bool(rec.get("is_current", False)) and not is_orig
                role = "Original" if is_orig else (f"Current Duplicate of Scan #{orig_s_idx}" if is_curr else f"Duplicate of Scan #{orig_s_idx}")
                det_p = rec.get("detected_page") if rec.get("detected_page") is not None else group_page
                side_r = sides[idx_r]
                if det_p is not None:
                    prefix = f"Page {det_p} • "
                elif side_r:
                    prefix = f"{side_r.title()} • "
                else:
                    prefix = ""
                result.append({
                    "scan_idx": s_idx,
                    "image_path": str(rec.get("image_path") or ""),
                    "label": f"{prefix}Scan #{s_idx} ({role})",
                    "is_current": is_curr,
                    "is_original": is_orig,
                    "is_duplicate": not is_orig,
                    "dup_group_id": g_idx,
                    "dup_group_label": group_label,
                    "duplicate_of_scan_idx": None if is_orig else orig_s_idx,
                    "detected_page": det_p,
                    "page_side": side_r,
                })
        return result


class PageTurnDetector:
    """
    Intelligent Page-Turn, Hand-Aware, and Strict Stillness/Clarity Detector.
    Ensures scan capture occurs ONLY AFTER:
    1. Active page-turning motion is observed (hand/page moving).
    2. Motion completely ceases and the document is 100% stationary (zero movement).
    3. NO hands or fingers are resting on or obstructing the page.
    4. The frame is clear, sharp (in-focus, no motion blur), and well-illuminated.
    5. The settled content is genuinely different from the previously captured scan.
    """
    STATE_IDLE = "IDLE"
    STATE_TURNING = "TURNING"
    STATE_STABILIZING = "STABILIZING"

    def __init__(
        self,
        motion_threshold: float = 0.025,   # >= 2.5% pixels changed = active page turn motion
        still_threshold: float = 0.008,    # <= 0.8% pixels changed = strict zero-movement stillness
        min_still_cycles: int = 3,         # Consecutive still checks (~750ms-1s at 250ms interval)
        change_threshold: float = 0.02,    # >= 2.0% content change from last captured page
        min_clarity: float = 20.0,         # Minimum sharpness / focus score
        cooldown_seconds: float = 1.0,
        diff_threshold: int = 12           # Intensity delta threshold for motion sensitivity
    ):
        self.motion_threshold = motion_threshold
        self.still_threshold = still_threshold
        self.min_still_cycles = min_still_cycles
        self.change_threshold = change_threshold
        self.min_clarity = min_clarity
        self.cooldown_seconds = cooldown_seconds
        self.diff_threshold = diff_threshold

        self.state = self.STATE_IDLE
        self.prev_gray: Optional[np.ndarray] = None
        self.prev_blurred: Optional[np.ndarray] = None
        self.last_captured_gray: Optional[np.ndarray] = None
        self.stable_baseline: Optional[np.ndarray] = None
        self.still_cycles = 0
        self.last_trigger_time = 0.0
        self.turn_detected = False
        self.first_page_ready = False
        self.last_hand_detected = False

    def set_last_captured_frame(self, frame: "np.ndarray"):
        """Update baseline with the newly scanned frame."""
        if frame is not None and cv2 is not None and np is not None:
            small = cv2.resize(frame, (320, 240))
            self.last_captured_gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            self.prev_gray = self.last_captured_gray.copy()
            self.prev_blurred = cv2.GaussianBlur(self.prev_gray, (5, 5), 0)
            self.stable_baseline = None
        self.turn_detected = False
        self.still_cycles = 0
        self.state = self.STATE_IDLE
        self.last_trigger_time = time.time()
        self.first_page_ready = True

    def reset(self):
        """Reset state machine for fresh booklet scanning."""
        self.state = self.STATE_IDLE
        self.turn_detected = False
        self.still_cycles = 0
        self.prev_gray = None
        self.prev_blurred = None
        self.stable_baseline = None
        self.last_captured_gray = None
        self.first_page_ready = False
        self.last_hand_detected = False

    def process_frame(self, frame: "np.ndarray") -> Tuple[bool, str]:
        """
        Evaluates incoming live camera frame.
        Guarantees:
        - NEVER triggers while ANY motion (hand moving, page fluttering, shadows) is occurring.
        - NEVER triggers while a hand or fingers are resting on or obstructing the document.
        - Triggers ONLY after complete stillness is maintained across multiple consecutive cycles.
        - Frame must be in sharp focus (no motion blur).
        Returns (should_trigger_capture: bool, status_description: str).
        """
        if frame is None or cv2 is None or np is None:
            return False, "No active frame"

        # 1. Intelligent Hand & Object Presence Check: Strictly block capture if hand or object is on the page
        has_obj, _kind, hand_desc, _ = CZURImageProcessor.detect_object_or_hand(frame)
        self.last_hand_detected = has_obj
        if has_obj:
            self.still_cycles = 0
            self.stable_baseline = None
            self.turn_detected = True  # Hand/object interaction indicates active manipulation
            self.state = self.STATE_TURNING
            return False, f"✋ Object detected! Please remove hand/object to scan ({hand_desc})"

        now = time.time()
        if now - self.last_trigger_time < self.cooldown_seconds:
            remaining = self.cooldown_seconds - (now - self.last_trigger_time)
            return False, f"Cooldown ({remaining:.1f}s)..."

        # Resize to 320x240 for ultra-fast difference check (<0.5ms)
        small = cv2.resize(frame, (320, 240))
        curr_gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        # Apply Gaussian blur to filter out sensor noise so only true physical motion is measured
        curr_blurred = cv2.GaussianBlur(curr_gray, (5, 5), 0)

        if self.prev_blurred is None:
            self.prev_blurred = curr_blurred
            self.prev_gray = curr_gray
            if self.last_captured_gray is None:
                self.last_captured_gray = curr_gray.copy()
            return False, "Initializing page-turn detector..."

        # Calculate sensitive frame-to-frame motion
        diff = cv2.absdiff(curr_blurred, self.prev_blurred)
        motion_ratio = np.count_nonzero(diff > self.diff_threshold) / float(curr_gray.size)
        self.prev_blurred = curr_blurred
        self.prev_gray = curr_gray

        # 2. Any movement above still_threshold strictly prevents capture
        if motion_ratio > self.still_threshold:
            self.still_cycles = 0
            self.stable_baseline = None
            if motion_ratio >= self.motion_threshold:
                self.turn_detected = True
                self.state = self.STATE_TURNING
                return False, f"📖 Movement detected ({int(motion_ratio * 100)}%)... Keep hands away"
            else:
                # Residual motion (hand withdrawing, paper settling, vibrations)
                self.state = self.STATE_TURNING
                return False, f"⏳ Movement detected ({motion_ratio * 100:.1f}%)... Waiting for zero motion"

        # 3. Frame-to-frame difference is below still_threshold (no rapid motion)
        # Verify cumulative drift across consecutive still frames to catch slow creeping motion
        if self.stable_baseline is None:
            self.stable_baseline = curr_blurred.copy()
        else:
            drift_diff = cv2.absdiff(curr_blurred, self.stable_baseline)
            drift_ratio = np.count_nonzero(drift_diff > (self.diff_threshold + 2)) / float(curr_gray.size)
            if drift_ratio > 0.015:
                self.still_cycles = 0
                self.stable_baseline = curr_blurred.copy()
                return False, f"⏳ Movement detected (slow drift)... Waiting for complete stillness"

        # 4. Verify sharpness / focus / no motion blur
        clarity = CZURImageProcessor.calculate_clarity(frame)
        if clarity < self.min_clarity:
            return False, f"Waiting for document focus/clarity ({clarity:.1f})..."

        # If this is the initial document placed and not yet captured:
        if not self.first_page_ready:
            self.still_cycles += 1
            if self.still_cycles >= self.min_still_cycles:
                self.set_last_captured_frame(frame)
                return True, "✔ Initial document motionless & sharp! Capturing..."
            return False, f"Stabilizing document ({self.still_cycles}/{self.min_still_cycles})..."

        # For subsequent pages, verify a page turn occurred
        if not self.turn_detected:
            self.state = self.STATE_IDLE
            self.still_cycles = 0
            return False, "Waiting for next page turn..."

        # Page turn occurred, now verifying that page content is different from previously captured scan
        content_changed = True
        if self.last_captured_gray is not None:
            page_diff = cv2.absdiff(curr_gray, self.last_captured_gray)
            change_ratio = np.count_nonzero(page_diff > 25) / float(curr_gray.size)
            content_changed = (change_ratio >= self.change_threshold)

        if not content_changed:
            self.still_cycles += 1
            if self.still_cycles >= self.min_still_cycles * 3:
                # User probably adjusted hand without actually turning page
                self.turn_detected = False
                self.still_cycles = 0
                self.state = self.STATE_IDLE
            return False, "Page unchanged. Turn to next page..."

        # Advance stillness cycle
        self.still_cycles += 1
        self.state = self.STATE_STABILIZING

        # Check if required stillness duration met
        if self.still_cycles >= self.min_still_cycles:
            self.set_last_captured_frame(frame)
            return True, "✔ Document 100% motionless & clear! Capturing..."

        return False, f"Checking stillness ({self.still_cycles}/{self.min_still_cycles})..."
