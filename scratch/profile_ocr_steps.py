import time
import cv2
import numpy as np
from services.page_number_validator import PageNumberValidator

img = cv2.imread("scratch/bench_imgs/p_test.jpg")
h, w = img.shape[:2]

t0 = time.time()
reader = PageNumberValidator.get_ocr_reader()
print(f"Reader init/get: {(time.time()-t0)*1000:.1f}ms")

# Test 1: reading a small crop directly
crop = img[900:1050, 1500:1850] # where "Page 23" is
t0 = time.time()
res1 = reader.readtext(crop)
print(f"Direct crop readtext (default params): {(time.time()-t0)*1000:.1f}ms -> {res1}")

# Test 2: reading crop with current parameters in validator
t0 = time.time()
res2 = reader.readtext(
    crop,
    allowlist='0123456789[]()-/: abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ',
    text_threshold=0.20,
    low_text=0.10,
    link_threshold=0.15,
    batch_size=8,
    canvas_size=1600,
    mag_ratio=1.5,
    paragraph=False,
    detail=1
)
print(f"Crop readtext (canvas_size=1600, mag=1.5): {(time.time()-t0)*1000:.1f}ms -> {res2}")

# Test 3: reading crop with canvas_size=crop size or small
t0 = time.time()
res3 = reader.readtext(
    crop,
    allowlist='0123456789[]()-/: abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ',
    text_threshold=0.20,
    low_text=0.10,
    link_threshold=0.15,
    canvas_size=600,
    mag_ratio=1.0,
    paragraph=False,
    detail=1
)
print(f"Crop readtext (canvas_size=600, mag=1.0): {(time.time()-t0)*1000:.1f}ms -> {res3}")
