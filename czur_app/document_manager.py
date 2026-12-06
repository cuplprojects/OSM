"""
CZUR Document & Export Manager
Handles project page collections, thumbnail generation, and multi-format export
(Searchable PDF, Multi-Page PDF, Word DOCX, Plain Text, Multi-Page TIFF, JPG/PNG)
"""

import datetime
import io
import json
import logging
import os
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any, Optional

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
    import docx
except ImportError:
    docx = None

try:
    from reportlab.lib.pagesizes import letter, A4
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
except ImportError:
    canvas = None

from .czur_image_processor import CZURImageProcessor, ColorMode

logger = logging.getLogger("CZUR_Doc_Manager")


class ScannedPage:
    """Represents a single scanned page in the active project."""
    def __init__(self, raw_path: str, processed_path: str, page_num: int):
        self.id = str(uuid.uuid4())[:8]
        self.page_num = page_num
        self.raw_path = raw_path
        self.processed_path = processed_path
        self.thumbnail_path = ""
        self.rotation_angle = 0  # 0, 90, 180, 270
        self.orientation = "auto"  # "portrait", "landscape", or "auto"
        self.color_mode = ColorMode.ORIGINAL
        self.dpi = 300
        self.quality = 90
        self.brightness = 0
        self.template_brightness_applied = False
        self.ocr_data: Optional[Dict[str, Any]] = None
        self.created_at = datetime.datetime.now().isoformat()
        self.is_selected = False

    def get_display_image(self) -> Optional["np.ndarray"]:
        path = self.processed_path if os.path.exists(self.processed_path) else self.raw_path
        if not os.path.exists(path):
            return None
        img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is not None and self.rotation_angle != 0:
            if self.rotation_angle == 90:
                img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
            elif self.rotation_angle == 180:
                img = cv2.rotate(img, cv2.ROTATE_180)
            elif self.rotation_angle == 270:
                img = cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
        return img


