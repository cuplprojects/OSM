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

