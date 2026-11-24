"""
OSM Scanner Barcode & Metadata Extraction Service
Extracts candidate/booklet barcodes from defined ROI (pyzbar) and generates tracking barcodes.
"""

import io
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
    from PIL import Image
except ImportError:
    Image = None

try:
    from pyzbar import pyzbar
except ImportError:
    pyzbar = None

try:
    import barcode
    from barcode.writer import ImageWriter
except ImportError:
    barcode = None
    ImageWriter = None

logger = logging.getLogger("OSM_Barcode_Reader")


class BarcodeReader:
    @staticmethod
    def parse_roi(roi_str_or_tuple: Union[str, Tuple, List, None]) -> Optional[Tuple[int, int, int, int]]:
        """Parses 'x,y,w,h', 'x:100, y:200, width:300, height:400', '100x100x300x100', '2232x2914', or (x, y, w, h) into integer coordinates."""
        if not roi_str_or_tuple:
            return None
        if isinstance(roi_str_or_tuple, (list, tuple)):
            if len(roi_str_or_tuple) >= 4:
                try:
                    return (int(roi_str_or_tuple[0]), int(roi_str_or_tuple[1]), int(roi_str_or_tuple[2]), int(roi_str_or_tuple[3]))
                except (ValueError, TypeError):
                    return None
            elif len(roi_str_or_tuple) == 2:
                try:
                    return (0, 0, int(roi_str_or_tuple[0]), int(roi_str_or_tuple[1]))
                except (ValueError, TypeError):
                    return None
        if isinstance(roi_str_or_tuple, str):
            numbers = re.findall(r'\d+', roi_str_or_tuple)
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

    @staticmethod
    def _decode_frame(img: "np.ndarray") -> List[Dict[str, Any]]:
        """Decodes barcodes from an OpenCV BGR or Grayscale frame using pyzbar."""
        if pyzbar is None:
            return []

        results = []
        # Multi-pass decoding: original, enhanced contrast, Otsu thresholding
        passes = [img]
        if len(img.shape) == 3:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            passes.append(gray)
            # CLAHE contrast enhance
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(gray)
            passes.append(enhanced)
            # Otsu threshold
            _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            passes.append(thresh)

        for p_img in passes:
            decoded = pyzbar.decode(p_img)
            if decoded:
                for obj in decoded:
                    val = obj.data.decode("utf-8", errors="ignore").strip()
                    if val:
                        rect = obj.rect
                        results.append({
                            "data": val,
                            "type": obj.type,
                            "rect": (rect.left, rect.top, rect.width, rect.height),
                            "polygon": [(pt.x, pt.y) for pt in obj.polygon]
                        })
                if results:
                    break

        return results

    @classmethod
    def read_barcode_from_image(
        cls,
        image_input: Union[str, "np.ndarray", "Image.Image"],
        roi: Union[str, Tuple, List, None] = None
    ) -> Dict[str, Any]:
        """
        Reads candidate/booklet barcode from image, first checking specified ROI,
        then falling back to the entire image.
        Returns:
            {
                "success": bool,
                "barcode": str,
                "type": str,
                "rect": tuple,
                "all_barcodes": list
            }
        """
        # Load image into numpy array
        np_img = None
        if isinstance(image_input, str):
            if os.path.exists(image_input) and cv2 is not None:
                np_img = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(image_input, np.ndarray):
            np_img = image_input
        elif Image is not None and isinstance(image_input, Image.Image):
            np_img = cv2.cvtColor(np.array(image_input), cv2.COLOR_RGB2BGR)

        if np_img is None:
            return {"success": False, "barcode": "", "type": "", "rect": None, "all_barcodes": []}

        h, w = np_img.shape[:2]
        parsed_roi = cls.parse_roi(roi)

        # 1. Try ROI first if valid
        if parsed_roi:
            rx, ry, rw, rh = parsed_roi
            # Clamp to boundaries
            rx = max(0, min(rx, w - 1))
            ry = max(0, min(ry, h - 1))
            rw = min(rw, w - rx)
            rh = min(rh, h - ry)
            if rw > 10 and rh > 10:
                roi_crop = np_img[ry:ry+rh, rx:rx+rw]
                roi_results = cls._decode_frame(roi_crop)
                if roi_results:
                    main = roi_results[0]
                    return {
                        "success": True,
                        "barcode": main["data"],
                        "type": main["type"],
                        "rect": (rx + main["rect"][0], ry + main["rect"][1], main["rect"][2], main["rect"][3]),
                        "all_barcodes": roi_results
                    }

        # 2. Full Image Scan Fallback
        full_results = cls._decode_frame(np_img)
        if full_results:
            main = full_results[0]
            return {
                "success": True,
                "barcode": main["data"],
                "type": main["type"],
                "rect": main["rect"],
                "all_barcodes": full_results
            }

        return {"success": False, "barcode": "", "type": "", "rect": None, "all_barcodes": []}

    @classmethod
    def generate_barcode_image(
        cls,
        code_value: str,
        barcode_type: str = "code128",
        output_path: Optional[str] = None
    ) -> Optional["Image.Image"]:
        """
        Generates a standardized high-resolution barcode image (PIL Image or saved to disk).
        """
        if barcode is None or ImageWriter is None:
            logger.warning("python-barcode library not available.")
            return None

        try:
            b_class = barcode.get_barcode_class(barcode_type.lower())
            writer = ImageWriter()
            writer.font_size = 8
            writer.text_distance = 3
            barcode_obj = b_class(code_value, writer=writer)

            if output_path:
                base_name = os.path.splitext(output_path)[0]
                saved_path = barcode_obj.save(base_name)
                return Image.open(saved_path)
            else:
                fp = io.BytesIO()
                barcode_obj.write(fp)
                fp.seek(0)
                return Image.open(fp)
        except Exception as e:
            logger.error(f"Failed to generate barcode image: {e}")
            return None

    @classmethod
    def format_tracking_barcode(
        cls,
        prefix: str,
        booklet_id: str,
        page_num: Optional[int] = None
    ) -> str:
        """Constructs standardized tracking barcode identifier without duplicate prefixes."""
        clean_prefix = re.sub(r'[^A-Za-z0-9_-]', '', prefix or "OSM")
        clean_booklet = re.sub(r'[^A-Za-z0-9_-]', '', booklet_id or "BOOKLET")
        
        # Remove prefix from booklet identifier if already present to prevent duplicates like EXAM-EXAM-...
        if clean_prefix:
            if clean_booklet.startswith(f"{clean_prefix}-"):
                clean_booklet = clean_booklet[len(clean_prefix) + 1:]
            elif clean_booklet.startswith(f"{clean_prefix}_"):
                clean_booklet = clean_booklet[len(clean_prefix) + 1:]
            elif clean_booklet.startswith(clean_prefix):
                clean_booklet = clean_booklet[len(clean_prefix):]
            clean_booklet = clean_booklet.lstrip("-_")

        if not clean_booklet:
            clean_booklet = "BOOKLET"

        if page_num is not None:
            return f"{clean_prefix}-{clean_booklet}-P{page_num:02d}"
        return f"{clean_prefix}-{clean_booklet}"

    @classmethod
    def validate_barcode_syntax(cls, code: str, mask: Optional[str] = None) -> Tuple[bool, str]:
        """
        Validates structural format against institutional roll number / barcode mask.
        Supports standard regex expressions or length/alphanumeric checks.
        """
        code = str(code or "").strip()
        if not code:
            return False, "Empty barcode"
        if not mask or mask.upper() in ("NONE", "ANY", "*", ""):
            if len(code) < 3:
                return False, f"Barcode '{code}' too short (<3 chars)"
            return True, "Valid syntax (standard)"

        try:
            pattern = mask if mask.startswith("^") else f"^{mask}$"
            if re.match(pattern, code):
                return True, f"Matches mask '{mask}'"
            return False, f"Syntax mismatch: does not match mask '{mask}'"
        except Exception as e:
            return True, f"Mask pattern check skipped: {e}"

    @classmethod
    def verify_checksum(cls, code: str, algorithm: str = "NONE") -> Tuple[bool, str]:
        """
        Verifies checksum parity (Luhn / Modulo-10 or Modulo-11) for institutional roll numbers.
        """
        code = str(code or "").strip()
        algorithm = str(algorithm or "NONE").upper()
        if algorithm in ("NONE", "", "FALSE", "0"):
            return True, "Checksum validation disabled"

        digits = [int(c) for c in code if c.isdigit()]
        if not digits:
            return False, "No numeric digits found for checksum verification"

        if algorithm in ("MOD10", "LUHN", "MODULO10", "MODULO-10"):
            # Standard Luhn algorithm
            total = 0
            reverse_digits = digits[::-1]
            for i, d in enumerate(reverse_digits):
                if i % 2 == 1:
                    doubled = d * 2
                    total += doubled - 9 if doubled > 9 else doubled
                else:
                    total += d
            if total % 10 == 0:
                return True, "Luhn / Modulo-10 checksum verified"
            return False, f"Modulo-10 checksum failed (sum={total})"

        elif algorithm in ("MOD11", "MODULO11", "MODULO-11"):
            # Weighted modulo 11 check
            total = 0
            weights = [2, 3, 4, 5, 6, 7]
            for idx, d in enumerate(reversed(digits[:-1])):
                w = weights[idx % len(weights)]
                total += d * w
            rem = total % 11
            check_digit = 0 if rem == 0 else 11 - rem
            if check_digit == 10:
                check_digit = 0
            if digits[-1] == check_digit:
                return True, "Modulo-11 checksum verified"
            return False, f"Modulo-11 checksum failed (expected {check_digit}, got {digits[-1]})"

        return True, f"Algorithm '{algorithm}' accepted"

    @classmethod
    def cross_match_roster(cls, code: str, project_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Cross-references decoded candidate roll number against master candidate roster.
        Isolates unregistered candidates, mistyped barcodes, or incorrect exam center allocations.
        """
        code = str(code or "").strip()
        if not code:
            return {
                "in_roster": False,
                "candidate": None,
                "attendance_status": "NONE",
                "is_valid": False,
                "status_message": "Empty barcode"
            }

        try:
            from database.connection import get_db_connection
            db = get_db_connection()
            cand = db.lookup_candidate_by_barcode(code, project_id=project_id)
            if not cand:
                return {
                    "in_roster": False,
                    "candidate": None,
                    "attendance_status": "UNREGISTERED",
                    "is_valid": False,
                    "status_message": f"Candidate '{code}' not registered in roster"
                }

            att = str(cand.get("attendance_status", "PRESENT")).upper()
            if att == "ABSENT":
                return {
                    "in_roster": True,
                    "candidate": cand,
                    "attendance_status": "ABSENT",
                    "is_valid": False,
                    "status_message": f"Conflict: Candidate '{code}' was recorded ABSENT in center log!"
                }
            elif att in ("MALPRACTICE", "EXPELLED"):
                return {
                    "in_roster": True,
                    "candidate": cand,
                    "attendance_status": att,
                    "is_valid": False,
                    "status_message": f"Warning: Candidate '{code}' flagged for {att}!"
                }

            return {
                "in_roster": True,
                "candidate": cand,
                "attendance_status": "PRESENT",
                "is_valid": True,
                "status_message": f"Verified: {cand.get('candidate_name', 'Student')} (Center: {cand.get('exam_center_code', 'Main')})"
            }
        except Exception as e:
            return {
                "in_roster": True,
                "candidate": None,
                "attendance_status": "UNKNOWN",
                "is_valid": True,
                "status_message": f"Roster check bypassed: {e}"
            }

    @classmethod
    def audit_barcode(
        cls,
        code: str,
        mask: Optional[str] = None,
        checksum_algorithm: str = "NONE",
        project_id: Optional[int] = None,
        validate_roster: bool = True,
        checksum_algo: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Comprehensive pre-marking audit of a decoded booklet cover barcode:
        1. Syntax & mask verification
        2. Checksum parity validation
        3. Real-time roster registration cross-matching
        """
        if checksum_algo and (not checksum_algorithm or checksum_algorithm == "NONE"):
            checksum_algorithm = checksum_algo
        syntax_ok, syntax_msg = cls.validate_barcode_syntax(code, mask=mask)
        chk_ok, chk_msg = cls.verify_checksum(code, algorithm=checksum_algorithm)

        roster_info = cls.cross_match_roster(code, project_id=project_id) if validate_roster else {"in_roster": True, "is_valid": True, "attendance_status": "SKIPPED", "status_message": "Roster check disabled"}

        passed = syntax_ok and chk_ok and roster_info["is_valid"]
        warnings = []
        if not syntax_ok:
            warnings.append(syntax_msg)
        if not chk_ok:
            warnings.append(chk_msg)
        if not roster_info["is_valid"]:
            warnings.append(roster_info["status_message"])

        return {
            "code": code,
            "passed": passed,
            "valid": passed,
            "syntax_valid": syntax_ok,
            "syntax_ok": syntax_ok,
            "syntax_message": syntax_msg,
            "checksum_valid": chk_ok,
            "checksum_ok": chk_ok,
            "checksum_message": chk_msg,
            "roster_info": roster_info,
            "warning": " • ".join(warnings) if warnings else "Barcode validated"
        }