class DocumentManager:
    """
    Manages session scans, project directory, page ordering, and document export.
    """
    def __init__(self, workspace_dir: Optional[str] = None):
        self.workspace_dir = workspace_dir or os.path.join(os.path.expanduser("~"), "CZUR_Scans")
        self.pages: List[ScannedPage] = []
        self.dpi: int = 300
        self.quality: int = 90
        self.brightness: int = 0
        self._page_executor = ThreadPoolExecutor(max_workers=2)
        self._ensure_dirs()

    def _ensure_dirs(self):
        os.makedirs(self.workspace_dir, exist_ok=True)
        self.raw_dir = os.path.join(self.workspace_dir, "raw")
        self.proc_dir = os.path.join(self.workspace_dir, "processed")
        self.thumb_dir = os.path.join(self.workspace_dir, "thumbnails")
        os.makedirs(self.raw_dir, exist_ok=True)
        os.makedirs(self.proc_dir, exist_ok=True)
        os.makedirs(self.thumb_dir, exist_ok=True)

    def set_workspace_dir(self, new_dir: str):
        """Sets a new workspace directory for saving raw, processed, and thumbnail scans."""
        if not new_dir:
            return
        self.workspace_dir = os.path.normpath(new_dir)
        self._ensure_dirs()

    def add_scanned_image(
        self,
        image_input,
        color_mode: str = ColorMode.COLOR_ENHANCED,
        remove_fingers: bool = True,
        auto_deskew: bool = True,
        auto_crop: bool = True,
        flatten_curve: bool = False,
        split_double_pages: bool = False,
        template_config: Optional[Dict[str, Any]] = None,
        auto_rotate_template: bool = False,
        orientation: str = "auto",
        brightness: Optional[int] = None,
        dpi: Optional[int] = None,
        quality: Optional[int] = None,
        target_page_num: Optional[int] = None
    ) -> List[ScannedPage]:
        """
        Processes and saves a new scan into the project session.
        Supports automatic book page splitting, template-based orientation rotation,
        and target orientation enforcement (portrait / landscape).
        """
        if isinstance(image_input, str):
            raw_img = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(image_input, np.ndarray):
            raw_img = image_input
        else:
            raise ValueError("Unsupported image type")

        if raw_img is None:
            raise ValueError("Could not decode image")

        created_pages = []
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]

        eff_brightness = self.brightness if brightness is None else brightness
        eff_dpi = self.dpi if dpi is None else dpi
        eff_quality = self.quality if quality is None else quality

        base_page_num = target_page_num if target_page_num is not None else (len(self.pages) + 1)

        if split_double_pages:
            # Split along center partition and keep only half(s) containing an actual booklet page
            # (drops empty desk/mat half when only 1 flat/cover page is placed on one side).
            selected_halves = CZURImageProcessor.select_populated_split_halves(
                raw_img,
                crop_background=auto_crop,
            )
            next_idx = len(self.pages) + 1
            if len(selected_halves) == 2:
                left_raw = selected_halves[0][1]
                right_raw = selected_halves[1][1]
                fut_left = self._page_executor.submit(
                    self._save_single_page,
                    left_raw, f"{timestamp}_left", color_mode, remove_fingers, auto_deskew, auto_crop, flatten_curve,
                    template_config=template_config, auto_rotate_template=auto_rotate_template,
                    orientation=orientation, brightness=brightness, dpi=dpi, quality=quality,
                    target_page_num=base_page_num, page_num_override=next_idx, append_to_list=False
                )
                fut_right = self._page_executor.submit(
                    self._save_single_page,
                    right_raw, f"{timestamp}_right", color_mode, remove_fingers, auto_deskew, auto_crop, flatten_curve,
                    template_config=template_config, auto_rotate_template=auto_rotate_template,
                    orientation=orientation, brightness=brightness, dpi=dpi, quality=quality,
                    target_page_num=base_page_num + 1, page_num_override=next_idx + 1, append_to_list=False
                )

                left_page = fut_left.result()
                right_page = fut_right.result()
                self.pages.append(left_page)
                self.pages.append(right_page)
                created_pages.extend([left_page, right_page])
            else:
                only_side, only_raw = selected_halves[0]
                page = self._save_single_page(
                    only_raw, f"{timestamp}_{only_side}", color_mode, remove_fingers, auto_deskew, auto_crop, flatten_curve,
                    template_config=template_config, auto_rotate_template=auto_rotate_template,
                    orientation=orientation, brightness=brightness, dpi=dpi, quality=quality,
                    target_page_num=base_page_num
                )
                page._page_side = only_side
                created_pages.append(page)
        else:
            page = self._save_single_page(
                raw_img, timestamp, color_mode, remove_fingers, auto_deskew, auto_crop, flatten_curve,
                template_config=template_config, auto_rotate_template=auto_rotate_template,
                orientation=orientation, brightness=brightness, dpi=dpi, quality=quality,
                target_page_num=base_page_num
            )
            created_pages.append(page)

        return created_pages

    def _save_single_page(
        self,
        raw_img: "np.ndarray",
        name_prefix: str,
        color_mode: str,
        remove_fingers: bool,
        auto_deskew: bool,
        auto_crop: bool,
        flatten_curve: bool,
        template_config: Optional[Dict[str, Any]] = None,
        auto_rotate_template: bool = False,
        orientation: str = "auto",
        brightness: Optional[int] = None,
        dpi: Optional[int] = None,
        quality: Optional[int] = None,
        target_page_num: Optional[int] = None,
        page_num_override: Optional[int] = None,
        append_to_list: bool = True
    ) -> ScannedPage:
        logical_page = target_page_num if target_page_num is not None else (len(self.pages) + 1)
        eff_brightness = self.brightness if brightness is None else brightness
        eff_dpi = self.dpi if dpi is None else dpi
        eff_quality = self.quality if quality is None else quality
        tpl_brightness_applied = False

        if template_config:
            if dpi is None and template_config.get("dpi"):
                try:
                    eff_dpi = int(template_config.get("dpi") or eff_dpi)
                except (ValueError, TypeError):
                    pass
            if quality is None and template_config.get("quality"):
                try:
                    eff_quality = int(template_config.get("quality") or eff_quality)
                except (ValueError, TypeError):
                    pass
            tpl_bright = int(template_config.get("brightness", 0) or 0)
            tpl_bpages = str(template_config.get("brightness_pages") or "ALL")
            if brightness is None and tpl_bright != 0:
                from utils.pdf_generator import PDFGenerator
                if PDFGenerator.is_page_in_target_range(logical_page, tpl_bpages):
                    eff_brightness = tpl_bright
                    tpl_brightness_applied = True

        # Pre-align raw image to chosen scan orientation (Portrait / Landscape)
        if orientation and orientation != "auto":
            raw_img = CZURImageProcessor.enforce_orientation(raw_img, orientation)

        raw_filename = f"raw_{name_prefix}.jpg"
        proc_filename = f"proc_{name_prefix}.jpg"
        thumb_filename = f"thumb_{name_prefix}.jpg"

        raw_path = os.path.join(self.raw_dir, raw_filename)
        proc_path = os.path.join(self.proc_dir, proc_filename)
        thumb_path = os.path.join(self.thumb_dir, thumb_filename)

        # Save Raw Image with configured compression quality
        _, raw_buf = cv2.imencode('.jpg', raw_img, [int(cv2.IMWRITE_JPEG_QUALITY), eff_quality])
        raw_buf.tofile(raw_path)

        # Process Image with optional template auto-rotation, brightness, and target orientation
        proc_img = CZURImageProcessor.process_scanned_image(
            raw_img,
            color_mode=color_mode,
            remove_fingers=remove_fingers,
            auto_deskew=auto_deskew,
            auto_crop=auto_crop,
            flatten_curve=flatten_curve,
            template_config=template_config,
            auto_rotate_template=auto_rotate_template,
            orientation=orientation,
            brightness=eff_brightness,
            target_dpi=eff_dpi
        )
        _, proc_buf = cv2.imencode('.jpg', proc_img, [int(cv2.IMWRITE_JPEG_QUALITY), eff_quality])
        proc_buf.tofile(proc_path)

        # Generate Thumbnail (Optimized with fast linear interpolation)
        h, w = proc_img.shape[:2]
        thumb_h = 240
        thumb_w = int(w * (thumb_h / float(h)))
        thumb_img = cv2.resize(proc_img, (thumb_w, thumb_h), interpolation=cv2.INTER_LINEAR)
        _, thumb_buf = cv2.imencode('.jpg', thumb_img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        thumb_buf.tofile(thumb_path)

        page_num = page_num_override if page_num_override is not None else (len(self.pages) + 1)
        page = ScannedPage(raw_path, proc_path, page_num)
        page.thumbnail_path = thumb_path
        page.color_mode = color_mode
        page.orientation = orientation
        page.dpi = eff_dpi
        page.quality = eff_quality
        page.brightness = eff_brightness
        page.template_brightness_applied = tpl_brightness_applied
        if append_to_list:
            self.pages.append(page)
        return page

    def reprocess_page(
        self,
        page_index: int,
        color_mode: str,
        remove_fingers: bool = True,
        flatten_curve: bool = False,
        orientation: Optional[str] = None,
        brightness: Optional[int] = None,
        dpi: Optional[int] = None,
        quality: Optional[int] = None
    ):
        """Reprocess an existing page from its raw capture with updated settings."""
        if 0 <= page_index < len(self.pages):
            page = self.pages[page_index]
            target_orient = orientation if orientation is not None else getattr(page, "orientation", "auto")
            eff_brightness = getattr(page, "brightness", self.brightness) if brightness is None else brightness
            eff_dpi = getattr(page, "dpi", self.dpi) if dpi is None else dpi
            eff_quality = getattr(page, "quality", self.quality) if quality is None else quality

            raw_img = cv2.imdecode(np.fromfile(page.raw_path, dtype=np.uint8), cv2.IMREAD_COLOR)
            if raw_img is not None:
                proc_img = CZURImageProcessor.process_scanned_image(
                    raw_img,
                    color_mode=color_mode,
                    remove_fingers=remove_fingers,
                    flatten_curve=flatten_curve,
                    orientation=target_orient,
                    brightness=eff_brightness,
                    target_dpi=eff_dpi
                )
                _, proc_buf = cv2.imencode('.jpg', proc_img, [int(cv2.IMWRITE_JPEG_QUALITY), eff_quality])
                proc_buf.tofile(page.processed_path)
                
                # Update thumbnail
                h, w = proc_img.shape[:2]
                thumb_h = 240
                thumb_w = int(w * (thumb_h / float(h)))
                thumb_img = cv2.resize(proc_img, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)
                _, thumb_buf = cv2.imencode('.jpg', thumb_img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                thumb_buf.tofile(page.thumbnail_path)
                page.color_mode = color_mode
                page.orientation = target_orient
                page.brightness = eff_brightness
                page.dpi = eff_dpi
                page.quality = eff_quality

    def rotate_page(self, page_index: int, delta_angle: int = 90):
        if 0 <= page_index < len(self.pages):
            page = self.pages[page_index]
            page.rotation_angle = (page.rotation_angle + delta_angle) % 360

    def replace_page(
        self,
        page_index: int,
        new_raw_path: str,
        new_processed_path: Optional[str] = None,
    ) -> Optional[ScannedPage]:
        """Replaces an existing page image in-place and updates its thumbnail."""
        if not (0 <= page_index < len(self.pages)):
            return None
        self._ensure_dirs()
        page = self.pages[page_index]
        proc_path = new_processed_path or new_raw_path
        page.raw_path = new_raw_path
        page.processed_path = proc_path
        page.rotation_angle = 0

        if os.path.exists(proc_path):
            img = cv2.imdecode(np.fromfile(proc_path, dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is not None and img.size > 0:
                h, w = img.shape[:2]
                thumb_h = 240
                thumb_w = max(1, int(w * (thumb_h / float(max(1, h)))))
                thumb_img = cv2.resize(img, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
                thumb_path = os.path.join(self.thumb_dir, f"thumb_{page.page_num}_{ts}.jpg")
                _, thumb_buf = cv2.imencode('.jpg', thumb_img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                thumb_buf.tofile(thumb_path)
                page.thumbnail_path = thumb_path
        return page

    def delete_page(self, page_index: int):
        if 0 <= page_index < len(self.pages):
            page = self.pages.pop(page_index)
            # Re-index remaining pages
            for idx, p in enumerate(self.pages):
                p.page_num = idx + 1

    def move_page(self, from_index: int, to_index: int):
        if 0 <= from_index < len(self.pages) and 0 <= to_index < len(self.pages):
            page = self.pages.pop(from_index)
            self.pages.insert(to_index, page)
            for idx, p in enumerate(self.pages):
                p.page_num = idx + 1

    def clear_project(self):
        self.pages.clear()

    # -------------------------------------------------------------
    # Document Exporters
    # -------------------------------------------------------------
    def export_pdf(
        self,
        output_path: str,
        include_ocr: bool = True,
        dpi: Optional[int] = None,
        quality: Optional[int] = None,
        brightness: Optional[int] = None,
        template_config: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Export all scanned pages to a high-quality multi-page PDF with configurable DPI and Quality."""
        if not self.pages:
            return False

        eff_dpi = self.dpi if dpi is None else dpi
        eff_quality = self.quality if quality is None else quality
        eff_brightness = self.brightness if brightness is None else brightness
        pdf_gen = None
        if template_config:
            try:
                from utils.pdf_generator import PDFGenerator
                pdf_gen = PDFGenerator
            except Exception:
                pdf_gen = None

        try:
            if canvas is not None:
                c = canvas.Canvas(output_path, pagesize=A4)
                a4_w, a4_h = A4

                for idx_p, page in enumerate(self.pages):
                    img = page.get_display_image()
                    if img is None:
                        continue

                    if pdf_gen is not None and template_config:
                        img = pdf_gen.apply_confidential_blur(img, template_config, page_idx=idx_p + 1)

                    if eff_brightness != 0:
                        img = CZURImageProcessor.adjust_brightness_contrast(img, brightness=eff_brightness)

                    if eff_dpi and eff_dpi > 0 and eff_dpi != 300:
                        img = CZURImageProcessor.scale_image_dpi(img, target_dpi=eff_dpi, base_dpi=300)
                        
                    h, w = img.shape[:2]
                    # Fit to A4
                    scale = min(a4_w / w, a4_h / h)
                    draw_w = w * scale
                    draw_h = h * scale
                    pos_x = (a4_w - draw_w) / 2.0
                    pos_y = (a4_h - draw_h) / 2.0

                    # Stream in-memory directly to ReportLab with chosen JPEG quality
                    _, buf = cv2.imencode('.jpg', img, [int(cv2.IMWRITE_JPEG_QUALITY), eff_quality])
                    draw_src = ImageReader(io.BytesIO(buf.tobytes()))
                    c.drawImage(draw_src, pos_x, pos_y, width=draw_w, height=draw_h)

                    # Embed OCR text invisible layer if available
                    if include_ocr and page.ocr_data and "blocks" in page.ocr_data:
                        c.setFillColorRGB(0, 0, 0, alpha=0)  # Invisible text layer
                        for block in page.ocr_data["blocks"]:
                            text = block.get("text", "")
                            bbox = block.get("bbox", [])
                            if text and bbox and len(bbox) >= 4:
                                bx = pos_x + bbox[0][0] * scale
                                by = pos_y + draw_h - (bbox[2][1] * scale)
                                c.drawString(bx, by, text)

                    c.showPage()

                c.save()
                return True

            elif Image is not None:
                # Fallback to PIL PDF export
                pil_images = []
                for idx_p, p in enumerate(self.pages):
                    img = p.get_display_image()
                    if img is not None:
                        if pdf_gen is not None and template_config:
                            img = pdf_gen.apply_confidential_blur(img, template_config, page_idx=idx_p + 1)
                        if eff_brightness != 0:
                            img = CZURImageProcessor.adjust_brightness_contrast(img, brightness=eff_brightness)
                        if eff_dpi and eff_dpi > 0 and eff_dpi != 300:
                            img = CZURImageProcessor.scale_image_dpi(img, target_dpi=eff_dpi, base_dpi=300)
                        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                        pil_images.append(Image.fromarray(rgb))
                if pil_images:
                    pil_images[0].save(
                        output_path, "PDF", resolution=float(eff_dpi), quality=eff_quality,
                        save_all=True, append_images=pil_images[1:]
                    )
                    return True
        except Exception as e:
            logger.error(f"Failed to export PDF: {e}")
            return False
        return False

    def export_docx(self, output_path: str) -> bool:
        """Export scanned pages and OCR text into a Word Document."""
        if docx is None or not self.pages:
            return False

        try:
            doc = docx.Document()
            doc.add_heading('CZUR Scanned Document', level=0)

            for idx, page in enumerate(self.pages):
                doc.add_heading(f'Page {idx + 1}', level=1)
                
                # Embed image in-memory
                img = page.get_display_image()
                if img is not None:
                    _, buf = cv2.imencode('.jpg', img, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
                    doc.add_picture(io.BytesIO(buf.tobytes()), width=docx.shared.Inches(5.5))

                # Add OCR Text
                if page.ocr_data and page.ocr_data.get("full_text"):
                    doc.add_paragraph(page.ocr_data["full_text"])
                doc.add_page_break()

            doc.save(output_path)
            return True
        except Exception as e:
            logger.error(f"Failed to export DOCX: {e}")
            return False

    def export_text(self, output_path: str) -> bool:
        """Export all OCR text into a formatted plain text file."""
        if not self.pages:
            return False
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                for idx, page in enumerate(self.pages):
                    f.write(f"=== PAGE {idx + 1} ===\n\n")
                    if page.ocr_data and page.ocr_data.get("full_text"):
                        f.write(page.ocr_data["full_text"])
                    else:
                        f.write("[No OCR text extracted]")
                    f.write("\n\n" + "=" * 30 + "\n\n")
            return True
        except Exception as e:
            logger.error(f"Failed to export TXT: {e}")
            return False

    def export_images(
        self,
        target_folder: str,
        format_ext: str = "jpg",
        dpi: Optional[int] = None,
        quality: Optional[int] = None,
        brightness: Optional[int] = None
    ) -> int:
        """Export individual high-res images to a target folder with configurable DPI, Quality, and Brightness."""
        os.makedirs(target_folder, exist_ok=True)
        count = 0
        eff_dpi = self.dpi if dpi is None else dpi
        eff_quality = self.quality if quality is None else quality
        eff_brightness = self.brightness if brightness is None else brightness

        for idx, page in enumerate(self.pages):
            img = page.get_display_image()
            if img is not None:
                if eff_brightness != 0:
                    img = CZURImageProcessor.adjust_brightness_contrast(img, brightness=eff_brightness)
                if eff_dpi and eff_dpi > 0 and eff_dpi != 300:
                    img = CZURImageProcessor.scale_image_dpi(img, target_dpi=eff_dpi, base_dpi=300)

                filename = f"Scan_Page_{idx + 1:03d}.{format_ext}"
                out_path = os.path.join(target_folder, filename)
                _, buf = cv2.imencode(f'.{format_ext}', img, [int(cv2.IMWRITE_JPEG_QUALITY), eff_quality])
                buf.tofile(out_path)
                count += 1
        return count
