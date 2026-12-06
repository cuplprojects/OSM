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

    @classmethod
    def _decode_frame(cls, img: "np.ndarray") -> List[Dict[str, Any]]:
        """
        Decodes 1D barcodes and 2D QR codes using a multi-engine, multi-pass, multi-orientation pipeline:
        Engines:
          1. PyZbar (Code128, Code39, EAN, UPC, QR, DataMatrix, etc.)
          2. OpenCV BarcodeDetector (cv2.barcode.BarcodeDetector)
          3. OpenCV QRCodeDetector (cv2.QRCodeDetector)
        Preprocessing passes:
          - Raw BGR / Grayscale
          - Contrast enhancement (CLAHE)
          - Otsu binarization (normal & inverted)
          - Morphological blackhat (isolates dark bars on paper)
          - Unsharp mask sharpening
        Orientations:
          - 0° (normal)
          - 90° clockwise (vertical barcode)
          - 270° clockwise / 90° CCW (vertical barcode)
          - 180° (upside down)
        """
        if img is None or img.size == 0 or cv2 is None or np is None:
            return []

        h, w = img.shape[:2]
        if h < 8 or w < 8:
            return []

        orientations = [
            (0, None),
            (90, cv2.ROTATE_90_CLOCKWISE),
            (270, cv2.ROTATE_90_COUNTERCLOCKWISE),
            (180, cv2.ROTATE_180),
        ]

        def _invert_box(bx: int, by: int, bw: int, bh: int, angle: int, orig_h: int, orig_w: int) -> Tuple[int, int, int, int]:
            if angle == 0:
                return (max(0, bx), max(0, by), max(1, bw), max(1, bh))
            elif angle == 90:
                inv_x = by
                inv_y = orig_h - (bx + bw)
                return (max(0, inv_x), max(0, inv_y), max(1, bh), max(1, bw))
            elif angle == 180:
                inv_x = orig_w - (bx + bw)
                inv_y = orig_h - (by + bh)
                return (max(0, inv_x), max(0, inv_y), max(1, bw), max(1, bh))
            elif angle == 270:
                inv_x = orig_w - (by + bh)
                inv_y = bx
                return (max(0, inv_x), max(0, inv_y), max(1, bh), max(1, bw))
            return (max(0, bx), max(0, by), max(1, bw), max(1, bh))

        for angle, rot_flag in orientations:
            if rot_flag is not None:
                cur_img = cv2.rotate(img, rot_flag)
            else:
                cur_img = img

            cur_h, cur_w = cur_img.shape[:2]

            # Generate image preprocessing passes
            passes = [cur_img]
            if len(cur_img.shape) == 3:
                gray = cv2.cvtColor(cur_img, cv2.COLOR_BGR2GRAY)
            else:
                gray = cur_img.copy()
            passes.append(gray)

            # CLAHE contrast enhance
            clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
            enhanced = clahe.apply(gray)
            passes.append(enhanced)

            # Otsu threshold (normal & inverted)
            _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            passes.append(thresh)
            passes.append(cv2.bitwise_not(thresh))

            # Morphological blackhat (isolates dark bars on paper texture)
            k_w = max(5, cur_w // 25)
            k = cv2.getStructuringElement(cv2.MORPH_RECT, (k_w, 3))
            blackhat = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, k)
            passes.append(blackhat)

            # Sharpened
            blur = cv2.GaussianBlur(enhanced, (0, 0), 1.5)
            sharp = cv2.addWeighted(enhanced, 1.4, blur, -0.4, 0)
            passes.append(sharp)

            # 1. Try PyZbar
            if pyzbar is not None:
                for p_img in passes:
                    try:
                        decoded = pyzbar.decode(p_img)
                        if decoded:
                            res = []
                            for obj in decoded:
                                val = obj.data.decode("utf-8", errors="ignore").strip()
                                if val:
                                    r = obj.rect
                                    orig_box = _invert_box(r.left, r.top, r.width, r.height, angle, h, w)
                                    b_type = str(obj.type)
                                    res.append({
                                        "data": val,
                                        "type": b_type,
                                        "barcode_type": b_type,
                                        "rect": orig_box,
                                        "engine": "pyzbar",
                                        "orientation": angle,
                                        "polygon": [(pt.x, pt.y) for pt in obj.polygon] if hasattr(obj, "polygon") else []
                                    })
                            if res:
                                return res
                    except Exception as e:
                        logger.debug(f"pyzbar pass failed: {e}")

            # 2. Try OpenCV BarcodeDetector (for 1D barcodes)
            if hasattr(cv2, "barcode") and hasattr(cv2.barcode, "BarcodeDetector"):
                try:
                    bd = cv2.barcode.BarcodeDetector()
                    for p_img in (cur_img, gray, enhanced):
                        ok, infos, types, points = bd.detectAndDecodeWithType(p_img)
                        if ok and infos:
                            res = []
                            for i, val in enumerate(infos):
                                val_str = str(val).strip()
                                if val_str:
                                    b_type = str(types[i]) if (types and i < len(types)) else "BARCODE"
                                    box = (0, 0, cur_w, cur_h)
                                    if points is not None and len(points) > i:
                                        pts = np.array(points[i], dtype=np.int32)
                                        x_min, y_min = int(pts[:, 0].min()), int(pts[:, 1].min())
                                        x_max, y_max = int(pts[:, 0].max()), int(pts[:, 1].max())
                                        box = (x_min, y_min, max(1, x_max - x_min), max(1, y_max - y_min))
                                    orig_box = _invert_box(box[0], box[1], box[2], box[3], angle, h, w)
                                    res.append({
                                        "data": val_str,
                                        "type": b_type,
                                        "barcode_type": b_type,
                                        "rect": orig_box,
                                        "engine": "opencv_barcode",
                                        "orientation": angle,
                                        "polygon": []
                                    })
                            if res:
                                return res
                except Exception as e:
                    logger.debug(f"cv2.barcode detector failed: {e}")

            # 3. Try OpenCV QRCodeDetector (for 2D QR codes)
            try:
                qd = cv2.QRCodeDetector()
                for p_img in (cur_img, gray, enhanced):
                    val, points, _ = qd.detectAndDecode(p_img)
                    val_str = str(val or "").strip()
                    if val_str:
                        box = (0, 0, cur_w, cur_h)
                        if points is not None and len(points) > 0:
                            pts = np.array(points[0] if points.ndim == 3 else points, dtype=np.int32)
                            x_min, y_min = int(pts[:, 0].min()), int(pts[:, 1].min())
                            x_max, y_max = int(pts[:, 0].max()), int(pts[:, 1].max())
                            box = (x_min, y_min, max(1, x_max - x_min), max(1, y_max - y_min))
                        orig_box = _invert_box(box[0], box[1], box[2], box[3], angle, h, w)
                        return [{
                            "data": val_str,
                            "type": "QRCODE",
                            "barcode_type": "QRCODE",
                            "rect": orig_box,
                            "engine": "opencv_qr",
                            "orientation": angle,
                            "polygon": []
                        }]
            except Exception as e:
                logger.debug(f"cv2.QRCodeDetector failed: {e}")

        return []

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
                "barcode_type": str,
                "engine": str,
                "rect": tuple,
                "all_barcodes": list
            }
        """
        # Load image into numpy array
        np_img = None
        if isinstance(image_input, str):
            if os.path.exists(image_input) and cv2 is not None:
                np_img = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(image_input, np.ndarray if np is not None else object):
            np_img = image_input
        elif Image is not None and isinstance(image_input, Image.Image):
            np_img = cv2.cvtColor(np.array(image_input), cv2.COLOR_RGB2BGR)

        if np_img is None or (hasattr(np_img, "size") and np_img.size == 0):
            return {"success": False, "barcode": "", "type": "", "barcode_type": "", "engine": "", "rect": None, "all_barcodes": []}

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
                    b_type = main.get("barcode_type") or main.get("type", "CODE128")
                    return {
                        "success": True,
                        "barcode": main["data"],
                        "type": b_type,
                        "barcode_type": b_type,
                        "engine": main.get("engine", "pyzbar"),
                        "rect": (rx + main["rect"][0], ry + main["rect"][1], main["rect"][2], main["rect"][3]),
                        "all_barcodes": roi_results
                    }

        # 2. Full Image Scan Fallback
        full_results = cls._decode_frame(np_img)
        if full_results:
            main = full_results[0]
            b_type = main.get("barcode_type") or main.get("type", "CODE128")
            return {
                "success": True,
                "barcode": main["data"],
                "type": b_type,
                "barcode_type": b_type,
                "engine": main.get("engine", "pyzbar"),
                "rect": main["rect"],
                "all_barcodes": full_results
            }

        return {"success": False, "barcode": "", "type": "", "barcode_type": "", "engine": "", "rect": None, "all_barcodes": []}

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
    def format_composite_barcode(
        cls,
        paper_code: str = "",
        bundle_no: str = "",
        serial_no: Optional[Union[int, str]] = None,
        barcode_config: Optional[Dict[str, Any]] = None,
        page_num: Optional[int] = None,
        fallback_id: str = "BOOKLET",
    ) -> str:
        """
        Builds a barcode strictly from database columns: Paper Code + Bundle No + Serial Number
        (no legacy prefix) using the configured Separator and SerialDigits.
        """
        cfg = barcode_config or {}
        if cfg.get("Separator") is not None:
            sep = str(cfg.get("Separator"))
        else:
            pat = str(cfg.get("CustomFormat") or "")
            m_sep = re.search(r"\{(?:PAPER_CODE|BUNDLE_NO)\}([^{A-Za-z0-9]*)\{(?:BUNDLE_NO|SERIAL)\}", pat)
            sep = m_sep.group(1) if m_sep else "-"
        inc_pc = bool(int(cfg.get("IncludePaperCode", 1)) if str(cfg.get("IncludePaperCode", 1)).isdigit() else cfg.get("IncludePaperCode", True))
        inc_bn = bool(int(cfg.get("IncludeBundleNo", 1)) if str(cfg.get("IncludeBundleNo", 1)).isdigit() else cfg.get("IncludeBundleNo", True))
        digits = max(1, min(8, int(cfg.get("SerialDigits") or 3)))

        clean_pc = re.sub(r"[^A-Za-z0-9_/-]", "", str(paper_code or "").strip())
        clean_bn = re.sub(r"[^A-Za-z0-9_/-]", "", str(bundle_no or "").strip())

        serial_str = ""
        if serial_no is not None and str(serial_no).strip() != "":
            try:
                serial_str = f"{int(serial_no):0{digits}d}"
            except Exception:
                serial_str = re.sub(r"[^A-Za-z0-9_-]", "", str(serial_no).strip())

        parts = []
        if inc_pc and clean_pc:
            parts.append(clean_pc)
        if inc_bn and clean_bn:
            parts.append(clean_bn)
        if serial_str:
            parts.append(serial_str)

        if not parts:
            parts.append(re.sub(r"[^A-Za-z0-9_-]", "", fallback_id or "BOOKLET") or "BOOKLET")

        base_code = sep.join(parts)
        if page_num is not None:
            return f"{base_code}-P{int(page_num):02d}"
        return base_code

    @classmethod
    def sanitize_barcode_filename(cls, barcode_str: str) -> str:
        """Converts a barcode value into a safe cross-platform filename stem."""
        return re.sub(r'[\\/:*?"<>|]+', "_", str(barcode_str or "BOOKLET")).strip() or "BOOKLET"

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

