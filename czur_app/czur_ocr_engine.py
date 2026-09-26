"""
CZUR OCR Engine - Text Recognition and Layout Extractor
Supports EasyOCR, CZUR native OCR, and Tesseract fallback
"""

import logging
import os
from typing import List, Dict, Any, Optional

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


class OCRBlock:
    def __init__(self, text: str, bbox: List[List[int]], confidence: float):
        self.text = text
        self.bbox = bbox  # [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        self.confidence = confidence

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "bbox": self.bbox,
            "confidence": self.confidence
        }


class CZUROCREngine:
    """
    High accuracy OCR recognition engine.
    """
    def __init__(self, languages: List[str] = None):
        self.languages = languages or ['en']
        self._easyocr_reader = None
        self._is_initialized = False

    def initialize(self):
        """Lazy loader for OCR models."""
        if self._is_initialized:
            return
            
        if easyocr is not None:
            try:
                logger.info(f"Initializing EasyOCR for languages: {self.languages}")
                # GPU if available, else CPU
                self._easyocr_reader = easyocr.Reader(self.languages, gpu=False)
                self._is_initialized = True
            except Exception as e:
                logger.error(f"Failed to initialize EasyOCR: {e}")
                self._easyocr_reader = None

    def recognize_text(self, image_input) -> Dict[str, Any]:
        """
        Run OCR on an image file path or numpy array.
        Returns: {
            "full_text": str,
            "blocks": List[Dict],
            "language": str,
            "success": bool
        }
        """
        if not self._is_initialized:
            self.initialize()

        if self._easyocr_reader is None:
            return {
                "full_text": "[OCR Engine not initialized or model not loaded]",
                "blocks": [],
                "language": self.languages[0],
                "success": False
            }

        try:
            if isinstance(image_input, str):
                results = self._easyocr_reader.readtext(image_input)
            elif isinstance(image_input, np.ndarray):
                results = self._easyocr_reader.readtext(image_input)
            else:
                return {"full_text": "", "blocks": [], "success": False}

            blocks = []
            lines = []

            for item in results:
                # easyocr format: (bbox, text, conf)
                bbox, text, conf = item
                # convert numpy points to standard ints
                formatted_bbox = [[int(pt[0]), int(pt[1])] for pt in bbox]
                blocks.append(OCRBlock(text, formatted_bbox, float(conf)).to_dict())
                lines.append(text)

            full_text = "\n".join(lines)
            return {
                "full_text": full_text,
                "blocks": blocks,
                "language": self.languages[0],
                "success": True
            }

        except Exception as e:
            logger.error(f"OCR recognition error: {e}")
            return {
                "full_text": f"OCR Error: {str(e)}",
                "blocks": [],
                "language": self.languages[0],
                "success": False
            }
