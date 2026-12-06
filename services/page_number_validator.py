"""
OSM Scanner OCR & Page Sequence Validator
Crops page number ROI (x, y, w, h), runs EasyOCR digit recognition with multi-filter preprocessing,
and validates sequential 1..N order, missing pages, duplicate scans, and cover page skips.
"""

import logging
import os
import re
import threading
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

logger = logging.getLogger("OSM_Page_Validator")


def _get_easyocr_dirs() -> Tuple[str, str]:
    """Finds the local EasyOCR model directory and user_network directory to avoid permission issues and ensure offline readiness."""
    candidates = [
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models", "easyocr")),
        os.path.abspath("models/easyocr"),
    ]
    model_dir = candidates[0]
    for d in candidates:
        if os.path.isdir(d) and os.path.exists(os.path.join(d, "craft_mlt_25k.pth")):
            model_dir = d
            break
    user_net_dir = os.path.join(model_dir, "user_network")
    try:
        os.makedirs(user_net_dir, exist_ok=True)
    except Exception:
        pass
    return model_dir, user_net_dir


class PageNumberValidator:
    _easyocr_reader = None
    _easyocr_attempted: bool = False
    _reader_lock = threading.Lock()

    @classmethod
    def get_ocr_reader(cls):
        """
        Lazy singleton initialization of EasyOCR reader with GPU if available, fallback to CPU.
        Uses double-checked thread-locking to prevent race conditions across background threads.
        Caches initialization state so failed attempts fail fast without blocking subsequent calls.
        PyTorch and EasyOCR are imported on-demand to prevent 6+ second module import freezes.
        Reuses reader cached in CZUROCREngine if already initialized.
        """
        if cls._easyocr_reader is not None:
            return cls._easyocr_reader

        with cls._reader_lock:
            if cls._easyocr_reader is not None:
                return cls._easyocr_reader

            # Fast reuse: check if CZUROCREngine already initialized an 'en' reader
            try:
                from czur_app.czur_ocr_engine import CZUROCREngine
                for k, rdr in getattr(CZUROCREngine, "_readers_cache", {}).items():
                    if k.startswith("en_") and rdr is not None:
                        cls._easyocr_reader = rdr
                        cls._easyocr_attempted = True
                        return cls._easyocr_reader
            except Exception:
                pass

            try:
                import easyocr
                import torch
                has_cuda = torch.cuda.is_available()
                model_dir, user_net_dir = _get_easyocr_dirs()
                logger.info(f"Initializing EasyOCR reader (CUDA available: {has_cuda}, model_dir: {model_dir})...")
                cls._easyocr_reader = easyocr.Reader(
                    ['en'],
                    gpu=has_cuda,
                    model_storage_directory=model_dir,
                    user_network_directory=user_net_dir,
                    download_enabled=False
                )
            except BaseException as e:
                logger.warning(f"Failed to initialize EasyOCR with CUDA ({e}), trying CPU...")
                try:
                    import easyocr
                    model_dir, user_net_dir = _get_easyocr_dirs()
                    cls._easyocr_reader = easyocr.Reader(
                        ['en'],
                        gpu=False,
                        model_storage_directory=model_dir,
                        user_network_directory=user_net_dir,
                        download_enabled=False
                    )
                except BaseException as ex:
                    logger.error(f"Failed to initialize EasyOCR: {ex}")
                    cls._easyocr_reader = None

            cls._easyocr_attempted = True
            return cls._easyocr_reader

    @classmethod
    def prewarm_in_background(cls):
        """Asynchronously prewarms the EasyOCR reader in a background daemon thread."""
        def _prewarm():
            try:
                cls.get_ocr_reader()
            except Exception as e:
                logger.debug(f"EasyOCR background prewarm: {e}")
        t = threading.Thread(target=_prewarm, daemon=True, name="EasyOCRPrewarm")
        t.start()

    @staticmethod
    def parse_dimensions(dim_input: Union[str, Tuple, List, None]) -> Optional[Tuple[int, int]]:
        """Parses '2193x2922', '2193,2922', (2193, 2922), or standard names ('A4') into (width, height)."""
        if not dim_input:
            return None
        if isinstance(dim_input, (list, tuple)) and len(dim_input) >= 2:
            try:
                return (int(dim_input[0]), int(dim_input[1]))
            except (ValueError, TypeError):
                return None
        if isinstance(dim_input, str):
            clean_str = dim_input.strip().lower()
            if "a4" in clean_str:
                return (2193, 2922)
            if "a3" in clean_str:
                return (3508, 4960)
            nums = re.findall(r'\d+', dim_input)
            if len(nums) >= 2:
                try:
                    return (int(nums[0]), int(nums[1]))
                except (ValueError, TypeError):
                    pass
        return None

    @staticmethod
    def parse_roi(roi_input: Union[str, Tuple, List, None]) -> Optional[Tuple[int, int, int, int]]:
        """Parses 'x,y,w,h', 'x:100, y:200, width:300, height:400', or (x, y, w, h) into integer coordinates."""
        if not roi_input:
            return None
        if isinstance(roi_input, (list, tuple)):
            if len(roi_input) >= 4:
                try:
                    return (int(roi_input[0]), int(roi_input[1]), int(roi_input[2]), int(roi_input[3]))
                except (ValueError, TypeError):
                    return None
            elif len(roi_input) == 2:
                try:
                    return (0, 0, int(roi_input[0]), int(roi_input[1]))
                except (ValueError, TypeError):
                    return None
        if isinstance(roi_input, str):
            numbers = re.findall(r'\d+', roi_input)
            if len(numbers) >= 4:
                try:
                    return (int(numbers[0]), int(numbers[1]), int(numbers[2]), int(numbers[3]))
                except (ValueError, TypeError):
                    pass
            elif len(numbers) == 2:
                try:
                    return (0, 0, int(numbers[0]), int(numbers[1]))
                except (ValueError, TypeError):
                    pass
        return None

    @classmethod
    def _extract_boxed_digit_crops(cls, resized_gray: "np.ndarray") -> List["np.ndarray"]:
        """
        Extracts clean grayscale digit crops from inside printed rectangular boxes (e.g. '[ 1 ]' or boxed page numbers).
        Uses 3-level contour hierarchy (outer box ink -> white interior -> digit ink inside) so
        the enclosing box border is completely stripped without eroding thin digits like '1'.
        """
        if resized_gray is None or resized_gray.size == 0 or cv2 is None or np is None:
            return []
        try:
            _, th = cv2.threshold(resized_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            if cv2.countNonZero(th) < th.size * 0.5:
                th = cv2.bitwise_not(th)
            inv = cv2.bitwise_not(th)
            # Bridge tiny 1-2px gaps in printed box borders on a temporary copy for hierarchy detection only
            inv_closed = cv2.morphologyEx(inv, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))

            contours, hier = cv2.findContours(inv_closed, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
            if hier is None:
                return []

            h_arr = hier[0]
            hole_to_children: Dict[int, List[Tuple[int, int, int, int]]] = {}
            for idx, c in enumerate(contours):
                p1 = int(h_arr[idx][3])
                if p1 != -1:
                    p2 = int(h_arr[p1][3])
                    # Outer enclosing box must be top-level (not nested inside an 8/0/6/9 digit stroke)
                    if p2 != -1 and int(h_arr[p2][3]) == -1:
                        cx, cy, cw, ch = cv2.boundingRect(c)
                        _, _, bw, bh = cv2.boundingRect(contours[p2])
                        _, _, hw, hh = cv2.boundingRect(contours[p1])
                        if bw >= 18 and bh >= 14 and hw >= 12 and hh >= 10 and ch >= 6 and cw >= 2:
                            hole_to_children.setdefault(p1, []).append((cx, cy, cw, ch))

            crops: List["np.ndarray"] = []
            rh, rw = resized_gray.shape[:2]
            for hole_idx, child_boxes in hole_to_children.items():
                hx, hy, hw, hh = cv2.boundingRect(contours[hole_idx])
                # Clamp strictly inside the white hole interior so outer box border pixels are excluded
                in_x0 = max(0, hx + 2)
                in_y0 = max(0, hy + 2)
                in_x1 = min(rw, hx + hw - 2)
                in_y1 = min(rh, hy + hh - 2)
                if in_x1 - in_x0 < 6 or in_y1 - in_y0 < 6:
                    continue

                # Always extract full white box interior first so thin leading digits like '1' in '[16]' aren't clipped
                full_box = resized_gray[in_y0:in_y1, in_x0:in_x1]
                if full_box.size > 0:
                    fb_scale = 48.0 / max(float(full_box.shape[0]), 1.0)
                    fb_s = cv2.resize(full_box, (0, 0), fx=fb_scale, fy=fb_scale, interpolation=cv2.INTER_CUBIC)
                    crops.append(cv2.copyMakeBorder(fb_s, 12, 12, 18, 18, cv2.BORDER_CONSTANT, value=255))

                min_cx = max(in_x0, min(b[0] for b in child_boxes) - 4)
                min_cy = max(in_y0, min(b[1] for b in child_boxes) - 4)
                max_cx = min(in_x1, max(b[0] + b[2] for b in child_boxes) + 4)
                max_cy = min(in_y1, max(b[1] + b[3] for b in child_boxes) + 4)

                if max_cx - min_cx >= 4 and max_cy - min_cy >= 6:
                    crop = resized_gray[min_cy:max_cy, min_cx:max_cx]
                    scale_d = 48.0 / max(float(crop.shape[0]), 1.0)
                    crop_s = cv2.resize(crop, (0, 0), fx=scale_d, fy=scale_d, interpolation=cv2.INTER_CUBIC)
                    padded = cv2.copyMakeBorder(crop_s, 12, 12, 18, 18, cv2.BORDER_CONSTANT, value=255)
                    crops.append(padded)
                if len(crops) >= 3:
                    break
            return crops
        except Exception as e:
            logger.debug(f"Boxed digit extraction error: {e}")
            return []

    @classmethod
    def preprocess_roi_for_ocr(cls, roi_img: "np.ndarray") -> List["np.ndarray"]:
        """
        Produces high-accuracy preprocessed variants optimized for page number recognition:
        1. Resolution normalization (target digit height ~100-160px with Lanczos/Cubic interpolation)
        2. Inner-box isolated grayscale extraction (removes rectangular frames around boxed digits like [ 1 ])
        3. Contrast enhancement via CLAHE and Bilateral noise reduction
        4. Otsu binarization + border/line suppression
        5. Adaptive Gaussian thresholding
        """
        if roi_img is None or roi_img.size == 0 or cv2 is None or np is None:
            return []

        h, w = roi_img.shape[:2]
        if h < 5 or w < 5:
            return []

        if len(roi_img.shape) == 3:
            gray = cv2.cvtColor(roi_img, cv2.COLOR_BGR2GRAY)
        else:
            gray = roi_img.copy()

        variants = []

        # Target height between 110px and 160px for optimal EasyOCR CRAFT text detection
        target_h = 135
        scale = max(1.5, min(3.8, float(target_h) / max(h, 1)))
        new_w = max(60, int(w * scale))
        new_h = max(40, int(h * scale))

        interp = cv2.INTER_LANCZOS4 if hasattr(cv2, "INTER_LANCZOS4") else cv2.INTER_CUBIC
        resized = cv2.resize(gray, (new_w, new_h), interpolation=interp)

        # Helper: add clean white padding around variant (EasyOCR CRAFT detector needs margin)
        def add_white_pad(img, pad=25):
            return cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)

        # 0. Inner-Box Digit Extraction (prioritize clean borderless digits from printed boxes like [ 1 ])
        boxed_crops = cls._extract_boxed_digit_crops(resized)
        variants.extend(boxed_crops)

        # 1. CLAHE Contrast Enhanced & Bilateral Noise Reduced (eliminates paper grain while preserving sharp digit edges)
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(6, 6))
        enhanced = clahe.apply(resized)
        denoised = cv2.bilateralFilter(enhanced, 7, 60, 60)
        gaussian = cv2.GaussianBlur(denoised, (0, 0), 1.6)
        sharpened = cv2.addWeighted(denoised, 1.5, gaussian, -0.5, 0)
        variants.append(add_white_pad(sharpened))

        # 2. Morphological Border / Box / Frame Suppression + Otsu Binarization (Catches [ 4 ], [ 5 ], [ 14 ], table cells)
        try:
            _, thresh_otsu = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            white_pixels = cv2.countNonZero(thresh_otsu)
            total_pixels = thresh_otsu.shape[0] * thresh_otsu.shape[1]
            norm_otsu = thresh_otsu if white_pixels >= total_pixels * 0.5 else cv2.bitwise_not(thresh_otsu)

            vh, vw = norm_otsu.shape[:2]
            inv_otsu = cv2.bitwise_not(norm_otsu)
            h_len = max(10, int(vw * 0.18))
            v_len = max(10, int(vh * 0.18))
            h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
            v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))

            h_lines = cv2.morphologyEx(inv_otsu, cv2.MORPH_OPEN, h_kernel)
            v_lines = cv2.morphologyEx(inv_otsu, cv2.MORPH_OPEN, v_kernel)
            borders = cv2.bitwise_or(h_lines, v_lines)

            clean_inv = cv2.bitwise_and(inv_otsu, cv2.bitwise_not(borders))
            # Morphological close to heal faint/broken matrix digit strokes
            heal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
            clean_inv = cv2.morphologyEx(clean_inv, cv2.MORPH_CLOSE, heal_kernel)
            clean_norm = cv2.bitwise_not(clean_inv)
            variants.append(add_white_pad(clean_norm, pad=25))

            # 3. Connected Component Inner Digit Contour Isolation
            contours, _ = cv2.findContours(clean_inv, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            digit_boxes = []
            for c in contours:
                cx, cy, cw, ch = cv2.boundingRect(c)
                if ch >= 10 and cw >= 3 and cw < vw * 0.88 and ch < vh * 0.92:
                    digit_boxes.append((cx, cy, cw, ch))

            if digit_boxes:
                min_x = max(0, min(b[0] for b in digit_boxes) - 6)
                min_y = max(0, min(b[1] for b in digit_boxes) - 6)
                max_x = min(vw, max(b[0] + b[2] for b in digit_boxes) + 6)
                max_y = min(vh, max(b[1] + b[3] for b in digit_boxes) + 6)
                crop_digit = clean_norm[min_y:max_y, min_x:max_x]
                if crop_digit.size > 0:
                    variants.append(add_white_pad(crop_digit, pad=30))
        except Exception as e:
            logger.debug(f"Border removal variant error: {e}")

        # 4. Adaptive Thresholding fallback (non-uniform shadows from overhead scanner lamps)
        thresh_adapt = cv2.adaptiveThreshold(enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 8)
        variants.append(add_white_pad(thresh_adapt))

        return variants

    @classmethod
    def compute_candidate_rois(
        cls,
        img_shape: Tuple[int, int],
        page_no_position: Union[str, Tuple, List, None] = None,
        template_dimension: Union[str, Tuple, List, None] = None,
        expected_page: Optional[int] = None
    ) -> List[Tuple[str, Tuple[int, int, int, int]]]:
        """
        Generates prioritized list of (zone_name, (x, y, w, h)) candidate bounding boxes:
        - Resolves template canvas coordinates to image dimensions
        - Automatically handles 2-page landscape facing spreads (left vs right page projection)
        - Includes intelligent fallback search bands (bottom-left, bottom-right, bottom-center, top headers)
        - Orders candidates based on expected page parity (odd on right, even on left for standard spreads)
        """
        h_img, w_img = img_shape[:2]
        if h_img <= 0 or w_img <= 0:
            return []

        is_spread = (w_img > 1.15 * h_img)
        candidates = []

        roi = cls.parse_roi(page_no_position)
        tpl_dims = cls.parse_dimensions(template_dimension)

        if roi:
            rx, ry, rw, rh = roi
            # If template dimensions not specified, infer canvas if coordinates are large
            if not tpl_dims:
                if rx > w_img or ry > h_img or (rw + rx) > w_img or (rh + ry) > h_img or ry > 1200:
                    tpl_dims = (2193, 2922)
                else:
                    tpl_dims = (w_img, h_img)

            tpl_w, tpl_h = max(tpl_dims[0], 1), max(tpl_dims[1], 1)

            if is_spread:
                # 2-Page Spread: Single-page canvas projects to Left Page and Right Page
                rel_cx = (rx + rw / 2.0) / float(tpl_w)
                rel_cy = (ry + rh / 2.0) / float(tpl_h)

                # Relative width and height with generous margin
                box_w = max(int((rw / float(tpl_w)) * (w_img * 0.5) * 1.5), int(w_img * 0.18))
                box_h = max(int((rh / float(tpl_h)) * h_img * 1.5), int(h_img * 0.10))

                # Left page center and ROI
                cx_l = int((w_img * 0.5) * rel_cx)
                if cx_l < int(w_img * 0.12):
                    cx_l = int(w_img * 0.28)
                lx = max(0, min(cx_l - box_w // 2, w_img - box_w))
                ly = max(0, min(int(h_img * rel_cy) - box_h // 2, h_img - box_h))
                left_cand = ("tpl_left", (lx, ly, box_w, box_h))

                # Right page center (offset by 0.5 * w_img)
                cx_r = int(w_img * 0.5 + (w_img * 0.5) * rel_cx)
                rx_p = max(0, min(cx_r - box_w // 2, w_img - box_w))
                ry_p = max(0, min(int(h_img * rel_cy) - box_h // 2, h_img - box_h))
                right_cand = ("tpl_right", (rx_p, ry_p, box_w, box_h))

                # Standard right half center fallback (avoids margin shift)
                cx_r_c = int(w_img * 0.73)
                rx_c = max(0, min(cx_r_c - box_w // 2, w_img - box_w))
                right_cand_center = ("tpl_right_center", (rx_c, ry_p, box_w, box_h))

                # Direct full-image projection (in case template was defined on the full spread canvas)
                sx_d = float(w_img) / float(tpl_w)
                sy_d = float(h_img) / float(tpl_h)
                dx = max(0, min(int(rx * sx_d), w_img - 10))
                dy = max(0, min(int(ry * sy_d), h_img - 10))
                dw = max(10, min(int(rw * sx_d * 1.3), w_img - dx))
                dh = max(10, min(int(rh * sy_d * 1.3), h_img - dy))
                direct_cand = ("tpl_direct", (dx, dy, dw, dh))

                if expected_page is not None and expected_page % 2 == 1:
                    candidates.extend([right_cand_center, right_cand, left_cand, direct_cand])
                else:
                    candidates.extend([left_cand, right_cand_center, right_cand, direct_cand])
            else:
                # Single portrait / flat page
                sx = float(w_img) / float(tpl_w)
                sy = float(h_img) / float(tpl_h)
                box_w = max(int(rw * sx * 1.3), int(w_img * 0.20))
                box_h = max(int(rh * sy * 1.3), int(h_img * 0.08))
                cx = int((rx + rw / 2.0) * sx)
                cy = int((ry + rh / 2.0) * sy)
                px = max(0, min(cx - box_w // 2, w_img - box_w))
                py = max(0, min(cy - box_h // 2, h_img - box_h))
                candidates.append(("tpl_single", (px, py, box_w, box_h)))

        # Fallback zones
        if is_spread:
            fb_left_bot = ("fb_left_bot", (int(w_img * 0.18), int(h_img * 0.80), int(w_img * 0.32), int(h_img * 0.19)))
            fb_right_bot = ("fb_right_bot", (int(w_img * 0.55), int(h_img * 0.80), int(w_img * 0.35), int(h_img * 0.19)))
            fb_center_bot = ("fb_center_bot", (int(w_img * 0.35), int(h_img * 0.80), int(w_img * 0.30), int(h_img * 0.19)))
            fb_left_top = ("fb_left_top", (int(w_img * 0.18), int(h_img * 0.04), int(w_img * 0.34), int(h_img * 0.25)))
            fb_right_top = ("fb_right_top", (int(w_img * 0.55), int(h_img * 0.04), int(w_img * 0.38), int(h_img * 0.25)))

            if expected_page is not None and expected_page % 2 == 1:
                candidates.extend([fb_right_bot, fb_left_bot, fb_right_top, fb_left_top, fb_center_bot])
            else:
                candidates.extend([fb_left_bot, fb_right_bot, fb_left_top, fb_right_top, fb_center_bot])
        else:
            fb_bot_center = ("fb_bot_center", (int(w_img * 0.20), int(h_img * 0.80), int(w_img * 0.60), int(h_img * 0.19)))
            fb_bot_right = ("fb_bot_right", (int(w_img * 0.55), int(h_img * 0.80), int(w_img * 0.42), int(h_img * 0.19)))
            fb_top_right = ("fb_top_right", (int(w_img * 0.55), int(h_img * 0.02), int(w_img * 0.42), int(h_img * 0.22)))
            fb_top_center = ("fb_top_center", (int(w_img * 0.20), int(h_img * 0.02), int(w_img * 0.60), int(h_img * 0.22)))
            candidates.extend([fb_bot_center, fb_bot_right, fb_top_right, fb_top_center])

        # Deduplicate candidate boxes while preserving order
        unique_candidates = []
        seen_boxes = set()
        for name, box in candidates:
            qbox = (box[0] // 25, box[1] // 25, box[2] // 25, box[3] // 25)
            if qbox not in seen_boxes:
                seen_boxes.add(qbox)
                unique_candidates.append((name, box))

        return unique_candidates

    @classmethod
    def extract_page_number_from_text(cls, text: str, expected_page: Optional[int] = None) -> Optional[int]:
        """
        Parses detected OCR text string to accurately extract the integer page number.
        Handles:
        - Labels: "Page 5", "PAGE 05", "Pg. 5", "p. 5", "p-5", "Page No. 5", "Page No: 5", "Page# 5"
        - Fractions: "5/32", "5 / 32", "5 of 32", "Page 5 of 32", "05/32"
        - Enclosures: "[ 5 ]", "( 5 )", "- 5 -", "| 5 |", "{ 5 }", "< 5 >", "~ 5 ~"
        - Plain digits: "5", "05", "005"
        - Bracket error correction (where '[' or '[1' is misread as '3')
        - OCR character substitutions (e.g. 'O'/'o'->0, 'l'/'I'/'|'->1, 'S'/'s'->5, 'B'->8, 'Z'->2)
        """
        if not text:
            return None

        raw_str = text.strip()
        lower_str = raw_str.lower()

        # 1. Fraction patterns: "5/32", "5 / 32", "5 of 32", "page 5 of 32", "page 5 / 32"
        frac_match = re.search(r'(?:page|pg|p|no)?\s*[:#-]?\s*(\d{1,3})\s*(?:/|of|-)\s*\d{1,3}', lower_str)
        if frac_match:
            try:
                val = int(frac_match.group(1))
                if 1 <= val <= 999:
                    return val
            except ValueError:
                pass

        # 2. Label patterns: "Page 5", "Page: 5", "Page No: 5", "Pg 5", "P. 5", "Page - 5", "Page #5"
        label_match = re.search(r'(?:page\s*no\.?|page|pageno|pg\.?|p\.?|no\.?)\s*[:#\.\-\_\s]\s*(\d{1,3})', lower_str)
        if label_match:
            try:
                val = int(label_match.group(1))
                if 1 <= val <= 999:
                    return val
            except ValueError:
                pass

        # 3. Clean framing symbols
        cleaned_symbols = re.sub(r'[\[\]\(\)\|\{\}\\\/\_\-\~\<\>\:\#\.\,\*\+]', ' ', raw_str)
        tokens = cleaned_symbols.split()

        # 4. Check if expected_page appears explicitly in tokens or bracket misreads
        if expected_page is not None:
            exp_str = str(expected_page)
            clean_strip = raw_str.strip()
            # Bracket '[' or '[1' misread as '3' or '4' (e.g. '[ 13 ]' -> '43', '[ 14 ]' -> '34', '[ 18 ]' -> '38'/'48', '[ 1 ]' -> '31')
            suffix = exp_str[-1]
            if len(exp_str) == 2 and exp_str[0] == "1":
                if clean_strip in (f"3{suffix}", f"4{suffix}", f"3{exp_str}", f"4{exp_str}", f"[{exp_str}", f"{exp_str}]", f"[{exp_str}]"):
                    return expected_page
            elif len(exp_str) == 1:
                if clean_strip in (f"3{exp_str}", f"4{exp_str}", f"[{exp_str}", f"{exp_str}]", f"[{exp_str}]"):
                    return expected_page

            for tok in tokens:
                if tok.isdigit() and int(tok) == expected_page:
                    return expected_page

        # 5. Standalone pure digit sequences (e.g. " 5 ", "05", " 14 ")
        digits = re.findall(r'\b\d{1,3}\b', cleaned_symbols)
        if digits:
            candidates = [int(d) for d in digits if 1 <= int(d) <= 999]
            if candidates:
                if expected_page is not None and expected_page in candidates:
                    return expected_page
                return candidates[0]

        # 6. OCR character error correction for common letter-digit confusions
        char_map = {
            'o': '0', 'O': '0', 'Q': '0', 'D': '0',
            'l': '1', 'I': '1', 'i': '1', '|': '1', '!': '1',
            'z': '2', 'Z': '2',
            's': '5', 'S': '5', '$': '5',
            'b': '6', 'G': '6',
            'B': '8',
            'q': '9', 'g': '9'
        }

        # Check explicit label token followed by a value token
        for idx, token in enumerate(tokens):
            tok_lower = token.lower()
            if tok_lower in ("page", "pg", "p", "no", "pageno", "p.", "pg.", "no.") and idx + 1 < len(tokens):
                next_tok = tokens[idx + 1]
                if next_tok.isdigit():
                    return int(next_tok)
                mapped = "".join(char_map.get(c, c) for c in next_tok)
                if mapped.isdigit() and len(mapped) <= 3:
                    return int(mapped)

        # 7. Token-level digit recovery with OCR substitution (e.g., "| l |", "[ I ]", "O5")
        for token in tokens:
            if token.lower() in ("page", "pg", "p", "no", "of"):
                continue
            mapped = "".join(char_map.get(c, c) for c in token)
            if mapped.isdigit() and 1 <= int(mapped) <= 999:
                return int(mapped)

        # 8. Fallback: extract all numeric digits from the string
        pure_digits = re.sub(r'[^\d]', '', raw_str)
        if pure_digits and len(pure_digits) <= 3:
            try:
                val = int(pure_digits)
                if 1 <= val <= 999:
                    return val
            except ValueError:
                pass

        return None

    @classmethod
    def detect_spread_page_numbers(
        cls,
        image_input: Union[str, "np.ndarray"],
        template_config: Optional[Dict[str, Any]] = None,
        expected_left_page: Optional[int] = None,
        expected_right_page: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Extracts both Left and Right page numbers from an open 2-page facing spread.
        Splits image into left half and right half and runs targeted OCR extraction on both.
        Returns:
            {
                "is_spread": True,
                "left_page": Optional[int],
                "right_page": Optional[int],
                "raw_text": str,
                "confidence": float,
                "success": bool
            }
        """
        np_img = None
        if isinstance(image_input, str):
            if os.path.exists(image_input) and cv2 is not None:
                np_img = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(image_input, np.ndarray if np is not None else object):
            np_img = image_input

        if np_img is None or np_img.size == 0:
            return {"is_spread": False, "left_page": None, "right_page": None, "raw_text": "", "confidence": 0.0, "success": False}

        h, w = np_img.shape[:2]
        mid_x = w // 2
        left_half = np_img[:, :mid_x]
        right_half = np_img[:, mid_x:]

        left_res = cls.read_page_number_from_image(left_half, expected_page=expected_left_page, template_config=template_config)
        right_cfg = dict(template_config) if template_config else {}
        if template_config and template_config.get("right_page_no_position"):
            right_cfg["page_no_position"] = template_config.get("right_page_no_position")
        right_res = cls.read_page_number_from_image(right_half, expected_page=expected_right_page, template_config=right_cfg)

        l_page = left_res.get("page_number")
        r_page = right_res.get("page_number")

        # Mathematical coupling in standard facing booklet spreads: left is even, right is left + 1
        if l_page is not None and r_page is None:
            r_page = l_page + 1
        elif r_page is not None and l_page is None and r_page > 1:
            l_page = r_page - 1

        conf = max(float(left_res.get("confidence", 0.0)), float(right_res.get("confidence", 0.0)))
        raw = f"L: '{left_res.get('raw_text', '')}' | R: '{right_res.get('raw_text', '')}'"

        return {
            "is_spread": True,
            "left_page": l_page,
            "right_page": r_page,
            "raw_text": raw,
            "confidence": conf,
            "success": (l_page is not None or r_page is not None)
        }

    @classmethod
    def read_page_number_from_image(
        cls,
        image_input: Union[str, "np.ndarray"],
        page_no_position: Union[str, Tuple, List, None] = None,
        expected_page: Optional[int] = None,
        template_config: Optional[Dict[str, Any]] = None,
        template_dimension: Optional[Union[str, Tuple[int, int]]] = None
    ) -> Dict[str, Any]:
        """
        Extracts page number by cropping ROI and running robust multi-pass OCR.
        Supports:
        - Automatic coordinate scaling between template canvas (e.g. 2193x2922) and image size
        - Automatic 2-page landscape facing spread handling (Left Page vs Right Page)
        - Multi-zone fallback searching across bottom and top margins
        - Enclosed digit handling ([ 1 ], (28), etc.)

        Returns:
            {
                "page_number": Optional[int],
                "raw_text": str,
                "confidence": float,
                "success": bool,
                "zone": str
            }
        """
        # Resolve parameters from template_config if provided
        if template_config:
            if page_no_position is None:
                page_no_position = template_config.get("page_no_position")
            if template_dimension is None:
                template_dimension = template_config.get("page_dimension")
            if expected_page is None and "expected_page" in template_config:
                expected_page = template_config.get("expected_page")

        # Load image
        np_img = None
        if isinstance(image_input, str):
            if os.path.exists(image_input) and cv2 is not None:
                np_img = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(image_input, np.ndarray if np is not None else object):
            np_img = image_input

        if np_img is None or np_img.size == 0:
            return {"page_number": None, "raw_text": "", "confidence": 0.0, "success": False, "zone": ""}

        reader = cls.get_ocr_reader()
        if reader is None:
            return {"page_number": None, "raw_text": "EasyOCR not initialized", "confidence": 0.0, "success": False, "zone": ""}

        h, w = np_img.shape[:2]

        # Determine candidate ROIs:
        # If image is already a small cropped snippet (e.g. from Visual Template Editor test), use it directly
        if w <= 800 and h <= 400:
            candidate_rois = [("direct_crop", (0, 0, w, h))]
        else:
            candidate_rois = cls.compute_candidate_rois(
                img_shape=(h, w),
                page_no_position=page_no_position,
                template_dimension=template_dimension,
                expected_page=expected_page
            )

        if not candidate_rois:
            candidate_rois = [("default_roi", (0, 0, w, h))]

        # Separate into Tier 1 (Template-derived ROIs) and Tier 2 (Generic fallback margin search)
        tier1_rois = [c for c in candidate_rois if c[0].startswith("tpl_")]
        tier2_rois = [c for c in candidate_rois if not c[0].startswith("tpl_")]
        tiers = [tier1_rois, tier2_rois] if tier1_rois else [tier2_rois]

        best_page_no = None
        best_text = ""
        best_conf = 0.0
        best_zone = ""
        found_match = False

        # Optional torch inference context for zero autograd overhead
        try:
            import torch
            inf_ctx = torch.inference_mode()
        except Exception:
            from contextlib import nullcontext
            inf_ctx = nullcontext()

        with inf_ctx:
            for t_idx, tier in enumerate(tiers):
                for zone_name, (cx, cy, cw, ch) in tier:
                    roi_crop = np_img[cy:cy+ch, cx:cx+cw]
                    if roi_crop is None or roi_crop.size == 0:
                        continue

                    preprocessed_variants = cls.preprocess_roi_for_ocr(roi_crop)
                    if not preprocessed_variants:
                        preprocessed_variants = [roi_crop]

                    for v_idx, variant in enumerate(preprocessed_variants):
                        try:
                            # Pre-isolated boxed-digit crops (height ~72px) run direct CRNN recognition
                            # so narrow strokes like '1' aren't dropped by CRAFT region proposals.
                            is_pure_digit_crop = (variant.shape[0] <= 85 and variant.shape[1] <= 220)
                            if is_pure_digit_crop and hasattr(reader, "recognize"):
                                results = reader.recognize(
                                    variant,
                                    allowlist='0123456789',
                                    detail=1,
                                )
                            else:
                                allow_chars = '0123456789[]()-/: abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ' if v_idx < 2 else '0123456789[]()-/: '
                                results = reader.readtext(
                                    variant,
                                    allowlist=allow_chars,
                                    text_threshold=0.20,
                                    low_text=0.10,
                                    link_threshold=0.15,
                                    batch_size=8,
                                    canvas_size=1280,
                                    mag_ratio=1.5,
                                    paragraph=False,
                                    detail=1
                                )

                            for item in results:
                                bbox, text, conf = item
                                parsed_no = cls.extract_page_number_from_text(text, expected_page=expected_page)

                                if parsed_no is not None:
                                    conf_val = float(conf)
                                    if expected_page is not None and parsed_no == expected_page:
                                        conf_val = max(conf_val, 0.98)
                                        best_page_no = parsed_no
                                        best_text = text
                                        best_conf = conf_val
                                        best_zone = zone_name
                                        found_match = True
                                        break

                                    is_fuller_multidigit = (
                                        best_page_no is not None
                                        and best_zone == zone_name
                                        and len(str(parsed_no)) > len(str(best_page_no))
                                        and str(parsed_no).endswith(str(best_page_no))
                                        and conf_val >= 0.50
                                    )
                                    if is_fuller_multidigit or conf_val > best_conf or best_page_no is None:
                                        best_page_no = parsed_no
                                        best_text = text
                                        best_conf = conf_val
                                        best_zone = zone_name

                            # Early exit immediately if we found the expected page
                            if found_match:
                                break
                            # If no expected_page specified, exit early on high-confidence detection
                            if expected_page is None and best_page_no is not None and best_conf >= 0.85:
                                found_match = True
                                break
                        except Exception as e:
                            logger.debug(f"OCR zone {zone_name} var {v_idx} error: {e}")

                    if found_match:
                        break

                # If Tier 1 found an exact expected match (or high-confidence digit when expected is None), skip Tier 2 completely
                if found_match or (expected_page is None and best_page_no is not None and best_conf >= 0.75):
                    break

        return {
            "page_number": best_page_no,
            "raw_text": best_text,
            "confidence": best_conf,
            "success": best_page_no is not None,
            "zone": best_zone
        }

    @classmethod
    def validate_page_sequence_on_scan(
        cls,
        image_input: Union[str, "np.ndarray"],
        scan_idx: int,
        template_config: Optional[Dict[str, Any]] = None,
        previous_detected_pages: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """
        Validates page sequence on every scan according to template configuration:
        1. Checks if template has page numbering enabled (has_page_number).
        2. Handles skip cover pages (skip_pages).
        3. Calculates expected page number using configured page_range (e.g. '1-32', '5-36').
        4. Detects OCR page number from image with high speed.
        5. Validates sequence:
           - In-sequence match (det_page == expected_page)
           - Duplicate page detection (already in previous_detected_pages)
           - Sequence jump / gap / skipped pages (det_page > expected_page)
           - Out of order / backward pages (det_page < expected_page)
           - Out of range (det_page < range_start or det_page > range_end)
           - Undetected page number

        Returns a rich status dict with is_seq_valid, status, seq_error_type, etc.
        """
        template_config = template_config or {}
        has_page_number = bool(template_config.get("has_page_number", True))
        skip_pages = int(template_config.get("skip_pages", 0) or 0)
        total_pages = int(template_config.get("total_pages", 32) or 32)

        # 1. Parse configured page range
        page_range_str = str(template_config.get("page_range", "") or "").strip()
        range_start = 1
        range_end = max(1, total_pages - skip_pages)
        if page_range_str:
            m = re.match(r"(\d+)\s*[-to]+\s*(\d+)", page_range_str)
            if m:
                range_start = int(m.group(1))
                range_end = int(m.group(2))

        # 2. Check if page numbering is disabled in template
        if not has_page_number:
            return {
                "scan_idx": scan_idx,
                "is_skipped": False,
                "expected_page": None,
                "detected_page": None,
                "raw_text": "[Page Number Check Disabled in Template]",
                "confidence": 1.0,
                "is_seq_valid": True,
                "status": "DISABLED_BY_CONFIG",
                "seq_error_type": None,
                "details": "Page number validation is disabled in template configuration."
            }

        # 3. Check if this is a cover / skipped page
        if scan_idx <= skip_pages:
            return {
                "scan_idx": scan_idx,
                "is_skipped": True,
                "expected_page": None,
                "detected_page": None,
                "raw_text": f"[Cover Page {scan_idx}]",
                "confidence": 1.0,
                "is_seq_valid": True,
                "status": f"COVER_PAGE (Skip {scan_idx}/{skip_pages})",
                "seq_error_type": None,
                "details": f"Cover / instruction page {scan_idx} of {skip_pages} skipped per configuration."
            }

        pages_per_image = int(template_config.get("pages_per_image", 1) or 1)
        if template_config.get("page_layout") == "facing_spread":
            pages_per_image = 2
        first_spread_cover = bool(template_config.get("first_spread_inside_cover", False))

        # Check if inside cover page on first split spread
        if first_spread_cover and scan_idx == skip_pages + 1:
            # First check if this scan is inside front cover
            pass

        # 4. Compute expected page number for this scan
        offset = scan_idx - 1 - skip_pages
        expected_page = range_start + offset

        # 5. Resolve side-aware ROI (use right_page_no_position when scanning a right spread half)
        page_no_pos = template_config.get("page_no_position")
        is_right_half_file = False
        if isinstance(image_input, str) and image_input:
            low_p = image_input.lower()
            is_right_half_file = any(suf in low_p for suf in ("_right.", "_pr."))
        eff_tpl_cfg = template_config
        if is_right_half_file and template_config.get("right_page_no_position"):
            page_no_pos = template_config.get("right_page_no_position")
            eff_tpl_cfg = dict(template_config)
            eff_tpl_cfg["page_no_position"] = page_no_pos

        ocr_res = cls.read_page_number_from_image(
            image_input,
            page_no_position=page_no_pos,
            expected_page=expected_page,
            template_config=eff_tpl_cfg
        )
        det_page = ocr_res.get("page_number")
        raw_text = ocr_res.get("raw_text", "")
        conf = float(ocr_res.get("confidence", 0.0))

        # Check if spread image with two facing pages
        is_spread_img = False
        if isinstance(image_input, np.ndarray if np is not None else object):
            is_spread_img = (image_input.shape[1] > 1.15 * image_input.shape[0])
        elif isinstance(image_input, str) and os.path.exists(image_input) and cv2 is not None:
            try:
                chk_dec = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
                if chk_dec is not None:
                    is_spread_img = (chk_dec.shape[1] > 1.15 * chk_dec.shape[0])
            except Exception:
                pass

        if is_spread_img:
            if pages_per_image == 2:
                # Sequence progresses by 2 pages per scan spread
                s = scan_idx - skip_pages
                if s == 1 and first_spread_cover:
                    exp_l = None
                    exp_r = range_start
                elif first_spread_cover:
                    exp_l = range_start + 1 + 2 * (s - 2)
                    exp_r = exp_l + 1
                else:
                    exp_l = range_start + 2 * (s - 1)
                    exp_r = exp_l + 1
            else:
                exp_l = expected_page if (expected_page % 2 == 0) else max(1, expected_page - 1)
                exp_r = exp_l + 1

            try:
                spread_info = cls.detect_spread_page_numbers(
                    image_input,
                    template_config=template_config,
                    expected_left_page=exp_l,
                    expected_right_page=exp_r
                )
                if spread_info.get("success"):
                    l_det = spread_info.get("left_page")
                    r_det = spread_info.get("right_page")
                    spread_matched = (
                        (exp_l is not None and l_det == exp_l) or
                        (r_det == exp_r) or
                        (det_page in (exp_l, exp_r)) or
                        (pages_per_image == 2 and r_det == exp_r)
                    )
                    if spread_matched:
                        det_page = r_det if (r_det == exp_r) else (l_det or expected_page)
                        raw_text = spread_info.get("raw_text", raw_text)
                        conf = max(conf, float(spread_info.get("confidence", 0.0)))
                        prev_pages_chk = previous_detected_pages or []
                        dup_pages = [p for p in (l_det, r_det) if p is not None and p in prev_pages_chk]
                        if dup_pages:
                            dup_p = dup_pages[0]
                            return {
                                "scan_idx": scan_idx,
                                "is_skipped": False,
                                "expected_page": exp_r,
                                "detected_page": dup_p,
                                "raw_text": raw_text,
                                "confidence": conf,
                                "is_seq_valid": False,
                                "status": f"✖ Duplicate Page {dup_p}! (Already scanned)",
                                "seq_error_type": "DUPLICATE",
                                "details": f"Spread contains Page {dup_p}, which was already captured earlier in this booklet.",
                                "zone": "spread"
                            }
                        if pages_per_image == 2:
                            return {
                                "scan_idx": scan_idx,
                                "is_skipped": False,
                                "expected_page": exp_r,
                                "detected_page": det_page,
                                "raw_text": raw_text,
                                "confidence": conf,
                                "is_seq_valid": True,
                                "status": f"✔ Spread Pages ({l_det or 'Cover'}, {r_det or 'Page'}) in Sequence",
                                "seq_error_type": None,
                                "details": f"Facing spread correctly matched Pages ({l_det}, {r_det}).",
                                "zone": "spread"
                            }
                    else:
                        # Spread OCR succeeded cleanly but neither half matched expected (e.g. skipped spread!)
                        spread_cand = l_det if (l_det is not None and exp_l is not None and l_det != exp_l) else (r_det or l_det)
                        if spread_cand is not None:
                            det_page = spread_cand
                            raw_text = spread_info.get("raw_text", raw_text)
                            conf = max(conf, float(spread_info.get("confidence", 0.0)))
                            if r_det is not None and exp_r is not None and r_det > exp_r:
                                expected_page = exp_l if (l_det is not None and exp_l is not None and l_det > exp_l) else exp_r
            except Exception as e:
                logger.debug(f"Spread detection error: {e}")

        # Check for unnumbered inside cover page
        if first_spread_cover and scan_idx == skip_pages + 1 and det_page is None:
            clean_raw = str(raw_text).lower()
            if any(kw in clean_raw for kw in ["कृपया", "शीट", "please", "write", "notice", "instruction", "परीक्षार्थी"]) or len(clean_raw) > 5:
                return {
                    "scan_idx": scan_idx,
                    "is_skipped": True,
                    "expected_page": None,
                    "detected_page": None,
                    "raw_text": raw_text,
                    "confidence": 1.0,
                    "is_seq_valid": True,
                    "status": "INSIDE_COVER (Instruction Page - Skipped)",
                    "seq_error_type": None,
                    "details": "Inside front cover instructions skipped per template configuration.",
                    "zone": "inside_cover"
                }

        # 6. Evaluate sequence according to configuration and history
        prev_pages = previous_detected_pages or []
        is_seq_valid = True
        seq_error_type = None
        details = ""

        prior_gap_missing: List[int] = []
        non_none_prev = [(i, p) for i, p in enumerate(prev_pages) if p is not None]
        if det_page is not None and non_none_prev:
            last_prev_idx, last_prev = max(non_none_prev, key=lambda item: (item[1], item[0]))
            slot_diff = len(prev_pages) - last_prev_idx
            page_diff = det_page - last_prev
            if page_diff > slot_diff and det_page > last_prev + 1:
                prev_set = {p for _, p in non_none_prev}
                prior_gap_missing = [p for p in range(last_prev + 1, det_page) if p not in prev_set]

        if det_page is None:
            is_seq_valid = False
            seq_error_type = "UNDETECTED"
            status = f"⚠ Page Undetected (Expected Page {expected_page})"
            details = f"Could not recognize page number in designated ROI. Expected Page {expected_page}."
        elif det_page in prev_pages:
            is_seq_valid = False
            seq_error_type = "DUPLICATE"
            status = f"✖ Duplicate Page {det_page}! (Already scanned)"
            details = f"Page {det_page} was already captured earlier in this booklet."
        elif det_page < range_start or det_page > range_end:
            is_seq_valid = False
            seq_error_type = "OUT_OF_RANGE"
            status = f"✖ Out of Range: Page {det_page} (Allowed: {range_start}-{range_end})"
            details = f"Detected page {det_page} lies outside configured template range {range_start}-{range_end}."
        elif det_page > expected_page or prior_gap_missing:
            is_seq_valid = False
            seq_error_type = "JUMP"
            if det_page > expected_page and not prior_gap_missing:
                miss_start = expected_page
                gap = det_page - expected_page
            elif prior_gap_missing:
                miss_start = prior_gap_missing[0]
                gap = len(prior_gap_missing)
            else:
                miss_start = expected_page
                gap = det_page - expected_page
            miss_label = f"Page {miss_start}" if gap == 1 else f"Pages {miss_start}-{det_page - 1}"
            status = f"✖ Sequence Jump: Missing {miss_label} (Detected Page {det_page})"
            details = f"User may have turned multiple pages or skipped {gap} page(s). Expected {miss_start}, detected {det_page}."
        elif det_page == expected_page:
            is_seq_valid = True
            seq_error_type = None
            status = f"✔ Page {det_page} (In Sequence)"
            details = f"Page {det_page} strictly matches expected sequence position."
        else:
            is_seq_valid = False
            seq_error_type = "MISMATCH"
            status = f"✖ Sequence Mismatch: Expected Page {expected_page}, got Page {det_page}"
            details = f"Page number {det_page} does not match expected sequence page {expected_page}."

        return {
            "scan_idx": scan_idx,
            "is_skipped": False,
            "expected_page": expected_page,
            "detected_page": det_page,
            "raw_text": raw_text,
            "confidence": conf,
            "is_seq_valid": is_seq_valid,
            "status": status,
            "seq_error_type": seq_error_type,
            "details": details,
            "zone": ocr_res.get("zone", "")
        }

    @classmethod
    def validate_folder_page_numbers(
        cls,
        folder_path: str,
        template_config: Optional[Dict[str, Any]] = None,
        skip_first_n: int = 0
    ) -> Tuple[bool, Dict[str, Any]]:
        """
        Validates page numbers across an entire booklet folder.
        Checks:
        1. Total page count match with template
        2. Sequence order (1, 2, 3... N)
        3. Missing pages
        4. Duplicate pages
        5. Skipped cover pages
        """
        from .file_loader import FileLoader

        images = FileLoader.get_booklet_images(folder_path)
        return cls.validate_images_list(images, template_config=template_config, skip_first_n=skip_first_n)

    @classmethod
    def validate_images_list(
        cls,
        image_paths: List[str],
        template_config: Optional[Dict[str, Any]] = None,
        skip_first_n: int = 0
    ) -> Tuple[bool, Dict[str, Any]]:
        """
        Validates page sequence across a list of image paths.
        """
        template_config = template_config or {}
        page_no_pos = template_config.get("page_no_position", "1850,150,300,150")
        total_expected = int(template_config.get("total_pages", len(image_paths)))
        skip_count = int(template_config.get("skip_pages", skip_first_n))

        detected_sequence = []
        page_details = []
        errors = []

        total_scanned = len(image_paths)
        if total_expected > 0 and total_scanned != total_expected:
            errors.append(f"Page Count Mismatch: Expected {total_expected} pages, found {total_scanned} images.")

        for idx, img_path in enumerate(image_paths):
            page_idx = idx + 1
            is_skipped = (idx < skip_count)

            if is_skipped:
                # Cover page or skipped page: not expected to have sequential page number
                detail = {
                    "image_path": img_path,
                    "index": page_idx,
                    "detected_page": None,
                    "raw_text": "[Cover / Skipped Page]",
                    "confidence": 1.0,
                    "is_valid": True,
                    "status": "SKIPPED_COVER"
                }
                page_details.append(detail)
                continue

            # Compute expected relative page number
            expected_page_no = page_idx - skip_count

            # Run OCR on page with expected page hint and template config
            ocr_res = cls.read_page_number_from_image(
                img_path,
                page_no_position=page_no_pos,
                expected_page=expected_page_no,
                template_config=template_config
            )
            det_page = ocr_res["page_number"]
            raw_txt = ocr_res["raw_text"]
            conf = ocr_res["confidence"]

            if det_page is not None:
                detected_sequence.append(det_page)
                page_status = "VALID" if det_page == expected_page_no else "MISMATCH"
            else:
                page_status = "UNDETECTED"

            is_page_ok = (det_page == expected_page_no)
            if not is_page_ok and det_page is not None:
                errors.append(f"Image {page_idx} ({os.path.basename(img_path)}): Expected Page {expected_page_no}, but detected Page {det_page}.")
            elif det_page is None:
                errors.append(f"Image {page_idx} ({os.path.basename(img_path)}): Could not read page number (expected Page {expected_page_no}).")

            page_details.append({
                "image_path": img_path,
                "index": page_idx,
                "expected_page": expected_page_no,
                "detected_page": det_page,
                "raw_text": raw_txt,
                "confidence": conf,
                "is_valid": is_page_ok,
                "status": page_status
            })

        # Check for duplicates
        seen = set()
        duplicates = []
        for p in detected_sequence:
            if p in seen and p not in duplicates:
                duplicates.append(p)
            seen.add(p)

        if duplicates:
            errors.append(f"Duplicate Pages Detected: {duplicates}")

        # Check for missing pages in expected sequence 1..expected_count
        expected_seq_count = total_expected - skip_count if total_expected > 0 else total_scanned - skip_count
        expected_set = set(range(1, max(expected_seq_count + 1, 1)))
        detected_set = set(detected_sequence)
        missing_pages = sorted(list(expected_set - detected_set))

        if missing_pages and len(detected_sequence) > 0:
            errors.append(f"Missing Pages: {missing_pages}")

        # Check if strictly sequential
        is_strictly_ordered = (detected_sequence == sorted(detected_sequence))
        if not is_strictly_ordered and len(detected_sequence) > 1:
            errors.append("Page sequence is out of order.")

        is_valid = (len(errors) == 0)

        report = {
            "is_valid": is_valid,
            "total_images": total_scanned,
            "expected_total_pages": total_expected,
            "skip_pages": skip_count,
            "detected_sequence": detected_sequence,
            "missing_pages": missing_pages,
            "duplicate_pages": duplicates,
            "out_of_order": not is_strictly_ordered,
            "page_details": page_details,
            "errors": errors
        }

        return is_valid, report
