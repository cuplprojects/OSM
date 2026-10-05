"""
OSM Scanner OCR & Page Sequence Validator
Crops page number ROI (x, y, w, h), runs EasyOCR digit recognition with multi-filter preprocessing,
and validates sequential 1..N order, missing pages, duplicate scans, and cover page skips.
"""

import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

try:
    import easyocr
except ImportError:
    easyocr = None

logger = logging.getLogger("OSM_Page_Validator")


class PageNumberValidator:
    _easyocr_reader = None

    @classmethod
    def get_ocr_reader(cls):
        """Lazy singleton initialization of EasyOCR reader with GPU if available, fallback CPU."""
        if cls._easyocr_reader is None and easyocr is not None:
            try:
                import torch
                has_cuda = torch.cuda.is_available()
                logger.info(f"Initializing EasyOCR reader (CUDA available: {has_cuda})...")
                cls._easyocr_reader = easyocr.Reader(['en'], gpu=has_cuda)
            except Exception as e:
                logger.warning(f"Failed to initialize EasyOCR with CUDA ({e}), using CPU...")
                try:
                    cls._easyocr_reader = easyocr.Reader(['en'], gpu=False)
                except Exception as ex:
                    logger.error(f"Failed to initialize EasyOCR: {ex}")
        return cls._easyocr_reader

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
    def preprocess_roi_for_ocr(cls, roi_img: "np.ndarray") -> List["np.ndarray"]:
        """
        Produces high-accuracy preprocessed variants optimized for page number recognition:
        1. Resolution normalization (target digit height ~100-160px with Lanczos/Cubic interpolation)
        2. Contrast enhancement via CLAHE and Bilateral noise reduction
        3. Background polarity normalization (ensures dark text on pure white background)
        4. Otsu binarization and Adaptive Gaussian thresholding
        5. Frame / box / border morphological suppression (removes [ ], borders, table cell lines)
        6. Morphological stroke closing (heals faint / dot-matrix broken strokes)
        7. Connected component isolation of digit contours with generous whitespace padding
        8. Unsharp mask sharpening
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

        # Target height between 100px and 160px for optimal EasyOCR CRAFT text detection
        target_h = 130
        scale = max(1.5, min(4.0, float(target_h) / max(h, 1)))
        new_w = max(60, int(w * scale))
        new_h = max(40, int(h * scale))

        resized = cv2.resize(gray, (new_w, new_h), interpolation=cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA)

        # Helper: add clean white padding around variant (EasyOCR CRAFT detector needs margin)
        def add_white_pad(img, pad=20):
            return cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)

        # 1. Base grayscale with white padding
        variants.append(add_white_pad(resized))

        # 2. Bilateral filtering + CLAHE contrast enhancement
        denoised = cv2.bilateralFilter(resized, d=7, sigmaColor=50, sigmaSpace=50)
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(6, 6))
        enhanced = clahe.apply(denoised)
        variants.append(add_white_pad(enhanced))

        # 3. Sharpening filter (Unsharp mask)
        gaussian = cv2.GaussianBlur(enhanced, (0, 0), 2.0)
        sharpened = cv2.addWeighted(enhanced, 1.6, gaussian, -0.6, 0)
        variants.append(add_white_pad(sharpened))

        # 4. Otsu Binarization (with automatic polarity correction)
        _, thresh_otsu = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Check if background is mostly dark (inverted)
        white_pixels = cv2.countNonZero(thresh_otsu)
        total_pixels = thresh_otsu.shape[0] * thresh_otsu.shape[1]
        if white_pixels < total_pixels * 0.5:
            # Text was white on dark, invert so text is dark on white
            norm_otsu = cv2.bitwise_not(thresh_otsu)
        else:
            norm_otsu = thresh_otsu

        variants.append(add_white_pad(norm_otsu))

        # 5. Adaptive Gaussian Thresholding (handles non-uniform illumination / shadows)
        thresh_adapt = cv2.adaptiveThreshold(enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 8)
        variants.append(add_white_pad(thresh_adapt))

        # 6. Morphological Closing (reconnects faint dot-matrix or thin broken strokes)
        kernel_close = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        inv_otsu = cv2.bitwise_not(norm_otsu)
        closed_inv = cv2.morphologyEx(inv_otsu, cv2.MORPH_CLOSE, kernel_close)
        variants.append(add_white_pad(cv2.bitwise_not(closed_inv)))

        # 7. Morphological Border / Box / Frame Removal (removes [ ], table borders, horizontal lines)
        try:
            vh, vw = norm_otsu.shape[:2]
            h_len = max(12, int(vw * 0.20))
            v_len = max(12, int(vh * 0.20))
            h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
            v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))

            h_lines = cv2.morphologyEx(inv_otsu, cv2.MORPH_OPEN, h_kernel)
            v_lines = cv2.morphologyEx(inv_otsu, cv2.MORPH_OPEN, v_kernel)
            borders = cv2.bitwise_or(h_lines, v_lines)

            clean_inv = cv2.bitwise_and(inv_otsu, cv2.bitwise_not(borders))
            clean_norm = cv2.bitwise_not(clean_inv)
            variants.append(add_white_pad(clean_norm, pad=25))

            # 8. Connected Component Inner Digit Contour Extraction
            contours, _ = cv2.findContours(clean_inv, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            digit_boxes = []
            for c in contours:
                cx, cy, cw, ch = cv2.boundingRect(c)
                # Filter out single pixel noise and full-box outlines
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

        return variants

    @classmethod
    def extract_page_number_from_text(cls, text: str, expected_page: Optional[int] = None) -> Optional[int]:
        """
        Parses detected OCR text string to accurately extract the integer page number.
        Handles:
        - Labels: "Page 5", "PAGE 05", "Pg. 5", "p. 5", "p-5", "Page No. 5", "Page No: 5", "Page# 5"
        - Fractions: "5/32", "5 / 32", "5 of 32", "Page 5 of 32", "05/32"
        - Enclosures: "[ 5 ]", "( 5 )", "- 5 -", "| 5 |", "{ 5 }", "< 5 >", "~ 5 ~"
        - Plain digits: "5", "05", "005"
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

        # 3. OCR character error correction for common letter-digit confusions
        # Replace brackets / framing symbols with space
        cleaned_symbols = re.sub(r'[\[\]\(\)\|\{\}\\\/\_\-\~\<\>\:\#\.\,\*\+]', ' ', raw_str)
        tokens = cleaned_symbols.split()

        # Check tokens with substitution mapping
        # e.g., "Page" "l" -> 1, "Page" "O5" -> 5, "[l]" -> 1, "S" -> 5
        char_map = {
            'o': '0', 'O': '0', 'Q': '0', 'D': '0',
            'l': '1', 'I': '1', 'i': '1', '|': '1', '!': '1',
            'z': '2', 'Z': '2',
            's': '5', 'S': '5', '$': '5',
            'b': '6', 'G': '6',
            'B': '8',
            'q': '9', 'g': '9'
        }

        # Check if there's an explicit label token followed by a value token
        for idx, token in enumerate(tokens):
            tok_lower = token.lower()
            if tok_lower in ("page", "pg", "p", "no", "pageno", "p.", "pg.", "no.") and idx + 1 < len(tokens):
                next_tok = tokens[idx + 1]
                # Try direct int
                if next_tok.isdigit():
                    return int(next_tok)
                # Try substituted int
                mapped = "".join(char_map.get(c, c) for c in next_tok)
                if mapped.isdigit() and len(mapped) <= 3:
                    return int(mapped)

        # 4. Standalone pure digit sequences (e.g. " 5 ", "05", " 14 ")
        digits = re.findall(r'\b\d{1,3}\b', cleaned_symbols)
        if digits:
            # If multiple digits found, filter out large numbers unless they are the only option
            candidates = [int(d) for d in digits if 1 <= int(d) <= 999]
            if candidates:
                if expected_page is not None and expected_page in candidates:
                    return expected_page
                return candidates[0]

        # 5. Token-level digit recovery with OCR substitution (e.g., "| l |", "[ I ]", "O5")
        for token in tokens:
            if token.lower() in ("page", "pg", "p", "no", "of"):
                continue
            mapped = "".join(char_map.get(c, c) for c in token)
            if mapped.isdigit() and 1 <= int(mapped) <= 999:
                return int(mapped)

        # 6. Fallback: extract all numeric digits from the string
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
    def read_page_number_from_image(
        cls,
        image_input: Union[str, "np.ndarray"],
        page_no_position: Union[str, Tuple, List, None] = None,
        expected_page: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Extracts page number by cropping ROI and running robust multi-pass OCR.
        Returns:
            {
                "page_number": Optional[int],
                "raw_text": str,
                "confidence": float,
                "success": bool
            }
        """
        # Load image
        np_img = None
        if isinstance(image_input, str):
            if os.path.exists(image_input) and cv2 is not None:
                np_img = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(image_input, np.ndarray if np is not None else object):
            np_img = image_input

        if np_img is None or np_img.size == 0:
            return {"page_number": None, "raw_text": "", "confidence": 0.0, "success": False}

        reader = cls.get_ocr_reader()
        if reader is None:
            return {"page_number": None, "raw_text": "EasyOCR not initialized", "confidence": 0.0, "success": False}

        h, w = np_img.shape[:2]
        roi = cls.parse_roi(page_no_position)

        # Crop ROI
        if roi:
            rx, ry, rw, rh = roi
            # Add a small 5% safety margin around the ROI to avoid clipping digits at the edges
            pad_x = int(rw * 0.06)
            pad_y = int(rh * 0.06)
            rx = max(0, min(rx - pad_x, w - 1))
            ry = max(0, min(ry - pad_y, h - 1))
            rw = min(rw + 2 * pad_x, w - rx)
            rh = min(rh + 2 * pad_y, h - ry)
            roi_crop = np_img[ry:ry+rh, rx:rx+rw]
        else:
            # If image is already a small cropped snippet (e.g. w < 1200 and h < 600), use full image
            if w <= 1200 and h <= 600:
                roi_crop = np_img
            else:
                # Default top-right corner region with generous coverage
                rx, ry, rw, rh = int(w * 0.65), int(h * 0.01), int(w * 0.34), int(h * 0.16)
                roi_crop = np_img[ry:ry+rh, rx:rx+rw]

        if roi_crop is None or roi_crop.size == 0:
            return {"page_number": None, "raw_text": "", "confidence": 0.0, "success": False}

        preprocessed_variants = cls.preprocess_roi_for_ocr(roi_crop)
        if not preprocessed_variants:
            preprocessed_variants = [roi_crop]

        best_page_no = None
        best_text = ""
        best_conf = 0.0

        # OCR character allowlists: comprehensive character sets covering all labels, fractions, and brackets
        allowlist_full = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ:/-_.#()[]|{} '
        allowlist_digits = '0123456789PageNoPAGENOpgPG/:.-_#()[]|{} '

        # Multi-pass OCR on preprocessed variants
        for v_idx, variant in enumerate(preprocessed_variants):
            try:
                # Pass A: Read with comprehensive allowlist
                results = reader.readtext(
                    variant,
                    allowlist=allowlist_full if v_idx < 3 else allowlist_digits,
                    text_threshold=0.20,
                    low_text=0.10,
                    link_threshold=0.15,
                    detail=1
                )

                for item in results:
                    bbox, text, conf = item
                    parsed_no = cls.extract_page_number_from_text(text, expected_page=expected_page)

                    if parsed_no is not None:
                        conf_val = float(conf)
                        # Boost confidence if it matches expected page number
                        if expected_page is not None and parsed_no == expected_page:
                            conf_val = max(conf_val, 0.95)

                        if conf_val > best_conf or best_page_no is None:
                            best_page_no = parsed_no
                            best_text = text
                            best_conf = conf_val

                # Early exit on high-confidence match
                if best_page_no is not None and best_conf >= 0.85:
                    if expected_page is None or best_page_no == expected_page:
                        break
            except Exception as e:
                logger.debug(f"OCR variant {v_idx} error: {e}")

        return {
            "page_number": best_page_no,
            "raw_text": best_text,
            "confidence": best_conf,
            "success": best_page_no is not None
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

            # Run OCR on page with expected page hint
            ocr_res = cls.read_page_number_from_image(img_path, page_no_pos, expected_page=expected_page_no)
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
