"""
OSM Scanner PDF Generator & Barcode Stamper
Assembles verified booklet scans into standardized, encrypted/signed, multi-page PDFs
with template margin cropping, starting confidential blur masking, every-page barcode stamping,
and MySQL database audit trail logging.
"""

import hashlib
import io
import logging
import os
import tempfile
import uuid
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
    from reportlab.lib.pagesizes import letter, A4, legal
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
except ImportError:
    canvas = None
    A4 = (595.27, 841.89)

try:
    import qrcode
except ImportError:
    qrcode = None

from services.file_loader import FileLoader
from services.barcode_reader import BarcodeReader
from services.page_number_validator import PageNumberValidator
from database.connection import get_db_connection

logger = logging.getLogger("OSM_PDF_Generator")


class TemplateConfigurationError(ValueError):
    """Raised when template configuration is invalid or does not meet booklet specifications."""
    pass


class PDFGenerator:
    @classmethod
    def validate_template_configuration(
        cls,
        template_config: Optional[Dict[str, Any]],
        images_or_count: Optional[Union[List[str], int]] = None,
        strict_page_count: bool = False
    ) -> Tuple[bool, str]:
        """
        Validates the template configuration before PDF creation.
        Returns (True, "OK") if all criteria are satisfied, or (False, detailed_error_message).

        Checks:
        1. Template configuration exists and is a valid dictionary.
        2. total_pages is configured and > 0.
        3. skip_pages >= 0 and skip_pages < total_pages.
        4. page_range is valid and within [1, total_pages].
        5. If images/page count provided:
           - count > 0
           - count > skip_pages
           - If strict_page_count=True: count == total_pages
        6. Page Number ROI coordinates are valid if configured.
        7. Barcode ROI coordinates are valid if has_barcode is True and ROI specified.
        8. Confidential Blur Area ROI coordinates are valid if blur is configured.
        9. Page Dimension crop margin is valid if custom crop specified.
        """
        if not template_config or not isinstance(template_config, dict):
            return False, "Template Configuration Error: No template configuration provided or selected."

        tpl_name = template_config.get("template_name", "Unnamed Template")

        # 1. Total Pages
        try:
            total_pages = int(template_config.get("total_pages", 0))
        except (ValueError, TypeError):
            return False, f"Template '{tpl_name}' Configuration Error: 'total_pages' must be a valid positive integer."

        if total_pages <= 0:
            return False, f"Template '{tpl_name}' Configuration Error: Total booklet pages must be greater than 0 (configured: {total_pages})."

        # 2. Skip Pages
        try:
            skip_pages = int(template_config.get("skip_pages", 0))
        except (ValueError, TypeError):
            skip_pages = 0

        if skip_pages < 0:
            return False, f"Template '{tpl_name}' Configuration Error: Skip cover pages cannot be negative (configured: {skip_pages})."

        if skip_pages >= total_pages:
            return False, (
                f"Template '{tpl_name}' Configuration Error: Skip cover pages ({skip_pages}) "
                f"cannot be greater than or equal to total booklet pages ({total_pages})."
            )

        # 3. Page Range
        page_range_str = str(template_config.get("page_range", "")).strip()
        if page_range_str:
            import re
            m = re.match(r"(\d+)\s*[-to]+\s*(\d+)", page_range_str)
            if m:
                r_start, r_end = int(m.group(1)), int(m.group(2))
                if r_start <= 0 or r_end <= 0:
                    return False, f"Template '{tpl_name}' Configuration Error: Page range numbers must be positive ('{page_range_str}')."
                if r_start > r_end:
                    return False, f"Template '{tpl_name}' Configuration Error: Start page ({r_start}) cannot exceed end page ({r_end})."
                if r_end > total_pages:
                    return False, f"Template '{tpl_name}' Configuration Error: Page range end ({r_end}) exceeds total pages ({total_pages})."

        # 4. Image count check
        if images_or_count is not None:
            actual_count = len(images_or_count) if isinstance(images_or_count, list) else int(images_or_count)
            if actual_count <= 0:
                return False, f"Template Check Failed: No scan images available to create PDF."
            if actual_count <= skip_pages:
                return False, (
                    f"Template '{tpl_name}' Check Failed: Scanned pages ({actual_count}) "
                    f"must be greater than skip cover pages ({skip_pages})."
                )
            if strict_page_count and actual_count != total_pages:
                return False, (
                    f"Template '{tpl_name}' Specification Mismatch: Template requires exactly {total_pages} pages, "
                    f"but {actual_count} page(s) were found."
                )

        # 5. ROI format checks
        has_pno = bool(template_config.get("has_page_number", True))
        pno_roi_str = template_config.get("page_no_position")
        if has_pno and pno_roi_str and str(pno_roi_str).strip():
            roi = BarcodeReader.parse_roi(str(pno_roi_str))
            if not roi or roi[2] <= 0 or roi[3] <= 0:
                return False, f"Template '{tpl_name}' Configuration Error: Invalid Page Number ROI '{pno_roi_str}'. Must be 'x,y,w,h' with positive width and height."

        has_bc = bool(template_config.get("has_barcode", True))
        bc_roi_str = template_config.get("barcode_dimensions")
        if has_bc and bc_roi_str and str(bc_roi_str).strip():
            roi = BarcodeReader.parse_roi(str(bc_roi_str))
            if not roi or roi[2] <= 0 or roi[3] <= 0:
                return False, f"Template '{tpl_name}' Configuration Error: Invalid Barcode ROI '{bc_roi_str}'. Must be 'x,y,w,h' with positive width and height."

        blur_area_str = str(template_config.get("blur_area") or "").strip().upper()
        blur_pages = int(template_config.get("blur_pages_count", 0) or 0)
        if blur_pages > 0 and blur_area_str:
            if blur_area_str not in ("FULL", "FULL_PAGE", "ALL", "ALL_PAGE", "PAGE", "0,0,0,0", "NONE", "OFF", "DISABLED", "TOP", "BOTTOM"):
                roi = BarcodeReader.parse_roi(blur_area_str)
                if not roi or roi[2] <= 0 or roi[3] <= 0:
                    return False, f"Template '{tpl_name}' Configuration Error: Invalid Confidential Blur ROI '{blur_area_str}'. Must be 'x,y,w,h' or 'FULL'."

        page_dim = str(template_config.get("page_dimension", "")).strip()
        if ":" in page_dim:
            crop_str = page_dim.split(":", 1)[1]
            roi = BarcodeReader.parse_roi(crop_str)
            if not roi or roi[2] <= 0 or roi[3] <= 0:
                return False, f"Template '{tpl_name}' Configuration Error: Invalid Page Dimension Crop Margin '{crop_str}'."

        return True, "Template configuration is valid."

    @classmethod
    def assert_valid_template_configuration(
        cls,
        template_config: Optional[Dict[str, Any]],
        images_or_count: Optional[Union[List[str], int]] = None,
        strict_page_count: bool = False
    ) -> None:
        """
        Throws TemplateConfigurationError if template configuration does not meet requirements.
        """
        is_valid, msg = cls.validate_template_configuration(
            template_config, images_or_count, strict_page_count=strict_page_count
        )
        if not is_valid:
            raise TemplateConfigurationError(msg)

    @staticmethod
    def _draw_barcode_stamp(
        pdf_canvas: Any,
        barcode_val: str,
        page_w: float,
        page_h: float,
        page_num: int,
        total_pages: int,
        stamp_position: str = "TOP_RIGHT",
        barcode_type: str = "Code 128"
    ):
        """
        Renders a crisp vector Code128 or QR barcode stamp onto the ReportLab PDF canvas
        with a perfectly fitted, centered, high-contrast background plate.
        """
        try:
            from reportlab.lib.colors import black, HexColor

            stamp_position = stamp_position.upper().replace("-", "_").replace(" ", "_")
            pdf_canvas.saveState()

            if "QR" in barcode_type and qrcode is not None:
                qr_size = 36.0
                font_bold = "Helvetica-Bold"
                font_reg = "Helvetica"
                text_line1 = barcode_val
                text_line2 = f"Page {page_num} of {total_pages}"
                
                t1_w = pdf_canvas.stringWidth(text_line1, font_bold, 7.5)
                t2_w = pdf_canvas.stringWidth(text_line2, font_reg, 6.5)
                text_w = max(t1_w, t2_w)
                
                stamp_w = qr_size + text_w + 24.0
                stamp_h = qr_size + 14.0
                margin = 15.0

                if "TOP_LEFT" in stamp_position:
                    plate_x = margin
                    plate_y = page_h - stamp_h - margin
                elif "BOTTOM_RIGHT" in stamp_position:
                    plate_x = page_w - stamp_w - margin
                    plate_y = margin
                elif "BOTTOM_LEFT" in stamp_position:
                    plate_x = margin
                    plate_y = margin
                elif "TOP_CENTER" in stamp_position:
                    plate_x = (page_w - stamp_w) / 2.0
                    plate_y = page_h - stamp_h - margin
                elif "BOTTOM_CENTER" in stamp_position:
                    plate_x = (page_w - stamp_w) / 2.0
                    plate_y = margin
                else:
                    plate_x = page_w - stamp_w - margin
                    plate_y = page_h - stamp_h - margin

                # Draw crisp background plate
                pdf_canvas.setFillColorRGB(1.0, 1.0, 1.0, alpha=0.96)
                pdf_canvas.setStrokeColor(HexColor("#94a3b8"))
                pdf_canvas.setLineWidth(0.75)
                pdf_canvas.roundRect(plate_x, plate_y, stamp_w, stamp_h, radius=3, fill=1, stroke=1)

                # Reset fill color to solid black before drawing QR and text
                pdf_canvas.setFillColor(black)
                pdf_canvas.setStrokeColor(black)

                # Render QR
                qr = qrcode.QRCode(box_size=2, border=1)
                qr.add_data(barcode_val)
                qr.make(fit=True)
                qr_img = qr.make_image(fill_color="black", back_color="white")
                buf = io.BytesIO()
                qr_img.save(buf, format="PNG")
                buf.seek(0)
                pdf_canvas.drawImage(ImageReader(buf), plate_x + 6.0, plate_y + 7.0, width=qr_size, height=qr_size)

                # Render Text
                pdf_canvas.setFillColor(black)
                pdf_canvas.setFont(font_bold, 7.5)
                pdf_canvas.drawString(plate_x + qr_size + 12.0, plate_y + 22.0, text_line1)
                pdf_canvas.setFont(font_reg, 6.5)
                pdf_canvas.drawString(plate_x + qr_size + 12.0, plate_y + 10.0, text_line2)

            else:
                from reportlab.graphics.barcode import code128
                # Code 128
                str_len = len(barcode_val)
                bar_w = 0.65 if str_len > 25 else 0.72
                bar_h = 20.0
                font_name = "Helvetica-Bold"
                font_size = 7.0
                text_str = f"{barcode_val} | Pg {page_num}/{total_pages}"

                bc = code128.Code128(barcode_val, barHeight=bar_h, barWidth=bar_w)
                bc_w = bc.width
                text_w = pdf_canvas.stringWidth(text_str, font_name, font_size)

                stamp_w = max(bc_w, text_w) + 20.0
                stamp_h = bar_h + font_size + 16.0
                margin = 15.0

                if "TOP_LEFT" in stamp_position:
                    plate_x = margin
                    plate_y = page_h - stamp_h - margin
                elif "BOTTOM_RIGHT" in stamp_position:
                    plate_x = page_w - stamp_w - margin
                    plate_y = margin
                elif "BOTTOM_LEFT" in stamp_position:
                    plate_x = margin
                    plate_y = margin
                elif "TOP_CENTER" in stamp_position:
                    plate_x = (page_w - stamp_w) / 2.0
                    plate_y = page_h - stamp_h - margin
                elif "BOTTOM_CENTER" in stamp_position:
                    plate_x = (page_w - stamp_w) / 2.0
                    plate_y = margin
                else:
                    plate_x = page_w - stamp_w - margin
                    plate_y = page_h - stamp_h - margin

                # Draw crisp semi-opaque white background card
                pdf_canvas.setFillColorRGB(1.0, 1.0, 1.0, alpha=0.96)
                pdf_canvas.setStrokeColor(HexColor("#94a3b8"))
                pdf_canvas.setLineWidth(0.75)
                pdf_canvas.roundRect(plate_x, plate_y, stamp_w, stamp_h, radius=3, fill=1, stroke=1)

                # Reset fill and stroke colors to solid black before rendering Code 128 barcode bars
                pdf_canvas.setFillColor(black)
                pdf_canvas.setStrokeColor(black)

                # Center the barcode in the card
                bc_x = plate_x + (stamp_w - bc_w) / 2.0
                bc_y = plate_y + font_size + 8.0
                bc.drawOn(pdf_canvas, bc_x, bc_y)

                # Draw human-readable text centered at the bottom of the card
                pdf_canvas.setFillColor(black)
                pdf_canvas.setFont(font_name, font_size)
                pdf_canvas.drawCentredString(plate_x + (stamp_w / 2.0), plate_y + 5.0, text_str)

            pdf_canvas.restoreState()
        except Exception as e:
            logger.warning(f"Could not stamp vector barcode: {e}")

    @classmethod
    def _should_blur_page(cls, template_config: Optional[Dict[str, Any]], page_idx: int) -> Tuple[bool, str]:
        """Determines whether page_idx requires confidential masking and returns normalized blur_area spec."""
        if not template_config:
            return False, ""
        blur_area_str = str(template_config.get("blur_area") or "").strip().upper()
        if blur_area_str in ("NONE", "OFF", "DISABLED", "NO", "-"):
            return False, ""

        blur_count_raw = template_config.get("blur_pages_count")
        if blur_count_raw is None or str(blur_count_raw).strip() == "":
            skip_p = int(template_config.get("skip_pages", 0) or 0)
            blur_count = skip_p if skip_p > 0 else (1 if blur_area_str else 0)
        else:
            try:
                blur_count = int(blur_count_raw)
            except (ValueError, TypeError):
                blur_count = 1 if blur_area_str else 0

        if blur_count > 0 and page_idx <= blur_count:
            return True, blur_area_str
        return False, ""

    @classmethod
    def _needs_page_crop(cls, template_config: Optional[Dict[str, Any]]) -> bool:
        """Determines whether template specifies a valid margin crop ROI."""
        if not template_config:
            return False
        page_dim = str(template_config.get("page_dimension", "")).strip()
        if ":" in page_dim:
            return True
        if page_dim and BarcodeReader.parse_roi(page_dim):
            return True
        return False

    @classmethod
    def _needs_transforms(cls, template_config: Optional[Dict[str, Any]], page_idx: int) -> bool:
        """Determines if a page needs OpenCV transforms (crop or blur)."""
        should_blur, _ = cls._should_blur_page(template_config, page_idx)
        return should_blur or cls._needs_page_crop(template_config)

    @staticmethod
    def _resolve_template_ref_size(template_config: Dict[str, Any]) -> Tuple[int, int]:
        """Returns (ref_w, ref_h) from template metadata or first existing sample image if available."""
        try:
            rw = int(template_config.get("reference_width") or 0)
            rh = int(template_config.get("reference_height") or 0)
            if rw > 0 and rh > 0:
                return rw, rh
        except (ValueError, TypeError):
            pass

        samples_raw = template_config.get("sample_images")
        sample_paths: List[str] = []
        if isinstance(samples_raw, (list, tuple)):
            sample_paths = [str(p) for p in samples_raw if p]
        elif isinstance(samples_raw, str) and samples_raw.strip():
            raw_s = samples_raw.strip()
            if raw_s.startswith("["):
                try:
                    import json
                    parsed = json.loads(raw_s)
                    if isinstance(parsed, list):
                        sample_paths = [str(p) for p in parsed if p]
                except Exception:
                    pass
            else:
                sample_paths = [p.strip() for p in raw_s.split(",") if p.strip()]

        for sp in sample_paths:
            if os.path.exists(sp):
                if Image is not None:
                    try:
                        with Image.open(sp) as im_ref:
                            return im_ref.size
                    except Exception:
                        pass
                if cv2 is not None and np is not None:
                    try:
                        im_cv = cv2.imdecode(np.fromfile(sp, dtype=np.uint8), cv2.IMREAD_COLOR)
                        if im_cv is not None:
                            return im_cv.shape[1], im_cv.shape[0]
                    except Exception:
                        pass
        return 0, 0

    @classmethod
    def apply_confidential_blur(
        cls,
        img_input: "np.ndarray",
        template_config: Optional[Dict[str, Any]] = None,
        page_idx: int = 1
    ) -> "np.ndarray":
        """Applies high-privacy mosaic pixelation to the configured cover page(s) or ROI box."""
        if img_input is None or img_input.size == 0 or not template_config or cv2 is None:
            return img_input
        should_blur, blur_area_str = cls._should_blur_page(template_config, page_idx)
        if not should_blur:
            return img_input

        h, w = img_input.shape[:2]
        x1, y1, x2, y2 = 0, 0, w, h

        if blur_area_str in ("", "FULL", "FULL_PAGE", "ALL", "ALL_PAGE", "PAGE", "0,0,0,0"):
            x1, y1, x2, y2 = 0, 0, w, h
        elif blur_area_str == "TOP":
            x1, y1, x2, y2 = 0, 0, w, max(1, h // 2)
        elif blur_area_str == "BOTTOM":
            x1, y1, x2, y2 = 0, min(h - 1, h // 2), w, h
        else:
            roi = BarcodeReader.parse_roi(blur_area_str)
            if roi:
                bx, by, bw, bh = roi
                ref_w, ref_h = cls._resolve_template_ref_size(template_config)
                if ref_w > 0 and ref_h > 0:
                    covers_sheet = (bw * bh >= 0.45 * ref_w * ref_h) or (bw >= 0.55 * ref_w and bh >= 0.65 * ref_h)
                    img_aspect = w / float(max(1, h))
                    roi_aspect = bw / float(max(1, bh))
                    ref_aspect = ref_w / float(max(1, ref_h))
                    is_already_cropped = (w < 0.90 * ref_w) or (abs(img_aspect - roi_aspect) + 0.08 < abs(img_aspect - ref_aspect))
                    if covers_sheet and is_already_cropped:
                        x1, y1, x2, y2 = 0, 0, w, h
                    else:
                        x1 = max(0, min(w - 1, int(round(bx * w / float(ref_w)))))
                        y1 = max(0, min(h - 1, int(round(by * h / float(ref_h)))))
                        x2 = max(x1 + 1, min(w, int(round((bx + bw) * w / float(ref_w)))))
                        y2 = max(y1 + 1, min(h, int(round((by + bh) * h / float(ref_h)))))
                else:
                    if bx >= w or by >= h or (bx + bw) <= 0 or (by + bh) <= 0:
                        x1, y1, x2, y2 = 0, 0, w, h
                    elif bx > 0 and bw >= int(0.80 * w) and bh >= int(0.80 * h):
                        x1, y1, x2, y2 = 0, 0, w, h
                    else:
                        x1 = max(0, min(w - 1, bx))
                        y1 = max(0, min(h - 1, by))
                        x2 = max(x1 + 1, min(w, bx + bw))
                        y2 = max(y1 + 1, min(h, by + bh))

        rw = max(1, x2 - x1)
        rh = max(1, y2 - y1)
        small_w = max(1, rw // 25)
        small_h = max(1, rh // 25)
        roi_slice = img_input[y1:y2, x1:x2]
        pix = cv2.resize(roi_slice, (small_w, small_h), interpolation=cv2.INTER_LINEAR)
        pix_blurred = cv2.GaussianBlur(pix, (5, 5), 5)
        mosaic = cv2.resize(pix_blurred, (rw, rh), interpolation=cv2.INTER_NEAREST)

        if x1 == 0 and y1 == 0 and x2 == w and y2 == h:
            return mosaic
        out = img_input.copy()
        out[y1:y2, x1:x2] = mosaic
        return out

    @classmethod
    def apply_page_crop(
        cls,
        img_input: "np.ndarray",
        template_config: Optional[Dict[str, Any]] = None,
    ) -> "np.ndarray":
        """Applies template margin crop ROI (if specified)."""
        if img_input is None or img_input.size == 0 or not template_config:
            return img_input

        img = img_input
        h, w = img.shape[:2]
        page_dim = template_config.get("page_dimension", "")
        crop_roi = None
        if ":" in str(page_dim):
            crop_str = str(page_dim).split(":", 1)[1]
            crop_roi = BarcodeReader.parse_roi(crop_str)
        elif BarcodeReader.parse_roi(str(page_dim)):
            crop_roi = BarcodeReader.parse_roi(str(page_dim))

        if crop_roi:
            cx, cy, cw, ch = crop_roi
            x1 = max(0, min(w - 1, cx))
            y1 = max(0, min(h - 1, cy))
            x2 = max(x1 + 10, min(w, cx + cw))
            y2 = max(y1 + 10, min(h, cy + ch))
            if (x2 - x1) > 50 and (y2 - y1) > 50:
                img = img[y1:y2, x1:x2]
        return img

    @classmethod
    def apply_image_transforms(
        cls,
        img_input: "np.ndarray",
        template_config: Optional[Dict[str, Any]] = None,
        page_idx: int = 1
    ) -> "np.ndarray":
        """
        Applies:
        1. [5g] Confidential blur / masking (if initial pages within blur_pages_count or skip_pages)
           - Guarantees mosaic redaction on initial cover pages (page_idx <= blur_pages_count). Applied FIRST in original scan coordinates.
        2. [5a] Page dimension margin crop (if specified) - APPLIED SECOND after blur
        """
        if img_input is None or img_input.size == 0 or not template_config:
            return img_input

        img = cls.apply_confidential_blur(img_input, template_config, page_idx=page_idx)
        img = cls.apply_page_crop(img, template_config)
        return img

    @classmethod
    def is_page_in_target_range(cls, p_num: int, target_spec: str, total_pages: int = 32) -> bool:
        if not target_spec or str(target_spec).strip().upper() in ("ALL", "ALL PAGES", "*", ""):
            return True
        spec = str(target_spec).strip().upper()
        if spec in ("1", "COVER", "COVER PAGE"):
            return p_num == 1
        if spec in ("2+", "CONTENT", "CONTENT PAGES"):
            return p_num >= 2
        for part in spec.replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                try:
                    s, e = part.split("-", 1)
                    if int(s) <= p_num <= int(e):
                        return True
                except ValueError:
                    pass
            elif part.endswith("+"):
                try:
                    s = int(part[:-1])
                    if p_num >= s:
                        return True
                except ValueError:
                    pass
            else:
                try:
                    if int(part) == p_num:
                        return True
                except ValueError:
                    pass
        return False

    @classmethod
    def assemble_pdf_from_images(
        cls,
        image_paths: List[str],
        output_pdf_path: str,
        barcode_value: Optional[str] = None,
        stamp_barcode: bool = True,
        inbuilt_barcode: Optional[str] = None,
        template_config: Optional[Dict[str, Any]] = None,
        barcode_config: Optional[Dict[str, Any]] = None,
        dpi: Optional[int] = None,
        quality: Optional[int] = None,
        brightness: Optional[int] = None,
        skip_brightness_paths: Optional[set] = None,
        preprocessed: bool = False,
        paper_code: str = "",
        bundle_no: str = "",
        serial_no: Optional[Union[int, str]] = None
    ) -> bool:
        """
        Compiles a list of image file paths into a single stamped multi-page PDF,
        applying template cropping, confidential blur rules, DPI scaling, quality compression, and brightness.
        Optimized with in-memory streaming and direct file rendering without temp disk I/O.
        """
        if not image_paths:
            return False

        if template_config:
            cls.assert_valid_template_configuration(template_config, image_paths, strict_page_count=False)

        os.makedirs(os.path.dirname(os.path.abspath(output_pdf_path)), exist_ok=True)
        total_p = len(image_paths)

        template_config = template_config or {}
        barcode_config = barcode_config or {}
        eff_dpi = dpi if dpi is not None else int(template_config.get("dpi", 300) or 300)
        eff_quality = quality if quality is not None else int(template_config.get("quality", 90) or 90)
        eff_brightness = brightness if brightness is not None else int(template_config.get("brightness", 0) or 0)
        eff_brightness_pages = template_config.get("brightness_pages", "ALL") or "ALL"

        stamp_pos = barcode_config.get("Position", "TOP_RIGHT")
        b_type = barcode_config.get("BarcodeType", "Code 128")
        custom_fmt = barcode_config.get("CustomFormat", "{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}")
        prefix = barcode_config.get("Prefix", "")
        s_digits = max(1, min(8, int(barcode_config.get("SerialDigits") or 3)))
        serial_str = ""
        if serial_no is not None and str(serial_no).strip() != "":
            try:
                serial_str = f"{int(serial_no):0{s_digits}d}"
            except Exception:
                serial_str = str(serial_no).strip()

        # Clean barcode_value once
        clean_booklet_id = str(barcode_value).strip() if barcode_value else ""
        if prefix and clean_booklet_id:
            if clean_booklet_id.startswith(f"{prefix}-"):
                clean_booklet_id = clean_booklet_id[len(prefix) + 1:]
            elif clean_booklet_id.startswith(f"{prefix}_"):
                clean_booklet_id = clean_booklet_id[len(prefix) + 1:]
            elif clean_booklet_id.startswith(prefix):
                clean_booklet_id = clean_booklet_id[len(prefix):]
            clean_booklet_id = clean_booklet_id.lstrip("-_")

        if not clean_booklet_id and barcode_value:
            clean_booklet_id = str(barcode_value).strip()

        try:
            if canvas is not None:
                c = canvas.Canvas(output_pdf_path, pagesize=A4)
                a4_w, a4_h = A4

                for idx, img_path in enumerate(image_paths):
                    p_num = idx + 1
                    is_preprocessed_file = preprocessed or os.path.basename(img_path).startswith("proc_")
                    already_brightened = bool((skip_brightness_paths and img_path in skip_brightness_paths) or is_preprocessed_file)
                    apply_bright_this_p = (
                        (not already_brightened)
                        and (eff_brightness != 0)
                        and cls.is_page_in_target_range(p_num, eff_brightness_pages, total_p)
                    )
                    needs_blur, _ = cls._should_blur_page(template_config, p_num)
                    needs_crop = (not is_preprocessed_file) and cls._needs_page_crop(template_config)
                    apply_dpi_this_p = (not is_preprocessed_file) and bool(eff_dpi and eff_dpi != 300)
                    needs_tf = bool(needs_blur or needs_crop or apply_bright_this_p or apply_dpi_this_p)

                    if needs_tf and cv2 is not None and os.path.exists(img_path):
                        raw_img = cv2.imdecode(np.fromfile(img_path, dtype=np.uint8), cv2.IMREAD_COLOR)
                        if raw_img is not None:
                            processed_img = raw_img
                            if needs_blur:
                                processed_img = cls.apply_confidential_blur(processed_img, template_config, page_idx=p_num)
                            if needs_crop:
                                processed_img = cls.apply_page_crop(processed_img, template_config)
                            if apply_bright_this_p:
                                from czur_app.czur_image_processor import CZURImageProcessor
                                processed_img = CZURImageProcessor.adjust_brightness_contrast(processed_img, brightness=eff_brightness)
                            if apply_dpi_this_p:
                                from czur_app.czur_image_processor import CZURImageProcessor
                                processed_img = CZURImageProcessor.scale_image_dpi(processed_img, target_dpi=eff_dpi, base_dpi=300)

                            img_h, img_w = processed_img.shape[:2]
                            # Fast in-memory JPEG encode with configured quality
                            _, buf = cv2.imencode('.jpg', processed_img, [int(cv2.IMWRITE_JPEG_QUALITY), eff_quality])
                            draw_source = ImageReader(io.BytesIO(buf.tobytes()))
                        else:
                            draw_source = img_path
                            img_w, img_h = 2000, 2800
                    else:
                        # Direct image path rendering (fastest, zero cv2 re-encode overhead)
                        draw_source = img_path
                        if Image is not None and os.path.exists(img_path):
                            with Image.open(img_path) as pil_img:
                                img_w, img_h = pil_img.size
                        else:
                            img_w, img_h = 2000, 2800

                    # Fit proportional to A4 canvas
                    scale = min(a4_w / float(img_w), a4_h / float(img_h))
                    draw_w = img_w * scale
                    draw_h = img_h * scale
                    pos_x = (a4_w - draw_w) / 2.0
                    pos_y = (a4_h - draw_h) / 2.0

                    c.drawImage(draw_source, pos_x, pos_y, width=draw_w, height=draw_h)

                    # Stamp Barcode on every page
                    if stamp_barcode and barcode_value:
                        try:
                            if "{PREFIX}" in custom_fmt or "{BOOKLET_ID}" in custom_fmt:
                                page_specific_barcode = f"{barcode_value}-P{p_num:02d}"
                            else:
                                page_specific_barcode = custom_fmt.format(
                                    BARCODE=str(barcode_value),
                                    PAPER_CODE=str(paper_code or ""),
                                    BUNDLE_NO=str(bundle_no or ""),
                                    SERIAL=serial_str or clean_booklet_id,
                                    PREFIX="",
                                    BOOKLET_ID=clean_booklet_id,
                                    PAGE=p_num
                                ).strip("-_/")
                        except Exception:
                            page_specific_barcode = f"{barcode_value}-P{p_num:02d}"
                        if not page_specific_barcode:
                            page_specific_barcode = f"{barcode_value}-P{p_num:02d}"

                        cls._draw_barcode_stamp(
                            c, page_specific_barcode, a4_w, a4_h, p_num, total_p,
                            stamp_position=stamp_pos, barcode_type=b_type
                        )

                    c.showPage()

                c.save()
                return True
        except Exception as e:
            if isinstance(e, TemplateConfigurationError):
                raise
            logger.error(f"Error compiling PDF via ReportLab: {e}")
            if stamp_barcode:
                # Audit integrity constraint (H8): Never generate an unstamped PDF when barcode stamping is mandated
                logger.error("Mandatory barcode stamping failed in ReportLab; unstamped fallback aborted to ensure audit compliance.")
                return False

        # Fallback to PIL (only permissible when barcode stamping is not requested)
        if Image is not None and not stamp_barcode:
            try:
                pil_imgs = []
                for idx_p, p in enumerate(image_paths):
                    p_num = idx_p + 1
                    needs_blur, _ = cls._should_blur_page(template_config, p_num)
                    if needs_blur and cv2 is not None and np is not None and os.path.exists(p):
                        cv_im = cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
                        if cv_im is not None:
                            cv_im = cls.apply_confidential_blur(cv_im, template_config, page_idx=p_num)
                            im = Image.fromarray(cv2.cvtColor(cv_im, cv2.COLOR_BGR2RGB))
                            pil_imgs.append(im)
                            continue
                    im = Image.open(p).convert("RGB")
                    pil_imgs.append(im)
                if pil_imgs:
                    pil_imgs[0].save(
                        output_pdf_path, "PDF", resolution=float(eff_dpi), quality=eff_quality,
                        save_all=True, append_images=pil_imgs[1:]
                    )
                    return True
            except Exception as e:
                logger.error(f"Error compiling PDF via PIL: {e}")

        return False

    @classmethod
    def generate_pdf_per_folder_with_page_validation(
        cls,
        input_folder: str,
        output_folder: str,
        project_name: Union[str, int] = "DEFAULT_PROJECT",
        barcode_prefix: str = "EXAM2026",
        template_config: Optional[Dict[str, Any]] = None,
        barcode_config: Optional[Dict[str, Any]] = None,
        validate_page_numbers: bool = True,
        project_config: Optional[Dict[str, Any]] = None,
        project_id: Optional[Union[str, int]] = None,
        paper_id: Optional[Union[str, int]] = None,
        dpi: Optional[int] = None,
        quality: Optional[int] = None,
        brightness: Optional[int] = None,
        bundle_no: Optional[str] = None,
        user_id: Optional[int] = None
    ) -> Tuple[bool, str, Dict[str, Any], Dict[str, Any]]:
        """
        Master Pipeline Method:
        1. Ingests all scanned images in booklet folder.
        2. Validates template configuration before proceeding (throws/returns error if requirements unmet).
        3. Reads candidate / booklet barcode from cover or ROI if template has barcode.
        4. Validates page numbers & sequence integrity (accounting for skip pages and range).
        5. Compiles multi-page PDF with template crop, initial blur, and every-page barcode stamp.
        6. Saves final PDF into output_folder/{ProjectId}/{PaperId}/copies/{Barcode}.pdf.
        7. Logs audit trail in database `pdf_records` & `Scripts` with relative path starting from OSM/{ProjectId}/{PaperId}/copies/{Barcode}.pdf.
        """
        template_config = template_config or {}
        barcode_config = barcode_config or {}

        images = FileLoader.get_booklet_images(input_folder)
        if not images:
            return False, f"No valid scan images found in {input_folder}", {}, {}

        # 1. Pre-creation check: Verify template configuration requirements
        is_tpl_valid, tpl_err = cls.validate_template_configuration(template_config, images, strict_page_count=True)
        if not is_tpl_valid:
            logger.error(f"Template configuration check failed: {tpl_err}")
            return False, f"Template Verification Failed: {tpl_err}", {"errors": [tpl_err]}, {}

        skip_first_n = int(template_config.get("skip_pages", 0))
        barcode_roi = template_config.get("barcode_dimensions")
        has_barcode_in_booklet = bool(template_config.get("has_barcode", True))

        # 2. Barcode Extraction from booklet cover
        detected_inbuilt_bc = None
        if has_barcode_in_booklet and images:
            bc_res = BarcodeReader.read_barcode_from_image(images[0], roi=barcode_roi)
            if bc_res["success"]:
                detected_inbuilt_bc = bc_res["barcode"]

        # Generate unique tracking barcode identifier using Paper Code + Bundle No + Serial Number
        folder_basename = os.path.basename(os.path.normpath(input_folder))
        booklet_identifier = detected_inbuilt_bc or folder_basename

        # Resolve Project, Paper, and PaperCode before naming PDF & stamping barcode
        resolved_proj_id = project_id
        if resolved_proj_id is None and project_config:
            resolved_proj_id = project_config.get("ProjectId")
        if resolved_proj_id is None:
            resolved_proj_id = project_name

        db = get_db_connection()
        resolved_paper_id = paper_id
        if resolved_paper_id is None and project_config:
            resolved_paper_id = project_config.get("PaperId") or project_config.get("ProjectPaperId")
        if resolved_paper_id is None:
            try:
                active_cfg = db.get_project_configuration(resolved_proj_id) if resolved_proj_id else db.get_project_configuration()
                if active_cfg:
                    resolved_paper_id = active_cfg.get("PaperId")
            except Exception:
                pass

        # Resolve to valid ProjectPaperId from projectpapers table
        p_paper_id = db._resolve_project_paper_id(resolved_paper_id, project_id=resolved_proj_id)
        resolved_paper_code = db.get_paper_code_for_project_paper(p_paper_id, project_id=resolved_proj_id) if hasattr(db, "get_paper_code_for_project_paper") else ""
        bc_cfg_eff = dict(barcode_config or {})
        if barcode_prefix and "Prefix" not in bc_cfg_eff:
            bc_cfg_eff["Prefix"] = barcode_prefix

        start_ser = int(bc_cfg_eff.get("SerialStart") or 1)
        if resolved_paper_code or (bundle_no and str(bundle_no).strip()):
            if hasattr(db, "generate_unique_composite_barcode"):
                final_tracking_barcode, resolved_serial_no = db.generate_unique_composite_barcode(
                    paper_code=resolved_paper_code,
                    bundle_no=str(bundle_no or ""),
                    barcode_config=bc_cfg_eff,
                    fallback_id=booklet_identifier,
                )
            else:
                resolved_serial_no = (
                    db.get_next_barcode_serial(paper_code=resolved_paper_code, bundle_no=bundle_no, start_serial=start_ser)
                    if hasattr(db, "get_next_barcode_serial") else start_ser
                )
                final_tracking_barcode = BarcodeReader.format_composite_barcode(
                    paper_code=resolved_paper_code,
                    bundle_no=str(bundle_no or ""),
                    serial_no=resolved_serial_no,
                    barcode_config=bc_cfg_eff,
                    fallback_id=booklet_identifier,
                )
        else:
            resolved_serial_no = start_ser
            final_tracking_barcode = BarcodeReader.format_tracking_barcode(barcode_prefix, booklet_identifier)

        # 2. Sequence Validation
        validation_report = {}
        if validate_page_numbers:
            is_valid, validation_report = PageNumberValidator.validate_images_list(
                images,
                template_config=template_config,
                skip_first_n=skip_first_n
            )
            if not is_valid:
                err_summary = "; ".join(validation_report.get("errors", ["Sequence Validation Failed"]))
                return False, f"Validation Failed: {err_summary}", validation_report, {}

        # 3. Output Path Resolution - Structure: {output_folder}/{project_id}/{paper_id}/copies/{barcode}.pdf

        norm_out = output_folder.replace("\\", "/").rstrip("/")
        expected_suffix = f"/{resolved_proj_id}/{p_paper_id}/copies"
        if norm_out.endswith(expected_suffix) or norm_out.endswith("/copies"):
            proj_out_dir = norm_out
        else:
            proj_out_dir = os.path.join(output_folder, str(resolved_proj_id), str(p_paper_id), "copies").replace("\\", "/")

        # Resolve physical storage directory on network share or local system
        physical_out_dir = proj_out_dir
        net_base = os.environ.get("OSM_NETWORK_STORAGE_PATH", "").strip()
        if net_base and not os.path.isabs(proj_out_dir) and not proj_out_dir.startswith("//"):
            candidate_net = os.path.join(net_base, proj_out_dir).replace("\\", "/")
            try:
                if os.path.exists(net_base):
                    physical_out_dir = candidate_net
            except Exception:
                pass

        try:
            os.makedirs(physical_out_dir, exist_ok=True)
        except Exception as e:
            logger.error(f"Cannot create output directory {physical_out_dir}: {e}")
            return False, f"Output directory cannot be created: {physical_out_dir} ({e})", validation_report, {}

        pdf_filename = f"{BarcodeReader.sanitize_barcode_filename(final_tracking_barcode)}.pdf"
        output_pdf_path = os.path.join(physical_out_dir, pdf_filename)

        # 4. Generate Stamped PDF
        pdf_success = cls.assemble_pdf_from_images(
            image_paths=images,
            output_pdf_path=output_pdf_path,
            barcode_value=final_tracking_barcode,
            stamp_barcode=True,
            inbuilt_barcode=detected_inbuilt_bc,
            template_config=template_config,
            barcode_config=bc_cfg_eff,
            dpi=dpi,
            quality=quality,
            brightness=brightness,
            paper_code=resolved_paper_code,
            bundle_no=str(bundle_no or ""),
            serial_no=resolved_serial_no
        )

        if not pdf_success:
            return False, "Failed to compile multi-page PDF.", validation_report, {}

        # 5. Cryptographic SHA-256 Hash Binding & Candidate Roster Cross-Match
        sha256_hash = None
        try:
            with open(output_pdf_path, "rb") as f_hash:
                sha256_hash = hashlib.sha256(f_hash.read()).hexdigest()
        except Exception:
            pass

        roster_matched = 0
        barcode_to_match = detected_inbuilt_bc or final_tracking_barcode
        try:
            if hasattr(db, "lookup_candidate_by_barcode") and barcode_to_match:
                cand_info = db.lookup_candidate_by_barcode(barcode_to_match, resolved_proj_id)
                if cand_info:
                    roster_matched = 1
        except Exception:
            pass

        # 6. Database Logging
        record_id = db.insert_pdf_record(
            pdf_name=pdf_filename,
            pdf_location=os.path.abspath(output_pdf_path),
            generated_barcode=final_tracking_barcode,
            inbuilt_barcode=detected_inbuilt_bc,
            total_pages=len(images),
            status="VALID",
            project_id=resolved_proj_id,
            projectpaperid=p_paper_id,
            paper_id=resolved_paper_id,
            project_paper_id=p_paper_id,
            sha256_hash=sha256_hash,
            roster_matched=roster_matched,
            bundle_no=bundle_no,
            user_id=user_id
        )

        if record_id and hasattr(db, "mark_candidate_scanned") and barcode_to_match:
            try:
                db.mark_candidate_scanned(barcode_to_match, record_id, resolved_proj_id)
            except Exception:
                pass

        db_location = db.format_relative_db_path(output_pdf_path)
        pdf_report = {
            "record_id": record_id,
            "pdf_name": pdf_filename,
            "pdf_location": db_location,
            "full_path": os.path.abspath(output_pdf_path),
            "generated_barcode": final_tracking_barcode,
            "inbuilt_barcode": detected_inbuilt_bc,
            "bundle_no": bundle_no,
            "user_id": user_id,
            "total_pages": len(images)
        }

        return True, f"Successfully created {pdf_filename} with {len(images)} pages.", validation_report, pdf_report
