import time
import os
import cv2
import numpy as np

from czur_app.czur_image_processor import CZURImageProcessor, ColorMode
from czur_app.document_manager import DocumentManager
from utils.pdf_generator import PDFGenerator

# 1. Benchmark image capture & processing
img = np.ones((1080, 1920, 3), dtype=np.uint8) * 230
cv2.putText(img, "VKSU TEST PAGE", (200, 500), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (0, 0, 0), 3)

t0 = time.time()
left, right = CZURImageProcessor.split_facing_pages(img)
t_split = time.time() - t0

t0 = time.time()
p_left = CZURImageProcessor.process_scanned_image(left, color_mode=ColorMode.COLOR_ENHANCED, auto_deskew=True, auto_crop=True)
p_right = CZURImageProcessor.process_scanned_image(right, color_mode=ColorMode.COLOR_ENHANCED, auto_deskew=True, auto_crop=True)
t_proc = time.time() - t0

print(f"Time split: {t_split*1000:.1f}ms")
print(f"Time process 2 pages: {t_proc*1000:.1f}ms")

# 2. Benchmark assemble_pdf_from_images with 23 pages
os.makedirs("scratch/bench_imgs", exist_ok=True)
paths = []
for i in range(23):
    p = f"scratch/bench_imgs/p_{i}.jpg"
    if not os.path.exists(p):
        cv2.imwrite(p, p_left)
    paths.append(p)

t0 = time.time()
PDFGenerator.assemble_pdf_from_images(
    image_paths=paths,
    output_pdf_path="scratch/bench_imgs/out.pdf",
    preprocessed=True
)
t_pdf = time.time() - t0
print(f"Time assemble 23-page PDF: {t_pdf*1000:.1f}ms")
