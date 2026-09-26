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
        Produces comprehensive preprocessed variants:
        - High-resolution cubic upscaling
        - Morphological horizontal & vertical border removal (eliminates [ ] and surrounding boxes)
        - Connected component inner digit bounding crop with white padding
        - Contrast enhancement (CLAHE), Otsu, and Adaptive thresholding
        """
        if roi_img is None or roi_img.size == 0:
            return []

        h, w = roi_img.shape[:2]
        if len(roi_img.shape) == 3:
            gray = cv2.cvtColor(roi_img, cv2.COLOR_BGR2GRAY)
        else:
            gray = roi_img.copy()

        variants = []

        # 1. Scale up so digit height is at least 160-200px
        scale = max(2.5, 180.0 / max(h, 1))
        up = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
        variants.append(up)

        # 2. CLAHE contrast enhancement
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(up)
        variants.append(enhanced)

        # 3. Otsu binarization
        _, thresh_otsu = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        variants.append(thresh_otsu)

        # 4. Inverted Otsu
        thresh_inv = cv2.bitwise_not(thresh_otsu)
        variants.append(thresh_inv)

        # 5. Morphological Border Line Removal (removes outer frame / box around digit)
        try:
            up_h, up_w = up.shape[:2]
            h_len = max(15, int(up_w * 0.22))
            v_len = max(15, int(up_h * 0.22))
            h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
            v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))
            h_lines = cv2.morphologyEx(thresh_inv, cv2.MORPH_OPEN, h_kernel)
            v_lines = cv2.morphologyEx(thresh_inv, cv2.MORPH_OPEN, v_kernel)
            borders = cv2.bitwise_or(h_lines, v_lines)
            clean_inv = cv2.bitwise_and(thresh_inv, cv2.bitwise_not(borders))
            clean = cv2.bitwise_not(clean_inv)
            padded = cv2.copyMakeBorder(clean, 25, 25, 25, 25, cv2.BORDER_CONSTANT, value=255)
            variants.append(padded)

            # 6. Connected Component Inner Digit Contour Extraction
            contours, _ = cv2.findContours(clean_inv, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            digit_boxes = []
            for c in contours:
                cx, cy, cw, ch = cv2.boundingRect(c)
                # Ignore noise and full-frame boxes
                if ch > 14 and cw > 4 and cw < up_w * 0.85 and ch < up_h * 0.90:
                    digit_boxes.append((cx, cy, cw, ch))

            if digit_boxes:
                min_x = min(b[0] for b in digit_boxes)
                min_y = min(b[1] for b in digit_boxes)
                max_x = max(b[0] + b[2] for b in digit_boxes)
                max_y = max(b[1] + b[3] for b in digit_boxes)
                crop_digit = clean_inv[max(0, min_y):min(up_h, max_y), max(0, min_x):min(up_w, max_x)]
                if crop_digit.size > 0:
                    crop_padded = cv2.copyMakeBorder(cv2.bitwise_not(crop_digit), 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)
                    variants.append(crop_padded)
        except Exception as e:
            logger.debug(f"Border removal variant error: {e}")

        # 7. Adaptive Gaussian threshold
        thresh_adapt = cv2.adaptiveThreshold(enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 15, 8)
        variants.append(thresh_adapt)

        return variants

    @classmethod
    def extract_page_number_from_text(cls, text: str) -> Optional[int]:
        """
        Parses detected text string to extract the integer page number.
        Handles: "Page 5", "5/32", "05", "- 5 -", "Page No. : 5", "5", "[5]", "| 1 |"
        """
        if not text:
            return None

        # Clean text: remove surrounding box / bracket characters
        cleaned = re.sub(r'[\[\]\(\)\|\{\}\\\/\_\-]', ' ', text.strip().lower())
        cleaned = ' '.join(cleaned.split())

        # Check for fraction e.g. "5/32" or "5 of 32"
        frac_match = re.search(r'(?:page\s*)?(\d{1,3})\s*(?:/|of)\s*\d{1,3}', text.lower())
        if frac_match:
            try:
                return int(frac_match.group(1))
            except ValueError:
                pass

        # Check for "page 5" or "pg 5" or "p. 5" or "no 5"
        label_match = re.search(r'(?:page|pg|p|no|page\s*no\.?)\s*[:#-]?\s*(\d{1,3})', text.lower())
        if label_match:
            try:
                return int(label_match.group(1))
            except ValueError:
                pass

        # Search for standalone digit sequence
        digits = re.findall(r'\b\d{1,3}\b', cleaned)
        if digits:
            try:
                return int(digits[0])
            except ValueError:
                pass

        # Fallback: pure digits
        pure_digits = re.sub(r'[^\d]', '', cleaned)
        if pure_digits and len(pure_digits) <= 3:
            try:
                return int(pure_digits)
            except ValueError:
                pass

        return None

    @classmethod
    def read_page_number_from_image(
        cls,
        image_input: Union[str, "np.ndarray"],
        page_no_position: Union[str, Tuple, List, None] = None
    ) -> Dict[str, Any]:
        """
        Extracts page number by cropping ROI and running multi-pass OCR.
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
        elif isinstance(image_input, np.ndarray):
            np_img = image_input

        if np_img is None:
            return {"page_number": None, "raw_text": "", "confidence": 0.0, "success": False}

        reader = cls.get_ocr_reader()
        if reader is None:
            return {"page_number": None, "raw_text": "EasyOCR not initialized", "confidence": 0.0, "success": False}

        h, w = np_img.shape[:2]
        roi = cls.parse_roi(page_no_position)

        # Crop ROI
        if roi:
            rx, ry, rw, rh = roi
            rx = max(0, min(rx, w - 1))
            ry = max(0, min(ry, h - 1))
            rw = min(rw, w - rx)
            rh = min(rh, h - ry)
            roi_crop = np_img[ry:ry+rh, rx:rx+rw]
        else:
            # Default top-right corner
            rx, ry, rw, rh = int(w * 0.70), int(h * 0.02), int(w * 0.28), int(h * 0.12)
            roi_crop = np_img[ry:ry+rh, rx:rx+rw]

        if roi_crop is None or roi_crop.size == 0:
            return {"page_number": None, "raw_text": "", "confidence": 0.0, "success": False}

        preprocessed_variants = cls.preprocess_roi_for_ocr(roi_crop)

        best_page_no = None
        best_text = ""
        best_conf = 0.0

        # Try OCR on preprocessed variants with optimized digit detection thresholds
        for variant in preprocessed_variants:
            try:
                results = reader.readtext(
                    variant,
                    allowlist='0123456789PageNo/.-',
                    text_threshold=0.25,
                    low_text=0.15,
                    link_threshold=0.15,
                    detail=1
                )
                for item in results:
                    bbox, text, conf = item
                    parsed_no = cls.extract_page_number_from_text(text)
                    if parsed_no is not None:
                        # Prioritize higher confidence or clean digit matches
                        if conf > best_conf or best_page_no is None:
                            best_page_no = parsed_no
                            best_text = text
                            best_conf = float(conf)

                if best_page_no is not None and best_conf > 0.85:
                    break
            except Exception as e:
                logger.debug(f"OCR variant error: {e}")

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

            # Run OCR on page
            ocr_res = cls.read_page_number_from_image(img_path, page_no_pos)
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
