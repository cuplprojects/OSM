"""
CZUR OCR Engine - High Accuracy Text Recognition & Layout Reconstruction
Features:
- CUDA / GPU auto-detection & acceleration (NVIDIA RTX)
- Multi-pass image preprocessing (auto-deskew, CLAHE contrast, shadow suppression, sharpening)
- Intelligent reading order reconstruction & paragraph grouping
- Multi-mode recognition: 'fast', 'accurate' (multi-pass ensemble), 'paragraph'
- Comprehensive layout metadata (blocks, lines, paragraphs, confidence metrics, execution timings)
- Reader instance caching across language combinations
"""

import logging
import os
import time
from typing import List, Dict, Any, Optional, Tuple, Union

try:
    import torch
except ImportError:
    torch = None

try:
    import easyocr
except ImportError:
    easyocr = None

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

logger = logging.getLogger("CZUR_OCR_Engine")


def is_cuda_available() -> bool:
    """Check if CUDA GPU is available for PyTorch & EasyOCR."""
    try:
        if torch is not None:
            return bool(torch.cuda.is_available())
    except Exception:
        pass
    return False


def get_ocr_device_name() -> str:
    """Get the hardware acceleration device name."""
    try:
        if torch is not None and torch.cuda.is_available():
            return f"CUDA ({torch.cuda.get_device_name(0)})"
    except Exception:
        pass
    return "CPU"


class OCRBlock:
    """Represents an individual recognized word/text fragment with location & metrics."""
    def __init__(
        self,
        text: str,
        bbox: List[List[int]],
        confidence: float,
        line_no: int = 0,
        word_no: int = 0,
        block_no: int = 0
    ):
        self.text = text.strip()
        self.bbox = bbox  # [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        self.confidence = float(confidence)
        self.line_no = line_no
        self.word_no = word_no
        self.block_no = block_no

    @property
    def rect(self) -> Tuple[int, int, int, int]:
        """Returns [x, y, w, h]."""
        if np is not None and self.bbox and len(self.bbox) == 4:
            pts = np.array(self.bbox)
            x_min, y_min = int(pts[:, 0].min()), int(pts[:, 1].min())
            x_max, y_max = int(pts[:, 0].max()), int(pts[:, 1].max())
            return (x_min, y_min, max(1, x_max - x_min), max(1, y_max - y_min))
        elif self.bbox and len(self.bbox) == 4:
            xs = [pt[0] for pt in self.bbox]
            ys = [pt[1] for pt in self.bbox]
            x_min, y_min = min(xs), min(ys)
            x_max, y_max = max(xs), max(ys)
            return (x_min, y_min, max(1, x_max - x_min), max(1, y_max - y_min))
        return (0, 0, 0, 0)

    def to_dict(self) -> Dict[str, Any]:
        x, y, w, h = self.rect
        return {
            "text": self.text,
            "bbox": self.bbox,
            "rect": [x, y, w, h],
            "confidence": round(self.confidence, 4),
            "line_no": self.line_no,
            "word_no": self.word_no,
            "block_no": self.block_no
        }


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


