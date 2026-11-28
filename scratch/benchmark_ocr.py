import time
import os
import cv2
import numpy as np

from czur_app.czur_image_processor import CZURImageProcessor, ColorMode
from services.page_number_validator import PageNumberValidator
from services.barcode_reader import BarcodeReader

img = np.ones((1080, 1920, 3), dtype=np.uint8) * 230
cv2.putText(img, "Page 23", (1600, 950), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 2)
test_p = "scratch/bench_imgs/p_test.jpg"
cv2.imwrite(test_p, img)

t0 = time.time()
res_ocr = PageNumberValidator.validate_page_sequence_on_scan(
    image_input=test_p,
    scan_idx=23,
    template_config={"total_pages": 34, "skip_pages": 1, "page_preset": "A4"}
)
t_ocr = time.time() - t0
print(f"Time OCR validation: {t_ocr*1000:.1f}ms (res: {res_ocr.get('detected_page')})")

t0 = time.time()
res_bc = BarcodeReader.read_barcode_from_image(test_p)
t_bc = time.time() - t0
print(f"Time Barcode reading: {t_bc*1000:.1f}ms")
