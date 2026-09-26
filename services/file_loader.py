"""
OSM Scanner Ingestion & Batch Loader
Validates image formats (TIFF, PNG, JPG), groups scanned pages per student booklet folder.
"""

import os
import re
import logging
from typing import List, Dict, Any, Optional

try:
    import cv2
except ImportError:
    cv2 = None

logger = logging.getLogger("OSM_File_Loader")

VALID_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}


def natural_sort_key(s: str):
    """Sorts strings with embedded numbers naturally (e.g., 'p2' before 'p10')."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', s)]


class FileLoader:
    @staticmethod
    def is_valid_image(filepath: str) -> bool:
        ext = os.path.splitext(filepath)[1].lower()
        if ext not in VALID_IMAGE_EXTENSIONS:
            return False
        if not os.path.isfile(filepath):
            return False
        # Optional quick size check
        try:
            return os.path.getsize(filepath) > 100
        except Exception:
            return False

    @staticmethod
    def get_booklet_images(folder_path: str) -> List[str]:
        """
        Returns naturally sorted list of image file paths inside a booklet folder.
        """
        if not os.path.isdir(folder_path):
            logger.warning(f"Invalid directory: {folder_path}")
            return []

        images = []
        for root, _, files in os.walk(folder_path):
            for file in files:
                full_path = os.path.join(root, file)
                if FileLoader.is_valid_image(full_path):
                    images.append(full_path)

        # Natural sort based on filename
        images.sort(key=lambda p: natural_sort_key(os.path.basename(p)))
        return images

    @staticmethod
    def scan_batch_directory(batch_root_dir: str) -> List[Dict[str, Any]]:
        """
        Scans a batch directory to discover booklet units.
        Returns list of booklet metadata dictionaries:
        [
            {
                "booklet_name": "booklet_1001",
                "folder_path": "/scans/batch_01/booklet_1001",
                "images": ["/scans/batch_01/booklet_1001/001.jpg", ...],
                "page_count": 32
            },
            ...
        ]
        """
        if not os.path.isdir(batch_root_dir):
            return []

        entries = os.listdir(batch_root_dir)
        subdirs = [os.path.join(batch_root_dir, e) for e in entries if os.path.isdir(os.path.join(batch_root_dir, e))]

        booklets = []

        if subdirs:
            # Subfolder structure: each subfolder is a booklet
            subdirs.sort(key=natural_sort_key)
            for sdir in subdirs:
                imgs = FileLoader.get_booklet_images(sdir)
                if imgs:
                    booklets.append({
                        "booklet_name": os.path.basename(sdir),
                        "folder_path": sdir,
                        "images": imgs,
                        "page_count": len(imgs)
                    })
        else:
            # Flat folder structure: direct images inside root
            direct_images = [
                os.path.join(batch_root_dir, f) for f in entries 
                if FileLoader.is_valid_image(os.path.join(batch_root_dir, f))
            ]
            direct_images.sort(key=lambda p: natural_sort_key(os.path.basename(p)))
            if direct_images:
                booklets.append({
                    "booklet_name": os.path.basename(batch_root_dir),
                    "folder_path": batch_root_dir,
                    "images": direct_images,
                    "page_count": len(direct_images)
                })

        return booklets