class CZUROCREngine:
    """
    State-of-the-art OCR Engine for scanned documents and books.
    Provides CUDA acceleration, image preprocessing, reading order sorting,
    and multi-pass accuracy enhancement.
    """
    _readers_cache: Dict[str, Any] = {}

    def __init__(self, languages: Optional[List[str]] = None, use_gpu: Optional[bool] = None):
        self.languages = languages or ['en']
        self.use_gpu = is_cuda_available() if use_gpu is None else use_gpu
        self._reader = None
        self._is_initialized = False

    @property
    def device_info(self) -> Dict[str, Any]:
        return {
            "use_gpu": self.use_gpu,
            "device_name": get_ocr_device_name() if self.use_gpu else "CPU",
            "cuda_available": is_cuda_available()
        }

    def initialize(self):
        """Lazy initialization of EasyOCR reader with singleton caching."""
        if self._is_initialized and self._reader is not None:
            return

        if easyocr is None:
            logger.warning("EasyOCR is not installed.")
            return

        cache_key = f"{','.join(sorted(self.languages))}_gpu_{self.use_gpu}"
        if cache_key in CZUROCREngine._readers_cache:
            self._reader = CZUROCREngine._readers_cache[cache_key]
            self._is_initialized = True
            return

        model_dir, user_net_dir = _get_easyocr_dirs()
        try:
            logger.info(f"Initializing EasyOCR Reader (langs={self.languages}, gpu={self.use_gpu}, model_dir={model_dir})...")
            self._reader = easyocr.Reader(
                self.languages,
                gpu=self.use_gpu,
                model_storage_directory=model_dir,
                user_network_directory=user_net_dir,
                download_enabled=False
            )
            CZUROCREngine._readers_cache[cache_key] = self._reader
            self._is_initialized = True
            logger.info(f"EasyOCR Reader initialized successfully on {get_ocr_device_name() if self.use_gpu else 'CPU'}")
        except Exception as e:
            if self.use_gpu:
                logger.warning(f"Failed to initialize EasyOCR with GPU ({e}). Falling back to CPU...")
                try:
                    self.use_gpu = False
                    cpu_key = f"{','.join(sorted(self.languages))}_gpu_False"
                    self._reader = easyocr.Reader(
                        self.languages,
                        gpu=False,
                        model_storage_directory=model_dir,
                        user_network_directory=user_net_dir,
                        download_enabled=False
                    )
                    CZUROCREngine._readers_cache[cpu_key] = self._reader
                    self._is_initialized = True
                except Exception as ex:
                    logger.error(f"Failed to initialize EasyOCR on CPU: {ex}")
                    self._reader = None
            else:
                logger.error(f"Failed to initialize EasyOCR: {e}")
                self._reader = None

    # -------------------------------------------------------------
    # Image Preprocessing Pipeline
    # -------------------------------------------------------------
    @staticmethod
    def estimate_deskew_angle(image: "np.ndarray") -> float:
        """
        Estimate skew angle of document text using Otsu contours.
        Returns angle in degrees (e.g. -2.5 to +2.5).
        """
        if cv2 is None or np is None or image is None:
            return 0.0

        try:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
            # Downscale for fast contour analysis
            h, w = gray.shape[:2]
            scale = 800.0 / max(h, w)
            if scale < 1.0:
                small = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            else:
                small = gray

            _, thresh = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            coords = np.column_stack(np.where(thresh > 0))
            if len(coords) < 100:
                return 0.0

            rect = cv2.minAreaRect(coords)
            angle = rect[-1]
            if angle < -45:
                angle = -(90 + angle)
            else:
                angle = -angle

            # Restrict to realistic document skew (-15° to +15°)
            if abs(angle) > 15.0 or abs(angle) < 0.4:
                return 0.0
            return float(angle)
        except Exception as e:
            logger.debug(f"Deskew angle estimation failed: {e}")
            return 0.0

    @staticmethod
    def deskew_image(image: "np.ndarray", angle: float) -> "np.ndarray":
        """Rotate image by angle around center with white background padding."""
        if abs(angle) < 0.3 or cv2 is None:
            return image

        h, w = image.shape[:2]
        center = (w // 2, h // 2)
        rot_mat = cv2.getRotationMatrix2D(center, angle, 1.0)
        deskewed = cv2.warpAffine(
            image,
            rot_mat,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(255, 255, 255) if len(image.shape) == 3 else 255
        )
        return deskewed

    @staticmethod
    def preprocess_image(image: "np.ndarray", enhance: bool = True) -> "np.ndarray":
        """
        Multi-stage document image enhancement:
        1. Lighting & shadow normalization (removes overhead scanner glare & vignette)
        2. CLAHE contrast enhancement
        3. Subtle edge sharpening for clear character boundaries
        """
        if cv2 is None or np is None or image is None:
            return image

        try:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image.copy()
            if not enhance:
                return gray

            # Step 1: Shadow suppression via background estimation
            # Using morphological dilation with a large kernel
            k_size = max(11, (min(gray.shape[:2]) // 40) | 1)
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k_size, k_size))
            dilated = cv2.dilate(gray, kernel)
            bg = cv2.medianBlur(dilated, max(15, k_size | 1))
            diff = 255 - cv2.absdiff(gray, bg)
            norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX, dtype=cv2.CV_8UC1)

            # Step 2: CLAHE contrast stretching
            clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
            contrasted = clahe.apply(norm)

            # Step 3: Unsharp mask sharpening
            blur = cv2.GaussianBlur(contrasted, (0, 0), 1.8)
            sharpened = cv2.addWeighted(contrasted, 1.35, blur, -0.35, 0)

            return sharpened
        except Exception as e:
            logger.warning(f"Preprocessing error, using raw image: {e}")
            return image

    @staticmethod
    def binarize_adaptive(image: "np.ndarray") -> "np.ndarray":
        """Generate high-contrast adaptive binarized image for faint text recovery."""
        if cv2 is None or image is None:
            return image
        try:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
            bin_img = cv2.adaptiveThreshold(
                gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 25, 11
            )
            return bin_img
        except Exception:
            return image

    # -------------------------------------------------------------
    # Layout & Reading Order Reconstruction
    # -------------------------------------------------------------
    @classmethod
    def reconstruct_reading_order(
        cls,
        raw_items: List[Tuple[Any, str, float]]
    ) -> Tuple[str, List[OCRBlock], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Sorts arbitrary EasyOCR detection boxes into natural reading order.
        Groups words into lines by vertical overlap, sorts words left-to-right,
        and aggregates lines into paragraphs.
        
        Returns:
            (full_text, sorted_blocks, lines_metadata, paragraphs_metadata)
        """
        if not raw_items:
            return "", [], [], []

        # Convert raw items to normalized box info
        boxes = []
        for bbox, text, conf in raw_items:
            clean_text = str(text).strip()
            if not clean_text:
                continue

            formatted_bbox = [[int(pt[0]), int(pt[1])] for pt in bbox]
            xs = [pt[0] for pt in formatted_bbox]
            ys = [pt[1] for pt in formatted_bbox]
            x_min, y_min = min(xs), min(ys)
            x_max, y_max = max(xs), max(ys)
            cy = (y_min + y_max) / 2.0
            h = max(1, y_max - y_min)

            boxes.append({
                "bbox": formatted_bbox,
                "text": clean_text,
                "conf": float(conf),
                "x_min": x_min,
                "y_min": y_min,
                "x_max": x_max,
                "y_max": y_max,
                "cy": cy,
                "h": h
            })

        if not boxes:
            return "", [], [], []

        # Sort boxes primarily by vertical position
        boxes.sort(key=lambda b: (b["y_min"], b["x_min"]))

        # Group into lines based on vertical center overlap
        lines_raw: List[List[Dict[str, Any]]] = []
        for b in boxes:
            matched = False
            for line in lines_raw:
                avg_cy = sum(item["cy"] for item in line) / len(line)
                avg_h = sum(item["h"] for item in line) / len(line)
                # Word belongs to line if vertical center is within 65% of line height
                if abs(b["cy"] - avg_cy) < avg_h * 0.65:
                    line.append(b)
                    matched = True
                    break
            if not matched:
                lines_raw.append([b])

        # Sort words left-to-right in each line
        for line in lines_raw:
            line.sort(key=lambda item: item["x_min"])

        # Sort lines vertically by average y-center
        lines_raw.sort(key=lambda l: sum(w["cy"] for w in l) / len(l))

        # Build OCRBlock objects with line_no, word_no, block_no
        sorted_blocks: List[OCRBlock] = []
        lines_meta: List[Dict[str, Any]] = []
        paragraph_texts: List[str] = []
        current_para_lines: List[str] = []

        avg_line_h = sum(
            sum(w["h"] for w in line) / len(line) for line in lines_raw
        ) / max(1, len(lines_raw))

        prev_line_y = None
        block_idx = 0

        for line_idx, line_words in enumerate(lines_raw):
            line_y = sum(w["cy"] for w in line_words) / len(line_words)
            
            # Paragraph separation heuristic: line gap > 1.6x average line height
            if prev_line_y is not None and (line_y - prev_line_y) > (avg_line_h * 1.65):
                if current_para_lines:
                    paragraph_texts.append(" ".join(current_para_lines))
                    current_para_lines = []
                block_idx += 1

            prev_line_y = line_y

            # Compute line bounding box
            line_x_min = min(w["x_min"] for w in line_words)
            line_y_min = min(w["y_min"] for w in line_words)
            line_x_max = max(w["x_max"] for w in line_words)
            line_y_max = max(w["y_max"] for w in line_words)
            line_text = " ".join(w["text"] for w in line_words)
            line_conf = sum(w["conf"] for w in line_words) / len(line_words)
            current_para_lines.append(line_text)

            line_block_objects = []
            for word_idx, w in enumerate(line_words):
                block_obj = OCRBlock(
                    text=w["text"],
                    bbox=w["bbox"],
                    confidence=w["conf"],
                    line_no=line_idx + 1,
                    word_no=word_idx + 1,
                    block_no=block_idx + 1
                )
                sorted_blocks.append(block_obj)
                line_block_objects.append(block_obj.to_dict())

            lines_meta.append({
                "line_no": line_idx + 1,
                "block_no": block_idx + 1,
                "text": line_text,
                "confidence": round(line_conf, 4),
                "bbox": [
                    [line_x_min, line_y_min],
                    [line_x_max, line_y_min],
                    [line_x_max, line_y_max],
                    [line_x_min, line_y_max]
                ],
                "rect": [line_x_min, line_y_min, line_x_max - line_x_min, line_y_max - line_y_min],
                "words": line_block_objects
            })

        if current_para_lines:
            paragraph_texts.append(" ".join(current_para_lines))

        # Reconstructed text: lines separated by newline, paragraphs separated by double newline
        paras_meta: List[Dict[str, Any]] = []
        for p_idx, p_txt in enumerate(paragraph_texts):
            paras_meta.append({
                "para_no": p_idx + 1,
                "text": p_txt
            })

        full_text = "\n\n".join(paragraph_texts) if len(paragraph_texts) > 1 else "\n".join(
            l["text"] for l in lines_meta
        )

        return full_text, sorted_blocks, lines_meta, paras_meta

    # -------------------------------------------------------------
    # Main Recognition Entry Point
    # -------------------------------------------------------------
    def recognize_text(
        self,
        image_input: Union[str, "np.ndarray"],
        mode: str = "accurate",
        auto_deskew: bool = True,
        enhance: bool = True
    ) -> Dict[str, Any]:
        """
        Run OCR on an image file path or numpy array.
        
        Args:
            image_input: File path (str) or BGR/Gray numpy image
            mode: 'fast' (single pass), 'accurate' (multi-pass ensemble), 'paragraph'
            auto_deskew: Automatically correct document rotation skew
            enhance: Apply illumination leveling, CLAHE, and sharpening
            
        Returns:
            Dictionary with full_text, blocks, lines, paragraphs, statistics, device info
        """
        start_time = time.time()
        if not self._is_initialized:
            self.initialize()

        if self._reader is None:
            return {
                "full_text": "[OCR Engine not initialized or model not loaded]",
                "blocks": [],
                "lines": [],
                "paragraphs": [],
                "language": self.languages[0],
                "device": "None",
                "success": False
            }

        # 1. Load image
        img = None
        if isinstance(image_input, str):
            if os.path.exists(image_input):
                img = cv2.imdecode(np.fromfile(image_input, dtype=np.uint8), cv2.IMREAD_COLOR)
            else:
                return {"full_text": f"File not found: {image_input}", "blocks": [], "success": False}
        elif np is not None and isinstance(image_input, np.ndarray):
            img = image_input.copy()

        if img is None:
            return {"full_text": "Invalid image data", "blocks": [], "success": False}

        try:
            # 2. Deskew
            deskew_angle = 0.0
            if auto_deskew:
                deskew_angle = self.estimate_deskew_angle(img)
                if abs(deskew_angle) >= 0.4:
                    img = self.deskew_image(img, deskew_angle)

            # 3. Preprocess
            preproc_img = self.preprocess_image(img, enhance=enhance)

            # 4. Multi-pass or Fast execution with optimal resolution scaling for EasyOCR
            results_pass1 = self._reader.readtext(preproc_img, canvas_size=2560, mag_ratio=1.5)
            
            merged_results = list(results_pass1)

            # In 'accurate' mode, run a secondary pass on adaptive binarized variant
            # to catch faint or thin character strokes that CLAHE might miss
            if mode == "accurate" and len(results_pass1) < 500:
                bin_variant = self.binarize_adaptive(img)
                results_pass2 = self._reader.readtext(bin_variant, canvas_size=2560, mag_ratio=1.5)
                
                # Merge pass2 detections into pass1 with IoU deduplication
                for item2 in results_pass2:
                    bbox2, text2, conf2 = item2
                    pts2 = np.array(bbox2)
                    x2_min, y2_min = pts2[:, 0].min(), pts2[:, 1].min()
                    x2_max, y2_max = pts2[:, 0].max(), pts2[:, 1].max()
                    area2 = max(1, (x2_max - x2_min) * (y2_max - y2_min))

                    overlapping = False
                    for idx, item1 in enumerate(merged_results):
                        bbox1, text1, conf1 = item1
                        pts1 = np.array(bbox1)
                        x1_min, y1_min = pts1[:, 0].min(), pts1[:, 1].min()
                        x1_max, y1_max = pts1[:, 0].max(), pts1[:, 1].max()
                        
                        # Intersection
                        ix_min = max(x1_min, x2_min)
                        iy_min = max(y1_min, y2_min)
                        ix_max = min(x1_max, x2_max)
                        iy_max = min(y1_max, y2_max)

                        if ix_max > ix_min and iy_max > iy_min:
                            inter_area = (ix_max - ix_min) * (iy_max - iy_min)
                            iou = inter_area / float(area2 + max(1, (x1_max - x1_min) * (y1_max - y1_min)) - inter_area)
                            if iou > 0.35:
                                overlapping = True
                                # Keep the higher confidence detection
                                if conf2 > conf1:
                                    merged_results[idx] = item2
                                break
                    if not overlapping and float(conf2) > 0.35:
                        merged_results.append(item2)

            # 5. Natural Reading Order Reconstruction
            full_text, sorted_blocks, lines_meta, paras_meta = self.reconstruct_reading_order(merged_results)

            # 6. Compute statistics
            duration_ms = int((time.time() - start_time) * 1000)
            blocks_dict = [b.to_dict() for b in sorted_blocks]
            
            confidences = [b.confidence for b in sorted_blocks]
            avg_conf = (sum(confidences) / len(confidences)) if confidences else 0.0
            high_conf = sum(1 for c in confidences if c >= 0.80)
            med_conf = sum(1 for c in confidences if 0.50 <= c < 0.80)
            low_conf = sum(1 for c in confidences if c < 0.50)
            word_count = len(sorted_blocks)
            char_count = sum(len(b.text) for b in sorted_blocks)

            stats = {
                "word_count": word_count,
                "char_count": char_count,
                "line_count": len(lines_meta),
                "paragraph_count": len(paras_meta),
                "avg_confidence": round(avg_conf, 4),
                "high_conf_count": high_conf,
                "med_conf_count": med_conf,
                "low_conf_count": low_conf,
                "duration_ms": duration_ms,
                "device": get_ocr_device_name() if self.use_gpu else "CPU",
                "deskew_angle": round(deskew_angle, 2),
                "mode": mode
            }

            return {
                "full_text": full_text,
                "blocks": blocks_dict,
                "lines": lines_meta,
                "paragraphs": paras_meta,
                "statistics": stats,
                "language": self.languages[0],
                "device": stats["device"],
                "success": True
            }

        except Exception as e:
            logger.error(f"OCR recognition error: {e}", exc_info=True)
            return {
                "full_text": f"OCR Error: {str(e)}",
                "blocks": [],
                "lines": [],
                "paragraphs": [],
                "statistics": {"duration_ms": int((time.time() - start_time) * 1000)},
                "language": self.languages[0],
                "device": get_ocr_device_name() if self.use_gpu else "CPU",
                "success": False
            }

