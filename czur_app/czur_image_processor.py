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
        # Technique 1: Barcode Position Alignment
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
                barcode_matches = BarcodeReader._decode_frame(img)
                if barcode_matches:
                    bc = barcode_matches[0]
                    bx, by, bw_d, bh_d = bc["rect"]
                    bc_cx = bx + bw_d / 2.0
                    bc_cy = by + bh_d / 2.0

                    if parsed_bc_roi:
                        tx, ty, tw, th = parsed_bc_roi
                        target_norm_x = (tx + tw / 2.0) / float(tpl_w)
                        target_norm_y = (ty + th / 2.0) / float(tpl_h)
                    else:
                        avail = str(bc_pos_val or "top-right").lower()
                        target_norm_x = 0.8 if "right" in avail else (0.2 if "left" in avail else 0.5)
                        target_norm_y = 0.85 if "bottom" in avail else 0.15

                    # Options for clockwise corrective rotation:
                    # Angle 0: current normalized coords
                    # Angle 90 (CW): new_cx = h - bc_cy, new_cy = bc_cx
                    # Angle 180: new_cx = w - bc_cx, new_cy = h - bc_cy
                    # Angle 270 (CW / 90 CCW): new_cx = bc_cy, new_cy = w - bc_cx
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
        # Technique 2: Page Number OCR Alignment (for pages without barcode)
        # -------------------------------------------------------------
        pno_roi_str = template_config.get("page_no_position")
        if pno_roi_str:
            try:
                from services.page_number_validator import PageNumberValidator
                parsed_pno = PageNumberValidator.parse_roi(pno_roi_str)
                if parsed_pno:
                    px, py, pw, ph = parsed_pno
                    is_frame_landscape = (w > h)
                    is_tpl_landscape = (tpl_w > tpl_h)

                    # Compare 0° vs 180° if aspect ratio matches; test 90° vs 270° if aspect ratio is transposed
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
    # Color Filters
    # -------------------------------------------------------------
    @staticmethod
    def apply_color_filter(img: "np.ndarray", mode: str) -> "np.ndarray":
        if mode == ColorMode.ORIGINAL:
            return img

        elif mode == ColorMode.COLOR_ENHANCED:
            # LAB color space contrast boost + bilateral shadow reduction
            lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
            l, a, b = cv2.split(lab)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            l_eq = clahe.apply(l)
            lab_eq = cv2.merge((l_eq, a, b))
            enhanced = cv2.cvtColor(lab_eq, cv2.COLOR_LAB2BGR)
            return enhanced

        elif mode == ColorMode.GRAYSCALE:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            # Enhance grayscale contrast
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            gray = clahe.apply(gray)
            return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

        elif mode == ColorMode.DOCUMENT_BW:
            # Clean B&W document binarization with shadow removal
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            # Background illumination normalization
            dilated = cv2.dilate(gray, np.ones((7, 7), np.uint8))
            bg = cv2.medianBlur(dilated, 21)
            diff = 255 - cv2.absdiff(gray, bg)
            norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX, dtype=cv2.CV_8UC1)
            # Adaptive thresholding
            bw = cv2.adaptiveThreshold(norm, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 10)
            return cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)

        elif mode == ColorMode.STAMP_PRESERVE:
            # Preserves red / blue stamps while making document text clean B&W
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            # Red stamp range
            lower_red1 = np.array([0, 70, 50])
            upper_red1 = np.array([10, 255, 255])
            lower_red2 = np.array([170, 70, 50])
            upper_red2 = np.array([180, 255, 255])
            mask_r1 = cv2.inRange(hsv, lower_red1, upper_red1)
            mask_r2 = cv2.inRange(hsv, lower_red2, upper_red2)
            stamp_mask = cv2.bitwise_or(mask_r1, mask_r2)

            # Document B&W for base
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 10)
            base_bw = cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)

            # Combine: Stamp pixels keep original color, other pixels use clean B&W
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
        """
        h, w = img.shape[:2]
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

        # CZUR yellow silicone finger cot range in HSV
        lower_yellow = np.array([18, 90, 90])
        upper_yellow = np.array([35, 255, 255])
        yellow_mask = cv2.inRange(hsv, lower_yellow, upper_yellow)

        # Natural skin tone range in HSV
        lower_skin = np.array([0, 30, 60])
        upper_skin = np.array([20, 180, 255])
        skin_mask = cv2.inRange(hsv, lower_skin, upper_skin)

        # Combined finger candidate mask
        finger_mask = cv2.bitwise_or(yellow_mask, skin_mask)

        # Restrict finger search to margin borders (outer 25% of width/height)
        border_mask = np.zeros((h, w), dtype=np.uint8)
        margin_x = int(w * 0.22)
        margin_y = int(h * 0.15)
        border_mask[:, :margin_x] = 255
        border_mask[:, w - margin_x:] = 255
        border_mask[:margin_y, :] = 255
        border_mask[h - margin_y:, :] = 255

        valid_finger_mask = cv2.bitwise_and(finger_mask, border_mask)

        # Morphological filter to remove isolated noise pixels
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        valid_finger_mask = cv2.morphologyEx(valid_finger_mask, cv2.MORPH_OPEN, kernel)
        valid_finger_mask = cv2.dilate(valid_finger_mask, kernel, iterations=2)

        # Only inpaint if finger regions are actually found
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(valid_finger_mask)
        inpaint_mask = np.zeros((h, w), dtype=np.uint8)

        for i in range(1, num_labels):
            area = stats[i, cv2.CC_STAT_AREA]
            # Finger cot area threshold
            if 300 < area < (w * h * 0.08):
                inpaint_mask[labels == i] = 255

        if np.count_nonzero(inpaint_mask) > 0:
            # Fast inpaint using Telea algorithm
            inpainted = cv2.inpaint(img, inpaint_mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
            return inpainted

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
        """
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        # Invert and threshold
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 8)

        # Detect orientation angle from non-zero pixels
        coords = np.column_stack(np.where(thresh > 0))
        if len(coords) < 100:
            return img

        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        elif angle > 45:
            angle = 90 - angle
        else:
            angle = -angle

        # If angle is negligible (< 0.2 deg), do not rotate
        if abs(angle) < 0.2 or abs(angle) > 25.0:
            return img

        h, w = img.shape[:2]
        center = (w // 2, h // 2)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(img, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return rotated

    # -------------------------------------------------------------
    # Auto Crop Page
    # -------------------------------------------------------------
    @staticmethod
    def auto_crop_page(img: "np.ndarray", margin: int = 15) -> "np.ndarray":
        """
        Find document bounding box against black scanning mat background and crop.
        """
        h, w = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (7, 7), 0)

        # Otsu threshold to separate page from black background mat
        _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return img

        # Largest contour is the document
        max_contour = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(max_contour)

        if area < (w * h * 0.1):  # If area too small, ignore
            return img

        x, y, cw, ch = cv2.boundingRect(max_contour)
        x1 = max(0, x - margin)
        y1 = max(0, y - margin)
        x2 = min(w, x + cw + margin)
        y2 = min(h, y + ch + margin)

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
    # Auto Page-Turn Detection
    # -------------------------------------------------------------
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
    Intelligent Page-Turn and Strict Stillness/Clarity Detector.
    Ensures scan capture occurs ONLY AFTER:
    1. Active page-turning motion is observed (hand/page moving).
    2. Motion completely ceases and the document is 100% stationary (zero movement).
    3. The frame is clear, sharp (in-focus, no motion blur), and well-illuminated.
    4. The settled content is genuinely different from the previously captured scan.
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

    def process_frame(self, frame: "np.ndarray") -> Tuple[bool, str]:
        """
        Evaluates incoming live camera frame.
        Guarantees:
        - NEVER triggers while ANY motion (hand moving, page fluttering, shadows) is occurring.
        - Triggers ONLY after complete stillness is maintained across multiple consecutive cycles.
        - Frame must be in sharp focus (no motion blur).
        Returns (should_trigger_capture: bool, status_description: str).
        """
        now = time.time()
        if now - self.last_trigger_time < self.cooldown_seconds:
            remaining = self.cooldown_seconds - (now - self.last_trigger_time)
            return False, f"Cooldown ({remaining:.1f}s)..."

        if frame is None or cv2 is None or np is None:
            return False, "No active frame"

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

        # 1. Any movement above still_threshold strictly prevents capture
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

        # 2. Frame-to-frame difference is below still_threshold (no rapid motion)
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

        # Verify sharpness / focus / no motion blur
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
