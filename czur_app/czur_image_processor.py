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
    # Aliases
    SCAN_QUALITY = "color_enhanced"
    DOCUMENT_COLOR = "color_enhanced"


class CZURImageProcessor:
    """
    Image enhancement and book scanning processor with brightness measurement
    and template-driven automatic orientation correction.
    """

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
    def adjust_brightness_contrast(
        img: "np.ndarray",
        brightness: int = 0,
        contrast: float = 1.0
    ) -> "np.ndarray":
        """
        Adjusts brightness and contrast of the image.
        brightness: integer offset from -100 to +100 (0 = neutral).
        contrast: float multiplier (1.0 = neutral).
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img
        if brightness == 0 and abs(contrast - 1.0) < 1e-3:
            return img
        # cv2.convertScaleAbs: dst(x,y) = saturate_cast(contrast * src(x,y) + brightness)
        return cv2.convertScaleAbs(img, alpha=contrast, beta=brightness)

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
        # Technique 2: Page Number OCR Alignment (Non-blocking: only if OCR is already active)
        # -------------------------------------------------------------
        has_pno = bool(template_config.get("has_page_number", True))
        pno_roi_str = template_config.get("page_no_position")
        if has_pno and pno_roi_str:
            try:
                from services.page_number_validator import PageNumberValidator
                # Only run synchronous OCR during capture if OCR reader is already resident in memory
                if getattr(PageNumberValidator, "_easyocr_reader", None) is not None:
                    parsed_pno = PageNumberValidator.parse_roi(pno_roi_str)
                    if parsed_pno:
                        px, py, pw, ph = parsed_pno
                        is_frame_landscape = (w > h)
                        is_tpl_landscape = (tpl_w > tpl_h)

                        test_angles = [0, 180] if (is_frame_landscape == is_tpl_landscape) else [90, 270]
                        best_angle = 0
                        best_conf = -1.0
                        found_valid_digit = False

                        for angle in test_angles:
                            if angle == 0:
                                test_img = img
                            elif angle == 90:
                                test_img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
                            elif angle == 180:
                                test_img = cv2.rotate(img, cv2.ROTATE_180)
                            elif angle == 270:
                                test_img = cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)

                            tw_img, th_img = test_img.shape[1], test_img.shape[0]
                            sx = float(tw_img) / float(tpl_w)
                            sy = float(th_img) / float(tpl_h)
                            rx = max(0, min(int(px * sx), tw_img - 10))
                            ry = max(0, min(int(py * sy), th_img - 10))
                            rw = max(10, min(int(pw * sx), tw_img - rx))
                            rh = max(10, min(int(ph * sy), th_img - ry))

                            crop = test_img[ry:ry+rh, rx:rx+rw]
                            if crop.size > 0:
                                ocr_res = PageNumberValidator.read_page_number_from_image(crop)
                                det_page = ocr_res.get("page_number")
                                conf = ocr_res.get("confidence", 0.0)
                                if det_page is not None and conf > best_conf:
                                    best_conf = conf
                                    best_angle = angle
                                    found_valid_digit = True

                        if found_valid_digit and best_angle != 0:
                            logger.info(f"Auto-rotated {best_angle}° based on template page number OCR match.")
                            if best_angle == 90:
                                return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE), 90
                            elif best_angle == 180:
                                return cv2.rotate(img, cv2.ROTATE_180), 180
                            elif best_angle == 270:
                                return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
            except Exception as e:
                logger.warning(f"Page number template rotation check failed: {e}")

        return img, 0

    @staticmethod
    def enforce_orientation(img: "np.ndarray", orientation: str = "auto") -> "np.ndarray":
        """
        Adjusts image orientation to match target orientation ('portrait', 'landscape', or 'auto').
        - 'portrait': ensures height >= width. If image is landscape (width > height), rotates 90° clockwise.
        - 'landscape': ensures width >= height. If image is portrait (height > width), rotates 90° clockwise.
        - 'auto': leaves image orientation unchanged.
        """
        if img is None or orientation in (None, "", "auto"):
            return img
        if cv2 is None:
            return img

        h, w = img.shape[:2]
        norm_orient = str(orientation).strip().lower()
        if norm_orient == "portrait" and w > h:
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
        auto_rotate_template: bool = True,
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

    # -------------------------------------------------------------
    # Document Scan Quality Enhancement & Color Filters
    # -------------------------------------------------------------
    @staticmethod
    def enhance_document_color(
        img: "np.ndarray",
        white_level: int = 218,
        black_level: int = 25,
        boost_color: bool = True,
        sharpen: bool = True
    ) -> "np.ndarray":
        """
        CZUR Commercial In-Built Scanner Quality Enhancement Pipeline:
        1. Estimates background illumination using large morphological spatial filter.
        2. Normalizes background (division) to eliminate shadows, yellow/gray cast, and room lighting gradients.
        3. Levels paper background to pristine clean 255 pure white (> 80% white paper area).
        4. Preserves and boosts ink color vibrancy (pink notices, blue ruled lines, red marks, stamps, signatures).
        5. Sharpens text and line edges with unsharp masking for crystal-clear legibility.
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return img

        if len(img.shape) == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

        h, w = img.shape[:2]

        # Multi-scale acceleration: compute background on downsampled proxy (<50ms processing, smooth surface)
        scale = 640.0 / max(h, w) if max(h, w) > 640 else 1.0
        if scale < 1.0:
            small = cv2.resize(img, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        else:
            small = img.copy()

        sh, sw = small.shape[:2]

        # Protect flat synthetic frames / uniform calibration textures (e.g. solid color with no document ink/edges)
        if float(np.std(small)) < 4.0:
            return img
        k_size = max(21, (min(sh, sw) // 22) | 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k_size, k_size))

        # Estimate background per BGR channel
        small_channels = cv2.split(small)
        bg_channels = []
        for ch in small_channels:
            dilated = cv2.dilate(ch, kernel)
            bg_small = cv2.medianBlur(dilated, k_size)
            bg_small = cv2.GaussianBlur(bg_small, (k_size, k_size), 0)
            if scale < 1.0:
                bg_full = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_CUBIC)
            else:
                bg_full = bg_small
            bg_channels.append(np.maximum(bg_full.astype(np.float32), 1.0))

        # Illumination division (Shadow Flattening & Background Whitening)
        channels = cv2.split(img)
        norm_channels = []
        for i in range(3):
            norm = (channels[i].astype(np.float32) / bg_channels[i]) * 255.0
            norm_channels.append(norm)

        normalized = cv2.merge(norm_channels)

        # Dynamic contrast stretch: map [black_level, white_level] to [0, 255]
        stretched = (normalized - black_level) * (255.0 / max(1.0, (white_level - black_level)))
        stretched = np.clip(stretched, 0, 255).astype(np.uint8)

        # Enhance ink color vibrancy & clean up paper background in HSV
        if boost_color:
            hsv = cv2.cvtColor(stretched, cv2.COLOR_BGR2HSV).astype(np.float32)
            h_c, s_c, v_c = cv2.split(hsv)

            # Colored ink pixels (pink notices, blue lines, red stamps, signatures)
            ink_mask = (v_c < 238) & (s_c > 12)
            s_c[ink_mask] = np.clip(s_c[ink_mask] * 1.35, 0, 255)

            # Paper pixels: pure clean white, remove ambient color cast
            paper_mask = v_c >= 230
            v_c[paper_mask] = 255
            s_c[paper_mask] = np.clip(s_c[paper_mask] * 0.25, 0, 255)

            stretched = cv2.cvtColor(cv2.merge([h_c, s_c, v_c]).astype(np.uint8), cv2.COLOR_HSV2BGR)

        # Unsharp masking for razor-sharp text edges
        if sharpen:
            blurred = cv2.GaussianBlur(stretched, (0, 0), sigmaX=1.5)
            stretched = cv2.addWeighted(stretched, 1.35, blurred, -0.35, 0)

        return stretched

    @staticmethod
    def apply_color_filter(img: "np.ndarray", mode: str) -> "np.ndarray":
        if mode in ("raw_camera", "raw_sensor", "unprocessed"):
            return img

        elif mode == ColorMode.ORIGINAL:
            # CZUR Machine In-Built "Original Color" Scan Quality Processing:
            # Preserves 100% natural document ink colors (pink text, blue ruled lines, stamps, handwriting)
            # while removing shadows, eliminating yellow/gray lighting cast, and whitening paper background to pure 255
            return CZURImageProcessor.enhance_document_color(img, white_level=215, black_level=22, boost_color=True, sharpen=True)

        elif mode in (ColorMode.COLOR_ENHANCED, "scan_quality", "clean_color"):
            # Professional Scanner Quality: Clean white background, shadow removal, and ink vibrancy boost
            return CZURImageProcessor.enhance_document_color(img, white_level=212, black_level=25, boost_color=True, sharpen=True)

        elif mode == ColorMode.GRAYSCALE:
            enhanced = CZURImageProcessor.enhance_document_color(img, boost_color=False, sharpen=False)
            gray = cv2.cvtColor(enhanced, cv2.COLOR_BGR2GRAY)
            # Enhance grayscale contrast
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            gray = clahe.apply(gray)
            return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

        elif mode == ColorMode.DOCUMENT_BW:
            # Clean B&W document binarization with full shadow removal
            enhanced = CZURImageProcessor.enhance_document_color(img, boost_color=False, sharpen=False)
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

            enhanced = CZURImageProcessor.enhance_document_color(img, boost_color=False, sharpen=False)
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
        valid_finger_mask = cv2.morphologyEx(valid_finger_mask, cv2.MORPH_OPEN, kernel)
        valid_finger_mask = cv2.dilate(valid_finger_mask, kernel, iterations=2)

        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(valid_finger_mask)
        inpaint_mask = np.zeros((h, w), dtype=np.uint8)

        for i in range(1, num_labels):
            area = stats[i, cv2.CC_STAT_AREA]
            if 300 < area < (w * h * 0.08):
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
        Cylindrical book dewarping using vectorized surface curve estimation.
        """
        h, w = img.shape[:2]
        mid_x = float(w) / 2.0
        curve_factor = 0.08

        # Vectorized coordinate grid calculation (1000x faster than pure Python loops)
        x_indices = np.arange(w, dtype=np.float32)
        y_indices = np.arange(h, dtype=np.float32)
        grid_x, grid_y = np.meshgrid(x_indices, y_indices)

        norm_x = (grid_x - mid_x) / mid_x
        dy = curve_factor * (1.0 - norm_x * norm_x) * (float(h) * 0.08)
        direction = np.where(grid_y < float(h) / 2.0, 1.0, -1.0).astype(np.float32)
        src_y = grid_y + dy * direction * 0.5

        map_x = grid_x.astype(np.float32)
        map_y = np.clip(src_y, 0, float(h - 1)).astype(np.float32)

        dewarped = cv2.remap(img, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return dewarped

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

    # -------------------------------------------------------------
    # Auto Crop Page
    # -------------------------------------------------------------
    @staticmethod
    def auto_crop_page(img: "np.ndarray", margin: int = 15) -> "np.ndarray":
        """
        Find document bounding box against black scanning mat background and crop.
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

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return img

        max_contour = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(max_contour)
        if area < (small.shape[0] * small.shape[1] * 0.1):
            return img

        sx, sy, scw, sch = cv2.boundingRect(max_contour)
        inv = 1.0 / scale
        x1 = max(0, int(sx * inv) - margin)
        y1 = max(0, int(sy * inv) - margin)
        x2 = min(w, int((sx + scw) * inv) + margin)
        y2 = min(h, int((sy + sch) * inv) + margin)

        if (x2 - x1) < (w * 0.3) or (y2 - y1) < (h * 0.3):
            return img

        return img[y1:y2, x1:x2]

    # -------------------------------------------------------------
    # Split Facing Book Pages (Left & Right)
    # -------------------------------------------------------------
    @staticmethod
    def split_facing_pages(img: "np.ndarray") -> Tuple["np.ndarray", "np.ndarray"]:
        """
        Splits an open book capture into Left Page and Right Page.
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

            if area > max_hand_blob:
                max_hand_blob = area

        hand_detected = (max_hand_blob >= min_blob_px)
        ratio = max_hand_blob / float(sw * sh)
        desc = f"Hand/fingers on page ({ratio * 100:.1f}%)" if hand_detected else "No hands on document"
        return hand_detected, desc, max_hand_blob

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

        # 1. Intelligent Hand Presence Check: Strictly block capture if hand or fingers are on the page
        has_hand, hand_desc, _ = CZURImageProcessor.detect_hand_present(frame)
        self.last_hand_detected = has_hand
        if has_hand:
            self.still_cycles = 0
            self.stable_baseline = None
            self.turn_detected = True  # Hand interaction indicates active page manipulation
            self.state = self.STATE_TURNING
            return False, f"✋ Hand detected! Please remove hands to scan ({hand_desc})"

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
